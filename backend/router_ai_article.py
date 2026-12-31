# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_ai_article.py -- T74: AI-assisted linked-record suggest.
#
# POST /api/ai/article-suggest -- parametric matching for the linked-record
# picker. The user types free-form parameters ("M6 dlugosc 40 stal"); the
# server parses them in Python, pre-filters the link field's candidate set
# with ONE SQL (exactly the scope the picker itself offers -- shared
# router_links.link_candidate_scope, so the link-limit view, the developer
# link-picker filter and role field-blocks apply by construction), and matches
# against a normalized haystack of the option label + the same free-text
# columns the picker's local search spans:
#   - EXACT match  -> matching rows returned directly, NO LLM call
#     (zero cost, zero latency -- the common case for a well-formed query);
#   - partial/zero -> the top-N closest candidates (hard cap) go to the shared
#     anthropic_client with a cached system prompt; the model ranks them and
#     writes a one-line reason each ("same thread, 5mm shorter", "same size,
#     aluminium instead of steel"). Returned ids are validated against the
#     candidate set -- the model can never invent a row.
#
# Cost guardrails (T74 S4):
#   - the endpoint is OFF unless the requesting widget instance has the
#     "AI suggest" toggle saved in its config -- checked server-side via
#     permissions.ai_suggest_enabled_for_request (fail-CLOSED), so a client
#     cannot burn tokens on widgets where the owner never enabled it;
#   - LLM shortlist hard-capped (_MAX_CANDIDATES) and the system prompt is a
#     cache_control block (Anthropic prompt caching -- identical every call);
#   - Haiku-tier default model (parse+rank is not an Opus problem);
#     AI_ARTICLE_MODEL overrides without a code change.
#
# The catalog stays LIVE: every request queries PG, so an article added a
# second ago is already matchable -- nothing is baked into the prompt.
import heapq
import os
import re
import unicodedata
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .deps import get_current_user
from .pg import pg_connect
from .tenant_context import require_table_in_tenant
from .table_reach import require_table_reachable   # T2428 p3
from .permissions import (ai_suggest_enabled_for_request,
                          blocked_cols_for_request)
from .router_links import link_candidate_scope, _TEXT_FIELD_MODELS
from .widget_scope import picker_names_only
from .row_access import require_row_access   # T2371
from .row_scope import row_scope_id_clause   # T1744
from .schema_lookup import field_catalog   # T1486
from .ai_settings import MODEL_SONNET
from .anthropic_client import call_messages
from . import ai_output                      # T1753 S2: the one output parser
from .ai_gate import require_ai              # T1753 S4: the one permission gate

from .limits import RateLimiter, caller_key
from .turn_gates import AI_CALL, turn
router = APIRouter()

_SUGGEST_DEFAULT_MODEL = MODEL_SONNET  # override via AI_ARTICLE_MODEL
_MAX_CANDIDATES = 10   # hard cap of rows shown to the LLM (cost + latency)
_MAX_SUGGESTIONS = 5   # hard cap of rows the LLM may return
_MAX_EXACT = 20        # exact rows returned (keeps the UI list short)
_MAX_QUERY_LEN = 200
# A bare number is only promoted to "length" when it is a plausible dimension
# (keeps standard numbers like "4017" in ISO-4017 from being read as 4 meters).
_MAX_PLAUSIBLE_LEN = 500


# ---- text normalization + parameter parsing ---------------------------------
# Pure functions (no DB, no HTTP) -- locked down by
# backend/scripts/test_ai_article_suggest.py.

def _cell_text(v):
    """Flatten any raw PG cell value to plain text for the match haystack.
    Handles Baserow array-formula / jsonb shapes ([{'id':..,'value':..}]),
    plain scalars and None. Mirrors what the user visually reads in a label."""
    if v is None:
        return ""
    if isinstance(v, str):
        return v
    if isinstance(v, dict):
        return _cell_text(v.get("value"))
    if isinstance(v, (list, tuple)):
        return " ".join(t for t in (_cell_text(x) for x in v) if t)
    return str(v)


def _norm(s):
    """Lowercase, strip Polish diacritics, unify x/multiplication-sign and the
    decimal comma, and collapse 'M6 x 40'-style spacing so 'M6x40', 'm6 X 40'
    and 'M6\u00d740' all compare equal."""
    s = str(s or "").lower().replace("\u0142", "l")   # l-stroke survives NFKD
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.replace("\u00d7", "x")
    s = re.sub(r"(?<=\d),(?=\d)", ".", s)   # decimal comma only (2,5 -> 2.5)
    s = re.sub(r"(?<=\d)\s*x\s*(?=\d)", "x", s)
    return re.sub(r"\s+", " ", s).strip()


def _fmt_num(n):
    """6.0 -> '6', 6.3 -> '6.3' (matches how sizes are written in labels)."""
    f = float(n)
    return str(int(f)) if f == int(f) else ("%g" % f)


_THREAD_RE = re.compile(r"\bm\s?(\d+(?:\.\d+)?)(?:x(\d+(?:\.\d+)?))?\b")
_LEN_KEY_RE = re.compile(
    r"\b(?:dlugosc|dlug|dl|length|len|l)\s*[:=]?\s*(\d+(?:\.\d+)?)\b")
_NUM_RE = re.compile(r"(?<![a-z\d.])(\d+(?:\.\d+)?)(?![\d.])")


def parse_query(q):
    """Extract fastener-style parameters from a free-text query.
    Returns {'thread': float|None, 'length': float|None, 'tokens': [str],
    'nums': [float]} -- tokens are the leftover non-numeric words (>=2 chars),
    nums the leftover standalone numbers. Generic tables degrade gracefully:
    no thread parses, everything becomes tokens/nums and matching is plain
    all-terms-present."""
    n = _norm(q)
    thread = length = None
    m = _THREAD_RE.search(n)
    if m:
        thread = float(m.group(1))
        if m.group(2):
            length = float(m.group(2))
        n = (n[:m.start()] + " " + n[m.end():]).strip()
    if length is None:
        lm = _LEN_KEY_RE.search(n)
        if lm:
            length = float(lm.group(1))
            n = (n[:lm.start()] + " " + n[lm.end():]).strip()
    nums = [float(x) for x in _NUM_RE.findall(n)]
    if (length is None and thread is not None and nums
            and 2 <= nums[0] <= _MAX_PLAUSIBLE_LEN):
        length = nums.pop(0)      # "M6 40 stal" -> the bare 40 is the length
    tokens = [t for t in (tt.strip(".") for tt in re.split(r"[^a-z0-9.]+", n))
              if len(t) >= 2 and not re.fullmatch(r"\d+(?:\.\d+)?", t)]
    return {"thread": thread, "length": length, "tokens": tokens, "nums": nums}


def score_row(hay, parsed):
    """(is_exact, score) of one normalized haystack against a parsed query.
    Exact == EVERY parsed element is present: the thread (with length when
    given) as the literal m<d>x<l> / m<d> form, every leftover number as a
    standalone number and every token as a substring. The score orders the
    partial candidates: thread match dominates, then length closeness, then
    tokens/numbers (longer tokens weigh slightly more)."""
    s = 0.0
    any_part = False
    ok_all = True
    th, ln = parsed["thread"], parsed["length"]
    if th is not None:
        any_part = True
        d = re.escape(_fmt_num(th))
        if ln is not None:
            lit = re.escape(_fmt_num(ln))
            if re.search(r"\bm%sx%s\b" % (d, lit), hay):
                s += 6.0
            else:
                ok_all = False
                mm = re.search(r"\bm%sx(\d+(?:\.\d+)?)" % d, hay)
                if mm:   # same thread, other length -> closeness bonus
                    s += 3.0 + 2.0 / (1.0 + abs(float(mm.group(1)) - ln) / max(ln, 1.0))
                elif re.search(r"\bm%s\b" % d, hay):
                    s += 2.5
        else:
            if re.search(r"\bm%s(x|\b)" % d, hay):
                s += 4.0
            else:
                ok_all = False
    for num in parsed["nums"]:
        any_part = True
        nn = re.escape(_fmt_num(num))
        if re.search(r"(?<![\d.])%s(?![\d.])" % nn, hay):
            s += 1.5
        else:
            ok_all = False
    for t in parsed["tokens"]:
        any_part = True
        if t in hay:
            s += 1.0 + min(len(t), 8) * 0.1
        else:
            ok_all = False
    return (any_part and ok_all), s


# ---- LLM ranking (T74 S2) ----------------------------------------------------

_SUGGEST_SYSTEM = (
    "You help a user pick the closest article from a short numbered catalog "
    "excerpt when there is no exact match. Rules: choose at most %d articles "
    "that could substitute for what the user asked (same type but a slightly "
    "different length, an alternative material, the same standard, etc.); use "
    "ONLY ids from the list; order by fit, best first; give each one short "
    "reason IN THE LANGUAGE OF THE USER'S REQUEST naming the difference from "
    "what was asked; return an empty list if nothing is a reasonable "
    "substitute. Respond with ONLY minified JSON, no markdown fences, exactly "
    'this shape: {"suggestions":[{"id":<int>,"reason":"<text>"}]}'
) % _MAX_SUGGESTIONS


# T1753 S2: one of five copies of the same parser, now ai_output.parse_json_object.
# The caller's degrade-to-heuristic fallback below is UNCHANGED and stays here:
# it is this endpoint's product decision, not parsing.


# ---- endpoint ----------------------------------------------------------------

class ArticleSuggestReq(BaseModel):
    tableId: int                       # HOST table (the one holding the link field)
    fieldId: str                       # link field on the host table ("field_123" or "123")
    query: str
    pageId: Optional[str] = None       # canvas/table widget context ...
    widgetId: Optional[str] = None
    layoutId: Optional[str] = None     # ... or record-detail widget context
    recordWidgetId: Optional[str] = None
    rowId: Optional[int] = None        # source row (dynamic link-filter values)
    excludeIds: Optional[List[int]] = None   # already-linked rows


_READ_ROWS = 500
_asked = RateLimiter("article suggest", 30, 60.0)


def _match_rows(rows, parsed):
    """(exact, candidates, rows read): the first _MAX_EXACT rows that match literally and
    the _MAX_CANDIDATES best of the others, best first, earlier rows first among equals."""
    exact, best, n = [], [], 0
    for r in rows:
        n += 1
        label = _cell_text(r[1]).strip() or "Unnamed row"
        is_exact, s = score_row(_norm(" ".join(_cell_text(v) for v in r[1:])), parsed)
        if is_exact:
            if len(exact) < _MAX_EXACT:
                exact.append({"id": r[0], "label": label})
        elif s > 0:
            heapq.heappush(best, (s, -n, r[0], label))
            if len(best) > _MAX_CANDIDATES:
                heapq.heappop(best)
    return exact, [(rid, label) for _s, _n, rid, label in sorted(best, reverse=True)], n


@router.post("/article-suggest", dependencies=[turn(AI_CALL)])
def article_suggest(req: ArticleSuggestReq, current=Depends(get_current_user)):
    require_table_in_tenant(req.tableId, current["tenant_id"])
    require_table_reachable(current, req.tableId)   # T2428 p3
    if req.rowId is not None:
        require_row_access(current, req.tableId, [req.rowId])   # T2371: its values shape the candidates
    try:
        fid = int(str(req.fieldId).replace("field_", ""))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="Invalid fieldId")
    # T74 S4 guardrail: the per-widget "AI suggest" toggle is server-
    # authoritative (fail-closed) -- default OFF costs nothing.
    if not ai_suggest_enabled_for_request(
            current, page_id=req.pageId, widget_id=req.widgetId,
            table_id=req.tableId, layout_id=req.layoutId,
            record_widget_id=req.recordWidgetId, field_col="field_%d" % fid):
        raise HTTPException(status_code=403,
                            detail="AI suggest is not enabled for this widget")
    # T1753 S4/S5: role, kill-switch and daily budget. Runs AFTER the opt-in
    # above on purpose -- a widget with the feature switched off should say so
    # regardless of how much of the tenant's AI budget is left.
    require_ai(current, "article-suggest")
    _asked.require(caller_key(current), "Too many suggestions in a short time. Try again in a minute.")
    q = (req.query or "").strip()[:_MAX_QUERY_LEN]
    if len(q) < 2:
        raise HTTPException(status_code=422, detail="Query too short")
    parsed = parse_query(q)
    if parsed["thread"] is None and not parsed["tokens"] and not parsed["nums"]:
        raise HTTPException(status_code=422, detail="Nothing to match in the query")

    conn = pg_connect(connect_timeout=6)
    try:
        cur = conn.cursor()
        related_tid, label_fid, scope_sql, scope_params = link_candidate_scope(
            cur, current, req.tableId, fid,
            pageId=req.pageId, widgetId=req.widgetId, layoutId=req.layoutId,
            recordWidgetId=req.recordWidgetId,
            rowId=str(req.rowId) if req.rowId is not None else None)
        # Haystack = label + the related table's non-blocked free-text columns:
        # the exact field set the picker's local search (options index mode)
        # already spans, so AI matching can never see more than the picker.
        # T1486: this file already imported the MODELS from router_links and
        # then copied the query around them. field_catalog is the query.
        blocked_rel = blocked_cols_for_request(current, related_tid)
        text_fids = [fid for fid, _n, model in field_catalog(cur, related_tid)
                     if model in _TEXT_FIELD_MODELS and fid != label_fid
                     and "field_%d" % fid not in blocked_rel]
        if picker_names_only(current, related_tid):   # T2692: as the picker does
            text_fids = []
        cols = ", ".join(['"field_%d"' % label_fid]
                         + ['"field_%d"' % x for x in text_fids])
        excl_sql, excl_params = "", []
        if req.excludeIds:
            excl_sql = " AND NOT (id = ANY(%s))"
            excl_params = [[int(x) for x in req.excludeIds]]
        # T1744: this endpoint enumerates the SAME candidate set the link
        # picker does, so it takes the same row boundary -- an AI suggestion is
        # still a disclosure of the row it names.
        rs_sql, rs_par = row_scope_id_clause(cur, related_tid, current)
        rows = conn.cursor(name="article_candidates")   # T2736: read in portions, not the whole table at once
        rows.itersize = _READ_ROWS
        rows.execute(
            'SELECT id, %s FROM "database_table_%d" '
            'WHERE NOT trashed AND (1=1%s)%s%s ORDER BY "order" ASC, id ASC'
            % (cols, related_tid, scope_sql, excl_sql, rs_sql),
            [*scope_params, *excl_params, *rs_par])
        exact, cands, seen_rows = _match_rows(rows, parsed)
    finally:
        conn.close()

    if exact:
        # zero-cost path: parameters matched literally, no LLM involved
        return {"exact": exact, "suggestions": [], "llm": False,
                "candidates": seen_rows}

    if not cands:
        return {"exact": [], "suggestions": [], "llm": False, "candidates": 0}

    lines = "\n".join("%d: %s" % (rid, label) for rid, label in cands)
    user_msg = (
        'User request: "%s"\n'
        "Parsed: thread=%s, length=%s, terms=%s\n"
        "Candidate articles (id: label):\n%s"
        % (q, parsed["thread"], parsed["length"],
           parsed["tokens"] + [_fmt_num(x) for x in parsed["nums"]], lines))
    model = os.environ.get("AI_ARTICLE_MODEL", _SUGGEST_DEFAULT_MODEL)
    text = call_messages(
        model,
        [{"type": "text", "text": _SUGGEST_SYSTEM,
          "cache_control": {"type": "ephemeral"}}],
        [{"role": "user", "content": user_msg}],
        max_tokens=600, timeout=30, service="AI suggest",
        feature="article-suggest", current=current)      # T1753 S3
    data = ai_output.parse_json_object(text)
    by_id = dict(cands)
    out, seen = [], set()
    raw_sugg = data.get("suggestions") if isinstance(data, dict) else None
    for it in (raw_sugg or []):
        if not isinstance(it, dict):
            continue
        try:
            rid = int(it.get("id"))
        except (TypeError, ValueError):
            continue
        if rid in by_id and rid not in seen:
            seen.add(rid)
            reason = str(it.get("reason") or "").strip()[:300]
            out.append({"id": rid, "label": by_id[rid], "reason": reason or None})
        if len(out) >= _MAX_SUGGESTIONS:
            break
    llm_ok = isinstance(raw_sugg, list)
    if not llm_ok:
        # unparseable reply -> degrade to the heuristic order, no reasons
        out = [{"id": rid, "label": lbl, "reason": None}
               for rid, lbl in cands[:_MAX_SUGGESTIONS]]
    return {"exact": [], "suggestions": out, "llm": llm_ok, "model": model,
            "candidates": len(cands)}
