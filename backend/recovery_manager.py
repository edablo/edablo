# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/recovery_manager.py  (T71-S1)
# Self-service restore: load a tenant's data from a nightly Baserow dump into an
# isolated recovery SANDBOX (a snap_<tenant>_rec<ts> schema, reusing the
# read-only Snapshots browser), then let the owner CHERRY-PICK rows back to live.
#
# Design (see PROMPT_T71): the client always works on LIVE; a backup never
# overwrites live directly. Opening a recovery point builds a throwaway copy the
# owner can inspect; bringing rows back is non-destructive, per-tenant, audited,
# and reversible (an auto-snapshot of live is taken before every bring-back, and
# each restore op records exactly which ids were inserted vs updated so "undo
# last restore" is exact).
#
# Privilege split (Arch B): the heavy/privileged work (decrypt the all-tenant
# offsite dump, throwaway DB, extract tenant tables) runs in scripts/
# recovery_open.sh, spawned detached. The web backend only tracks jobs and does
# the live upsert (which touches the live DB it already has a pool for) — it
# never holds the backup password.
import json
import os
import re
import time
import subprocess
from datetime import datetime, timedelta, timezone

from psycopg2 import sql

from . import sql_ident as _sid
from .tenant_context import require_table_in_tenant
from .tenant_manager import tenant_app_ids
from . import snapshot_manager as sm
from .observability.swallow import swallow

# T1179 S7: recovery_manager was 1598 lines. It is now the HUB -- points, jobs,
# opening a recovery point, and reading a sandbox -- over three modules that hold
# the halves it used to inline. The imports below are RE-EXPORTS, not decoration:
# `router_recovery`, `schema_restore` and two regression tests all reach these
# names as `rm.<name>`, so removing them from this namespace would break callers
# that never asked for the split. Marked accordingly for the dead-import gate.
from .recovery_common import (                                    # noqa: F401
    _conn, _safe_tenant, _actor, _ensure_registry, _owned_schema, _safe_val,
    _ROW_LIMIT, _BACKUP_BASE, _SCRIPT, COPY_GONE,
)
from . import recovery_pitr as _pitr
from . import privileged as _priv, recovery_trash as _rt   # _rt: T2634
from . import recovery_selfhosted as _rs   # T2642: Recovery as an option of a self-hosted installation
from .recovery_pitr import (                                      # noqa: F401
    _pgbackrest_info, _container_free_bytes, _pitr_budget, pitr_window,
    _parse_target_time, _ensure_wal_archived, _expire_dead_jobs, pitr_plan,
    _reap_pitr_clusters, _reap, _refresh_job_estimate,
    _CTN, _SANDBOX_TTL_SEC, _ERROR_TTL_SEC, _PITR_HEARTBEAT_DEAD_SEC,
    _PITR_WAL_HEADROOM, _PITR_DISK_MARGIN, _PITR_BYTES_PER_SEC,
    _PITR_MIN_ESTIMATE_SEC, _CLUSTER_SWEEP_EVERY_SEC,
)
from .recovery_restore import (                                   # noqa: F401
    _sandbox_write_target, _field_cols, _db_msg, edit_sandbox_row, add_sandbox_row,
    delete_sandbox_rows, diff_table, _shared_columns, _compare_cols, _changed_pred,
    _sandbox_has_table, _upsert_sql, restore_rows, restore_table,
    _schema_tenant_tables, _replace_from_schema, restore_tenant, list_restores,
    undo_restore, _SKIP_COMPARE,
)










def _human_point(date_ts):
    """20260620_0200 -> '2026-06-20 02:00'."""
    m = re.match(r"^(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})$", date_ts or "")
    if not m:
        return date_ts or ""
    y, mo, da, h, mi = m.groups()
    return "{}-{}-{} {}:{}".format(y, mo, da, h, mi)




# --------------------------------------------------------------------------- #
# Recovery points (local nightly dumps)
# --------------------------------------------------------------------------- #
def list_points(born=None):
    """Recovery points available LOCALLY (one per nightly dump). Older points
    live offsite (pCloud) and are out of scope for S1. T1888: with `born` (the
    tenant's _tenant_born_at), a point taken before it is flagged `before_tenant`
    -- listed, so the reader sees why it cannot be used, but not openable."""
    if _rs.active():        # T2642: the nights the installation's own worker holds
        return _rs.list_points(born)
    out = []
    try:
        for d in sorted(os.listdir(_BACKUP_BASE), reverse=True):
            f = os.path.join(_BACKUP_BASE, d, "{}_baserow_db.sql.gz.enc".format(d))
            if os.path.isfile(f):
                moment = _point_moment(d)
                out.append({"id": d, "label": _human_point(d), "ts": os.path.getmtime(f),
                            "before_tenant": bool(born and moment and moment < born)})
    except FileNotFoundError:
        pass
    return out


# T1888: a recovery point taken before the tenant existed cannot contain it.
# recovery_open.sh found that out only after restoring the whole dump -- job 52
# on 14.10.2026 (tenant created 11:58, nightly 20261014_0200) ran 4m45s, failed
# with "this recovery point has no tables for tenant", left a failed
# edablo-recovery@52 unit and a server alert every five minutes.
def _tenant_born_at(app_ids):
    """Earliest created_on of the tenant's bases (tz-aware), None if unknown.
    The EARLIEST base, deliberately: an older point may still hold the primary
    base without a later-attached one, and refusing that would refuse a point
    that does contain data -- the script stays the judge of partial cases."""
    if not app_ids:
        return None
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            cur.execute("SELECT min(created_on) FROM core_application WHERE id = ANY(%s)",
                        (list(app_ids),))
            row = cur.fetchone()
            return row[0] if row else None
    finally:
        conn.close()


def tenant_born_at(tenant_id):
    """Public form for the router: the tenant's birth moment, or None."""
    return _tenant_born_at([int(a) for a in (tenant_app_ids(tenant_id) or [])])


def _point_moment(point_id):
    """The moment a NIGHTLY point represents (tz-aware): its name is the dump's
    start in the server's local time (20261014_0200). None if unparseable."""
    try:
        return datetime.strptime(point_id, "%Y%m%d_%H%M").astimezone()
    except (TypeError, ValueError):
        return None


def _refuse_before_born(moment, born):
    if born is not None and moment is not None and moment < born:
        raise ValueError(
            "This workspace was created on {} - the chosen recovery point ({}) is "
            "older and does not contain it. Pick a later point; the first nightly "
            "backup with this workspace is made the night after it was created.".format(
                born.astimezone().strftime("%Y-%m-%d %H:%M"), moment.strftime("%Y-%m-%d %H:%M")))




























def list_jobs(tenant_id):
    _reap(tenant_id)
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure_registry(cur)
            cur.execute(
                "SELECT id, snap_schema, source, point_id, point_label, status, error, "
                "created_at, ready_at, phase, phase_at, "
                "EXTRACT(epoch FROM now() - created_at)::int "
                "FROM panel.recovery_jobs "
                "WHERE tenant_id=%s AND status<>'expired' ORDER BY created_at DESC LIMIT 50",
                (tenant_id,),
            )
            rows = [{
                "id": r[0], "snap_schema": r[1], "source": r[2], "point_id": r[3],
                "point_label": r[4], "status": r[5], "error": r[6],
                "created_at": r[7].isoformat() if r[7] else None,
                "ready_at": r[8].isoformat() if r[8] else None,
                # T1072-S2: which step the helper is on, and for how long. Both
                # are computed server-side so a clock-skewed browser cannot turn
                # a healthy job into an alarming one.
                "phase": r[9] or "",
                "phase_at": r[10].isoformat() if r[10] else None,
                "elapsed_sec": int(r[11] or 0),
                "estimate_sec": _pitr.job_estimate_sec() if r[2] == "pitr" else 0,
            } for r in cur.fetchall()]
    finally:
        conn.close()
    # Lazily register any newly-ready sandbox in panel.snapshots so the existing
    # read-only browser (middleware valid_snapshot_schema + enterSnapshot) accepts
    # it. Recovery ownership itself is authoritative via panel.recovery_jobs.
    for j in rows:
        if j["status"] == "ready":
            try:
                sm.register_recovery(tenant_id, j["snap_schema"],
                                     "Recovery · {}".format(j["point_label"] or ""))
            except Exception:
                pass
    return rows


def _human_bytes(n):
    if not n or n <= 0:
        return "an unknown amount"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return "{:.0f} {}".format(n, unit) if unit in ("B", "KB") else "{:.1f} {}".format(n, unit)
        n /= 1024.0


def _human_duration(started_at):
    """'12 minutes' from a timestamptz - for telling someone how long the job
    that is blocking theirs has been going."""
    try:
        secs = int((datetime.now(timezone.utc) - started_at.astimezone(timezone.utc)).total_seconds())
    except (AttributeError, TypeError, ValueError, OverflowError):   # T1300: None / naive / absurd timestamps
        return "a while"
    if secs < 90:
        return "less than a minute"
    if secs < 5400:
        return "{} minutes".format(secs // 60)
    return "{} hours".format(secs // 3600)


_OPEN_LOCK_KEY = (31, 24)   # pg_advisory_xact_lock(int,int): open_point's check+insert (T2432)


def _active_pitr_job(cur):
    """The one-at-a-time gate for point-in-time restores, deliberately
    CLUSTER-WIDE rather than per tenant: two concurrent restores compete for the
    same disk and I/O as the live database, so the tenant they belong to is
    irrelevant. Returns (id, created_at) or None; the caller never reveals which
    tenant it belongs to."""
    cur.execute("SELECT id, created_at FROM panel.recovery_jobs "
                "WHERE source='pitr' AND status='running' "
                "ORDER BY created_at LIMIT 1")
    return cur.fetchone()


_MAX_NIGHTS_OPENING = 2      # T2734: each one loads a whole dump beside the live database


def _refuse_when_busy(cur, tenant_id, mode, own):
    """Raises ValueError with a plain sentence when this recovery cannot start now."""
    # Clear corpses first: without this an abandoned job holds the gates below shut
    # until someone edits the table by hand.
    _expire_dead_jobs(cur)
    if _active_job(cur, tenant_id):
        raise ValueError("A recovery is already running. Wait for it to finish.")
    if mode == "pitr":
        other = _active_pitr_job(cur)
        if other:
            raise ValueError(
                "A point-in-time restore is already running (started {} "
                "ago). Only one runs at a time, because two full-cluster "
                "restores at once would starve the live database. Try "
                "again when it finishes.".format(_human_duration(other[1])))
    elif not own:      # the self-hosted worker takes one job at a time by itself
        cur.execute("SELECT count(*) FROM panel.recovery_jobs WHERE source='nightly' AND status='running'")
        if cur.fetchone()[0] >= _MAX_NIGHTS_OPENING:
            raise ValueError("The server is opening other backups now. Try again in a few minutes.")


def _check_free_to_open(tenant_id, mode, own):
    """The same question before anything is touched; open_point asks it again under its lock."""
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure_registry(cur)
            _refuse_when_busy(cur, tenant_id, mode, own)
    finally:
        conn.close()


def _active_job(cur, tenant_id):
    cur.execute("SELECT id FROM panel.recovery_jobs WHERE tenant_id=%s AND status='running' LIMIT 1",
                (tenant_id,))
    return cur.fetchone()


_SPOOL_DIR = os.environ.get("EDABLO_RECOVERY_SPOOL") or "/srv/.edablo-recovery"


def _spawn_helper(job_id, args):
    """Start the privileged helper in ITS OWN systemd unit, not as our child.

    A recovery job runs for minutes to hours and the ticket requires it to
    survive a backend restart. start_new_session=True does NOT deliver that:
    it detaches the process group, but the child stays inside the edablo-dev
    SERVICE CGROUP, and the unit is KillMode=mixed with TimeoutStopSec=5 - so
    every `systemctl restart edablo-dev`, which means every deploy, SIGKILLs
    every in-flight recovery. Observed 2026-08-24: a point-in-time restore was
    killed 21 seconds in ("Killing process ... (bash) with signal SIGKILL"),
    leaving an orphaned pgbackrest that ran happily to completion writing 2.5 GB
    nobody was waiting for.

    The unit template is the pattern T41 already established for deploy and
    publish, for exactly this reason ("restart serwisu nie zabija builda"), and
    deliberately NOT an ad-hoc `systemd-run` with arguments from the web
    process: the point of a fixed unit is that the only thing crossing the
    privilege boundary is an instance NUMBER. The arguments travel out of band,
    in a 0600 spool file the helper reads and deletes.
    """
    os.makedirs(_SPOOL_DIR, mode=0o700, exist_ok=True)
    path = os.path.join(_SPOOL_DIR, "{}.args".format(int(job_id)))
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        # One argument per line: a target time contains spaces, a label can
        # contain anything, and a spool file that needs quoting rules is a
        # spool file that will eventually be parsed wrong.
        fh.write("\n".join(a if a is not None else "" for a in args) + "\n")
    # T2364: through the broker when one is configured (the panel has no sudo
    # there); the broker also hands the 0600 spool file to the unit's user.
    try:
        r = _priv.start_unit("recovery", int(job_id))
    except OSError as e:
        r = _priv.Result(255, "", "broker unreachable: %s" % e)
    if r.returncode == 0:
        return "unit"
    if _priv.enabled():
        # No in-process fallback behind the broker: the child would run as the
        # panel's own user, which has no docker, and would die leaving the job
        # 'running' until the heartbeat reaper. Fail the request instead.
        try:
            os.unlink(path)
        except OSError:
            swallow("recovery_manager.spool_cleanup", job_id=job_id)
        raise RuntimeError("could not start the recovery helper: %s"
                           % ((r.stderr or "").strip()[:200] or "broker refused"))
    # The unit is system config (outside the repo, like the Caddyfile and the
    # fast-stop drop-ins), so a tree can legitimately be running this code
    # before it has been installed - and `dev` is shared, so a hard failure here
    # would break recovery for every session that deploys before that happens.
    # Fall back to the old in-cgroup child rather than to nothing, but say so
    # LOUDLY: on this path a deploy still kills the job, and the only thing
    # standing between that and a permanently stuck gate is the heartbeat
    # reaper. Silence here is what would make it a trap.
    swallow("recovery_manager.recovery_unit_missing", job_id=job_id,
            stderr=(r.stderr or "").strip()[:200])
    print("[RECOVERY] edablo-recovery@.service is not installed - falling back "
          "to an in-process child. This job will NOT survive a restart of "
          "edablo-dev; install the unit edablo-recovery@.service.")
    try:
        os.unlink(path)
    except OSError:
        swallow("recovery_manager.spool_cleanup", job_id=job_id)
    subprocess.Popen(
        ["/bin/bash", _SCRIPT] + list(args),
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
        start_new_session=True, close_fds=True,
    )
    return "child"


def open_point(tenant_id, source, point_id, current, target_time=None):
    """Kick a background job that builds a recovery sandbox from a nightly dump
    (S1) or a point-in-time pgBackRest restore at an exact second (S3)."""
    mode = "nightly"
    script_target = ""
    # T38-S6: the sandbox must cover ALL of the tenant's bases (primary+extras),
    # mirroring multi-base live snapshots; the helper script takes a CSV list.
    # Resolved FIRST since T1888: the tenant's age gates both sources, and the
    # PITR one must be refused before it forces a WAL switch.
    app_ids = [int(a) for a in (tenant_app_ids(tenant_id) or [])]
    if not app_ids:
        raise ValueError("No application bound to this tenant")
    born = _tenant_born_at(app_ids)
    # T2642: in a self-hosted installation the worker container opens the night; the
    # panel only writes the request (the job row) and starts nothing itself.
    own = _rs.active()
    if own and source == "pitr" and not _rs.keeps_history():
        raise ValueError("This installation keeps nightly backups only. Any minute needs the "
                         "level \"minute\": ./recovery.sh minute in the installation folder.")
    target_epoch = None
    if source == "nightly":
        if own:
            _rs.check_can_open(point_id)   # worker down, disk, memory: said before anything is written
        elif not any(p["id"] == point_id for p in list_points()):
            raise ValueError("Recovery point is not available locally")
        _refuse_before_born(_point_moment(point_id), born)
        point_label = _human_point(point_id)
    elif source == "pitr":
        win = pitr_window()
        if not win.get("available"):
            raise ValueError("Point-in-time recovery is not available")
        tgt = _parse_target_time(target_time)
        now = datetime.now().astimezone()
        earliest = datetime.fromisoformat(win["earliest"])
        if tgt > now:
            raise ValueError("That moment is in the future")
        if tgt < earliest:
            raise ValueError(
                "That moment is outside the backup window - the earliest "
                "moment that can be restored is {}.".format(
                    earliest.strftime("%Y-%m-%d %H:%M")))
        _refuse_before_born(tgt, born)
        # T1072-S2: refuse BEFORE anything is written. A point-in-time restore
        # lays down a second full copy of the cluster; discovering mid-restore
        # that it does not fit means a wedged volume, not a failed job.
        if not win.get("enough_disk", True):
            raise ValueError(
                "Not enough disk space for a point-in-time restore: it needs "
                "about {} for a second copy of the database and there is {} "
                "free. Free some space and try again.".format(
                    _human_bytes(win.get("need_bytes")),
                    _human_bytes(win.get("free_bytes"))))
        if own:
            # The worker closes the current change file itself; the panel only refuses
            # what the worker has said it cannot do (stands still, memory, not running).
            _rs.check_can_open_minute(tgt)
            target_epoch = int(tgt.timestamp())
        else:
            # Close + archive the current WAL segment so a target seconds ago is
            # already in the repo when pgbackrest starts replaying.
            _check_free_to_open(tenant_id, "pitr", own)      # T2734
            _ensure_wal_archived(min(tgt, now - timedelta(seconds=2)))
        mode = "pitr"
        script_target = tgt.strftime("%Y-%m-%d %H:%M:%S%z")
        point_id = "pitr_" + tgt.strftime("%Y%m%d_%H%M%S")
        point_label = "point in time · " + tgt.strftime("%Y-%m-%d %H:%M:%S")
    else:
        raise ValueError("Unsupported recovery source")
    from .tenant_manager import tenant_identity_table_id
    exclude = tenant_identity_table_id(tenant_id) or 0
    actor = _actor(current)
    ts = time.strftime("%Y%m%d_%H%M%S")
    snap = "snap_{}_rec{}".format(_safe_tenant(tenant_id), ts)
    # T1072-S3: the throwaway cluster's location is decided HERE, not from the
    # helper's pid, so it is recorded on the job row before the helper starts -
    # which is what lets the reaper find and delete a copy the helper abandoned.
    work_dir = ("/var/lib/postgresql/pitr_{}_{}".format(_safe_tenant(tenant_id), ts)
                if mode == "pitr" and not own else "")

    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure_registry(cur)
            # T2432: the two gates below are "look, then insert", and two
            # requests in flight at once both looked before either inserted --
            # so a double click started two full-cluster PITR restores (two
            # extra copies of the database on one disk). One transaction-scoped
            # lock for every open_point makes the look and the insert one step;
            # it is held for milliseconds and released by the `with conn` commit.
            cur.execute("SELECT pg_advisory_xact_lock(%s, %s)", _OPEN_LOCK_KEY)
            _refuse_when_busy(cur, tenant_id, mode, own)
            cur.execute(
                "INSERT INTO panel.recovery_jobs "
                "(tenant_id, snap_schema, source, point_id, point_label, status, "
                " created_by, phase, phase_at, work_dir, args) "
                "VALUES (%s,%s,%s,%s,%s,'running',%s,%s,now(),%s,%s) RETURNING id",
                (tenant_id, snap, source, point_id, point_label, actor,
                 "queued", work_dir,
                 json.dumps(dict({"app_ids": ",".join(str(a) for a in app_ids),
                                  "exclude": int(exclude or 0)},
                                 **({"target": target_epoch} if target_epoch else {})))),
            )
            jid = cur.fetchone()[0]
    finally:
        conn.close()

    if own:      # the worker takes the row from here (selfhosted/recovery-worker.sh)
        return {"job_id": jid, "snap_schema": snap, "status": "running",
                "point_label": point_label, "estimate_sec": 0}
    try:
        _spawn_helper(jid, [str(jid), _safe_tenant(tenant_id), point_id,
                            ",".join(str(a) for a in app_ids), str(int(exclude or 0)),
                            snap, mode, script_target, work_dir])
    except Exception as e:
        c2 = _conn()
        try:
            with c2, c2.cursor() as cur2:
                cur2.execute(
                    "UPDATE panel.recovery_jobs SET status='error', error=%s, ready_at=now() WHERE id=%s",
                    ("spawn failed: {}".format(e), jid),
                )
        finally:
            c2.close()
        raise ValueError("Could not start the recovery job")

    if mode == "pitr":
        _refresh_job_estimate(script_target)   # T1973: estimate for THIS moment
    return {"job_id": jid, "snap_schema": snap, "status": "running",
            "point_label": point_label,
            "estimate_sec": _pitr.job_estimate_sec() if mode == "pitr" else 0}


def discard(tenant_id, snap_schema):
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure_registry(cur)
            cur.execute("SELECT id FROM panel.recovery_jobs WHERE tenant_id=%s AND snap_schema=%s",
                        (tenant_id, snap_schema))
            r = cur.fetchone()
            if not r:
                return False
            # T2432: a job still running is writing INTO this schema; dropping it
            # under the helper leaves a half-built schema the helper then fills
            # with a fresh one, and a job row marked expired that is not.
            cur.execute("SELECT 1 FROM panel.recovery_jobs WHERE tenant_id=%s "
                        "AND snap_schema=%s AND status='running'", (tenant_id, snap_schema))
            if cur.fetchone():
                raise ValueError("This recovery is still being prepared. Wait for it "
                                 "to finish before discarding it.")
            if snap_schema and re.match(r"^snap_[a-z0-9_]+$", snap_schema):
                cur.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                    sql.Identifier(snap_schema)))
            cur.execute("DELETE FROM panel.snapshots WHERE schema_name=%s AND tenant_id=%s",
                        (snap_schema, tenant_id))
            cur.execute("UPDATE panel.recovery_jobs SET status='expired' WHERE id=%s", (r[0],))
        sm._invalidate_valid_cache()
        return True
    finally:
        conn.close()






def copy_is_open(tenant_id, snap_schema):
    """T2659: is the copy still ready AND still there? Asked on a fresh connection, after
    a read of it failed."""
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            if not _owned_schema(cur, tenant_id, snap_schema):
                return False
            cur.execute("SELECT 1 FROM information_schema.schemata WHERE schema_name=%s", (snap_schema,))
            return cur.fetchone() is not None
    finally:
        conn.close()


def recovery_tables(tenant_id, snap_schema):
    """Tenant data tables present in the sandbox (id, name, row count)."""
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure_registry(cur)
            if not _owned_schema(cur, tenant_id, snap_schema):
                raise ValueError(COPY_GONE)
            app_ids = tenant_app_ids(tenant_id)
            if not app_ids:
                return []
            cur.execute(
                sql.SQL("SELECT id, name FROM {}.database_table "
                        "WHERE database_id = ANY(%s) AND trashed=false ORDER BY name ASC")
                .format(sql.Identifier(snap_schema)),
                (list(app_ids),),
            )
            metas = cur.fetchall()
            out = []
            for tid, name in metas:
                t = _sid.tbl(tid)
                cur.execute(
                    "SELECT 1 FROM information_schema.tables WHERE table_schema=%s AND table_name=%s",
                    (snap_schema, t),
                )
                if not cur.fetchone():
                    continue
                cur.execute(sql.SQL("SELECT count(*) FROM {}.{} WHERE NOT trashed").format(   # T2634
                    sql.Identifier(snap_schema), sql.Identifier(t)))
                out.append({"id": tid, "name": name, "row_count": int(cur.fetchone()[0] or 0)})
            return out
    finally:
        conn.close()


def recovery_rows(tenant_id, snap_schema, table_id, limit=200, offset=0, only=None):
    """Frozen rows for one table in the sandbox, for selection. Returns a capped
    set of fields (primary first) so a row is identifiable without overwhelming
    the picker. T71-S2: every row carries its diff status vs live ('lost' —
    deleted from live since the backup / 'changed' / 'same'); only='lost'|
    'changed' narrows the listing to that category server-side. T2634: a row that
    was already deleted in the backup is not listed (recovery_trash)."""
    limit = max(1, min(int(limit or 200), _ROW_LIMIT))
    offset = max(0, int(offset or 0))
    table_id = int(table_id)
    if only not in (None, "", "lost", "changed"):
        raise ValueError("Unsupported filter")
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure_registry(cur)
            if not _owned_schema(cur, tenant_id, snap_schema):
                raise ValueError(COPY_GONE)
            require_table_in_tenant(table_id, tenant_id)
            table = _sid.tbl(table_id)
            cur.execute(
                sql.SQL('SELECT id, name, COALESCE("primary", false) FROM {}.database_field '
                        'WHERE table_id=%s AND trashed=false ORDER BY "primary" DESC, "order" ASC, id ASC')
                .format(sql.Identifier(snap_schema)),
                (table_id,),
            )
            field_rows = cur.fetchall()
            # which field columns physically exist in the sandbox data table
            cur.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema=%s AND table_name=%s",
                (snap_schema, table),
            )
            present = {r[0] for r in cur.fetchall()}
            fields = []
            for fid, fname, prim in field_rows:
                col = "field_{}".format(fid)
                if col in present:
                    fields.append({"id": fid, "name": fname, "primary": bool(prim), "_col": col})
                if len(fields) >= 8:
                    break
            pred = _rt.cells_differ(cur, snap_schema, table)
            status = sql.SQL(
                "CASE WHEN {} THEN 'lost' WHEN {} THEN 'changed' "
                "ELSE 'same' END").format(_rt.LOST, pred)
            if only == "lost":
                where = sql.SQL("WHERE {}").format(_rt.LOST)
            elif only == "changed":
                where = sql.SQL("WHERE {} AND {}").format(_rt.BOTH, pred)
            else:
                where = sql.SQL("WHERE NOT s.trashed")
            sel = [sql.SQL("s.id")] + [sql.SQL("s.") + sql.Identifier(f["_col"]) for f in fields]
            base = sql.SQL("FROM {snap}.{tbl} s LEFT JOIN public.{tbl} l ON l.id = s.id {where}").format(
                snap=sql.Identifier(snap_schema), tbl=sql.Identifier(table), where=where)
            cur.execute(
                sql.SQL("SELECT {sel}, {status} {base} ORDER BY s.id ASC LIMIT %s OFFSET %s").format(
                    sel=sql.SQL(", ").join(sel), status=status, base=base),
                (limit, offset),
            )
            data = cur.fetchall()
            cur.execute(sql.SQL("SELECT count(*) {}").format(base))
            total = int(cur.fetchone()[0] or 0)
            rows = []
            for rec in data:
                rid = rec[0]
                cells = {}
                for i, f in enumerate(fields):
                    cells[str(f["id"])] = _safe_val(rec[i + 1])
                rows.append({"id": rid, "cells": cells, "status": rec[len(fields) + 1]})
            return {
                "table_id": table_id,
                "fields": [{"id": f["id"], "name": f["name"], "primary": f["primary"]} for f in fields],
                "rows": rows, "total": total, "limit": limit, "offset": offset,
                "only": only or "",
            }
    finally:
        conn.close()








































