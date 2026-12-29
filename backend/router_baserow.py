# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_baserow.py
# Zastępuje router_noco_meta.py — dane z Baserow zamiast NocoDB
# ZACHOWUJE te same ścieżki /api/baserow/* — frontend nie zmienia się
#
# T214 split: this file is now the READ core (get_table_data + the single-record
# delegate) plus the back-compat import hub. The rest of the old 1973-line
# monolith lives in sibling modules, each registering its own APIRouter (wired
# in main.py right next to this one):
#   baserow_client.py         -- transport + acting-user write identity
#   baserow_rows_common.py    -- row permission / link-display helpers
#   router_baserow_schema.py  -- tables / fields (uidt icons + cr sidecar) /
#                                workspace-users / select options
#   router_baserow_write.py   -- row PATCH / create / duplicate / delete / bulk-*
# Every name external modules import from router_baserow keeps working via the
# re-export blocks below -- do NOT trim them without grepping consumers.

import json
import threading   # T1981: full-load slots

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse

from .deps import get_current_user
from .person_keys import People   # T2617
from .table_reach import require_table_reachable   # T1953
from .schema_lookup import field_catalog, link_meta_many, masked, select_options as _select_options   # T1347
from .permissions import is_widget_accessible as _perm_is_widget_accessible, hidden_cols_for_request as _perm_hidden_cols, blocked_cols_for_request as _perm_field_blocked
from .row_link_mask import mask_hidden_links
from .permissions_fields import masked_link_cols_for_request as _perm_masked_links, mask_link_values as _mask_links   # T2139
from .tenant_context import require_table_in_tenant
from .tenant_ids import request_int   # T2513
from .tenant_manager import tenant_app_ids   # T2428 p5
from .scoped_cache import ScopedTTLCache
from . import sql_ident as _sid
from .filter_drops import panel_dropped   # T2301
from .row_scope import scoped_where   # T1744: the client filter AND the row boundary, in one call (it calls filters_sql for us)
from .filter_field_gate import reject_blocked_filter_fields, widget_config_filter_keys   # T1423, T1858  # AUD-12: extracted; re-export kept for back-compat

# T214 back-compat re-exports: transport + row helpers moved to leaf modules;
# every consumer doing `from .router_baserow import X` keeps working unchanged.
from .baserow_client import (  # noqa: F401
    BASEROW_TOKEN, BASEROW_URL, _br_internal_url, _DeadUserToken,
    _raise_br_error_body, _raise_br_http_error, _acting_login,
    _ensure_acting_token, _br_user_write, _br_as_user, _br_read, _pg,
)
from .baserow_rows_common import (  # noqa: F401
    _reject_hidden_write, _strip_blocked_row, _field_title_to_col,
    _SCALAR_DISPLAY_MODELS, _display_label, _link_display_col, chip_label_col, _is_api_request,
)
from .row_sort import order_by_sql   # T1841

from .turn_gates import full_load_turn   # T2696
router = APIRouter()


def _scoped_where_or_422(cur, tid, filters, field_rows, current, pageId, widgetId):
    """scoped_where, plus T1999: an API caller (personal token, connector) gets
    422 naming every condition the compiler could not build, instead of a
    silently WIDER answer. The panel keeps the logged drop (warn_dropped) -- a
    widget must not go blank over one stale condition -- and, since T2301, gets
    the drops that WIDENED its answer back as `dropped_conditions` on a 200, so
    the widget can say so. -> ((sql, params), panel_drops)."""
    dropped = []
    where = scoped_where(cur, tid, filters, field_rows, current, dropped=dropped)
    if dropped and _is_api_request(current, pageId, widgetId):
        raise HTTPException(status_code=422, detail={
            "error": "Some filter conditions could not be applied; the result would be "
                     "wider than the filter asked for.",
            "dropped_conditions": dropped})
    return where, panel_dropped(dropped)

# ── GET /api/baserow/tables/{table_id}/data ─────────────────────────

# T1455: the display names behind CreatedBy / LastModifiedBy. This query ran on
# EVERY data request -- once per widget, per SSE event, per poll -- and its
# answer changes only when someone is renamed or added. Cached for 60 s, which
# is the whole win: the query itself is cheap against a small table, but it was
# multiplied by every read in the system.
#
# NOT conditioned on the requested columns, deliberately: `_lmb` (who touched
# the row last) is attached to every row regardless of which fields the caller
# narrowed to with `fields=`, so a "no user columns requested" shortcut would
# blank the change-flash avatar instead of saving work.
#
# 60 s is the staleness this buys: a renamed or newly invited user shows the
# old name (or none) until the entry expires. That is the same trade the row
# cache makes at 15 s and the schema cache at 300 s.
_USER_MAP_TTL = 60
_MAX_ROW_IDS = 20000   # T2428 p5: well above any real scope, well below the 65 535 bind-parameter limit
_MAX_ANCESTOR_IDS = 5000
_MAX_ANCESTOR_DEPTH = 64
_user_map_cache = ScopedTTLCache('user names', _USER_MAP_TTL, maxsize=64)   # tenant_id -> {uid: name}


def _logins_by_uid(current):
    """{auth_user id: panel login} of THIS tenant's write identities (T2434)."""
    from .baserow_identity import panel_logins_by_uid
    from .pg import PgError
    from .observability.swallow import swallow
    try:
        return panel_logins_by_uid(current["tenant_id"])
    except PgError as exc:
        swallow("router_baserow.logins_by_uid", err=str(exc))
        return {}


def _user_name_map(cur, tenant_id):
    """{auth_user id: display name} of the people of THIS tenant's workspaces
    (T2428 p5: it read auth_user of the whole instance, every tenant's names)."""
    hit = _user_map_cache.get(tenant_id)
    if hit:
        return hit
    out = {}
    app_ids = tenant_app_ids(tenant_id)
    if app_ids:
        cur.execute(
            "SELECT DISTINCT u.id, u.first_name, u.last_name, u.email FROM auth_user u "
            "JOIN core_workspaceuser wu ON wu.user_id = u.id "
            "JOIN core_application a ON a.workspace_id = wu.workspace_id WHERE a.id = ANY(%s)",
            (app_ids,))
        for uid, fn, ln, email in cur.fetchall():
            out[uid] = (fn + ' ' + ln).strip() if (fn or ln) else email
    _user_map_cache.put(tenant_id, out)
    return out


# T1981: at most _FULL_LOAD_SLOTS whole-table reads (limit=0, no row filter)
# build their payload at once in this process. Each one materialises every row,
# every link chip and then the JSON body; a burst of them (an n8n backfill fanned
# out by SSE to every open tab) took LIVE past its 4 GB cgroup limit three times
# (2026-10-21 21:37, 2026-10-22 08:12, 08:16). The rest WAIT for a slot rather
# than allocate in parallel; a wait longer than _FULL_LOAD_WAIT_S answers 503 so
# a pile-up cannot also starve the AnyIO thread pool that every sync route
# shares. Paged and single-row reads never take a slot.
_FULL_LOAD_SLOTS = threading.BoundedSemaphore(3)
_FULL_LOAD_WAIT_S = 20
_PAGE_ROWS_MAX = 5000   # a bigger positive limit is a whole-table read by another spelling


def is_full_load(limit, row_id, row_ids):
    # T2412 p1: limit<=0 (0 and the negative spelling) is the whole table; a long row_ids list is nearly as big
    return not (0 < limit <= _PAGE_ROWS_MAX or row_id is not None or (row_ids and row_ids.count(",") < 1000))


def _take_full_load_slot(limit, row_id, row_ids):
    if not is_full_load(limit, row_id, row_ids):
        return None
    if not _FULL_LOAD_SLOTS.acquire(timeout=_FULL_LOAD_WAIT_S):
        raise HTTPException(status_code=503, detail="Server busy loading tables -- retry shortly")
    return _FULL_LOAD_SLOTS


@router.get("/api/baserow/tables/{table_id}/data", dependencies=[full_load_turn])
def get_table_data(
    table_id: str, limit: int = 200, fields: str = "", filters: str = "", row_id: int = None, row_ids: str = "",
    pageId: str = None, widgetId: str = None,
    offset: int = 0, count: int = 0,   # T108: windowed row loading (LIMIT/OFFSET + total for scroll size)
    sort: str = "",   # T1841: "-field_7012,id" -> server-side ORDER BY (backend/row_sort.py)
    current=Depends(get_current_user)
):
    if not _perm_is_widget_accessible(current, pageId, widgetId):
        raise HTTPException(status_code=403, detail="Your role is not allowed to access this widget")
    tid = request_int(table_id, "table id")
    require_table_in_tenant(tid, current["tenant_id"])
    require_table_reachable(current, tid)   # T1953: no visible page/card leads here -> 403
    if not (0 <= int(offset or 0) <= 2**31 - 1 and 0 <= int(limit or 0) <= 2**31 - 1):   # T2147: was a PG "bigint out of range" = 500
        raise HTTPException(status_code=422, detail="limit / offset out of range")
    _slot = _take_full_load_slot(limit, row_id, row_ids)   # T1981
    try:
        conn = _pg()
    except Exception:
        if _slot:
            _slot.release()
        raise
    try:
        cur = conn.cursor()
        # Virtual fields: no physical column in database_table_{tid}
        # Formula, Lookup, Count, Rollup all have stored computed columns in Baserow PostgreSQL
        VIRTUAL_MODELS = set()
        LINK_MODELS = {'linkrowfield'}
        field_rows = field_catalog(cur, tid)   # T1347
        if not field_rows:
            return JSONResponse({"list": []})
        requested = set(fields.split(",")) if fields else None
        # Physical columns (incl. single select)
        active = []           # (fid, fname, col, fmodel)
        link_fields = []      # (fid, fname, col)
        multiselect_fields = []  # (fid, fname)
        collaborator_fields = []  # (fid, fname)
        select_options = {}  # fid -> {option_id: text}
        for fid, fname, fmodel in field_rows:
            col = f"field_{fid}"
            if fmodel in VIRTUAL_MODELS:
                continue
            if fmodel in LINK_MODELS:
                if requested is None or col in requested:
                    link_fields.append((fid, fname, col))
                continue
            if fmodel == 'multiplecollaboratorsfield':
                if requested is None or col in requested:
                    collaborator_fields.append((fid, fname))
                continue
            if fmodel == 'multipleselectfield':
                if requested is None or col in requested:
                    multiselect_fields.append((fid, fname))
                continue
            if requested is None or col in requested:
                active.append((fid, fname, col, fmodel))
                if fmodel == 'singleselectfield':
                    select_options[fid] = {oid: val for oid, val, _c in _select_options(cur, fid)}   # T1347
        if not active and not link_fields and not multiselect_fields and not collaborator_fields:
            return JSONResponse({"list": []})
        # Pre-fetch user map for CreatedBy/LastModifiedBy
        people = People(current)   # T2617: no colleague's address in a cell
        user_map = {k: people.label(v) for k, v in _user_name_map(cur, current['tenant_id']).items()}   # T1455
        # Fetch physical columns
        col_selects = ", ".join('"' + col + '"' for _, _, col, _ in active) if active else ""
        reject_blocked_filter_fields(filters, field_rows, _perm_field_blocked(current, tid), "filter",   # T1423
                                     exempt=widget_config_filter_keys(current, pageId, widgetId, tid))   # T1858: designer filter exempt
        # T1744: the row boundary rides WITH the client filter -- scoped_where
        # returns both AND-ed, so this read cannot acquire one without the other.
        (where_sql, where_params), _dropped_panel = _scoped_where_or_422(cur, tid, filters, field_rows, current, pageId, widgetId)   # T1999, T2301
        _no_limit = limit <= 0
        _lsql = '' if _no_limit else ' LIMIT %s'
        _lpar = () if _no_limit else (limit,)
        _osql = ' OFFSET %s' if offset and offset > 0 else ''   # T108: window offset
        _opar = (offset,) if offset and offset > 0 else ()
        row_id_sql = " AND t.id = %s" if row_id is not None else ""
        row_id_par = (row_id,) if row_id is not None else ()
        row_ids_sql = ""
        row_ids_par = ()
        if row_ids:
            try:
                _rid_list = [int(x) for x in row_ids.split(",") if x.strip()]
            except (ValueError, TypeError):
                _rid_list = []
            if len(_rid_list) > _MAX_ROW_IDS:   # T2428 p5: past 65 535 bind params psycopg2 answers 500
                raise HTTPException(status_code=422, detail=f"Too many row ids (max {_MAX_ROW_IDS})")
            _ph = ",".join(["%s"] * len(_rid_list))
            row_ids_sql = f" AND t.id IN ({_ph})" if _rid_list else " AND false"   # ids asked, none valid: no rows
            row_ids_par = tuple(_rid_list)
        # T108: optional total count for windowed scroll size (client asks only on the first window)
        _total = None
        if count:
            cur.execute(
                f'SELECT COUNT(*) FROM "database_table_{tid}" t WHERE NOT t.trashed {where_sql}{row_id_sql}{row_ids_sql}',
                (*where_params, *row_id_par, *row_ids_par)
            )
            _total = cur.fetchone()[0]
        _order = order_by_sql(sort, field_rows, _perm_field_blocked(current, tid) if sort else set())   # T1841
        if col_selects:
            sql = f'SELECT t.id, t.last_modified_by_id, {col_selects} FROM "database_table_{tid}" t WHERE NOT t.trashed {where_sql}{row_id_sql}{row_ids_sql}{_order}{_lsql}{_osql}'
        else:
            sql = f'SELECT t.id, t.last_modified_by_id FROM "database_table_{tid}" t WHERE NOT t.trashed {where_sql}{row_id_sql}{row_ids_sql}{_order}{_lsql}{_osql}'
        cur.execute(sql, (*where_params, *row_id_par, *row_ids_par, *_lpar, *_opar))
        db_cols = [desc[0] for desc in cur.description]
        name_map     = {col: fname  for _, fname, col, _      in active}
        fid_by_col   = {col: fid    for fid, _, col, _         in active}
        fmodel_by_col = {col: fmodel for _, _, col, fmodel     in active}
        def _ser(v):
            import datetime as _dt
            from decimal import Decimal
            if isinstance(v, (_dt.datetime, _dt.date)): return v.isoformat()
            if isinstance(v, _dt.timedelta): return v.total_seconds()
            try:
                import uuid as _uuid
                if isinstance(v, _uuid.UUID): return str(v)
            except Exception: pass
            if isinstance(v, Decimal): return float(v)
            return v
        rows_raw = cur.fetchall()
        row_ids  = []
        rows     = []
        for row in rows_raw:
            d = {}
            for col, val in zip(db_cols, row):
                if col == "id":
                    d["Id"] = val
                    d["id"] = val
                    row_ids.append(val)
                elif col == "last_modified_by_id":
                    d["_lmb"] = {"id": val, "name": user_map.get(val)} if val is not None else None
                else:
                    fid    = fid_by_col.get(col)
                    fmodel = fmodel_by_col.get(col)
                    sv     = _ser(val)
                    # SingleSelect: resolve integer option-ID -> text
                    if fmodel == 'singleselectfield' and sv is not None and fid in select_options:
                        sv = select_options[fid].get(sv, sv)
                    # CreatedBy / LastModifiedBy: resolve user ID -> display name
                    if fmodel in ('createdbyfield', 'lastmodifiedbyfield') and sv is not None:
                        sv = user_map.get(sv, sv)
                    d[name_map.get(col, col)] = masked(fmodel, sv)   # T2693
            rows.append(d)
        # Fetch link row fields - Baserow uses database_relation_{lrow_rel_id}
        # Columns: table{tid}model_id (source) and table{rtid}model_id (related)
        if link_fields and row_ids:
            from .permissions import _field_meta_fields   # T22: link display field
            _fm_link = _field_meta_fields(tid, current["tenant_id"]) or {}
            # T1006 S3: ONE metadata query for every link field instead of one per
            # field. BOM asks for 38 link fields, i.e. 38 round trips (44ms and 38
            # of the request's 117 queries) to read three columns each. The scans
            # over the relation tables below cannot merge -- each link field has
            # its own database_relation_* table -- but this lookup can.
            _link_meta = {k: v[:3] for k, v in link_meta_many(cur, [_lf[0] for _lf in link_fields]).items()}   # T1347
            for fid, fname, _col in link_fields:
                r = _link_meta.get(fid)
                if not r:
                    for d in rows: d[fname] = []
                    continue
                rtid, lrow_rel_id, related_fid = r[0], r[1], r[2]
                # T1153: one rule, in sql_ident.link_relation_cols (four copies
                # had drifted; the compiler's missing one was a 500).
                src_col, dst_col = _sid.link_relation_cols(tid, rtid, fid, related_fid)
                rel_tbl = _sid.rel(lrow_rel_id)   # T1347
                # T22: chip label column = field_meta displayFieldId (scalar field
                # on the related table) or the related table's primary as fallback.
                pfield_col = chip_label_col(cur, rtid, _link_display_col(cur, rtid, fid, _fm_link)[0], current)   # T2692
                # T1156: join the TARGET table and drop trashed rows. The
                # junction survives a delete (that is what makes Restore work),
                # so reading it alone served deleted records as ordinary chips --
                # labelled, counted, indistinguishable from live ones. Measured on
                # northwind: 458 of ~137k references, and 414 of those had no trash
                # entry at all, so Baserow's cleanup was never going to remove
                # them and the UI could never restore them: those chips lied
                # permanently, not for the three-day trash window. The house rule
                # ("always WHERE NOT trashed") simply had not reached this query;
                # router_links.py:339 gets it right for the same feature's
                # children, which is why a levels badge and its expanded list
                # disagreed (T1131 verify).
                cur.execute(
                    f'SELECT j."{src_col}", j."{dst_col}" FROM "{rel_tbl}" j '
                    f'JOIN "database_table_{rtid}" ch ON ch.id = j."{dst_col}" AND ch.trashed = false '
                    f'WHERE j."{src_col}" = ANY(%s) ORDER BY j.id',
                    (row_ids,)
                )
                relations = cur.fetchall()
                related_ids = list({r[1] for r in relations})
                display_map = {}
                if related_ids and pfield_col:
                    placeholders = ",".join(["%s"] * len(related_ids))
                    cur.execute(
                        f'SELECT id, "{pfield_col}" FROM "database_table_{rtid}" WHERE id IN ({placeholders})',
                        related_ids
                    )
                    for rid, rval in cur.fetchall():
                        display_map[rid] = _display_label(rval) or "Unnamed row"
                row_links = {}
                for src_row_id, dst_row_id in relations:
                    row_links.setdefault(src_row_id, []).append({
                        "id": dst_row_id,
                        "value": display_map.get(dst_row_id, str(dst_row_id))
                    })
                for d in rows:
                    d[fname] = row_links.get(d["Id"], [])


        # Fetch multiple-collaborators fields (junction: database_multiplecollaborators_{fid})
        if collaborator_fields and row_ids:
            for fid, fname in collaborator_fields:
                src_col  = f"table{tid}model_id"
                user_col = f"multiplecollaboratorsfield{fid}user_id"
                mc_tbl   = f"database_multiplecollaborators_{fid}"
                try:
                    cur.execute(
                        f'SELECT mc."{src_col}", u.id, u.first_name, u.last_name, u.email '
                        f'FROM "{mc_tbl}" mc '
                        f'LEFT JOIN auth_user u ON u.id = mc."{user_col}" '
                        f'WHERE mc."{src_col}" = ANY(%s) '
                        f'ORDER BY mc.id',
                        (row_ids,)
                    )
                    mc_rels = cur.fetchall()
                    row_mc = {}
                    logins = _logins_by_uid(current) if mc_rels else {}   # T2434: login, not the stand-in address
                    for src_id, uid, first, last, email in mc_rels:
                        email = logins.get(uid) or email
                        name = ((first or "") + " " + (last or "")).strip() or email or ""
                        row_mc.setdefault(src_id, []).append({"id": uid, "name": people.label(name), "email": people.address(email or "")})
                    for d in rows:
                        d[fname] = row_mc.get(d["Id"], [])
                except Exception as exc:
                    print(f"[collaborators] fetch error field {fid}: {exc}")
                    for d in rows:
                        d[fname] = []
        # Fetch multiple-select fields (junction table: database_multipleselect_{fid})
        if multiselect_fields and row_ids:
            for fid, fname in multiselect_fields:
                src_col = f"table{tid}model_id"
                opt_col = f"multipleselectfield{fid}selectoption_id"
                ms_tbl  = f"database_multipleselect_{fid}"
                try:
                    cur.execute(
                        f'SELECT ms."{src_col}", so.value, so.color '
                        f'FROM "{ms_tbl}" ms '
                        f'LEFT JOIN database_selectoption so ON so.id = ms."{opt_col}" '
                        f'WHERE ms."{src_col}" = ANY(%s) '
                        f'ORDER BY so."order"',
                        (row_ids,)
                    )
                    ms_rels = cur.fetchall()
                    row_ms = {}
                    for src_id, opt_val, opt_color in ms_rels:
                        row_ms.setdefault(src_id, []).append({
                            "value": opt_val or "",
                            "color": opt_color or ""
                        })
                    for d in rows:
                        d[fname] = row_ms.get(d["Id"], [])
                except Exception as exc:
                    print(f"[multiselect] fetch error field {fid}: {exc}")
                    for d in rows:
                        d[fname] = []
        # T1081: section-rule verdicts, computed HERE because this is the last
        # moment the row is whole. A rule whose controller is role-restricted
        # would otherwise be answered by the client against a hole -- confidently
        # and wrongly. One boolean per section leaks nothing the section's own
        # presence does not already leak; the value it was answered from stays.
        # Single-record reads only (the record-detail path), so a grid pays zero.
        _sec_rules = None
        if row_id is not None and rows:
            try:
                from .section_rules import section_verdicts
                _sec_rules = section_verdicts(tid, rows[0], field_rows, current.get("tenant_id"), current)
            except Exception:
                _sec_rules = None
        # E4 1b + E18-S3 + T2139: field-level strip and the "No access" link mask.
        mask_hidden_links(cur, rows, field_rows, current)   # T2697: a link to a row the role does not see
        _strip_and_mask(rows, field_rows, current, tid, pageId, widgetId)
        if _sec_rules:
            rows[0]["_sectionRules"] = _sec_rules
        # T137 S1: stamp per-tenant signed file tokens (sig/exp) onto every
        # attachment object in the payload. This is THE guarded row-serving
        # path (require_table_in_tenant + role strips already passed -> the
        # caller proved access to the record carrying the file), so minting
        # here is exactly the authz proof the file/thumbnail proxies verify.
        # Covers file cells AND attachment lookups (single_file array
        # formulas) -- detection is by object shape, not field model.
        try:
            from .file_tokens import enrich_files as _ft_enrich
            _ft_enrich(rows, current.get("tenant_id"))
        except Exception:
            pass
        _resp = {"list": rows}
        if _total is not None:
            _resp["total"] = _total          # T108: windowed scroll size
        if _dropped_panel:
            _resp["dropped_conditions"] = _dropped_panel   # T2301: the answer is WIDER than the saved filter
        return JSONResponse(_resp)
    finally:
        conn.close()
        if _slot:
            _slot.release()   # T1981

def role_columns(current, tid, pageId=None, widgetId=None):
    """(columns left out for this caller, link columns that read "No access")."""
    w_hidden = _perm_hidden_cols(current, pageId, widgetId)
    masked = _perm_masked_links(current, tid) - w_hidden
    return w_hidden | (_perm_field_blocked(current, tid) - masked), masked


def _strip_and_mask(rows, field_rows, current, tid, pageId, widgetId):
    """Drop the columns the caller may not see (per-widget visibleTo + field_meta
    roleAccess, rows keyed by field TITLE) and, T2139, keep a link into a table
    hidden from the role as a column whose value is the "No access" marker --
    no id, no record name."""
    hidden_cols, masked = role_columns(current, tid, pageId, widgetId)
    if not (hidden_cols or masked):
        return
    title_by_col = {f"field_{fid}": fname for fid, fname, _m in field_rows}
    hidden_titles = {title_by_col[c] for c in hidden_cols if c in title_by_col}
    masked_titles = {title_by_col[c] for c in masked if c in title_by_col}
    for d in rows:
        for t in hidden_titles:
            d.pop(t, None)
        if masked_titles:
            _mask_links(d, masked_titles)


# ── GET /api/baserow/tables/{table_id}/data/{row_id} ────────────────
@router.get("/api/baserow/tables/{table_id}/data/{row_id}")
def get_table_record(table_id: str, row_id: int, pageId: str = None, widgetId: str = None, exact: int = 0,
                     current=Depends(get_current_user)):
    # T2579: exact=1 -- selects, people and decimals with the values a write takes back (row_exact.py).
    # Perf (A, 2026-07-09): this single-record read used to hit Baserow REST
    # (_br_read), which recomputes the ENTIRE row -- resolving every
    # link/rollup/lookup/formula over all related rows -- so a content-heavy
    # project row (e.g. table 857 row 230: 1331 linked rows across 9 link fields)
    # took ~3s per record switch. The grid/list endpoint get_table_data already
    # reads the same row straight from Postgres (materialized computed columns +
    # relation/junction tables) in ~30ms, and already does everything this
    # endpoint did by hand: last-modifier (_lmb), T22 link display-field override
    # (_link_display_col), and the field-level role strip. Its row shape is the
    # one the record widgets consume anyway (it IS the grid's shape;
    # FieldValue/SingleSelectControl already accept both the scalar PG shape and
    # the old REST dict/array shape), so delegating here also REMOVES the
    # long-standing REST-vs-PG drift the frontend had to shim (e.g. scalar-lookup
    # unwrap in FieldDisplay). ~100x faster; tenant isolation + widget access +
    # field strip are all enforced inside get_table_data. See PERF probes.
    resp = get_table_data(
        table_id=table_id, limit=1, row_id=row_id,
        pageId=pageId, widgetId=widgetId, current=current,
    )
    _body = resp.body
    if isinstance(_body, (bytes, bytearray)):
        _body = _body.decode("utf-8")
    _rows = json.loads(_body).get("list", [])
    if not _rows:
        raise HTTPException(status_code=404, detail="Row not found")
    if exact:
        from .ai_data_tools import _fields
        from .row_exact import exact as _exact
        tid = request_int(table_id, "table id")
        _exact(current, tid, _fields(current, tid), _rows)
    return JSONResponse(_rows[0])

# T2274: a table drawn as a hierarchy keeps the FAMILY of every row a viewer filter
# (user tab / dropdown) kept -- the ancestors the filter dropped come back here, in
# ONE round trip whatever the depth. `filters` is the BASE layer only (developer
# filter + quick/user conditions the client chose to keep server-side), `row_ids`
# the embedded scope; both apply exactly as on /data, because every level is read
# THROUGH get_table_data -- same field resolution, same role strip, same gates.
@router.get("/api/baserow/tables/{table_id}/ancestors")
def get_table_ancestors(
    table_id: str, ids: str = "", parent: str = "", fields: str = "", filters: str = "", row_ids: str = "",
    pageId: str = None, widgetId: str = None,
    current=Depends(get_current_user),
):
    from .export_tree import ancestor_closure
    tid = request_int(table_id, "table id")
    require_table_in_tenant(tid, current["tenant_id"])
    require_table_reachable(current, tid)   # T2428 p5: before any field catalog is read
    if len(ids) > _MAX_ANCESTOR_IDS * 12 or len(row_ids) > _MAX_ROW_IDS * 12:   # cheap pre-check before split
        raise HTTPException(status_code=422, detail="Too many ids")
    try:
        pfid = int(str(parent).replace("field_", ""))
        seed = [str(int(x)) for x in ids.split(",") if x.strip()]
        scope = {str(int(x)) for x in row_ids.split(",") if x.strip()} if row_ids else None
    except ValueError:
        raise HTTPException(status_code=422, detail="ids / parent / row_ids must be numeric")
    if len(seed) > _MAX_ANCESTOR_IDS or (scope is not None and len(scope) > _MAX_ROW_IDS):
        raise HTTPException(status_code=422, detail=f"Too many ids (max {_MAX_ANCESTOR_IDS} ids, {_MAX_ROW_IDS} row_ids)")
    if not seed:
        return JSONResponse({"list": []})
    conn = _pg()
    try:
        title = next((n for f, n, _m in field_catalog(conn.cursor(), tid) if f == pfid), None)
    finally:
        conn.close()
    if title is None:
        raise HTTPException(status_code=422, detail="parent is not a field of this table")
    if fields and f"field_{pfid}" not in fields.split(","):
        fields = fields + f",field_{pfid}"

    def fetch(want):
        want = [w for w in want if scope is None or w in scope]
        if not want:
            return []
        got = []
        for i in range(0, len(want), 5000):   # T2428 p5: a wide level never goes past the row_ids cap in one call
            resp = get_table_data(table_id=str(tid), limit=0, fields=fields, filters=filters,
                                  row_ids=",".join(want[i:i + 5000]), pageId=pageId, widgetId=widgetId, current=current)
            got.extend(json.loads(resp.body).get("list", []))
        return got

    seed_rows = [{"id": -(n + 1), title: [{"id": int(x)}]} for n, x in enumerate(seed)]   # int-ok: checked where seed is built
    rows = ancestor_closure(seed_rows, title, lambda r: r.get("id"), fetch)
    return JSONResponse({"list": rows})


# T214: imported LAST on purpose -- these modules pull from the leaf modules
# above (and, lazily at call time, from this hub), so by the time they load,
# every shared name already exists. The routers themselves are wired in main.py;
# these imports only keep the legacy `from .router_baserow import ...` surface
# (_TYPE_MAP for the AI routers, _FIELD_CACHE for rawdata_common invalidation,
# create_row_core for the form path) working unchanged.
from .router_baserow_schema import _TYPE_MAP, _FIELD_CACHE  # noqa: E402,F401
from .router_baserow_write import create_row_core  # noqa: E402,F401
