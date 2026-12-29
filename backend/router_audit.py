# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_audit.py
# GET /api/audit/record?table_id=&row_id=&limit=50&offset=0
# GET /api/audit/tables?ids=&since=&limit=&offset=   (T1537 activity stream)
# Paginated record-level history from panel.audit_log (written since PHASE 0
# slice 2 — all creates, updates, deletes are already captured there).
# Auth-gated + tenant-guarded (require_table_in_tenant).

import re
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, HTTPException
from fastapi.responses import JSONResponse
from .deps import get_current_user
from .table_reach import require_table_reachable   # T1953
from .person_keys import People   # T2617
from . import audit as _audit
from .pg import pg_connect, PgError
from . import row_history as _rh   # T1980: Baserow row history as a second source
from .history_links import name_links, link_cells   # T2472: linked rows by name, within what the caller may see
from .audit import purge_old
from .tenant_context import require_table_in_tenant
from .permissions import blocked_cols_for_request, field_role_blocked_cols, gate_roles
from .permissions_fields import field_rules_apply
from .permissions_common import refuse_unreadable   # T1422
from .observability.swallow import swallow
from .baserow_rows_common import _require_rows_in_scope   # T2147 (S-16): the ROW boundary
from .row_scope import row_scope_ids as _row_scope_ids    # T2147 (S-16): ...as an id set, for the stream

router = APIRouter()

# Redaction sentinel sent in place of a blocked field's value. The frontend
# renders a "<label> changed" marker (T20-S3) and never receives the value.
_REDACTED = {"redacted": True}

# T85-S1/S3: an audit change key shaped like 'field_<id>' is the stable id used by
# the post-T85 write path; anything else is a legacy field TITLE (pre-T85 rows).
_ID_KEY_RE = re.compile(r"^field_\d+$")


def _redact_changes(changes, blocked_cols, blocked_titles):
    """Mask role-blocked field values in an audit ``changes`` payload.

    Pure (no I/O) so it is unit-testable. Handles both audit shapes:
      - update:        {fieldKey: {old, new}}      -> field keys at top level
      - create/delete: {"row": {fieldKey: value}}  -> fields nested under "row"
    Per-field format detection (T85-S1/S3): a key matching ``^field_\\d+$`` is a
    stable id (post-T85 write path) matched against ``blocked_cols``; any other
    key is a legacy field TITLE (pre-T85 rows) matched against ``blocked_titles``.
    So id-keyed rows stay correctly redacted across a field RENAME (the T20-S5
    leak), while old title-keyed rows keep working unchanged (zero migration).
    ``row`` / ``duplicated_from`` structure is preserved. Owner / no-restriction
    path passes empty sets and the input is returned unchanged.
    """
    if (not blocked_cols and not blocked_titles) or not isinstance(changes, dict):
        return changes

    def _blocked(fk):
        return (fk in blocked_cols) if _ID_KEY_RE.match(fk) else (fk in blocked_titles)

    out = {}
    for k, v in changes.items():
        if k == "row" and isinstance(v, dict):
            out[k] = {
                fk: (dict(_REDACTED) if _blocked(fk) else fv)
                for fk, fv in v.items()
            }
        elif _blocked(k):
            out[k] = dict(_REDACTED)
        else:
            out[k] = v
    return out


def _gone_cols(changes_list, titles):
    """The field_<id> keys of these entries that name no live field of the table.
    No setting is left to say who may read their values."""
    keys = set()
    for changes in changes_list:
        if isinstance(changes, dict):
            row = changes.get("row")
            keys.update(changes, row if isinstance(row, dict) else ())
    return {k for k in keys if _ID_KEY_RE.match(str(k)) and k not in titles}


def _preview_roles(user):
    """Roles the caller is previewing via View-As, clamped to owners only
    (mirrors /me: view_as is honored only when the real role is owner). Returns a
    list (possibly empty). Used ONLY to ADD redaction for the previewed role via a
    union of blocked-col sets -- it can never widen what the real role may see, so
    server enforcement stays real-role. Pure (no I/O), so it is unit-testable.
    """
    from .permissions_common import view_as_preview   # T2416: owner OR designer previews
    return sorted(view_as_preview(user))

def _name_links_or_502(user, by_table, previewing):
    """T2472. A failure is a refusal: the stored entries carry names that are
    only safe to send after this pass has checked them."""
    if not any(True for es in by_table.values() for e in es for _ in link_cells(e.get('changes'))):
        return   # no field cell on this page, nothing to name
    try:
        conn = pg_connect(connect_timeout=5)
        try:
            with conn.cursor() as cur:
                name_links(cur, user, by_table, previewing)
        finally:
            conn.close()
    except HTTPException:
        raise
    except Exception:
        swallow('router_audit.name_links_failed')
        raise HTTPException(502, 'Audit query failed')


_DEFAULT_LIMIT = 30
_MAX_LIMIT      = 200


@router.get('/api/audit/record')
def get_record_history(
    table_id: int = Query(...),
    row_id:   int = Query(...),
    limit:    int = Query(default=_DEFAULT_LIMIT, ge=1, le=_MAX_LIMIT),
    offset:   int = Query(default=0, ge=0),
    _user=Depends(get_current_user),
):
    """Return paginated history for (table_id, row_id), newest first.
    Response: {entries: [{id,ts,actor,action,changes,source}], total, has_more}
    T1980: panel.audit_log MERGED with Baserow's database_rowhistory (links,
    n8n, assistants, direct Baserow writes); rowhistory entries carry
    source='baserow' and `automation`.
    """
    require_table_in_tenant(table_id, _user['tenant_id'])
    require_table_reachable(_user, table_id)   # T1953: no visible page/card leads here -> 403
    # T2147 (audit 2026-11-04, S-16; open since T1953, worse since T1980 merged
    # database_rowhistory in). The TABLE was gated, the ROW was not: a row id is
    # not a secret, and a history is the row's content over time -- every value
    # it ever held, plus who linked what to it. So a role whose row boundary
    # hides a row read its whole past here. 404 like every other read of a row
    # outside the boundary (the maintainer 2026-09-19): the row is not there for this
    # person. A row that no longer exists cannot be shown to be in scope, so a
    # restricted caller does not get its history either; a caller with no rule
    # on the table is unaffected.
    _require_rows_in_scope(_user, table_id, [row_id])

    # T1146: retention runs from here as well as from startup -- rate-limited to
    # once an hour inside purge_old(), and this is the one endpoint whose whole
    # job is reading this table. Sync `def`, so FastAPI already runs it in the
    # threadpool and the UPDATE cannot stall the event loop. Fail-open: a failed
    # sweep must never turn a history read into an error.
    try:
        purge_old()
    except Exception as exc:
        print(f"[T1146] audit retention skipped: {exc}")

    # T20-S2: field cols hidden from the caller's REAL role (owner -> empty set).
    # Values for these fields are redacted server-side before leaving the box.
    # T20-S6: when an owner previews a role (View-As), also fold in that role's
    # blocked cols so the timeline matches what the previewed role would see. UNION
    # of blocked-col sets (never role sets) -> preview can only HIDE more, never
    # reveal; View-As is already clamped to owners. Enforcement stays real-role.
    blocked = set(blocked_cols_for_request(_user, table_id))
    _preview = _preview_roles(_user)
    if _preview:
        blocked |= set(field_role_blocked_cols(table_id, set(_preview), _user.get('tenant_id')))

    field_titles = {}   # T85-S1: field_<id> -> current title (filled from live schema below)
    try:
        conn = pg_connect(connect_timeout=5)
        try:
            with conn.cursor() as cur:
                # T1980: the WHOLE record history from both sources, paginated
                # below in Python -- dedup between the two needs both sides of a
                # page boundary, and an exact total needs the dedup done. Bounded
                # by row_history.MAX_ROWS per source (northwind max 3219, p99.9 219).
                cur.execute(
                    """
                    SELECT id, ts, actor, action, changes, source
                    FROM (SELECT a.*, octet_length(changes::text) AS size,
                                 sum(octet_length(changes::text)) OVER (ORDER BY ts DESC, id DESC) AS upto
                          FROM (SELECT id, ts, actor, action, changes, source FROM panel.audit_log
                                WHERE tenant_id=%s AND table_id=%s AND row_id=%s AND action = ANY(%s)
                                ORDER BY ts DESC, id DESC
                                LIMIT %s) a) sized
                    WHERE coalesce(upto - size, 0) < %s
                    ORDER BY ts DESC
                    """,
                    (_user['tenant_id'], table_id, row_id, list(_ROW_ACTIONS), _rh.MAX_ROWS, _rh.MAX_BYTES),   # T2414 p.4: tenant + row actions only, like get_tables_activity
                )
                rows = cur.fetchall()

                # T85-S1: resolve field_<id> -> CURRENT title from the LIVE schema.
                # Read ALWAYS (not just when blocked): the response carries this map
                # so the frontend renders post-T85 id-keyed changes with names, and
                # legacy title-keyed redaction reuses it. One indexed read.
                # Rename-proof: id-keyed rows are matched by stable id (below), so a
                # field RENAME no longer un-redacts older entries (the T20-S5 leak).
                cur.execute(
                    "SELECT id, name FROM database_field "
                    "WHERE table_id=%s AND trashed=false",
                    (table_id,),
                )
                field_titles = {f"field_{fid}": nm for fid, nm in cur.fetchall()}

                secret = _audit.secret_cols_of(cur, table_id)   # T2719

                # T1980: LAST, because a refused SELECT aborts the transaction
                # and every query after it would fail with it. The panel's own
                # history must not go dark because the second source did.
                try:
                    history = _rh.read_row_history(cur, table_id, row_id)
                except PgError as exc:
                    print(f"[T1980] row history unavailable for {table_id}/{row_id}: {exc}")
                    conn.rollback()
                    history = []
        finally:
            conn.close()
    except Exception:
        swallow('router_audit.query_failed')   # T2147 (S-21): no str(exc) in the response (it carries SQL)
        raise HTTPException(502, 'Audit query failed')

    # Legacy (pre-T85, title-keyed) rows: map each blocked field_<id> to its
    # CURRENT title so title-keyed entries still redact (best-effort across rename).
    blocked_titles = {field_titles[c] for c in blocked if c in field_titles}

    audit_entries = [
        {'id': r[0], 'ts': r[1], 'actor': r[2], 'action': r[3],
         'changes': r[4], 'source': r[5]}
        for r in rows
    ]
    title_to_key = {nm: k for k, nm in field_titles.items()}
    # T1980: a rowhistory key for a field that no longer exists has no rule left
    # to redact it by (its field_meta went with it), so its value never leaves.
    history = _rh.only_known_fields(history, field_titles)
    merged = _rh.merge(audit_entries, history, title_to_key)
    total = len(merged)

    # Redaction runs on BOTH sources the same way: rowhistory keys are field_XXXX,
    # the post-T85 audit shape, so _redact_changes masks them by stable id.
    page = [dict(e) for e in merged[offset:offset + limit]]
    _name_links_or_502(_user, {table_id: page}, bool(_preview))
    if field_rules_apply(gate_roles(_user), _user.get('tenant_id')):
        blocked |= _gone_cols([e['changes'] for e in page], field_titles)
    people = People(_user)
    entries = [
        people.entry(dict(e, ts=e['ts'].isoformat() if e['ts'] else None,
                          changes=_redact_changes(_audit.mask_secrets(e['changes'], secret), blocked, blocked_titles)))
        for e in page
    ]

    return JSONResponse({
        'entries':      entries,
        'total':        int(total),
        'has_more':     (offset + limit) < total,
        # T85-S1: id -> current title (display only). T2414 p.3: never the NAME of a
        # column this caller may not see -- the values are redacted above, and a
        # name is as much a disclosure ("Salary", "Margin") as a value.
        'field_titles': {k: v for k, v in field_titles.items() if k not in blocked},
    })


def _stream_scope(current, table_ids):
    """-> (open_ids, scoped): tables with no row rule for this caller, and
    {table_id: sorted row ids} for the ones that have one.

    A boundary that cannot read its own rule REFUSES (503, T1422): the
    permissive substitute would be "no scope", i.e. the whole stream."""
    open_ids, scoped = [], {}
    for tid in table_ids:
        try:
            ids = _row_scope_ids(tid, current)
        except HTTPException:
            raise
        except Exception:
            refuse_unreadable('router_audit._stream_scope', tid=tid)
        if ids is None:            # None is NOT an empty set -- see _require_rows_in_scope
            open_ids.append(tid)
        else:
            scoped[tid] = sorted(ids)
    return open_ids, scoped


def _stream_table_clause(open_ids, scoped):
    """The table part of the stream's WHERE, with its params. Pure.

    `(table_id = ANY(open) OR (table_id = a AND row_id = ANY(ids_a)) OR ...)`.
    A scoped table with NO visible row contributes nothing; when nothing at all
    is left the clause is FALSE -- an empty stream, not an unscoped one."""
    parts, params = [], []
    if open_ids:
        parts.append('table_id = ANY(%s)')
        params.append(list(open_ids))
    for tid in sorted(scoped):
        if scoped[tid]:
            parts.append('(table_id = %s AND row_id = ANY(%s))')
            params.extend([tid, list(scoped[tid])])
    if not parts:
        return 'FALSE', []
    return '(' + ' OR '.join(parts) + ')', params


def _stream_entries(rows, blocked_by_table, titles_by_table):
    """Rows -> response entries, each redacted with ITS OWN table's blocked set.

    Pure (no I/O) so the property that matters can be PROVEN by a guard instead of
    trusted: an entry from table A must be redacted by A's set and by nothing
    else. The bug this shape exists to prevent renders perfectly -- one `blocked`
    set reused across tables shows a field hidden in A through a row from B, and
    nothing anywhere reports an error.

    `rows` are (id, ts, actor, action, changes, source, table_id, row_id).
    A table absent from either dict redacts NOTHING, which is why callers must
    build both maps from the SAME id list they authorised.
    """
    out = []
    for r in rows:
        tid = r[6]
        blocked = blocked_by_table.get(tid, set())
        titles = titles_by_table.get(tid, {})
        blocked_titles = {titles[c] for c in blocked if c in titles}
        out.append({
            'id':       r[0],
            'ts':       r[1].isoformat() if hasattr(r[1], 'isoformat') else r[1],
            'actor':    r[2],
            'action':   r[3],
            'changes':  _redact_changes(r[4], blocked, blocked_titles),
            'source':   r[5],
            'table_id': tid,
            'row_id':   r[7],
        })
    return out


# -- T1537: the global activity stream ---------------------------------------
#
# Same table, same redaction, MANY tables at once. The multi-table shape is the
# entire risk of this endpoint and it fails in two ways that both render
# perfectly:
#
#   1. REDACTION IS PER TABLE. `blocked_cols_for_request` takes a table_id, so a
#      set computed once and applied to every row would leak a field hidden in
#      table A through an entry from table B. The sets and the field-title maps
#      below are dicts keyed by table_id and each row is redacted with its own
#      table's set -- there is deliberately no single `blocked` variable here.
#   2. ACTION CLASS IS A DECISION, NOT A SIDE EFFECT. `action` has 27 literal
#      values across the backend, not three. Measured 2026-09-10: `api_token.*`
#      and `automation.*` carry NO table_id, so a table-scoped query drops them
#      by accident -- but `recovery_restore_schema`, `recovery_undo_restore`,
#      `recovery_restore_rows` and `recovery_sandbox_*` DO carry one, so
#      "everything with a table_id" would show owner-level recovery operations to
#      every technician in the tenant.
#
# tenant_id is filtered in SQL as well as via require_table_in_tenant: the guard
# authorises the ids we were GIVEN, the predicate makes a row from another tenant
# unreachable even if an id ever slipped past it. Index-backed either way --
# panel.audit_log carries (tenant_id, ts DESC).
# T1773: BOTH lists now come from ONE place -- audit.AUDIT_ACTIONS, which sits
# beside log_change, where the author of a new action already is. They used to
# live here, a file that author had no reason to open, so classifying an action
# was a second edit in a second file and the only thing that noticed was CI. The
# reasons that were written here moved WITH the entries (as `why`), because they
# are the part that would have been lost.
#
# The names stay: test_audit_stream.py and the stream query below read them, and
# renaming them would have made this migration look bigger than it is.
_ROW_ACTIONS = _audit.row_actions()
_EXCLUDED_ACTIONS = _audit.excluded_actions()

_MAX_TABLES = 50


def _parse_since(raw):
    """`since` -> the value the query may use, or None when it was not given.

    T1650: validated HERE, at the boundary, because an unparseable value used to
    travel all the way into the SQL, where Postgres raised on the comparison and
    the proxy turned that into **502** -- a "the server is down" answer to a typo
    in a query string. Measured: `since=90d`, `since=wczoraj`, `since=not-a-date`
    all gave 502; valid ISO gave 200. Two costs, not one: the caller is sent
    looking for a dead backend, and every such request lands in GlitchTip as a
    server crash, which is noise in the one channel that should carry real ones.

    ⚠ A rejection must NEVER degrade into `return None`. That is the cheap fix and
    it is worse than the bug: the caller asks for entries since yesterday, the
    filter is silently dropped, and it gets 200 with the WHOLE stream -- more data
    than it asked for, without a word. 502 at least shouts. So the failure path
    raises; it does not fall back.
    """
    if raw is None or raw == '':
        return None
    try:
        datetime.fromisoformat(raw)
    except ValueError:
        raise HTTPException(400, f'Not an ISO timestamp: {raw}. Expected e.g. 2026-09-01 or 2026-09-01T12:30:00.')
    return raw


def _parse_ids(raw):
    """Comma-separated table ids -> list of ints, deduped, order preserved."""
    out, seen = [], set()
    for part in (raw or '').split(','):
        part = part.strip()
        if not part:
            continue
        try:
            tid = int(part)
        except ValueError:
            raise HTTPException(400, f'Not a table id: {part}')
        if tid not in seen:
            seen.add(tid)
            out.append(tid)
    return out


@router.get('/api/audit/tables')
def get_tables_activity(
    ids:    str = Query(..., description='comma-separated table ids'),
    since:  str = Query(default=None, description='ISO timestamp; entries at or after it'),
    limit:  int = Query(default=_DEFAULT_LIMIT, ge=1, le=_MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    actor:  Annotated[str | None, Query(max_length=320, description='one person: login, key from users-map, or full name')] = None,
    _user=Depends(get_current_user),
):
    """Activity across several tables, newest first (T1537).

    Response mirrors /api/audit/record so one renderer serves both, with two
    additions a stream needs and a single record does not: every entry carries
    its own `table_id`, and `field_titles` is a map OF MAPS keyed by table id.
    """
    since = _parse_since(since)
    table_ids = _parse_ids(ids)
    if not table_ids:
        raise HTTPException(400, 'At least one table id is required.')
    if len(table_ids) > _MAX_TABLES:
        raise HTTPException(400, f'Too many tables ({len(table_ids)}); the cap is {_MAX_TABLES}.')

    tenant_id = _user['tenant_id']
    # Authorises every id BEFORE any of them reaches the query. A table outside
    # the tenant is a 4xx here, never an empty result that reads like "nothing
    # happened yet".
    for tid in table_ids:
        require_table_in_tenant(tid, tenant_id)
        require_table_reachable(_user, tid)   # T1953: no visible page/card leads here -> 403

    try:
        purge_old()
    except Exception as exc:
        print(f"[T1537] audit retention skipped: {exc}")

    # Per-table blocked sets. Same two layers as /record: the caller's REAL role,
    # plus (owner-only) the previewed role folded in as a UNION -- View-As can
    # hide more, never reveal.
    _preview = _preview_roles(_user)
    blocked_by_table = {}
    for tid in table_ids:
        b = set(blocked_cols_for_request(_user, tid))
        if _preview:
            b |= set(field_role_blocked_cols(tid, set(_preview), tenant_id))
        blocked_by_table[tid] = b

    # T2147 (S-16): the row boundary, per table. None = no rule for this caller
    # on that table (its entries pass whole); a set = only entries about those
    # rows. Resolved BEFORE the query and spliced into its WHERE, so `total`,
    # the page and has_more all describe the same, scoped, list.
    open_ids, scoped = _stream_scope(_user, table_ids)

    titles_by_table = {tid: {} for tid in table_ids}
    people = People(_user)
    try:
        conn = pg_connect(connect_timeout=5)
        try:
            with conn.cursor() as cur:
                tclause, tparams = _stream_table_clause(open_ids, scoped)
                params = [tenant_id, *tparams, list(_ROW_ACTIONS)]
                where = ('WHERE tenant_id=%s AND ' + tclause + ' '
                         'AND action = ANY(%s) AND row_id IS NOT NULL')
                if since:
                    where += ' AND ts >= %s'
                    params.append(since)
                if actor and actor.strip():   # T2617: here, because the browser no longer gets the login
                    where += ' AND lower(actor) = ANY(%s)'
                    params.append(people.logins_for(actor))

                cur.execute(f'SELECT COUNT(*) FROM panel.audit_log {where}', params)
                total = cur.fetchone()[0]

                cur.execute(
                    f'SELECT id, ts, actor, action, changes, source, table_id, row_id '
                    f'FROM panel.audit_log {where} ORDER BY ts DESC LIMIT %s OFFSET %s',
                    params + [limit, offset],
                )
                rows = cur.fetchall()

                # One read for all tables, grouped BY OWNER so a field id from
                # table A can never resolve to a name in table B.
                cur.execute(
                    'SELECT table_id, id, name FROM database_field '
                    'WHERE table_id = ANY(%s) AND trashed=false',
                    (list(table_ids),),
                )
                for t_id, fid, nm in cur.fetchall():
                    titles_by_table.setdefault(t_id, {})[f'field_{fid}'] = nm
                secret_by_table = {t: _audit.secret_cols_of(cur, t) for t in table_ids}   # T2719
        finally:
            conn.close()
    except HTTPException:
        raise
    except Exception:
        swallow('router_audit.query_failed')   # T2147 (S-21): no str(exc) in the response (it carries SQL)
        raise HTTPException(502, 'Audit query failed')

    if field_rules_apply(gate_roles(_user), tenant_id):
        for tid, titles in titles_by_table.items():
            blocked_by_table.setdefault(tid, set()).update(
                _gone_cols([r[4] for r in rows if r[6] == tid], titles))
    rows = [(*r[:4], _audit.mask_secrets(r[4], secret_by_table.get(r[6])), *r[5:]) for r in rows]
    entries = [people.entry(e) for e in _stream_entries(rows, blocked_by_table, titles_by_table)]
    by_table = {}
    for e in entries:
        by_table.setdefault(e['table_id'], []).append(e)
    _name_links_or_502(_user, by_table, bool(_preview))

    return JSONResponse({
        'entries':      entries,
        'total':        int(total),
        'has_more':     (offset + limit) < total,
        # T2414 p.3: names of columns hidden from this caller stay out (per table).
        'field_titles': {str(t): {k: v for k, v in m.items() if k not in blocked_by_table.get(t, ())}
                         for t, m in titles_by_table.items()},
    })
