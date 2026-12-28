# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/recovery_common.py  (T71 / T1179 S7)
# The handful of primitives every half of the recovery feature needs: the pool
# connection, the tenant-id guard, the actor stamp, the job/restore registry
# bootstrap and the sandbox-ownership check.
#
# WHY THIS MODULE EXISTS AT ALL. Splitting recovery_manager (1598 lines) leaves
# two big halves -- PITR/job lifecycle and sandbox-write/restore -- and BOTH call
# _conn (16x), _ensure_registry (11x), _owned_schema (5x) and _actor (3x). Without
# a shared floor each half would import the hub while the hub imports it back,
# which is an import cycle: Python resolves it sometimes, depending on which
# module is loaded first, and fails at import time when it does not.
import os
import re
from contextlib import contextmanager


from .observability.swallow import swallowed
from .pg import pg_connect

_BACKUP_BASE = "/mnt/backup-disk/backups"

_SCRIPT = os.path.join(os.path.dirname(__file__), "scripts", "recovery_open.sh")

_ROW_LIMIT = 500

# T2659: the one sentence for a copy that was closed, is still opening, or never was.
COPY_GONE = "This copy is closed or not ready. Open the recovery point again."

def _conn():
    """Direct connection that never inherits a snapshot search_path (admin/DDL)."""
    return pg_connect(_apply_snapshot=False, connect_timeout=10)

class RestoreBusy(ValueError):
    """Another restore or Undo of the same company is running (T2417)."""


_RESTORE_LOCK_NS = 33   # pg_advisory_lock(int,int) namespace; (31,24) is open_point's


@contextmanager
def restore_lock(tenant_id):
    """T2417: ONE restore or Undo per company at a time. A session-level advisory
    lock on a dedicated connection (pg_connect without a snapshot bypasses the
    pool, so close() really ends the session and a crashed worker cannot keep
    it). Two restores interleaving -- or an Undo racing the restore it undoes --
    would each take a pre-restore snapshot of a half-changed company, and
    neither Undo could then put it back. The loser gets a readable 409."""
    conn = _conn()
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_try_advisory_lock(%s, hashtext(%s))",
                        (_RESTORE_LOCK_NS, tenant_id or ""))
            if not cur.fetchone()[0]:
                raise RestoreBusy("Another restore or Undo is running for this company. "
                                  "Try again when it has finished.")
        try:
            yield
        finally:
            with conn.cursor() as cur:
                cur.execute("SELECT pg_advisory_unlock(%s, hashtext(%s))",
                            (_RESTORE_LOCK_NS, tenant_id or ""))
    finally:
        conn.close()


def _safe_tenant(t):
    return (re.sub(r"[^a-z0-9]", "", (t or "").lower())[:24]) or "t"

def _actor(current):
    try:
        u = (current or {}).get("user") or {}
        return (u.get("username") or u.get("email") or u.get("name")
                or ((current or {}).get("session") or {}).get("login") or "")
    except (AttributeError, TypeError) as exc:
        # T1340: narrowed to what a non-dict `current` actually raises, and reported:
        # '' means the recovery audit row records NOBODY as the actor, which is the one
        # field that makes a restore traceable afterwards.
        return swallowed('recovery_common.actor_unknown', "", error=type(exc).__name__)

def _ensure_registry(cur):
    cur.execute("CREATE SCHEMA IF NOT EXISTS panel")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS panel.recovery_jobs (
            id           bigserial PRIMARY KEY,
            tenant_id    text        NOT NULL,
            snap_schema  text        NOT NULL,
            source       text        NOT NULL DEFAULT 'nightly',
            point_id     text        NOT NULL DEFAULT '',
            point_label  text        NOT NULL DEFAULT '',
            status       text        NOT NULL DEFAULT 'running',
            error        text,
            created_at   timestamptz NOT NULL DEFAULT now(),
            ready_at     timestamptz,
            created_by   text        NOT NULL DEFAULT ''
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS panel.recovery_restores (
            id           bigserial PRIMARY KEY,
            tenant_id    text        NOT NULL,
            snap_schema  text        NOT NULL,
            table_id     integer     NOT NULL,
            undo_schema  text        NOT NULL DEFAULT '',
            inserted_ids bigint[]    NOT NULL DEFAULT '{}',
            updated_ids  bigint[]    NOT NULL DEFAULT '{}',
            row_count    integer     NOT NULL DEFAULT 0,
            created_at   timestamptz NOT NULL DEFAULT now(),
            created_by   text        NOT NULL DEFAULT '',
            undone       boolean     NOT NULL DEFAULT false,
            undone_at    timestamptz
        )
    """)
    # T71-S2: table-mode restores also DELETE live rows created after the
    # backup; undo must re-insert them. Idempotent ALTERs upgrade installs
    # whose registry was created under S1.
    cur.execute("ALTER TABLE panel.recovery_restores "
                "ADD COLUMN IF NOT EXISTS deleted_ids bigint[] NOT NULL DEFAULT '{}'")
    cur.execute("ALTER TABLE panel.recovery_restores "
                "ADD COLUMN IF NOT EXISTS mode text NOT NULL DEFAULT 'rows'")
    # T1069-S3: mode='schema+rows' also moves FIELDS, so undo needs to know
    # which ones and what was done to each. One row per field action, in the
    # order applied; undo walks it backwards.
    cur.execute("ALTER TABLE panel.recovery_restores "
                "ADD COLUMN IF NOT EXISTS schema_actions jsonb NOT NULL DEFAULT '[]'::jsonb")
    # T2634: the trash entries a restore removed, for its Undo (recovery_trash.state).
    cur.execute("ALTER TABLE panel.recovery_restores ADD COLUMN IF NOT EXISTS trash_state jsonb")
    # T2459: what an Undo that stopped halfway already did (undo_progress).
    cur.execute("ALTER TABLE panel.recovery_restores ADD COLUMN IF NOT EXISTS undo_state jsonb")
    # T1072-S2: a point-in-time restore runs for minutes to hours, so a job that
    # only says 'running' is not a status, it is a shrug. The helper reports
    # which STEP it is on (phase) and stamps phase_at every time it does - which
    # doubles as the heartbeat that tells a dead job from a slow one.
    cur.execute("ALTER TABLE panel.recovery_jobs "
                "ADD COLUMN IF NOT EXISTS phase text NOT NULL DEFAULT ''")
    cur.execute("ALTER TABLE panel.recovery_jobs "
                "ADD COLUMN IF NOT EXISTS phase_at timestamptz")
    # T1072-S3: the throwaway cluster's data dir, chosen by the BACKEND (not by
    # the helper's pid) so a leftover copy can be found and deleted later even
    # if the helper never got to its own teardown.
    cur.execute("ALTER TABLE panel.recovery_jobs "
                "ADD COLUMN IF NOT EXISTS work_dir text NOT NULL DEFAULT ''")
    # T2642: what the worker of a self-hosted installation needs to open the night (the
    # company's base ids, the table to leave out). On our servers the helper gets the same
    # as arguments; the column is filled there too and read by nobody.
    cur.execute("ALTER TABLE panel.recovery_jobs ADD COLUMN IF NOT EXISTS args jsonb")

# --------------------------------------------------------------------------- #
# Browsing the sandbox (table picker + row preview for cherry-pick)
# --------------------------------------------------------------------------- #
def _owned_schema(cur, tenant_id, snap_schema):
    if not snap_schema or not re.match(r"^snap_[a-z0-9_]+$", snap_schema):
        return False
    cur.execute(
        "SELECT 1 FROM panel.recovery_jobs "
        "WHERE tenant_id=%s AND snap_schema=%s AND status='ready' LIMIT 1",
        (tenant_id, snap_schema),
    )
    return cur.fetchone() is not None

def _safe_val(v):
    if v is None or isinstance(v, (str, int, float, bool)):
        return v
    return str(v)

# --------------------------------------------------------------------------- #
# After a restore writes rows (T2435)
# --------------------------------------------------------------------------- #
def _sync_id_sequence(cur, table):
    """Move public.TABLE's id sequence past the highest id now in the table.

    A restore inserts rows WITH their ids -- the point's ids, or ids a sandbox
    handed out above the live max (add_sandbox_row). The sequence never saw
    them, so the next ordinary row create drew an id that was already taken:
    IntegrityError 500 on every create until the sequence crept past them.
    Never moves a sequence BACKWARDS (an id once handed out must not come back).
    Returns the new value, or None when nothing moved."""
    from psycopg2 import sql
    cur.execute("SELECT pg_get_serial_sequence(%s, 'id')", ("public.%s" % _quote(table),))
    row = cur.fetchone()
    seq = row[0] if row else None
    if not seq:
        return None
    cur.execute(sql.SQL("SELECT COALESCE(MAX(id), 0) FROM public.{}").format(
        sql.Identifier(table)))
    top = int(cur.fetchone()[0] or 0)
    cur.execute("SELECT last_value, is_called FROM " + seq)   # seq is regclass text from PG itself
    last, called = cur.fetchone()
    used = int(last) if called else int(last) - 1
    if top <= used:
        return None
    cur.execute("SELECT setval(%s, %s, true)", (seq, top))
    return top


def _quote(table):
    """`pg_get_serial_sequence` takes a TEXT that it parses as an identifier, so a
    table name is passed quoted (Baserow's are database_table_<n>, but the
    quoting is what makes that an assumption we do not need)."""
    return '"%s"' % str(table).replace('"', '""')


def _tables_changed(table_ids):
    """Drop every cache that holds rows/fields of these tables and tell open
    pages to reload. A restore writes straight into PG, so Baserow's own
    websocket says nothing and the usual invalidation never runs: the stat
    cache kept serving pre-restore rows for its TTL and open grids stayed on
    the old data until a manual reload. Called AFTER commit; never raises."""
    import asyncio
    for tid in {int(t) for t in table_ids or [] if t}:
        try:
            from .rawdata_common import invalidate_schema_cache
            invalidate_schema_cache(tid)
        except Exception:
            swallowed("recovery_common.tables_changed.cache", None, table_id=tid)
        try:
            from . import sse
            loop = getattr(sse, "_loop", None)
            if loop is not None:
                asyncio.run_coroutine_threadsafe(sse.broadcast(str(tid)), loop)
            else:
                sse._table_gen[str(tid)] = sse._table_gen.get(str(tid), 0) + 1
        except Exception:
            swallowed("recovery_common.tables_changed.sse", None, table_id=tid)
