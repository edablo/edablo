# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1974: who has an EDABLO tab open right now.

The Users list used to call a login "online" when it held any non-expired
session -- 30 days with remember-me -- so a laptop left signed in last week
read as present, and logging out on one device changed nothing while another
device still held a session. The maintainer's definition (2026-10-21): online = an open
tab NOW.

Every open tab holds GET /api/sse/global, so that stream is the signal. While
it lives, touch() upserts the login's last_seen at most once per TOUCH_EVERY
seconds per process; online_logins() returns logins seen within ONLINE_WINDOW.
The row lives in Postgres, not in process memory, because LIVE (:8082) and beta
(:8083) are two processes and a tenant's users are split between them -- an
in-memory set would show each owner only the half on their own channel.
"""
import time

from .pg import pg_connect, PgError
from .observability.swallow import swallow

TOUCH_EVERY = 60        # s between writes for one login (the stream pings every 25 s)
ONLINE_WINDOW = 150     # s -- two missed touches plus slack before a tab counts as gone

_DDL = """
CREATE SCHEMA IF NOT EXISTS panel;
CREATE TABLE IF NOT EXISTS panel.user_presence (
    tenant_id  text        NOT NULL,
    login      text        NOT NULL,
    last_seen  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, login)
);
"""

_ENSURED = False
_last_touch: dict = {}   # (tenant_id, login) -> epoch of this process's last write


def _ensure_table(cur):
    global _ENSURED
    if not _ENSURED:
        cur.execute(_DDL)
        _ENSURED = True


def touch(tenant_id, login, force=False):
    """Record that `login` has a tab open on `tenant_id`. Throttled per process;
    `force` writes regardless (the stream's first chunk). Never raises -- a
    presence write must not cut the event stream it rides on."""
    login = (login or "").strip().lower()
    if not tenant_id or not login:
        return
    key = (tenant_id, login)
    now = time.time()
    if not force and now - _last_touch.get(key, 0) < TOUCH_EVERY:
        return
    _last_touch[key] = now
    try:
        conn = pg_connect(connect_timeout=5)
        try:
            with conn, conn.cursor() as cur:
                _ensure_table(cur)
                cur.execute(
                    "INSERT INTO panel.user_presence (tenant_id, login, last_seen) VALUES (%s, %s, now()) "
                    "ON CONFLICT (tenant_id, login) DO UPDATE SET last_seen = now()",
                    (tenant_id, login))
        finally:
            conn.close()
    except PgError:
        swallow("presence.touch", tenant=tenant_id)


def online_logins(tenant_id) -> set:
    """Lowercased logins of `tenant_id` with an open tab (seen within ONLINE_WINDOW).
    Empty set when the store is unreachable: the list then shows nobody online,
    which is a degraded answer, never a wrong 'present'."""
    try:
        conn = pg_connect(connect_timeout=5)
        try:
            with conn, conn.cursor() as cur:
                _ensure_table(cur)
                cur.execute(
                    "SELECT login FROM panel.user_presence WHERE tenant_id = %s "
                    "AND last_seen > now() - make_interval(secs => %s)",
                    (tenant_id, ONLINE_WINDOW))
                return {r[0] for r in cur.fetchall()}
        finally:
            conn.close()
    except PgError:
        swallow("presence.online_logins", tenant=tenant_id)
        return set()
