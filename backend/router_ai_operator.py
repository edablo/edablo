# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_ai_operator.py -- T1755 S2/S5: the Operator.
#
#   POST /api/ai/operator  {tableId, query, mode?, currentFilters?, currentSort?}
#     mode "view"    (default) one sentence -> a whole view proposal
#     mode "explain" the CURRENT view -> one sentence (S5)
#
# This is the first AI feature aimed at END USERS -- a technician, an office
# clerk -- and not at the person who designs the panel. Everything else we ship
# answers a builder's question ("write me a formula"); this one answers "show me
# my overdue jobs". That changes what may go wrong: a designer reads a bad
# formula and fixes it, an end user reads a wrong list and believes it.
#
# HOW IT DIFFERS FROM /api/ai/nl-filter, which it does not replace:
#   nl-filter  sentence -> conditions, for the filter builder, designer-facing
#   operator   sentence -> conditions + sort + grouping + columns + a sentence
#              explaining the result, in the context of the page being looked at
# The filter half IS nl-filter: the same catalogue, the same operator table, the
# same _transform. Re-deriving it here would be a second copy of a rule this
# codebase has been bitten by twice (T1756's transition rule; the Proposal
# allowlist, which needed a mirror gate to stay honest).
#
# ---- {{currentUser}} IS TAUGHT AS A TOKEN, NOT SUBSTITUTED INTO THE PROMPT ---
# "my jobs" has to become "Assigned = me". The obvious implementation puts the
# caller's name into the system prompt and lets the model write it into the
# value. This does the opposite: the model is taught to emit the LITERAL
# `{{currentUser}}`, and user_tokens resolves it later, where every other filter
# already resolves it (T1744).
# Three reasons, and the third is the one that would have been discovered late:
#   1. the model never receives the user's name or address at all -- there is no
#      reason to send identity to a third party to build a filter;
#   2. the token keeps working when the saved filter is later run by SOMEBODY
#      ELSE -- a filter with a name baked in is that person's filter forever,
#      which is exactly the bug T1744 exists to prevent ("a rule that names a
#      person breaks when somebody is hired");
#   3. the prompt stays BYTE-IDENTICAL for every user of a table, so the cached
#      prefix is shared across the whole tenant instead of once per person.
#      Substituting a name would have quietly cut the cache hit rate to zero
#      with nothing pointing at the cause (T1753 S6 measured what that costs:
#      $0.231 -> $0.016 on a warm cache).

import os

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from typing import Any, List, Optional

from .ai_gate import require_ai
from .ai_today import today_line   # T2640
from .ai_common import _fetch_schema, visible_fields
from .ai_settings import MODEL_SONNET
from .anthropic_client import call_structured, cached_system, is_configured
from .deps import get_current_user
from .operator_schema import OPERATOR_SCHEMA, normalise_view, vocabulary_block
from .pg import pg_connect
from .router_ai_nlfilter import _stable_system_prompt, _transform, _MAX_QUERY
from .tenant_context import require_table_in_tenant
from .table_reach import require_table_reachable   # T2428 p3
from .user_tokens import TOKENS

from .turn_gates import AI_CALL, turn
router = APIRouter(prefix="/api/ai", tags=["ai"])

_DEFAULT_MODEL = MODEL_SONNET
# T1755 S7-equivalent: bump when the prompt text changes.
# Why, and what pins it: backend/scripts/test_ai_evals.py, section 1.
OPERATOR_PROMPT_VERSION = 1

_MAX_TOKENS = 1500
_EXPLAIN_MAX_TOKENS = 400


def _identity_block():
    """The token vocabulary, taught rather than resolved. See the module header."""
    return (
        "\nTHE PERSON ASKING: when the request says \"my\", \"mine\", \"assigned to me\" "
        "or the equivalent in another language, do NOT guess a name. Put the literal "
        "token " + TOKENS[0] + " in the value; the panel replaces it with the caller "
        "when the filter runs. " + TOKENS[2] + " and " + TOKENS[1] + " also exist for "
        "the display name and the login address. Use a token ONLY on a field that "
        "identifies a person (an assignee, an owner, a collaborator).\n"
    )


def _operator_system(table_name, fields, request=None):
    """Stable half (rules + this table's catalogue + the view vocabulary) carries
    the cache breakpoint; today's date follows it.

    The filter rules come from nl-filter's own prompt builder rather than a copy:
    the two features must offer the model the SAME operators, and the surest way
    to keep that true is to have one of them own the text."""
    stable = (_stable_system_prompt(table_name, fields)
              + vocabulary_block(fields)
              + _identity_block())
    return cached_system(stable,
                         volatile=today_line(request))


def _current_view_block(req, known=None):
    """What the user is looking at RIGHT NOW -- volatile by definition, so it
    never belongs in the cached half. Absent when the caller sends nothing,
    which is the ordinary case for a fresh widget. `known` = the caller's fields: a
    sort on anything else is left out."""
    bits = []
    if (req.currentFilters or "").strip():
        bits.append("Filters currently applied: " + req.currentFilters.strip()[:1500])
    sorts = [s for s in (req.currentSort or [])[:5] if isinstance(s, dict)
             and isinstance(s.get("fieldId"), str) and len(s["fieldId"]) <= 40
             and (known is None or s["fieldId"] in known)]
    if sorts:
        bits.append("Currently sorted by: " + ", ".join(
            "%s%s" % (s["fieldId"], " desc" if s.get("desc") else "") for s in sorts))
    return ("\n".join(bits) + "\n") if bits else ""


class OperatorReq(BaseModel):
    tableId: int
    query: str = ""
    mode: str = "view"                      # "view" | "explain"
    pageId: Optional[str] = None
    widgetId: Optional[str] = None
    currentFilters: Optional[str] = None
    currentSort: Optional[List[Any]] = None


@router.post("/operator", dependencies=[turn(AI_CALL)])
def operator(req: OperatorReq, request: Request = None, current=Depends(get_current_user)):
    """Sentence -> a view the caller may actually be shown.

    Nothing is written here and nothing is saved: the answer is a PROPOSAL the
    client reviews (T1754 contract). "Show" applies it to the session, "Save as
    my filter" and "Add to page" are the client's own calls to routes that
    already exist and already check this user's permissions."""
    require_ai(current, "operator")          # role, kill-switch, daily budget
    require_table_in_tenant(req.tableId, current["tenant_id"])
    require_table_reachable(current, req.tableId)   # T2428 p3
    if not is_configured():
        raise HTTPException(status_code=501, detail="AI not configured (ANTHROPIC_API_KEY missing)")

    explain = str(req.mode or "view").strip().lower() == "explain"
    q = (req.query or "").strip()[:_MAX_QUERY]
    if not explain and len(q) < 2:
        raise HTTPException(status_code=400, detail="Describe what you want to see")

    table_name, fields = _fetch_schema(req.tableId)
    # T1100: the model never sees a field this caller's REAL role may not read,
    # so it can never propose ordering or grouping by one either.
    fields = visible_fields(fields, current, req.tableId)
    if not fields:
        return {"conditions": [], "logicalOperator": "and", "mode": "replace",
                "sort": [], "group": [], "columns": [], "explanation": "",
                "dropped": ["No fields are visible to you on this table"],
                "rawQuery": q}
    by_id = {f["id"]: f for f in fields}
    model = os.environ.get("AI_OPERATOR_MODEL", _DEFAULT_MODEL)

    if explain:
        # S5, the cheap inverse: the same catalogue, the same prompt, asked the
        # other way round. Its own endpoint would be a second place for the
        # field vocabulary to drift.
        view = _current_view_block(req, by_id)
        if not view.strip():
            return {"explanation": "This view shows every row of this table.", "rawQuery": ""}
        text = call_structured(
            model, _operator_system(table_name, fields, request),
            [{"role": "user", "content":
              "Describe, in ONE short sentence in the user's language, what this view shows. "
              "Return only the explanation; leave every other key out.\n" + view}],
            {"type": "object", "required": ["explanation"],
             "properties": {"explanation": {"type": "string"}},
             "additionalProperties": False},
            max_tokens=_EXPLAIN_MAX_TOKENS, service="AI",
            feature="operator", current=current)
        return {"explanation": str(text.get("explanation") or "").strip(), "rawQuery": ""}

    raw = call_structured(
        model, _operator_system(table_name, fields, request),
        [{"role": "user", "content": _current_view_block(req, by_id) + q}],
        OPERATOR_SCHEMA, max_tokens=_MAX_TOKENS, service="AI",
        feature="operator", current=current, strict=False)
    # strict=False: a view we cannot fully honour still beats a 502. The parts
    # that did not survive the schema come back in `dropped` below, where the
    # review shows them -- the user learns which half of their sentence landed,
    # instead of being told the whole thing failed.
    value, schema_errors = raw

    conn = pg_connect(connect_timeout=6)
    try:
        cur = conn.cursor()
        out = normalise_view(
            value, by_id,
            lambda raw_conds: _transform(cur, raw_conds, by_id, current))
    finally:
        conn.close()

    for err in schema_errors[:5]:
        out["dropped"].append("the answer did not fit the expected shape (%s)" % err)
    out["rawQuery"] = q
    return out
