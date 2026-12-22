# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/write_jobs.py
# T1116 S1: durable job rows for batch writes.
#
# Why a PG table and not an in-memory task: T1104 measured batch writes at 10-20s,
# so throughput is NOT the problem -- no broker, no priority queue, no fair-share
# scheduler is warranted. What IS warranted is surviving a process restart. During
# the T1104 measurement itself a parallel session deployed twice and killed the
# in-flight request both times; an in-memory job would have stranded the grid in
# permanent disagreement with the database. Durability through deploy is the whole
# reason this table exists.
#
# Follows the panel.recovery_jobs conventions (recovery_manager.py): lazy
# CREATE TABLE IF NOT EXISTS at every entry point rather than a migration step,
# bigserial id, tenant_id/status/error/created_by. What recovery_jobs lacks and
# this adds: a progress counter and recovery after a restart.
import os
import json
import socket
import threading
import time

from .pg import pg_connect

# A job is claimed by exactly one worker, identified by this string. The channel is
# in it deliberately: DEV (:8083) and LIVE (:8082) share the panel schema, so a
# naive "mark every running job interrupted at startup" sweep in DEV would declare
# LIVE's in-flight jobs dead. Never sweep on pid alone -- see sweep_stale.
WORKER_ID = "{}:{}:{}".format(
    "beta" if os.environ.get("PANEL_ENV") == "dev" else "live",
    socket.gethostname(), os.getpid())

# A running job writes a heartbeat this often; a job whose heartbeat is older than
# STALE_AFTER_S is treated as abandoned by a dead process. Staleness, not pid
# liveness, is the signal: it is correct across processes, across channels, and
# across a restart that recycles pids.
HEARTBEAT_EVERY_S = 5
STALE_AFTER_S = 60

# Retention. Without this the table grows forever: every batch write leaves a row,
# and a result can carry up to _JOB_RESULT_IDS ids.
#
# Two stages, because the row and its payload stop being useful at different
# times. The ids exist so undo can restore exactly what left -- but undo lives in
# the browser session's undoStore and dies with the tab, and T1102's trash-restore
# ownership window is 24h. So after SHRINK_AFTER_DAYS the ids are dead weight
# while the row itself is still worth having as history; after PURGE_AFTER_DAYS
# the row goes too.
SHRINK_AFTER_DAYS = 2
PURGE_AFTER_DAYS = 30
_PURGE_EVERY_S = 3600      # at most once an hour per process
_last_purge = 0.0
_purge_lock = threading.Lock()

TERMINAL = ("done", "error", "cancelled", "interrupted")


def _conn():
    # Dedicated connection, not the request pool: a worker holds it across a job
    # that can run tens of seconds and must not starve request handlers.
    return pg_connect(_apply_snapshot=False, connect_timeout=10)


def _ensure(cur):
    cur.execute("CREATE SCHEMA IF NOT EXISTS panel")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS panel.write_jobs (
            id           bigserial   PRIMARY KEY,
            tenant_id    text        NOT NULL,
            kind         text        NOT NULL,
            table_id     bigint,
            status       text        NOT NULL DEFAULT 'queued',
            done         integer     NOT NULL DEFAULT 0,
            total        integer     NOT NULL DEFAULT 0,
            payload      jsonb       NOT NULL DEFAULT '{}'::jsonb,
            result       jsonb       NOT NULL DEFAULT '{}'::jsonb,
            error        text,
            created_by   text        NOT NULL DEFAULT '',
            worker_id    text        NOT NULL DEFAULT '',
            created_at   timestamptz NOT NULL DEFAULT now(),
            started_at   timestamptz,
            finished_at  timestamptz,
            heartbeat_at timestamptz
        )
    """)
    # S3: added after S1 shipped, so an idempotent ALTER upgrades installs whose
    # table was created by the earlier version -- same pattern recovery_manager
    # uses for its registry. NULL means "this failure has not been shown yet".
    cur.execute("ALTER TABLE panel.write_jobs "
                "ADD COLUMN IF NOT EXISTS acknowledged_at timestamptz")
    # S5: undo pressed while the job is still running asks it to stop. A REQUEST,
    # not a state: the worker may be mid-chunk, and a chunk already handed to
    # Baserow cannot be recalled. It stops at the next chunk boundary and reports
    # what it managed to delete.
    cur.execute("ALTER TABLE panel.write_jobs "
                "ADD COLUMN IF NOT EXISTS cancel_requested_at timestamptz")
    # Progress polling and the stale sweep are the only hot reads.
    cur.execute("""CREATE INDEX IF NOT EXISTS write_jobs_live_idx
                   ON panel.write_jobs (status, heartbeat_at)
                   WHERE status IN ('queued','running')""")
    cur.execute("""CREATE INDEX IF NOT EXISTS write_jobs_tenant_idx
                   ON panel.write_jobs (tenant_id, created_at DESC)""")


def create_job(tenant_id, kind, table_id, total, payload, created_by):
    """Insert a queued job and return its id.

    `created_by` MUST be the human who asked for the write, never the worker.
    T1102's scoped /api/trash/restore decides "your own deletion" from the audit
    actor, so a job that laundered the actor into a service identity would leave
    every non-owner unable to undo their own bulk delete (noted in T1103).
    """
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            cur.execute(
                "INSERT INTO panel.write_jobs "
                "(tenant_id, kind, table_id, total, payload, created_by, status, heartbeat_at) "
                "VALUES (%s,%s,%s,%s,%s::jsonb,%s,'queued', now()) RETURNING id",
                (str(tenant_id), kind, table_id, int(total or 0),
                 json.dumps(payload or {}), created_by or ""))
            return cur.fetchone()[0]
    finally:
        conn.close()


def claim(job_id):
    """Move queued -> running for THIS worker. False when someone else got there
    first, which is how a re-queued job survives two processes racing to resume it."""
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            cur.execute(
                "UPDATE panel.write_jobs SET status='running', worker_id=%s, "
                "started_at=COALESCE(started_at, now()), heartbeat_at=now() "
                "WHERE id=%s AND status='queued' RETURNING id",
                (WORKER_ID, job_id))
            return cur.fetchone() is not None
    finally:
        conn.close()


def progress(job_id, done, heartbeat_only=False):
    """Record progress AND heartbeat. Called once per settled chunk, so this row is
    the single source of truth for the pill -- a client that refreshes, or a second
    tab, reads the same numbers instead of a count it kept in its own memory."""
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            if heartbeat_only:
                cur.execute("UPDATE panel.write_jobs SET heartbeat_at=now() "
                            "WHERE id=%s AND status='running'", (job_id,))
            else:
                cur.execute("UPDATE panel.write_jobs SET done=%s, heartbeat_at=now() "
                            "WHERE id=%s AND status='running'", (int(done), job_id))
    finally:
        conn.close()


def finish(job_id, status="done", result=None, error=None):
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE panel.write_jobs SET status=%s, result=%s::jsonb, error=%s, "
                "finished_at=now(), heartbeat_at=now() WHERE id=%s",
                (status, json.dumps(result or {}), error, job_id))
    finally:
        conn.close()


def get_job(job_id, tenant_id=None):
    """Read one job. tenant_id, when given, scopes it -- a job id is a bare integer
    and must not become readable across tenants by guessing."""
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            q = ("SELECT id, tenant_id, kind, table_id, status, done, total, "
                 "result, error, created_by, created_at, finished_at "
                 "FROM panel.write_jobs WHERE id=%s")
            args = [job_id]
            if tenant_id is not None:
                q += " AND tenant_id=%s"
                args.append(str(tenant_id))
            cur.execute(q, args)
            r = cur.fetchone()
            if not r:
                return None
            return {
                "job_id": r[0], "tenant_id": r[1], "kind": r[2], "table_id": r[3],
                "status": r[4], "done": r[5], "total": r[6], "result": r[7],
                "error": r[8], "created_by": r[9],
                "created_at": r[10].isoformat() if r[10] else None,
                "finished_at": r[11].isoformat() if r[11] else None,
            }
    finally:
        conn.close()


def list_for_actor(tenant_id, actor, failure_window_min=1440, limit=50):
    """Jobs this user needs to know about RIGHT NOW: everything still running,
    plus anything that ended badly recently and has not been acknowledged.

    The second half is the whole point of the no-silent-failure guarantee. A pill
    lives in a browser tab, and tabs get closed, suspended and disconnected -- so
    the tab cannot be the only channel through which a failure reaches the user.
    The job row outlives the tab, and this query is how the truth gets collected
    on the next page load, in a second tab, or a day later.

    Scoped to tenant AND actor: a job id is a bare integer, and one user's failed
    delete is not another user's business.
    """
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            cur.execute(
                "SELECT id, kind, table_id, status, done, total, result, error, "
                "       created_at, finished_at, acknowledged_at "
                "FROM panel.write_jobs "
                "WHERE tenant_id=%s AND created_by=%s AND ( "
                "   status IN ('queued','running') "
                "   OR (status IN ('error','interrupted') AND acknowledged_at IS NULL "
                "       AND finished_at > now() - make_interval(mins => %s)) ) "
                "ORDER BY created_at DESC LIMIT %s",
                (str(tenant_id), actor or "", int(failure_window_min), int(limit)))
            return [{
                "job_id": r[0], "kind": r[1], "table_id": r[2], "status": r[3],
                "done": r[4], "total": r[5], "result": r[6], "error": r[7],
                "created_at": r[8].isoformat() if r[8] else None,
                "finished_at": r[9].isoformat() if r[9] else None,
                "acknowledged": r[10] is not None,
            } for r in cur.fetchall()]
    finally:
        conn.close()


# T1116 S7: the backstop channel. A toast is a moment and a pill is a tab; when
# both are gone the only remaining question a user can ask is "what did I just
# run, and did it work?". That question has never had an answer in the panel --
# the job rows were written for the pill and read by nothing else.
_RECENT_MAX = 100


def list_recent(tenant_id, actor, limit=50, days=7):
    """Everything this user ran lately, ended or not, newest first.

    Scoped to tenant AND actor for the same reason list_for_actor is: a job id
    is a bare integer and one person's bulk delete is not another's business.
    Deliberately NOT filtered by status or by acknowledgement -- this is the
    place you go when the toast is long gone, so a job that succeeded quietly
    belongs here just as much as one that failed loudly. `result` rides along
    because the counts (ok_count / created_ids) are what makes a row readable
    as "did it work", and the client already knows how to read that shape.
    """
    lim = max(1, min(int(limit or 50), _RECENT_MAX))
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            cur.execute(
                "SELECT id, kind, table_id, status, done, total, result, error, "
                "       created_at, finished_at, acknowledged_at "
                "FROM panel.write_jobs "
                "WHERE tenant_id=%s AND created_by=%s "
                "  AND created_at > now() - make_interval(days => %s) "
                "ORDER BY created_at DESC LIMIT %s",
                (str(tenant_id), actor or "", int(days), lim))
            return [{
                "job_id": r[0], "kind": r[1], "table_id": r[2], "status": r[3],
                "done": r[4], "total": r[5], "result": r[6], "error": r[7],
                "created_at": r[8].isoformat() if r[8] else None,
                "finished_at": r[9].isoformat() if r[9] else None,
                "acknowledged": r[10] is not None,
            } for r in cur.fetchall()]
    finally:
        conn.close()

def acknowledge(job_ids, tenant_id, actor):
    """Mark failures as seen so they are reported once rather than nagging on
    every page load. Scoped to the owner: acknowledging is a statement about your
    own work, and must not let one user silence another's alert."""
    if not job_ids:
        return 0
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            cur.execute(
                "UPDATE panel.write_jobs SET acknowledged_at=now() "
                "WHERE id = ANY(%s) AND tenant_id=%s AND created_by=%s "
                "  AND acknowledged_at IS NULL",
                ([int(i) for i in job_ids], str(tenant_id), actor or ""))
            return cur.rowcount
    finally:
        conn.close()


def request_cancel(job_id, tenant_id=None, actor=None):
    """Ask a running job to stop at its next chunk boundary.

    Returns True if the job was still stoppable. A job already finished cannot be
    cancelled, and saying so matters: the caller (undo) must then restore
    everything the job deleted rather than assume it stopped early.

    Deliberately does NOT set status='cancelled' here. The worker owns the
    terminal state, and two writers racing for it is how a job ends up marked
    cancelled while its last chunk is still being deleted.
    """
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            q = ("UPDATE panel.write_jobs SET cancel_requested_at=now() "
                 "WHERE id=%s AND status IN ('queued','running')")
            args = [job_id]
            if tenant_id is not None:
                q += " AND tenant_id=%s"; args.append(str(tenant_id))
            if actor is not None:
                q += " AND created_by=%s"; args.append(actor)
            cur.execute(q + " RETURNING id", args)
            return cur.fetchone() is not None
    finally:
        conn.close()


def is_cancel_requested(job_id):
    """Checked by the worker BETWEEN chunks -- never mid-chunk, because a batch
    already sent to Baserow will complete whatever we decide here."""
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            cur.execute("SELECT cancel_requested_at IS NOT NULL "
                        "FROM panel.write_jobs WHERE id=%s", (job_id,))
            r = cur.fetchone()
            return bool(r and r[0])
    finally:
        conn.close()


def beat(job_id):
    """Keep a job's heartbeat fresh in EITHER queued or running state.

    Queued matters as much as running once jobs queue behind one another (S8): a
    job waiting its turn behind a 40-second delete is alive and must not look
    abandoned to the staleness sweep just because it has not started yet.
    """
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            cur.execute("UPDATE panel.write_jobs SET heartbeat_at=now() "
                        "WHERE id=%s AND status IN ('queued','running')", (job_id,))
    finally:
        conn.close()


def earlier_active(job_id, tenant_id, table_id):
    """Jobs on the SAME table that were created before this one and have not
    finished. Empty means it is this job's turn.

    Ordering is by id, which is the submission order -- the thing a synchronous
    request used to guarantee for free and a 202 gives away. heavy_write_slot
    does not restore it: it admits up to HEAVY_PER_TENANT=2 concurrent heavy
    writes and makes no promise about which waiter goes first, so without this
    a paste and a delete fired a second apart could reach Baserow in either
    order and the surviving data would depend on luck.
    """
    if table_id is None:
        return []
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            cur.execute(
                "SELECT id FROM panel.write_jobs "
                "WHERE tenant_id=%s AND table_id=%s AND id < %s "
                "  AND status IN ('queued','running') ORDER BY id",
                (str(tenant_id), int(table_id), int(job_id)))
            return [r[0] for r in cur.fetchall()]
    finally:
        conn.close()


def wait_for_turn(job_id, tenant_id, table_id, timeout=600, poll=0.5):
    """Block until every earlier job on this table is finished.

    Calls sweep_stale() each pass, which is what stops a dead predecessor from
    blocking the queue forever: a job whose worker died stops heartbeating, gets
    marked interrupted, and releases everyone behind it. Returns True if it is
    this job's turn, False if it gave up waiting -- the caller must then decide,
    not assume.
    """
    deadline = time.monotonic() + timeout
    while True:
        sweep_stale()
        if not earlier_active(job_id, tenant_id, table_id):
            return True
        if time.monotonic() > deadline:
            return False
        beat(job_id)
        time.sleep(poll)


def purge_old(force=False):
    """Shrink then drop old job rows. Returns (shrunk, purged).

    Rate-limited to once an hour per process because its callers are hot paths
    (every /api/jobs/active poll). Only TERMINAL rows are touched -- a running or
    queued job is live state, never history, no matter how old its heartbeat
    looks.

    Unacknowledged failures are exempt from the purge until they have been seen:
    dropping a failure nobody ever read would be exactly the silent loss this
    whole design exists to prevent. They still get SHRUNK, since the reason for
    the failure lives in `error`, not in the id list.
    """
    global _last_purge
    now = time.monotonic()
    with _purge_lock:
        if not force and (now - _last_purge) < _PURGE_EVERY_S:
            return (0, 0)
        _last_purge = now
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            # Stage 1: strip the bulky id lists, keep the row and its counts.
            cur.execute(
                "UPDATE panel.write_jobs "
                "SET payload = payload - 'ids' - 'row_ids', "
                "    result  = (result - 'deleted_ids') || '{\"ids_pruned\": true}'::jsonb "
                "WHERE status NOT IN ('queued','running') "
                "  AND finished_at < now() - make_interval(days => %s) "
                "  AND (result ? 'deleted_ids' OR payload ? 'ids' OR payload ? 'row_ids') ",
                (SHRINK_AFTER_DAYS,))
            shrunk = cur.rowcount
            # Stage 2: drop the row entirely.
            cur.execute(
                "DELETE FROM panel.write_jobs "
                "WHERE status NOT IN ('queued','running') "
                "  AND finished_at < now() - make_interval(days => %s) "
                "  AND (status = 'done' OR status = 'cancelled' OR acknowledged_at IS NOT NULL)",
                (PURGE_AFTER_DAYS,))
            purged = cur.rowcount
            return (shrunk, purged)
    finally:
        conn.close()


def sweep_stale():
    """Mark jobs whose worker stopped heartbeating as 'interrupted'.

    Deliberately NOT "every running job at startup": DEV and LIVE share this
    schema, so that version of the sweep would kill the other channel's in-flight
    work every time one of them deploys -- and deploys mid-write are routine here,
    which is the very reason this table exists. Heartbeat age is channel-agnostic
    and survives pid reuse.

    Returns the ids it interrupted so the caller can decide whether to re-queue.
    'interrupted' is a REPORTABLE state, not a silent one: the user was told the
    write was accepted, so if it died halfway they have to be able to learn that.
    """
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            cur.execute(
                "UPDATE panel.write_jobs SET status='interrupted', finished_at=now(), "
                "error=COALESCE(error, 'worker stopped responding') "
                "WHERE status IN ('queued','running') "
                "  AND heartbeat_at IS NOT NULL "
                "  AND heartbeat_at < now() - make_interval(secs => %s) "
                "RETURNING id",
                (STALE_AFTER_S,))
            return [r[0] for r in cur.fetchall()]
    finally:
        conn.close()


class Heartbeat:
    """Keeps a running job's heartbeat fresh while the worker sits inside a long
    Baserow call. Without it a single 40-55s chunk (T1104 measured chunks that long
    on a wide table) would look abandoned to the sweep and be interrupted while it
    was in fact working perfectly."""

    def __init__(self, job_id, every=HEARTBEAT_EVERY_S):
        self.job_id, self.every = job_id, every
        self._stop = threading.Event()
        self._t = None

    def _run(self):
        while not self._stop.wait(self.every):
            try:
                progress(self.job_id, None, heartbeat_only=True)
            # T1125: reporting each miss would log once a beat for as long as the
            # DB is unwell, drowning the failure that actually ends the job. A
            # heartbeat that never recovers surfaces as the sweep marking the job
            # abandoned, which is loud and correct.
            # silent-ok: the next beat IS the recovery, and it comes in HEARTBEAT_EVERY_S
            except Exception:
                pass  # a missed beat is survivable; a dead heartbeat thread is not

    def __enter__(self):
        self._t = threading.Thread(target=self._run, daemon=True,
                                   name="write-job-hb-%s" % self.job_id)
        self._t.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        if self._t:
            self._t.join(timeout=2)
        return False
