#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_snapshot_scope.py -- T2429: the X-EDABLO-Snapshot header.
# Before the fix the middleware accepted any READY snapshot of ANY tenant and
# asked nothing about the caller: role1 of tenant A could read tenant B's
# frozen rows and metadata, a POST answered 423 (existence oracle), and a
# snapshot read filled the per-table caches that live requests read.
#
#   a. snapshot_info: own tenant -> info; other tenant / unknown / bad name /
#      no tenant -> None (same answer, no oracle);
#   b. _snapshot_access with the REAL principal shape and the real gates
#      (can_admin_workspace, effective_role): owner ok, designer ok, owner with
#      several roles ok, role1 forbidden, View-As never widens, recovery
#      sandbox owner-only, other tenant ignored, no session ignored;
#   c. the middleware itself (ASGI): ok -> schema set for the app and reset
#      after; POST in a valid own snapshot -> 423; POST with another tenant's
#      snapshot -> passes through on live, no 423; forbidden -> 403 readable;
#      /api/snapshots never redirected;
#   d. router_stat: in snapshot mode _ROW_CACHE is neither read nor written,
#      _fetch_all goes straight to the snapshot read; outside it, unchanged;
#   e. the multi-source tile's workers see the snapshot contextvar;
#      sources/formula caps -> 400;
#   f. snapshot_manager: two plans in one second get different names;
#      start_snapshot refuses while a copy of the tenant is 'creating'.
#
# No database: the registry, the principal and the PG reads are faked.
#
#   python3 backend/scripts/test_snapshot_scope.py
import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402

from backend import snapshot_manager as sm  # noqa: E402
from backend import main as M  # noqa: E402
from backend import deps  # noqa: E402
from backend import router_stat as rs  # noqa: E402
from backend.snapshot_ctx import get_snapshot_schema, set_snapshot_schema, reset_snapshot_schema  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ((" -- " + str(detail)) if (detail and not cond) else ""))
    if not cond:
        FAILS.append(name)


SNAP_A = "snap_sandbox_20261217_120000_abc123"
SNAP_A_REC = "snap_sandbox_rec_20261217"
SNAP_B = "snap_democatering_20261217_120000_def456"
REGISTRY = {SNAP_A: ("sandbox", "snapshot"), SNAP_A_REC: ("sandbox", "recovery"),
            SNAP_B: ("demo-catering", "snapshot")}
sm._snapshot_registry = lambda: REGISTRY

# ---- a. snapshot_info -------------------------------------------------------
check("a. own snapshot -> info", sm.snapshot_info(SNAP_A, "sandbox") == {"kind": "snapshot"})
check("a. other tenant's snapshot -> None", sm.snapshot_info(SNAP_B, "sandbox") is None)
check("a. unknown name -> None", sm.snapshot_info("snap_sandbox_nope", "sandbox") is None)
check("a. bad name -> None", sm.snapshot_info("public; drop", "sandbox") is None)
check("a. no tenant -> None", sm.snapshot_info(SNAP_A, None) is None)
check("a. valid_snapshot_schema needs the tenant", sm.valid_snapshot_schema(SNAP_A, "sandbox")
      and not sm.valid_snapshot_schema(SNAP_B, "sandbox"))


# ---- b. _snapshot_access ----------------------------------------------------
def principal(roles, designer=False, tenant="sandbox", view_as=None):
    sess = {"tenant_id": tenant}
    if view_as:
        sess["view_as"] = view_as
    return {"user": {"email": "x@example.test", "roles": roles, "designer": designer},
            "session": sess, "role": roles[0] if roles else None, "tenant_id": tenant,
            "read_draft": False}


WHO = {"p": None}


def fake_gcu(request):
    if WHO["p"] is None:
        raise HTTPException(401, "Unauthorized")
    return WHO["p"]


deps.get_current_user = fake_gcu


def scope(method="GET", path="/api/baserow/rows", schema=SNAP_A):
    h = [(b"host", b"dev.example.com")]
    if schema:
        h.append((b"x-edablo-snapshot", schema.encode()))
    return {"type": "http", "method": method, "path": path, "headers": h,
            "query_string": b"", "scheme": "https", "server": ("dev.example.com", 443)}


def access(p, schema=SNAP_A):
    WHO["p"] = p
    return M._snapshot_access(scope(schema=schema), schema)


check("b. owner -> ok", access(principal(["owner"])) == "ok")
check("b. designer (role1 + capability) -> ok", access(principal(["role1"], designer=True)) == "ok")
check("b. owner among several roles -> ok", access(principal(["role2", "owner", "role1"])) == "ok")
check("b. role1 -> forbidden", access(principal(["role1"])) == "forbidden")
check("b. several plain roles -> forbidden", access(principal(["role1", "role2"])) == "forbidden")
check("b. owner previewing role1 (View-As) is still the owner -> ok",
      access(principal(["owner"], view_as=["role1"])) == "ok")
check("b. recovery sandbox: owner -> ok", access(principal(["owner"]), SNAP_A_REC) == "ok")
check("b. recovery sandbox: designer -> forbidden",
      access(principal(["role1"], designer=True), SNAP_A_REC) == "forbidden")
check("b. other tenant's snapshot, even as owner -> ignored (None)", access(principal(["owner"]), SNAP_B) is None)
check("b. role1 + other tenant's snapshot -> None, not forbidden (no oracle)",
      access(principal(["role1"]), SNAP_B) is None)
check("b. no session -> ignored (None)", access(None) is None)
check("b. garbage header never reaches auth", M._snapshot_access(scope(schema="x"), "x") is None)


# ---- c. the middleware ------------------------------------------------------
async def run_mw(p, method="GET", path="/api/baserow/rows", schema=SNAP_A):
    WHO["p"] = p
    seen = {}

    async def app(sc, receive, send):
        seen["schema"] = get_snapshot_schema()
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"{}"})

    out = {"status": None, "body": b""}

    async def send(msg):
        if msg["type"] == "http.response.start":
            out["status"] = msg["status"]
        elif msg["type"] == "http.response.body":
            out["body"] += msg.get("body", b"")

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    await M._SnapshotMiddleware(app)(scope(method, path, schema), receive, send)
    out["schema"] = seen.get("schema", "APP NOT CALLED")
    out["after"] = get_snapshot_schema()
    return out


r = asyncio.run(run_mw(principal(["owner"])))
check("c. owner GET -> app runs in the snapshot", r["status"] == 200 and r["schema"] == SNAP_A, r)
check("c. contextvar reset after the request", r["after"] is None, r)
r = asyncio.run(run_mw(principal(["owner"]), method="POST"))
check("c. owner POST in own snapshot -> 423", r["status"] == 423 and r["schema"] == "APP NOT CALLED", r)
r = asyncio.run(run_mw(principal(["owner"]), method="POST", schema=SNAP_B))
check("c. POST with another tenant's snapshot -> no 423, runs on live", r["status"] == 200 and r["schema"] is None, r)
r = asyncio.run(run_mw(principal(["role1"])))
check("c. role1 GET own snapshot -> 403", r["status"] == 403 and r["schema"] == "APP NOT CALLED", r)
check("c. 403 is readable", b"owner or the designer" in r["body"], r["body"])
r = asyncio.run(run_mw(principal(["role1"]), schema=SNAP_B))
check("c. role1 GET other tenant's snapshot -> live, as if it did not exist", r["status"] == 200 and r["schema"] is None, r)
r = asyncio.run(run_mw(None))
check("c. no session -> live (the endpoint does its own 401)", r["status"] == 200 and r["schema"] is None, r)
r = asyncio.run(run_mw(principal(["owner"]), path="/api/snapshots/"))
check("c. /api/snapshots never redirected", r["schema"] is None, r)

# ---- d. router_stat caches ---------------------------------------------------
rs._ROW_CACHE.clear()
rs._cache_set("777", [{"id": 1, "live": True}])
tok = set_snapshot_schema(SNAP_A)
try:
    check("d. snapshot mode does not READ the live row cache", rs._cache_get("777") is None)
    rs._cache_set("777", [{"id": 1, "frozen": True}])
    rs._fetch_all_pg = lambda tid: [{"id": 9, "frozen": True}]
    got = rs._fetch_all("777")
    check("d. _fetch_all in snapshot mode reads the snapshot directly", got == [{"id": 9, "frozen": True}], got)
finally:
    reset_snapshot_schema(tok)
check("d. snapshot mode did not WRITE the live row cache", rs._ROW_CACHE.get("777") == [{"id": 1, "live": True}],
      rs._ROW_CACHE.get("777"))
check("d. live mode still uses the cache", rs._cache_get("777") == [{"id": 1, "live": True}])

# ---- e. multi-source tile ----------------------------------------------------
rs._perm_is_widget_accessible = lambda current, p, w: True
rs._perm_field_blocked = lambda current, tid: set()
rs._compute_source = lambda src, tenant, blocked_cols=None, current=None, exempt=None: (
    100 if get_snapshot_schema() == SNAP_A else 1)
body = {"sources": {"A": {}, "B": {}, "C": {}, "D": {}, "E": {}}, "formula": "A+B+C+D+E"}
tok = set_snapshot_schema(SNAP_A)
try:
    v = json.loads(rs.get_stat_multi(body, principal(["owner"])).body)["value"]
finally:
    reset_snapshot_schema(tok)
check("e. every worker of a multi tile sees the snapshot", v == 500, v)
v = json.loads(rs.get_stat_multi(body, principal(["owner"])).body)["value"]
check("e. outside a snapshot the workers read live", v == 5, v)
try:
    rs.get_stat_multi({"sources": {f"S{i}": {} for i in range(27)}, "formula": "A"}, principal(["owner"]))
    check("e. 27 sources -> 400", False)
except HTTPException as e:
    check("e. 27 sources -> 400", e.status_code == 400, e.detail)
try:
    rs.get_stat_multi({"sources": {"A": {}}, "formula": "A+" * 300}, principal(["owner"]))
    check("e. 600-char formula -> 400", False)
except HTTPException as e:
    check("e. 600-char formula -> 400", e.status_code == 400, e.detail)

# ---- f. snapshot_manager create ---------------------------------------------
import backend.tenant_manager as tm  # noqa: E402
tm.tenant_app_ids = lambda t: [272]
n1 = sm._plan_snapshot("sandbox")[1]
n2 = sm._plan_snapshot("sandbox")[1]
check("f. two plans in the same second differ", n1 != n2, (n1, n2))
check("f. the name passes the schema guard", bool(sm.SNAPSHOT_SCHEMA_RE.match(n1)), n1)


class FakeCur:
    def __init__(self, busy):
        self.busy, self.sql, self.last = busy, [], None

    def execute(self, q, args=None):
        self.sql.append(q)
        self.last = q

    def fetchone(self):
        if "count(*)" in self.last:      # T2404: the parallel-copy and manual-snapshot caps
            return (0,)
        if "status = 'creating'" in self.last:
            return (1,) if self.busy else None
        return (1, "sandbox", "s", "", None, "", 272, 0, 0, "creating", False)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeConn:
    def __init__(self, cur):
        self.c = cur

    def cursor(self):
        return self.c

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def close(self):
        pass


sm._REGISTRY_READY = True
busy_cur = FakeCur(True)
sm._conn = lambda: FakeConn(busy_cur)
try:
    sm.start_snapshot("sandbox", "x", "me")
    check("f. second create while one is 'creating' -> refused", False)
except sm.SnapshotBusy as e:
    check("f. second create while one is 'creating' -> refused (readable ValueError)",
          isinstance(e, ValueError) and "already being created" in str(e))
check("f. the check runs under a per-tenant advisory lock",
      any("pg_advisory_xact_lock" in q for q in busy_cur.sql), busy_cur.sql)
check("f. nothing inserted when busy", not any("INSERT" in q for q in busy_cur.sql))
started = []
sm.threading.Thread = lambda target, daemon, args: type("T", (), {"start": lambda self: started.append(args)})()
free_cur = FakeCur(False)
sm._conn = lambda: FakeConn(free_cur)
row = sm.start_snapshot("sandbox", "x", "me")
check("f. free tenant -> row inserted and the job started",
      any("INSERT" in q for q in free_cur.sql) and len(started) == 1 and row["status"] == "creating", (free_cur.sql, row))

print()
if FAILS:
    print(f"FAILED {len(FAILS)}: {FAILS}")
    sys.exit(1)
print("ALL PASS")
