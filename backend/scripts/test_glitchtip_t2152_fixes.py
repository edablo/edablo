#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2152 S-34: a GlitchTip issue fixed in code.
 295  router_chart._agg_sql(non-count agg, no value field) was `str + None` -> 500;
      now a 400.
Run: python3 backend/scripts/test_glitchtip_t2152_fixes.py"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from fastapi import HTTPException
from backend import router_chart as c

fails = 0
def ok(n, cond):
    global fails
    print(("  ok  " if cond else "FAIL  ") + n); fails += 0 if cond else 1

for agg in ("distinct", "sum", "avg", "min", "max", "median"):
    try:
        c._agg_sql(agg, None); ok("agg %s without field -> 400" % agg, False)
    except HTTPException as e:
        ok("agg %s without field -> 400" % agg, e.status_code == 400)
ok("count needs no field", c._agg_sql("count", None) == "COUNT(*)")
ok("sum with a field is unchanged", c._agg_sql("sum", 'q') == "COALESCE(SUM(q::numeric), 0)")

print("test_glitchtip_t2152_fixes: " + ("%d FAILED" % fails if fails else "all assertions passed"))
sys.exit(1 if fails else 0)
