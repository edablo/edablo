# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/notify_assignee.py
# T49 S2 — reactive producer: when a user is newly added to an "assignee" link
# field on a row, send them an in-app notification via notify().
#
# Wired from router_baserow.patch_table_record (right after the audit log_change
# on update). Fail-open by contract: a notification side-effect must NEVER break
# the PATCH that triggered it.
#
# ┌── T149: AUTH-TABLE LINKS ONLY ───────────────────────────────────────────┐
# │ An assignment only notifies when the link field points DIRECTLY at the   │
# │ tenant's auth users table (tenant_users_table): the linked row id IS the │
# │ key, resolved to that user's login. Links to any other table — business  │
# │ directories, machines, whatever — resolve to nobody and are silently     │
# │ ignored; the notification system treats every business table as opaque.  │
# │                                                                           │
# │ Two earlier bridges were removed here on purpose (T149):                 │
# │  · the T73 directory→auth link walk (a link field on a "people" table    │
# │    pointing at the auth table promoted that table to a person directory) │
# │  · the legacy display-name bridge (matching assignee names against auth  │
# │    user names — fragile: renames, diacritics, namesakes, coincidences).  │
# │ Wanting notifications for a table = put a real link to the users table   │
# │ on THAT table's rows; nothing else is ever guessed.                      │
# └──────────────────────────────────────────────────────────────────────────┘


from .pg import pg_connect
from .schema_lookup import primary_field as _primary_field   # T1347
from . import sql_ident as _sid
from .notifications import notify
from . import tenant_manager
from .scoped_cache import ScopedTTLCache   # T2448 p5

_PRIMARY_TTL = 300
_PRIMARY_CACHE = ScopedTTLCache('notify_primary', _PRIMARY_TTL, maxsize=2000)   # table_id -> primary_display_name | None
_LINK_TTL = 300
_LINK_CACHE = ScopedTTLCache('notify_link', _LINK_TTL, maxsize=2000)   # table_id -> {field_name: target_table_id}
_LOGIN_TTL = 300
_LOGIN_CACHE = ScopedTTLCache('notify_login', _LOGIN_TTL, maxsize=500)   # tenant -> {auth_row_id: login}


def _link_target_tables(table_id):
    """{link-field NAME -> target table id} for a table's non-trashed link_row
    fields. Keyed by NAME because the PATCH payload we diff is in
    user_field_names shape. Cached 300s."""
    c = _LINK_CACHE.get(table_id)
    if c is not None:
        return c
    out = {}
    try:
        conn = pg_connect(connect_timeout=3)
        try:
            with conn, conn.cursor() as cur:
                cur.execute(
                    "SELECT f.name, l.link_row_table_id "
                    "FROM database_field f "
                    "JOIN database_linkrowfield l ON l.field_ptr_id = f.id "
                    "WHERE f.table_id = %s AND f.trashed = false",
                    (int(table_id),))
                for nm, tgt in cur.fetchall():
                    if nm and tgt:
                        out[nm] = int(tgt)
        finally:
            conn.close()
    except Exception as e:
        print(f"[NOTIFY] link-target lookup failed: {e}")
        return out                    # T2448: a failed lookup is not remembered
    return _LINK_CACHE.put(table_id, out)


def _auth_login_map(tenant_id):
    """{auth users table row id -> login(email)} for a tenant's non-trashed auth
    users. Tiny (a tenant has a handful of logins). Cached 300s."""
    tkey = (tenant_id or "").strip().lower()
    if not tkey:
        return {}
    c = _LOGIN_CACHE.get(tkey)
    if c is not None:
        return c
    out = {}
    try:
        utid, fmap = tenant_manager.tenant_users_table(tkey)
        if utid and fmap and fmap.get("email"):
            # the shared 850 fallback holds every tenant's users -> scope it
            scope, params = "", []
            if "tenant" in fmap:
                scope = f" AND lower({fmap['tenant']}) = %s"
                params.append(tkey)
            conn = pg_connect(connect_timeout=3)
            try:
                with conn, conn.cursor() as cur:
                    cur.execute(
                        f"SELECT id, {fmap['email']} FROM {_sid.tbl(utid)} "
                        f"WHERE NOT trashed{scope}", tuple(params))
                    for rid, em in cur.fetchall():
                        em = (em or "").strip().lower()
                        if em:
                            out[int(rid)] = em
            finally:
                conn.close()
    except Exception as e:
        print(f"[NOTIFY] auth login map failed: {e}")
        return out                    # T2448: a failed lookup is not remembered
    return _LOGIN_CACHE.put(tkey, out)


def _users_table_id(tenant_id):
    """The tenant's auth users table id, or None. Cheap (tenant_manager caches)."""
    try:
        utid, _ = tenant_manager.tenant_users_table((tenant_id or "").strip().lower())
        return int(utid) if utid else None
    except Exception as e:
        print(f"[NOTIFY] users-table lookup failed: {e}")
        return None


def resolve_login_for_link(target_table_id, row_id, tenant_id):
    """Assignee link entry -> panel login (email), or None.

    Resolves ONLY when the link field's target table IS the tenant's auth users
    table: the row id is the key (rename-safe by construction). Every other
    target table resolves to None — no directory walk, no name guessing (T149)."""
    if not target_table_id:
        return None
    utid = _users_table_id(tenant_id)
    if not utid or int(target_table_id) != utid:
        return None
    try:
        return _auth_login_map(tenant_id).get(int(row_id))
    except Exception:
        return None


def _primary_name(table_id):
    """Display name of a table's primary field (used for the notification title).
    Cached 300s; None on failure."""
    c = _PRIMARY_CACHE.get(table_id)
    if c is not None:
        return c
    val = None
    try:
        conn = pg_connect(connect_timeout=3)
        try:
            with conn, conn.cursor() as cur:
                _pid, val = _primary_field(cur, int(table_id))   # T1347
        finally:
            conn.close()
    except Exception as e:
        print(f"[NOTIFY] primary lookup failed: {e}")
        return val                    # T2448: a failed lookup is not remembered
    return _PRIMARY_CACHE.put(table_id, val) if val is not None else val


def _may_read(login, tenant_id, table_id, row_id, key):
    """(may see the record's name, may see the field `key`) for the person assigned:
    the same gate as a mention, then the field rules. Unknown = no (T2719)."""
    try:
        from .permissions import blocked_cols_for_request
        from .router_comments import _mention_principal, _require_comment_row
        from .tenant_users import get_tenant_user
        pu = get_tenant_user(login, tenant_id)
        if not pu:
            return False, False
        who = _mention_principal(pu, tenant_id, login)
        _require_comment_row(who, int(table_id), int(row_id))
        blocked = set(blocked_cols_for_request(who, int(table_id)))
        if not blocked:
            return True, True
        conn = pg_connect(connect_timeout=3)
        try:
            with conn, conn.cursor() as cur:
                pid, _name = _primary_field(cur, int(table_id))
                cur.execute("SELECT id FROM database_field WHERE table_id=%s AND name=%s AND trashed=false",
                            (int(table_id), key))
                hit = cur.fetchone()
        finally:
            conn.close()
        return f"field_{pid}" not in blocked, bool(hit) and f"field_{hit[0]}" not in blocked
    except Exception as exc:                  # noqa: BLE001 -- unknown = say nothing of the record
        print(f"[NOTIFY] access check failed {tenant_id}/{table_id}/{row_id}: {type(exc).__name__}")
        return False, False


def _link_entries(value):
    """List of (id, display_value) for a Baserow user_field_names link value
    ([{'id':N,'value':...}, ...]); [] for anything that is not a link array."""
    out = []
    if isinstance(value, list):
        for it in value:
            if isinstance(it, dict) and it.get("id") is not None:
                try:
                    out.append((int(it["id"]), it.get("value")))
                except Exception:
                    pass
    return out


def notify_assignment_changes(table_id, row_id, old_row, new_row, current):
    """Fire an 'assigned' notification for each user NEWLY added to a link field
    on this row that points at the tenant's auth users table. Fail-open: never
    raises.

    Generic by design — no hardcoded field/table ids. A link addition only turns
    into a notification when the link field targets the auth users table (T149:
    row id = login key); links to any other table resolve to nobody and are
    silently ignored. Requires a real `old_row` to diff against — if the
    pre-PATCH fetch failed (old_row empty), we skip rather than notify everyone
    currently on the field."""
    try:
        if not isinstance(new_row, dict) or not isinstance(old_row, dict) or not old_row:
            return
        tenant_id = current.get("tenant_id")
        actor = ((current.get("session") or {}).get("login")) or None

        label = None
        label_done = False
        targets = None                                # lazy: only if a link changed
        for key, new_val in new_row.items():
            new_entries = _link_entries(new_val)
            if not new_entries:
                continue
            # The old snapshot now comes from the PG grid-shape read, which
            # strips fields the caller's role/widget may not see. A link field
            # ABSENT from old (None) means "no knowledge", not "was empty" --
            # diffing against it would mark every current assignee as newly
            # added and spam notifications. An empty link field is present as
            # [] in the grid shape, so this guard only skips stripped fields.
            old_val = old_row.get(key)
            if old_val is None:
                continue
            old_ids = {i for i, _ in _link_entries(old_val)}
            added = [(i, nm) for i, nm in new_entries if i not in old_ids]
            if not added:
                continue
            if targets is None:
                targets = _link_target_tables(table_id)
            tgt_tid = targets.get(key)                # the link field's target table
            for _aid, _name in added:
                login = resolve_login_for_link(tgt_tid, _aid, tenant_id)
                if not login:
                    continue
                if not label_done:                       # resolve title lazily
                    pn = _primary_name(table_id)
                    lab = new_row.get(pn) if pn else None
                    label = lab if isinstance(lab, str) else None
                    label_done = True
                named, shown = _may_read(login, tenant_id, table_id, row_id, key)
                title = f"You were assigned: {label}" if label and named else "You were assigned to a record"
                notify(login, "assigned", title, body=f'Field "{key}"' if shown else "",
                       link_table_id=int(table_id), link_row_id=int(row_id),
                       tenant_id=tenant_id, actor=actor)
    except Exception as e:
        print(f"[NOTIFY] assignment producer failed: {e}")
