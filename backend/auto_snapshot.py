# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/auto_snapshot.py — T31.2: scheduled auto-snapshots + retention.
#
# Config lives in PG next to the registry it drives (panel.snapshot_schedule,
# one row per tenant): interval off|hourly|daily|weekly + retention (how many
# AUTO snapshots to keep). The sweep is a plain synchronous function: for every
# scheduled, active tenant it creates a snapshot when the newest AUTO one is
# older than the interval, then prunes AUTO snapshots beyond retention.
# Manual snapshots (auto=false) and recovery sandboxes (kind='recovery') are
# NEVER pruned; deleting goes through snapshot_manager.delete_snapshot, so the
# schema and the registry row always go together.
#
# Concurrency: a PG advisory lock (constant key) serializes overlapping sweeps
# (two panel processes, an operator-triggered run) — the loser SKIPS, it never
# blocks a request thread. Due-ness is computed from the registry itself
# (max(created_at) of AUTO snapshots), so a skipped or doubled tick can never
# drift the cadence: the next successful sweep self-corrects.
#
# The background loop (start_auto_snapshot_loop) ticks every 5 minutes and is
# registered ONLY in the LIVE process (PANEL_ENV != 'dev'): both channels share
# the same PG, one scheduler is enough, and the DEV process must never become
# the source of scheduling truth. AUTO_SNAPSHOT_FORCE=1 overrides the gate for
# testing on a DEV build.

import time
import asyncio

from .pg import pg_connect
from . import snapshot_manager as sm

INTERVALS = {"hourly": 3600, "daily": 86400, "weekly": 604800}
VALID_INTERVALS = ("off",) + tuple(INTERVALS)
RETENTION_MIN, RETENTION_MAX, RETENTION_DEFAULT = 1, 50, 10
_LOCK_KEY = (31, 2)      # pg_try_advisory_lock(int,int) — app-wide constant (T31.2)
_TICK_SEC = 300          # loop granularity; 'hourly' is the finest interval
_DUE_SLACK_SEC = 60      # a tick landing just under the boundary still fires


def _conn():
    """Registry/DDL connection that never inherits a snapshot search_path."""
    return pg_connect(_apply_snapshot=False, connect_timeout=10)


def _ensure(cur):
    cur.execute("CREATE SCHEMA IF NOT EXISTS panel")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS panel.snapshot_schedule (
            tenant_id  text PRIMARY KEY,
            interval   text NOT NULL DEFAULT 'off',
            retention  integer NOT NULL DEFAULT 10,
            updated_at timestamptz NOT NULL DEFAULT now(),
            updated_by text NOT NULL DEFAULT ''
        )
    """)


def _clamp_retention(n):
    try:
        return max(RETENTION_MIN, min(RETENTION_MAX, int(n)))
    except (TypeError, ValueError):
        return RETENTION_DEFAULT


def get_schedule(tenant_id) -> dict:
    """{'interval','retention'} for the tenant; missing row = the off default."""
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            cur.execute(
                "SELECT interval, retention FROM panel.snapshot_schedule WHERE tenant_id = %s",
                (tenant_id,),
            )
            r = cur.fetchone()
            if not r:
                return {"interval": "off", "retention": RETENTION_DEFAULT}
            iv = r[0] if r[0] in VALID_INTERVALS else "off"
            return {"interval": iv, "retention": _clamp_retention(r[1])}
    finally:
        conn.close()


def set_schedule(tenant_id, interval, retention, actor) -> dict:
    """Owner sets the tenant's auto-snapshot cadence + retention (validated,
    upserted). interval outside VALID_INTERVALS raises ValueError (the router
    maps it to 400)."""
    iv = (interval or "").strip().lower()
    if iv not in VALID_INTERVALS:
        raise ValueError("interval must be one of: " + ", ".join(VALID_INTERVALS))
    ret = _clamp_retention(retention)
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            cur.execute(
                "INSERT INTO panel.snapshot_schedule (tenant_id, interval, retention, updated_at, updated_by) "
                "VALUES (%s,%s,%s,now(),%s) "
                "ON CONFLICT (tenant_id) DO UPDATE SET "
                "interval = EXCLUDED.interval, retention = EXCLUDED.retention, "
                "updated_at = now(), updated_by = EXCLUDED.updated_by",
                (tenant_id, iv, ret, actor or ""),
            )
        return {"interval": iv, "retention": ret}
    finally:
        conn.close()


def _last_auto_epoch(cur, tenant_id):
    cur.execute(
        "SELECT extract(epoch FROM max(created_at)) FROM panel.snapshots "
        "WHERE tenant_id = %s AND kind = 'snapshot' AND auto = true",
        (tenant_id,),
    )
    r = cur.fetchone()
    return float(r[0]) if r and r[0] is not None else None


def _prune(tenant_id, retention) -> list:
    """Delete AUTO snapshots beyond the newest `retention` (schema + registry
    via snapshot_manager.delete_snapshot). Manual/recovery rows are untouched.
    Returns the deleted ids."""
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            cur.execute(
                "SELECT id FROM panel.snapshots "
                "WHERE tenant_id = %s AND kind = 'snapshot' AND auto = true "
                "ORDER BY created_at DESC OFFSET %s",
                (tenant_id, _clamp_retention(retention)),
            )
            stale = [r[0] for r in cur.fetchall()]
    finally:
        conn.close()
    deleted = []
    for sid in stale:
        try:
            if sm.delete_snapshot(tenant_id, sid):
                deleted.append(sid)
        except Exception:
            pass          # a failed drop stays listed; the next sweep retries
    return deleted


def sweep_once(now=None) -> dict:
    """One scheduler pass over every configured tenant. Never raises: per-tenant
    failures land in the report and the loop moves on. Returns
    {ran, created:[tenant..], pruned:{tenant:[ids]}, errors:{tenant:msg}} or
    {ran: False, reason} when another sweep holds the lock."""
    from .tenant_manager import get_tenant
    now = float(now if now is not None else time.time())
    report = {"ran": True, "created": [], "pruned": {}, "errors": {}}
    conn = _conn()
    try:
        # Autocommit: the advisory lock is session-level, every statement lands
        # instantly, and a failed per-tenant SELECT can never poison a shared
        # transaction (an aborted-txn state would also break the finally-unlock).
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute("SELECT pg_try_advisory_lock(%s, %s)", _LOCK_KEY)
            if not cur.fetchone()[0]:
                return {"ran": False, "reason": "locked"}
            try:
                _ensure(cur)
                # The sweep reads panel.snapshots.auto — make sure the registry
                # (and that column) exists even if nothing listed/created a
                # snapshot since the deploy. Idempotent.
                sm._ensure_registry(cur)
                cur.execute(
                    "SELECT tenant_id, interval, retention FROM panel.snapshot_schedule "
                    "WHERE interval <> 'off'"
                )
                rows = cur.fetchall()
                for tid, iv, ret in rows:
                    sec = INTERVALS.get(iv)
                    if not sec:
                        continue
                    t = get_tenant(tid)
                    if not t or not t.get("active"):
                        continue          # suspended/gone tenant: keep config, skip work
                    try:
                        last = _last_auto_epoch(cur, tid)
                        if last is None or (now - last) >= (sec - _DUE_SLACK_SEC):
                            sm.create_snapshot(tid, "Auto", "scheduler", auto=True)
                            report["created"].append(tid)
                        gone = _prune(tid, ret)
                        if gone:
                            report["pruned"][tid] = gone
                    except Exception as e:
                        report["errors"][tid] = str(e)[:200]
            finally:
                cur.execute("SELECT pg_advisory_unlock(%s, %s)", _LOCK_KEY)
        return report
    finally:
        conn.close()


async def start_auto_snapshot_loop():
    """Background ticker: sweep every _TICK_SEC in a worker thread (the sweep is
    blocking PG work). Errors are swallowed per tick — a broken sweep must never
    kill the loop; the registry-driven due-check self-corrects on the next one."""
    while True:
        try:
            await asyncio.to_thread(sweep_once)
            from .copy_store import sweep as sweep_copies   # T2436: files past their time
            await asyncio.to_thread(sweep_copies)
        except Exception as e:
            print(f"[auto_snapshot] sweep failed: {e}", flush=True)
        await asyncio.sleep(_TICK_SEC)
