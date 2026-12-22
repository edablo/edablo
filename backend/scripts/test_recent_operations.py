#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_recent_operations.py -- T1116 S7.

The recent-operations list is the channel of last resort: when the toast is gone
and the tab is closed, it is the only place that can answer "did that import
finish?". Three properties make it trustworthy, and all three are the kind that
rot quietly:

  1. It is SCOPED to tenant AND actor. A job id is a bare integer; one person's
     bulk delete is not another's business, and a list is a far bigger leak than
     a single lookup.
  2. It is NOT filtered by status or acknowledgement. A quiet success belongs in
     it as much as a loud failure -- the question is asked in both cases, and a
     failures-only list read as "nothing ran" would be worse than no list.
  3. The limit is CAPPED server-side. `?limit=100000` is one query away from a
     page that never renders.

The route order matters too: /api/jobs/recent must be declared before
/api/jobs/{job_id}, or FastAPI parses "recent" as a job id and answers 422 for a
path that exists.

    python3 backend/scripts/test_recent_operations.py
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend import write_jobs                      # noqa: E402

FAILED = []


def check(name, cond, detail=""):
    print(("PASS  " if cond else "FAIL  ") + name + (("  => " + str(detail)) if detail and not cond else ""))
    if not cond:
        FAILED.append(name)


class _Cur:
    """Records the SQL and its parameters; returns one row shaped like the real one."""
    def __init__(self):
        self.sql = None
        self.params = None
    def execute(self, sql, params=None):
        if "write_jobs" in sql and sql.strip().upper().startswith("SELECT"):
            self.sql, self.params = sql, params
    def fetchall(self):
        import datetime as dt
        now = dt.datetime(2026, 8, 26, 9, 0, tzinfo=dt.timezone.utc)
        return [(7, "bulk-create", 1158, "done", 400, 400, {"ok_count": 400}, None, now, now, None)]
    def fetchone(self):
        return None
    def __enter__(self):
        return self
    def __exit__(self, *a):
        return False


class _Conn:
    def __init__(self, cur):
        self._cur = cur
    def cursor(self):
        return self._cur
    def close(self):
        pass
    def __enter__(self):
        return self
    def __exit__(self, *a):
        return False


cur = _Cur()
_real_conn, _real_ensure = write_jobs._conn, write_jobs._ensure
write_jobs._conn = lambda: _Conn(cur)
write_jobs._ensure = lambda c: None
try:
    rows = write_jobs.list_recent("sandbox", "claude@example.com")
    sql = " ".join((cur.sql or "").split())
    check("the query is scoped to tenant AND actor",
          "tenant_id=%s" in sql and "created_by=%s" in sql, sql)
    check("...and both are bound as parameters, in that order",
          cur.params[0] == "sandbox" and cur.params[1] == "claude@example.com", cur.params)
    check("it does NOT filter by status -- a quiet success is part of the answer",
          "status IN" not in sql, sql)
    check("it does NOT filter by acknowledgement either",
          "acknowledged_at IS NULL" not in sql, sql)
    check("newest first", "ORDER BY created_at DESC" in sql, sql)
    check("a row carries what makes it readable (result + counts + error)",
          set(["job_id", "kind", "status", "done", "total", "result", "error"]).issubset(rows[0].keys()),
          list(rows[0].keys()))

    write_jobs.list_recent("sandbox", "a@b", limit=100000)
    check("the limit is capped server-side", cur.params[-1] == write_jobs._RECENT_MAX, cur.params)
    write_jobs.list_recent("sandbox", "a@b", limit=0)
    check("a nonsense limit still returns something", cur.params[-1] >= 1, cur.params)
    write_jobs.list_recent("sandbox", "a@b", limit=5)
    check("a sane limit is passed through", cur.params[-1] == 5, cur.params)
finally:
    write_jobs._conn, write_jobs._ensure = _real_conn, _real_ensure

router = open(os.path.join(ROOT, "backend", "router_jobs.py"), encoding="utf-8").read()
i_recent = router.find('@router.get("/api/jobs/recent")')
i_byid = router.find('@router.get("/api/jobs/{job_id}")')
check("/api/jobs/recent is declared BEFORE /api/jobs/{job_id}",
      0 <= i_recent < i_byid, (i_recent, i_byid))
check("the route is actor-scoped through the same audit actor the rest uses",
      re.search(r"list_recent\(current\[.tenant_id.\], _audit_actor\(current\)", router) is not None)

print()
if FAILED:
    print("FAILED: " + ", ".join(FAILED))
    sys.exit(1)
print("test_recent_operations: OK")
