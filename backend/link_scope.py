# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/link_scope.py -- T1268 (lifted out of router_links.py).
#
# WHICH ROWS a link picker is allowed to OFFER, for one link field and one
# viewer. Not a route: it takes a cursor and the widget context and returns
# (related_tid, label_fid, scope_sql, scope_params) for the caller to append
# inside its own WHERE.
#
# It never was router code. T74 cut it out of search_link_options verbatim so
# /api/ai/article-suggest could ask about the SAME scope instead of growing a
# second answer, and since then two modules have reached for it THROUGH the
# router (router_ai_article, router_recordform). A shared resolver living in a
# file of HTTP handlers is an accident of history; the occasion to fix it is
# that router_links had drifted onto its size cap and blocked the link role
# gates (T1267) before anyone could read them.
#
# The two private helpers come along because they are its parts, not the
# router's: _view_filters_as_tree turns Baserow's native view filters into the
# shape our one SQL compiler speaks, and _build_where_from_view_filters compiles
# them. The T1173 essay below stays with the code it explains.
#
# No cycle: everything here is imported from layers BELOW the routers
# (permissions, filters_sql, link_dim_filter, router_baserow's read helpers).
import json
import logging

from fastapi import HTTPException
from . import filter_ops as _fop, date_tokens as _dtok   # T1173: one operator table, one token vocabulary
from .schema_lookup import field_catalog, option_labels   # T1347
from .observability.swallow import swallowed
from .permissions import (blocked_cols_for_request as _perm_field_blocked,
                          edit_blocked_cols_for_request as _perm_edit_blocked,
                          link_filter_for_request as _perm_link_filter,
                          _resolve_dynamic_filter_values as _perm_resolve_dyn,
                          _collect_dynamic_filter_refs as _perm_collect_dyn,
                          _source_row_values as _perm_source_row_values)
from .filters_sql import _build_where_from_br_filters
from .row_scope import settle_me   # T1744, T2669
from .link_dim_filter import link_target_filter_sql
from .link_reverse import reverse_clause   # T2713
from .tenant_ids import request_int, require_field_in_table   # T2443
from .router_baserow import _link_display_col

# Same channel name the router logs under: this code used to BE the router, and a
# reader following a message from production should not have to know it moved.
_log = logging.getLogger("edablo.router_links")


# -- _build_where_from_view_filters ----------------------------------
# T1173. This used to be a SECOND SQL compiler: ~90 lines of if/elif over
# Baserow's filter-type names, with its own date arm and four inline SELECTs
# against database_selectoption, sitting beside the one in `filters_sql`. Two
# compilers for one question is the whole subject of the ticket, and both live
# bugs it was carrying were exactly what a second copy produces -- neither
# existed in the compiler next door:
#
#   1. A DATE filter raised a 500. Baserow does not store a date in
#      `database_viewfilter.value`, it stores `<timezone>?<arg>?<token>`
#      (`Europe/Brussels??this_month`), and this code fed the whole string into
#      `DATE(col) = %s`: `InvalidDatetimeFormat: invalid input syntax for type
#      date`. Measured live on every date-filtered view in this database, so
#      "limit the picker to a view" was simply unusable with a date filter.
#   2. A SINGLE-SELECT filter silently matched NOTHING. Baserow's operand is the
#      option ID ('5559'); this code looked the option up by its LABEL, got no
#      row, and substituted -1 -- a picker that offers zero candidates and says
#      nothing. Measured on tenant `northwind`, where three such filters are saved.
#      `single_select_is_any_of` was not handled at all and dropped in silence.
#
# So the ladder is gone. What is left is a TRANSLATOR: Baserow's names go
# through the shared alias table, Baserow's values are rewritten into the
# vocabulary the shared compiler already speaks, and the SQL is built once, by
# `_build_where_from_br_filters`. Everything that compiler learns -- link set
# algebra, multi-select cardinality, the selectStyle overlay, the whole lookup
# family -- this path now gets for free instead of never.

# Baserow operators whose operand is a select OPTION ID (or a comma-separated
# list of them). The shared compiler matches options by LABEL, in every
# vocabulary that reaches it, so the ids are resolved here and the value handed
# on is what the chip on screen actually says.
_VIEW_OPTION_ID_OPS = frozenset({
    "single_select_equal", "single_select_not_equal",
    "single_select_is_any_of", "single_select_is_none_of",
    "multiple_select_has", "multiple_select_has_not",
})


def _option_labels(cur, ids):
    """Option ids -> their labels, in the order given, dropping ids that name no
    option (a deleted option cannot narrow anything)."""
    wanted = [int(x) for x in ids if str(x).strip().lstrip("-").isdigit()]
    if not wanted:
        return []
    by_id = option_labels(cur, wanted)   # T1347
    return [by_id[i] for i in wanted if i in by_id]


def _view_filters_as_tree(cur, view_id: int):
    """Baserow's own view filters -> a FilterControl-shaped tree, or None.

    Only the VALUE is rewritten here; the operator name is left as Baserow spells
    it, because `filter_ops.OP_ALIASES` already knows that vocabulary and the
    shared compiler canonicalizes on the way in."""
    cur.execute("SELECT filter_type FROM database_view WHERE id=%s", (view_id,))
    vr = cur.fetchone()
    if not vr:
        return None
    cur.execute(
        "SELECT type, value, field_id FROM database_viewfilter WHERE view_id=%s",
        (view_id,)
    )
    rows = cur.fetchall()
    if not rows:
        return None

    conds = []
    for ftype, fvalue, ffid in rows:
        value = "" if fvalue is None else str(fvalue)
        if ftype in _VIEW_OPTION_ID_OPS:
            labels = _option_labels(cur, [v for v in value.split(",") if v.strip()])
            if not labels:
                # The operand named no live option. Dropping would WIDEN the
                # picker past what the view says, so say it out loud -- this is
                # the case that used to become a silent `-1`.
                _fop.warn_dropped(_log, "router_links.view_filter",
                                  {"field": "field_%s" % ffid, "value": value},
                                  ftype, why="no such select option")
                continue
            value = ",".join(labels)
        elif ftype.startswith("date"):
            token = _dtok.parse_native_view_value(value, ftype)
            if not token:
                _fop.warn_dropped(_log, "router_links.view_filter",
                                  {"field": "field_%s" % ffid, "value": value},
                                  ftype, why="date value names no token")
                continue
            value = token
        conds.append({"field": "field_%s" % ffid, "type": ftype, "value": value})

    if not conds:
        return None
    return {"filter_type": "AND" if (vr[0] or "AND").upper() != "OR" else "OR",
            "filters": conds, "groups": []}


def _build_where_from_view_filters(cur, current, related_tid: int, view_id: int, tenant_id=None):
    """Build SQL WHERE fragment from Baserow native view filters (for link limit).
    Returns (sql_fragment, params) where sql_fragment starts with ' AND ...' or is ''.

    The subquery itself is NOT built here. `link_dim_filter.link_target_filter_sql`
    already owns that exact shape -- filter tree compiled against a linked table,
    wrapped in `IN (SELECT t.id FROM ... WHERE NOT t.trashed ...)` -- and the
    T1109 S5 gate exists precisely to stop a fifth hand-rolled copy of it
    appearing. The first draft of T1173 wrote one anyway and the gate caught it,
    which is the gate working: the alias, the trashed guard and the inner-`t`
    shadowing are three things to get subtly wrong, and a filter that compiles
    but matches the wrong rows reads as a data bug forever.

    Reusing it also puts this path behind the same role gate every other filter
    compiled against a link target already sits behind: a condition naming a
    field the viewer may not see cannot narrow what they are offered. Measured
    2026-08-27 across both tenant apps -- no saved view filter names a
    role-restricted field, so nothing that works today starts refusing."""
    tree = _view_filters_as_tree(cur, view_id)
    if not tree:
        return ("", [])
    return link_target_filter_sql(cur, current, related_tid, json.dumps(tree),
                                  "id", tenant_id, what="link limit view", stored=True)


def _refuse_foreign_ctx(current, table_id, values):
    """T2444: the values of an unsaved form shape the list, and they are the
    client's word. A field this role may not see or may not fill in cannot hold a
    value THEY entered, so one sent for it is refused -- otherwise "only the
    contacts of this customer" is answered for any customer somebody types."""
    sent = {str(k) if str(k).startswith("field_") else "field_%s" % k
            for k, v in values.items() if v not in (None, "", [], "[]")}
    if sent & (set(_perm_field_blocked(current, table_id)) | set(_perm_edit_blocked(current, table_id))):
        raise HTTPException(status_code=403,
                            detail="This list depends on a field your role may not fill in")


# ── GET /api/baserow/tables/{table_id}/links/{field_id}/options ─────
def link_candidate_scope(cur, current, table_id, fid, *, pageId=None,
                         widgetId=None, layoutId=None, recordWidgetId=None,
                         dropId=None, draft=0, rowId=None, ctx=None,
                         formId=None, scope_out=None, writing=False, only=None):
    """Resolve one link field's picker candidate scope for the CURRENT user and
    widget context: (related_tid, label_fid, scope_sql, scope_params).
    scope_sql is '' or a chain of ' AND ...' fragments (link-limit view filters
    + developer link-picker filter with dynamic values resolved) to be appended
    inside the caller's WHERE after its own base condition. Field-block gates
    (the link field itself + the label field) raise 403 here. Extracted
    VERBATIM from search_link_options (T74) so /api/ai/article-suggest matches
    BY CONSTRUCTION exactly the rows the picker would offer.
    T991: pass a dict as `scope_out` to also learn WHETHER the resolved filter
    references the source row (`row_scoped`) -- i.e. whether rowId/ctx change
    the answer at all. Out-param rather than a wider return so the other caller
    of this function keeps unpacking the same 4-tuple.
    T2673: `writing=True` is a row write asking which ids it may add (link_targets).
    Its field gates have run and no label is handed out, so the two 403s below do not
    apply; `ctx` is then a dict of the values being written, laid over the stored ones.
    T2713: the filter of the link's OTHER side narrows too (link_reverse); `only` = the ids
    a write asks about."""
    # T2443: the field must be a field OF THIS TABLE. `fid` comes from the URL, and
    # the table whose rows are listed is read from the FIELD, so a link field of
    # another workspace listed that workspace's records to any signed-in user.
    require_field_in_table(fid, table_id, cur)
    # E18-S3: a role blocked from the link FIELD must not browse its options.
    if not writing and f"field_{fid}" in _perm_field_blocked(current, table_id):
        raise HTTPException(status_code=403, detail="No access to this field")
    # Fetch link field metadata incl. link limit view
    cur.execute(
        "SELECT link_row_table_id, link_row_limit_selection_view_id "
        "FROM database_linkrowfield WHERE field_ptr_id=%s",
        (fid,)
    )
    lr = cur.fetchone()
    if not lr:
        raise HTTPException(404, "Link field not found")
    related_tid, limit_view_id = lr
    # T22: option label + search column = field_meta displayFieldId (a scalar
    # field on the related table) on this link field, else the related
    # table's primary field (Baserow default). Same resolver as the chip
    # path so the picker and the rendered chips always agree.
    from .permissions import _field_meta_fields
    _fm = _field_meta_fields(table_id, current["tenant_id"]) or {}
    label_col, _ = _link_display_col(cur, related_tid, fid, _fm)
    if not label_col:
        raise HTTPException(500, "No primary field in linked table")
    try:
        label_fid = int(label_col.split("_", 1)[1])
    except (IndexError, ValueError):
        raise HTTPException(500, "Invalid display field")
    # E18-S3: option labels ARE the related table's label-field values -- a
    # role blocked from that field must not enumerate them (same channel as
    # global search). The gated field is the display field when set, else
    # the primary.
    if not writing and f"field_{label_fid}" in _perm_field_blocked(current, related_tid):
        raise HTTPException(status_code=403, detail="No access to this field")
    tbl = f'"database_table_{related_tid}"'  # quoted table
    # Apply view filters if link limit is set
    view_sql, view_params = "", []
    if limit_view_id:
        view_sql, view_params = _build_where_from_view_filters(cur, current, related_tid, limit_view_id, current["tenant_id"])
    # Developer per-instance link-picker filter (canvas columns[field].linkFilter,
    # record-detail field widget config.linkFilter, or -- T948 -- create-form field
    # widget config.linkFilter), built against the TARGET table and isolated in a
    # subquery so its t-alias never collides with the outer query (view_sql above
    # uses unqualified cols; this uses t.id for links).
    # T948: `recordWidgetId` is the shared widget-id channel and `formId` is what
    # selects the create-form surface -- so a record-detail request (no formId)
    # keeps resolving against record_layouts exactly as before.
    lf_sql, lf_params = "", []
    _lf = _perm_link_filter(
        current, page_id=pageId, widget_id=widgetId,
        table_id=table_id, layout_id=layoutId, record_widget_id=recordWidgetId,
        field_col=f"field_{fid}", drop_id=dropId, draft=draft,
        form_id=formId, form_widget_id=(recordWidgetId if formId else None))
    # T111-S1: resolve dynamic condition values (a source record's field, or
    # the current record itself) to literals BEFORE the filter is compiled to
    # SQL. Context: rowId (existing source row -> fetch only the referenced
    # columns) or ctx (unsaved new-record form state, trusted only for the
    # referenced fieldIds). Neither, or a purely literal T101 filter, leaves
    # _lf byte-identical -- filters_sql never sees the dynamic variant.
    _row_scoped = False
    if _lf:
        _need_fids, _need_self = _perm_collect_dyn(_lf)
        # T991: the same scan that decides WHICH source values to fetch also
        # answers "does this picker's answer depend on the host row at all?".
        _row_scoped = bool(_need_fids or _need_self)
        if _need_fids or _need_self:
            try:
                _self_id = int(rowId) if rowId else None
            except (TypeError, ValueError):
                raise HTTPException(status_code=400, detail="Invalid rowId")   # T2444: dropped the condition on "this record"
            _src_vals = {}
            if rowId:
                from .baserow_rows_common import _require_rows_in_scope   # lazy: import order
                _require_rows_in_scope(current, table_id, [rowId])   # T2371: its values shape the answer; T2444: so does "this record itself"
            if _need_fids and rowId:
                _src_vals = _perm_source_row_values(cur, table_id, rowId, _need_fids)
            elif _need_fids and ctx and not writing:
                try:
                    _ctx = json.loads(ctx)
                except (TypeError, ValueError) as exc:
                    # T1340: narrowed (JSONDecodeError is a ValueError) and reported.
                    # {} here drops the source-row values the picker's permission scope
                    # is built from, so the scope silently changes shape. Our own
                    # frontend builds this ctx, so a malformed one is our bug.
                    # deny-ok: the same answer as an empty form, which anyone may send
                    _ctx = swallowed('link_scope.bad_ctx', {}, table_id=table_id,
                                     error=type(exc).__name__)
                if isinstance(_ctx, dict):
                    _src_vals = {k: _ctx.get(k) for k in _need_fids if k in _ctx}
                    _refuse_foreign_ctx(current, table_id, _src_vals)
            if writing:
                _src_vals = {**_src_vals, **{k: v for k, v in (ctx or {}).items() if k in _need_fids}}
            _lf = _perm_resolve_dyn(_lf, _src_vals, _self_id)
    if _lf:
        _rel_rows = field_catalog(cur, related_tid)   # T1347
        _frag, _fparams = _build_where_from_br_filters(
            cur, related_tid, settle_me(cur, related_tid, json.dumps(_lf), current, _rel_rows),
            _rel_rows, current["tenant_id"])   # T985: tenant -> selectStyle overlay; T1744, T2669: "me", as in a table
        if _frag:
            lf_sql = f' AND id IN (SELECT t.id FROM {tbl} t WHERE NOT t.trashed{_frag})'
            lf_params = _fparams
    rv_sql, rv_params = "", []
    if not dropId:   # a dropdown that filters a list links nothing
        rv_sql, rv_params, _by_row = reverse_clause(cur, current, table_id, fid,
                                                    request_int(rowId, "rowId") if rowId else None, only)
        _row_scoped = _row_scoped or (_by_row and bool(rowId or not writing))
    if scope_out is not None:
        scope_out['row_scoped'] = _row_scoped
    return related_tid, label_fid, view_sql + lf_sql + rv_sql, [*view_params, *lf_params, *rv_params]
