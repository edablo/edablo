#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2430 point 4: pivot month ranges are real months; scopeRowIds become ints and are capped.
Run: python3 backend/scripts/test_t2430_pivot.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from fastapi import HTTPException  # noqa: E402
from backend import router_pivot as RP, router_chart as RC  # noqa: E402
from backend.tenant_ids import row_ids  # noqa: E402

FAILS = []


def check(name, cond):
    print(f"  {'ok  ' if cond else 'FAIL'} {name}")
    if not cond:
        FAILS.append(name)


m = RP._RANGE_RE["month"]
check("2020-01 and 2020-12 are months", bool(m.match("2020-01")) and bool(m.match("2020-12")))
check("2020-00, 2020-13, 2020-99 are not", not any(m.match(x) for x in ("2020-00", "2020-13", "2020-99")))
check("year range unchanged", bool(RP._RANGE_RE["year"].match("2020")))
check("ids are cast to int, junk dropped", row_ids(["1", 2, "x", None], 50000) == [1, 2])
try:
    row_ids(list(range(50001)), 50000)
    capped = False
except HTTPException as e:
    capped = e.status_code == 422
check("50001 ids -> 422", capped)
check("both routers declare the same group-row cap", RP._MAX_GROUP_ROWS == RC._MAX_GROUP_ROWS == 50000)
print("FAILED: %s" % FAILS if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
