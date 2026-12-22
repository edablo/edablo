#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_usage_alerts.py -- T723 S7: 80/100% levels, one message per crossing.
#   python3 backend/scripts/test_usage_alerts.py
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from backend import usage_alerts as ua  # noqa: E402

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


L = {"max_records": 50000, "max_storage_gb": 20, "max_users": 5, "ai_credits": 1000,
     "traffic_gb": 10, "max_databases": 1}
U = {"records_total": 41000, "storage_files_mb": 15000, "storage_db_mb": 5000,
     "users_total": 3, "ai_credits_mtd": 1200, "traffic_mb_mtd": 100, "databases": 1}
lv = {a["key"]: a for a in ua.levels(U, L)}
check("82% records -> 80 level", lv["records"]["level"] == 80 and lv["records"]["pct"] == 82)
check("storage = files + DB, in GB: 20 of 20 -> 100", lv["storage"]["level"] == 100)
check("over the limit is 100 too (120%)", lv["ai"]["level"] == 100 and lv["ai"]["pct"] == 120)
check("60% users -> no alert", "users" not in lv)
check("traffic under 80% -> no alert", "traffic" not in lv)
check("databases never alert (enforced in code; 1 of 1 is normal)", "databases" not in lv)
check("no limit recorded -> no alert", ua.levels(U, {}) == [])
check("no measurement -> no alert", ua.levels({}, L) == [])
check("a zero / garbage limit is ignored", ua.levels(U, {"max_records": 0, "max_users": "x"}) == [])

print("\n-- one message per crossing --")
send, st = ua.rises({}, ua.levels(U, L))
check("first time: every level present is a rise", {a["key"] for a in send} == {"records", "storage", "ai"})
send2, st2 = ua.rises(st, ua.levels(U, L))
check("same levels next hour: silent", send2 == [] and st2 == st)
U2 = dict(U, records_total=50000)
send3, st3 = ua.rises(st2, ua.levels(U2, L))
check("80 -> 100 is a rise", [a["key"] for a in send3] == ["records"] and st3["records"] == 100)
U3 = dict(U, records_total=10000, ai_credits_mtd=10, storage_files_mb=0)
send4, st4 = ua.rises(st3, ua.levels(U3, L))
check("falling back is silent and re-arms", send4 == [] and st4 == {})
send5, _ = ua.rises(st4, ua.levels(U, L))
check("...so the next crossing alerts again", {a["key"] for a in send5} == {"records", "storage", "ai"})

print("\n-- message --")
msg = ua.message([("northwind", "Northwind", send)])
check("names the customer and the numbers", "Northwind (northwind)" in msg and "41000 / 50000 (82%)" in msg)
check("says nothing is blocked", "nic nie jest blokowane" in msg)

print("\n-- T723 S8: meters for the customer's Usage page --")
ms = {m["key"]: m for m in ua.meters(dict(U, databases=1), dict(L, max_databases=1))}
check("every shown metric is present, in order",
      [m["key"] for m in ua.meters(U, L)] == ["records", "storage", "users", "ai", "traffic", "databases"])
check("a meter under 80% is still drawn (level 0, pct set)",
      ms["users"]["level"] == 0 and ms["users"]["pct"] == 60)
check("databases 1 of 1 is full but not a warning", ms["databases"]["level"] == 0 and ms["databases"]["pct"] == 100)
over = {m["key"]: m for m in ua.meters(dict(U, databases=2), dict(L, max_databases=1))}
check("databases over the limit is red", over["databases"]["level"] == 100)
check("meters agree with levels on what is >= 80",
      {k for k, m in ms.items() if m["level"] and k != "databases"} == {a["key"] for a in ua.levels(U, L)})
nolim = {m["key"]: m for m in ua.meters(U, {})}
check("no limit -> limit/pct None, used still shown",
      nolim["records"]["limit"] is None and nolim["records"]["pct"] is None and nolim["records"]["used"] == 41000)
check("no measurement -> used None", all(m["used"] is None for m in ua.meters({}, L)))

print(f"\n{PASS} passed, {FAIL} failed")
sys.exit(1 if FAIL else 0)
