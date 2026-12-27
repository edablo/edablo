#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_recovery_pitr.py -- T1072 headless checks.
#
# The point-in-time restore path is the one part of recovery that cannot be
# rehearsed cheaply: a real run rebuilds the whole cluster. So the DECISIONS it
# makes before it commits to that -- is the moment inside the window, does the
# copy fit on disk, how long should we promise, is another restore already
# running, is that "running" job actually alive -- are pure functions here, and
# this file pins them. No docker, no postgres, no uvicorn.
#
#   python3 backend/scripts/test_recovery_pitr.py
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from backend import recovery_manager as rm  # noqa: E402
# T1179 S7: patch the module that OWNS the function, not the hub that re-exports
# it. recovery_manager was split into recovery_common / recovery_pitr /
# recovery_restore; the hub still re-exports every name, so `rm._pitr_budget`
# resolves -- but `_pitr_budget` now reads `_container_free_bytes` from
# recovery_pitr's OWN globals. Rebinding `rm._container_free_bytes` would leave
# the real function in place and the test would silently exercise the live disk
# instead of the fake. That is the failure this split had to avoid, and these
# two tests are what caught it.
from backend import recovery_pitr as rp  # noqa: E402


PASS = 0
FAIL = 0


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ok  {}".format(name))
    else:
        FAIL += 1
        print("FAIL  {}".format(name))


# A trimmed `pgbackrest info --output=json`, shaped like the live stanza.
INFO = {
    "status": {"code": 0},
    "backup": [
        {"label": "20260816-011501F", "type": "full",
         "timestamp": {"start": 1786842901, "stop": 1786843164},
         "info": {"size": 2000000000}},
        {"label": "20260823-011501F", "type": "full",
         "timestamp": {"start": 1787447701, "stop": 1787448040},
         "info": {"size": 2681005570}},
    ],
}

print("\n-- budget: sized from the backup, not from a fixed floor --")
free_plenty = 40 * 1024 ** 3
rp._container_free_bytes = lambda: free_plenty
b = rm._pitr_budget(INFO)
check("restore size comes from the NEWEST backup, not the oldest",
      b["restore_bytes"] == 2681005570)
check("need = copy + WAL headroom + margin, i.e. strictly more than the copy",
      b["need_bytes"] > b["restore_bytes"] + rm._PITR_DISK_MARGIN)
check("40 GB free is enough for a 2.5 GB cluster", b["enough_disk"] is True)
check("estimate is a real number of seconds", b["estimate_sec"] > 0)

rp._container_free_bytes = lambda: 1 * 1024 ** 3
check("1 GB free is refused", rm._pitr_budget(INFO)["enough_disk"] is False)

# The guard must not turn "I could not measure" into "no".  The helper
# re-checks inside the container before it writes anything, so an unreadable df
# is a reason to proceed carefully, not to lock the feature out.
rp._container_free_bytes = lambda: None
check("unknown free space does not refuse", rm._pitr_budget(INFO)["enough_disk"] is True)

# A guard that only ever passes is not a guard: prove it scales with the
# cluster rather than sitting on a constant.
rp._container_free_bytes = lambda: 12 * 1024 ** 3
small = dict(INFO, backup=[dict(INFO["backup"][1],
                                info={"size": 3 * 1024 ** 3})])
big = dict(INFO, backup=[dict(INFO["backup"][1],
                              info={"size": 40 * 1024 ** 3})])
check("12 GB free fits a 3 GB cluster", rm._pitr_budget(small)["enough_disk"] is True)
check("12 GB free does NOT fit a 40 GB cluster", rm._pitr_budget(big)["enough_disk"] is False)
check("a bigger cluster gets a longer estimate",
      rm._pitr_budget(big)["estimate_sec"] > rm._pitr_budget(small)["estimate_sec"])
check("even a tiny cluster gets a floor estimate, never '0s'",
      rm._pitr_budget(dict(INFO, backup=[dict(INFO["backup"][1], info={"size": 1024})])
                      )["estimate_sec"] >= rm._PITR_MIN_ESTIMATE_SEC)

print("\n-- the window after a restart of the database (T2637) --")
ARCHIVED = [None]
UPTIME = [60.0]          # seconds since the database started


class _Cur:
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def execute(self, *a): pass
    def fetchone(self): return (ARCHIVED[0], UPTIME[0])


class _Conn(_Cur):
    def cursor(self): return _Cur()
    def close(self): pass


def window(info, archived):
    ARCHIVED[0] = archived
    keep = rp._pgbackrest_info, rp._conn
    rp._pgbackrest_info, rp._conn = (lambda: info), _Conn
    try:
        return rm.pitr_window()
    finally:
        rp._pgbackrest_info, rp._conn = keep


def epoch(iso):
    return datetime.fromisoformat(iso).timestamp()


w = window(INFO, None)
check("empty archiver counters: the choice stays", w["available"] is True)
check("... and ends where the NEWEST backup ended", w.get("latest") and epoch(w["latest"]) == 1787448040)
check("... and starts where it always did", w.get("earliest") and epoch(w["earliest"]) == 1786842901)
w = window(INFO, 1787500000.0)
check("normal counters: the last archived segment, as before",
      w["available"] is True and epoch(w["latest"]) == 1787500000)
no_stop = dict(INFO, backup=[dict(b, timestamp={"start": b["timestamp"]["start"]}) for b in INFO["backup"]])
check("nothing to measure right after a restart: said to come back in a few minutes",
      window(no_stop, None) == {"available": False, "pending": True, "restarted": True})
# T2642 (review of a39e17725): the promise is made only after a restart.
UPTIME[0] = 6 * 3600.0
w = window(no_stop, None)
check("nothing to measure, no restart: no promise, an honest sentence",
      w.get("available") is False and w.get("pending") is True and w.get("restarted") is False
      and "few minutes" not in w.get("reason", "") and "Refresh" in w.get("reason", ""))


class _Broken(_Conn):
    def cursor(self): raise RuntimeError("the database does not answer")


keep_conn = rp._conn
keep_info = rp._pgbackrest_info
rp._conn, rp._pgbackrest_info = _Broken, (lambda: no_stop)
try:
    w = rm.pitr_window()
finally:
    rp._conn, rp._pgbackrest_info = keep_conn, keep_info
check("the query fails: no promise, it says the database did not answer",
      w.get("restarted") is False and "did not answer" in w.get("reason", ""))
UPTIME[0] = 60.0
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "frontend", "src",
                        "components", "RecoveryPitrPicker.jsx"), encoding="utf-8").read()
check("the screen says 'in a few minutes' only under `restarted`",
      src.count("in a few minutes") == 1 and "pitr.restarted" in src.split("in a few minutes")[0][-200:])
check("no backup stack at all: no promise", window(None, None) == {"available": False})

print("\n-- target time: what the picker sends --")
check("datetime-local without seconds parses",
      rm._parse_target_time("2026-08-24T14:30").minute == 30)
check("datetime-local with seconds parses",
      rm._parse_target_time("2026-08-24T14:30:15").second == 15)
# Assert the INSTANT, not the offset: _parse_target_time deliberately returns
# the moment in the SERVER's zone, so pinning utcoffset() here only tests what
# timezone the test machine happens to be in (+02:00 on the server, +00:00 in CI).
check("a full ISO string with offset parses to the right instant",
      rm._parse_target_time("2026-08-24 14:30:15+0200")
      == datetime(2026, 8, 24, 12, 30, 15, tzinfo=timezone.utc))
check("a naive value is anchored to a zone, never left naive",
      rm._parse_target_time("2026-08-24T14:30").tzinfo is not None)
for bad in ("", "yesterday", "2026-13-45T99:99", "24/08/2026 14:30"):
    try:
        rm._parse_target_time(bad)
        check("rejects {!r}".format(bad), False)
    except ValueError:
        check("rejects {!r}".format(bad), True)

print("\n-- human wording (these strings are what the owner reads) --")
check("bytes render in GB", rm._human_bytes(2681005570) == "2.5 GB")
check("unknown size does not render as '0 B'",
      rm._human_bytes(None) == "an unknown amount" and rm._human_bytes(0) == "an unknown amount")
now = datetime.now(timezone.utc)
check("a fresh job reads as 'less than a minute'",
      rm._human_duration(now - timedelta(seconds=30)) == "less than a minute")
check("12 minutes reads as minutes", rm._human_duration(now - timedelta(minutes=12)) == "12 minutes")
check("3 hours reads as hours", rm._human_duration(now - timedelta(hours=3)) == "3 hours")
check("a bad timestamp still yields a sentence, not a crash",
      rm._human_duration(None) == "a while")

print("\n-- the abandoned-job rule --")
# The heartbeat threshold has to outlast the longest single step of the helper
# (the WAL-replay wait can legitimately run 15 minutes), or a healthy job gets
# declared dead mid-restore.
check("dead-job threshold is longer than the helper's longest quiet step",
      rm._PITR_HEARTBEAT_DEAD_SEC >= 15 * 60)
check("the disk sweep is throttled, not run per poll",
      rm._CLUSTER_SWEEP_EVERY_SEC >= 60)


print("\n-- the sweep only ever touches its own throwaway dirs --")
import re as _re  # noqa: E402
PAT = _re.compile(r"^/var/lib/postgresql/pitr_[a-z0-9_]+(_sock)?$")
for good in ("/var/lib/postgresql/pitr_edablo_20260824_120000",
             "/var/lib/postgresql/pitr_edablo_20260824_120000_sock"):
    check("sweeps {}".format(good), bool(PAT.match(good)))
for bad in ("/var/lib/postgresql/data", "/var/lib/postgresql", "/",
            "/var/lib/postgresql/pitr_edablo/../data",
            "/var/lib/postgresql/data/pitr_x"):
    check("never touches {}".format(bad), not PAT.match(bad))

print("\n-- T1973: a year in two repositories - where a moment comes from --")
# Shaped like the live stanza on 2026-12-20: repo2 (pCloud) holds weekly fulls
# plus daily incrementals since 21.10, repo1 (local disk) only the last week.
DAY = 86400
T0 = 1792440000                     # a Sunday 03:45 UTC, the first repo2 full
def _bk(label, start, repo, size, seg):
    return {"label": label, "type": "full",
            "timestamp": {"start": start, "stop": start + 60},
            "database": {"id": 1, "repo-key": repo},
            "info": {"size": size},
            "archive": {"start": "00000001%016X" % seg, "stop": "00000001%016X" % seg}}
# 0x100 segments per "log", so seg = log*0x100 + n. 64 segments a day = 1 GB/day.
YEAR = {"status": {"code": 0}, "backup": [
    _bk("R2-OLD", T0, 2, 3 * 1024 ** 3, 0x4800),
    _bk("R2-MID", T0 + 28 * DAY, 2, 4 * 1024 ** 3, 0x4800 + 28 * 64),
    _bk("R1-NEW", T0 + 49 * DAY, 1, 5 * 1024 ** 3, 0x4800 + 49 * 64),
    _bk("R2-NEW", T0 + 49 * DAY + 5400, 2, 5 * 1024 ** 3, 0x4800 + 49 * 64 + 4),
]}
ranges = rp._repo_ranges(YEAR)
check("ranges are per repo, in pgbackrest's order (repo1 first)",
      [r["repo"] for r in ranges] == [1, 2])
check("repo1 starts at its own oldest backup, not the stanza's",
      ranges[0]["earliest"] == T0 + 49 * DAY and ranges[0]["offsite"] is False)
check("repo2 is the offsite one and reaches back to the oldest backup",
      ranges[1]["earliest"] == T0 and ranges[1]["offsite"] is True)

rate = rp._wal_bytes_per_sec(YEAR)
check("WAL rate is read from the backups (~1 GB/day here)",
      abs(rate * DAY - 1024 ** 3) < 0.05 * 1024 ** 3)

p_new = rp.pitr_plan_from_info(YEAR, T0 + 50 * DAY)
check("a recent moment comes from the server's disk (repo1)",
      p_new["repo"] == 1 and p_new["offsite"] is False and p_new["backup_label"] == "R1-NEW")
p_old = rp.pitr_plan_from_info(YEAR, T0 + 30 * DAY)
check("a moment older than repo1 comes from pCloud (repo2), newest set before it",
      p_old["repo"] == 2 and p_old["offsite"] is True and p_old["backup_label"] == "R2-MID")
check("the plan restores the CHOSEN backup's size, not the newest's",
      p_old["restore_bytes"] == 4 * 1024 ** 3)
check("WAL to replay grows with the distance from the backup (~2 days)",
      abs(p_old["wal_bytes"] - 2 * 1024 ** 3) < 0.1 * 1024 ** 3)
p_old_far = rp.pitr_plan_from_info(YEAR, T0 + 34 * DAY)
check("further from the backup = longer estimate",
      p_old_far["estimate_sec"] > p_old["estimate_sec"])
same_bytes = rp.pitr_plan_from_info(
    {"backup": [dict(YEAR["backup"][2], database={"repo-key": 2})] + YEAR["backup"][:2]},
    T0 + 50 * DAY)
check("the same restore takes longer from pCloud than from the local disk",
      same_bytes["offsite"] and same_bytes["estimate_sec"] > p_new["estimate_sec"])
check("a moment before every backup has no plan",
      rp.pitr_plan_from_info(YEAR, T0 - 10) is None)
check("a backup still running at the target is not chosen",
      rp.pitr_plan_from_info(YEAR, T0 + 49 * DAY + 30)["backup_label"] == "R2-MID")
check("single-repo info (no repo-key) reads as the local repo",
      rp._backup_repo({"database": {"id": 1}}) == 1)
check("a malformed WAL name is not a segment", rp._wal_segno("garbage") is None)

print("\n{} passed, {} failed".format(PASS, FAIL))
sys.exit(1 if FAIL else 0)
