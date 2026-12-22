#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2443 -- an admin act leaves a trace; secrets do not.
    python3 backend/scripts/test_admin_audit.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.scripts.skip_policy import skip_import   # noqa: E402

try:
    from fastapi import APIRouter, Body, Depends, FastAPI, HTTPException, Request
    from fastapi.testclient import TestClient
    from pydantic import BaseModel
    from backend import admin_audit as AA
    from backend import router_customers, router_interface_publish, router_provision   # noqa: F401 -- importing IS the check
    from backend import router_roles, router_snapshot, router_table_access             # noqa: F401
except ImportError as e:
    skip_import("test_admin_audit", e)

FAILS = []


def check(name, got, want=True):
    print(("  ok   " if got == want else "  FAIL ") + name + ("" if got == want else " -- got %r, want %r" % (got, want)))
    if got != want:
        FAILS.append(name)


log = []
AA.log_change = lambda action, tid, rid, changes, current=None: log.append(
    (action, changes, current and current["session"]["login"]))


def who(request: Request):
    return AA.remember_caller(request, {"tenant_id": "t", "session": {"login": "o@x"},
                                        "user": {"roles": ["owner", "role1"]}})


class Req(BaseModel):
    email: str
    password: str = ""
    roles: list = []
    limit: int | None = None


acts = AA.audited_routes(
    change=AA.admin_act("user.role", "email", "roles", "limit"),
    remove=AA.admin_act("snapshot.delete"),
    quiet=None,
    same=AA.admin_act("sidebar.save"),
    logo=AA.admin_act("sidebar.logo_set", "variant=light"))
r = APIRouter(route_class=acts)


@r.post("/change")
def change(req: Req, current=Depends(who)):
    if req.email == "bad":
        raise HTTPException(409, "no")
    return {"ok": True}


@r.delete("/snap/{snap_id}")
def remove(snap_id: int, current=Depends(who)):
    return {"ok": True}


@r.post("/quiet")
def quiet(body: dict = Body(...), current=Depends(who)):
    return body


@r.put("/same")
def same(request: Request, body: dict = Body(...), current=Depends(who)):
    if AA.unchanged({"a": 1, "_rev": 3}, body):
        AA.skip_audit(request)
    return {"ok": True}


@r.post("/logo")
def logo(variant: str = "light", current=Depends(who)):
    return {"ok": True}


@r.get("/read")
def read():
    return {}


app = FastAPI()
app.include_router(r, prefix="/api")        # include_router builds the routes again
c = TestClient(app)


def call(method, path, **kw):
    log.clear()
    return c.request(method, "/api" + path, **kw).status_code, list(log)


check("recorded, without the password",
      call("POST", "/change", json={"email": "a@x", "password": "s3cret", "roles": ["role1", "role2"]}),
      (200, [("user.role", {"email": "a@x", "roles": '["role1", "role2"]'}, "o@x")]))
check("a cleared value is recorded", call("POST", "/change", json={"email": "a@x", "limit": None})[1][0][1],
      {"email": "a@x", "limit": None})
check("a refused act is not", call("POST", "/change", json={"email": "bad"}), (409, []))
check("a malformed body is not", call("POST", "/change", json={"x": 1}), (422, []))
check("the number in the path", call("DELETE", "/snap/7"), (200, [("snapshot.delete", {"snap_id": "7"}, "o@x")]))
check("declared as silent", call("POST", "/quiet", json={"a": 1}), (200, []))
check("a save without a change writes nothing (revision stamp ignored)", call("PUT", "/same", json={"a": 1, "_rev": 9}), (200, []))
check("a save with a change is recorded", call("PUT", "/same", json={"a": 2})[1][0][0], "sidebar.save")
check("a first save (nothing stored) is a change", AA.unchanged({}, {"a": 1}), False)
# T2417 follow-up: the logo variant is a QUERY parameter, and light is the default
check("a query-parameter field is recorded", call("POST", "/logo?variant=dark")[1],
      [("sidebar.logo_set", {"variant": "dark"}, "o@x")])
check("its default is named when the query leaves it out", call("POST", "/logo")[1],
      [("sidebar.logo_set", {"variant": "light"}, "o@x")])
check("reading is not recorded", call("GET", "/read"), (200, []))
check("a long value is cut", len(call("POST", "/change", json={"email": "x" * 5000})[1][0][1]["email"]), 300)

try:
    @r.put("/forgotten")
    def forgotten():
        return {}
    got = "accepted"
except RuntimeError as e:
    got = "forgotten" in str(e)
check("an undeclared writing route stops the program", got)

named = {f for act in AA.PROVISION_ACTS.values() if act for f in act.__closure__[1].cell_contents
         if isinstance(f, str)}
check("no secret among the recorded fields", {f for f in named if "pass" in f or "token" in f}, set())

print("FAILED: %d" % len(FAILS) if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
