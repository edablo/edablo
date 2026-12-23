# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2436 stage 2 -- "every day": the copy that makes itself and is fetched by a program.

At the hour the owner chose the server makes a SMALL copy (no attachments inside). The
program on the owner's computer takes it, and then only the attachments it does not have
yet: one by one, each encrypted on the way out with the same key. So the customer always
has everything, and 10 GB do not travel every night.

The program signs in with a token of the scope `backup` (personal_tokens): the routes
below and nothing else. What it can fetch is ciphertext only the owner's key opens.

Scheduling runs in the process that runs the automatic snapshots (LIVE). The beta process
serves only COPY_TEST_TENANTS, so a change here can be proved there first.
"""
from __future__ import annotations

import asyncio
import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import copy_store as store
from .observability.swallow import swallow

ALERT_DAYS = 3
TICK_S = 120
_TRIES = 3                          # a copy that keeps failing is not retried all night
_RETRY_S = 1800
_SERVER_TZ = ZoneInfo("Europe/Warsaw")
_QUIET = (datetime.time(2, 0), datetime.time(4, 45))     # the server's own backups


def _ensure(cur):
    store.ensure_tables(cur)
    store.ensure_once("copy_schedule", _ddl)


def _ddl(cur):
    cur.execute("""CREATE TABLE IF NOT EXISTS panel.copy_schedule (
        tenant_id text PRIMARY KEY, enabled boolean NOT NULL DEFAULT false, hour integer NOT NULL DEFAULT 20,
        tz text NOT NULL DEFAULT 'Europe/Warsaw', enabled_at timestamptz NOT NULL DEFAULT now(),
        alerted_at timestamptz, updated_by text NOT NULL DEFAULT '', updated_at timestamptz NOT NULL DEFAULT now())""")


def _zone(name):
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError) as e:
        raise ValueError("Unknown time zone") from e


def settings(tenant_id):
    conn = store._conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            cur.execute("SELECT enabled, hour, tz FROM panel.copy_schedule WHERE tenant_id = %s", (tenant_id,))
            r = cur.fetchone()
    finally:
        conn.close()
    return {"enabled": bool(r and r[0]), "hour": r[1] if r else 20, "tz": r[2] if r else "Europe/Warsaw"}


def save(tenant_id, enabled, hour, tz, login):
    if not 0 <= hour <= 23:
        raise ValueError("The hour must be between 0 and 23")
    _zone(tz)
    if enabled and not store.key_info(tenant_id):
        raise ValueError("Create the key first: without it nobody could open the copy")
    conn = store._conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            # Turning it on starts the three days of the reminder anew; a new hour does not.
            cur.execute(
                "INSERT INTO panel.copy_schedule AS s (tenant_id, enabled, hour, tz, updated_by) VALUES (%s,%s,%s,%s,%s) "
                "ON CONFLICT (tenant_id) DO UPDATE SET hour = EXCLUDED.hour, tz = EXCLUDED.tz, "
                "enabled_at = CASE WHEN EXCLUDED.enabled AND NOT s.enabled THEN now() ELSE s.enabled_at END, "
                "enabled = EXCLUDED.enabled, updated_by = EXCLUDED.updated_by, updated_at = now()",
                (tenant_id, enabled, hour, tz, login))
    finally:
        conn.close()
    return settings(tenant_id)


def due_since(now, hour, tz):
    """The last moment `hour` struck in `tz`, at or before `now` (both aware)."""
    local = now.astimezone(_zone(tz))
    at = local.replace(hour=hour, minute=0, second=0, microsecond=0)
    return at if at <= local else (at - datetime.timedelta(days=1)).replace(hour=hour)


def quiet(now):
    return _QUIET[0] <= now.astimezone(_SERVER_TZ).time() < _QUIET[1]


def _wanted(cur, tenant_id, since, now):
    """Is today's copy still to be made?"""
    cur.execute("SELECT status, created_at FROM panel.copies WHERE tenant_id = %s AND NOT with_files "
                "AND created_at >= %s ORDER BY id", (tenant_id, since))
    rows = cur.fetchall()
    if any(s != "failed" for s, _ in rows) or len(rows) >= _TRIES:
        return False
    return not rows or (now - rows[-1][1]).total_seconds() >= _RETRY_S


def sweep(now=None, mine=None):
    """One pass: start the copies that are due, remind the owners nobody downloads for.
    A company that fails does not stop the next one. -> (started, reminded)."""
    from .tenant_manager import get_tenant
    from .tenant_paths import tenant_data_root
    now = now or datetime.datetime.now(datetime.timezone.utc)
    started, reminded = [], []
    conn = store._conn()
    try:
        conn.autocommit = True
        with conn.cursor() as cur:
            _ensure(cur)
            cur.execute("SELECT tenant_id, hour, tz FROM panel.copy_schedule WHERE enabled ORDER BY tenant_id")
            for tenant, hour, tz in cur.fetchall():
                if mine is not None and tenant not in mine:
                    continue
                if not (get_tenant(tenant) or {}).get("active"):
                    continue
                try:
                    since = due_since(now, hour, tz)
                    if not quiet(now) and _wanted(cur, tenant, since, now):
                        store.start(tenant, "schedule", tenant_data_root(tenant), with_files=False, once_since=since)
                        started.append(tenant)
                    if _remind(cur, tenant, now):
                        reminded.append(tenant)
                except store.CopyBusy:
                    continue                      # the next pass finds it due again
                except Exception as e:  # noqa: BLE001 -- one company must not stop the others
                    swallow("copy_daily.sweep", tenant=tenant, reason=type(e).__name__)
    finally:
        conn.close()
    return started, reminded


def _remind(cur, tenant_id, now):
    """One mail when a ready copy waits and nobody downloaded for ALERT_DAYS."""
    cur.execute(
        "UPDATE panel.copy_schedule s SET alerted_at = %(now)s FROM (SELECT max(downloaded_at) AS last, "
        "count(*) FILTER (WHERE status = 'ready') AS ready FROM panel.copies WHERE tenant_id = %(t)s) c "
        "WHERE s.tenant_id = %(t)s AND c.ready > 0 "
        "AND greatest(s.enabled_at, c.last) < %(now)s - make_interval(days => %(days)s) "
        "AND (s.alerted_at IS NULL OR s.alerted_at < greatest(s.enabled_at, c.last)) RETURNING 1",
        {"t": tenant_id, "now": now, "days": ALERT_DAYS})
    if not cur.fetchone():
        return False
    from .alert_recipients import active_owner_emails
    from .mailer import send_email
    from .public_demo import mail_blocked
    if not mail_blocked(tenant_id):
        for address in active_owner_emails(tenant_id):
            send_email(address, "edablo: nobody has downloaded your copy for %d days" % ALERT_DAYS,
                       text="edablo makes a copy of your company's data every day, but for %d days no computer has "
                            "downloaded it.\n\nCheck that the computer with the edablo copy program is on and that "
                            "somebody is signed in to Windows. You can also download a copy by hand in "
                            "Workspace > My copy." % ALERT_DAYS)
    return True


async def loop():
    """Every TICK_S, in both processes: LIVE for everybody, beta for its test companies."""
    while True:
        await asyncio.sleep(TICK_S)
        try:
            await asyncio.to_thread(store.fail_dead, store.served_tenants())   # T2563: and its mail
            await asyncio.to_thread(sweep, None, store.served_tenants())
            from .copy_import_job import sweep as sweep_uploads
            await asyncio.to_thread(sweep_uploads)
        except Exception as e:  # noqa: BLE001 -- a broken pass must not end the loop
            swallow("copy_daily.loop", reason=type(e).__name__)


# ── what the program fetches ─────────────────────────────────────────────────

def newest(tenant_id):
    """The newest daily copy, or None."""
    for c in store.list_copies(tenant_id, limit=50):
        if c["status"] == "ready" and not c["with_files"]:
            return c
    return None


def attachment_names(tenant_id, copy_id):
    """{name: size} of the attachments a ready copy of THIS company refers to, or None."""
    conn = store._conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            cur.execute("SELECT attachments FROM panel.copies WHERE id = %s AND tenant_id = %s AND status = 'ready'",
                        (copy_id, tenant_id))
            r = cur.fetchone()
    finally:
        conn.close()
    return None if r is None else (r[0] or {})


def belongs(tenant_id, copy_id, name):
    """Is `name` an attachment of that copy? The file store is shared by every company on
    the server, so this is the check that keeps them apart."""
    conn = store._conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            cur.execute("SELECT recipient FROM panel.copies WHERE id = %s AND tenant_id = %s AND status = 'ready' "
                        "AND attachments ? %s", (copy_id, tenant_id, name))
            r = cur.fetchone()
    finally:
        conn.close()
    return r[0] if r else None
