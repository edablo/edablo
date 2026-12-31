# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/notif_email.py
# T49 S6 -- the e-mail channel for in-app notifications: per-user prefs + the
# decision "does this notification also get mailed", nothing else.
#
# NO SENDER LIVES HERE. The platform has exactly ONE outbound mail producer:
# backend/mailer.py (T35) -> the n8n workflow "EDABLO send email" (webhook ->
# render -> external SMTP). This module calls mailer.send_email() and stays out of
# webhook URLs, host allowlists and secrets entirely -- adding a second sender
# (SMTP or webhook) is explicitly out of bounds (INSTRUKCJA: "NIE dodawaj
# drugiego sendera").
#
# The mailer import is LAZY and guarded on purpose: mail is a best-effort side
# channel, so even a broken/absent sender must never take the app down or fail
# the write that produced the notification.
#
# Prefs (the maintainer's call: per-user, not global): panel.notif_prefs, one row per
# (tenant_id, login).
#   * NO ROW = e-mail ON for every kind -- the channel is live the moment this
#     ships, without anybody having to opt in. A user who does not want mail
#     switches it off in the bell panel (which writes the row).
#   * email_enabled = false -> nothing is mailed to that user.
#   * muted_kinds   -> per-kind opt-out while the rest keep flowing.
# In-app notifications are NEVER affected by prefs: the bell always shows
# everything. Prefs gate the MAIL COPY only.
#
# Delivery is fire-and-forget on a daemon thread: notify() runs inline inside a
# PATCH handler, and a webhook round-trip (hundreds of ms, sometimes a timeout)
# must never be added to a user's write latency.

import threading
import time

from .pg import pg_connect

# T2437 p2 (Gemini audit parts 22 + 28): a notification mail goes ONLY to an
# active user of the tenant it belongs to. Every producer (mentions, assignees,
# due-date rules, role fan-out) passes through wants_email(), so this is the one
# place that keeps our sending domain from mailing an arbitrary address. The
# member list is cached briefly per tenant; a failed read sends nothing.
_MEMBERS_TTL = 60.0
_MEMBERS: dict = {}            # tenant -> (fetched_at, frozenset of active logins)
_MEMBERS_LOCK = threading.Lock()
# Per (tenant, recipient) mail cap per hour, in this process. The busiest
# recipient on LIVE got 15 notifications in one hour (2026-12-17), so 60 only
# bites a flood; the bell keeps every notification either way.
_RATE_PER_HOUR = 60
_SENT: dict = {}               # (tenant, login) -> [timestamps]
_SENT_LOCK = threading.Lock()


def _active_members(tenant_id):
    tid = (tenant_id or "").strip().lower()
    if not tid:
        return frozenset()
    now = time.time()
    with _MEMBERS_LOCK:
        hit = _MEMBERS.get(tid)
    if hit and now - hit[0] < _MEMBERS_TTL:
        return hit[1]
    from .tenant_users import list_tenant_users
    users = list_tenant_users(tid) or []
    # T2713: an invited person who has never signed in gets the invitation, not our notices.
    members = frozenset((u.get("email") or "").strip().lower()
                        for u in users if u.get("active") and u.get("email") and not u.get("neverSignedIn"))
    if members:                # [] is also what a failed read looks like: do not cache it
        with _MEMBERS_LOCK:
            if len(_MEMBERS) > 2000:
                _MEMBERS.clear()
            _MEMBERS[tid] = (now, members)
    return members


def is_member(tenant_id, login):
    """Active user of this tenant who has signed in? False when it cannot be confirmed."""
    rec = (login or "").strip().lower()
    return bool(rec) and rec in _active_members(tenant_id)


_SENDER_PER_HOUR = 200       # T2719: what one person's actions can send
_WORKSPACE_PER_HOUR = 1000   # T2719: and one workspace altogether


def _take_rate(tenant_id, login, actor=None):
    """True and counted, or False: the recipient, the person who caused the mail and the
    workspace each have their own hourly cap. A mail that is refused counts nowhere."""
    tid = (tenant_id or "").strip().lower()
    who = (actor or "").strip().lower()
    caps = [((tid, (login or "").strip().lower()), _RATE_PER_HOUR), (("workspace", tid), _WORKSPACE_PER_HOUR)]
    if "@" in who:   # a person; the panel's own jobs have no address
        caps.append((("sender", tid, who), _SENDER_PER_HOUR))
    now = time.time()
    with _SENT_LOCK:
        if len(_SENT) > 5000:
            for k in [k for k, v in _SENT.items() if not v or now - v[-1] > 3600]:
                _SENT.pop(k, None)
        hits = [[t for t in _SENT.get(k, []) if now - t < 3600] for k, _ in caps]
        allowed = all(len(h) < cap for h, (_, cap) in zip(hits, caps))
        for h, (key, _) in zip(hits, caps):
            if allowed:
                h.append(now)
            _SENT[key] = h
        return allowed


_ENSURED = False

_DDL = """
CREATE SCHEMA IF NOT EXISTS panel;
CREATE TABLE IF NOT EXISTS panel.notif_prefs (
    tenant_id     text NOT NULL DEFAULT '',
    login         text NOT NULL,
    email_enabled boolean     NOT NULL DEFAULT true,
    muted_kinds   text[]      NOT NULL DEFAULT '{}',
    updated_at    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, login)
);
"""


def ensure_prefs_table():
    """Idempotent ensure (snapshot_manager pattern). Never raises."""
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
        print(f"[NOTIFY-MAIL] ensure failed: {e}")


def get_prefs(tenant_id, login):
    """-> {'email_enabled': bool, 'muted_kinds': [str]} for one user.
    No row = the default (mail on, nothing muted)."""
    tid = ((tenant_id or "").strip().lower())
    rec = (login or "").strip().lower()
    out = {"email_enabled": True, "muted_kinds": []}
    if not rec:
        return out
    try:
        ensure_prefs_table()
        conn = pg_connect(connect_timeout=3)
        try:
            with conn, conn.cursor() as cur:
                cur.execute(
                    "SELECT email_enabled, muted_kinds FROM panel.notif_prefs "
                    "WHERE tenant_id = %s AND login = %s", (tid, rec))
                r = cur.fetchone()
                if r:
                    out = {"email_enabled": bool(r[0]),
                           "muted_kinds": [str(k) for k in (r[1] or [])]}
        finally:
            conn.close()
    except Exception as e:
        print(f"[NOTIFY-MAIL] prefs read failed: {e}")
    return out


def set_prefs(tenant_id, login, email_enabled=None, muted_kinds=None):
    """Upsert one user's prefs; only the given fields change. Returns the
    resulting prefs so the caller echoes back the stored truth."""
    tid = ((tenant_id or "").strip().lower())
    rec = (login or "").strip().lower()
    if not rec:
        return get_prefs(tenant_id, login)
    cur_prefs = get_prefs(tid, rec)
    enabled = cur_prefs["email_enabled"] if email_enabled is None else bool(email_enabled)
    muted = cur_prefs["muted_kinds"] if muted_kinds is None else \
        sorted({str(k).strip().lower() for k in muted_kinds if str(k).strip()})
    try:
        ensure_prefs_table()
        conn = pg_connect(connect_timeout=3)
        try:
            with conn, conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO panel.notif_prefs (tenant_id, login, email_enabled, muted_kinds, updated_at) "
                    "VALUES (%s, %s, %s, %s, now()) "
                    "ON CONFLICT (tenant_id, login) DO UPDATE "
                    "   SET email_enabled = EXCLUDED.email_enabled, "
                    "       muted_kinds   = EXCLUDED.muted_kinds, "
                    "       updated_at    = now()",
                    (tid, rec, enabled, list(muted)))
        finally:
            conn.close()
    except Exception as e:
        print(f"[NOTIFY-MAIL] prefs write failed: {e}")
    return {"email_enabled": enabled, "muted_kinds": list(muted)}


def wants_email(tenant_id, login, kind):
    """Should THIS notification also be mailed to THIS user? (default: yes, for
    an active user of the tenant who has signed in -- never for anybody else, T2437, T2713)."""
    if not is_member(tenant_id, login):
        print(f"[NOTIFY-MAIL] not a user of tenant {tenant_id!r}, or never signed in: mail dropped", flush=True)
        return False
    p = get_prefs(tenant_id, login)
    if not p["email_enabled"]:
        return False
    return (kind or "").strip().lower() not in set(p["muted_kinds"])


def _panel_link(tenant_id):
    """The tenant's panel URL (registry subdomain + root domain, via mailer) --
    deliberately NOT a /r/<table>/<row> deep link: that path only resolves as a
    SUFFIX of a page route (RecordHostStack is mounted per page), so a cold
    root-level record URL would not open anything today. The bell carries the
    deep-link; the mail carries the pointer to the bell."""
    try:
        from .mailer import panel_base_url
        base = panel_base_url(tenant_id)
        return (base + "/panel") if base else ""
    except Exception:
        return ""


def _send(recipient, subject, text):
    try:
        from .mailer import send_email          # the ONE sender (T35)
        send_email(recipient, subject, text=text)
    except Exception as e:
        print(f"[NOTIFY-MAIL] send failed: {e}")


def send_mail_async(recipient, title, body=None, tenant_id=None, actor=None):
    """Fire-and-forget mail copy of one notification -- a webhook round-trip must
    never sit inside a user's PATCH. Never raises."""
    from . import public_demo
    if public_demo.mail_blocked(tenant_id):   # T2386: the public demo sends no mail
        return
    if not _take_rate(tenant_id, recipient, actor):  # T2437, T2719: a flood is capped
        print(f"[NOTIFY-MAIL] hourly cap reached in {tenant_id!r}: mail dropped",
              flush=True)
        return
    text = (body + "\n\n") if body else ""
    link = _panel_link(tenant_id)
    text += f"Open the panel: {link}" if link else "Open the panel to see it."
    try:
        threading.Thread(target=_send, args=(recipient, title, text),
                         daemon=True, name="notif-mail").start()
    except Exception as e:
        print(f"[NOTIFY-MAIL] thread start failed: {e}")
