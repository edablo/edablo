#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_plan_limits.py -- T723 S4: override > plan > legacy.
#   python3 backend/scripts/test_plan_limits.py
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from backend import plan_limits as pl  # noqa: E402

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


print("\n-- resolve --")
check("override wins", pl.resolve(5, 2, 1) == 5)
check("empty override -> plan", pl.resolve(None, 2, 1) == 2 and pl.resolve("", "2", 1) == 2)
check("no override, no plan -> legacy", pl.resolve(None, None, 3) == 3)
check("nothing recorded -> None, never 0", pl.resolve(None, None) is None)
check("an explicit 0 override is a real value", pl.resolve(0, 5) == 0)
check("Baserow decimals come back as strings", pl.resolve("20.0", None) == 20 and pl.resolve("2.5", None) == 2.5)
check("garbage is ignored, not a crash", pl.resolve("abc", 4) == 4)


class Cur:
    def __init__(self, rows):
        self.rows, self.sql = rows, None

    def execute(self, sql, *a):
        self.sql = sql

    def fetchall(self):
        return self.rows


keys = list(pl.LIMITS)
def row(tid, plan, pairs):
    vals = []
    for k in keys:
        o, p = pairs.get(k, (None, None))
        vals += [o, p]
    usage = [None] * len(pl.USAGE_FIELDS)
    usage[list(pl.USAGE_FIELDS).index("records_total")] = "41000"
    return (tid, plan, *vals, *usage)

print("\n-- overlay --")
cur = Cur([row("northwind", "Start", {"max_records": (None, "50000"), "max_databases": ("3", "1")}),
           row("acme", None, {}), row("", None, {})])
ov = pl.overlay(cur)
check("one query, joined through the plan relation",
      pl.PLAN_REL in cur.sql and pl.P_TBL in cur.sql and "DISTINCT ON" in cur.sql)
check("plan name surfaces", ov["northwind"]["plan"] == "Start")
check("plan value used when no override", ov["northwind"]["limits"]["max_records"] == 50000)
check("override beats the plan", ov["northwind"]["limits"]["max_databases"] == 3)
check("no plan, no override -> None (tenant_manager falls back to legacy)",
      ov["acme"]["plan"] is None and ov["acme"]["limits"]["max_databases"] is None)
check("rows without tenant_id are skipped", "" not in ov)
check("latest measurement rides along, as numbers",
      ov["northwind"]["usage"]["records_total"] == 41000 and ov["northwind"]["usage"]["webhooks"] is None)

print("\n-- lock sets --")
check("usage columns are value-locked", pl.REGISTRY_VALUE_LOCKED == {int(c.split('_')[1]) for c in pl.USAGE_FIELDS.values()})
check("plan link + overrides are code-read but NOT value-locked",
      15822 in pl.REGISTRY_CODE_READ and 15829 in pl.REGISTRY_CODE_READ
      and not ({15822, 15829} & pl.REGISTRY_VALUE_LOCKED))
check("Plans: limits + prices + name/active are code-read",
      {15811, 15812, 15813, 15819, 15821} <= pl.PLANS_CODE_READ)

print(f"\n{PASS} passed, {FAIL} failed")
sys.exit(1 if FAIL else 0)
