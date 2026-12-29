# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_search.py
# GET /api/search?q=<term>
# Global search across all non-trashed tables in EVERY Baserow base the
# caller's tenant owns (T38-S7: tenant_app_ids — primary + extras; a
# single-base tenant behaves exactly as before). Schema (tables + primary
# columns, tagged with base_id/base_label) is cached per app-id set for
# _SCHEMA_TTL seconds so new tables/bases appear automatically without a
# restart.

from fastapi import APIRouter, Depends, Query, HTTPException
from fastapi.responses import JSONResponse
from .deps import get_current_user
from .table_reach import reachable_tables   # T1953
from .pg import pg_connect
from .schema_lookup import primary_field   # T1347
from . import sql_ident as _sid
from .tenant_manager import tenant_app_ids, tenant_identity_table_id, is_internal_table_name
from .permissions import (field_role_blocked_cols, _field_meta_fields,
                          gate_roles, interface_namespace, widget_op_allowed)   # T1535 S2: widget_op_allowed
# T230 "reveal in context" deps (occurrences endpoint at the bottom of the file)
import os
import json
from .tenant_context import require_table_in_tenant
from .tenant_paths import sidebar_config_dir, page_configs_dir
from .pageconfig_schema import normalize_page_config
from .occurrences import occurrences_from_config, menu_pages_for_roles
from .add_targets import add_targets_from_config   # T1535 S2
from .row_scope import row_scope_id_clause   # T1744: global search is a row-disclosure channel like any other
from psycopg2.errors import QueryCanceled
from .query_budget import TimeBudget, TOO_SLOW
from .turn_gates import SEARCH, turn
from .filter_patterns import contains, search_text   # T2443
from .scoped_cache import ScopedTTLCache   # T2443
from .observability.swallow import swallow, swallowed   # T1300: a substituted value says so

router = APIRouter()

_LIMIT_PER_TABLE = 5    # max hits returned per table
_MIN_TERM_LEN    = 2    # ignore single-char queries
_SCHEMA_TTL      = 300  # seconds between schema refreshes

# ── Schema cache ────────────────────────────────────────────────
_schema_cache = ScopedTTLCache('search tables', _SCHEMA_TTL)   # T2443: tuple(app_ids) -> list


def _load_schema(app_ids: list) -> list[dict]:
    """Return (cached) list of {table_id, table_name, base_id, base_label,
    primary_col} across every base in app_ids, primary base first (T38-S3
    ordering convention). Refreshed every _SCHEMA_TTL s — new tables and newly
    attached bases appear automatically."""
    key = tuple(app_ids)
    cached = _schema_cache.get(key)
    if cached is not None:
        return cached

    conn = pg_connect()
    try:
        cur = conn.cursor()

        # All non-trashed tables across the tenant's bases, tagged with the
        # base they live in (base_label = core_application.name, same join as
        # the T38-S3 listers).
        cur.execute("""
            SELECT t.id, t.name, t.database_id, a.name
            FROM database_table t
            JOIN core_application a ON a.id = t.database_id
            WHERE t.database_id = ANY(%s) AND t.trashed = false
            ORDER BY t.database_id, t."order" ASC
        """, (list(app_ids),))
        tables = cur.fetchall()
        # stable sort -> primary base first, within-base "order" preserved
        order_idx = {aid: i for i, aid in enumerate(app_ids)}
        tables.sort(key=lambda r: order_idx.get(r[2], len(order_idx)))

        schema = []
        for tid, tname, base_id, base_label in tables:
            # Primary field of this table (any type — cast to text at query time)
            row = primary_field(cur, tid)   # T1347
            if row[0]:
                schema.append({
                    'table_id':    tid,
                    'table_name':  tname,
                    'base_id':     base_id,
                    'base_label':  base_label,
                    'primary_col': _sid.col(row[0]),
                })

        return _schema_cache.put(key, schema)
    finally:
        conn.close()


# ── Display-column overrides (T22 follow-up) ─────────────────────
# A table's records are matched/labelled here by its own primary field. T22
# lets a link_row field show a chip/picker label from a DIFFERENT target-table
# field (field_meta.displayFieldId, stored on the link field's SOURCE table).
# That override is per-RELATION, not per-table: the same target table can be
# pointed at by several link fields (in different source tables), each free to
# choose a different displayFieldId, or none. GlobalSearch has no "calling
# link field" context to disambiguate, so we only apply an override when every
# inbound link field that HAS one agrees on the same column; zero or
# conflicting overrides fall back to the primary field, i.e. unchanged
# behavior. This mirrors the fallback-is-always-safe contract _link_display_col
# already gives per-relation callers (chip, picker).
_display_cache = ScopedTTLCache('search labels', _SCHEMA_TTL)   # T2443: (tenant_id, tuple(app_ids)) -> {table_id: 'field_XXXX'}


def _pick_unambiguous(by_target: dict) -> dict:
    """{table_id: col} for targets where every inbound link field with an
    override AGREES on the same column; a target with zero overrides or with
    2+ conflicting ones is omitted entirely (caller falls back to primary),
    pure function so the aggregation rule is unit-testable without a DB."""
    return {tid: next(iter(cols)) for tid, cols in by_target.items() if len(cols) == 1}


def _resolve_display_cols(app_ids: list, tenant_id) -> dict:
    key = (tenant_id, tuple(app_ids))
    cached = _display_cache.get(key)
    if cached is not None:
        return cached

    from .router_baserow import _link_display_col  # local: avoid import-order coupling at module load

    result: dict = {}
    conn = pg_connect()
    try:
        cur = conn.cursor()
        # Every non-trashed link_row field whose SOURCE table lives in one of
        # the tenant's bases (same scoping as the table listing above), paired
        # with the TARGET table it points at.
        cur.execute("""
            SELECT lf.link_row_table_id, df.table_id, df.id
            FROM database_linkrowfield lf
            JOIN database_field df ON df.id = lf.field_ptr_id
            JOIN database_table st ON st.id = df.table_id
            WHERE df.trashed = false AND st.database_id = ANY(%s)
        """, (list(app_ids),))
        by_target: dict = {}
        for target_tid, src_tid, link_fid in cur.fetchall():
            fm = _field_meta_fields(src_tid, tenant_id)
            if not fm:
                continue
            col, overrode = _link_display_col(cur, target_tid, link_fid, fm)
            if overrode:
                by_target.setdefault(target_tid, set()).add(col)

        result = _pick_unambiguous(by_target)
        return _display_cache.put(key, result)
    finally:
        conn.close()


# ── Search one table ────────────────────────────────────────────
def _search_one(cur, table_id, col: str, term: str, scope_sql="", scope_params=()) -> list[dict]:
    """One table's hits. `scope_sql`/`scope_params` are the T1744 row boundary,
    compiled by the CALLER (row_scope_id_clause) rather than here, because a
    refusal to read the rules must reach the client as 503 and this function
    answers every failure with an empty list."""
    try:
        cur.execute(
            f'SELECT id, "{col}"::text'
            f' FROM "{_sid.tbl(table_id)}"'
            f' WHERE NOT trashed'
            f'   AND "{col}"::text ILIKE %s'
            f'{scope_sql}'
            f' LIMIT %s',
            (contains(term), *scope_params, _LIMIT_PER_TABLE),
        )
        return [{'id': r[0], 'label': r[1] or ''} for r in cur.fetchall()]
    except QueryCanceled:
        raise HTTPException(503, TOO_SLOW)   # T2718: the request's time in the database is up
    except Exception:
        # table may not exist yet or field type can't be cast — skip silently
        cur.connection.rollback()   # or every table after this one fails too
        return []


# ── Endpoint ────────────────────────────────────────────────────
@router.get('/api/search', dependencies=[turn(SEARCH)])
def global_search(
    q: str = Query(default='', min_length=0),
    _user=Depends(get_current_user),
):
    """Search all tables across the tenant's bases for q. Returns grouped
    results (each group tagged base_id/base_label), max 5 rows per table."""
    term = search_text(q)   # T2443: % and _ are text, and the length is bounded
    if len(term) < _MIN_TERM_LEN:
        return JSONResponse({'results': [], 'term': term})

    app_ids = tenant_app_ids(_user["tenant_id"])
    if not app_ids:
        return JSONResponse({'results': [], 'term': term})

    try:
        schema = _load_schema(app_ids)
    except Exception:
        # T2147 (S-21): the detail used to be str(exc) -- for a psycopg2 error
        # that is the server's message WITH a fragment of the SQL. The traceback
        # goes to the log; the caller learns only that it failed.
        swallow('router_search.schema_load_failed')
        raise HTTPException(502, 'Schema load failed')

    try:
        display_map = _resolve_display_cols(app_ids, _user.get("tenant_id"))
    except Exception:
        # T22 override is a pure enhancement -- never let its resolution
        # break search; unresolved just means everyone falls back to primary.
        display_map = {}

    results = []
    # E18-S3: search matches/labels ARE primary-field (or T22 display-field)
    # values -- skip tables whose effective label column is role-blocked for
    # the caller's REAL role (owner: no-op).
    _role = gate_roles(_user)   # T2371: the SET -- one representative slot hid tables another of the person's roles may read
    # The tenant identity ('users') table is a SYSTEM table -- never surface its
    # rows (its primary column is the user's email) in global search. Search
    # queries tables directly and does NOT go through require_table_in_tenant, so
    # it needs its own exclusion. Single source: tenant_identity_table_id.
    _identity_tid = tenant_identity_table_id(_user["tenant_id"])
    from .platform_tables import private_table_ids
    _private_tids = private_table_ids(_user["tenant_id"])   # T723 S0
    _reach = reachable_tables(_user)   # T1953: None = unrestricted; else only tables a visible page/card leads to
    # T2435: decide WHICH tables to search before taking a pool connection.
    # field_role_blocked_cols may open a connection of its own; asked while this
    # function held one, a burst of searches could hold every pool slot while
    # each waited for a second one (the deadlock shape T2269 fixed in
    # table_reach.py). The filtering needs no connection of ours, so it runs first.
    try:
        candidates = []
        for entry in schema:
            if _identity_tid and entry['table_id'] == _identity_tid:
                continue
            if int(entry['table_id']) in _private_tids:   # T723 S0
                continue
            if _reach is not None and int(entry['table_id']) not in _reach:
                continue
            # T977: same for panel-internal fixture tables (smoke) -- they are
            # hidden from every table list, so their rows must not reappear
            # here through a search box.
            if is_internal_table_name(entry['table_name']):
                continue
            eff_col = display_map.get(entry['table_id'], entry['primary_col'])
            if eff_col in field_role_blocked_cols(
                    entry['table_id'], _role, _user.get('tenant_id')):
                continue
            candidates.append((entry, eff_col))
        conn = pg_connect()
        try:
            cur = conn.cursor()
            budget = TimeBudget(cur)   # T2718: all the tables together
            for entry, eff_col in candidates:
                budget.arm()
                # T1744: a row the caller's role may not see must not surface
                # through the search box either -- the same channel E18-S3
                # closed for label VALUES, now closed for the rows themselves.
                _sc_sql, _sc_par = row_scope_id_clause(cur, entry['table_id'], _user)
                rows = _search_one(cur, entry['table_id'], eff_col, term, _sc_sql, _sc_par)
                if rows:
                    results.append({
                        'table_id':   entry['table_id'],
                        'table_name': entry['table_name'],
                        'base_id':    entry['base_id'],
                        'base_label': entry['base_label'],
                        'rows':       rows,
                    })
        finally:
            conn.close()
    except HTTPException:
        raise      # T1744: a 503 "rules unreadable" is an ANSWER, not a search failure
    except Exception:
        swallow('router_search.search_failed')   # T2147: no str(exc) in the response (it carries SQL)
        raise HTTPException(502, 'Search failed')

    return JSONResponse({'results': results, 'term': term})


# ── T230: record occurrences ("reveal in context") ──────────────
@router.get('/api/search/occurrences')
def record_occurrences(
    table_id: int = Query(...),
    draft: int = Query(default=0),
    current=Depends(get_current_user),
):
    """Where is this table's data visible for the caller? CONFIG-LEVEL list of
    (page, section, widget) placements, role-fail-closed (occurrences.py).
    Row-agnostic on purpose: V1 does not evaluate developer filters (they are
    only serializable client-side -- T45 decision), so every row of a table
    shares one answer and the front caches per table. Widgets with an active
    filter come back flagged hasFilter. Namespace: LIVE unless the caller may
    design and asked for draft (interface_namespace enforces)."""
    require_table_in_tenant(table_id, current['tenant_id'])
    tenant = current.get('tenant_id')
    ns = interface_namespace(current, draft)
    roles = gate_roles(current)   # T1857

    full = {}
    try:
        with open(os.path.join(sidebar_config_dir(tenant, ns), 'full_config.json'),
                  encoding='utf-8') as f:
            full = json.load(f)
    except Exception:
        full = {}

    occurrences = []
    pdir = page_configs_dir(tenant, ns)
    for p in menu_pages_for_roles(full, roles):
        # Same sanitisation as permissions._page_path / router_pageconfig.
        safe = ''.join(c for c in p['pageId'] if c.isalnum() or c in '-_')
        path = os.path.join(pdir, safe + '.json') if safe else None
        if not path or not os.path.exists(path):
            continue
        try:
            with open(path, encoding='utf-8') as f:
                cfg = json.load(f)
            cfg = normalize_page_config(cfg)
        except Exception:
            continue
        for occ in occurrences_from_config(cfg, table_id, roles):
            occ.update(p)
            occurrences.append(occ)

    return JSONResponse({'tableId': table_id, 'occurrences': occurrences,
                         'level': 'config'})


@router.get('/api/search/add-targets')
def add_targets(draft: int = Query(default=0), current=Depends(get_current_user)):
    """Where can THIS caller create a record, and through which widget?

    One sweep over the pages this caller's roles can open (menu_pages_for_roles),
    reusing the SAME traversal and the SAME widget role gates that answer "where
    is this record seen" -- occurrences_from_config with a predicate, not a
    second descent that would drift from it.

    Answers with ONE entry per table: the first widget found that offers
    `createRecord` AND whose op gate this caller passes. First, not all, because
    the consumer is a command palette listing "New record in <table>" -- a list
    with the same table five times, once per page it appears on, is a worse
    answer than a list with it once.

    ⚠ THIS OFFERS, IT DOES NOT ENFORCE. It exists so a palette does not show
    someone an action they cannot perform anywhere -- UI consistency. It is NOT a
    security boundary: the panel form path creates rows without asking the
    per-widget question at all (measured; T1639 carries the decision about the
    model). Nothing may be built on top of this as if it were a gate.
    """
    tenant = current.get('tenant_id')
    ns = interface_namespace(current, draft)
    roles = gate_roles(current)   # T1857

    def _op_allowed(w, op_key, fallback):
        return widget_op_allowed(current, w, op_key, fallback)

    full = {}
    try:
        with open(os.path.join(sidebar_config_dir(tenant, ns), 'full_config.json'),
                  encoding='utf-8') as f:
            full = json.load(f)
    except (OSError, ValueError) as exc:
        # T1300: an unreadable sidebar means NO pages to sweep, so the answer is
        # an empty list -- correct, and indistinguishable from "nothing to add
        # anywhere". Say which it was rather than let the two look alike.
        full = swallowed('search.add_targets.sidebar', {}, tenant=tenant, ns=ns, err=str(exc))

    # Table NAMES come from the same cached schema the search itself uses -- the
    # palette shows a name, and a sweep that returned only ids would push every
    # consumer into a second lookup (or into printing "#938" at a person).
    names = {}
    try:
        for row in _load_schema(tenant_app_ids(tenant)):
            names[str(row.get('table_id'))] = row.get('table_name') or ''
    except (OSError, ValueError, KeyError, TypeError) as exc:
        # A name we cannot read is UNKNOWN, not empty: the entry still travels,
        # and the client falls back to the id rather than to a blank row.
        names = swallowed('search.add_targets.schema', {}, tenant=tenant, err=str(exc))

    seen = {}
    pdir = page_configs_dir(tenant, ns)
    for p in menu_pages_for_roles(full, roles):
        safe = ''.join(c for c in p['pageId'] if c.isalnum() or c in '-_')
        path = os.path.join(pdir, safe + '.json') if safe else None
        if not path or not os.path.exists(path):
            continue
        try:
            with open(path, encoding='utf-8') as f:
                cfg = normalize_page_config(json.load(f))
        # silent-ok: one unreadable page config contributes no targets; failing
        # the whole sweep would take the palette's action list away from everyone
        # because ONE page is corrupt. Same fail-open the occurrences endpoint
        # above makes, for the same reason, and the narrow class list says which
        # failures are expected: a missing/unreadable file and a bad JSON body.
        except (OSError, ValueError):
            continue
        for t in add_targets_from_config(cfg, roles, _op_allowed, occurrences_from_config):
            key = str(t.get('tableId'))
            if key in seen or t.get('tableId') is None:
                continue
            t['tableName'] = names.get(key, '')
            t.update(p)          # pageId, pageLabel, menuSection, url
            seen[key] = t

    return JSONResponse({'targets': list(seen.values()), 'level': 'config'})
