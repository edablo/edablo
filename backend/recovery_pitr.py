# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/recovery_pitr.py  (T71-S3 / T1179 S7)
# Point-in-time restore: what the cluster copy will cost, whether there is room
# for it, how long it will take, and the reaping of what it leaves behind.
#
# Split out of recovery_manager (T1179 S7) as one contiguous half. Nothing here
# knows about rows: PITR produces a SCHEMA the browser half then reads.
#
# TWO MODULE-LEVEL MUTABLES LIVE HERE AND MUST BE READ THROUGH THIS MODULE,
# never imported by value. `_last_cluster_sweep` throttles the cluster sweep and
# `_job_estimate_sec` caches the current PITR estimate; both are written under
# `global` by functions below. `from .recovery_pitr import _job_estimate_sec`
# would copy the int ONCE at import and then never change -- the caller would
# serve a stale estimate forever, with nothing to notice. The hub therefore
# calls job_estimate_sec() instead.
import re
import json
import time
import subprocess
from datetime import datetime, timezone

from psycopg2 import sql

from . import snapshot_manager as sm
from .observability.swallow import swallow
from .recovery_common import _conn, _ensure_registry
from . import privileged as _priv   # T2364: docker goes through the broker when one is configured
from .edablo_mode import is_self_hosted as _self_hosted   # T2642

_SANDBOX_TTL_SEC = 24 * 3600  # auto-drop recovery sandboxes after 24h

# T1050: how long a FAILED job stays visible. Deliberately not
# _SANDBOX_TTL_SEC: that one is about disk (a ready sandbox holds a whole
# schema), this one is about a message. An error job holds nothing, so the
# only question is how long the owner should be able to read why it failed.
# Long enough to survive a weekend, short enough not to become wallpaper.
_ERROR_TTL_SEC = 7 * 24 * 3600

# --- point-in-time restore budget (T1072) ---------------------------------- #
# A PITR writes a SECOND FULL COPY of the cluster next to the live one, then
# replays WAL into it. Sizing therefore starts from the restored size reported
# by pgbackrest, not from a fixed number: an 8 GB floor is generous for a 3 GB
# cluster and a lie for a 40 GB one.
_PITR_WAL_HEADROOM = 0.35        # WAL replay + temp files, as a share of the copy

_PITR_DISK_MARGIN = 2 * 1024 ** 3  # never eat the last 2 GB of the volume

# Deliberately pessimistic restore throughput (decrypt + write + replay). An
# estimate that overruns is a broken promise; one that comes in early is not.
_PITR_BYTES_PER_SEC = 8 * 1024 * 1024

_PITR_MIN_ESTIMATE_SEC = 120

# T1973: the window is a YEAR, held in two repositories. repo1 sits on the
# server's own disk and covers the last one or two weeks; repo2 is the offsite
# copy on pCloud (pgBackRest over `rclone serve s3`) and covers the rest. A
# moment older than repo1's oldest backup is restored from pCloud, which is
# slower: measured 21.10.2026 at 3.6 GB in 196 s (~18 MB/s) on a cold cache.
# Planned at a third of that, for the same reason as above - the promise
# must survive a slow afternoon at the storage provider.
_PITR_OFFSITE_BYTES_PER_SEC = 6 * 1024 * 1024
_PITR_REPO_LOCAL = 1          # repo numbers as pgbackrest.conf names them
_WAL_SEGMENT_BYTES = 16 * 1024 ** 2
_INFO_CACHE_SEC = 60          # pitr_plan is asked on every change of the picker
# WAL is counted in 16 MB segments, but most of them are closed early by
# archive_timeout and travel compressed: on 2026-12-20 the cluster produced
# ~5.9 GB/day of segments against ~0.65 GB/day actually stored in the repo
# (~11%). A quarter keeps the estimate on the pessimistic side of that.
_PITR_WAL_COST_SHARE = 0.25

# A helper that dies hard (reboot, OOM, SIGKILL) never writes a terminal status,
# so its job row would stay 'running' forever - and with it the one-at-a-time
# PITR gate closed for everyone. The helper heartbeats phase_at while it works,
# so silence past this threshold means gone, not slow. Comfortably longer than
# any single step of the script (the WAL-replay wait alone can run 15 minutes).
_PITR_HEARTBEAT_DEAD_SEC = 30 * 60

# --------------------------------------------------------------------------- #
# PITR window + freshness (T71-S3)
# --------------------------------------------------------------------------- #
_CTN = "postgres_baserow"

def _pgbackrest_info():
    """Raw `pgbackrest info` for the stanza, or None when the stack is not
    reachable. Never raises - an unavailable backup stack must degrade into
    "no point-in-time picker", never into a 500 on the Recovery tab."""
    try:
        raw = _priv.run(
            "pgbackrest-info",
            ["docker", "exec", "-u", "postgres", _CTN,
             "pgbackrest", "--stanza=baserow", "info", "--output=json"],
            timeout=20,
        )
        info = json.loads(raw.stdout)[0]
    except Exception:
        swallow("recovery_manager.pgbackrest_info")
        return None
    if (info.get("status") or {}).get("code") not in (0, None):
        return None
    return info if (info.get("backup") or []) else None

_info_cache = (0.0, None)

def _pgbackrest_info_cached():
    """`_pgbackrest_info()` reused for a minute. The picker asks for a plan on
    every change of the moment; each uncached ask is a docker exec into the
    database container. A minute-old backup list is exact for this purpose:
    backups land once a day."""
    global _info_cache
    at, info = _info_cache
    if info is not None and time.time() - at < _INFO_CACHE_SEC:
        return info
    info = _pgbackrest_info()
    if info is not None:
        _info_cache = (time.time(), info)
    return info

def _wal_segno(name):
    """Absolute 16 MB segment number from a WAL file name (TTTTTTTTLLLLLLLLSSSSSSSS).
    None for anything that is not one."""
    if not isinstance(name, str) or not re.match(r"^[0-9A-F]{24}$", name):
        return None
    return int(name[8:16], 16) * 0x100 + int(name[16:24], 16)

def _backup_repo(b):
    """Which repository a backup lives in. Older pgbackrest (single repo) has no
    repo-key in the backup entry: that is repo 1."""
    try:
        return int(((b.get("database") or {}).get("repo-key")) or _PITR_REPO_LOCAL)
    except (TypeError, ValueError):
        return _PITR_REPO_LOCAL

def _repo_ranges(info):
    """Per repository: the oldest restorable moment (start of its oldest backup).
    Sorted by repo number - the order pgbackrest itself tries them in."""
    out = {}
    for b in info.get("backup") or []:
        try:
            start = int(b["timestamp"]["start"])
        except (KeyError, TypeError, ValueError):
            continue
        r = _backup_repo(b)
        out[r] = min(out.get(r, start), start)
    return [{"repo": r, "earliest": out[r],
             "offsite": r != _PITR_REPO_LOCAL} for r in sorted(out)]

def _wal_bytes_per_sec(info):
    """How fast this cluster writes WAL, from the backups themselves: segments
    between the oldest and the newest backup's archive start, over the time
    between them. 0 when there is not enough history to say."""
    pts = []
    for b in info.get("backup") or []:
        seg = _wal_segno((b.get("archive") or {}).get("start"))
        try:
            t = int(b["timestamp"]["start"])
        except (KeyError, TypeError, ValueError):
            continue
        if seg is not None:
            pts.append((t, seg))
    if len(pts) < 2:
        return 0.0
    (t0, s0), (t1, s1) = min(pts), max(pts)
    if t1 <= t0 or s1 <= s0:
        return 0.0
    return (s1 - s0) * _WAL_SEGMENT_BYTES / float(t1 - t0)

def pitr_plan_from_info(info, target_epoch):
    """What a restore to target_epoch will actually do - pure function of the
    `pgbackrest info` document, so it is testable without docker.

    Mirrors pgbackrest's own choice for `restore --type=time` without --set or
    --repo: repositories are tried in order, and in each the NEWEST backup that
    finished before the target wins. So a moment inside repo1's range comes
    from the local disk, and only a moment older than that goes to pCloud.
    Returns None when no backup ends before the target."""
    by_repo = {}
    for b in info.get("backup") or []:
        try:
            stop = int(b["timestamp"]["stop"])
        except (KeyError, TypeError, ValueError):
            continue
        if stop > target_epoch:
            continue
        r = _backup_repo(b)
        cur = by_repo.get(r)
        if cur is None or stop > int(cur["timestamp"]["stop"]):
            by_repo[r] = b
    if not by_repo:
        return None
    repo = min(by_repo)
    b = by_repo[repo]
    stop = int(b["timestamp"]["stop"])
    offsite = repo != _PITR_REPO_LOCAL
    restore_bytes = int(((b.get("info") or {}).get("size")) or 0)
    wal_bytes = int(_wal_bytes_per_sec(info) * max(0, target_epoch - stop))
    rate = _PITR_OFFSITE_BYTES_PER_SEC if offsite else _PITR_BYTES_PER_SEC
    work = restore_bytes + wal_bytes * _PITR_WAL_COST_SHARE
    est = int(work / rate) if work else 0
    return {
        "repo": repo,
        "offsite": offsite,
        "backup_label": b.get("label") or "",
        "backup_at": datetime.fromtimestamp(stop, tz=timezone.utc).astimezone().isoformat(),
        "restore_bytes": restore_bytes,
        "wal_bytes": wal_bytes,
        "estimate_sec": max(_PITR_MIN_ESTIMATE_SEC, est) if est else 0,
    }

def pitr_plan(target_time):
    """pitr_plan_from_info for a picker value; {"available": False} when the
    backup stack cannot be read. Raises ValueError on an unparsable moment."""
    tgt = _parse_target_time(target_time)
    info = _pgbackrest_info_cached()
    if not info:
        return {"available": False}
    plan = pitr_plan_from_info(info, tgt.timestamp())
    if plan is None:
        return {"available": True, "covered": False}
    plan.update({"available": True, "covered": True})
    return plan

def _container_free_bytes():
    """Free bytes where the THROWAWAY cluster gets written. Measured inside the
    container on purpose: the restore target is the postgres volume, which is
    not necessarily the host filesystem the backend itself sits on."""
    try:
        r = _priv.run(
            "pg-free",
            ["docker", "exec", _CTN, "df", "--output=avail", "-k", "/var/lib/postgresql"],
            timeout=15,
        )
        kb = int(re.sub(r"\D", "", r.stdout.strip().splitlines()[-1]))
        return kb * 1024
    except Exception:
        swallow("recovery_manager.container_free_bytes")
        return None

def _pitr_budget(info):
    """How much room a restore needs, how much there is, and how long it should
    take - all derived from the size pgbackrest itself reports for the newest
    backup (info.size = the cluster as it will land on disk, uncompressed)."""
    backups = info.get("backup") or []
    newest = max(backups, key=lambda b: int(b["timestamp"]["start"]))
    restore_bytes = int(((newest.get("info") or {}).get("size")) or 0)
    need_bytes = int(restore_bytes * (1 + _PITR_WAL_HEADROOM)) + _PITR_DISK_MARGIN
    free_bytes = _container_free_bytes()
    return {
        "restore_bytes": restore_bytes,
        "need_bytes": need_bytes,
        "free_bytes": free_bytes,
        # Unknown free space is not a refusal: the helper re-checks inside the
        # container before it writes anything, so the guard still holds.
        "enough_disk": free_bytes is None or free_bytes >= need_bytes,
        "estimate_sec": max(_PITR_MIN_ESTIMATE_SEC,
                            int(restore_bytes / _PITR_BYTES_PER_SEC)) if restore_bytes else 0,
    }

_RESTART_GRACE_SEC = 900     # T2642: "available again in a few minutes" is said only this long after a restart

def _newest_backup_stop(info):
    """When the newest complete backup ended (epoch), None if no entry says so. A backup
    brings the WAL it needs along, so this moment can be restored whatever the archiver
    counters say."""
    stops = []
    for b in info.get("backup") or []:
        try:
            stops.append(float(b["timestamp"]["stop"]))
        except (KeyError, TypeError, ValueError):
            continue
    return max(stops, default=None)

def pitr_window():
    """The any-second restore window as DATA (T1072-S1): earliest = start of the
    OLDEST pgBackRest backup, latest = the last WAL segment already archived
    (pg_stat_archiver) - the newest moment guaranteed restorable RIGHT NOW.
    open_point() narrows the freshness gap further with pg_switch_wal().

    T2637: a restart of the database empties pg_stat_archiver until the next segment is
    archived. The backups are all still there, so `latest` is then the end of the newest
    backup. When not even that can be read, `pending` keeps the choice on the screen.
    T2642: `restarted` says whether the cause is a restart in the last minutes (then, and
    only then, the screen promises "in a few minutes"); otherwise it says what it knows.

    Carries the restore budget with it so the picker can be honest BEFORE the
    click: how big the copy is, whether it fits, how long it should take.
    Never raises: an unavailable stack reports available=False and the UI hides
    the picker."""
    if _self_hosted():       # T2642: no pgBackRest there; the worker reports its own window
        from . import recovery_selfhosted as _rs
        return _rs.window()
    info = _pgbackrest_info()
    if not info:
        return {"available": False}
    try:
        earliest = min(int(b["timestamp"]["start"]) for b in info["backup"])
    except (KeyError, TypeError, ValueError):   # T1300: pgbackrest info without a usable backup list
        return {"available": False}
    latest = None
    restarted = False        # the database started in the last minutes: the counters are empty for now
    unreadable = False
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            cur.execute("SELECT extract(epoch FROM last_archived_time), "
                        "extract(epoch FROM now() - pg_postmaster_start_time()) FROM pg_stat_archiver")
            r = cur.fetchone()
            latest = float(r[0]) if r and r[0] is not None else None
            restarted = bool(r and r[1] is not None and float(r[1]) < _RESTART_GRACE_SEC)
    except Exception:
        latest = None
        unreadable = True
    finally:
        conn.close()
    latest = latest or _newest_backup_stop(info)
    if not latest or latest <= earliest:
        if restarted:
            return {"available": False, "pending": True, "restarted": True}
        return {"available": False, "pending": True, "restarted": False,
                "reason": ("The database did not answer when asked how far its record of changes "
                           "reaches. Your backups are not affected; press Refresh to look again."
                           if unreadable else
                           "The record of changes does not reach past the oldest backup yet, so "
                           "there is no moment to pick. The nightly backups above can be opened; "
                           "press Refresh to look again.")}
    out = {
        "available": True,
        "earliest": datetime.fromtimestamp(earliest, tz=timezone.utc).astimezone().isoformat(),
        "latest": datetime.fromtimestamp(latest, tz=timezone.utc).astimezone().isoformat(),
        # T1973: where each stretch of the window is kept - the picker tells
        # the owner which moments come from the server's disk and which from
        # the offsite copy (slower to open).
        "repos": [dict(r, earliest=datetime.fromtimestamp(
                        r["earliest"], tz=timezone.utc).astimezone().isoformat())
                  for r in _repo_ranges(info)],
    }
    try:
        out.update(_pitr_budget(info))
    except Exception:
        swallow("recovery_manager.pitr_budget")
    return out

def _parse_target_time(raw):
    """Accept the picker's value ('YYYY-MM-DDTHH:MM[:SS]', local time) or a full
    ISO string with offset. Returns an aware datetime in the server's zone."""
    s = (raw or "").strip().replace("T", " ")
    dt = None
    for fmt in ("%Y-%m-%d %H:%M:%S%z", "%Y-%m-%d %H:%M%z",
                "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            dt = datetime.strptime(s, fmt)
            break
        except ValueError:
            continue
    if dt is None:
        raise ValueError("Invalid target time")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.now().astimezone().tzinfo)
    return dt.astimezone()

def _ensure_wal_archived(target_dt):
    """Make sure every WAL byte up to target_dt is in the backup repo before the
    restore starts: force a segment switch on live, then wait (<=25 s) until
    pg_stat_archiver catches up past the target. Routine and harmless on live —
    a switch just closes the current 16 MB segment early."""
    target_epoch = target_dt.timestamp()
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            cur.execute("SELECT extract(epoch FROM last_archived_time) FROM pg_stat_archiver")
            r = cur.fetchone()
            if r and r[0] is not None and float(r[0]) >= target_epoch:
                return
            cur.execute("SELECT pg_switch_wal()")
        for _ in range(25):
            time.sleep(1)
            with conn, conn.cursor() as cur:
                cur.execute("SELECT extract(epoch FROM last_archived_time) FROM pg_stat_archiver")
                r = cur.fetchone()
                if r and r[0] is not None and float(r[0]) >= target_epoch:
                    return
        raise ValueError("The archive has not caught up with that moment yet — try again in a minute")
    finally:
        conn.close()

# --------------------------------------------------------------------------- #
# Jobs / sandboxes
# --------------------------------------------------------------------------- #
def _expire_dead_jobs(cur):
    """Terminate jobs whose helper stopped reporting.

    A helper killed hard (server reboot, OOM, docker restart) never writes a
    terminal status, so its row stays 'running' forever. That is not just a
    stale banner: 'running' is what the one-at-a-time gate reads, so one
    abandoned job would lock point-in-time recovery out for good. Anchored on
    the heartbeat (phase_at), falling back to created_at for a job that died
    before its first step. Cluster-wide on purpose - the gate is cluster-wide
    too, so a corpse under ANOTHER tenant blocks this one."""
    cur.execute(
        "UPDATE panel.recovery_jobs SET status='error', ready_at=now(), "
        "error='The recovery helper stopped reporting and the job was "
        "abandoned - the server may have restarted. Live data was not touched; "
        "start the recovery again.' "
        "WHERE status='running' "
        "AND COALESCE(phase_at, created_at) < now() - make_interval(secs => %s) "
        "RETURNING id, work_dir",
        (_PITR_HEARTBEAT_DEAD_SEC,),
    )
    return cur.fetchall()

_last_cluster_sweep = 0.0

_CLUSTER_SWEEP_EVERY_SEC = 300

def _reap_pitr_clusters(cur):
    """Delete throwaway PITR clusters left on disk by a helper that died between
    the restore and its own teardown.

    Each leftover is a SECOND FULL COPY of the cluster (plus, possibly, a live
    postmaster serving it), so this is about real gigabytes, not tidiness.
    Safety is structural rather than careful: the work dir of every job that is
    still 'running' is skipped, so an in-flight restore can never be reaped out
    from under itself. Best-effort - a container that is down simply means
    nothing to clean right now."""
    # Throttled: this shells into the container, and list_jobs (its only caller,
    # via _reap) is POLLED every few seconds while a job builds. An abandoned
    # copy is a disk problem, not an emergency - five-minute granularity is
    # plenty, a docker exec per poll is not acceptable.
    global _last_cluster_sweep
    now = time.time()
    if now - _last_cluster_sweep < _CLUSTER_SWEEP_EVERY_SEC:
        return 0
    _last_cluster_sweep = now
    cur.execute("SELECT work_dir FROM panel.recovery_jobs "
                "WHERE status='running' AND work_dir<>''")
    live_dirs = {r[0] for r in cur.fetchall()}
    _reap_scratch_containers(cur)
    try:
        r = _priv.run(
            "pitr-list",
            ["docker", "exec", _CTN, "bash", "-lc",
             "ls -d /var/lib/postgresql/pitr_* 2>/dev/null || true"],
            timeout=15,
        )
        found = [d.strip() for d in (r.stdout or "").splitlines() if d.strip()]
    except Exception:
        swallow("recovery_manager.reap_pitr_clusters.list")
        return 0
    # The glob returns the data dir AND its _sock sibling; both map to the same
    # cluster, so collapse them or the log claims two reaps for one leftover.
    dropped = 0
    seen = set()
    for d in found:
        # Only ever the shapes this module creates; a socket dir goes with its
        # data dir, never on its own.
        if not re.match(r"^/var/lib/postgresql/pitr_[a-z0-9_]+(_sock)?$", d):
            continue
        base = d[:-5] if d.endswith("_sock") else d
        if base in live_dirs or base in seen:
            continue
        seen.add(base)
        try:
            if _priv.enabled():
                # One broker verb does both steps; it re-checks the path shape itself.
                _priv.call("pitr-reap", base, timeout=180)
            else:
                subprocess.run(["docker", "exec", "-u", "postgres", _CTN,
                                "pg_ctl", "-D", base, "stop", "-m", "immediate"],
                               capture_output=True, timeout=60)
                subprocess.run(["docker", "exec", _CTN, "rm", "-rf", base, base + "_sock"],
                               capture_output=True, timeout=120)
            dropped += 1
            print("[RECOVERY] reaped abandoned PITR cluster {}".format(base))
        except Exception as e:
            print("[RECOVERY] could not reap {}: {}".format(base, e))
    return dropped

def _reap_scratch_containers(cur):
    """Remove nightly-recovery throwaway containers whose job is no longer running.

    Since T2000 a recovery from the nightly dump restores into its own one-off
    postgres container (scratch_pg.sh), labelled with the job id. The helper
    removes it on every exit it gets to run; a hard kill (reboot, OOM, SIGKILL)
    leaves it - a full copy of the cluster on disk - and this is where it goes.
    Same safety rule as the PITR dirs: a container whose job is still 'running'
    is never touched. `rm -v` because the copy lives in the container's anonymous
    volume, which a plain rm leaves behind. Best-effort, called under the same
    five-minute throttle as the directory sweep."""
    # Containers FIRST, running jobs second: a helper starts its container only
    # after its job row is committed, so every container in this list belongs to
    # a job the query below can already see. The other order has a window where a
    # job born between the two reads is reaped as "not running".
    try:
        r = _priv.run(
            "scratch-list",
            ["docker", "ps", "-a", "--filter", "label=edablo.recovery.job",
             "--format", '{{.Names}} {{.Label "edablo.recovery.job"}}'],
            timeout=15,
        )
        rows = [ln.split() for ln in (r.stdout or "").splitlines() if ln.strip()]
    except Exception:
        swallow("recovery_manager.reap_scratch_containers.list")
        return 0
    if not rows:
        return 0
    cur.execute("SELECT id FROM panel.recovery_jobs WHERE status='running'")
    running = {str(r[0]) for r in cur.fetchall()}
    dropped = 0
    for row in rows:
        if len(row) != 2:
            continue
        name, job = row
        # Only the shape recovery_open.sh creates, and only for a job that is over.
        if not re.match(r"^edablo_recovery_[0-9]+$", name) or job in running:
            continue
        try:
            _priv.run("scratch-reap", ["docker", "rm", "-f", "-v", name], name, timeout=120)
            dropped += 1
            print("[RECOVERY] reaped abandoned recovery container {}".format(name))
        except Exception as e:
            print("[RECOVERY] could not reap {}: {}".format(name, e))
    return dropped

def _reap(tenant_id):
    """Drop this tenant's recovery sandboxes older than the TTL, and expire
    failures older than _ERROR_TTL_SEC (piggy-backed on list/open so no cron is
    needed). Idempotent + best-effort."""
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure_registry(cur)
            # Order matters: a job is declared dead BEFORE the disk sweep, so
            # the cluster it abandoned stops counting as "in use" in the same
            # pass rather than surviving until the next one.
            dead = _expire_dead_jobs(cur)
            if dead:
                print("[RECOVERY] expired abandoned job(s): {}".format(
                    ", ".join(str(d[0]) for d in dead)))
            if not _self_hosted():   # T2642: there the worker cleans up after itself
                _reap_pitr_clusters(cur)
            cur.execute(
                "SELECT id, snap_schema FROM panel.recovery_jobs "
                "WHERE tenant_id=%s AND status='ready' "
                "AND created_at < now() - make_interval(secs => %s)",
                (tenant_id, _SANDBOX_TTL_SEC),
            )
            for jid, schema in cur.fetchall():
                if schema and re.match(r"^snap_[a-z0-9_]+$", schema):
                    cur.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                        sql.Identifier(schema)))
                cur.execute("DELETE FROM panel.snapshots WHERE schema_name=%s AND tenant_id=%s",
                            (schema, tenant_id))
                cur.execute("UPDATE panel.recovery_jobs SET status='expired' WHERE id=%s", (jid,))
            # Failed jobs: status only, no schema to drop - cleanup_fail already
            # ran when they failed. Without this they have no way out of
            # list_jobs at all (it returns everything except 'expired'), so a
            # single bad point-in-time attempt parks a red banner in the
            # client's panel until someone dismisses it by hand. Anchored on
            # created_at, not ready_at, which a failed job never gets.
            cur.execute(
                "UPDATE panel.recovery_jobs SET status='expired' "
                "WHERE tenant_id=%s AND status='error' "
                "AND created_at < now() - make_interval(secs => %s)",
                (tenant_id, _ERROR_TTL_SEC),
            )
        sm._invalidate_valid_cache()
    except Exception as e:
        print("[RECOVERY] reap failed: {}".format(e))
    finally:
        conn.close()

_job_estimate_sec = 0

def _refresh_job_estimate(target_time=None):
    """Cache the expected PITR duration for list_jobs.

    list_jobs is POLLED every few seconds while a job builds; pitr_window()
    shells into the container. Recomputing per poll would spawn a docker exec
    on a timer, so the estimate is refreshed only when a job is actually
    started and otherwise reused.

    T1973: with the moment known, the estimate is the plan's - which repo,
    which backup, how much WAL - not the newest-backup guess."""
    global _job_estimate_sec
    try:
        est = 0
        if target_time is not None:
            est = int(pitr_plan(target_time).get("estimate_sec") or 0)
        _job_estimate_sec = est or int(pitr_window().get("estimate_sec") or 0)
    except Exception:
        swallow("recovery_manager.refresh_job_estimate")

def job_estimate_sec():
    """The cached PITR estimate, read through the module so callers see writes.

    T1179 S7: this accessor is the whole reason the split is safe. `_refresh_job_estimate`
    rebinds `_job_estimate_sec` under `global`; a caller that had imported the NAME
    would hold the value from import time and keep serving it."""
    return _job_estimate_sec
