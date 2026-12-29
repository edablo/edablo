# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Footer aggregations - extracted from router_baserow.py.
Endpoint: POST /api/baserow/tables/{table_id}/aggregate
"""
import hashlib
import json
from fastapi import APIRouter, Depends, HTTPException, Body
from fastapi.responses import JSONResponse

from .deps import get_current_user
from .table_reach import require_table_reachable   # T1953
from .schema_lookup import field_catalog, link_meta, option_labels, SECRET_MODELS   # T1347
from . import sql_ident as _sid   # T1347
from .permissions import is_widget_accessible as _perm_is_widget_accessible, blocked_cols_for_request as _perm_field_blocked, hidden_cols_for_request as _perm_hidden_cols
from .pg import pg_connect
from .query_budget import QueryCanceled, TimeBudget, answers_when_stopped
from .scoped_cache import ScopedTTLCache   # T2443
from .tenant_context import require_table_in_tenant
from .tenant_ids import MAX_SCOPE_ROWS, request_int, row_ids   # T2404
# T2404, measured on LIVE 2026-12-17: the biggest table has 34,308 rows and 248 fields.
# 200,000 row ids is 6x the rows; 1,000 aggregations is 4x the fields.
MAX_AGGREGATIONS = 1000
from .filter_tree_shape import filter_text   # T2659
from .row_scope import scoped_where   # T1744: client filter + row boundary (it calls filters_sql for us)
from .filter_drops import panel_dropped   # T2301
from .filter_field_gate import reject_blocked_filter_fields, widget_config_filter_keys   # T1423, T1858

from .turn_gates import HEAVY_READ, turn
router = APIRouter()


def _pg():
    return pg_connect()


# == Footer aggregations (POST /api/baserow/tables/{table_id}/aggregate) ==
_AGG_VALID = frozenset({
    "none", "empty", "filled", "pct_empty", "pct_filled",
    "unique", "distribution",
    "min", "max", "sum", "avg", "median", "stddev", "variance",
    "earliest", "latest",
    "checked", "unchecked", "pct_checked", "pct_unchecked",
    "total_size",
})
_AGG_BOOL = {"checked", "unchecked", "pct_checked", "pct_unchecked"}
_AGG_JUNCTION_MODELS = {"linkrowfield", "multipleselectfield", "multiplecollaboratorsfield"}

def _agg_ser(v):
    import datetime as _dt
    from decimal import Decimal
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

@router.post("/api/baserow/tables/{table_id}/aggregate", dependencies=[turn(HEAVY_READ)])
@answers_when_stopped()
def aggregate_table(table_id: str, body: dict = Body(...), current=Depends(get_current_user)):
    """Footer aggregations. Same WHERE as the grid (reuses _build_where_from_br_filters),
    keyed by fieldId (rename-safe). Body: {filters, aggregations:[{fieldId,aggType}], includeRowCount}."""
    tid = request_int(table_id, "table id")
    require_table_in_tenant(tid, current["tenant_id"])
    if not _perm_is_widget_accessible(current, body.get("pageId"), body.get("widgetId")):
        raise HTTPException(status_code=403, detail="Your role is not allowed to access this widget")
    require_table_reachable(current, tid)   # T1953: no visible page/card leads here -> 403
    filters   = filter_text(body.get("filters"))
    agg_reqs  = body.get("aggregations", []) or []
    if not isinstance(agg_reqs, list) or not all(isinstance(r, dict) for r in agg_reqs):
        raise HTTPException(422, "aggregations must be a list of {fieldId, aggType}")   # T2432: was a 500
    if len(agg_reqs) > MAX_AGGREGATIONS:   # T2404
        raise HTTPException(422, "Too many aggregations in one request (at most %d, got %d)" % (MAX_AGGREGATIONS, len(agg_reqs)))
    inc_count = body.get("includeRowCount", True)

    # T1187: the grid this footer belongs to may be scoped to a LIST OF ROW IDS
    # rather than to filters -- a chart/stat drill ships the clicked segment that
    # way, and a linked-records widget ships the host record's links. Without this
    # the footer answered for the whole filtered table while the grid above it
    # showed nine rows: a number that is confident and wrong, which is the worst
    # kind. Semantics mirror useTableData and router_export (the export path has
    # had this since E1 S7a -- same parse, same fail-closed rule): a list
    # RESTRICTS, and a list that is empty or all-invalid restricts to NOTHING,
    # never silently back to the full table. Absent (None) -> no restriction.
    _scope  = body.get("scopeRowIds")
    _scoped = isinstance(_scope, list)
    _scope_ids = row_ids(_scope, MAX_SCOPE_ROWS) if _scoped else []   # T2404

    for r in agg_reqs:
        at = str(r.get("aggType", "none")).lower()
        if at not in _AGG_VALID:
            raise HTTPException(400, "invalid aggType: " + at)

    conn = _pg()
    try:
        cur = conn.cursor()
        field_rows = field_catalog(cur, tid)   # T1347
        fmodel_by_fid = {fid: fmodel for fid, _, fmodel in field_rows}
        valid_fids = set(fmodel_by_fid.keys())
        # E18-S3: aggregates over a role-blocked field disclose its values
        # (min/max ARE values) -- skip those requests for the REAL role.
        _blocked = _perm_field_blocked(current, tid) | _perm_hidden_cols(current, body.get("pageId"), body.get("widgetId"))   # T2411: + columns this WIDGET hides (visibleTo)

        reject_blocked_filter_fields(filters, field_rows, _blocked, "filter",   # T1423; T2460: widget-hidden columns too
                                     exempt=widget_config_filter_keys(current, body.get("pageId"), body.get("widgetId"), tid))   # T1858: designer filter exempt
        _dropped = []   # T2301
        where_sql, where_params = scoped_where(cur, tid, filters, field_rows, current, dropped=_dropped)   # T1744: + the row boundary
        base_from  = '\"database_table_' + str(tid) + '\" t'
        base_where = "WHERE NOT t.trashed " + where_sql
        # Folded into base_where (not bolted onto each query) because every
        # statement below is built as base_from + base_where and then appends
        # only parameter-free SQL -- so one clause here covers the row count,
        # distribution, empty/filled, unique, the boolean family and the EXPR
        # aggregates at once. An empty id list needs no special case: ANY of an
        # empty array matches no row, so the count comes back 0 and the
        # aggregates come back NULL, which is exactly the truth about a scope
        # that holds nothing.
        if _scoped:
            base_where += " AND t.id = ANY(%s::bigint[])"
            where_params = list(where_params) + [_scope_ids]

        budget = TimeBudget(cur)   # T2696: all statements of this request together
        row_count = None
        if inc_count:
            budget.arm()
            cur.execute('SELECT COUNT(*) FROM ' + base_from + ' ' + base_where, where_params)
            row_count = cur.fetchone()[0]

        results = {}
        # one answer per fieldId: of several requests for it only the last one counts
        for r in {str(r.get("fieldId", "")): r for r in agg_reqs if str(r.get("aggType", "none")).lower() != "none"}.values():
            at = str(r.get("aggType", "none")).lower()
            raw_key = str(r.get("fieldId", ""))
            fid_str = raw_key[6:] if raw_key.startswith("field_") else raw_key
            try:
                fid = int(fid_str)
            except (TypeError, ValueError):
                continue
            if at == "none" or fid not in valid_fids:
                continue
            if f"field_{fid}" in _blocked:   # E18-S3
                continue
            fmodel = fmodel_by_fid[fid]
            q = '\"field_' + str(fid) + '\"'
            if fmodel in SECRET_MODELS and at not in ("empty", "filled", "pct_empty", "pct_filled"):   # T2693
                continue
            budget.arm()
            try:
                total = row_count
                if total is None:
                    cur.execute('SELECT COUNT(*) FROM ' + base_from + ' ' + base_where, where_params)
                    total = cur.fetchone()[0]

                if fmodel in _AGG_JUNCTION_MODELS:
                    if at not in ("empty", "filled", "pct_empty", "pct_filled"):
                        continue
                    if fmodel == "linkrowfield":
                        lm = link_meta(cur, fid)
                        if not lm or not lm[1]:
                            results[raw_key] = {"type": at, "value": None}
                            continue
                        rtid, rel_id, twin_fid, _multi = lm
                        # T1347: a self-link's junction has from_/to_ columns, not
                        # table{tid}model_id. The hand-built name raised
                        # UndefinedColumn on every self-link (BOM 860 Rodzic,
                        # rel 1045) and the footer showed Filled/Empty as blank.
                        jt = _sid.rel(rel_id)
                        jcol, dcol = _sid.link_relation_cols(tid, rtid, fid, twin_fid)
                        # T2432: a link to a TRASHED row is not a value -- the
                        # same rule as the empty / not-empty filter.
                        live_target = _sid.live_link_target("j", dcol, rtid)
                    elif fmodel == "multipleselectfield":
                        live_target = ""
                        jt = "database_multipleselect_" + str(fid)
                        jcol = "table" + str(tid) + "model_id"
                    else:
                        live_target = ""
                        jt = "database_multiplecollaborators_" + str(fid)
                        jcol = "table" + str(tid) + "model_id"
                    exists_sql = ('EXISTS (SELECT 1 FROM \"' + jt + '\" j WHERE j.\"' + jcol
                                  + '\" = t.id' + live_target + ')')
                    cur.execute('SELECT COUNT(*) FROM ' + base_from + ' ' + base_where + ' AND ' + exists_sql, where_params)
                    filled = cur.fetchone()[0]
                    empty = total - filled
                    if at == "filled":     val = filled
                    elif at == "empty":    val = empty
                    elif at == "pct_filled": val = round(filled / total * 100, 1) if total else 0
                    else:                    val = round(empty / total * 100, 1) if total else 0
                    results[raw_key] = {"type": at, "value": val}
                    continue

                if fmodel == "filefield" and at == "total_size":
                    size_sql = (
                        "SELECT COALESCE(SUM((elem->>'size')::bigint),0) FROM " + base_from +
                        ", jsonb_array_elements(COALESCE(" + q + ",'[]'::jsonb)) AS elem " +
                        base_where
                    )
                    cur.execute(size_sql, where_params)
                    results[raw_key] = {"type": at, "value": _agg_ser(cur.fetchone()[0])}
                    continue

                if at == "distribution":
                    cur.execute('SELECT ' + q + ', COUNT(*) c FROM ' + base_from + ' ' + base_where + ' AND ' + q + ' IS NOT NULL GROUP BY ' + q + ' ORDER BY c DESC LIMIT 50', where_params)
                    rows = cur.fetchall()
                    if fmodel == "singleselectfield":
                        oids = [rr[0] for rr in rows if rr[0] is not None]
                        optmap = {}
                        if oids:
                            optmap = option_labels(cur, oids)   # T1347
                        dist = {str(optmap.get(k, k)): c for k, c in rows}
                    else:
                        dist = {str(k): c for k, c in rows}
                    cur.execute('SELECT COUNT(DISTINCT ' + q + ') FROM ' + base_from + ' ' + base_where, where_params)
                    uniq = cur.fetchone()[0]
                    top = dict(list(dist.items())[:10])
                    results[raw_key] = {"type": "distribution", "value": top, "uniqueCount": uniq}
                    continue

                if at in ("empty", "filled", "pct_empty", "pct_filled"):
                    cur.execute('SELECT COUNT(' + q + ') FROM ' + base_from + ' ' + base_where, where_params)
                    filled = cur.fetchone()[0]
                    empty = total - filled
                    if at == "filled":     val = filled
                    elif at == "empty":    val = empty
                    elif at == "pct_filled": val = round(filled / total * 100, 1) if total else 0
                    else:                    val = round(empty / total * 100, 1) if total else 0
                    results[raw_key] = {"type": at, "value": val}
                    continue

                if at == "unique":
                    cur.execute('SELECT COUNT(DISTINCT ' + q + ') FROM ' + base_from + ' ' + base_where, where_params)
                    results[raw_key] = {"type": at, "value": cur.fetchone()[0]}
                    continue

                if at in _AGG_BOOL:
                    b = "true" if at in ("checked", "pct_checked") else "false"
                    cur.execute('SELECT COUNT(*) FILTER (WHERE ' + q + ' = ' + b + ') FROM ' + base_from + ' ' + base_where, where_params)
                    cnt = cur.fetchone()[0]
                    if at in ("checked", "unchecked"):
                        val = cnt
                    else:
                        val = round(cnt / total * 100, 1) if total else 0
                    results[raw_key] = {"type": at, "value": val}
                    continue

                EXPR = {
                    "sum":      "SUM(" + q + ")",
                    "avg":      "AVG(" + q + "::numeric)",
                    "min":      "MIN(" + q + ")",
                    "max":      "MAX(" + q + ")",
                    "median":   "PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY " + q + ")",
                    "stddev":   "STDDEV_POP(" + q + "::numeric)",
                    "variance": "VAR_POP(" + q + "::numeric)",
                    "earliest": "MIN(" + q + ")",
                    "latest":   "MAX(" + q + ")",
                }
                expr = EXPR.get(at)
                if not expr:
                    continue
                cur.execute('SELECT ' + expr + ' FROM ' + base_from + ' ' + base_where, where_params)
                results[raw_key] = {"type": at, "value": _agg_ser(cur.fetchone()[0])}
            except QueryCanceled:
                raise   # a stopped calculation is not an empty total
            except Exception:
                try: conn.rollback()
                except Exception: pass
                results[raw_key] = {"type": at, "value": None}

        out = {"results": results}
        if inc_count:
            out["rowCount"] = row_count
        if panel_dropped(_dropped):
            out["dropped_conditions"] = panel_dropped(_dropped)   # T2301: totals over a WIDER set than saved
        return JSONResponse(out)
    finally:
        conn.close()


# == T2252: row counts for a data widget's filter TABS ==========================
# POST /api/baserow/tables/{table_id}/tab-counts
# Body: {pageId, widgetId, filters: {<tabKey>: <WHERE string>}, scopeRowIds?}
#   -> {counts: {<tabKey>: int | null}}
#
# COUNT only, no rows. The client builds each WHERE exactly as the grid does
# (that tab's condition AND every other active layer: the designer's filter, the
# dropdowns, the viewer's own filter, search), so the number on a tab is the
# number of rows the grid shows after a click on it. Every gate the grid read
# passes is passed here, in the same order: widget access, tenant, reachability,
# blocked filter fields (designer-config exempt), and scoped_where -- the client
# filter AND the row boundary -- so a count cannot see a row the grid would not.
#
# ONE request for all tabs: one auth, one connection, N COUNTs. Measured on the
# northwind BOM (4843 rows, 12 tabs) at 25-110 ms a COUNT through the full HTTP path,
# so the batch stays well under the 1 s the maintainer set as the limit (STEP 0 on T2252).
#
# Cached for _TAB_COUNT_TTL per reader (the row boundary is per account), so a
# tab click -- which changes no other layer -- does not recount everything.
# T2270: the key also carries the table's SSE write generation, so a write ends
# that table's entries at once; the TTL only bounds a write that sends no event.
_TAB_COUNT_TTL = 45
_TAB_COUNT_MAX_TABS = 60
_TAB_COUNT_CACHE_MAX = 2000
_tab_count_cache = ScopedTTLCache('tab counts', _TAB_COUNT_TTL, _TAB_COUNT_CACHE_MAX)   # T2443: key -> (count, dropped)


def _digest(text):
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).digest()


def _tab_count_reader_key(current):
    user = current.get("user") if isinstance(current.get("user"), dict) else {}
    sess = current.get("session") if isinstance(current.get("session"), dict) else {}
    return (str(current.get("tenant_id")), str(sess.get("login") or user.get("email") or user.get("id") or ""),
            str(user.get("role") or ""), str(sorted(user.get("roles") or []) if isinstance(user.get("roles"), list) else ""),
            json.dumps(sess.get("view_as"), sort_keys=True, default=str))   # T2443: previewing a role counts as that role


@router.post("/api/baserow/tables/{table_id}/tab-counts", dependencies=[turn(HEAVY_READ)])
def tab_counts(table_id: str, body: dict = Body(...), current=Depends(get_current_user)):
    tid = request_int(table_id, "table id")
    page_id, widget_id = body.get("pageId"), body.get("widgetId")
    require_table_in_tenant(tid, current["tenant_id"])   # 404 outranks everything (as the footer above)
    if not _perm_is_widget_accessible(current, page_id, widget_id):
        raise HTTPException(status_code=403, detail="Your role is not allowed to access this widget")
    require_table_reachable(current, tid)   # T1953
    wanted = body.get("filters")
    if not isinstance(wanted, dict):
        raise HTTPException(status_code=422, detail="filters must be an object {tabKey: where}")
    if len(wanted) > _TAB_COUNT_MAX_TABS:
        raise HTTPException(status_code=422, detail="too many tabs")
    # Same scope rule as the footer above (T1187): a list RESTRICTS, an empty
    # list restricts to nothing, absent means no restriction.
    _scope = body.get("scopeRowIds")
    _scoped = isinstance(_scope, list)
    _scope_ids = row_ids(_scope, MAX_SCOPE_ROWS) if _scoped else []   # T2404
    reader = _tab_count_reader_key(current)
    # T2512: a digest, not the list -- 200 000 ids are over 1 MB of key, times 2000 entries.
    scope_key = _digest(",".join(map(str, _scope_ids))) if _scoped else None
    # T2270: the table's write generation is part of the key, so a write (every
    # write broadcasts on SSE) makes THIS table's cached counts miss at once and
    # the client's SSE-driven recount gets fresh numbers; with no write a tab
    # click still answers from the cache. The TTL stays as the fallback for a
    # write that sends no event.
    from .sse import table_generation
    gen = table_generation(tid)
    counts, todo = {}, []
    drops = []   # T2301: the conditions any tab's count had to skip (WIDER), cached with the count
    for key, where in wanted.items():
        where = filter_text(where, "filters.%s" % str(key)[:60])
        ck = (reader, tid, gen, str(page_id), str(widget_id), scope_key, _digest(where))
        hit = _tab_count_cache.get(ck)
        if hit:
            counts[str(key)] = hit[0]
            drops.extend(hit[1])
        else:
            todo.append((str(key), where, ck))
    if todo:
        conn = _pg()
        try:
            cur = conn.cursor()
            field_rows = field_catalog(cur, tid)
            blocked = _perm_field_blocked(current, tid) | _perm_hidden_cols(current, page_id, widget_id)   # T2460: + columns this WIDGET hides
            exempt = widget_config_filter_keys(current, page_id, widget_id, tid)   # T1858
            budget = TimeBudget(cur)   # T2696: all tabs together
            for key, where, ck in todo:
                reject_blocked_filter_fields(where, field_rows, blocked, "filter", exempt=exempt)   # T1423
                _d = []
                w_sql, w_par = scoped_where(cur, tid, where, field_rows, current, dropped=_d)   # T1744: + the row boundary
                _d = panel_dropped(_d)   # T2301
                drops.extend(_d)
                sql = 'SELECT COUNT(*) FROM "database_table_' + str(tid) + '" t WHERE NOT t.trashed ' + w_sql
                params = list(w_par)
                if _scoped:
                    sql += " AND t.id = ANY(%s::bigint[])"
                    params.append(_scope_ids)
                with budget.limit():
                    cur.execute(sql, params)
                    n = int(cur.fetchone()[0])
                counts[key] = n
                _tab_count_cache.put(ck, (n, _d))
        finally:
            conn.close()
    out = {"counts": counts}
    if drops:
        out["dropped_conditions"] = panel_dropped(drops)   # T2301: dedup across tabs (shared layers repeat)
    return JSONResponse(out)
