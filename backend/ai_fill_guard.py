# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2439 p.3 + T2441 p.3 -- who may spend the AI fill engine, on what, and what
the screen is told about it.

router_ai_fill sits on its size cap, so the rules live here and the engine calls
them in one line each.

INLINE MODE WAS AN OPEN PROXY (T2439 p.3). fill-fields takes either nothing
(config mode: every target must carry the designer's ai_fill opt-in) or a
`source` (inline mode: prompt, per-field instructions, source field and model
tier straight from the request). Inline mode never asked for the opt-in, so any
signed-in role could send its own prompt and pick "opus". Inline mode has ONE
legitimate non-designer caller -- the AI Extract action a designer configured on
a widget view (typeConfig.aiExtract) -- so for a non-designer the request is now
REBUILT from that widget's configuration: targets must be mapped there, and the
source, the instructions, the context lines and the model tier all come from
the config, never from the body. Owner and designer keep the free form; they are
the ones who write those configurations.

WHAT MAY BE WRITTEN (T2441 p.3): one set for every AI write path -- fields the
role may not SEE (roleAccess) and fields it may not EDIT (editRoles). The
recompute paths filtered by editRoles alone.
"""

from fastapi import HTTPException

from .limits import RateLimiter, caller_key   # T2443

# ── per-person rate limit ─────────────────────────────────────────────────────
# The tenant's daily budget (ai_usage.check_limits) caps the bill; this caps one
# person's burst, so a loop in a script cannot eat the whole day in a minute.
RATE_N, RATE_WINDOW_S = 20, 60.0
_rate = RateLimiter("ai fill", RATE_N, RATE_WINDOW_S)   # T2443: limits.py


def rate_limit(current):
    _rate.require(caller_key(current), "Too many AI fill requests - wait a minute and try again.")


# ── the column sets ───────────────────────────────────────────────────────────
def unreadable_cols(current, tid):
    from .permissions import blocked_cols_for_request
    return set(blocked_cols_for_request(current, tid) or ())


def unwritable_cols(current, tid):
    """roleAccess + editRoles: the ONE set every AI write path filters by."""
    from .permissions import edit_blocked_cols_for_request
    return unreadable_cols(current, tid) | set(edit_blocked_cols_for_request(current, tid) or ())


def source_cols(kind, src_fid=None, prompt="", ctx=None):
    """The columns a fill READS: the attachment, or the {field_X} lines/context."""
    from .router_ai_fill import _FILL_PLACEHOLDER_RE
    out = set()
    if kind == "attachment" and src_fid:
        out.add(str(src_fid))
    out |= set(_FILL_PLACEHOLDER_RE.findall(prompt or ""))
    out |= {str(c) for c in (ctx or []) if c}
    return out


def group_reads(tenant, tid, g):
    """The columns one recompute group reads: a view spec's source/context, or
    the attachment + the {field_X} lines of the targets' own ai_fill prompts."""
    sp = g.get("spec")
    if sp:
        return source_cols(sp.get("kind"), sp.get("src_fid"), "", sp.get("ctx"))
    from .permissions import _field_meta_fields
    meta = _field_meta_fields(tid, tenant) or {}
    prompts = "\n".join((((meta.get(k) or {}).get("ai_fill") or {}).get("prompt") or "") for k in g.get("targets") or [])
    return source_cols(g.get("kind"), g.get("src_fid"), prompts)


def require_config_sources(current, req):
    """T2717: 403 when a configured source of the asked fields is hidden from the caller."""
    hidden = unreadable_cols(current, req.tableId)
    if not hidden:
        return
    from .permissions import _field_meta_fields
    meta = _field_meta_fields(req.tableId, current["tenant_id"]) or {}
    for key in req.fieldIds or []:
        af = (meta.get(str(key).strip()) or {}).get("ai_fill") or {}
        src = af.get("source") or {}
        if source_cols(src.get("kind"), str(src.get("field_id") or "").strip(), af.get("prompt") or "") & hidden:
            raise HTTPException(status_code=403, detail="No access to one or more fields")


def picker_limits(cur, current, req, fid):
    """(sql, params) of the link picker's own limits for one link field of this record."""
    from .link_targets import _picker_scope
    _t, _l, sql, params = _picker_scope(cur, current, req.tableId, fid, rowId=req.rowId, writing=True)
    return sql or "", list(params)


def check_link_target(current, link_tid, label_col):
    """Link-target candidates go into the prompt: the table must not be hidden
    for the role, and the label column must be one it may read."""
    from .table_reach import hidden_for
    if int(link_tid) in hidden_for(current) or str(label_col) in unreadable_cols(current, int(link_tid)):
        raise HTTPException(status_code=403, detail="No access to one or more fields")


def client_error(err):
    """What a SCREEN is told about a failed job. The raw text can quote what the
    model read out of a document (a hidden field's content) -- it stays in the
    server log. A refusal we wrote ourselves (an HTTPException 4xx) is safe."""
    if err is None:
        return None
    if isinstance(err, HTTPException) and 400 <= err.status_code < 500:
        return str(err.detail)[:300]
    return FAILED


FAILED = "AI fill failed"


def cut_error(err, fields, hide):
    """T2461: the reason of a failed job for somebody who may not see all of its
    fields. Our own 4xx sentences name a field, and nothing says which one, so a
    job with any hidden field gets the general sentence."""
    return FAILED if err and set(fields or ()) & set(hide) else err


# ── inline mode for a non-designer: the widget's configuration, not the body ─
def _designer(current):
    from .permissions import can_design, effective_role
    return effective_role(current) == "owner" or bool(can_design(current))


def _extract_configs(widget):
    from .router_ai_fill import _widget_views
    out = []
    for v in _widget_views(widget):
        tc = v.get("typeConfig") if isinstance(v, dict) else None
        if isinstance(tc, dict) and isinstance(tc.get("aiExtract"), dict):
            out.append(tc["aiExtract"])
    if isinstance(widget.get("aiExtract"), dict):
        out.append(widget["aiExtract"])
    return out


def authorize_fill(current, req):
    """Run by POST /api/ai/fill-fields before the engine. Returns the request the
    engine may run (possibly rebuilt), or raises."""
    rate_limit(current)
    if _designer(current):
        return req
    if req.source is None:
        # Config mode: the opt-in per target is checked by the engine; the TIER
        # is the designer's too (cfg tiers), never the body's.
        return req.model_copy(update={"model": None})
    return _rebuild_from_widget(current, req)


def _rebuild_from_widget(current, req):
    from .baserow_rows_common import _require_widget_access
    from .permissions import resolve_op_context
    from .router_ai_fill import FillSource, _same_table, _widget_table_id
    if not (req.pageId and req.widgetId):
        raise HTTPException(status_code=403,
                            detail="AI extraction runs from a configured view; this request names none.")
    _require_widget_access(current, req.pageId, req.widgetId)
    kind_ctx, w = resolve_op_context(current, req.pageId, req.widgetId, record_table_id=req.recordTableId)
    widgets = [w] if kind_ctx == "widget" else list(w or []) if kind_ctx == "record" else []
    want = [str(x).strip() for x in (req.fieldIds or []) if str(x).strip()]
    for wd in widgets:
        if not isinstance(wd, dict) or not _same_table(_widget_table_id(wd), req.tableId):
            continue
        for ax in _extract_configs(wd):
            labels = {str(m.get("fieldId")): str(m.get("label") or "").strip()
                      for m in (ax.get("mapping") or []) if isinstance(m, dict) and m.get("fieldId")}
            labels = {k: v for k, v in labels.items() if v}
            if not want or not set(want) <= set(labels):
                continue
            sk = "fields" if ax.get("sourceKind") == "fields" else "attachment"
            sfid = str(ax.get("sourceFieldId") or "").strip()
            ctx = [str(c) for c in (ax.get("contextFieldIds") or []) if c]
            if (sk == "attachment" and not sfid) or (sk == "fields" and not ctx):
                continue
            from .ai_common import _fetch_schema
            _tn, fields = _fetch_schema(req.tableId)
            title_of = {f["id"]: f["title"] for f in fields}
            tier = str(ax.get("model") or "").strip().lower() or None
            return req.model_copy(update={
                "source": FillSource(kind=sk, field_id=sfid if sk == "attachment" else None),
                "prompt": context_prompt(ctx, title_of) if sk == "fields" else "",
                "instructions": {k: labels[k] for k in want},
                "model": tier if tier in ("haiku", "sonnet", "opus") else None,
            })
    raise HTTPException(status_code=403,
                        detail="These fields are not set up for AI extraction in this view.")


def context_prompt(ctx, title_of):
    """sourceKind 'fields': one {field_X} line per context field; the engine
    fills them from the live row."""
    lines = ["- %s: {%s}" % (title_of[c], c) for c in (ctx or []) if c in title_of]
    return ("ROW CONTEXT (values from this row):\n" + "\n".join(lines)) if lines else ""


def spec_request(spec, tid, row_id, targets, title_of):
    """The auto-run of a view's AI Extract (router_ai_fill._view_extract_specs):
    the same inline request the row-menu action sends, built from the config."""
    from .router_ai_fill import FillFieldsReq, FillSource, _FILL_MAX_PROMPT
    instructions = {m["fieldId"]: str(m["label"]).strip()[:_FILL_MAX_PROMPT]
                    for m in spec["mapping"] if m["fieldId"] in targets}
    src = (FillSource(kind="attachment", field_id=spec["src_fid"])
           if spec["kind"] == "attachment" else FillSource(kind="fields"))
    return FillFieldsReq(tableId=tid, rowId=row_id, fieldIds=targets, source=src,
                         prompt=context_prompt(spec.get("ctx"), title_of) if spec["kind"] == "fields" else "",
                         instructions=instructions, model=spec.get("model"))
