#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2636 -- the automations of a snapshot are read BEFORE its transaction opens.

They come from Baserow over HTTP, and the transaction holds a lock on every table of the
company. Both ways to make a snapshot are run with a connection that writes down what
happens when: the one a restore and an Undo wait for (create_snapshot) and the background
one (_run_snapshot_job). No database is needed.
"""
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from backend import copy_freeze as cf  # noqa: E402
from backend import copy_package as cp  # noqa: E402
from backend import platform_tables, snapshot_manager as sm, tenant_manager  # noqa: E402

FAILS, LOG = [], []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else " -- %s" % (detail,)))
    if not cond:
        FAILS.append(name)


class Cur:
    def __enter__(self): return self
    def __exit__(self, *a): return False

    def execute(self, q, args=None):
        self.text = q if isinstance(q, str) else repr(q)
        LOG.append("sql")
        if args and any(isinstance(a, (bytes, bytearray)) for a in args):
            LOG.append("stored %s" % args[0])

    def fetchall(self): return [(11,)] if "FROM database_table" in self.text else []
    def fetchone(self): return (1,)


class Conn:
    autocommit = True

    def __init__(self): LOG.append("open")
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def cursor(self): return Cur()
    def commit(self): LOG.append("commit")
    def rollback(self): LOG.append("rollback")
    def close(self): LOG.append("close")


def flows(tenant):
    LOG.append("read start")
    yield "automations/1-x.json", b"{}"
    LOG.append("read end")
    yield "automations/index.json", b"{}"


def broken(tenant):
    LOG.append("read start")
    raise RuntimeError("Baserow does not answer")
    yield  # noqa: unreachable -- makes this a generator, like the real one


sm._conn = Conn
sm._ensure_registry = lambda cur: None
sm._require_kept_room = lambda cur, tenant: None   # T2704: test_t2704_room
sm._copy_tenant_metadata = lambda *a: None
sm._schema_size_bytes = lambda *a: 1
sm._row_to_dict = lambda row: {"id": 1}
sm._invalidate_valid_cache = lambda: None
tenant_manager.tenant_app_ids = lambda t: [1]
platform_tables.hidden_table_ids = lambda t: set()
cf.interface_files = lambda root: []
cf.panel_records = lambda cur, tenant: []

WAYS = (("the snapshot a restore and an Undo wait for", lambda: sm.create_snapshot("acme", "Before restore", "ann", data_root="/nowhere")),
        ("the source of a copy to download", lambda: sm.create_snapshot("acme", "", "copy", kind="copy", data_root="/nowhere")),
        ("the snapshot made in the background", lambda: sm._run_snapshot_job(1, "acme", [1], "snap_acme_1", "/nowhere")))
for name, run in WAYS:
    del LOG[:]
    cf.automation_files = flows
    run()
    check("%s: read to the end before a connection is opened" % name,
          "read end" in LOG and "open" in LOG and LOG.index("read end") < LOG.index("open"), LOG)
    check("%s: read once" % name, LOG.count("read start") == 1, LOG)
    check("%s: and stored in the transaction" % name, "stored automations/index.json" in LOG
          and LOG.index("stored automations/index.json") < LOG.index("commit"), LOG)

for name, run in (WAYS[0], WAYS[2]):
    del LOG[:]
    cf.automation_files = broken
    run()
    check("%s: made also when the automations cannot be read, without them" % name,
          "commit" in LOG and not [x for x in LOG if x.startswith("stored automations")], LOG)
del LOG[:]
try:
    WAYS[1][1]()
    got = None
except cp.CopyError as e:
    got = str(e)
check("a copy to download is refused before the tables are touched", got and "automations" in got and "open" not in LOG, (got, LOG))

# a Baserow that answers slowly: whoever waits for a restore gets the snapshot without them
import time  # noqa: E402


def slow(tenant):
    for n in range(50):
        time.sleep(0.02)
        yield "automations/%d-x.json" % n, b"{}"
    yield "automations/index.json", b"{}"


cf.automation_files, cf.READ_LIMIT = slow, 0.1
for (name, run), whole in ((WAYS[0], False), (WAYS[1], True)):
    del LOG[:]
    t0 = time.monotonic()
    run()
    took = time.monotonic() - t0
    stored = [x for x in LOG if x.startswith("stored automations")]
    check("slow answers, %s: %s" % (name, "all of them" if whole else "stopped at the limit, none stored, still made"),
          "commit" in LOG and (len(stored) == 51 if whole else (not stored and took < 0.8)), (took, len(stored)))

# the background one holds a place for all companies: limits of its own
sm.JOB_READ_LIMIT = 0.1
del LOG[:]
WAYS[2][1]()
check("slow answers, %s: stopped at its own limit, none stored, still made" % WAYS[2][0],
      "commit" in LOG and not [x for x in LOG if x.startswith("stored automations")], LOG[-5:])

import threading  # noqa: E402

keep = (sm._copy_tenant_into_schema, Conn.cursor, sm.JOB_LIMIT)
cf.automation_files, marked = flows, []


class Canceled(Exception):
    pass


class Told(Cur):
    def execute(self, q, args=None):
        super().execute(q, args)
        if "status='" in self.text:
            marked.append(("ready" if "status='ready'" in self.text else "failed", args[0]))


def cancel(conn):
    LOG.append("cancel")
    conn.stop.set()


def stuck(cur, *a, **k):                # a statement that ends only when it is cancelled
    if not Conn.stop.wait(5):
        raise AssertionError("nobody cancelled it")
    raise Canceled("canceling statement due to user request")


Conn.stop, Conn.cancel, Conn.cursor = threading.Event(), cancel, lambda self: Told()
sm.JOB_LIMIT, sm._copy_tenant_into_schema = 0.3, stuck
del LOG[:]
t0 = time.monotonic()
WAYS[2][1]()
check("the background snapshot that never ends is cancelled at the limit, marked failed and says so",
      time.monotonic() - t0 < 3 and [m[0] for m in marked] == ["failed"] and "Stopped after" in str(marked[0][1])
      and LOG.index("cancel") < LOG.index("rollback") and "cancel" not in LOG[LOG.index("rollback"):], (marked, LOG))
sm.JOB_LIMIT, sm._copy_tenant_into_schema = keep[2], lambda *a, **k: (3, 100)
del LOG[:], marked[:]
WAYS[2][1]()
check("one that ends in time is never cancelled", "cancel" not in LOG and [m[0] for m in marked] == ["ready"], (marked, LOG))
check("no watcher is left running", not [t for t in threading.enumerate() if t.name.startswith("Thread") and "watch" in t.name],
      threading.enumerate())
check("the limits are well below the age at which a job is taken for dead", keep[2] + 5 * 60 < sm._STALE_CREATING_MIN * 60)
sm._copy_tenant_into_schema, Conn.cursor = keep[:2]

# one automation that cannot be read is named
from backend import copy_automations as ca  # noqa: E402


def br(path):
    if "/8/" in path:
        raise RuntimeError("502")
    return [] if path.endswith("/nodes/") else {"id": 7, "name": "Fine", "graph": {}}


APP = {"workflows": [{"id": 7, "name": "Fine"}, {"id": 8, "name": "Mail to customers"}]}
cf.automation_files = lambda tenant: ca.collect(br, APP)
try:
    WAYS[1][1]()
    got = None
except cp.CopyError as e:
    got = str(e)
check("the message names the automation that cannot be read, and only that one",
      got and "“Mail to customers” (number 8)" in got and "Fine" not in got and "repair or delete" in got, got)

print("\n%d FAILED: %s" % (len(FAILS), FAILS) if FAILS else "\nALL PASS")
sys.exit(1 if FAILS else 0)
