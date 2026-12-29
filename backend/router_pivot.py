# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_pivot.py
# T1031 S1/S6 -- pivot aggregation: an on-demand summary MATRIX over raw rows.
#
# Endpoint: POST /api/baserow/tables/{table_id}/pivot-aggregate
#
# The panel-side replacement for materialized "summary rows" (self-links +
# rollups per month) in tenant tables: rows = one dimension (typically a date
# field bucketed by month), columns = a LIST of metrics, each with its own
# aggregation and its own filter tree. Computed in ONE GROUP BY using
# PostgreSQL's per-aggregate FILTER (WHERE ...) clause -- no rows are written,
# nothing is cached, every open recomputes from the live table.
#
# S6 adds an OPTIONAL parent group dimension (rows.group.fieldId): one extra
# GROUP BY level ("employee -> months"), a per-group subtotal query (same
# aggregates, grouped by the parent only -- avg/median stay row-level) and a
# grouped response shape. Without rows.group the endpoint answers exactly as
# in S1 (backward compatible).
#
# Deliberately a sibling of router_chart (chart-aggregate), not a replacement:
# chart answers "one Y split by a group field", pivot answers "N independent
# metrics per bucket". Shared mechanics (agg SQL, field-model detection, link
# join resolution, value serialization) are IMPORTED from router_chart so a
# fix lands in both; guards are the same three as every read path: tenant
# check, widget permission, per-role blocked columns.
#
# Body: {pageId, widgetId, filters, scopeRowIds:[int]|null,
#        rows:{fieldId, dateBucket?, order?('asc'|'desc'), includeEmpty?,
#              fillEmpty?, rangeFrom?, rangeTo?, filter?,
#              group?:{fieldId, order?('label'|'value'), filter?}},
#        metrics:[{key?, label?, suffix?, agg, fieldId?, filter?}]}
#   agg in count|distinct|sum|avg|median|min|max; metric.filter is the SAME
#   serialized filter tree the widget filters use (compiled by
#   _build_where_from_br_filters and embedded as FILTER (WHERE TRUE <sql>)).
# Output (flat):    {categories, metrics:[{key,label,suffix,agg,data[]}],
#                    totals[], meta}
# Output (grouped): {categories, metrics:[{key,label,suffix,agg}],
#                    groups:[{key,label,metrics:[{key,data[]}],subtotals[]}],
#                    totals[], meta:{..., grouped:true, groupType}}
#   totals/subtotals are the same aggregates WITHOUT the bucket GROUP BY --
#   avg/median stay correct (an average over rows, never of averages).
#
# T1095: rows.filter / rows.group.filter are conditions on the LINKED table's own
# fields ("only employees with the work registry enabled"), valid only when that
# dimension is a link field. Both compile to
# <alias>.id IN (SELECT t.id FROM <linked table> t WHERE NOT t.trashed <frag>)
# on the shared base_where, so nothing can drift between matrix and footer.
#
# Blocked-column rule (E18-S3 spirit): a metric may not read a blocked field
# either as its fieldId OR inside its filter -- filter strings are scanned for
# field_<id> tokens and every hit is checked; over-blocking a literal that
# merely LOOKS like a field token is accepted as the safe direction. The
# group dimension is checked like the rows dimension (including the linked
# table's primary field for link groups). T1869: every FILTER gate (widget,
# tab, metric, rows.filter, rows.group.filter) admits the exact conditions the
# widget's DESIGNER configured -- configuration is not a viewer's question.
# Dimension and metric FIELDS stay strictly gated: they print values.
#
# Continuous axis: for month/year buckets the categories are filled to a
# gapless range (rangeFrom/rangeTo if given, else min..max of the data), so a
# month with zero rows still shows up -- with 0 for count/distinct/sum and
# null for avg/median/min/max, mirroring chart's _ZERO_FILL_AGGS. Capped at
# _MAX_BUCKETS, keeping the NEWEST end of the range on overflow. In grouped
# mode every group renders the SAME axis (a gap in one employee's months is
# information, not noise); groups are additionally capped so that
# rows actually printed stays under _MAX_ROWS.
import re

from fastapi import APIRouter, Depends, HTTPException, Body, Request
from fastapi.responses import JSONResponse, Response

from .pivot_roles import narrow   # T2717
from .deps import get_current_user
from .row_access import require_table_read   # T2443
from .schema_lookup import field_catalog, option_labels, secret_cols   # T1347
from .permissions import blocked_cols_for_request as _perm_field_blocked, hidden_cols_for_request as _perm_hidden_cols
from .pdf_name_tokens import resolve_name_template as _resolve_name_template
from .pg import pg_connect
from .filters_sql import _build_where_from_br_filters
from .filter_drops import panel_dropped   # T2301
from .tenant_ids import row_ids   # T2430
from .query_budget import answers_when_stopped, limited_cursor, rollback_unless_stopped
from .query_caps import fetch_capped, refuse_if_capped   # T2430
from .row_scope import scoped_where, settle_me   # T1744, T2667
from .filter_tree_shape import filter_text, object_part, object_list   # T2659
from .filter_field_gate import reject_blocked_filter_fields, widget_config_filter_keys, blocked_token_hits   # T1423, T1858, T1869
from .link_dim_filter import link_dim_filter_sql as _link_dim_filter_sql
from .collation import sort_key as _label_key, locale_from_headers   # T1101: reader locale
from .number_format import fetch_number_formats as _fetch_number_formats, format_for_agg as _format_for_agg   # T1183: shared with the chart
from .dim_sql import dim_sql as _dim_sql   # T1483: the shared dimension dispatch
from .router_chart import (
    _ser, _fid, _agg_sql, _NUMERIC_MODELS,
    _NUM_AGGS, _ALL_AGGS, _ZERO_FILL_AGGS, _BUCKETS, _EMPTY,
)

from .turn_gates import HEAVY_READ, turn
router = APIRouter()

_MAX_METRICS = 24
_MAX_BUCKETS = 240
_MAX_GROUP_ROWS = 50000   # T2430: distinct (group, x) cells one pivot query may return
_MAX_ROWS = 20000   # T1086: grouped mode cap on rows ACTUALLY printed
# T2430: months are 01-12 (2020-99 used to be a valid month and made 240 junk labels)
_RANGE_RE = {"month": re.compile(r"^\d{4}-(0[1-9]|1[0-2])$"),   "year": re.compile(r"^\d{4}$")}


def _month_axis(a, b):
    """Inclusive gapless 'YYYY-MM' axis from a to b (a <= b)."""
    ya, ma = int(a[:4]), int(a[5:7])
    yb, mb = int(b[:4]), int(b[5:7])
    out = []
    y, m = ya, ma
    while (y, m) <= (yb, mb) and len(out) <= _MAX_BUCKETS:
        out.append("%04d-%02d" % (y, m))
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def _year_axis(a, b):
    return ["%04d" % y for y in range(int(a), int(b) + 1)][: _MAX_BUCKETS + 1]


def _agg_filtered(agg, q, fclause):
    """_agg_sql with the FILTER clause attached to the AGGREGATE itself.

    Found live in the sandbox E2E (T1031): COALESCE(SUM(x), 0) FILTER (...)
    is a PostgreSQL syntax error -- FILTER may only follow an aggregate call,
    so the sum/distinct wrappers from _agg_sql cannot simply have the clause
    appended. The aggregate carries FILTER; COALESCE stays OUTSIDE:
    COALESCE(SUM(x) FILTER (...), 0). An empty fclause falls back to
    _agg_sql verbatim (chart parity)."""
    if not fclause:
        return _agg_sql(agg, q)
    if agg == "count":
        return "COUNT(*)" + fclause
    if agg == "distinct":
        return "COUNT(DISTINCT " + q + ")" + fclause
    if agg == "sum":
        return "COALESCE(SUM(" + q + "::numeric)" + fclause + ", 0)"
    if agg == "avg":
        return "AVG(" + q + "::numeric)" + fclause
    if agg == "min":
        return "MIN(" + q + ")" + fclause
    if agg == "max":
        return "MAX(" + q + ")" + fclause
    if agg == "median":
        return "PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY " + q + "::numeric)" + fclause
    return None



@router.post("/api/baserow/tables/{table_id}/pivot-aggregate", dependencies=[turn(HEAVY_READ)])
def pivot_aggregate(table_id: str, request: Request, body: dict = Body(...), current=Depends(get_current_user)):
    """T1111: the HTTP skin. It resolves the reader's collation locale off the
    request and hands everything else to _pivot_aggregate.

    In-process callers (pivot_export, the PDF renderer) call the CORE, never
    this function: a decorated endpoint's signature belongs to FastAPI, and when
    T1101 inserted `request` into it every existing caller silently shifted one
    slot -- `body` arrived where `request` was expected and request.headers blew
    up with AttributeError. That surfaced as a 500 on pivot export and as a
    "Pivot could not be rendered" box in print."""
    return narrow(current, body, _pivot_aggregate(table_id, body, current,
                  locale_from_headers(request.headers.get("x-collation-locale"),
                                      request.headers.get("accept-language"))))


_METRIC_TEXT = 200   # a metric's name, prefix or suffix


@answers_when_stopped()
def _pivot_aggregate(table_id: str, body: dict, current, loc):
    # T1101: the pivot MUST sort here -- it truncates the matrix right after
    # (_MAX_CELLS), so the browser never receives the rows that were cut and
    # cannot re-sort what it does not have. That makes the server responsible
    # for using the READER's alphabet, not a fixed one: Polish puts Z-with-dot
    # after every Z, German folds it into Z, Swedish puts A-ring after Z.
    tid = require_table_read(current, table_id, body.get("pageId"), body.get("widgetId"))
    filters = filter_text(body.get("filters"))
    _s = body.get("scopeRowIds")
    scope = row_ids(_s, 50000, "scopeRowIds") if isinstance(_s, list) else None   # T2430: ints, and a size cap
    rows_cfg = object_part(body.get("rows"), "rows")
    metrics_cfg = object_list(body.get("metrics"), "metrics")

    x_fid = _fid(rows_cfg.get("fieldId"))
    if not x_fid:
        raise HTTPException(400, "rows.fieldId required")
    if not isinstance(metrics_cfg, list) or not metrics_cfg:
        raise HTTPException(400, "metrics required (non-empty list)")
    if len(metrics_cfg) > _MAX_METRICS:
        raise HTTPException(400, "too many metrics (max %d)" % _MAX_METRICS)

    # T1095: rows.filter -- the ROWS twin of rows.group.filter. Same serialized
    # tree, compiled against the LINKED table's fields, link rows dimension only.
    x_filter = filter_text(rows_cfg.get("filter"), "rows.filter")

    grp_cfg = object_part(rows_cfg.get("group"), "rows.group")
    g_fid = _fid(grp_cfg.get("fieldId")) if isinstance(grp_cfg, dict) else None
    g_order = str(grp_cfg.get("order", "label")).lower() if isinstance(grp_cfg, dict) else "label"
    g_dir = str(grp_cfg.get("dir", "")).lower() if isinstance(grp_cfg, dict) else ""
    g_filter = filter_text(grp_cfg.get("filter"), "rows.group.filter")
    if g_dir not in ("asc", "desc"):
        g_dir = "desc" if g_order == "value" else "asc"   # S6/S7 defaults

    bucket = str(rows_cfg.get("dateBucket", "month")).lower()
    if bucket not in _BUCKETS:
        bucket = "month"
    include_empty = bool(rows_cfg.get("includeEmpty", False))
    fill_empty = rows_cfg.get("fillEmpty", True) is not False
    desc = str(rows_cfg.get("order", "desc")).lower() != "asc"

    conn = pg_connect()
    try:
        cur = limited_cursor(conn)   # T2696
        field_rows = field_catalog(cur, tid)   # T1347
        fmodel = {fid: m for fid, _n, m in field_rows}
        if x_fid not in fmodel:
            raise HTTPException(400, "rows.fieldId not on this table")
        if g_fid:
            if g_fid not in fmodel:
                raise HTTPException(400, "rows.group.fieldId not on this table")
            if g_fid == x_fid:
                raise HTTPException(400, "rows.group.fieldId must differ from rows.fieldId")

        # Blocked columns: both dimensions, every metric field, and every
        # field_<id> token inside every metric filter string -- T1869: except a
        # condition the widget's DESIGNER configured (_exempt), on every filter.
        _blocked = _perm_field_blocked(current, tid) | _perm_hidden_cols(current, body.get("pageId"), body.get("widgetId"))   # T2411: columns this WIDGET hides (visibleTo) too
        _exempt = widget_config_filter_keys(current, body.get("pageId"), body.get("widgetId"), tid)
        no_axis = _blocked | secret_cols(field_rows)   # T2693
        if ("field_%d" % x_fid) in no_axis:
            raise HTTPException(status_code=403, detail="No access to this field")
        if g_fid and ("field_%d" % g_fid) in no_axis:
            raise HTTPException(status_code=403, detail="No access to this field")
        for m in metrics_cfg:
            mfid = _fid((m or {}).get("fieldId"))
            if mfid and ("field_%d" % mfid) in no_axis:
                raise HTTPException(status_code=403, detail="No access to this field")
            if blocked_token_hits(str((m or {}).get("filter") or ""), _blocked, _exempt, field_rows):
                raise HTTPException(status_code=403, detail="No access to this field")
        # -- dimensions (rows bucket + optional parent group) -----------------
        x_expr, x_kind, x_join, x_ltid = _dim_sql(cur, current, tid, x_fid, fmodel, bucket, "j", "lt", "rows")
        join_sql = x_join
        g_expr = g_kind = g_ltid = None
        if g_fid:
            g_expr, g_kind, g_join, g_ltid = _dim_sql(cur, current, tid, g_fid, fmodel, bucket, "gj", "glt", "rows.group")
            join_sql += g_join

        # -- metric expressions: AGG(col) FILTER (WHERE TRUE <compiled>) -----
        metric_exprs = []
        metric_params, _dropped = [], []   # T2301 _dropped: metric filters and the widget filter report here
        metric_out = []
        for i, m in enumerate(metrics_cfg):
            m = m or {}
            agg = str(m.get("agg", "count")).lower()
            if agg not in _ALL_AGGS:
                raise HTTPException(400, "metric %d: invalid agg '%s'" % (i, agg))
            mfid = _fid(m.get("fieldId"))
            if agg != "count" and not mfid:   # T2087: distinct needs a column too
                raise HTTPException(400, "metric %d: fieldId required for agg %s" % (i, agg))
            if agg in _NUM_AGGS:
                if fmodel.get(mfid) not in _NUMERIC_MODELS:
                    raise HTTPException(400, "metric %d: agg '%s' requires a numeric field" % (i, agg))
            if mfid and mfid not in fmodel:
                raise HTTPException(400, "metric %d: fieldId not on this table" % i)
            q = 't."field_' + str(mfid) + '"' if mfid else None
            mfilter = filter_text(m.get("filter"), "metric filter")
            fclause = ""
            if mfilter:
                # T1423: a per-metric filter is client input like any other.
                reject_blocked_filter_fields(mfilter, field_rows, _blocked, "metric filter", exempt=_exempt)   # T1869
                fsql, fparams = _build_where_from_br_filters(cur, tid, settle_me(cur, tid, mfilter, current, field_rows), field_rows, current["tenant_id"], dropped=_dropped)   # T1744, T2667: a metric filter is a client filter; T2301
                if fsql:
                    fclause = " FILTER (WHERE TRUE " + fsql + ")"
                    metric_params.extend(fparams)
            expr = _agg_filtered(agg, q, fclause)
            if not expr:
                raise HTTPException(400, "metric %d: invalid agg" % i)
            metric_exprs.append(expr + " AS m" + str(i))
            metric_out.append({
                "key": str(m.get("key") or ("m%d" % i)),
                "label": str(m.get("label") or agg)[:_METRIC_TEXT],      # T2695: repeated in
                "suffix": str(m.get("suffix") or "")[:_METRIC_TEXT],     # every cell of a print
                "prefix": str(m.get("prefix") or "")[:_METRIC_TEXT],
                "agg": agg,
            })

        # S8: metric display format inherited from the SOURCE FIELD -- the
        # response carries decimals/separator/prefix/suffix straight from the
        # number field so the widget renders values exactly the way the grid
        # does (thousand separators included); the config-level prefix/suffix
        # override client-side.
        # T1183: the read itself (both SQL homes, S16's formula branch) and the
        # two rules S16/S17 paid for -- counts inherit nothing, avg/median widen
        # to >= 2 decimals -- moved to number_format.py, which the chart now
        # shares. This block keeps only what is the PIVOT's own: the per-metric
        # override vocabulary below.
        _fmt_map = _fetch_number_formats(cur, [_fid((m or {}).get("fieldId")) for m in metrics_cfg])
        for _i, _m in enumerate(metrics_cfg):
            _m = _m or {}
            _agg = metric_out[_i]["agg"]
            _f = _format_for_agg(_fmt_map.get(_fid(_m.get("fieldId"))), _agg)
            # Per-metric overrides (the StatTile vocabulary: decimals +
            # separator, alongside the prefix/suffix that already existed).
            # Anything left unset keeps inheriting from the field.
            _dec_cfg = _m.get("decimals")
            _sep_cfg = _m.get("separator")
            if _dec_cfg not in (None, "") or _sep_cfg not in (None, ""):
                _f = dict(_f or {"decimals": 0, "separator": "", "prefix": "", "suffix": ""})
                if _dec_cfg not in (None, ""):
                    try:
                        _f["decimals"] = max(0, min(6, int(_dec_cfg)))
                    except (TypeError, ValueError):
                        pass
                if _sep_cfg not in (None, ""):
                    _f["separator"] = str(_sep_cfg)
            if _f:
                metric_out[_i]["format"] = _f

        reject_blocked_filter_fields(filters, field_rows, _blocked, "filter", exempt=_exempt)   # T1423, T1858
        where_sql, where_params = scoped_where(cur, tid, filters, field_rows, current, dropped=_dropped)   # T2301; T1744: + the row boundary; the metric FILTER(...) clauses above ride on the rows it admits
        base_where = "WHERE NOT t.trashed " + where_sql
        params = list(metric_params) + list(where_params)
        if not include_empty:
            base_where += " AND " + x_expr + " IS NOT NULL"
        # T1095: rows filter -- the ROWS twin of the group filter below, on the
        # rows link dimension (alias lt). Applied to the SHARED base_where, so
        # the matrix, per-group subtotals and grand totals narrow together.
        # Placed BEFORE the group block on purpose: params are positional, so
        # the order in which fragments join base_where must be the order in
        # which their params join the list.
        # T1109: both blocks were 25 near-identical lines; the subquery shape,
        # the role gate on every field token and the linked-table schema read
        # now live once, in link_dim_filter_sql.
        xf_sql, xf_params = _link_dim_filter_sql(
            cur, current, x_ltid, x_filter, "lt", current["tenant_id"], "rows.filter", exempt=_exempt)
        base_where += xf_sql
        params.extend(xf_params)
        gf_sql, gf_params = _link_dim_filter_sql(
            cur, current, g_ltid, g_filter, "glt", current["tenant_id"], "rows.group.filter", exempt=_exempt)
        base_where += gf_sql
        params.extend(gf_params)
        if isinstance(scope, list):
            base_where += " AND t.id = ANY(%s)"
            params.append(scope)

        gsel = (g_expr + " AS gk, ") if g_fid else ""
        gby = "1, 2" if g_fid else "1"
        sql = ("SELECT " + gsel + x_expr + " AS xk, " + ", ".join(metric_exprs)
               + " FROM " + '"database_table_' + str(tid) + '" t' + join_sql
               + " " + base_where + " GROUP BY " + gby)
        try:
            data_rows = fetch_capped(cur, sql, params, _MAX_GROUP_ROWS)   # T2430
        except Exception:
            rollback_unless_stopped(conn)
            raise HTTPException(400, "pivot aggregation failed (check field types / agg / filters)")
        refuse_if_capped(data_rows, _MAX_GROUP_ROWS)   # T2430: after the handler, so its message is not replaced
        # grand totals: same aggregates, no GROUP BY -- correct avg/median.
        tsql = ("SELECT " + ", ".join(metric_exprs)
                + " FROM " + '"database_table_' + str(tid) + '" t' + join_sql
                + " " + base_where)
        try:
            cur.execute(tsql, params)
            trow = cur.fetchone() or []
        except Exception:
            rollback_unless_stopped(conn)
            trow = []
        totals = [_ser(v) for v in trow]

        # per-group subtotals (grouped mode only): GROUP BY the parent alone.
        sub_rows = []
        if g_fid:
            ssql = ("SELECT " + g_expr + " AS gk, " + ", ".join(metric_exprs)
                    + " FROM " + '"database_table_' + str(tid) + '" t' + join_sql
                    + " " + base_where + " GROUP BY 1")
            try:
                cur.execute(ssql, params)
                sub_rows = cur.fetchall()
            except Exception:
                rollback_unless_stopped(conn)
                sub_rows = []

        # -- select-option labels for either dimension ------------------------
        def _optmap(kind, keys):
            ids = [k for k in keys if k is not None]
            if kind != "select" or not ids:
                return {}
            return option_labels(cur, ids)   # T1347

        x_opt = _optmap(x_kind, [r[1] if g_fid else r[0] for r in data_rows])
        g_opt = _optmap(g_kind, [r[0] for r in data_rows]) if g_fid else {}

        def _label(kind, optmap, k):
            if k is None:
                return _EMPTY
            if kind == "select":
                return str(optmap.get(k, k))
            return str(k)

        # -- bucket the raw rows ----------------------------------------------
        by_cat = {}        # flat mode: {xl: [vals]}
        by_gc = {}         # grouped:   {(gl, xl): [vals]}
        has_empty = False
        cat_keys = set()
        for r in data_rows:
            if g_fid:
                gl = _label(g_kind, g_opt, r[0])
                xl = _label(x_kind, x_opt, r[1])
                by_gc[(gl, xl)] = [_ser(v) for v in r[2:]]
            else:
                xl = _label(x_kind, x_opt, r[0])
                by_cat[xl] = [_ser(v) for v in r[1:]]
            if xl == _EMPTY:
                has_empty = True
            cat_keys.add(xl)

        # -- continuous axis (month/year date buckets only) ------------------
        filled = False
        truncated = False
        # T1086 verify: `truncated` is raised by TWO unrelated events -- the axis
        # losing its oldest buckets here, and the group budget cutting groups
        # below. The notice reads only the flag, so an axis trim printed
        # "Showing 90 of 90 groups -- narrow the filter", which is both false and
        # unactionable. Name the axis case so the notice can say what happened.
        axis_trimmed = False
        # T1031 S18: _label_key, not a bare sort -- a text row axis is a list of
        # user-visible labels and a code-point sort files every accented letter
        # after Z (backend/collation.py). Date buckets are zero-padded ISO, so
        # the key changes nothing for them and lo/hi below stay chronological.
        data_cats = sorted((k for k in cat_keys if k != _EMPTY), key=lambda k: _label_key(k, loc))
        if x_kind == "date" and fill_empty and bucket in ("month", "year"):
            rng_re = _RANGE_RE[bucket]
            rf = str(rows_cfg.get("rangeFrom") or "")
            rt = str(rows_cfg.get("rangeTo") or "")
            lo = rf if rng_re.match(rf) else (data_cats[0] if data_cats else "")
            hi = rt if rng_re.match(rt) else (data_cats[-1] if data_cats else "")
            if lo and hi and lo <= hi:
                axis = _month_axis(lo, hi) if bucket == "month" else _year_axis(lo, hi)
                if len(axis) > _MAX_BUCKETS:
                    axis = axis[-_MAX_BUCKETS:]   # keep the newest end
                    truncated = True
                    axis_trimmed = True
                cats = axis
                filled = True
            else:
                cats = data_cats
        else:
            cats = data_cats

        if desc:
            cats = list(reversed(cats))
        if has_empty:
            cats = cats + [_EMPTY]

        fills = [0 if mo["agg"] in _ZERO_FILL_AGGS else None for mo in metric_out]

        if not g_fid:
            for i, mo in enumerate(metric_out):
                mo["data"] = [
                    (by_cat[c][i] if c in by_cat and by_cat[c][i] is not None else fills[i])
                    if c in by_cat else fills[i]
                    for c in cats
                ]
            return JSONResponse({
                "categories": cats,
                "metrics": metric_out,
                "totals": totals, "dropped_conditions": panel_dropped(_dropped),   # T2301
                "meta": {
                    "xType": x_kind,
                    "bucket": bucket if x_kind == "date" else None,
                    "filled": filled,
                    "truncated": truncated,
                    "axisTrimmed": axis_trimmed,
                },
            })

        # -- grouped response --------------------------------------------------
        subs = {}
        for r in sub_rows:
            subs[_label(g_kind, g_opt, r[0])] = [_ser(v) for v in r[1:]]
        glabels = list(subs.keys()) or sorted({gl for (gl, _x) in by_gc.keys()}, key=lambda gl: _label_key(gl, loc))
        if g_order == "value" and subs:
            # T1031 S17: "sort by value" used to mean the FIRST metric, always
            # and invisibly -- reordering the Metrics list silently reordered
            # the groups. The designer now names the metric (rows.group
            # .metricKey); an unknown or dropped key falls back to the first,
            # which is exactly the old behaviour.
            _mi = 0
            _gmk = str((grp_cfg or {}).get("metricKey") or "")
            if _gmk:
                for _j, _mo in enumerate(metric_out):
                    if _mo.get("key") == _gmk:
                        _mi = _j
                        break
            _sign = -1 if g_dir == "desc" else 1
            glabels.sort(key=lambda gl: (gl == _EMPTY, subs[gl][_mi] is None, _sign * (subs[gl][_mi] or 0), _label_key(gl, loc)))
        else:
            # T1031 S18: group names are people's names here -- a bare sort put
            # "\u0141ukasik Adam" below "Zawadzka Ewa" (the maintainer, 2026-08-17).
            # _label_key is the server-side twin of the frontend's Intl.Collator;
            # the sort MUST stay here because the truncation below cuts rows the
            # browser would then never see, let alone be able to re-sort.
            glabels.sort(key=lambda gl: (gl == _EMPTY, _label_key(gl, loc)), reverse=False)
            if g_dir == "desc":
                # reverse the labels but keep (empty) pinned last
                _tail = [gl for gl in glabels if gl == _EMPTY]
                _head = [gl for gl in glabels if gl != _EMPTY]
                glabels = list(reversed(_head)) + _tail
        # T1031 S18: a group's row axis is the SLICE of the global axis that the
        # group actually spans. The axis is global by construction (every group
        # shares the same rows so the columns line up), and each group used to
        # print ALL of it -- so grouping months by YEAR gave a "2025" group
        # listing every 2026 month at 0,0 h and vice versa (the maintainer, 2026-08-17).
        # Taking the contiguous run from the group's first to its last populated
        # bucket keeps zero-fill INSIDE the group (a month the employee did not
        # work still reads 0, which is the point of the continuous axis) while
        # foreign years drop out entirely. (empty) is appended outside the run,
        # pinned last exactly as it is on the global axis.
        _cat_pos = {c: i for i, c in enumerate(cats)}
        _by_group = {}
        for (_gl, _c) in by_gc:
            _by_group.setdefault(_gl, set()).add(_c)

        def _cat_idx(gl):
            have = _by_group.get(gl) or set()
            hit = sorted(_cat_pos[c] for c in have if c != _EMPTY and c in _cat_pos)
            out = list(range(hit[0], hit[-1] + 1)) if hit else []
            if _EMPTY in have and _EMPTY in _cat_pos:
                out.append(_cat_pos[_EMPTY])
            return out

        # T1086: that contiguous run is only meaningful on a CONTINUOUS axis --
        # one built by _month_axis/_year_axis, where the positions between two
        # populated buckets are the SAME group's empty months. On a text or
        # select axis the labels sitting between a group's first and last
        # belong to OTHER groups, and the run printed them as zero-filled rows:
        # the maintainer 2026-08-21, four ALFA POLSKA invoices listed under BETA at
        # 0,00 / 0,00 because sum zero-fills a bucket the group never had.
        # Subtotals were right the whole time (own GROUP BY), so the footer
        # reconciled while the body lied -- the quietest possible shape for a
        # wrong number.
        #
        # Those axes go SPARSE instead: the group carries its OWN labels in
        # `cats` with `data` aligned to them index for index, so a foreign
        # label has no way to be addressed at all. It also turns the payload
        # from a product into a sum -- 1090 groups x 6102 invoice numbers is
        # 6.6M cells, the 7360 real rows are the actual content.
        sparse = not filled

        def _group_cats(gl):
            """The labels THIS group prints, in global axis order.

            Continuous axis: the run from the group's first to its last
            populated bucket, so empty months INSIDE the group still print as
            0 -- that is the entire point of a continuous axis. Otherwise:
            only the labels the group actually has, because a run over a text
            axis sweeps in whatever happens to sort between them."""
            if not sparse:
                return [cats[i] for i in _cat_idx(gl)]
            have = _by_group.get(gl) or set()
            out = sorted((c for c in have if c != _EMPTY), key=lambda c: _label_key(c, loc))
            if desc:
                out.reverse()
            if _EMPTY in have:
                out.append(_EMPTY)
            return out

        # T1086 S3: ONE budget for both shapes, counted in rows actually
        # printed. Every group now carries only the labels it shows, so it
        # costs what it prints instead of the whole axis, and the old
        # groups x buckets cell rule is gone -- that rule was cutting a DATE
        # pivot down to 29 of 1090 contractors while the footer kept totalling
        # all 1090, with nothing on screen to say a word about it.
        _gcats = {gl: _group_cats(gl) for gl in glabels}
        groups_total = len(glabels)
        _kept, _run = [], 0
        for gl in glabels:
            _n = len(_gcats.get(gl) or ()) or 1
            if _kept and _run + _n > _MAX_ROWS:
                truncated = True
                break
            _kept.append(gl)
            _run += _n
        glabels = _kept

        groups_out = []
        for gl in glabels:
            gcats = _gcats.get(gl) or []
            gm = []
            for i, mo in enumerate(metric_out):
                gm.append({
                    "key": mo["key"],
                    "data": [
                        (by_gc[(gl, c)][i] if (gl, c) in by_gc and by_gc[(gl, c)][i] is not None else fills[i])
                        if (gl, c) in by_gc else fills[i]
                        for c in gcats
                    ],
                })
            groups_out.append({
                "key": gl,
                "label": gl,
                "metrics": gm,
                # The group's own axis: these are ITS labels and `data` is
                # aligned to them, index for index. No global position is
                # involved, so nothing foreign is addressable -- and a group
                # never pays for buckets it does not print.
                "cats": gcats,
                "subtotals": [_ser(v) for v in subs.get(gl, [])] or [None] * len(metric_out),
            })

        return JSONResponse({
            "categories": cats,
            "metrics": metric_out,
            "groups": groups_out,
            "totals": totals, "dropped_conditions": panel_dropped(_dropped),   # T2301
            "meta": {
                "xType": x_kind,
                "bucket": bucket if x_kind == "date" else None,
                "filled": filled,
                "truncated": truncated,
                "axisTrimmed": axis_trimmed,
                "grouped": True,
                "sparse": sparse,
                # T1086 S3: how much was actually handed over, so the screen can
                # say so instead of quietly showing a fraction of the table.
                "groupsShown": len(glabels),
                "groupsTotal": groups_total,
                "groupType": g_kind,
            },
        })
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# T1031 S3: export the CURRENT pivot matrix as XLSX (openpyxl) or PDF
# (reportlab). The endpoint reuses pivot_aggregate WHOLE -- it calls the
# handler and parses its JSON body -- so the file is computed by exactly the
# same code path as the screen (widget filters, group filter, scope, source-
# field formats), zero logic duplication. The frontend sends the exact last
# aggregate body plus format/title/rowsLabel, with metrics already narrowed
# to the role-visible set.

def _pivot_fmt_num(v, fmt, prefix, suffix):
    """Python twin of the grid's fmtNumber, consumed by the SHARED PDF
    renderer's pivot branch (pdf_render); the xlsx path keeps REAL numbers
    and expresses the format as an Excel code instead."""
    if v is None:
        return "-"
    if not isinstance(v, (int, float)):
        return str(v)
    if not fmt:
        return str(v)
    d = int(fmt.get("decimals") or 0)
    sep = str(fmt.get("separator") or "").upper()
    s = ("{:,.%df}" % d).format(float(v))
    TMP = chr(1)
    if sep == "SPACE_COMMA":
        s = s.replace(",", TMP).replace(".", ",").replace(TMP, " ")
    elif sep == "SPACE_PERIOD":
        s = s.replace(",", " ")
    elif sep == "PERIOD_COMMA":
        s = s.replace(",", TMP).replace(".", ",").replace(TMP, ".")
    elif sep == "COMMA_PERIOD":
        pass
    else:
        s = s.replace(",", "")
    p = prefix or fmt.get("prefix") or ""
    x = suffix or fmt.get("suffix") or ""
    return (p + " " if p else "") + s + (" " + x if x else "")


def _pivot_num_format(m):
    """Excel number-format code from the metric's source-field format plus
    config overrides so exported cells stay REAL numbers."""
    fmt = m.get("format") or None
    if not fmt:
        return None
    d = int(fmt.get("decimals") or 0)
    base = ("#,##0" if (fmt.get("separator") or "") else "0") + (("." + "0" * d) if d else "")
    pfx = (m.get("prefix") or fmt.get("prefix") or "").replace(chr(34), "")
    sfx = (m.get("suffix") or fmt.get("suffix") or "").replace(chr(34), "")
    code = base
    if pfx:
        code = chr(34) + pfx + " " + chr(34) + code
    if sfx:
        code = code + " " + chr(34) + sfx + chr(34)
    return code


def _pivot_group_rows(g, cats):
    """T1086: the rows ONE group prints, as (label, data index) pairs.

    Two payload shapes reach here and every reader has to survive both:
      * sparse (`g.cats`) -- the group carries its own labels and its own
        values, so the index is LOCAL and the label comes from the group;
      * dense (`g.catIdx`, T1031 S18) -- indices into the global `categories`
        with full-length data arrays, the shape a continuous date axis keeps.
    Neither present (an older payload) falls back to the whole global axis,
    the pre-S18 behaviour, so a stale body still renders rather than coming
    out blank."""
    gc = (g or {}).get("cats")
    if isinstance(gc, list):
        return [(str(c), i) for i, c in enumerate(gc)]
    idx = (g or {}).get("catIdx")
    if not isinstance(idx, list):
        idx = list(range(len(cats)))
    return [(str(cats[i]), i) for i in idx if isinstance(i, int) and 0 <= i < len(cats)]


def _pivot_at(arr, i):
    """Value at i, or None -- the data array is as long as the group's own
    axis in sparse mode and as long as the global one in dense mode, so its
    length is never assumed."""
    return arr[i] if isinstance(arr, list) and 0 <= i < len(arr) else None


def _pivot_xlsx(data, body) -> bytes:
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    from .export_xlsx import _HEADER_HEX, _HEADER_TEXT_HEX, _GROUP_HEX, _TOTAL_HEX
    from .export_xlsx import clean_text

    cats = data.get("categories") or []
    cols = data.get("metrics") or []
    totals = data.get("totals") or []
    grps = data.get("groups")

    wb = Workbook(); ws = wb.active; ws.title = "Pivot"
    hdr_fill = PatternFill("solid", fgColor=_HEADER_HEX)
    hdr_font = Font(bold=True, color=_HEADER_TEXT_HEX)
    grp_fill = PatternFill("solid", fgColor=_GROUP_HEX)
    tot_fill = PatternFill("solid", fgColor=_TOTAL_HEX)
    bold = Font(bold=True)
    top = Border(top=Side(style="thin", color="D1D5DB"))
    right = Alignment(horizontal="right", vertical="center")

    headers = [str(body.get("rowsLabel") or "")] + [str(m.get("label") or "") for m in cols]
    for ci, h in enumerate(headers, start=1):
        c = ws.cell(row=1, column=ci, value=clean_text(h))
        c.data_type = "s"   # T2411: a label is text, never a live formula
        c.fill = hdr_fill; c.font = hdr_font
    ws.freeze_panes = "A2"
    codes = [_pivot_num_format(m) for m in cols]

    state = {"r": 2}
    def _row(label, vals, font=None, fill=None, border=None, indent=False):
        r = state["r"]
        c0 = ws.cell(row=r, column=1, value=clean_text(("    " + label) if indent else label))
        c0.data_type = "s"   # T2411
        if font: c0.font = font
        if fill: c0.fill = fill
        if border: c0.border = border
        for ci, v in enumerate(vals, start=2):
            c = ws.cell(row=r, column=ci, value=(float(v) if isinstance(v, (int, float)) else clean_text(v)))
            if isinstance(c.value, str):
                c.data_type = "s"   # T2411
            c.alignment = right
            if codes[ci - 2]: c.number_format = codes[ci - 2]
            if font: c.font = font
            if fill: c.fill = fill
            if border: c.border = border
        state["r"] = r + 1

    if grps:
        for g in grps:
            _row(str(g.get("label") or ""), list(g.get("subtotals") or []), font=bold, fill=grp_fill)
            gm = g.get("metrics") or []
            for _lbl, ri in _pivot_group_rows(g, cats):
                _row(_lbl, [_pivot_at((gm[mi] or {}).get("data"), ri) if mi < len(gm) else None for mi in range(len(cols))], indent=True)
    else:
        for ri, cat in enumerate(cats):
            _row(str(cat), [_pivot_at(m.get("data"), ri) for m in cols])
    _row("Total", list(totals), font=bold, fill=tot_fill, border=top)

    ws.column_dimensions["A"].width = 26
    for ci in range(2, len(headers) + 1):
        ws.column_dimensions[get_column_letter(ci)].width = 15
    buf = BytesIO(); wb.save(buf); return buf.getvalue()


def _pivot_csv(data, body) -> bytes:
    """CSV twin of _pivot_xlsx: raw values (data, not presentation), BOM for
    Excel, the same row order as the screen."""
    import csv as _csv
    from io import StringIO
    cats = data.get("categories") or []
    cols = data.get("metrics") or []
    totals = data.get("totals") or []
    grps = data.get("groups")
    buf = StringIO()
    wcsv = _csv.writer(buf)
    from .router_export import _csv_safe   # T2411: =,@,tab lead neutralised like the table export
    wcsv.writerow([_csv_safe(str(body.get("rowsLabel") or ""))] + [_csv_safe(str(m.get("label") or "")) for m in cols])
    def _row(label, vals, indent=False):
        wcsv.writerow([_csv_safe(("    " + label) if indent else label)]
                      + ["" if v is None else _csv_safe(v) for v in vals])   # T2455 (R2-12): min/max of a text formula is a STRING cell
    if grps:
        for g in grps:
            _row(str(g.get("label") or ""), list(g.get("subtotals") or []))
            gm = g.get("metrics") or []
            for _lbl, ri in _pivot_group_rows(g, cats):
                _row(_lbl, [_pivot_at((gm[mi] or {}).get("data"), ri) if mi < len(gm) else None for mi in range(len(cols))], indent=True)
    else:
        for ri, cat in enumerate(cats):
            _row(str(cat), [_pivot_at(m.get("data"), ri) for m in cols])
    _row("Total", list(totals))
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


@router.post("/api/baserow/tables/{table_id}/pivot-export", dependencies=[turn(HEAVY_READ)])
def pivot_export(table_id: str, request: Request, body: dict = Body(...), current=Depends(get_current_user)):
    """T1031 S3/S12: CSV or XLSX of the CURRENT matrix. PDF is deliberately NOT
    here -- it goes through /api/pdf/widget and the shared Chromium renderer
    (the T839 rule: one paint per widget, no second ReportLab look)."""
    import json as _json
    import datetime as _dt
    from urllib.parse import quote
    fmt = str(body.get("format") or "xlsx").lower()
    if fmt not in ("csv", "xlsx"):
        raise HTTPException(status_code=400, detail="format must be csv | xlsx")
    # Same gate as the table export: the Interactions toggle's per-role perms,
    # mirrored server-side against the REAL role (router_export's exact shape).
    # T2455 (R2-11): ONE gate with the table export, not a copy of it -- the copy
    # here never asked about a named placeholder ('__linked__', the table id) with a
    # row list, so that shape exported with no Export switch read at all.
    from .router_export import _require_export_context
    _require_export_context(current, body, table_id)
    # T1111: the CORE, carrying this request's locale -- so the exported sheet
    # orders its rows in the same alphabet the screen does (T1101's whole point,
    # which the old endpoint-to-endpoint call never delivered).
    resp = narrow(current, body, _pivot_aggregate(table_id, body, current,   # same perms, same math
                  locale_from_headers(request.headers.get("x-collation-locale"),
                                      request.headers.get("accept-language"))))
    payload = _json.loads(bytes(resp.body).decode("utf-8"))
    title = (str(body.get("title") or "").strip() or "pivot")
    if fmt == "xlsx":
        content = _pivot_xlsx(payload, body)
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        content = _pivot_csv(payload, body)
        media = "text/csv; charset=utf-8"
    try:
        _tpl = _resolve_name_template(body.get("filename"), names={"widget": title, "view": title}) or ""
    except Exception:
        _tpl = str(body.get("filename") or "")
    base = _tpl or (title + "_" + _dt.date.today().isoformat())
    fn = (re.sub(r"[^\w\- ]+", "", base)[:80].strip() or "pivot") + "." + fmt
    ascii_fn = (fn.encode("ascii", "ignore").decode().strip()) or ("pivot." + fmt)
    cd = "attachment; filename=" + chr(34) + ascii_fn + chr(34) + "; filename*=UTF-8" + chr(39) + chr(39) + quote(fn)
    return Response(content=content, media_type=media, headers={"Content-Disposition": cd})
