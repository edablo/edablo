# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2436 -- keys, the list of copies, the files, and starting a job.

panel.copy_keys   one public key per company. The private key is made in the customer's
                  browser and never reaches us. A new key counts only after the browser
                  has opened a sample with the key FILE the person saved: a copy nobody
                  can open is worse than no copy.
panel.copies      one row per copy: queued -> running -> ready | failed; `expired` is a
                  ready copy whose file was removed to make room.

The files live OUTSIDE edablo-data: that folder is mirrored off the machine every hour
and packed every night, and one copy can be 10 GB.

The work runs in a process of its own (copy_job.py): minutes of compression and
encryption must not share the interpreter with the people using the panel.
"""
from __future__ import annotations

import base64
import datetime
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading

from . import copy_mail
from .age_crypt import AgeError, AgeWriter, check_recipient
from .copy_package import CopyError
from .observability.swallow import swallow
from .pg import pg_connect

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEEP_FULL = 1                   # copies with attachments kept per company
KEEP_DAYS = 7
STALE_MIN = 5                   # no heartbeat for this long = the process is gone
PENDING_MIN = 30                # how long a new key waits for its proof
SPARE_BYTES = 5 * 1024 ** 3     # never fill the disk below this
_NAME = re.compile(r"[0-9]+-[0-9a-f]{32}\.age")

_READY = set()
_READY_LOCK = threading.Lock()


def _conn():
    return pg_connect(_apply_snapshot=False, connect_timeout=10)


def ensure_once(name, ddl):
    """T2513: run `ddl(cur)` once per process. On a connection of its own, committed
    before the flag goes up: inside the caller's transaction a later rollback would take
    the table away and leave the flag. (The flag was never raised at all, so every call of
    every company queued on one lock.) Same shape as snapshot_manager._ensure_registry."""
    if name in _READY:
        return
    with _READY_LOCK:
        if name in _READY:
            return
        conn = _conn()
        try:
            with conn, conn.cursor() as cur:
                cur.execute("SELECT pg_advisory_xact_lock(hashtext('edablo.copies.ddl'))")
                ddl(cur)
        finally:
            conn.close()
        _READY.add(name)


def ensure_tables(cur=None):
    """`cur` is accepted for the call sites and not used (see ensure_once)."""
    ensure_once("copies", _ddl)


def _ddl(cur):
    cur.execute("CREATE SCHEMA IF NOT EXISTS panel")
    cur.execute("""CREATE TABLE IF NOT EXISTS panel.copy_keys (
        tenant_id text PRIMARY KEY, recipient text, confirmed_at timestamptz, confirmed_by text,
        pending text, pending_sha text, pending_by text, pending_at timestamptz)""")
    cur.execute("""CREATE TABLE IF NOT EXISTS panel.copies (
        id bigserial PRIMARY KEY, tenant_id text NOT NULL, status text NOT NULL DEFAULT 'queued',
        stage text NOT NULL DEFAULT '', done integer NOT NULL DEFAULT 0, total integer NOT NULL DEFAULT 0,
        snapshot_id bigint, own_snapshot boolean NOT NULL DEFAULT true, with_files boolean NOT NULL DEFAULT true,
        recipient text NOT NULL, data_root text, file_name text, size_bytes bigint, sha256 text, summary jsonb,
        error text, created_by text NOT NULL DEFAULT '', created_at timestamptz NOT NULL DEFAULT now(),
        heartbeat_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz,
        downloaded_at timestamptz, downloaded_by text)""")
    cur.execute("ALTER TABLE panel.copies ADD COLUMN IF NOT EXISTS attachments jsonb")    # stage 2
    cur.execute("CREATE INDEX IF NOT EXISTS copies_tenant_idx ON panel.copies (tenant_id, id DESC)")


def served_tenants():
    """None = every company; a set = only these. The beta process shares the database with
    LIVE and runs code that is not released yet: background work there is for the test companies."""
    if os.environ.get("PANEL_ENV", "live") != "dev":
        return None
    return {t.strip() for t in os.environ.get("COPY_TEST_TENANTS", "sandbox").split(",") if t.strip()}


def copies_dir():
    """EDABLO_COPIES_DIR, else next to the state folder of a self-hosted installation
    (/data/copies), else the home of the account the panel runs as."""
    d = (os.environ.get("EDABLO_COPIES_DIR") or "").strip()
    if not d:
        state = (os.environ.get("EDABLO_STATE_DIR") or "").strip().rstrip("/")
        d = os.path.join(os.path.dirname(state) if state else os.path.expanduser("~"), "copies")
    os.makedirs(d, mode=0o700, exist_ok=True)
    return d


def check_space(need):
    free = shutil.disk_usage(copies_dir()).free
    if free < need + SPARE_BYTES:
        raise CopyError("There is not enough free space on the server for this copy (%d MB needed, %d MB free)."
                        % ((need + SPARE_BYTES) >> 20, free >> 20))


# ── the key ──────────────────────────────────────────────────────────────────

def key_info(tenant_id):
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            ensure_tables(cur)
            cur.execute("SELECT recipient, confirmed_at, confirmed_by FROM panel.copy_keys "
                        "WHERE tenant_id = %s AND recipient IS NOT NULL", (tenant_id,))
            r = cur.fetchone()
    finally:
        conn.close()
    return {"recipient": r[0], "confirmed_at": r[1].isoformat(), "confirmed_by": r[2]} if r else None


def begin_key(tenant_id, recipient, login):
    """Store the key as waiting; -> a sample only its private key can open (base64)."""
    try:
        recipient = check_recipient(recipient)
    except AgeError as e:
        raise ValueError("This is not a valid key") from e
    answer, buf = secrets.token_hex(16), io.BytesIO()
    w = AgeWriter(buf, recipient)
    w.write(answer.encode())
    w.close()
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            ensure_tables(cur)
            cur.execute(
                "INSERT INTO panel.copy_keys (tenant_id, pending, pending_sha, pending_by, pending_at) "
                "VALUES (%s,%s,%s,%s,now()) ON CONFLICT (tenant_id) DO UPDATE SET pending = EXCLUDED.pending, "
                "pending_sha = EXCLUDED.pending_sha, pending_by = EXCLUDED.pending_by, pending_at = now()",
                (tenant_id, recipient, hashlib.sha256(answer.encode()).hexdigest(), login))
    finally:
        conn.close()
    return base64.b64encode(buf.getvalue()).decode()


def confirm_key(tenant_id, answer, login):
    """True when the sample was opened by the person who started; the key is then in use.
    One try: a wrong answer throws the waiting key away."""
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            ensure_tables(cur)
            cur.execute("SELECT pending, pending_sha, pending_by, pending_at > now() - interval '%d minutes' "
                        "FROM panel.copy_keys WHERE tenant_id = %%s FOR UPDATE" % PENDING_MIN, (tenant_id,))
            r = cur.fetchone()
            if not r or not r[0]:
                return False
            good = (bool(r[3]) and r[2] == login and hmac.compare_digest(
                r[1], hashlib.sha256((answer or "").encode()).hexdigest()))
            if good:
                cur.execute("UPDATE panel.copy_keys SET recipient = pending, confirmed_at = now(), "
                            "confirmed_by = %s WHERE tenant_id = %s", (login, tenant_id))
            cur.execute("UPDATE panel.copy_keys SET pending = NULL, pending_sha = NULL, pending_by = NULL, "
                        "pending_at = NULL WHERE tenant_id = %s", (tenant_id,))
            return good
    finally:
        conn.close()


# ── the list ─────────────────────────────────────────────────────────────────

_COLS = ("id", "status", "stage", "done", "total", "snapshot_id", "own_snapshot", "with_files", "recipient",
         "size_bytes", "sha256", "summary", "error", "created_by", "created_at", "finished_at",
         "downloaded_at", "downloaded_by")


def _row(r):
    d = dict(zip(_COLS, r))
    for k in ("created_at", "finished_at", "downloaded_at"):
        d[k] = d[k].isoformat() if d[k] else None
    return d


def list_copies(tenant_id, limit=20):
    fail_dead()
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            ensure_tables(cur)
            cur.execute(f"SELECT {', '.join(_COLS)} FROM panel.copies WHERE tenant_id = %s "
                        "ORDER BY id DESC LIMIT %s", (tenant_id, limit))
            return [_row(r) for r in cur.fetchall()]
    finally:
        conn.close()


def fail_dead(only=None):
    """A restart of the panel ends the job with it; say so instead of a bar that never moves.
    `only`: a set of companies (served_tenants). On a connection of its own, committed before
    the mail: inside a caller that rolls back, the same copy would be reported twice."""
    why = "The server was restarted while the copy was being made. Start it again."
    ensure_tables()
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            cur.execute("UPDATE panel.copies SET status = 'failed', finished_at = now(), error = %s "
                        "WHERE status IN ('queued', 'running') AND heartbeat_at < now() - make_interval(mins => %s) "
                        "AND (%s::text[] IS NULL OR tenant_id = ANY(%s::text[])) "
                        "RETURNING tenant_id, created_by, with_files",
                        (why, STALE_MIN, *(2 * [None if only is None else sorted(only)])))   # noqa: collation -- ids
            dead = [(t, who) for t, who, by_hand in cur.fetchall() if by_hand]
    finally:
        conn.close()
    for tenant, who in dead:      # not in the way of the request that found it
        threading.Thread(target=copy_mail.tell, args=(tenant, who), kwargs={"error": why}).start()


class CopyBusy(ValueError):
    """A copy of this company is already being made."""


def start(tenant_id, login, data_root, snapshot_id=None, with_files=True, once_since=None):
    """Register a copy and start its process. Raises CopyBusy, or ValueError with a
    reason a person can read. `once_since` (the daily copy): nothing when one was already
    made since then -- asked again under the lock, two processes may both find it due."""
    fail_dead()
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            ensure_tables(cur)
            cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("edablo.copy." + tenant_id,))
            cur.execute("SELECT recipient FROM panel.copy_keys WHERE tenant_id = %s AND recipient IS NOT NULL",
                        (tenant_id,))
            key = cur.fetchone()
            if not key:
                raise ValueError("Create the key first: without it nobody could open the copy")
            cur.execute("SELECT 1 FROM panel.copies WHERE tenant_id = %s AND status IN ('queued', 'running')",
                        (tenant_id,))
            if cur.fetchone():
                raise CopyBusy("A copy is already being made")
            if once_since is not None:
                cur.execute("SELECT 1 FROM panel.copies WHERE tenant_id = %s AND NOT with_files "
                            "AND created_at >= %s AND status <> 'failed'", (tenant_id, once_since))
                if cur.fetchone():
                    raise CopyBusy("Today's copy is already made")
            if snapshot_id is not None:
                cur.execute("SELECT 1 FROM panel.snapshots WHERE id = %s AND tenant_id = %s "
                            "AND kind = 'snapshot' AND status = 'ready'", (snapshot_id, tenant_id))
                if not cur.fetchone():
                    raise ValueError("This snapshot does not exist")
            cur.execute("INSERT INTO panel.copies (tenant_id, snapshot_id, own_snapshot, with_files, recipient, "
                        f"data_root, created_by) VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING {', '.join(_COLS)}",
                        (tenant_id, snapshot_id, snapshot_id is None, with_files, key[0], data_root, login))
            row = _row(cur.fetchone())
    finally:
        conn.close()
    _spawn(row["id"])
    return row


def _spawn(copy_id):
    p = subprocess.Popen([sys.executable, "-m", "backend.copy_job", str(int(copy_id))], cwd=ROOT,
                         stdin=subprocess.DEVNULL)

    def wait():
        code = p.wait()
        if code:      # the job writes its own failures; this is a killed or crashed process
            finish(copy_id, error="The copy stopped unexpectedly (code %d). Start it again." % code)
    threading.Thread(target=wait, daemon=True, name="copy-%s" % copy_id).start()


def update(copy_id, **cols):
    """Set columns of a copy that is still being made; every call is a heartbeat too."""
    sets = "".join(f", {k} = %s" for k in cols)
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            cur.execute("UPDATE panel.copies SET heartbeat_at = now()" + sets +
                        " WHERE id = %s AND status IN ('queued', 'running')", (*cols.values(), copy_id))
            return cur.rowcount == 1
    finally:
        conn.close()


def finish(copy_id, *, error=None, file_name=None, size=None, sha=None, summary=None):
    """-> did this call end the copy? Whoever does also tells the person who asked for it,
    so there is one mail, not one per caller."""
    now = datetime.datetime.now(datetime.timezone.utc)     # KEEP_DAYS counts from here
    if error is not None:
        ended = update(copy_id, status="failed", error=error[:500], finished_at=now)
    else:
        ended = update(copy_id, status="ready", file_name=file_name, size_bytes=size, sha256=sha,
                       summary=json.dumps(summary), stage="", finished_at=now)
    if ended:
        _tell(copy_id, error[:500] if error is not None else None, summary, size)
    return ended


def _tell(copy_id, error, summary, size):
    try:
        conn = _conn()
        try:
            with conn, conn.cursor() as cur:
                cur.execute("SELECT tenant_id, created_by, with_files FROM panel.copies WHERE id = %s", (copy_id,))
                r = cur.fetchone()
        finally:
            conn.close()
    except Exception as e:  # noqa: BLE001 -- the copy is made; it must not fail over its mail
        swallow("copy_store.tell", copy_id=copy_id, reason=type(e).__name__)
        return
    if r and r[2]:                # by hand; the daily copy sends nothing
        copy_mail.tell(r[0], r[1], error=error, summary=summary, size=size)


def job_row(copy_id):
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            cur.execute("SELECT tenant_id, snapshot_id, own_snapshot, with_files, recipient, data_root "
                        "FROM panel.copies WHERE id = %s AND status = 'queued'", (copy_id,))
            return cur.fetchone()
    finally:
        conn.close()


def new_file_name(copy_id):
    return "%d-%s.age" % (copy_id, secrets.token_hex(16))


def file_of(tenant_id, copy_id):
    """(path on disk, created_at, sha256) of a ready copy of this company, or None."""
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            ensure_tables(cur)
            cur.execute("SELECT file_name, created_at, sha256 FROM panel.copies "
                        "WHERE id = %s AND tenant_id = %s AND status = 'ready'", (copy_id, tenant_id))
            r = cur.fetchone()
    finally:
        conn.close()
    if not r or not _NAME.fullmatch(r[0] or ""):
        return None
    path = os.path.join(copies_dir(), r[0])
    return (path, r[1], r[2]) if os.path.isfile(path) else None


def mark_downloaded(copy_id, login):
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            cur.execute("UPDATE panel.copies SET downloaded_at = now(), downloaded_by = %s WHERE id = %s",
                        (login, copy_id))
    finally:
        conn.close()


def downloaded_by(copy_id):
    """Who downloaded this copy last, or None."""
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            cur.execute("SELECT downloaded_by FROM panel.copies WHERE id = %s", (copy_id,))
            r = cur.fetchone()
            return r[0] if r else None
    finally:
        conn.close()


def delete(tenant_id, copy_id):
    """Remove one copy, file first. False = no such copy; CopyBusy while it is being made."""
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            ensure_tables(cur)
            cur.execute("SELECT status, file_name FROM panel.copies WHERE id = %s AND tenant_id = %s FOR UPDATE",
                        (copy_id, tenant_id))
            r = cur.fetchone()
            if not r:
                return False
            if r[0] in ("queued", "running"):
                raise CopyBusy("This copy is still being made")
            _remove(r[1])
            cur.execute("DELETE FROM panel.copies WHERE id = %s", (copy_id,))
            return True
    finally:
        conn.close()


def _remove(name):
    if name and _NAME.fullmatch(name):
        try:
            os.remove(os.path.join(copies_dir(), name))
        except FileNotFoundError:
            pass


def sweep():
    """Files past their time, files nobody owns, and the snapshots of jobs that died.
    Called at the start and the end of every job and by the scheduler."""
    from . import snapshot_manager as sm
    fail_dead()
    names = os.listdir(copies_dir())     # BEFORE the query: a copy started in between is not a leftover
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            ensure_tables(cur)
            cur.execute(
                "UPDATE panel.copies c SET status = 'expired' FROM (SELECT id, with_files, "
                "coalesce(finished_at, heartbeat_at) AS finished_at, "      # rows from before T2563 have no end
                "row_number() OVER (PARTITION BY tenant_id, with_files ORDER BY id DESC) AS n "
                "FROM panel.copies WHERE status = 'ready') r WHERE r.id = c.id AND "
                "((r.with_files AND r.n > %s) OR r.finished_at < now() - make_interval(days => %s))",
                (KEEP_FULL, KEEP_DAYS))
            # file_name is written when the copy is ready, so a name on disk that no
            # ready or running copy claims is a leftover. The id in it says whose.
            cur.execute("SELECT id FROM panel.copies WHERE status IN ('queued', 'running', 'ready')")
            alive = {r[0] for r in cur.fetchall()}
            cur.execute("SELECT s.id, s.tenant_id FROM panel.snapshots s WHERE s.kind = 'copy' "
                        "AND NOT EXISTS (SELECT 1 FROM panel.copies c WHERE c.snapshot_id = s.id "
                        "AND c.status IN ('queued', 'running')) AND s.created_at < now() - interval '1 hour'")
            orphans = cur.fetchall()
    finally:
        conn.close()
    for name in names:
        if _NAME.fullmatch(name) and int(name.split("-")[0]) not in alive:
            _remove(name)
    for snap_id, tenant in orphans:
        try:
            sm.delete_snapshot(tenant, snap_id)
        except Exception as e:  # noqa: BLE001 -- the next sweep tries again
            swallow("copy_store.sweep.snapshot", snapshot_id=snap_id, reason=type(e).__name__)
