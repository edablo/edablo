#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2443 -- what a snapshot answered is never served as live data.
    python3 backend/scripts/test_scoped_cache.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.scripts.skip_policy import skip_import   # noqa: E402

try:
    from backend import permissions_fields as PF
    from backend import pg as PG
    from backend import router_aggregate as RA
    from backend import router_search as RS
    from backend import scoped_cache as SC
    from backend import snapshot_ctx as SX
except ImportError as e:
    skip_import("test_scoped_cache", e)

FAILS = []


def check(name, got, want=True):
    print(("  ok   " if got == want else "  FAIL ") + name + ("" if got == want else " -- got %r, want %r" % (got, want)))
    if got != want:
        FAILS.append(name)


clock = [1000.0]
SC.time = type("T", (), {"monotonic": staticmethod(lambda: clock[0])})


class in_snapshot:
    def __enter__(self):
        self.token = SX.set_snapshot_schema("snap_t_1")

    def __exit__(self, *a):
        SX.reset_snapshot_schema(self.token)


print("1. the cache")
c = SC.ScopedTTLCache("t", 10, maxsize=8)
c.put("k", "live")
with in_snapshot():
    check("a snapshot does not see the live entry", c.get("k"), None)
    c.put("k", "frozen")
check("live does not see the snapshot's", c.get("k"), "live")
clock[0] += 11
check("expired", c.get("k"), None)
for i in range(100):
    c.put(i, i)
check("bounded", len(c) <= 8)
check("the newest stays", c.get(99), 99)
c.put("n", None)
check("None is an answer, not a miss", c.get_or_load("n", lambda: "loaded"), None)


def boom():
    raise OSError("db")

try:
    c.get_or_load("x", boom)
    got = None
except OSError:
    got = c.get("x", "nothing kept")
check("a failed load is raised and not kept", got, "nothing kept")
c.put("p", 1)
with in_snapshot():
    c.put("p", 2)
    c.pop("p")
check("pop forgets live and snapshot", c.get("p"), None)
c.put("q", 1)
SC.clear_all()
check("clear_all", c.get("q"), None)

print("2. global search: a snapshot used to set everybody's table list for 5 minutes")
asked = []


class Cur:
    def execute(self, sql, params=()):
        asked.append(SX.get_snapshot_schema())

    def fetchall(self):
        return [(1, "old table" if SX.get_snapshot_schema() else "live table", 7, "Base")]


class Conn:
    cursor = staticmethod(Cur)

    def close(self):
        pass

RS.pg_connect = lambda *a, **k: Conn()
RS.primary_field = lambda cur, tid: (5, "Name")
with in_snapshot():
    check("snapshot", RS._load_schema([7])[0]["table_name"], "old table")
check("live right after", RS._load_schema([7])[0]["table_name"], "live table")
RS._load_schema([7])
check("and it still caches", len(asked), 2)

print("3. the field list behind the table-level setting")
PG_REAL = PG.pg_connect


class TACur(Cur):
    def fetchall(self):
        return [(1, None)] if SX.get_snapshot_schema() else [(1, None), (2, None)]


PG.pg_connect = lambda *a, **k: type("C", (), {"cursor": staticmethod(TACur), "close": lambda s: None})()
with in_snapshot():
    PF._table_fields_and_links(5)
check("a field newer than the snapshot is still hidden", len(PF._table_fields_and_links(5)), 2)
PG.pg_connect = PG_REAL

print("4. tab counts: previewing a role is not the owner")
me = {"tenant_id": "t", "user": {"role": "owner", "roles": ["owner"]}, "session": {"login": "o@x"}}
as_role = {**me, "session": {"login": "o@x", "view_as": ["role1"]}}
check("different key", RA._tab_count_reader_key(me) != RA._tab_count_reader_key(as_role))

print("5. a snapshot that cannot be opened refuses, it does not read live rows")
closed = []


class Broken:
    def cursor(self):
        raise OSError("gone")

    def close(self):
        closed.append(1)

with in_snapshot():
    try:
        PG._apply_snapshot_search_path(Broken())
        got = "live connection handed out"
    except OSError:
        got = "refused"
check("refused, connection closed", (got, closed), ("refused", [1]))
live = Broken()
check("outside a snapshot nothing changes", PG._apply_snapshot_search_path(live) is live)

print("FAILED: %d" % len(FAILS) if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
