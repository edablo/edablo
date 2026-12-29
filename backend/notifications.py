# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/notifications.py
# Custom in-app notifications -> panel.notifications (postgres_baserow).
#
# Baserow OSS has NO native notifications (premium feature, 0 licenses in this
# instance), so the whole notification layer is ours. This module owns the store
# + the notify() helper. Producers (what triggers a notification) and the surface
# (the Topbar bell / SSE channel) live elsewhere and are added in later slices.
#
# Recipient model: a notification is addressed to a panel LOGIN (which, in the
# per-tenant identity model, is the user's email) -- never to a raw Baserow user
# id. The GET endpoints in router_notifications.py filter by the caller's
# session.login + tenant_id, so recipient + tenant_id are the isolation boundary.
#
# Fail-open: a notify() error must NEVER block the operation that triggered it.
# Same contract as audit.log_change -- a logging side-effect cannot break a user's
# write. Every DB error is swallowed and printed.
#
# Delivery fan-out of ONE notify() call (S3/S5/S6):
#   1. the row in panel.notifications          -- the truth; the bell reads it
#   2. a nudge on the recipient's SSE channel  -- notif_stream.push (S3)
#   3. optionally a mail via the shared n8n sender, if the recipient's prefs
#      allow that kind -- notif_email (S6), always on a background thread
# Steps 2 and 3 are best-effort: neither can fail the insert, and the insert
# cannot fail the caller's write.

from .pg import pg_connect
from . import notif_stream
from . import notif_email

_ENSURED = False

# Multi-statement DDL (sent as a single simple query -- no params). Mirrors the
# snapshot_manager ensure pattern (CREATE SCHEMA/TABLE IF NOT EXISTS) so the
# store self-heals in both DEV and LIVE without an out-of-band migration.
_DDL = """
CREATE SCHEMA IF NOT EXISTS panel;
CREATE TABLE IF NOT EXISTS panel.notifications (
    id            bigserial PRIMARY KEY,
    tenant_id     text,
    recipient     text        NOT NULL,           -- panel login (= email); never a Baserow user id
    kind          text        NOT NULL,           -- 'assigned' | 'mention' | 'due' | 'overdue' | ...
    title         text        NOT NULL,
    body          text,
    link_table_id integer,                         -- deep-link target (record)
    link_row_id   integer,
    actor         text,                            -- login of whoever triggered it (may be NULL)
    source        text        NOT NULL DEFAULT 'panel',
    created_at    timestamptz NOT NULL DEFAULT now(),
    read_at       timestamptz
);
CREATE INDEX IF NOT EXISTS notifications_recipient_idx
    ON panel.notifications (tenant_id, recipient, read_at);
"""


def ensure_notifications_table():
    """Idempotent schema/table create (mirrors snapshot_manager:41-43). Cheap to
    call on every notify()/request -- guarded by a module flag after the first
    success. Fail-open: never raises."""
    global _ENSURED
    if _ENSURED:
        return
    try:
        conn = pg_connect(connect_timeout=3)
        try:
            with conn, conn.cursor() as cur:
                cur.execute(_DDL)
            _ENSURED = True
        finally:
            conn.close()
    except Exception as e:
        print(f"[NOTIFY] ensure failed: {e}")


def notify(recipient, kind, title, body=None, link_table_id=None,
           link_row_id=None, tenant_id=None, actor=None, source="panel"):
    """Insert one notification row for a recipient (a panel login). Returns the
    new id, or None when skipped/failed.

    Skipped (returns None, no row) when:
      - recipient is empty, or
      - actor == recipient (skip-self: never notify someone about their own action).

    Fail-open: any DB error is swallowed and printed -- callers must be able to
    fire-and-forget without their main write being affected (same as
    audit.log_change)."""
    rec = (recipient or "").strip().lower()
    if not rec:
        return None
    act = ((actor or "").strip().lower()) or None
    if act and act == rec:
        return None
    try:
        ensure_notifications_table()
        conn = pg_connect(connect_timeout=3)
        try:
            with conn, conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO panel.notifications "
                    "(tenant_id, recipient, kind, title, body, link_table_id, link_row_id, actor, source) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                    (
                        ((tenant_id or "").strip().lower()) or None,
                        rec, kind, title, body,
                        int(link_table_id) if link_table_id is not None else None,
                        int(link_row_id) if link_row_id is not None else None,
                        act, source,
                    ),
                )
                new_id = cur.fetchone()[0]
        finally:
            conn.close()
    except Exception as e:
        print(f"[NOTIFY] insert failed: {e}")
        return None

    _deliver(new_id, rec, kind, title, body, tenant_id, act)
    return new_id


def _deliver(notif_id, recipient, kind, title, body, tenant_id, actor=None):
    """Best-effort side channels for a row that is ALREADY stored: the live bell
    nudge (S3) and the mail copy (S6). Never raises -- the row is the truth, and
    a user who misses the nudge still sees the notification on their next GET."""
    try:
        notif_stream.push(tenant_id, recipient, {"id": notif_id, "kind": kind})
    except Exception as e:
        print(f"[NOTIFY] stream push failed: {e}")
    try:
        if notif_email.wants_email(tenant_id, recipient, kind):
            notif_email.send_mail_async(recipient, title, body=body, tenant_id=tenant_id, actor=actor)
    except Exception as e:
        print(f"[NOTIFY] mail dispatch failed: {e}")


def notify_role(role, kind, title, tenant_id, body=None, link_table_id=None,
                link_row_id=None, actor=None, source="panel"):
    """T49 S5 -- fan out ONE notification to every ACTIVE user of a tenant who
    holds `role`, as one row per user (the store has no role recipients: a
    notification is always addressed to a person, so "read" stays per-person).

    Membership is SET OVERLAP, not a ladder. The original T49 sketch assumed a
    privilege hierarchy (technik < biuro < ... < owner) and planned to expand a
    role "upwards". T65 replaced roles with OPAQUE POOL SLOTS that carry no rank
    (the cosmetic rank helper that said so was deleted as dead in T1482, and
    enforcement everywhere else is set-overlap), so notify_role('role3')
    addresses EXACTLY the users tagged role3 -- an owner is not implicitly
    included. Address several roles by calling this once per role; the
    skip-self + per-recipient dedupe in notify() keeps the actor from
    notifying themselves.

    Returns the list of new notification ids (possibly empty). Fail-open."""
    out = []
    try:
        from .tenant_users import list_tenant_users
        want = (role or "").strip().lower()
        if not want:
            return out
        for u in (list_tenant_users(tenant_id) or []):
            if not u.get("active"):
                continue
            roles = {str(r).strip().lower() for r in (u.get("roles") or [])}
            if u.get("role"):
                roles.add(str(u["role"]).strip().lower())
            if want not in roles:
                continue
            nid = notify(u.get("email"), kind, title, body=body,
                         link_table_id=link_table_id, link_row_id=link_row_id,
                         tenant_id=tenant_id, actor=actor, source=source)
            if nid:
                out.append(nid)
    except Exception as e:
        print(f"[NOTIFY] role fan-out failed: {e}")
    return out
