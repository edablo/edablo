# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Chart view grouped aggregation (Epic E11, Slice 1).

Endpoint: POST /api/baserow/tables/{table_id}/chart-aggregate

Groups rows by an X dimension (single-select / link_row / date bucket) with an
optional secondary group (for stacking) and aggregates a Y field. Server-side
(psycopg2). Reuses _build_where_from_br_filters + pg.py + tenant guard + widget
permissions, and threads scopeRowIds (linked-widget scope, ANDed into WHERE).

Body: {pageId, widgetId, filters, scopeRowIds:[int]|null,
       x:{fieldId, dateBucket?, sort?('x'|'value'|'options'), order?('asc'|'desc'), includeEmpty?, filter?},
       group:{fieldId, filter?}|null,
       y:{fieldId?, agg, label?}}  agg in count|distinct|sum|avg|median|min|max
Output: {categories:[str], series:[{name,key,color,data:[num|None]}],
         meta:{xType,grouped,agg,bucket,dualAxis,format,formatY2}}
(T1183: meta.format / meta.formatY2 carry the SOURCE FIELD's number format
 -- {decimals,separator,prefix,suffix} -- so the axes and the tooltip print an
 aggregate the way the grid prints the cell. null for count aggregates and for
 fields with no number format; see number_format.py.)
(T1035: for a single-select group the series follow the option ORDER and carry
the option's raw chip hex in `color`; (empty) last, gray; None otherwise.)

T1109: a link dimension (X or group) may carry `filter` -- conditions on the
LINKED table's own fields, compiled by link_dim_filter.link_dim_filter_sql and
ANDed into the SHARED base_where, so the bars, the second axis and the drill
all narrow together. Grouping BY a link is new here too: the pivot had done it
since T1031, the chart refused it via _GROUP_UNSUPPORTED for no reason beyond
nobody having written the join.

All field refs are field_XXXX (D3). X type is derived from the field model
server-side (not trusted from the client).
"""
import datetime as _dt
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Body, Request
from fastapi.responses import JSONResponse

from .deps import get_current_user
from .schema_lookup import field_catalog, option_labels, secret_cols, select_options   # T1347 / T1486
from .permissions import blocked_cols_for_request as _perm_field_blocked, hidden_cols_for_request as _perm_hidden_cols
from .pg import pg_connect
from .row_access import require_table_read   # T2443
from .tenant_ids import row_ids   # T2430
from .query_caps import fetch_capped, refuse_if_capped   # T2430
from .filter_tree_shape import filter_text, object_part   # T2659
from .row_scope import scoped_where   # T1744: client filter + row boundary (it calls filters_sql for us)
from .filter_drops import panel_dropped   # T2301
from .filter_field_gate import reject_blocked_filter_fields, widget_config_filter_keys   # T1423, T1858
from .link_dim_filter import (resolve_link_dim as _resolve_link_dim,
                              link_dim_filter_sql as _link_dim_filter_sql)
from .router_export import _BR_HEX   # T1035: option chip hexes for chart series colors
from .collation import sort_key as _label_key, locale_from_headers   # T1090/T1101: order labels the reader's way
from .number_format import fetch_number_formats as _fetch_number_formats, format_for_agg as _format_for_agg   # T1183: axes and tooltip print the FIELD's format

router = APIRouter()
_MAX_GROUP_ROWS = 50000   # T2430

# T1483: the dimension constants and the type dispatch moved to the leaf
# backend/dim_sql.py, which the pivot resolves through too. Re-exported from
# here because router_pivot has imported them FROM this module since before
# that leaf existed -- the chart was a de-facto shared module that also served
# HTTP, and the import graph said so.
from .dim_sql import (dim_sql as _dim_sql, _DATE_FMT,           # noqa: F401
                      _SELECT_MODEL, _LINK_MODEL, _DATE_MODELS)
_NUMERIC_MODELS = {"numberfield", "ratingfield", "formulafield", "autonumberfield", "rollupfield", "countfield"}
# T1109: linkrowfield LEFT this set -- a link group now has its own branch
# (_resolve_link_dim, aliases gj/glt), exactly like the pivot's group dimension.
# What remains are the models with no single value to group BY.
_GROUP_UNSUPPORTED = {"multipleselectfield", "multiplecollaboratorsfield", "filefield"}

_NUM_AGGS = {"sum", "avg", "median", "min", "max"}
_ALL_AGGS = {"count", "distinct"} | _NUM_AGGS
_ZERO_FILL_AGGS = {"count", "distinct", "sum"}
# T1527 added "quarter". ⚠ router_pivot imports THIS set, so a bucket added here
# becomes acceptable there too -- and pivot gap-fills only month and year (its
# _RANGE_RE / _month_axis / _year_axis). That is safe today because the guard at
# router_pivot.py reads `bucket in ("month", "year")`, so a quarter pivot simply
# gets no gapless axis instead of a KeyError, and no pivot UI offers the value.
# If quarter is ever added to a pivot dropdown, give pivot a _quarter_axis first:
# the missing axis would otherwise show up as silently absent empty columns.
_BUCKETS = {"day", "week", "month", "quarter", "year"}
_EMPTY = "(empty)"


def _ser(v):
    if isinstance(v, (_dt.datetime, _dt.date)):
        return v.isoformat()
    if isinstance(v, _dt.timedelta):
        return v.total_seconds()
    if isinstance(v, Decimal):
        f = float(v)
        return int(f) if f == int(f) else round(f, 2)
    if isinstance(v, float):
        return int(v) if v == int(v) else round(v, 2)
    return v


def _fid(raw):
    s = str(raw or "")
    s = s[6:] if s.startswith("field_") else s
    try:
        return int(s)
    except (TypeError, ValueError):
        return None


def _agg_sql(agg, q):
    if agg == "count":
        return "COUNT(*)"
    if q is None and agg in ("distinct", "sum", "avg", "min", "max", "median"):
        # T2152 (GlitchTip 295): no value field + a non-count aggregate used to
        # die as `str + None` -> a 500; it is a bad request.
        raise HTTPException(400, "agg '" + agg + "' needs a value field (y)")
    if agg == "distinct":
        return "COUNT(DISTINCT " + q + ")"
    if agg == "sum":
        return "COALESCE(SUM(" + q + "::numeric), 0)"
    if agg == "avg":
        return "AVG(" + q + "::numeric)"
    if agg == "min":
        return "MIN(" + q + ")"
    if agg == "max":
        return "MAX(" + q + ")"
    if agg == "median":
        return "PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY " + q + "::numeric)"
    return None


def _select_order_colors(cur, fid):
    """({label: option index}, {label: chip hex}) for a single-select field (T1035, T2169)."""
    order, color = {}, {}
    for _i, (_oid, _v, _c) in enumerate(select_options(cur, fid)):   # T1486
        _lbl = str(_v)
        if _lbl not in order:
            order[_lbl] = _i
            color[_lbl] = _BR_HEX.get(_c)
    return order, color


def _sort_categories(cat_seen, cat_total, sort_by, desc, opt_order, loc, empty_key):
    """The X axis order: by value, by the select field's option order (T2169), or by label."""
    if sort_by == "value":
        return sorted(cat_seen, key=lambda c: cat_total.get(c, 0), reverse=desc)
    if sort_by == "options" and opt_order:
        after = len(opt_order)
        return sorted(cat_seen, key=lambda c: (c == _EMPTY, opt_order.get(c, after), _label_key(c, loc)),
                      reverse=desc)
    # T1090 S1: text categories order through backend/collation.py, the
    # server-side twin of the frontend collator. A bare (1, c) compares
    # code points, so a surname starting with L-with-stroke (U+0141) or
    # O-with-stroke lands after Z on an otherwise alphabetical axis --
    # those letters have no NFKD decomposition, unlike a/o/z + combining
    # mark, which is why only some diacritics looked broken.
    # The numeric branch keeps its lead slot so numbers still precede
    # text, and reverse=desc still mirrors the whole axis.
    def _ck(c):
        try:
            return (0, float(c), empty_key)
        except (TypeError, ValueError):
            return (1, 0.0, _label_key(c, loc))
    return sorted(cat_seen, key=_ck, reverse=desc)


@router.post("/api/baserow/tables/{table_id}/chart-aggregate")
def chart_aggregate(table_id: str, request: Request, body: dict = Body(...), current=Depends(get_current_user)):
    """T1111: the HTTP skin -- resolves the reader's collation locale off the
    request, then defers to _chart_aggregate. In-process callers (the PDF
    renderer) call the CORE; see the twin note on pivot_aggregate for what
    happens when they call the endpoint instead."""
    return _chart_aggregate(table_id, body, current,
                            locale_from_headers(request.headers.get("x-collation-locale"),
                                                request.headers.get("accept-language")))


_MAX_CHART_CELLS = 1_000_000   # categories x series of one chart


def _refuse_huge_chart(cats, series):
    """T2695: the matrix is built whole, so its size is asked first."""
    if len(cats) * len(series) > _MAX_CHART_CELLS:
        raise HTTPException(400, "Too many categories and series for one chart (%d x %d). "
                                 "Group by a field with fewer values or filter the records."
                                 % (len(cats), len(series)))


def _chart_aggregate(table_id: str, body: dict, current, loc):
    # T1101: the axis is ordered here, so it has to be ordered in the READER's
    # alphabet -- Polish puts Z-with-dot after every Z, German folds it into Z,
    # Swedish puts A-ring after Z entirely. The caller passes the locale the
    # browser's own collator resolved to, so the axis matches the grid this same
    # user is looking at. _empty_key is the filler for the third slot of a
    # numeric key, and depends on the locale, so it is computed per call.
    _empty_key = _label_key("", loc)
    tid = require_table_read(current, table_id, body.get("pageId"), body.get("widgetId"))
    filters = filter_text(body.get("filters"))
    _s = body.get("scopeRowIds")
    scope = row_ids(_s, 50000, "scopeRowIds") if isinstance(_s, list) else None   # T2430: ints, and a size cap (T2411)
    x = object_part(body.get("x"), "x")
    grp = object_part(body.get("group"), "group")
    y = object_part(body.get("y"), "y")

    x_fid = _fid(x.get("fieldId"))
    if not x_fid:
        raise HTTPException(400, "x.fieldId required")
    g_fid = _fid(grp.get("fieldId"))
    # T1109: conditions on the LINKED table behind a link dimension. Serialized
    # by the same toWhereString the widget filters use; validated (and rejected
    # for a non-link dimension) inside link_dim_filter_sql.
    x_filter = filter_text(x.get("filter"), "x.filter")
    g_filter = filter_text(grp.get("filter"), "group.filter")
    y_fid = _fid(y.get("fieldId"))
    agg = str(y.get("agg", "count")).lower()
    if agg not in _ALL_AGGS:
        raise HTTPException(400, "invalid agg: " + agg)
    if agg != "count" and not y_fid:   # T2087: distinct needs a column too
        raise HTTPException(400, "y.fieldId required for agg " + agg)

    y2 = object_part(body.get("y2"), "y2")
    y2_fid = _fid(y2.get("fieldId"))
    y2_agg = str(y2.get("agg", "")).lower()
    y2_on = y2_agg in _ALL_AGGS
    if y2_on and y2_agg != "count" and not y2_fid:
        raise HTTPException(400, "y2.fieldId required for agg " + y2_agg)

    bucket = str(x.get("dateBucket", "month")).lower()
    if bucket not in _BUCKETS:
        bucket = "month"
    include_empty = bool(x.get("includeEmpty", False))
    # T2169: 'options' = the select field's own option order (the order of the
    # process: New -> Quoted -> Ordered -> Done). Only a select X has one; any
    # other X falls back to the label order.
    _sort_raw = str(x.get("sort", "x")).lower()
    sort_by = _sort_raw if _sort_raw in ("value", "options") else "x"
    desc = str(x.get("order", "asc")).lower() == "desc"

    conn = pg_connect()
    try:
        cur = conn.cursor()
        field_rows = field_catalog(cur, tid)   # T1347
        fmodel = {fid: m for fid, _n, m in field_rows}
        # E18-S3: a role-blocked field must not leak its values as categories
        # (x/group) or aggregates (y/y2) -- field ids come from the client.
        _blocked = _perm_field_blocked(current, tid) | _perm_hidden_cols(current, body.get("pageId"), body.get("widgetId"))   # T2411: + columns this WIDGET hides (visibleTo)
        for _bf in (x_fid, g_fid, y_fid, y2_fid):
            if _bf and ("field_%d" % _bf) in _blocked | secret_cols(field_rows):   # T2693
                raise HTTPException(status_code=403, detail="No access to this field")
        if x_fid not in fmodel:
            raise HTTPException(400, "x.fieldId not on this table")
        if y_fid and y_fid not in fmodel:
            raise HTTPException(400, "y.fieldId not on this table")

        x_model = fmodel[x_fid]
        y_model = fmodel.get(y_fid)
        if agg in _NUM_AGGS and y_model not in _NUMERIC_MODELS:
            raise HTTPException(400, "agg '" + agg + "' requires a numeric field")
        if y2_on and y2_fid and y2_fid not in fmodel:
            raise HTTPException(400, "y2.fieldId not on this table")
        if y2_on and y2_agg in _NUM_AGGS and fmodel.get(y2_fid) not in _NUMERIC_MODELS:
            raise HTTPException(400, "y2 agg '" + y2_agg + "' requires a numeric field")

        # T1183: an aggregate is still a value OF the y field, so the axis ticks
        # and the tooltip print it the way the grid prints the cell -- thousands
        # separator, decimals and the "EUR" suffix come from the field, not from
        # a second set of controls in the chart config (the maintainer 2026-08-27). Read
        # here, where the cursor is known-clean: the y2 query below rolls the
        # transaction back on failure. Counts inherit nothing (T1031 S17).
        _nfmt = _fetch_number_formats(cur, [y_fid, y2_fid])
        y_format = _format_for_agg(_nfmt.get(y_fid), agg)
        y2_format = _format_for_agg(_nfmt.get(y2_fid), y2_agg) if y2_on else None

        base_from = '"database_table_' + str(tid) + '" t'
        join_sql = ""
        x_ltid = None
        # T1483: one dispatch, shared with the pivot. `kind` for a date is now
        # "date" where this function used to say "text" -- the only consumer of
        # x_kind here compares it to "select" (three places below), so the two
        # are interchangeable, and "date" is the honest name for a value the
        # expression already bucketed.
        x_expr, x_kind, x_join, x_ltid = _dim_sql(
            cur, current, tid, x_fid, fmodel, bucket, "j", "lt", "x")
        join_sql += x_join

        g_expr = None
        g_kind = None
        g_ltid = None
        if g_fid and g_fid in fmodel:
            g_model = fmodel[g_fid]
            if g_model == _SELECT_MODEL:
                g_expr = 't."field_' + str(g_fid) + '"'
                g_kind = "select"
            elif g_model == _LINK_MODEL:
                # T1109: stacking by a linked record -- the pivot has grouped on
                # a link since T1031, the chart merely never had the join. Its
                # own aliases (gj/glt) so an X link and a group link coexist.
                g_expr, g_join, g_ltid = _resolve_link_dim(cur, current, tid, g_fid, "gj", "glt", "group")
                join_sql += g_join
                g_kind = "text"
            elif g_model not in _GROUP_UNSUPPORTED:
                g_expr = 't."field_' + str(g_fid) + '"'
                g_kind = "raw"

        y_q = 't."field_' + str(y_fid) + '"' if y_fid else None
        agg_expr = _agg_sql(agg, y_q)
        if not agg_expr:
            raise HTTPException(400, "invalid agg: " + agg)

        _exempt = widget_config_filter_keys(current, body.get("pageId"), body.get("widgetId"), tid)   # T1858, T1869: every designer filter
        reject_blocked_filter_fields(filters, field_rows, _blocked, "filter", exempt=_exempt)   # T1423; T2460: widget-hidden columns too
        where_sql, where_params = scoped_where(cur, tid, filters, field_rows, current, dropped=(_dropped := []))   # T1744: + the row boundary; T2301 drops

        # T1109: the link-dimension filters. Compiled ONCE and appended to both
        # WHEREs below, because a drill that returns rows the bars never counted
        # is worse than no drill at all. Params are positional, so the order in
        # which the fragments join the WHERE must be the order in which their
        # params join the list -- x before group, both after the widget filter.
        xf_sql, xf_params = _link_dim_filter_sql(
            cur, current, x_ltid, x_filter, "lt", current["tenant_id"], "x.filter", exempt=_exempt)
        gf_sql, gf_params = _link_dim_filter_sql(
            cur, current, g_ltid, g_filter, "glt", current["tenant_id"], "group.filter", exempt=_exempt)
        dim_sql = xf_sql + gf_sql
        dim_params = list(xf_params) + list(gf_params)

        drill = body.get("drill")
        if isinstance(drill, dict):
            dwhere = "WHERE NOT t.trashed " + where_sql + dim_sql
            dparams = list(where_params) + list(dim_params)
            if isinstance(scope, list):
                dwhere += " AND t.id = ANY(%s)"; dparams.append(scope)
            # T1113: `categories` = the background drill ("all records of this
            # chart") on an axis trimmed by Top N. It carries the surviving keys
            # rather than the limit, because the trim is computed far BELOW this
            # branch -- an `x.limit` sent here would return before ever reaching
            # it and do nothing at all. Sending the keys is also exact: the drill
            # covers the bars actually on screen, ties and collation included.
            # A null in the list is the empty bucket, same as category=None.
            cats_in = drill.get("categories")
            if isinstance(cats_in, list):
                ck_txt = [str(c) for c in cats_in if c is not None]
                parts = []
                if ck_txt:
                    parts.append("(" + x_expr + ")::text = ANY(%s)")
                    dparams.append(ck_txt)
                if any(c is None for c in cats_in):
                    parts.append("(" + x_expr + ") IS NULL")
                # An empty surviving axis means an empty drill, never every row.
                dwhere += " AND (" + (" OR ".join(parts) if parts else "FALSE") + ")"
            else:
                ck = drill.get("category", None)
                if ck is None:
                    dwhere += " AND (" + x_expr + ") IS NULL"
                else:
                    dwhere += " AND (" + x_expr + ")::text = %s"; dparams.append(str(ck))
            if g_expr and ("group" in drill):
                gk = drill.get("group")
                if gk is None:
                    dwhere += " AND (" + g_expr + ") IS NULL"
                else:
                    dwhere += " AND (" + g_expr + ")::text = %s"; dparams.append(str(gk))
            dsql = "SELECT DISTINCT t.id FROM " + base_from + join_sql + " " + dwhere + " LIMIT 50000"   # T2411: a drill is a list of ids, bounded
            try:
                cur.execute(dsql, dparams)
                ids = [r[0] for r in cur.fetchall()]
            except Exception:
                conn.rollback()
                raise HTTPException(400, "chart drill failed")
            return JSONResponse({"rowIds": ids})

        base_where = "WHERE NOT t.trashed " + where_sql + dim_sql
        params = list(where_params) + list(dim_params)
        if not include_empty:
            base_where += " AND " + x_expr + " IS NOT NULL"
        if isinstance(scope, list):
            base_where += " AND t.id = ANY(%s)"
            params.append(scope)

        sel = [x_expr + " AS xk"]
        if g_expr:
            sel.append(g_expr + " AS gk")
        sel.append(agg_expr + " AS val")
        group_ord = ", ".join(str(i + 1) for i in range(1 + (1 if g_expr else 0)))
        sql = ("SELECT " + ", ".join(sel) + " FROM " + base_from + join_sql
               + " " + base_where + " GROUP BY " + group_ord)
        try:
            rows = fetch_capped(cur, sql, params, _MAX_GROUP_ROWS)   # T2430
        except Exception:
            conn.rollback()
            raise HTTPException(400, "aggregation failed (check field types / agg combination)")
        refuse_if_capped(rows, _MAX_GROUP_ROWS)   # T2430: after the handler, so its message is not replaced
        opt_ids = set()
        if x_kind == "select":
            opt_ids |= {r[0] for r in rows if r[0] is not None}
        if g_expr and g_kind == "select":
            opt_ids |= {r[1] for r in rows if r[1] is not None}
        optmap = {}
        if opt_ids:
            optmap = option_labels(cur, list(opt_ids))   # T1347

        # T1035: a select GROUP renders its series in the option ORDER (same
        # order in every stacked bar, so bars stay comparable) and each series
        # carries the option's raw chip hex so segments match the chips the
        # user sees in the grid. (empty) stays last, in neutral gray.
        # T2169: a select X carries both too -- the progress bar's single-bar
        # mode has its segments on X, and without this they arrived alphabetical
        # and colourless on screen AND on paper (both draw from this response).
        g_opt_order, g_opt_color = _select_order_colors(cur, g_fid) if (g_expr and g_kind == "select") else ({}, {})
        x_opt_order, x_opt_color = _select_order_colors(cur, x_fid) if x_kind == "select" else ({}, {})

        def xlabel(k):
            if k is None:
                return _EMPTY
            if x_kind == "select":
                return str(optmap.get(k, k))
            return str(k)

        def glabel(k):
            if k is None:
                return _EMPTY
            if g_kind == "select":
                return str(optmap.get(k, k))
            return str(k)

        y_label = y.get("label") or ("Count" if agg == "count" else agg)
        matrix = {}
        cat_seen = []
        ser_seen = []
        cat_total = {}
        cat_key = {}
        ser_key = {}
        for r in rows:
            xk = r[0]
            if g_expr:
                gk = r[1]
                val = _ser(r[2])
            else:
                gk = None
                val = _ser(r[1])
            xl = xlabel(xk)
            sl = glabel(gk) if g_expr else y_label
            if xl not in cat_total:
                cat_total[xl] = 0
                cat_seen.append(xl)
                cat_key[xl] = _ser(xk)
            if isinstance(val, (int, float)):
                cat_total[xl] += val
            if sl not in ser_key:          # T2695: a dict, not a walk of the list
                ser_seen.append(sl)
                ser_key[sl] = _ser(gk) if g_expr else None
            matrix[(xl, sl)] = val

        cats = _sort_categories(cat_seen, cat_total, sort_by, desc, x_opt_order, loc, _empty_key)

        try:
            _limit = int(x.get("limit") or 0)
        except (TypeError, ValueError):
            _limit = 0
        if _limit > 0 and len(cats) > _limit:
            _top = set(sorted(cat_seen, key=lambda c: cat_total.get(c, 0), reverse=True)[:_limit])
            cats = [c for c in cats if c in _top]

        if g_opt_order:
            _after = len(g_opt_order)
            # T1090 S1: same collation for the legend -- str(s) had the identical
            # code-point flaw, latent only because series labels are usually
            # option names. Option order still wins where the field defines one.
            series_order = sorted(ser_seen, key=lambda s: (s == _EMPTY, g_opt_order.get(s, _after), _label_key(s, loc)))
        else:
            series_order = sorted(ser_seen, key=lambda s: (s == _EMPTY, _label_key(s, loc)))
        _refuse_huge_chart(cats, series_order)
        def _series_color(s):
            if not (g_expr and g_kind == "select"):
                return None
            if s == _EMPTY:
                return _BR_HEX.get("gray")
            return g_opt_color.get(s)

        fill = 0 if agg in _ZERO_FILL_AGGS and not body.get("sparse") else None   # T2396: sparse (a scatter) = no records, no dot
        series = [
            {"name": s, "key": ser_key.get(s), "axis": "left", "color": _series_color(s),
             "data": [matrix.get((c, s), fill) for c in cats]}
            for s in series_order
        ]

        if y2_on:
            y2_q = 't."field_' + str(y2_fid) + '"' if y2_fid else None
            y2_expr = _agg_sql(y2_agg, y2_q)
            sql2 = ("SELECT " + x_expr + " AS xk, " + y2_expr + " AS val FROM "
                    + base_from + join_sql + " " + base_where + " GROUP BY 1")
            try:
                cur.execute(sql2, params)
                rows2 = cur.fetchall()
            except Exception:
                conn.rollback()
                rows2 = []
            y2map = {}
            for r in rows2:
                y2map[xlabel(r[0])] = _ser(r[1])
            fill2 = 0 if y2_agg in _ZERO_FILL_AGGS else None
            y2_label = y2.get("label") or ("Count" if y2_agg == "count" else y2_agg)
            series.append({"name": y2_label, "key": "__y2__", "axis": "right", "color": None,
                           "data": [y2map.get(c, fill2) for c in cats]})

        return JSONResponse({
            "categories": cats,
            "categoryKeys": [cat_key.get(c) for c in cats],
            # T2169: chip hex per category for a select X (None otherwise, and
            # gray for "(empty)"), parallel to `categories`.
            "categoryColors": [(_BR_HEX.get("gray") if c == _EMPTY else x_opt_color.get(c)) if x_opt_order else None
                               for c in cats],
            "series": series, "dropped_conditions": panel_dropped(_dropped),   # T2301: [] = the saved filter applied whole
            "meta": {
                "xType": x_kind,
                "grouped": bool(g_expr),
                "agg": agg,
                "bucket": bucket if x_model in _DATE_MODELS else None,
                "dualAxis": y2_on,
                # T1183: {decimals, separator, prefix, suffix} of the source
                # field, or null when there is nothing to inherit (a count, or a
                # field with no number format). Two entries, because the two
                # axes can aggregate different fields.
                "format": y_format,
                "formatY2": y2_format,
            },
        })
    finally:
        conn.close()
