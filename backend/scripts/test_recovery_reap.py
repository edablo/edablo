#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_recovery_reap.py -- T1050 headless checks.
#
# _reap() carries TWO retention windows that must never merge:
#   * a READY sandbox holds a whole schema, so it is dropped after 24h - that
#     window is about DISK.
#   * a FAILED job holds nothing; it is only a red banner in the client's
#     panel, and it ages out after 7 days - that window is about a MESSAGE.
# The bug this ticket fixed was that failures had no window at all and parked a
# banner forever. The regression to guard is the opposite direction: a later
# edit merging the two, so that either a failure the owner has not read yet is
# swallowed early, or a ready sandbox keeps a schema on disk for a week.
#
# Driven against a fake cursor - no docker, no postgres, no uvicorn.
#
#   python3 backend/scripts/test_recovery_reap.py
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from backend import recovery_manager as rm  # noqa: E402
# T1179 S7: see the note in test_recovery_pitr.py -- `_reap` now lives in
# recovery_pitr and resolves _conn / _ensure_registry / _expire_dead_jobs /
# _reap_pitr_clusters from that module's globals, so the fakes go there.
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


class FakeCur:
    """Records every statement; answers the ready-sandbox SELECT with `ready`."""

    def __init__(self, ready_rows):
        self.ready_rows = list(ready_rows)
        self.sql = []
        self._last = None

    def execute(self, q, params=None):
        text = q if isinstance(q, str) else str(q)
        self.sql.append((text, params))
        self._last = text

    def fetchall(self):
        if self._last and "status='ready'" in self._last:
            return self.ready_rows
        return []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeConn:
    def __init__(self, cur):
        self._cur = cur

    def cursor(self):
        return self._cur

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def close(self):
        pass


def run_reap(ready_rows=()):
    cur = FakeCur(ready_rows)
    saved = (rm._conn, rm._ensure_registry, rm._expire_dead_jobs,
             rm._reap_pitr_clusters, rm.sm._invalidate_valid_cache)
    rp._conn = lambda: FakeConn(cur)
    rp._ensure_registry = lambda c: None
    rp._expire_dead_jobs = lambda c: []
    rp._reap_pitr_clusters = lambda c: 0
    rm.sm._invalidate_valid_cache = lambda: None
    try:
        rm._reap("sandbox")
    finally:
        (rm._conn, rm._ensure_registry, rm._expire_dead_jobs,
         rm._reap_pitr_clusters, rm.sm._invalidate_valid_cache) = saved
    return cur


print("\n-- the two windows are separate constants, and not by accident --")
check("a failure outlives a sandbox", rm._ERROR_TTL_SEC > rm._SANDBOX_TTL_SEC)
check("sandbox window is 24h (disk)", rm._SANDBOX_TTL_SEC == 24 * 3600)
check("failure window is 7 days (a message)", rm._ERROR_TTL_SEC == 7 * 24 * 3600)

print("\n-- each branch selects on its OWN status, so they cannot cross --")
cur = run_reap()
ready_stmts = [s for s, _ in cur.sql if "status='ready'" in s]
error_stmts = [s for s, _ in cur.sql if "status='error'" in s]
check("exactly one statement looks at ready sandboxes", len(ready_stmts) == 1)
check("exactly one statement looks at failures", len(error_stmts) == 1)
check("no statement matches both statuses at once",
      not any("status='ready'" in s and "status='error'" in s for s, _ in cur.sql))

ready_params = [p for s, p in cur.sql if "status='ready'" in s][0]
error_params = [p for s, p in cur.sql if "status='error'" in s][0]
check("the ready branch is given the SANDBOX window",
      rm._SANDBOX_TTL_SEC in tuple(ready_params or ()))
check("the failure branch is given the ERROR window",
      rm._ERROR_TTL_SEC in tuple(error_params or ()))
check("the failure branch is NOT given the sandbox window",
      rm._SANDBOX_TTL_SEC not in tuple(error_params or ()))
check("the ready branch is NOT given the error window",
      rm._ERROR_TTL_SEC not in tuple(ready_params or ()))

print("\n-- a failure holds no schema, so expiring it must not drop one --")
check("with no ready rows, nothing is dropped",
      not any("DROP SCHEMA" in s for s, _ in cur.sql))
check("a failure is expired by a plain status update",
      any(s.startswith("UPDATE panel.recovery_jobs SET status='expired'")
          and "status='error'" in s for s, _ in cur.sql))

print("\n-- a ready sandbox past its window still loses its schema --")
cur2 = run_reap([(77, "snap_sandbox_20260101_000000")])
check("the schema is dropped",
      any("DROP SCHEMA" in s for s, _ in cur2.sql))
check("the drop names that sandbox",
      any("snap_sandbox_20260101_000000" in s for s, _ in cur2.sql if "DROP SCHEMA" in s))
check("its snapshot registry row goes too",
      any(s.startswith("DELETE FROM panel.snapshots") for s, _ in cur2.sql))
check("and the job is marked expired",
      any("SET status='expired' WHERE id=%s" in s for s, _ in cur2.sql))

print("\n-- a schema name that is not ours is never handed to DROP SCHEMA --")
for bad in ("public", "snap_sandbox; DROP DATABASE baserow", "", "SNAP_X", None):
    c = run_reap([(78, bad)])
    # No DROP SCHEMA at all - not "none that mentions the bad name", which an
    # empty string would satisfy for free.
    check("refuses to drop {!r}".format(bad),
          not any("DROP SCHEMA" in st for st, _ in c.sql))

print("\n{} passed, {} failed".format(PASS, FAIL))
sys.exit(1 if FAIL else 0)
