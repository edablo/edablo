# SPDX-License-Identifier: AGPL-3.0-or-later
"""Global per-field role access -- the E18-S3 field_meta overlay (T1482).

Split out of permissions.py, which had sat over its 900-line cap since
2026-08-31 while the ratchet only checks files a push touches: the breach was
therefore invisible until somebody edited the file, and then it fell on that
person for fifteen lines they did not write. This module is the cut the audit
named three times (2026-09-02, 09-04, 09-06): the field-level layer is a
self-contained cluster that referenced nothing else in permissions.py.

Same posture as the T1179 S3 split (permissions_common, recordlayout_perms,
permissions_aisuggest, permissions_linkfilter): the names are RE-EXPORTED from
permissions, because routers, pdf_render and the regression guards reach them
as `permissions.field_role_blocked_cols` and did not ask to be moved.

Nothing here changed except its address -- the block came across verbatim.
"""
import os
import time

from .observability.swallow import swallow
from .scoped_cache import ScopedTTLCache   # T2443
from .permissions_common import FieldMetaUnreadable, _field_meta_fields, coerce_roles, gate_roles


# ── E18-S3: global per-field role-access (field_meta overlay) ──────────────
#
# field_meta/{tableId}.json may carry an optional roleAccess list per field
# (STRING "field_XXXX" keys, D3). Non-empty roleAccess = ONLY those roles may
# see the field's DATA and NAME -- anywhere: grid data, record detail, schema
# lists, raw schema, global search, footer/chart/stat aggregations, link
# options, response echoes. This gate sits ABOVE the per-widget visibleTo
# gate (hidden_fields_for_role): a blocked field disappears for the role
# regardless of widget/view config. Empty/absent roleAccess = everyone. The
# OWNER always sees everything (mirrors the can_access_widget god-mode and
# prevents an owner locking themselves out of their own data). Enforcement is
# by REAL role (effective_role) -- View-As never changes it.
#
# Known, accepted side channel (same posture as the E4 per-widget layer):
# filter conditions may still reference a blocked field (a developer filter
# on a hidden column is a legitimate pattern, and the server cannot tell a
# dev filter from a user-crafted one), so row COUNTS can be probed. Direct
# value/name disclosure is what this layer closes.





def field_role_blocked_cols(table_id, roles, tenant_id=None, if_open=False):
    """Set of field cols ('field_XXXX') whose field_meta.roleAccess excludes the
    user (T56: ``roles`` is a SET). 'owner' in roles -> none blocked; roleAccess
    empty/absent -> not blocked; otherwise blocked unless at least one of the
    user's roles is listed. Accepts a scalar role too (coerced).

    T1100/T1102 (the maintainer: "no gaps anywhere"): the set is TRANSITIVE. A formula,
    lookup, rollup or count computed from a blocked field showed that field's
    value under another name -- the documented side channel is closed here,
    in the ONE function every reader (grid, schema, search, stat, chart,
    aggregate, pivot, export/PDF, links, forms, AI) already calls, so no
    reader needs to know. The edges are Baserow's own database_fielddependency
    (dependant -> dependency, plus `via` = the link field a lookup reaches
    through, so a blocked LINK blocks what is looked up through it); a
    dependency in another table is judged against THAT table's field_meta.
    A derived field with its OWN roleAccess is judged by that list alone (the
    designer's explicit decision wins over inheritance). The primary field is
    deliberately not exempt.

    T2562: ``if_open`` answers for the day this table is open to the roles (a proposal
    that opens it says what stays hidden). A description only, never a gate."""
    roleset = roles if isinstance(roles, set) else coerce_roles(roles)
    if 'owner' in roleset or not table_id:
        return set()
    try:
        tid = int(table_id)
    except (TypeError, ValueError):
        return set()

    direct_cache = {}
    # T2139: the table-level setting. Empty in the common case, and then this
    # function behaves exactly as before (no extra I/O beyond one stat).
    from .table_access import hidden_tables
    hidden = hidden_tables(roleset, tenant_id)
    if if_open:
        hidden = set(hidden) - {tid}

    def direct_blocked(t):
        s = direct_cache.get(t)
        if s is None:
            s = set(_table_access_cols(t, hidden)) if hidden else set()
            for col, entry in _field_meta_fields(t, tenant_id).items():
                if not isinstance(entry, dict):
                    continue
                ra = entry.get('roleAccess')
                if ra and isinstance(ra, list) and roleset.isdisjoint(ra):
                    s.add(col)
            direct_cache[t] = s
        return s

    blocked = set(direct_blocked(tid))
    own_meta = _field_meta_fields(tid, tenant_id)
    try:
        edges, table_of, by_table = _dependency_graph()
    except FieldMetaUnreadable:
        # T2444: without the graph nobody knows which formulas read a blocked
        # field. That matters only where something IS blocked: a tenant with no
        # roleAccess and no hidden table has nothing to inherit.
        if hidden or _tenant_restricts_fields(tenant_id):
            raise
        return blocked
    for fid in by_table.get(tid, ()):
        col = 'field_%d' % fid
        if col in blocked:
            continue
        # Explicit beats inherited: a derived field with its OWN roleAccess is
        # the designer's decision (e.g. "remaining leave" visible to staff while
        # the entitlement it is computed from is not) and is judged by that list
        # alone -- the role got here, so the list admits it. Only fields with no
        # allowlist of their own inherit the blocks of what they read.
        own = own_meta.get(col)
        if isinstance(own, dict) and own.get('roleAccess'):
            continue
        stack, seen = list(edges.get(fid, ())), set()
        while stack:
            d = stack.pop()
            if d in seen:
                continue
            seen.add(d)
            dt = table_of.get(d)
            if dt is not None and ('field_%d' % d) in direct_blocked(dt):
                blocked.add(col)
                break
            stack.extend(edges.get(d, ()))
    return blocked


def _tenant_restricts_fields(tenant_id):
    """Does any field of this tenant carry roleAccess? Asked only when the
    dependency graph is missing. An overlay that will not read raises."""
    from .tenant_paths import field_meta_dir
    folder = field_meta_dir(tenant_id)
    for name in os.listdir(folder) if os.path.isdir(folder) else ():
        stem, ext = os.path.splitext(name)
        if ext != '.json' or not stem.isdigit():
            continue
        if any(isinstance(e, dict) and e.get('roleAccess')
               for e in _field_meta_fields(int(stem), tenant_id).values()):
            return True
    return False


def field_rules_apply(roles, tenant_id=None):
    """Does any field or table setting of this tenant narrow what `roles` see?
    False for an owner and for a tenant that hides nothing."""
    roleset = roles if isinstance(roles, set) else coerce_roles(roles)
    if 'owner' in roleset:
        return False
    from .table_access import hidden_tables
    return bool(hidden_tables(roleset, tenant_id)) or _tenant_restricts_fields(tenant_id)


# ── T2139: table-level visibility, folded into the field gate ──────────────
#
# A table hidden from the role set (table_access.json) blocks EVERY one of its
# fields -- including a field created a minute ago, because the catalogue is
# read live (5 s cache), not copied into field_meta -- and every LINK field
# anywhere that points INTO it. Because both land in direct_blocked above, the
# T1102 walk then blocks any lookup/rollup/formula that reads the hidden table
# through a link, in any table. Readers that render rows re-admit the link
# field itself as a MASKED column (masked_link_cols): the column stays, the
# value reads "No access" with no record name and no id.
_TA_TTL = 5.0
_TA_CACHE = ScopedTTLCache('table access fields', _TA_TTL)   # T2443: table_id -> [(field_id, link_target_or_None)]


def _table_fields_and_links(t):
    hit = _TA_CACHE.get(t)
    if hit is not None:
        return hit
    from .pg import pg_connect
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute(
            'SELECT f.id, l.link_row_table_id FROM database_field f '
            'LEFT JOIN database_linkrowfield l ON l.field_ptr_id = f.id '
            'WHERE f.table_id = %s AND f.trashed = false', (int(t),))
        rows = [(r[0], r[1]) for r in cur.fetchall()]
    finally:
        conn.close()
    return _TA_CACHE.put(t, rows)


def _table_access_cols(t, hidden):
    """Cols of table `t` blocked by the table-level setting: all of them when
    `t` is hidden, otherwise its link fields into a hidden table."""
    rows = _table_fields_and_links(t)
    if t in hidden:
        return {'field_%d' % fid for fid, _tgt in rows}
    return {'field_%d' % fid for fid, tgt in rows if tgt is not None and int(tgt) in hidden}


def masked_link_cols(table_id, roles, tenant_id=None):
    """Link cols of `table_id` that point into a table hidden from `roles`.
    They are in field_role_blocked_cols (so every reader that does not know
    better drops them -- fail closed), and the row/schema readers that DO know
    keep the column and mask its value as "No access" (T2139 decision 2)."""
    from .table_access import hidden_tables
    roleset = roles if isinstance(roles, set) else coerce_roles(roles)
    if 'owner' in roleset or not table_id:
        return set()
    try:
        tid = int(table_id)
    except (TypeError, ValueError):
        return set()
    hidden = hidden_tables(roleset, tenant_id)
    if not hidden or tid in hidden:
        return set()
    out = set()
    for fid, tgt in _table_fields_and_links(tid):
        if tgt is None or int(tgt) not in hidden:
            continue
        col = 'field_%d' % fid
        # A per-field roleAccess that already blocks the column wins: that is
        # the designer hiding the column outright, not "show it as No access".
        entry = _field_meta_fields(tid, tenant_id).get(col)
        ra = entry.get('roleAccess') if isinstance(entry, dict) else None
        if ra and isinstance(ra, list) and roleset.isdisjoint(ra):
            continue
        out.add(col)
    return out


def masked_link_cols_for_request(current, table_id):
    return masked_link_cols(table_id, gate_roles(current), (current or {}).get('tenant_id'))


def mask_link_values(row, masked):
    """Replace each masked link cell with one value-less marker (or [] when the
    cell was empty). No id, no name: the name itself can be confidential."""
    if not masked or not isinstance(row, dict):
        return row
    from .table_access import NO_ACCESS
    for col in masked:
        if col in row:
            v = row[col]
            row[col] = ([{'id': None, 'value': NO_ACCESS, 'noAccess': True}]
                        if (isinstance(v, list) and v) else [])
    return row


# T1102: Baserow's field-dependency graph for the whole instance (a few
# thousand rows), refreshed every 60 s. edges = {dependant_id: {dependency ids}}
# (the `via` link field counts as a dependency too), table_of = {field_id:
# table_id}, by_table = {table_id: [dependant field ids]}. On a PG hiccup the
# last good graph is kept rather than answering "no dependencies" -- a stale
# graph can over-block for a minute; an empty one would un-block. T2444: and
# with NO last good graph (a cold start) it RAISES, for the same reason.
_DEP_CACHE = {'at': 0.0, 'edges': None, 'table_of': None, 'by_table': None}
_DEP_GEN = 0   # goes up with every schema change: a read that started before it is not kept
_DEP_TTL = 60.0
# T1215: two bounds on the WAIT, never on the ANSWER: no caller may sit on an
# unreachable database for the graph. Before T1215 a dead PG cost 20 s PER CALL -- pg_connect budgets
# _POOL_CONNECT_TIMEOUT (10 s) and retries once through its pool-rebuild loop --
# and the failure was never remembered, because _DEP_CACHE['at'] is written only
# on success. That is 244 s on a CI run with no PG (41 of 95 backend tests reach
# this path) and, in production, 20 s on every request touching a field gate while
# the database is down.
#   _DEP_PROBE_TIMEOUT: a plain socket against the same host/port pg_conf uses,
#     tried BEFORE the pooled connection. Unreachable -> take the existing failure
#     branch at once. A healthy postgres_baserow is one container away, so the
#     probe costs well under a millisecond and runs at most once per _DEP_TTL.
#   _DEP_FAIL_TTL: negative cache. A dead PG is asked once per window instead of
#     once per call. Deliberately far shorter than _DEP_TTL: until it passes a
#     restricted tenant answers 503, so recovery must be quick.
# The pool is NOT reconfigured and snapshot handling is untouched: pg_connect
# folds a connect_timeout override into the pool (built once, so an override
# would be silently ignored), and _apply_snapshot=False would have changed which
# schema this query reads.
_DEP_PROBE_TIMEOUT = float(os.environ.get('PG_DEP_PROBE_TIMEOUT', '1.0'))
_DEP_FAIL_TTL = 5.0
_DEP_FAIL_AT = 0.0


def forget_dependency_graph():
    """A field was made or changed: the graph read before it does not know what the field
    reads, so it is not used again, not even when the database does not answer (T2694)."""
    global _DEP_FAIL_AT, _DEP_GEN
    _DEP_GEN += 1
    _DEP_FAIL_AT = 0.0
    _DEP_CACHE.update(at=0.0, edges=None, table_of=None, by_table=None)


def _pg_reachable():
    """True when a TCP connect to the Baserow PG host succeeds inside the probe
    budget. Cheap liveness check, not a substitute for the real connection: a
    port that accepts but cannot serve still falls through to the branch below."""
    import socket
    from .pg import pg_host, pg_port
    try:
        with socket.create_connection((pg_host(), pg_port()), _DEP_PROBE_TIMEOUT):
            return True
    # The caller turns False into its failure branch and stamps
    # _DEP_FAIL_AT, so the failure is recorded there rather than lost here.
    # silent-ok: an unreachable probe IS the answer this function exists to give.
    except Exception:
        return False


def _last_good_graph():
    kept = _DEP_CACHE.copy()   # read once: forget_dependency_graph() may run in another thread
    if kept['edges'] is None:
        raise FieldMetaUnreadable('the field dependency graph could not be read')
    return kept['edges'], kept['table_of'], kept['by_table']


def _dependency_graph():
    """(edges, table_of, by_table). FieldMetaUnreadable when the database does not
    answer and there is no earlier graph to fall back on (T2444)."""
    global _DEP_FAIL_AT
    now = time.time()
    kept = _DEP_CACHE.copy()
    if kept['edges'] is not None and now - kept['at'] < _DEP_TTL:
        return kept['edges'], kept['table_of'], kept['by_table']
    if now - _DEP_FAIL_AT < _DEP_FAIL_TTL:
        # PG was unreachable moments ago. Answer from what we already have rather
        # than paying the connect budget again -- same answer as the failure
        # branch below, which is the point: only the waiting is skipped.
        return _last_good_graph()
    edges, table_of, by_table = {}, {}, {}
    gen = _DEP_GEN
    try:
        if not _pg_reachable():
            raise OSError('postgres_baserow unreachable within the probe budget')
        from .baserow_client import _pg   # local: this module is imported early by the client layer
        conn = _pg()
        try:
            cur = conn.cursor()
            cur.execute('SELECT dependant_id, dependency_id, via_id FROM database_fielddependency')
            ids = set()
            for a, b, v in cur.fetchall():
                if a is None:
                    continue
                ids.add(a)
                for dep in (b, v):
                    if dep is not None:
                        edges.setdefault(a, set()).add(dep)
                        ids.add(dep)
            if ids:
                # T2443: public. = always live. A snapshot's copy of this table holds ONE
                # tenant's fields, and this graph is cached for everybody.
                cur.execute('SELECT id, table_id FROM public.database_field WHERE id = ANY(%s)', (list(ids),))
                for fid, t in cur.fetchall():
                    table_of[fid] = t
            for fid in edges:
                t = table_of.get(fid)
                if t is not None:
                    by_table.setdefault(t, []).append(fid)
        finally:
            conn.close()
    except Exception:
        _DEP_FAIL_AT = now
        swallow('permissions_fields._dependency_graph', cached=_DEP_CACHE['edges'] is not None)
        return _last_good_graph()
    _DEP_FAIL_AT = 0.0
    if gen == _DEP_GEN:
        _DEP_CACHE.update(at=now, edges=edges, table_of=table_of, by_table=by_table)
    return edges, table_of, by_table


def blocked_cols_for_request(current, table_id):
    """field_role_blocked_cols for the caller's gate role set (gate_roles: View-As narrows, T1857)."""
    return field_role_blocked_cols(
        table_id, gate_roles(current), (current or {}).get('tenant_id'))


# ── T112: global per-field WRITE allowlist (field_meta.editRoles) ───────────
#
# field_meta/{tableId}.json may carry an optional editRoles list per field
# (STRING "field_XXXX" keys, D3). Non-empty editRoles = ONLY those roles may
# WRITE the field's value; everyone else still SEES it (roleAccess governs
# visibility) but any write body touching it is rejected. Empty/absent
# editRoles = everyone with write access (today's behaviour). The OWNER always
# may (mirrors roleAccess/addRoles god-mode). Enforcement is by gate_roles:
# the REAL role, except an owner in View-As is judged as the preview (T1857,
# narrowing only). This is the GLOBAL layer of
# the two-layer editability model: the per-widget `editable` toggle can only
# narrow it further, never widen it.

def field_edit_blocked_cols(table_id, roles, tenant_id=None):
    """Set of field cols ('field_XXXX') whose field_meta.editRoles excludes the
    user from WRITING (T112). 'owner' in roles -> none blocked; editRoles
    empty/absent -> not blocked; otherwise blocked unless at least one of the
    user's roles is listed. Accepts a scalar role too (coerced)."""
    roleset = roles if isinstance(roles, set) else coerce_roles(roles)
    if 'owner' in roleset or not table_id:
        return set()
    blocked = set()
    for col, entry in _field_meta_fields(table_id, tenant_id).items():
        if not isinstance(entry, dict):
            continue
        er = entry.get('editRoles')
        if er and isinstance(er, list) and roleset.isdisjoint(er):
            blocked.add(col)
    return blocked


def _locked_from_the_other_side(table_id, roles, tenant_id):
    """Link cols of `table_id` whose related field is locked for `roles`: both are one relation."""
    if 'owner' in roles or not table_id or not _any_edit_lock(roles, tenant_id):
        return set()
    from .baserow_client import _pg   # local, as above
    conn = _pg()
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT l.field_ptr_id, l.link_row_table_id, l.link_row_related_field_id "
            "FROM database_linkrowfield l JOIN database_field f ON f.id = l.field_ptr_id "
            "WHERE f.table_id = %s AND l.link_row_related_field_id IS NOT NULL", (int(table_id),))
        links = cur.fetchall()
    finally:
        conn.close()
    return {f"field_{fid}" for fid, target, twin in links
            if f"field_{twin}" in field_edit_blocked_cols(target, roles, tenant_id)}


def _any_edit_lock(roles, tenant_id):
    """Whether any table locks a field for `roles`; without that there is nothing to look up."""
    from .tenant_paths import field_meta_dir
    try:
        names = os.listdir(field_meta_dir(tenant_id))
    except FileNotFoundError:
        return False
    return any(field_edit_blocked_cols(n[:-5], roles, tenant_id) for n in names if n.endswith('.json'))


def edit_blocked_cols_for_request(current, table_id):
    """field_edit_blocked_cols for the caller's gate role set (gate_roles: View-As narrows, T1857),
    plus the login column of the People table (T2673: only the owner and a designer write it)."""
    from .people_map import login_column   # local: people_map reaches back to permissions
    roles, tenant_id = gate_roles(current), (current or {}).get('tenant_id')
    blocked = field_edit_blocked_cols(table_id, roles, tenant_id)
    blocked |= _locked_from_the_other_side(table_id, roles, tenant_id)
    login = login_column(current, table_id) if table_id else None
    return blocked | {login} if login else blocked


























def field_add_roles(table_id, field_col, tenant_id=None):
    """GLOBAL per-field +New allowlist from the field_meta overlay (T101-S2):
    field_meta.fields[field_col].addRoles. List of role slots permitted to add a
    new select OPTION / linked RECORD via this field's picker; [] == everyone."""
    if not field_col or table_id is None:
        return []
    entry = _field_meta_fields(table_id, tenant_id).get(field_col)
    if not isinstance(entry, dict):
        return []
    ar = entry.get('addRoles')
    return list(ar) if isinstance(ar, list) else []


def can_add_on_field(current, table_id, field_col):
    """True if the caller may use the +New affordance on this field (T101-S2).
    Owner always may; otherwise the field's addRoles must be empty (everyone) or
    intersect the caller's REAL roles (View-As ignored). Enforced server-side on
    add_select_option; mirrored as the front-end gate on every picker's '+'. """
    roles = gate_roles(current)   # T1857: View-As narrows
    if 'owner' in roles:
        return True
    allow = field_add_roles(table_id, field_col, (current or {}).get('tenant_id'))
    if not allow:
        return True
    return not roles.isdisjoint(allow)

def adding_switched_on(current, table_id, field_id) -> bool:
    """T2735: the field's own switch for adding options, the one the pickers show "+" by."""
    entry = _field_meta_fields(table_id, (current or {}).get("tenant_id")).get("field_%d" % int(field_id))
    return isinstance(entry, dict) and entry.get("allowAddOptions") is True
