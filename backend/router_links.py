# SPDX-License-Identifier: AGPL-3.0-or-later
"""Link-row endpoints (AUD-12 extraction from router_baserow.py).

search_link_options (linked-record picker), add_link / remove_link plus the
link helpers (_field_name_from_id, _link_related_table,
_build_where_from_view_filters). Bodies byte-identical; route strings
unchanged (/api/baserow/tables/{table_id}/links/... legacy aliases).

link_children (T17 List Levels): POST .../link-children -- lazy children of a
tree node; child-id resolution server-side (authoritative, uncapped), row
serialization delegated to get_table_data (single source, no duplicate builder).
"""
import logging
import threading
from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from .deps import get_current_user
from .collation import sort_key as _label_key, locale_from_headers   # T1994: picker order = reader's alphabet
from .table_reach import require_table_reachable, reachable_tables   # T1953
from . import sql_ident as _sid   # T1347
from .permissions import hidden_cols_for_request as _perm_hidden_cols, blocked_cols_for_request as _perm_field_blocked
from .schema_lookup import primary_field, link_meta, field_catalog   # T1347 / T1486
from .tenant_context import require_table_in_tenant
from .tenant_ids import field_number, request_int, require_field_in_table, row_ids as _row_ids   # T2443; T2512
from .row_access import require_table_read   # T2443
from .link_dim_filter import junction_cols, link_target_filter_sql   # T1157: link-relation mechanics live in ONE module
from .filter_field_gate import blocked_token_hits, widget_config_filter_keys   # T1869
from .router_baserow import _br_read, _br_as_user, _pg, _strip_blocked_row, _display_label, get_table_data
from .baserow_rows_common import _reject_hidden_write, _require_widget_op, _require_rows_in_scope, _row_scope_ids   # T1100 write gate; T1267 per-op role gate; T2371 row boundary
from .filter_patterns import contains, search_text   # T2443
from .row_scope import row_scope_id_clause   # T1744: a picker enumerates ROWS, so the boundary applies here too
from . import widget_scope as _ws            # T2161 pt 3: the picker marker and "names only"
# T1268: the picker-scope resolver moved to link_scope (it is not a route). Re-
# exported so router_ai_article / router_recordform keep importing it from here.
from .link_scope import (                                        # noqa: F401
    link_candidate_scope, _build_where_from_view_filters, _view_filters_as_tree,
)

router = APIRouter()

_log = logging.getLogger("edablo.router_links")

# T300: per-cell write lock for the link read-modify-write. add_link/remove_link
# read the row's CURRENT id list, mutate one id and PATCH the FULL list back --
# safe only if same-cell writes are serialized. Pre-T299 they were, by ACCIDENT:
# `async def` + the blocking urllib client pinned the single event loop, so the
# whole server executed one request at a time. T299 moved these handlers to the
# threadpool and the hidden serialization vanished -- a burst of N picker clicks
# ran N parallel read-modify-writes that all read the SAME initial list, each
# appended its one id, and each wrote back a one-element list; last write won and
# a multi-link field collapsed to a single record (the maintainer, 2026-07-30). The keyed
# lock restores serialization at the only granularity that needs it: one
# (table, row, field) cell. Different cells stay fully parallel and the event
# loop stays free (locks are held in threadpool threads, /api/health unaffected).
# Per-process only: DEV and LIVE backends are separate processes, so a
# simultaneous same-cell write from BOTH envs can still last-write-win --
# pre-existing before T299 too (two processes = two loops), cross-env editing of
# one cell is not a real workflow, and a PG advisory lock would pin a pool
# connection (12 total) across two Baserow round-trips -- not worth it.
_LINK_LOCKS: dict = {}
_LINK_LOCKS_GUARD = threading.Lock()

# T1157: one level of a tree is one request, and a level is what fits on a
# screen plus slack -- not a whole table. A caller with more parents than this
# is not painting a tree, and the cap keeps a single junction scan bounded.
_COUNT_MAX_PARENTS = 500
_MAX_IDS = 500   # T2512: row ids one request may name in its address (row_ids, keep, ids)

def _link_cell_lock(tid: int, row_id: int, fid: int) -> threading.Lock:
    key = (tid, row_id, fid)
    with _LINK_LOCKS_GUARD:
        lk = _LINK_LOCKS.get(key)
        if lk is None:
            # Bound the registry: on growth, drop idle locks (in-use ones stay).
            if len(_LINK_LOCKS) > 4096:
                for k in [k for k, v in _LINK_LOCKS.items() if not v.locked()][:2048]:
                    _LINK_LOCKS.pop(k, None)
            lk = threading.Lock()
            _LINK_LOCKS[key] = lk
        return lk

# Free-text field models the extended (T32 zone-B) link picker searches beyond
# the label/primary column. Same set as router_ai._FILL_TEXT_MODELS and the
# config_integrity text "kind" -- kept local to avoid importing the AI module
# (and its heavy deps) for five strings.
_TEXT_FIELD_MODELS = ("textfield", "longtextfield", "urlfield", "emailfield", "phonenumberfield")
# T2421: single letter -> base letter, exactly what the client fold
# (frontend/src/utils/textFold.js) yields for each; test_link_search_fold.py
# holds the two to that. Lowercase only: translate() runs after lower().
_FOLD_FROM = "ąćęłńóśźżáàâäãåçéèêëíìîïñòôöõúùûüýÿčďěňřšťůžőűĺľŕăşţ"
_FOLD_TO = "acelnoszzaaaaaaceeeeiiiinoooouuuuyycdenrstuzoullrast"


def _json_label(v):
    """The link display column may be a number / decimal / date field, in which
    case psycopg2 hands back Decimal / date objects that JSONResponse cannot
    serialize (-> "Object of type Decimal is not JSON serializable"). Coerce any
    non-string, non-null scalar to str for the option label; the front-end already
    String()-coerces before display and search, so nothing visible changes."""
    if v is None or isinstance(v, str):
        return v
    return _display_label(v)


# T1994: picker candidates follow the READER's alphabet. They used to come back in
# a bare SQL `ORDER BY "field_<label>"`, i.e. the Baserow DB collation (glibc
# en_US.utf8), which skips punctuation and symbols at the first level: on northwind
# table 857 the "_<emoji>" rows the maintainer keeps on top were scattered through the
# list and "_<emoji>Święto" sat last. A hand-written COLLATE would be one more
# copy of KL-283; the shared ICU key (collation.py) is the same engine the
# browser's Intl.Collator uses, and it puts "_" rows first, Ś after S.
# The SQL ORDER BY stays only where a LIMIT cuts the set (it picks WHICH rows);
# the order the reader sees is set here.
def _reader_locale(request):
    return locale_from_headers(request.headers.get("x-collation-locale"),
                               request.headers.get("accept-language"))


def _sort_options(items, loc):
    items.sort(key=lambda o: _label_key(o["label"], loc))
    return items


# ── Link field helpers ────────────────────────────────────────────
def _field_name_from_id(fid: int) -> str:
    conn = _pg()
    try:
        cur = conn.cursor()
        cur.execute("SELECT name FROM database_field WHERE id = %s", (fid,))
        r = cur.fetchone()
        return r[0] if r else None
    finally:
        conn.close()

def _link_related_table(fid: int) -> tuple:
    """Returns (related_table_id, primary_field_name)"""
    conn = _pg()
    try:
        cur = conn.cursor()
        r = link_meta(cur, fid)   # T1347
        if not r:
            return None, None
        rtid = r[0]
        _pid, pname = primary_field(cur, rtid)
        return rtid, (pname or "Name")
    finally:
        conn.close()

@router.get("/api/baserow/tables/{table_id}/links/{field_id}/options")
def search_link_options(
    table_id: str, field_id: str, request: Request, q: str = "",   # T1994: request -> reader's collation locale
    pageId: str = Query(None), widgetId: str = Query(None),
    layoutId: str = Query(None), recordWidgetId: str = Query(None),
    keep: str = Query(None), ext: str = Query(None), index: str = Query(None),
    rowId: str = Query(None), ctx: str = Query(None),
    dropId: str = Query(None),   # T868: runtime filter-dropdown id -> per-dropdown options filter
    draft: int = Query(0),       # T873: owner's editor/preview reads its own draft page config
    formId: str = Query(None),   # T948: create-form surface -> record_forms[form].widgets[recordWidgetId].config.linkFilter
    current=Depends(get_current_user)
):
    """Returns linked-table options via direct psycopg2.
    Respects link_row_limit_selection_view_id -- applies view filters if set.
    Scope resolution (link-limit view + developer link-filter + field blocks)
    lives in link_candidate_scope (T74), shared with /api/ai/article-suggest.
    """
    require_table_in_tenant(table_id, current["tenant_id"])
    require_table_reachable(current, table_id)   # T1953: no visible page/card leads here -> 403
    fid = field_number(field_id)
    q = search_text(q)   # T2443
    conn = _pg()
    try:
        cur = conn.cursor()
        _scope_info = {}
        related_tid, label_fid, scope_sql, scope_params = link_candidate_scope(
            cur, current, table_id, fid, pageId=pageId, widgetId=widgetId,
            layoutId=layoutId, recordWidgetId=recordWidgetId, rowId=rowId, ctx=ctx,
            dropId=dropId, draft=draft, formId=formId, scope_out=_scope_info)
        col = f'"field_{label_fid}"'  # quoted column
        tbl = f'"database_table_{related_tid}"'  # quoted table
        # Already-linked ids stay visible even if they no longer match the filter.
        keep_ids = _csv_ids(keep, "keep")   # T2512
        q_sql = f' AND {col}::text ILIKE %s' if q else ''
        q_par = [contains(q)] if q else []
        inner = f'1=1{q_sql}{scope_sql}'
        inner_params = [*q_par, *scope_params]
        # T1744: the row boundary on the RELATED table, and it sits OUTSIDE the
        # `keep` OR deliberately. `keep` exists so an already-linked row stays
        # visible even once it stops matching the picker's filter -- that is a
        # convenience about a FILTER. A row this role may not see is not a
        # filtering question, and inside the OR the boundary would have a
        # standing bypass: link the row once and it is visible forever.
        # T2161 pt 3: a table the role has NO page list of is closed to an
        # ordinary read, and this picker still has to offer its rows -- choosing
        # "Kontrahent" for a new order must not need a page of contractors. So
        # the read is made with the picker marker (widget_scope.picker_current:
        # the widget boundary steps aside for such a table, the row-scope rules
        # do not), and it then returns NAMES ONLY: the label column and nothing
        # searched or matched in any other field of the related table.
        _names_only = _ws.picker_names_only(current, related_tid)
        rs_sql, rs_par = row_scope_id_clause(cur, related_tid, _ws.picker_current(current))
        if keep_ids:
            where = f'NOT trashed AND (({inner}) OR id = ANY(%s)){rs_sql}'
            params = [*inner_params, keep_ids, *rs_par]
            # T2396: first in line, or the LIMIT below drops them -- in a table of more
            # rows than the page holds, a kept row came back without its name.
            order, params = f'(id = ANY(%s)) DESC, {col}', [*params, keep_ids]
        else:
            where, order = f'NOT trashed AND ({inner}){rs_sql}', col
            params = [*inner_params, *rs_par]
        # T99: index mode -- ONE fetch of all candidate rows for client-side instant
        # search. Returns id+label+search, where `search` is a lowercased concat of
        # the label plus the related table's free-text fields (the same field set
        # zone-B searches), role-filtered, so local substring filtering matches what
        # the server search would. No LIMIT (the whole candidate set); same
        # view/link-filter/keep WHERE as the no-query path. Skips zone-B (the local
        # filter already spans those fields).
        if (index or "").lower() in ("1", "true", "yes"):
            # T1486: field_catalog already answers "every live field with its
            # type, in order" -- the text subset is a filter over it, not a
            # second query. Two copies of that query lived in this file.
            _blocked_rel = _perm_field_blocked(current, related_tid)
            _search_fids = [] if _names_only else [
                fid for fid, _n, model in field_catalog(cur, related_tid)
                if model in _TEXT_FIELD_MODELS and fid != label_fid
                and f"field_{fid}" not in _blocked_rel]
            _search_cols = [f'{col}::text'] + [f'"field_{sfid}"::text' for sfid in _search_fids]
            # T2421: the blob arrives pre-folded for the common Latin letters,
            # so the picker's own fold (utils/textFold) has next to nothing left
            # to do. It folds per character and these map to the SAME letter it
            # would produce, so the match is unchanged; translate() is C over
            # the column, against ~300 ms of JS per 15 MB on the reader's side
            # (northwind table 875 carries mail history in its text fields).
            _search_expr = (f"translate(lower(concat_ws(' ', {', '.join(_search_cols)})), "
                            f"'{_FOLD_FROM}', '{_FOLD_TO}')")
            cur.execute(
                f'SELECT id, {col}, {_search_expr} FROM {tbl} WHERE {where} ORDER BY {order} LIMIT {_INDEX_MAX_ROWS}',
                params
            )
            # T991: tell the client whether this payload depends on the host row.
            # `static` means the answer is identical for EVERY row of this column,
            # so one fetch can serve the whole column instead of one per row --
            # true when the filter references no source-row value AND nothing
            # narrows the candidate set (an empty scope_sql makes `keep`, which is
            # per-row, a no-op: `(1=1) OR id = ANY(keep)` selects the same rows).
            # Only the server can answer this: the scope is assembled from the
            # link-limit view plus a developer filter that may live in the page
            # config, a record layout or a create form, so a client-side copy of
            # the rule would drift (T876). Sent as a header, not in the body, so
            # the array shape every caller already parses stays untouched.
            _static = not _scope_info.get('row_scoped') and not scope_sql
            return JSONResponse(
                _sort_options([
                    {"id": r[0], "label": _json_label(r[1]) or "Unnamed row", "search": r[2] or ""}
                    for r in cur.fetchall()
                ], _reader_locale(request)),   # T1994
                headers={"X-Link-Index-Scope": "static" if _static else "row"},
            )
        # T2414 p.6: always bounded. An empty query used to load the WHOLE related
        # table into RAM; now it is a first page, and the person types to narrow.
        limit_sql = f' LIMIT {_SEARCH_MAX_ROWS if q else _PLAIN_MAX_ROWS}'
        cur.execute(
            f'SELECT id, {col} FROM {tbl} WHERE {where} ORDER BY {order}{limit_sql}',
            params
        )
        rows = cur.fetchall()
        _loc = _reader_locale(request)   # T1994
        result = _sort_options([{"id": r[0], "label": _json_label(r[1]) or "Unnamed row"} for r in rows], _loc)

        # T32 zone B (extended search): when ?ext=1 and a query is present, also
        # surface rows whose query hit a DIFFERENT free-text field than the label
        # column (e.g. primary is an order number but the match is in a description).
        # The same view / developer link-filters apply; rows already in zone A are
        # excluded (dedup by id); matchedField names the field that hit. Opt-in via
        # ext so other callers of this endpoint keep their flat-list shape unchanged.
        if q and (ext or "").lower() in ("1", "true", "yes") and not _names_only:   # T2161: names only -> no zone B
            blocked_rel = _perm_field_blocked(current, related_tid)
            cand = [(f_id, f_name) for f_id, f_name, model in field_catalog(cur, related_tid)  # T1486
                    if model in _TEXT_FIELD_MODELS and f_id != label_fid
                    and f"field_{f_id}" not in blocked_rel]
            if cand:
                zone_a_ids = [r[0] for r in rows]
                like = contains(q)
                or_parts = " OR ".join(f'"field_{fid}"::text ILIKE %s' for fid, _ in cand)
                or_params = [like] * len(cand)
                # CASE returns the name of the first field that matched (short string).
                case_sql = "".join(f'WHEN "field_{fid}"::text ILIKE %s THEN %s ' for fid, _ in cand)
                case_params = []
                for fid, fname in cand:
                    case_params += [like, fname]
                excl_sql, excl_params = "", []
                if zone_a_ids:
                    excl_sql = " AND id != ALL(%s)"
                    excl_params = [zone_a_ids]
                # T2161: the ROW BOUNDARY rides on zone B as well. It was on zone A
                # only, so a query that hit a free-text field of a row the role may
                # not see returned that row here -- id, label and the field's name.
                b_where = f'NOT trashed AND ({or_parts}){scope_sql}{excl_sql}{rs_sql}'
                # Param order follows placeholder order in the SQL string:
                # SELECT(CASE) -> WHERE(OR) -> scope (view + link-filter) -> exclude -> row boundary.
                b_params = [*case_params, *or_params, *scope_params, *excl_params, *rs_par]
                cur.execute(
                    f'SELECT id, {col}, (CASE {case_sql}ELSE NULL END) '
                    f'FROM {tbl} WHERE {b_where} ORDER BY {col} LIMIT 50',
                    b_params
                )
                result += _sort_options([
                    {"id": r[0], "label": _json_label(r[1]) or "Unnamed row", "matchedField": r[2]}
                    for r in cur.fetchall()
                ], _loc)   # T1994: zone B sorted within itself, still under zone A
        return JSONResponse(result)
    finally:
        conn.close()

# ── GET /api/baserow/tables/{table_id}/rows/options ─────────────────
@router.get("/api/baserow/tables/{table_id}/rows/options")
def search_row_options(
    table_id: str, request: Request, q: str = "", ids: str = Query(None),   # T1994: request -> collation locale
    current=Depends(get_current_user)
):
    """T959: row options of the table ITSELF (id + primary-field label) for the
    record-detail "Pinned row" picker -- a sibling of search_link_options that
    needs no link field. Search = ILIKE on the primary field; `ids` (csv)
    resolves labels for already-saved ids (so a stored pinnedRowId shows its
    label, not a bare number) and is unioned with the search hits. The primary
    field is role-gated exactly like the link picker's label column: a role
    blocked from it must not enumerate its values."""
    tid = request_int(table_id, "table id")
    require_table_in_tenant(tid, current["tenant_id"])
    require_table_reachable(current, tid)   # T1953: no visible page/card leads here -> 403
    q = search_text(q)   # T2443
    conn = _pg()
    try:
        cur = conn.cursor()
        label_fid, _pname = primary_field(cur, tid)   # T1347
        if not label_fid:
            raise HTTPException(500, "No primary field in table")
        if f"field_{label_fid}" in _perm_field_blocked(current, tid):
            raise HTTPException(status_code=403, detail="No access to this field")
        col = f'"field_{label_fid}"'
        tbl = f'"database_table_{tid}"'
        keep_ids = _csv_ids(ids, "ids")   # T2512
        q_sql = f' AND {col}::text ILIKE %s' if q else ''
        q_par = [contains(q)] if q else []
        rs_sql, rs_par = row_scope_id_clause(cur, tid, current)   # T1744, outside the keep OR -- see search_link_options
        if keep_ids:
            where = f'NOT trashed AND ((1=1{q_sql}) OR id = ANY(%s)){rs_sql}'
            params = [*q_par, keep_ids, *rs_par]
        else:
            where = f'NOT trashed AND (1=1{q_sql}){rs_sql}'
            params = [*q_par, *rs_par]
        cur.execute(
            f'SELECT id, {col} FROM {tbl} WHERE {where} ORDER BY {col} LIMIT 50',
            params
        )
        return JSONResponse(_sort_options([
            {"id": r[0], "label": _json_label(r[1]) or "Unnamed row"}
            for r in cur.fetchall()
        ], _reader_locale(request)))   # T1994
    finally:
        conn.close()

def _csv(text, what):
    """The parts of a comma list of row ids; 422 above _MAX_IDS (T2512)."""
    parts = (text or "").split(",")
    if len(parts) > _MAX_IDS:
        raise HTTPException(422, "Too many %s in one request (at most %d, got %d)" % (what, _MAX_IDS, len(parts)))
    return parts


def _csv_ids(text, what):
    """The ids in a comma list; a part that is not an id names no row and is left out."""
    parts = (p.strip() for p in _csv(text, what))
    return [int(p) for p in parts if p.isascii() and p.isdigit() and len(p) < 19]


def _parent_scope(current, tid):
    """Row ids of `tid` the caller may see, or None for "not restricted".
    A boundary that cannot read its own rule refuses (T1422)."""
    from .permissions_common import refuse_unreadable
    try:
        return _row_scope_ids(tid, current)
    except HTTPException:
        raise
    except Exception:
        refuse_unreadable('router_links._parent_scope', tid=tid)


# ── POST /api/baserow/tables/{table_id}/link-children ───────────────
@router.post("/api/baserow/tables/{table_id}/link-children")
# T299: sync `def` (threadpool), NOT `async def`. All three handlers here call
# the blocking urllib Baserow client (_br_read/_br_as_user, timeout=30s) plus
# sync PG permission reads; as `async def` those ran ON the event loop and froze
# the single-worker server for the whole round-trip. A burst of link add/remove
# clicks pinned the loop long enough that /api/health (5s probe) timed out and
# the frontend showed the "Reconnecting" overlay with the backend perfectly
# healthy. Sync handlers run in the anyio threadpool -- the loop stays free,
# health always answers, and N link writes merely queue.
def link_children(
    table_id: str, body: dict = Body(...), current=Depends(get_current_user)
):
    """T17 List Levels: lazy children of a tree node. Given a PARENT row and a
    link field on its table, return the FULL linked rows of the target table in
    the SAME shape as GET .../data (title-keyed, role-gated, links/selects/
    collaborators serialized) so MiniatureCard renders them with zero new logic.
    Child-id resolution is server-side & authoritative (uncapped) via the parent
    row's link value (the add_link pattern); row serialization is DELEGATED to
    get_table_data -- single source, no duplicate row builder. Owner/role gating
    is inherited: descent link FIELD is role-checked here; target-table field
    visibility is enforced by get_table_data's own strip."""
    parent_tid = request_int(table_id, "table id")
    require_table_in_tenant(parent_tid, current["tenant_id"])
    require_table_reachable(current, parent_tid)   # T1953: no visible page/card leads here -> 403
    try:
        row_id = int(body.get("rowId"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="rowId required")
    _require_rows_in_scope(current, parent_tid, [row_id])   # T2371: the children of a row you cannot see are not yours to list
    try:
        fid = int(str(body.get("linkFieldId") or "").replace("field_", ""))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="linkFieldId required")
    require_field_in_table(fid, parent_tid)   # T2443: a field of THIS table, or it walks into another workspace
    # E18-S3: a role blocked from the descent link FIELD must not traverse it.
    if f"field_{fid}" in _perm_field_blocked(current, parent_tid):
        raise HTTPException(status_code=403, detail="No access to this field")
    target_tid, _ = _link_related_table(fid)
    if not target_tid:
        raise HTTPException(status_code=404, detail="Link field not found")
    # T1114: per-level conditions on the DESCENT TARGET ("only the open orders
    # under this project"). T1869: they narrow the child ids below through
    # link_target_filter_sql -- the count endpoint's own helper -- not through
    # get_table_data's `filters`, which gates a CLIENT filter.
    # Role gate mirrors the aggregation routers: every field_<id> token inside
    # the tree is checked against the TARGET table's blocked columns, so a
    # viewer cannot ask about a field they may not see -- except the exact
    # conditions the DESIGNER configured on this List widget (T1869).
    child_filter = str(body.get("filter") or "")
    _exempt = widget_config_filter_keys(current, body.get("pageId"), body.get("widgetId"), target_tid)   # T1869
    if child_filter and blocked_token_hits(child_filter, _perm_field_blocked(current, target_tid), _exempt):
        raise HTTPException(status_code=403, detail="No access to this field")
    fname = _field_name_from_id(fid)
    if not fname:
        raise HTTPException(status_code=404, detail="Field not found")
    # Authoritative, uncapped child ids = the parent row's current link value.
    parent = _br_read(f"/api/database/rows/table/{parent_tid}/{row_id}/?user_field_names=true")
    child_ids = [l["id"] for l in (parent.get(fname) or [])
                 if isinstance(l, dict) and l.get("id") is not None]
    if child_ids and child_filter:
        # T1869: the level's conditions narrow the ids HERE, through the same
        # link_target_filter_sql the count endpoint uses (so a node's badge and
        # its expanded children agree by construction), instead of riding into
        # get_table_data as `filters` -- that path gates them as a CLIENT
        # filter without the designer exemption, and a level that merely
        # filters on a field the reader may not see went to 403.
        conn = _pg()
        try:
            cur = conn.cursor()
            frag, fparams = link_target_filter_sql(
                cur, current, int(target_tid), child_filter, "t.id",
                current["tenant_id"], what="level filter", exempt=_exempt)
            if frag:
                cur.execute('SELECT t.id FROM "database_table_' + str(int(target_tid))
                            + '" t WHERE t.id = ANY(%s)' + frag, [child_ids] + list(fparams))
                keep = {r[0] for r in cur.fetchall()}
                child_ids = [i for i in child_ids if i in keep]
        finally:
            conn.close()
    if not child_ids:
        return JSONResponse({"list": []})
    # Delegate to the canonical row serializer (tenant + role gating, full shape).
    return get_table_data(
        table_id=str(target_tid), limit=0,
        row_ids=",".join(str(i) for i in child_ids),
        current=current,
    )


# ── POST /api/baserow/tables/{table_id}/link-children-count ─────────
@router.post("/api/baserow/tables/{table_id}/link-children-count")
# T299 applies here too: sync `def`, PG only, runs in the threadpool.
def link_children_count(
    table_id: str, body: dict = Body(...), current=Depends(get_current_user)
):
    """T1157: how many children each of these parents has AFTER the level's
    filter -- one request for a whole level, not one per node.

    Why it exists: the tree reads its child counts off the parent row's own link
    cell (utils/levelsChain.childCountOf), which holds ids and labels and
    therefore cannot know which children pass conditions on the TARGET table.
    T1114 made that honest by answering `null` for a filtered level, and `null`
    switches off both the badge and hideEmptyBranches -- so a parent whose
    children all fail the filter stayed in the tree as an empty, expandable
    node. The missing input was a number only the server can produce.

    Batched on purpose: the naive shape is one link-children call per node,
    which is N requests before the first paint on a list of N parents. Here one
    junction scan answers a whole level.

    Same gates as link_children (deliberately, line for line): the descent link
    FIELD is checked against the PARENT table's blocked columns, and every
    field_<id> token inside the filter against the TARGET table's -- a role that
    may not see the filtered field gets 403, never a quietly wrong zero.

    Body: {linkFieldId, rowIds: [int, ...], filter?}  ->  {counts: {"<rowId>": n}}
    Parents with no surviving children are ABSENT from the map; the caller reads
    a missing key as zero (and a missing ANSWER -- the request still in flight --
    as unknown, which is not the same thing).
    """
    parent_tid = request_int(table_id, "table id")
    require_table_in_tenant(parent_tid, current["tenant_id"])
    require_table_reachable(current, parent_tid)   # T1953: no visible page/card leads here -> 403
    try:
        fid = int(str(body.get("linkFieldId") or "").replace("field_", ""))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="linkFieldId required")
    require_field_in_table(fid, parent_tid)   # T2443: a field of THIS table, or it walks into another workspace
    raw_ids = body.get("rowIds")
    if not isinstance(raw_ids, list) or not raw_ids:
        raise HTTPException(status_code=422, detail="rowIds must be a non-empty list")
    if len(raw_ids) > _COUNT_MAX_PARENTS:
        raise HTTPException(status_code=422,
                            detail=f"rowIds is capped at {_COUNT_MAX_PARENTS} parents per call")
    try:
        row_ids = [int(r) for r in raw_ids]
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="rowIds must be integers")
    if f"field_{fid}" in _perm_field_blocked(current, parent_tid):
        raise HTTPException(status_code=403, detail="No access to this field")
    target_tid, _ = _link_related_table(fid)
    if not target_tid:
        raise HTTPException(status_code=404, detail="Link field not found")
    child_filter = str(body.get("filter") or "")
    _exempt = widget_config_filter_keys(current, body.get("pageId"), body.get("widgetId"), target_tid)   # T1869
    if child_filter and blocked_token_hits(child_filter, _perm_field_blocked(current, target_tid), _exempt):
        raise HTTPException(status_code=403, detail="No access to this field")
    # T2371: a parent outside the caller's row boundary is ABSENT from the map,
    # exactly like a parent with no children -- a count is a read of the row.
    _pscope = _parent_scope(current, parent_tid)
    if _pscope is not None:
        row_ids = [r for r in row_ids if r in _pscope]
        if not row_ids:
            return JSONResponse({"counts": {}})
    conn = _pg()
    try:
        cur = conn.cursor()
        rel = link_meta(cur, fid)   # T1347
        if not rel or not rel[1]:
            raise HTTPException(status_code=404, detail="Link relation not found")
        jt = _sid.rel(rel[1])
        pcol, ccol = junction_cols(parent_tid, int(target_tid), fid, rel[2])
        if not pcol or not ccol:
            raise HTTPException(status_code=404, detail="Link junction columns not found")
        # The conditions belong to the LINKED table, so the subquery that
        # contains them is built by link_dim_filter -- the module that owns
        # link-relation SQL (T1109) -- rather than copied here. What this call
        # site contributes is the id EXPRESSION: not `<alias>.id` of a joined
        # table but the junction's own child column, which is the same id one
        # step earlier and is why the helper takes an expression.
        frag, fparams = link_target_filter_sql(
            cur, current, int(target_tid), child_filter, 'j."%s"' % ccol,
            current["tenant_id"], what="level filter", exempt=_exempt)
        # Children of THESE parents that survive the level's conditions. One
        # junction scan, grouped -- the whole point of the endpoint.
        sql = (
            'SELECT j."%s" AS pid, count(*) AS n FROM "%s" j'
            ' JOIN "database_table_%d" t ON t.id = j."%s" AND NOT t.trashed'
            ' WHERE j."%s" = ANY(%%s)%s'
            ' GROUP BY 1'
        ) % (pcol, jt, int(target_tid), ccol, pcol, frag)
        cur.execute(sql, [row_ids] + list(fparams))
        counts = {str(r[0]): int(r[1]) for r in cur.fetchall()}   # int-ok: a COUNT from the database
    finally:
        conn.close()
    return JSONResponse({"counts": counts})




# T2414 p.2: one batch is a picker's worth of ticks, not a table.
# T2414 p.6: ceilings of the picker lists (rows), per kind of request.
_SEARCH_MAX_ROWS = 500       # a typed query
_PLAIN_MAX_ROWS = 2000       # no query: the first page of the sorted list
_INDEX_MAX_ROWS = 20000      # index=1: the whole candidate set for client-side search
_BATCH_MAX_IDS = 500


def _check_link_targets(current, tid, row_id, fid, new_ids, pageId, widgetId):
    """T2414 p.2: the TARGET rows of a link write are checked like the picker
    would have offered them. A write that adds id N to a link cell is a read of
    row N (its label comes back in every echo and every later read), so:
      * the row must exist and not be trashed in the RELATED table (422);
      * the caller's row boundary on the related table must show it (404 like a
        read -- the same picker marker as search_link_options, so a table with no
        page of the role still works as a picker target);
      * it must pass the link-limit view and the designer's linkFilter of this
        canvas column / widget (link_candidate_scope, the picker's own resolver).
    `new_ids` are only the ids this write ADDS: a row that is already linked stays
    (the picker's `keep` rule), so an old link that no longer matches never turns
    a harmless re-save into a refusal."""
    new_ids = [int(i) for i in dict.fromkeys(new_ids)]
    if not new_ids:
        return
    conn = _pg()
    try:
        cur = conn.cursor()
        related_tid, _lf, scope_sql, scope_params = link_candidate_scope(
            cur, current, tid, fid, pageId=pageId, widgetId=widgetId, rowId=row_id)
        tbl = '"database_table_' + str(int(related_tid)) + '"'
        cur.execute('SELECT id FROM ' + tbl + ' WHERE id = ANY(%s) AND NOT trashed', (new_ids,))
        alive = {r[0] for r in cur.fetchall()}
        if len(alive) != len(new_ids):
            raise HTTPException(status_code=422, detail="Linked record not found")
        rs_sql, rs_par = row_scope_id_clause(cur, related_tid, _ws.picker_current(current))
        cur.execute('SELECT id FROM ' + tbl + ' WHERE id = ANY(%s)' + rs_sql, [new_ids, *rs_par])
        if len({r[0] for r in cur.fetchall()}) != len(new_ids):
            raise HTTPException(status_code=404, detail="Row not found")
        if scope_sql:
            cur.execute('SELECT id FROM ' + tbl + ' WHERE id = ANY(%s)' + scope_sql, [new_ids, *scope_params])
            if len({r[0] for r in cur.fetchall()}) != len(new_ids):
                raise HTTPException(status_code=422, detail="This record cannot be linked here")
    finally:
        conn.close()


def _link_write_gate(current, tid, fid, fname, row_id, ids_after, ids_before):
    """T2414 p.2: the write rules every other row write runs (validate_write:
    required, transitions, ...) -- the PATCH below goes straight to Baserow, so
    nothing else would ask. 422 with the same {field: {code, params}} map."""
    from .validate import validate_write
    from .permissions import gate_roles as _gate_roles
    payload = {fname: list(ids_after)}
    err = validate_write(tid, payload, current["tenant_id"], row_id, roles=_gate_roles(current), current=current)
    if err:
        raise HTTPException(status_code=422, detail=err)


def _link_audit(current, tid, row_id, fid, ids_before, ids_after):
    """T2414 p.2: a link change is a row update and leaves the trace one."""
    if list(ids_before) == list(ids_after):
        return
    from .audit import log_change
    log_change("update", tid, row_id,
               {f"field_{fid}": {"old": list(ids_before), "new": list(ids_after)}}, current)

# ── POST /api/baserow/tables/{table_id}/links/{field_id}/{row_id} ───
@router.post("/api/baserow/tables/{table_id}/links/{field_id}/{row_id}")
def add_link(
    table_id: str, field_id: str, row_id: int,
    body: dict = Body(...), pageId: str = Query(None), widgetId: str = Query(None),
    recordTableId: str = Query(None), current=Depends(get_current_user)
):
    tid = require_table_read(current, table_id, pageId, widgetId)   # T2443: tenant, widget, way to the table
    _require_rows_in_scope(current, tid, [row_id])   # T2371: the ROW boundary -- 404 for a row this caller may not see
    fid  = require_field_in_table(field_id, tid)   # T2443
    if f"field_{fid}" in (_perm_hidden_cols(current, pageId, widgetId) | _perm_field_blocked(current, tid)):
        raise HTTPException(status_code=403, detail="No access to this field")
    target_id  = request_int(body.get("targetId"), "targetId")
    fname      = _field_name_from_id(fid)
    if not fname:
        raise HTTPException(404, "Field not found")
    # T1100: linking IS a write to the link field, so the global "Editable by
    # roles" gate (field_meta.editRoles, T112) applies here exactly as it does to
    # a row PATCH. The visibility checks above never covered it -- a role that
    # could SEE the field but not edit it could still link through this route.
    # _reject_hidden_write is the one predicate every row write runs (roleAccess
    # + per-widget visibleTo + editRoles); it raises 403 by field TITLE.
    _reject_hidden_write(current, pageId, widgetId, tid, [fname])
    # T1267: and the per-widget role gate for THIS operation, the same predicate
    # Delete / Duplicate / Add / Import have had since T1102. _reject_hidden_write
    # above answers "may this role write this FIELD at all"; this answers "may it
    # link in THIS widget", which until now only the browser asked.
    _require_widget_op(current, pageId, widgetId, [('allowLink', None)], recordTableId=recordTableId, table_id=tid)
    # T300: read-modify-write under the per-cell lock -- see _link_cell_lock.
    with _link_cell_lock(tid, row_id, fid):
        row_data   = _br_read(f"/api/database/rows/table/{tid}/{row_id}/?user_field_names=true")
        cur_links  = row_data.get(fname, []) or []
        ids        = [l["id"] for l in cur_links]
        before     = list(ids)
        if target_id not in ids:
            ids.append(target_id)
            _check_link_targets(current, tid, row_id, fid, [target_id], pageId, widgetId)   # T2414 p.2
        _link_write_gate(current, tid, fid, fname, row_id, ids, before)                      # T2414 p.2
        _res = _br_as_user(current, f"/api/database/rows/table/{tid}/{row_id}/?user_field_names=true",
                           "PATCH", {fname: ids})
        _link_audit(current, tid, row_id, fid, before, ids)
    return _strip_blocked_row(current, tid, _res, pageId, widgetId)  # E18-S3: echo strip

# ── DELETE /api/baserow/tables/{table_id}/links/{field_id}/{row_id} ─
@router.delete("/api/baserow/tables/{table_id}/links/{field_id}/{row_id}")
def remove_link(
    table_id: str, field_id: str, row_id: int,
    body: dict = Body(...), pageId: str = Query(None), widgetId: str = Query(None),
    recordTableId: str = Query(None), current=Depends(get_current_user)
):
    tid = require_table_read(current, table_id, pageId, widgetId)   # T2443: tenant, widget, way to the table
    _require_rows_in_scope(current, tid, [row_id])   # T2371: the ROW boundary -- 404 for a row this caller may not see
    fid  = require_field_in_table(field_id, tid)   # T2443
    if f"field_{fid}" in (_perm_hidden_cols(current, pageId, widgetId) | _perm_field_blocked(current, tid)):
        raise HTTPException(status_code=403, detail="No access to this field")
    target_id  = request_int(body.get("targetId"), "targetId")
    fname      = _field_name_from_id(fid)
    if not fname:
        raise HTTPException(404, "Field not found")
    _reject_hidden_write(current, pageId, widgetId, tid, [fname])   # T1100: unlink is a write (see add_link)
    _require_widget_op(current, pageId, widgetId, [('allowUnlink', None)], recordTableId=recordTableId, table_id=tid)   # T1267
    # T300: read-modify-write under the per-cell lock -- see _link_cell_lock.
    with _link_cell_lock(tid, row_id, fid):
        row_data   = _br_read(f"/api/database/rows/table/{tid}/{row_id}/?user_field_names=true")
        cur_links  = row_data.get(fname, []) or []
        before     = [l["id"] for l in cur_links]
        new_ids    = [i for i in before if i != target_id]
        _link_write_gate(current, tid, fid, fname, row_id, new_ids, before)   # T2414 p.2: a required link cannot be emptied
        _res = _br_as_user(current, f"/api/database/rows/table/{tid}/{row_id}/?user_field_names=true",
                           "PATCH", {fname: new_ids})
        _link_audit(current, tid, row_id, fid, before, new_ids)
    return _strip_blocked_row(current, tid, _res, pageId, widgetId)  # E18-S3: echo strip


# ── POST /api/baserow/tables/{table_id}/links/{field_id}/{row_id}/batch ─
@router.post("/api/baserow/tables/{table_id}/links/{field_id}/{row_id}/batch")
def batch_links(
    table_id: str, field_id: str, row_id: int,
    body: dict = Body(...), pageId: str = Query(None), widgetId: str = Query(None),
    recordTableId: str = Query(None), current=Depends(get_current_user)
):
    """T307: apply MANY link adds/removes to ONE cell in ONE request.

    Why: the picker used to fire one HTTP request per checkbox click. Ticking 23
    records meant 23 concurrent requests, each taking a PG pool connection for the
    permission reads and doing 2 Baserow round-trips on a 110-field table, all
    queueing on the T300 per-cell lock while holding a threadpool thread. The pool
    (PG_POOL_MAX) ran dry, unrelated endpoints started answering 503, the 5s
    /api/health probe stopped making its window and the "Reconnecting" overlay
    came back -- with the writes themselves returning 200 (the maintainer, 2026-07-30).

    One batch = one permission check, one lock acquisition, one row read, one
    PATCH. Deltas (not a full set) so a concurrent edit of the same cell by
    another user is merged, not clobbered. Idempotent: re-adding a present id or
    removing an absent one is a no-op, so a client retry is always safe.
    """
    tid = require_table_read(current, table_id, pageId, widgetId)   # T2443: tenant, widget, way to the table
    _require_rows_in_scope(current, tid, [row_id])   # T2371: the ROW boundary -- 404 for a row this caller may not see
    fid = require_field_in_table(field_id, tid)   # T2443
    if f"field_{fid}" in (_perm_hidden_cols(current, pageId, widgetId) | _perm_field_blocked(current, tid)):
        raise HTTPException(status_code=403, detail="No access to this field")

    def _id_list(key):
        try:
            return [int(v) for v in (body.get(key) or [])]
        except (TypeError, ValueError):
            raise HTTPException(status_code=422, detail=f"{key} must be a list of row ids")

    add_ids, rm_ids = _id_list("add"), _id_list("remove")
    if not add_ids and not rm_ids:
        raise HTTPException(status_code=422, detail="add or remove required")
    if len(add_ids) > _BATCH_MAX_IDS or len(rm_ids) > _BATCH_MAX_IDS:   # T2414 p.2
        raise HTTPException(status_code=422, detail=f"At most {_BATCH_MAX_IDS} records per request")
    fname = _field_name_from_id(fid)
    if not fname:
        raise HTTPException(404, "Field not found")
    _reject_hidden_write(current, pageId, widgetId, tid, [fname])   # T1100: a batch is a write (see add_link)
    # T1267: gate on what this batch actually DOES, not on the fact that it is a
    # batch. One request can both attach and detach, and the two operations have
    # separate role lists -- checking only one would either let the other through
    # or refuse a detach to somebody entitled to it.
    if add_ids:
        _require_widget_op(current, pageId, widgetId, [('allowLink', None)], recordTableId=recordTableId, table_id=tid)
    if rm_ids:
        _require_widget_op(current, pageId, widgetId, [('allowUnlink', None)], recordTableId=recordTableId, table_id=tid)
    rm_set = set(rm_ids)
    # T300: read-modify-write under the per-cell lock -- see _link_cell_lock.
    with _link_cell_lock(tid, row_id, fid):
        row_data  = _br_read(f"/api/database/rows/table/{tid}/{row_id}/?user_field_names=true")
        cur_links = row_data.get(fname, []) or []
        before = [l["id"] for l in cur_links]
        ids = [i for i in before if i not in rm_set]
        _added = []
        for t in add_ids:
            if t not in ids and t not in rm_set:   # remove wins over add in one batch
                ids.append(t)
                if t not in before:
                    _added.append(t)
        if _added:
            _check_link_targets(current, tid, row_id, fid, _added, pageId, widgetId)   # T2414 p.2
        _link_write_gate(current, tid, fid, fname, row_id, ids, before)               # T2414 p.2
        _br_as_user(current, f"/api/database/rows/table/{tid}/{row_id}/?user_field_names=true",
                    "PATCH", {fname: ids})
        _link_audit(current, tid, row_id, fid, before, ids)
    # T316: NO row echo. The old `_strip_blocked_row(...)` return did PG reads
    # AFTER the PATCH committed; when the pool was momentarily dry those reads
    # raised 503 and a fully successful write reached the client as an error --
    # false "Link update failed" toast, optimistic rollback, then the SSE
    # refetch restored the truth (the maintainer: 23 clicked -> toast -> 8 shown -> 23).
    # The only consumer (frontend batch path) ignores the body, so a minimal
    # ack removes both the false-failure window and the post-write pool touch.
    return {"ok": True, "count": len(ids)}


# ── GET /api/baserow/tables/{table_id}/link-usage ──────────────────
def _visible_relations(current, sides):
    """Relations with at least one end the caller may see: a link field that is not
    blocked, in a table the role has a way to. sides: {rel_id: [(field, table)]}."""
    reach = reachable_tables(current)          # None = every table
    owners = {t for ends in sides.values() for _f, t in ends}
    blocked = {t: _perm_field_blocked(current, t) for t in owners if reach is None or t in reach}
    return {rel for rel, ends in sides.items()
            if any(t in blocked and f"field_{f}" not in blocked[t] for f, t in ends)}


@router.get("/api/baserow/tables/{table_id}/link-usage")
def link_usage(
    table_id: str, row_ids: str = Query(""), current=Depends(get_current_user)
):
    """T92 S2: blast-radius for deleting LINKED records. Given rows in THIS table,
    count how many link connections they participate in across the whole database
    -- i.e. junction rows in any database_relation_{rel} that reference these ids.
    Deleting a record severs ALL of these (it is removed from every linked field,
    everywhere it appears), so the count powers the cross-link delete warning.
    Read-only, tenant-guarded; returns counts only, never field values.
    T2512: links the caller may not see are not in the counts; `hidden_links` says
    that there are some, so the warning never promises "no links"."""
    tid = request_int(table_id, "table id")
    require_table_in_tenant(tid, current["tenant_id"])
    require_table_reachable(current, tid)   # T2371: counts are a read of the table
    ids = _row_ids([x for x in _csv(row_ids, "row_ids") if x.strip()], _MAX_IDS, "row_ids")   # T2512
    if not ids:
        return JSONResponse({"records": 0, "links": 0, "fields": 0, "hidden_links": False})
    _require_rows_in_scope(current, tid, ids)   # T2371: 404 for a row outside the caller's boundary
    conn = _pg()
    try:
        cur = conn.cursor()
        # Every distinct link relation this table participates in: fields THIS table
        # owns (df.table_id = tid) AND fields on other tables targeting it
        # (lf.link_row_table_id = tid). DISTINCT relation_id collapses a field and
        # its reverse -- they share one junction table.
        cur.execute(
            """
            SELECT lf.link_row_relation_id, df.id, df.table_id
            FROM database_linkrowfield lf
            JOIN database_field df ON df.id = lf.field_ptr_id AND df.trashed = false
            WHERE lf.link_row_relation_id IS NOT NULL
              AND (df.table_id = %s OR lf.link_row_table_id = %s)
            """,
            (tid, tid),
        )
        sides = {}
        for rel_id, fid, owner in cur.fetchall():
            sides.setdefault(rel_id, []).append((int(fid), int(owner)))
    finally:
        conn.close()
    # T2512: which of them this caller may see -- asked with no connection held,
    # the permission readers take their own (T2269).
    visible = _visible_relations(current, sides)
    conn = _pg()
    try:
        cur = conn.cursor()
        total = 0
        fields = 0
        hidden = False
        for rel_id in sides:
            jt = _sid.rel(rel_id)   # T1347
            # Introspect the junction's columns: a normal relation has
            # table{tid}model_id; a self-referential one has from_/to_table{tid}.
            # Counting via the columns that actually exist sidesteps the self-ref
            # ambiguity (no need to detect direction from field metadata).
            cur.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = %s",
                (jt,),
            )
            cols = {r[0] for r in cur.fetchall()}
            my_cols = [c for c in (
                f"table{tid}model_id",
                f"from_table{tid}model_id",
                f"to_table{tid}model_id",
            ) if c in cols]
            if not my_cols:
                continue
            ors = " OR ".join(f'"{c}" = ANY(%s)' for c in my_cols)
            try:
                cur.execute(f'SELECT COUNT(*) FROM "{jt}" WHERE {ors}', [ids] * len(my_cols))
                n = cur.fetchone()[0] or 0
            except Exception:
                # Best-effort: a relation whose junction is missing/odd is skipped
                # (mirrors snapshot_manager's tolerant link handling).
                conn.rollback()
                n = 0
            if n and rel_id not in visible:
                hidden = True   # said without a number, a table or a field
            elif n:
                total += n
                fields += 1
        return JSONResponse({"records": len(ids), "links": total, "fields": fields, "hidden_links": hidden})
    finally:
        conn.close()
