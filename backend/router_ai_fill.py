# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_ai_fill.py -- T81-S5 split: the T24 AI fill-fields endpoint
# (/api/ai/fill-fields) extracted verbatim from router_ai.py, incl. its own
# late imports (re/base64/urllib/validate_write) kept as in the monolith.
# Mounted by router_ai (which carries the /api/ai prefix) -- this router is
# prefix-less so the public paths stay identical.

import os
import json
import time
import threading
import datetime as _dt

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from .public_errors import upstream_error   # T2513
from .ai_settings import MODEL_HAIKU, MODEL_OPUS, MODEL_SONNET
from .anthropic_client import call_messages, cached_system, is_configured
from . import ai_output, ai_fill_jobs as _jobs   # T1753 S2: the one output parser; T1963: what runs, for the screen
from .ai_today import today_line            # T2640: the server's zone, also for the background recompute
from .ai_gate import require_ai              # T1753 S4: the one permission gate
from . import ai_fill_guard as _guard        # T2439 p.3 / T2441 p.3

from .deps import get_current_user
from .row_scope import row_scope_id_clause   # T1744
from .row_access import require_fill_access, require_row_access   # T2371
from .scoped_cache import ScopedTTLCache   # T2448 p5
from .pg import pg_connect, PgError
from .schema_lookup import select_options, option_labels   # T1347
from .tenant_context import require_table_in_tenant
from .router_baserow import _link_display_col

from .ai_common import _fetch_schema, _canon_option   # noqa: F401 -- shared schema cache + option canon (T81-S5)


from .turn_gates import AI_CALL, turn
router = APIRouter()

# ════════════════════════════════════════════════════════════════
# T24 S1 — AI field fill (engine). Attachment/PDF-first, batch-by-source.
#   POST /api/ai/fill-fields  { tableId, rowId, fieldIds, source, prompt }
# Computes values for the requested target fields from a SOURCE in ONE model
# call (batching: a costly document is sent once and yields many fields).
#   - source.kind "attachment": the file from source.field_id is sent to the
#     model as a vision document (PDF) / image block.
#   - source.kind "fields": other column values, referenced as {field_XXXX}
#     placeholders in the prompt, are resolved from the live row and injected.
# S1 has no persisted field_meta config yet, so the caller passes the target
# fieldIds + an inline source + prompt (curl-testable). Each returned value is
# coerced to its target field type and validated through the SAME gate as the
# write path (validate.validate_write); the endpoint RETURNS the values and the
# client PATCHes them via the normal data path (inherits undo / flash / write-
# validation). No link_row output (S5), no auto-trigger (S3).
# Model via AI_FILL_MODEL (vision-capable Sonnet default).
# ════════════════════════════════════════════════════════════════
import re, base64
from typing import Dict, List, Optional
from urllib.request import urlopen, Request
from .validate import validate_write

_FILL_DEFAULT_MODEL = MODEL_SONNET      # vision-capable; override via AI_FILL_MODEL
# T1753 S7 -- prompt version; bump it when the prompt text changes.
# Why, and what pins it: backend/scripts/test_ai_evals.py, section 1.
FILL_PROMPT_VERSION = 2

# T25: user-selectable model TIERS. Config/UI stores only the tier KEY
# (haiku|sonnet|opus); concrete model ids stay server-side (env-overridable).
_FILL_MODEL_TIERS = {
    "haiku":  os.environ.get("AI_FILL_MODEL_HAIKU", MODEL_HAIKU),
    "sonnet": os.environ.get("AI_FILL_MODEL", _FILL_DEFAULT_MODEL),
    "opus":   os.environ.get("AI_FILL_MODEL_OPUS", MODEL_OPUS),
}


def _fill_resolve_model(tier, cfg_tiers=None):
    """Model tier -> concrete model id. The request tier wins; else, in config
    mode, a tier ALL target configs agree on; else the sonnet default. Only
    whitelisted tier keys are accepted -- never raw model strings from the
    client."""
    t = str(tier or "").strip().lower()
    if t:
        if t not in _FILL_MODEL_TIERS:
            raise HTTPException(status_code=400,
                                detail="model must be one of: haiku, sonnet, opus")
        return _FILL_MODEL_TIERS[t]
    ct = {str(x).strip().lower() for x in (cfg_tiers or []) if x}
    if len(ct) == 1:
        only = next(iter(ct))
        if only in _FILL_MODEL_TIERS:
            return _FILL_MODEL_TIERS[only]
    return _FILL_MODEL_TIERS["sonnet"]
_FILL_MAX_TOKENS = 1500
_FILL_TIMEOUT = 120
_FILL_MAX_FIELDS = 25
_FILL_MAX_PROMPT = 4000
_FILL_MAX_FILE_BYTES = 25 * 1024 * 1024
_FILL_IMAGE_MIMES = {"image/jpeg", "image/png", "image/gif", "image/webp"}
_FILL_MIME_ALIAS = {"image/jpg": "image/jpeg", "image/pjpeg": "image/jpeg"}   # T2428 p4: accepted elsewhere
_FILL_TEXT_MODELS = {"textfield", "longtextfield", "emailfield", "urlfield", "phonenumberfield"}
# T25: extraction adds multi-select and link_row targets. Link output is guarded
# (T24 S5 rule): the model only ever picks from an enumerated candidate list and
# labels are strictly resolved to REAL row ids server-side -- an unmatched label
# is an error, never a write.
_FILL_SUPPORTED_MODELS = _FILL_TEXT_MODELS | {
    "numberfield", "datefield", "singleselectfield",
    "multipleselectfield", "linkrowfield",
}
# m2m models have no physical column in database_table_X (junction tables), so
# they can never be read by _fill_read_row -- {field_XXXX} placeholders that
# reference them resolve to "" instead of crashing the row SELECT.
_FILL_M2M_MODELS = {"linkrowfield", "multipleselectfield", "multiplecollaboratorsfield"}
_FILL_LINK_CANDIDATES_CAP = 200
_FILL_PLACEHOLDER_RE = re.compile(r"\{(field_\d+)\}")
_FILL_NAME_RE = re.compile(r"^[A-Za-z0-9_.\-]{6,400}$")


def _fill_fetch_file(name):
    """Fetch a Baserow user file by its internal name (public media URL, same as
    router_thumbnail -- no auth). Returns raw bytes; 422/502 on problems."""
    name = str(name or "")
    if ".." in name or not _FILL_NAME_RE.match(name):
        raise HTTPException(status_code=422, detail="AI fill: invalid attachment file name")
    # T2428 p4: the INTERNAL url + Host header, as router_files does -- the public one fails on self-hosted behind a proxy
    from .router_baserow import _br_internal_url
    from .baserow_client import br_host_headers
    req = Request(_br_internal_url().rstrip("/") + "/media/user_files/" + name,
                  headers=br_host_headers(**{"User-Agent": "edablo/1.0"}))
    try:
        with urlopen(req, timeout=30) as resp:
            data = resp.read(_FILL_MAX_FILE_BYTES + 1)
    except Exception as e:
        raise upstream_error(e, "AI fill: could not fetch attachment", "router_ai_fill.fetch_file")
    if len(data) > _FILL_MAX_FILE_BYTES:
        raise HTTPException(status_code=422, detail="AI fill: attachment too large (>25 MB)")
    return data


def _fill_source_block(file_obj):
    """Anthropic content block for a Baserow file object {name, mime_type, ...}:
    a document block for PDF, an image block for supported image types."""
    name = file_obj.get("name")
    mime = (file_obj.get("mime_type") or "").lower()
    mime = _FILL_MIME_ALIAS.get(mime, mime)
    b64 = base64.b64encode(_fill_fetch_file(name)).decode("ascii")
    if mime == "application/pdf" or str(name).lower().endswith(".pdf"):
        return {"type": "document",
                "source": {"type": "base64", "media_type": "application/pdf", "data": b64}}
    if mime in _FILL_IMAGE_MIMES:
        return {"type": "image",
                "source": {"type": "base64", "media_type": mime, "data": b64}}
    raise HTTPException(status_code=422,
                        detail="AI fill: unsupported attachment type '" + (mime or "?") + "' (S1: PDF or image)")


def _fill_read_row(cur, tid, row_id, fids):
    """Read raw values of the given field db-ids from one row. {fid: raw}. 404 if missing."""
    tid = int(tid)
    fids = [int(x) for x in fids]
    cols = ['"field_%d"' % fid for fid in fids]
    select = "id" + "".join(", " + c for c in cols)
    cur.execute('SELECT %s FROM "database_table_%d" WHERE id=%%s AND NOT trashed' % (select, tid), (row_id,))
    r = cur.fetchone()
    if not r:
        raise HTTPException(status_code=404, detail="AI fill: row %s not found in table %d" % (row_id, tid))
    return {fid: r[i + 1] for i, fid in enumerate(fids)}


def _fill_render_value(cur, field, raw):
    """Render a referenced field's stored value to text for prompt injection."""
    if raw is None:
        return ""
    if field["model"] == "singleselectfield":
        try:
            return option_labels(cur, [int(raw)]).get(int(raw)) or ""   # T1347
        except Exception:
            return ""
    if isinstance(raw, (dict, list)):
        return json.dumps(raw, ensure_ascii=False)
    return str(raw)


def _fill_resolve_prompt(cur, prompt, by_key, row_vals):
    def sub(m):
        f = by_key.get(m.group(1))
        if not f:
            return m.group(0)
        return _fill_render_value(cur, f, row_vals.get(f["fid"]))
    return _FILL_PLACEHOLDER_RE.sub(sub, prompt or "")


def _fill_kind_label(f):
    m = f["model"]
    if m == "numberfield":
        return "number"
    if m == "datefield":
        return "date"
    if m == "singleselectfield":
        return "single-select"
    if m == "multipleselectfield":
        return "multi-select"
    if m == "linkrowfield":
        return "link"
    return "text"


def _fill_target_catalog(targets, instructions=None, link_labels=None, link_trunc=None):
    lines = []
    for f in targets:
        kind = _fill_kind_label(f)
        line = '- ' + f["id"] + ' "' + f["title"] + '" type=' + kind
        if kind == "single-select":
            line += '; pick EXACTLY ONE label (verbatim) or null: ' + ", ".join(f.get("options") or [])
        elif kind == "multi-select":
            line += '; JSON array of zero or more labels (verbatim): ' + ", ".join(f.get("options") or [])
        elif kind == "link":
            cands = (link_labels or {}).get(f["id"]) or []
            line += '; JSON array of zero or more labels picked VERBATIM from: ' + ", ".join(cands)
            if (link_trunc or {}).get(f["id"]):
                line += ' (candidate list truncated to first %d rows)' % _FILL_LINK_CANDIDATES_CAP
        elif kind == "date":
            line += ('; ISO 8601 datetime YYYY-MM-DDTHH:MM:SS' if f.get("_include_time")
                     else '; ISO 8601 date YYYY-MM-DD')
        instr = (instructions or {}).get(f["id"])    # T24: per-field config prompt
        if isinstance(instr, str) and instr.strip():
            line += '; instruction: ' + instr.strip()
        lines.append(line)
    return "\n".join(lines)


def _fill_system_prompt():
    """T1753 S6: stable rules first (cached), today's date after the breakpoint.
    See router_ai_nlfilter._system_prompt for why the date cannot stay inside
    the cached prefix."""
    return cached_system(_fill_stable_prompt(),
                         volatile=today_line())


def _fill_stable_prompt():
    return (
        "You compute values for specific fields of ONE database row in a business panel.\n"
        "You are given a source (an attached document/image and/or contextual field values) and a "
        "list of target fields. Read the source and determine each target field's value.\n\n"
        "Respond with ONLY a JSON object, no prose and no markdown code fences:\n"
        '{ "field_XXXX": <value>, ... } -- one key per target field id.\n\n'
        "Value rules by field type:\n"
        "- text: a plain string; null if the source does not contain it.\n"
        "- number: a plain JSON number (digits, at most one dot for decimals, optional minus; NO "
        "thousands separators, NO currency symbol, NO spaces); null if unknown.\n"
        "- date: an ISO 8601 string in the format stated for that field; null if unknown.\n"
        "- single-select: copy EXACTLY ONE option label from that field's allowed list (same spelling "
        "and case); null if none applies.\n"
        "- multi-select: a JSON array of option labels copied verbatim from that field's allowed list; "
        "[] or null if none apply.\n"
        "- link: a JSON array of labels copied VERBATIM from that field's allowed list (each label "
        "identifies an existing linked record); [] or null if none apply. NEVER output a label that is "
        "not in the list, even if the source suggests one.\n"
        "Never invent a value you cannot support from the source -- use null. Do not add keys that are "
        "not in the target list.\n"
    )


# T1753 S2: one of five copies of one parser; ai_output.parse_json_object is it now.


def _fill_iso_date(s, include_time):
    s = str(s).strip()
    try:
        if include_time:
            _dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
            return s
        _dt.date.fromisoformat(s[:10])
        return s[:10]
    except Exception:
        return None


def _fill_coerce(field, raw, id_map):
    """Coerce one model value to the PATCH shape for this field type.
    Returns (status, value, disp): status in {'value','null','error'}; disp is a
    human-readable rendering of an accepted value (for suggestion UIs), None
    otherwise. id_map = option label -> option id (selects) or lowercased
    candidate label -> row id (link_row)."""
    model = field["model"]
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return ("null", None, None)
    if isinstance(raw, list) and not raw:
        return ("null", None, None)
    if model in _FILL_TEXT_MODELS:
        return ("value", str(raw), str(raw))
    if model == "numberfield":
        try:
            n = float(str(raw).strip())
        except ValueError:   # T1300: str() never fails, float() of a string fails only as ValueError
            return ("error", "not a number: %r" % (raw,), None)
        v = int(n) if n == int(n) else n
        return ("value", v, str(v))
    if model == "datefield":
        iso = _fill_iso_date(raw, field.get("_include_time", False))
        if iso is None:
            return ("error", "not an ISO date: %r" % (raw,), None)
        return ("value", iso, iso)
    if model == "singleselectfield":
        canon = _canon_option(raw, field.get("options") or [])
        if canon is None:
            return ("error", "not an allowed option: %r" % (raw,), None)
        oid = (id_map or {}).get(canon)
        if oid is None:
            return ("error", "option id not found for %r" % (canon,), None)
        return ("value", {"id": oid}, canon)
    if model == "multipleselectfield":
        items = raw if isinstance(raw, list) else [raw]
        out, labels = [], []
        for it in items:
            canon = _canon_option(it, field.get("options") or [])
            if canon is None:
                return ("error", "not an allowed option: %r" % (it,), None)
            oid = (id_map or {}).get(canon)
            if oid is None:
                return ("error", "option id not found for %r" % (canon,), None)
            if not any(o["id"] == oid for o in out):
                out.append({"id": oid})
                labels.append(canon)
        if not out:
            return ("null", None, None)
        return ("value", out, ", ".join(labels))
    if model == "linkrowfield":
        items = raw if isinstance(raw, list) else [raw]
        ids, labels = [], []
        for it in items:
            key = str(it).strip().lower()
            rid = (id_map or {}).get(key)
            if rid is None:
                return ("error", "no linked row matches label %r" % (it,), None)
            if rid not in ids:
                ids.append(rid)
                labels.append(str(it).strip())
        if not ids:
            return ("null", None, None)
        return ("value", ids, ", ".join(labels))
    return ("error", "unsupported target type", None)


class FillSource(BaseModel):
    kind: str
    field_id: Optional[str] = None


class FillFieldsReq(BaseModel):
    tableId: int
    rowId: int
    fieldIds: List[str] = []
    source: Optional[FillSource] = None    # T24: None == config mode (per-field ai_fill)
    prompt: str = ""
    # T25: inline per-field extraction instructions ("what to extract" labels
    # from the WCP AI Extract mapping), keyed field_XXXX. Inline mode only --
    # config mode reads per-field prompts from field_meta.ai_fill instead.
    instructions: Optional[Dict[str, str]] = None
    # T25: model tier key (haiku|sonnet|opus); empty/None -> config tiers or
    # the sonnet default. Whitelisted server-side in _fill_resolve_model.
    model: Optional[str] = None
    pageId: Optional[str] = None; widgetId: Optional[str] = None; recordTableId: Optional[str] = None   # T2439 p.3: the view an inline extraction comes from


@router.post("/fill-fields", dependencies=[turn(AI_CALL)])
def fill_fields(req: FillFieldsReq, current=Depends(get_current_user)):
    require_table_in_tenant(req.tableId, current["tenant_id"])
    require_fill_access(current, req, _FILL_PLACEHOLDER_RE)   # T2371: row rule + hidden fields
    if req.source is None: _guard.require_config_sources(current, req)   # T2717: as the recompute does
    built = _guard.authorize_fill(current, req)   # T2439 p.3: rate limit; a non-designer's inline request is rebuilt from the view's config
    if built is not req:
        require_fill_access(current, built, _FILL_PLACEHOLDER_RE); req = built   # the rebuilt request reads what the config names
    return run_fill(req, current)


def run_fill(req: FillFieldsReq, current):
    # T1753 S4/S5: role, kill-switch, budget. Necessary, NOT sufficient -- the
    # per-field `ai_fill` opt-in below is the real gate and is unchanged.
    require_ai(current, "fill-fields")
    if not is_configured():
        raise HTTPException(status_code=501, detail="AI not configured (ANTHROPIC_API_KEY missing)")

    # T24: two modes. Inline (S1) -- caller passes source + prompt directly.
    # Config -- req.source is None, server reads each target's persisted ai_fill
    # overlay (source + per-field prompt). The client batches by source: every
    # target in one call MUST resolve to the same source signature (else 400 --
    # "fill one source at a time"). Per-field config prompts are folded into the
    # target catalog as instructions and are NEVER returned to the client.
    config_mode = req.source is None

    table_name, fields = _fetch_schema(req.tableId)
    by_key = {f["id"]: f for f in fields}

    if config_mode:
        from .permissions import _field_meta_fields    # local import: avoid circular
        meta = _field_meta_fields(req.tableId, current["tenant_id"]) or {}
        explicit = [str(x).strip() for x in (req.fieldIds or []) if str(x).strip()]
        if explicit:
            target_ids = explicit
        else:
            hide = _guard.unreadable_cols(current, req.tableId)   # T2461: "all" = all this role may see
            target_ids = [k for k, e in meta.items() if k not in hide
                          and isinstance(e.get("ai_fill"), dict) and e["ai_fill"].get("enabled") is True]
        if not target_ids:
            raise HTTPException(status_code=400, detail="No fields have AI fill enabled on this table")
    else:
        meta = {}
        target_ids = [str(x).strip() for x in (req.fieldIds or []) if str(x).strip()]
        if not target_ids:
            raise HTTPException(status_code=400, detail="fieldIds is required for inline mode")
    if len(target_ids) > _FILL_MAX_FIELDS:
        raise HTTPException(status_code=400, detail="Too many target fields (max %d)" % _FILL_MAX_FIELDS)

    targets = []
    for fid_str in target_ids:
        f = by_key.get(fid_str)
        if not f:
            raise HTTPException(status_code=400, detail="Unknown field id: " + fid_str)
        if f["model"] not in _FILL_SUPPORTED_MODELS:
            raise HTTPException(status_code=422,
                detail="AI fill does not support target '%s' (type %s); supported: text / long text / number / date / single-select" % (f["title"], f["uidt"]))
        targets.append(f)

    # Resolve the (single) source + per-field prompts.
    global_prompt = ""
    perfield_raw = {}
    if config_mode:
        sigs = set()
        for f in targets:
            af = meta.get(f["id"], {}).get("ai_fill")
            if not isinstance(af, dict) or af.get("enabled") is not True:
                raise HTTPException(status_code=400, detail="Field '%s' has no AI fill enabled" % f["title"])
            src = af.get("source") or {}
            skind = str(src.get("kind") or "").strip().lower()
            if skind not in ("attachment", "fields"):
                raise HTTPException(status_code=400, detail="Field '%s' has no valid AI source configured" % f["title"])
            sfid = (src.get("field_id") or "").strip() if skind == "attachment" else None
            sigs.add((skind, sfid))
            p = af.get("prompt")
            if isinstance(p, str) and p.strip():
                perfield_raw[f["id"]] = p[:_FILL_MAX_PROMPT]
        if len(sigs) > 1:
            raise HTTPException(status_code=400, detail="Selected fields use different AI sources; fill one source at a time")
        kind, source_field_id = next(iter(sigs))
    else:
        kind = (req.source.kind or "").strip().lower()
        if kind not in ("attachment", "fields"):
            raise HTTPException(status_code=400, detail="source.kind must be 'attachment' or 'fields'")
        source_field_id = (req.source.field_id or "").strip() if kind == "attachment" else None
        global_prompt = (req.prompt or "")[:_FILL_MAX_PROMPT]
        # T25: inline per-field instructions (extraction labels). Only keys that
        # are actual targets count; folded into the target catalog exactly like
        # config-mode per-field prompts.
        _tset = {t["id"] for t in targets}
        for k, v in (req.instructions or {}).items():
            if isinstance(v, str) and v.strip() and str(k) in _tset:
                perfield_raw[str(k)] = v.strip()[:_FILL_MAX_PROMPT]

    attach_fid = None
    if kind == "attachment":
        sf = by_key.get(source_field_id or "")
        if not sf or sf["model"] != "filefield":
            raise HTTPException(status_code=400, detail="AI source must reference an attachment field for kind=attachment")
        attach_fid = sf["fid"]

    ph_keys = set(_FILL_PLACEHOLDER_RE.findall(global_prompt))
    for _p in perfield_raw.values():
        ph_keys |= set(_FILL_PLACEHOLDER_RE.findall(_p))
    # m2m fields (link / multi-select / collaborators) have no physical column;
    # a placeholder that names one resolves to "" instead of breaking the SELECT.
    ph_fids = [by_key[k]["fid"] for k in ph_keys
               if k in by_key and by_key[k]["model"] not in _FILL_M2M_MODELS]
    ss_id_maps = {}
    link_labels, link_maps, link_trunc = {}, {}, {}
    # Source-table field_meta: needed by _link_display_col (T22 displayFieldId
    # parity for candidate labels). Config mode already has it; inline mode
    # fetches it only when a link target is present.
    if config_mode:
        fm_src = meta
    elif any(t["model"] == "linkrowfield" for t in targets):
        from .permissions import _field_meta_fields as _fmf
        fm_src = _fmf(req.tableId, current["tenant_id"]) or {}
    else:
        fm_src = {}

    conn = pg_connect(connect_timeout=8)
    try:
        cur = conn.cursor()
        for f in targets:
            if f["model"] == "datefield":
                cur.execute("SELECT date_include_time FROM database_datefield WHERE field_ptr_id=%s", (f["fid"],))
                rr = cur.fetchone()
                f["_include_time"] = bool(rr[0]) if rr else False
            elif f["model"] in ("singleselectfield", "multipleselectfield"):
                rows = [(i, v) for i, v, _c in select_options(cur, f["fid"])]   # T1347
                f["options"] = [v for (_i, v) in rows]
                ss_id_maps[f["id"]] = {v: i for (i, v) in rows}
            elif f["model"] == "linkrowfield":
                ltid = f.get("link_table_id")
                if not ltid:
                    raise HTTPException(status_code=422,
                        detail="AI fill: link field '%s' has no target table" % f["title"])
                dcol, _ovr = _link_display_col(cur, ltid, f["fid"], fm_src)
                if not dcol:
                    raise HTTPException(status_code=422,
                        detail="AI fill: linked table of '%s' has no primary field" % f["title"])
                _guard.check_link_target(current, ltid, dcol)   # T2439 p.3: hidden table / unreadable label column
                # T1744: these labels reach the LLM prompt -- the list IS a disclosure of those rows. T2161 pt 3: id + label only = a picker's read.
                from .widget_scope import picker_current
                _rs_sql, _rs_par = row_scope_id_clause(cur, int(ltid), picker_current(current))
                _pk_sql, _pk_par = _guard.picker_limits(cur, current, req, f["fid"])   # T2717: the field's limit view and link filter
                cur.execute('SELECT id, "%s" FROM "database_table_%d" WHERE NOT trashed%s%s'
                            ' ORDER BY "order" ASC LIMIT %d'
                            % (dcol, int(ltid), _rs_sql, _pk_sql or "", _FILL_LINK_CANDIDATES_CAP + 1), [*_rs_par, *_pk_par])
                rows = cur.fetchall()
                link_trunc[f["id"]] = len(rows) > _FILL_LINK_CANDIDATES_CAP
                rows = rows[:_FILL_LINK_CANDIDATES_CAP]
                labels, lmap = [], {}
                for rid, val in rows:
                    s = ("" if val is None else str(val)).strip()
                    if not s:
                        continue
                    labels.append(s)
                    lmap.setdefault(s.lower(), int(rid))
                link_labels[f["id"]] = labels
                link_maps[f["id"]] = lmap
        read_fids = list({int(x) for x in (([attach_fid] if attach_fid else []) + ph_fids)})
        if read_fids:
            row_vals = _fill_read_row(cur, req.tableId, req.rowId, read_fids)
        else:
            cur.execute('SELECT 1 FROM "database_table_%d" WHERE id=%%s AND NOT trashed' % int(req.tableId), (req.rowId,))
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="AI fill: row %s not found" % req.rowId)
            row_vals = {}
        resolved_global = _fill_resolve_prompt(cur, global_prompt, by_key, row_vals)
        resolved_perfield = {k: _fill_resolve_prompt(cur, v, by_key, row_vals)
                             for k, v in perfield_raw.items()}
    finally:
        conn.close()

    catalog = _fill_target_catalog(targets, resolved_perfield, link_labels, link_trunc)
    preamble = (resolved_global + "\n\n") if (not config_mode and resolved_global.strip()) else ""
    instr = preamble + "TARGET FIELDS:\n" + catalog
    if kind == "attachment":
        fobj = row_vals.get(attach_fid)
        if isinstance(fobj, str):
            try:
                fobj = json.loads(fobj)
            except Exception:
                fobj = None
        if not isinstance(fobj, list) or not fobj:
            raise HTTPException(status_code=422, detail="AI fill: attachment field is empty on this row")
        user_content = [_fill_source_block(fobj[0]), {"type": "text", "text": instr}]
    else:
        user_content = instr

    cfg_tiers = None
    if config_mode:
        cfg_tiers = [((meta.get(t["id"]) or {}).get("ai_fill") or {}).get("model")
                     for t in targets]
    model = _fill_resolve_model(req.model, cfg_tiers)
    text = call_messages(model, _fill_system_prompt(),
                         [{"role": "user", "content": user_content}],
                         max_tokens=_FILL_MAX_TOKENS, timeout=_FILL_TIMEOUT, service="AI",
                         feature="fill-fields", current=current)   # T1753 S3
    parsed = ai_output.parse_json_object(text)

    values, labels_out, errors, nulls = {}, {}, {}, []
    for f in targets:
        key = f["id"]
        if key not in parsed:
            nulls.append(key)
            continue
        id_map = link_maps.get(key) if f["model"] == "linkrowfield" else ss_id_maps.get(key)
        status, val, disp = _fill_coerce(f, parsed.get(key), id_map)
        if status == "value":
            values[key] = val
            labels_out[key] = disp
        elif status == "null":
            nulls.append(key)
        else:
            errors[key] = val

    if values:
        title_of = {k: by_key[k]["title"] for k in values}
        from .permissions import effective_roles as _eff_roles   # local like its siblings (cycle). T1758: the default is "no role", which matches only '*' rules -- fail-closed but wrong unseen
        verr = validate_write(req.tableId, {title_of[k]: v for k, v in values.items()}, current["tenant_id"], req.rowId, roles=_eff_roles(current), current=current)   # T1758: judged as the PERSON whose session this runs in
        if verr:
            key_of_title = {t: k for k, t in title_of.items()}
            for title, msg in verr.items():
                k = key_of_title.get(title)
                if k:
                    errors[k] = msg
                    values.pop(k, None)
                    labels_out.pop(k, None)

    # labels = human-readable rendering of each accepted value (suggestion UIs
    # show these; the PATCH shapes in `values` stay id-based and rename-safe).
    return {"values": values, "labels": labels_out, "provenance": "ai",
            "errors": errors, "nulls": nulls, "model": model}


# ════════════════════════════════════════════════════════════════
# T24 S3 -- auto-trigger: recompute_on_source_change.
# Fire-and-forget entry point called from the panel write paths
# (router_baserow: single PATCH / bulk-patch / create_row_core) AFTER a
# successful write. If a written field is the SOURCE of any enabled ai_fill
# config with recompute_on_source_change=true (attachment kind: the source
# field itself; fields kind: any {field_XXXX} the prompt references), the
# affected TARGET fields are recomputed through the SAME engine (fill_fields,
# config mode) and written back as the acting user.
#
# Guards (spec: idempotency + no-clobber):
#  - no-clobber: a target is written only when its cell is EMPTY or carries
#    the AI provenance flag; fields written in the TRIGGERING request count as
#    human-touched and are excluded outright (their provenance clear may not
#    have committed yet -- never race it).
#  - role gate: targets the acting user cannot edit (editRoles) are dropped.
#  - debounce: one job per (table, row, source signature) per 15 s window.
#  - loop safety: the write-back goes straight to Baserow REST (_br_as_user),
#    NOT through the panel PATCH endpoint, so it can never re-enter the hook.
#  - attachment source cleared (file removed) -> no recompute.
# Best-effort throughout: a failure here must never break the user's edit.
# Auto writes are audited with source="ai_fill".
# ════════════════════════════════════════════════════════════════
_RECOMPUTE_DEBOUNCE_S = 15
_recompute_lock = threading.Lock()
_recompute_last = {}   # (tid, row_id, sig) -> time.monotonic()


def _fill_prov_flags(tenant, tid, row_id, fids):
    """Subset of the given field db-ids currently flagged AI-computed."""
    if not fids:
        return set()
    try:
        conn = pg_connect(connect_timeout=5)
        try:
            cur = conn.cursor()
            cur.execute(
                "SELECT field_id FROM panel.ai_provenance "
                "WHERE tenant_id=%s AND table_id=%s AND row_id=%s AND field_id = ANY(%s)",
                (tenant, int(tid), int(row_id), [int(x) for x in fids]))
            return {r[0] for r in cur.fetchall()}
        finally:
            conn.close()
    except (PgError, HTTPException, RuntimeError, OSError):   # T1300: the database refused (pool/connection) -- a code defect no longer reads as "not AI-filled"
        return set()


def _fill_prov_set(tenant, tid, row_id, fids):
    """Best-effort upsert of the AI provenance flag (mirror of router_ai's
    set endpoint; inlined here because router_ai includes this module --
    importing back would be circular)."""
    try:
        conn = pg_connect(connect_timeout=5)
        try:
            cur = conn.cursor()
            cur.execute("CREATE SCHEMA IF NOT EXISTS panel")
            cur.execute(
                "CREATE TABLE IF NOT EXISTS panel.ai_provenance ("
                "  tenant_id  TEXT        NOT NULL,"
                "  table_id   INTEGER     NOT NULL,"
                "  row_id     INTEGER     NOT NULL,"
                "  field_id   INTEGER     NOT NULL,"
                "  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),"
                "  PRIMARY KEY (tenant_id, table_id, row_id, field_id))")
            for fid in fids:
                cur.execute(
                    "INSERT INTO panel.ai_provenance (tenant_id, table_id, row_id, field_id) "
                    "VALUES (%s,%s,%s,%s) "
                    "ON CONFLICT (tenant_id, table_id, row_id, field_id) "
                    "DO UPDATE SET created_at = now()",
                    (tenant, int(tid), int(row_id), int(fid)))
            conn.commit()
        finally:
            conn.close()
    except Exception:
        pass


def _widget_envelope(w):
    """The v2 data envelope a widget reads through, or None. An enveloped data
    widget IS the envelope (top-level `shared`); master-detail nests one under
    config.envelope. Mirrors occurrences._envelope -- same trap, same shape."""
    if isinstance(w.get("shared"), dict):
        return w
    cfg = w.get("config")
    env = cfg.get("envelope") if isinstance(cfg, dict) else None
    if isinstance(env, dict) and isinstance(env.get("shared"), dict):
        return env
    return None


def _widget_table_id(w):
    """Table id of a widget: shared.tableId (v2 envelope, master-detail one
    level down) or the flat config/widget key. None for non-data widgets."""
    env = _widget_envelope(w)
    if env is not None and env["shared"].get("tableId") is not None:
        return env["shared"].get("tableId")
    cfg = w.get("config")
    if isinstance(cfg, dict) and cfg.get("tableId") is not None:
        return cfg.get("tableId")
    return w.get("tableId")


def _widget_views(w):
    """The view list the widget renders from -- its own, or the nested
    envelope's (master-detail). [] when it has none."""
    views = w.get("views")
    if not isinstance(views, list):
        env = _widget_envelope(w)
        views = env.get("views") if env is not None else None
    return views if isinstance(views, list) else []


def _same_table(src, tid):
    try:
        return src is not None and int(src) == int(tid)
    except (TypeError, ValueError):
        return False


_VIEW_SPEC_TTL = 45.0
_view_spec_cache = ScopedTTLCache('ai_fill_view_specs', _VIEW_SPEC_TTL, maxsize=1000)   # T2448 p5: (tenant, tid) -> [spec, ...]


def _view_extract_specs(tenant, tid):
    """T25 auto: collect view-level aiExtract configs with auto=true for this
    table from the tenant's page configs (live namespace of THIS backend's
    data root). Plain file scan with a short TTL cache; handles the v2 envelope
    (widget.views[].typeConfig.aiExtract) and legacy flat widgets
    (widget.aiExtract). Best-effort: unreadable files are skipped.

    T713: descent goes through pageconfig_schema.iter_widgets, and the table id
    is read from the v2 ENVELOPE as well as the flat key. This used to walk
    `cfg["widgets"]` only -- the legacy flat list -- so a v3 page (every page
    created since T44 starts as v3) contributed nothing and Auto-run could not
    fire on any page authored today. Measured on the sandbox: the identical
    aiExtract block yielded 0 specs inside a v3 page and 1 spec inside a flat
    one. Same class as T700's master-detail miss: a private descent that fell
    behind the page schema, next to an iter_widgets that already knew better."""
    key = (tenant, int(tid))
    hit = _view_spec_cache.get(key)
    if hit is not None:
        return hit
    specs = []
    try:
        from .tenant_paths import page_configs_dir
        from .pageconfig_schema import iter_widgets
        d = page_configs_dir(tenant)
        for name in (os.listdir(d) if os.path.isdir(d) else []):
            if not name.endswith(".json"):
                continue
            try:
                with open(os.path.join(d, name), encoding="utf-8") as f:
                    cfg = json.load(f)
            except Exception:
                continue
            for w in iter_widgets(cfg):
                if not isinstance(w, dict):
                    continue
                if not _same_table(_widget_table_id(w), tid):
                    continue
                cands = []
                for v in _widget_views(w):
                    if isinstance(v, dict) and isinstance(v.get("typeConfig"), dict) \
                            and isinstance(v["typeConfig"].get("aiExtract"), dict):
                        cands.append((str(v.get("viewId") or v.get("id") or ""),
                                      v["typeConfig"]["aiExtract"]))
                if isinstance(w.get("aiExtract"), dict):   # legacy flat widget
                    cands.append(("flat", w["aiExtract"]))
                for vid, ax in cands:
                    if ax.get("auto") is not True:
                        continue
                    mapping = [m for m in (ax.get("mapping") or [])
                               if isinstance(m, dict) and m.get("fieldId")
                               and str(m.get("label") or "").strip()]
                    if not mapping:
                        continue
                    kind = "fields" if ax.get("sourceKind") == "fields" else "attachment"
                    sfid = str(ax.get("sourceFieldId") or "").strip()
                    ctx = [str(x) for x in (ax.get("contextFieldIds") or []) if x]
                    if kind == "attachment" and not sfid:
                        continue
                    if kind == "fields" and not ctx:
                        continue
                    specs.append({
                        "sig": "viewx|%s|%s|%s" % (name[:-5], w.get("id") or "", vid),
                        "kind": kind, "src_fid": sfid, "ctx": ctx, "mapping": mapping,
                        "model": (str(ax.get("model") or "").strip().lower() or None),
                    })
    except Exception as e:
        print(f"[AI-FILL] view-spec scan failed (tenant={tenant} table={tid}): {e}")
    return _view_spec_cache.put(key, specs)


def maybe_recompute_on_source_change(current, tid, row_id, written_titles):
    """Detection + (when triggered) the recompute job. Cheap when nothing is
    configured: one field_meta read, zero PG/model work."""
    try:
        tid = int(tid)
        row_id = int(row_id)
        tenant = (current or {}).get("tenant_id")
        if not tenant or not row_id:
            return
        from .permissions import _field_meta_fields
        meta = _field_meta_fields(tid, tenant) or {}
        cfgs = {}
        for key, entry in meta.items():
            af = entry.get("ai_fill") if isinstance(entry, dict) else None
            if (isinstance(af, dict) and af.get("enabled") is True
                    and af.get("recompute_on_source_change") is True):
                cfgs[key] = af
        vspecs = _view_extract_specs(tenant, tid)
        if not cfgs and not vspecs:
            return
        # written_titles=None (the recompute-check endpoint without a field
        # list) is a WILDCARD: every configured source counts as changed.
        written = None
        if written_titles is not None:
            from .router_baserow import _field_title_to_col
            t2c = _field_title_to_col(tid)
            written = set()
            for t in (written_titles or []):
                c = t2c.get(t)
                if isinstance(c, str) and c.startswith("field_"):
                    written.add(c)
            if not written:
                return
        groups = {}   # sig -> {targets, kind, src_fid}
        for key, af in cfgs.items():
            src = af.get("source") or {}
            kind = str(src.get("kind") or "").strip().lower()
            if kind == "attachment":
                sfid = (src.get("field_id") or "").strip()
                watched = {sfid} if sfid else set()
                sig = "attachment|" + sfid
            elif kind == "fields":
                watched = set(_FILL_PLACEHOLDER_RE.findall(af.get("prompt") or ""))
                sig = "fields|" + ",".join(sorted(watched))
            else:
                continue
            if written is not None and not (watched & written):
                continue
            g = groups.setdefault(sig, {"targets": [], "kind": kind,
                                        "src_fid": (src.get("field_id") or "").strip()})
            g["targets"].append(key)
        # T25 auto: view-level AI Extract configs with auto=true.
        for spec in vspecs:
            watched = ({spec["src_fid"]} if spec["kind"] == "attachment"
                       else set(spec["ctx"]))
            watched.discard("")
            if not watched:
                continue
            if written is not None and not (watched & written):
                continue
            groups[spec["sig"]] = {"targets": [m["fieldId"] for m in spec["mapping"]],
                                   "kind": spec["kind"], "src_fid": spec["src_fid"],
                                   "spec": spec}
        if not groups:
            return
        now = time.monotonic()
        run = {}
        with _recompute_lock:
            if len(_recompute_last) > 5000:   # T2428 p7: drop the entries past their debounce window
                for _k in [k2 for k2, t0 in _recompute_last.items() if now - t0 >= _RECOMPUTE_DEBOUNCE_S]:
                    _recompute_last.pop(_k, None)
            for sig, g in groups.items():
                k = (tid, row_id, sig)
                if now - _recompute_last.get(k, 0.0) < _RECOMPUTE_DEBOUNCE_S:
                    continue
                _recompute_last[k] = now
                run[sig] = g
        if run:
            _recompute_job(current, tid, row_id, run, written)
    except Exception as e:
        print(f"[AI-FILL] recompute detect skipped (table={tid} row={row_id}): {e}")


def _recompute_job(current, tid, row_id, groups, written_keys, force=False, settle=1.5):
    tenant = current.get("tenant_id")   # force: the Recompute button (T1963) -- a person asked, so a hand-typed value is no bar
    time.sleep(settle)   # let the triggering write settle / coalesce bursts
    from .router_baserow import get_table_data, _br_as_user
    from .audit import log_change
    from .permissions_common import refuse_unreadable   # T1422 (this file sits ON its size cap)
    try:
        r = get_table_data(table_id=str(tid), limit=1, row_id=row_id,
                           pageId=None, widgetId=None, current=current)
        b = r.body
        if isinstance(b, (bytes, bytearray)):
            b = b.decode("utf-8")
        lst = json.loads(b).get("list", [])
        old = lst[0] if lst else {}
    except Exception:
        old = {}
    _tname, fields = _fetch_schema(tid)
    title_of = {f["id"]: f["title"] for f in fields}
    fid_of = {f["id"]: f["fid"] for f in fields}
    try:
        blocked = _guard.unwritable_cols(current, tid); unreadable = _guard.unreadable_cols(current, tid)   # T2441 p.3: roleAccess too, not only editRoles
    except Exception: refuse_unreadable('router_ai_fill.edit_roles', tid=tid)   # T1422: was blocked=set()

    _is_empty = _jobs._empty
    for sig, g in groups.items():
        _run_keys, _wrote, _err = [], [], None   # T1963: begin/end around each model call
        try:
            if _guard.group_reads(tenant, tid, g) & unreadable:
                continue   # T2441 p.3: a source the role may not read is not read on its behalf
            if g["kind"] == "attachment":   # attachment source cleared -> nothing to read, skip.
                st = title_of.get(g.get("src_fid") or "")
                if st is None or _is_empty(old.get(st)):
                    continue
            empty_keys, nonempty_keys = [], []
            for key in g["targets"]:
                if (written_keys and key in written_keys) or key in blocked or key not in title_of:
                    continue
                if _is_empty(old.get(title_of[key])):
                    empty_keys.append(key)
                else:
                    nonempty_keys.append(key)
            flagged = _fill_prov_flags(tenant, tid, row_id,
                                       [fid_of[k] for k in nonempty_keys])
            targets = empty_keys + [k for k in nonempty_keys if force or fid_of[k] in flagged]
            if not targets:
                continue
            _run_keys = targets; _jobs.begin(tenant, tid, row_id, targets)
            if g.get("spec"):   # view-level auto extraction: the same INLINE request the row-menu action sends
                res = run_fill(req=_guard.spec_request(g["spec"], tid, row_id, targets, title_of), current=current)
            else:
                res = run_fill(req=FillFieldsReq(tableId=tid, rowId=row_id,
                                                    fieldIds=targets), current=current)
            values = (res or {}).get("values") or {}
            if not values:
                _err = _guard.client_error(next(iter(((res or {}).get("errors") or {}).values()), None)); continue
            payload = {title_of[k]: v for k, v in values.items() if k in title_of}
            if not payload:
                continue
            _fill_prov_set(tenant, tid, row_id, [fid_of[k] for k in values if k in fid_of])   # T1963: BEFORE the write -- other screens re-read marks on its refresh
            _br_as_user(current,
                        f"/api/database/rows/table/{tid}/{row_id}/?user_field_names=true",
                        "PATCH", payload); _wrote = list(values)
            try:
                chg = {k: {"old": old.get(title_of[k]), "new": v}
                       for k, v in values.items() if k in title_of}
                log_change("update", tid, row_id, chg, current, source="ai_fill")
            except Exception as _ae:
                print(f"[AI-FILL] recompute audit skipped: {_ae}")
            print(f"[AI-FILL] auto-recompute table={tid} row={row_id} "
                  f"wrote {len(values)} field(s) (sig={sig})")
        except HTTPException as he:
            _err = _guard.client_error(he); print(f"[AI-FILL] auto-recompute skipped (table={tid} row={row_id}, "
                  f"sig={sig}): {he.detail}")
        except Exception as e:
            _err = _guard.client_error(e); print(f"[AI-FILL] auto-recompute failed (table={tid} row={row_id}, "
                  f"sig={sig}): {e}")
        finally:
            _jobs.end(tenant, tid, row_id, _run_keys, written=_wrote, error=_err)


def spawn_recompute(current, tid, row_id, written_titles):
    """Start the auto-recompute hook on a daemon thread, CARRYING this request's
    data-root override with it.

    T713: a bare threading.Thread starts with an EMPTY contextvar context, so
    channel_ctx's per-request data-root override (T84-S5) was lost the moment
    the hook left the request thread -- and _view_extract_specs then scanned the
    serving tree's own DATA_ROOT instead of the tenant's. On the DEV build that
    is the difference between `<root>-data/<tenant>` and `edablo-serve-dev-data/
    <tenant>`, i.e. between the config the Designer just saved and a stale copy.
    Measured on the sandbox: the same page config in the tenant root did not fire
    at all; copied into the serving tree's root it fired in under 10 s. Only the
    data root is carried over -- copying the whole context would also drag the
    snapshot override, which has no business steering a write-triggered job.
    """
    root = None
    try:
        from .channel_ctx import get_data_root_override
        root = get_data_root_override()
    except Exception:
        root = None

    def _run():
        token = None
        try:
            if root:
                from .channel_ctx import set_data_root_override
                token = set_data_root_override(root)
            maybe_recompute_on_source_change(current, tid, row_id, written_titles)
        finally:
            if token is not None:
                try:
                    from .channel_ctx import reset_data_root_override
                    reset_data_root_override(token)
                # The thread's whole contextvar context is discarded a line later,
                # so a failed reset leaves no state anyone can read afterwards.
                # silent-ok: contextvar reset in a dying daemon thread
                except Exception:
                    pass

    threading.Thread(target=_run, daemon=True).start()


def spawn_recompute_many(current, tid, rows):
    """spawn_recompute for a BATCH: one thread walks every (row_id, titles)
    pair, carrying the same data-root override. The per-(row, source) debounce
    inside the hook keeps a bulk paste bounded."""
    root = None
    try:
        from .channel_ctx import get_data_root_override
        root = get_data_root_override()
    except Exception:
        root = None

    def _run():
        token = None
        try:
            if root:
                from .channel_ctx import set_data_root_override
                token = set_data_root_override(root)
            for _rid, _titles in rows:
                maybe_recompute_on_source_change(current, tid, _rid, _titles)
        finally:
            if token is not None:
                try:
                    from .channel_ctx import reset_data_root_override
                    reset_data_root_override(token)
                # The thread's whole contextvar context is discarded a line later,
                # so a failed reset leaves no state anyone can read afterwards.
                # silent-ok: contextvar reset in a dying daemon thread
                except Exception:
                    pass

    threading.Thread(target=_run, daemon=True).start()


class RecomputeCheckReq(BaseModel):
    tableId: int
    rowId: int
    fields: Optional[List[str]] = None   # written field TITLES; omit = check all sources


@router.post("/recompute-check")
def recompute_check(req: RecomputeCheckReq, current=Depends(get_current_user)):
    """T24 S3 / T25 auto -- external-write hook. Writes that bypass the panel
    (n8n flows / direct Baserow API) cannot trigger the in-path auto-recompute,
    so the writer calls this endpoint AFTER its write instead. Same detection
    and guards (no-clobber, editRoles, 15 s debounce); `fields` = the written
    field titles, omitted -> every configured source counts as changed.
    Returns immediately; the model call runs in the background."""
    require_table_in_tenant(req.tableId, current["tenant_id"])
    require_row_access(current, req.tableId, [req.rowId])   # T2371: it WRITES to the row
    require_ai(current, "fill-fields"); _guard.rate_limit(current)   # T2439 p.3: it SPENDS -- same gate + limit as fill-fields
    spawn_recompute(current, req.tableId, req.rowId, req.fields)
    return {"status": "scheduled"}
