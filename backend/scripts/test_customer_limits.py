#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_customer_limits.py -- T2273: POST /api/customers/limits,
# POST /api/customers/plan, GET /api/customers/plans.
#   python3 backend/scripts/test_customer_limits.py
# The endpoint functions are called directly with the registry writers replaced by
# recorders, so nothing reaches Baserow.
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402
from pydantic import ValidationError  # noqa: E402

from backend import plan_limits as pl  # noqa: E402
from backend import router_customers as rc  # noqa: E402

PASS = 0
FAIL = 0


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok  {name}")
    else:
        FAIL += 1
        print(f"FAIL  {name}")


def status(fn):
    try:
        fn()
    except HTTPException as exc:
        return exc.status_code
    return 200


# ---- fakes ----------------------------------------------------------------
MGMT = "edablo"
TENANTS = {"sandbox": {"limits": {"traffic_gb": 12}, "plan": "Start"}, MGMT: {}}
writes = []
plan_writes = []
PLANS = [{"id": 1, "name": "Start", "active": True, "limits": {}},
         {"id": 3, "name": "Pro", "active": True, "limits": {}}]

rc.effective_role = lambda cur: cur["role"]
rc.is_management_tenant = lambda t: t == MGMT
rc.get_tenant = lambda t: TENANTS.get(t)
rc.set_limit_overrides = lambda t, v: writes.append((t, dict(v))) or True
rc.set_plan = lambda t, p: plan_writes.append((t, p)) or True
rc.list_plans = lambda active_only=True: [p for p in PLANS if p["active"] or not active_only]

from backend import ai_budget  # noqa: E402
ai_budget.forget_limits = lambda: None

OWNER = {"role": "owner", "tenant_id": MGMT}
OTHER_OWNER = {"role": "owner", "tenant_id": "acme"}     # owner of a CLIENT tenant
EDITOR = {"role": "editor", "tenant_id": MGMT}


def limits(tid, body, who=OWNER):
    return rc.set_customer_limits_ep(rc.SetLimitsRequest(tenant_id=tid, limits=body), current=who)


def plan(tid, pid, who=OWNER):
    return rc.set_customer_plan_ep(rc.SetPlanRequest(tenant_id=tid, plan_id=pid), current=who)


print("\n-- validate_override --")
check("every LIMITS key has a spec", set(pl.LIMIT_SPEC) == set(pl.LIMITS))
check("null clears", pl.validate_override("traffic_gb", None) is None)
check("empty string clears", pl.validate_override("max_users", "  ") is None)
check("traffic keeps one decimal", pl.validate_override("traffic_gb", "12.34") == 12.3)
check("whole numbers stay ints", pl.validate_override("max_records", "50000") == 50000)
for key, bad in (("max_users", 0), ("ai_credits", -5), ("max_records", 2.5),
                 ("traffic_gb", "abc"), ("max_databases", True)):
    try:
        pl.validate_override(key, bad)
        check(f"{key}={bad!r} rejected", False)
    except ValueError:
        check(f"{key}={bad!r} rejected", True)
check("included_users may be 0", pl.validate_override("included_users", 0) == 0)
try:
    pl.validate_override("bogus", 1)
    check("unknown key raises KeyError", False)
except KeyError:
    check("unknown key raises KeyError", True)

print("\n-- POST /api/customers/limits --")
writes.clear()
r = limits("sandbox", {"traffic_gb": 12, "max_users": None})
check("owner of EDABLO saves", r["ok"] and writes == [("sandbox", {"traffic_gb": 12, "max_users": None})])
check("response carries the effective limits", r["limits"] == {"traffic_gb": 12})
writes.clear()
check("client-tenant owner -> 403", status(lambda: limits("sandbox", {"traffic_gb": 1}, OTHER_OWNER)) == 403)
check("non-owner -> 403", status(lambda: limits("sandbox", {"traffic_gb": 1}, EDITOR)) == 403)
check("unknown key -> 422", status(lambda: limits("sandbox", {"bogus": 1})) == 422)
check("bad value -> 422", status(lambda: limits("sandbox", {"max_users": 0})) == 422)
check("one bad key rejects the whole request (nothing written)",
      status(lambda: limits("sandbox", {"traffic_gb": 5, "bogus": 1})) == 422 and writes == [])
check("empty body -> 422", status(lambda: limits("sandbox", {})) == 422)
check("management tenant -> 400", status(lambda: limits(MGMT, {"traffic_gb": 1})) == 400)
check("unknown customer -> 404", status(lambda: limits("nope", {"traffic_gb": 1})) == 404)
try:
    rc.SetLimitsRequest(tenant_id="sandbox", limits={"traffic_gb": [1]})
    check("a non-scalar value is refused by the model", False)
except ValidationError:
    check("a non-scalar value is refused by the model", True)

print("\n-- plans --")
check("plans list is owner-only", status(lambda: rc.list_customer_plans_ep(current=EDITOR)) == 403)
check("plans list returns active plans", [p["id"] for p in rc.list_customer_plans_ep(current=OWNER)["plans"]] == [1, 3])
plan_writes.clear()
check("set an active plan", plan("sandbox", 3)["ok"] and plan_writes == [("sandbox", 3)])
check("null unlinks", plan("sandbox", None)["ok"] and plan_writes[-1] == ("sandbox", None))
PLANS.append({"id": 9, "name": "Old", "active": False, "limits": {}})
check("inactive plan -> 422", status(lambda: plan("sandbox", 9)) == 422)
check("unknown plan -> 422", status(lambda: plan("sandbox", 42)) == 422)
check("plan: non-owner -> 403", status(lambda: plan("sandbox", 1, EDITOR)) == 403)
check("plan: client-tenant owner -> 403", status(lambda: plan("sandbox", 1, OTHER_OWNER)) == 403)

print("\n-- overlay carries the raw halves --")


class Cur:
    def __init__(self, rows):
        self.rows = rows

    def execute(self, sql, *a):
        self.sql = sql

    def fetchall(self):
        return self.rows


keys = list(pl.LIMITS)
vals = []
for k in keys:
    vals += (["15", "10"] if k == "traffic_gb" else [None, "5"])
ov = pl.overlay(Cur([("sandbox", "Start", *vals, *([None] * len(pl.USAGE_FIELDS)), 1)]))["sandbox"]
check("plan_id surfaces", ov["plan_id"] == 1)
check("override and plan value kept apart",
      ov["overrides"]["traffic_gb"] == 15 and ov["plan_limits"]["traffic_gb"] == 10
      and ov["limits"]["traffic_gb"] == 15 and ov["overrides"]["max_users"] is None
      and ov["limits"]["max_users"] == 5)

print(f"\n{PASS} passed, {FAIL} failed")
sys.exit(1 if FAIL else 0)
