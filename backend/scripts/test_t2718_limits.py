#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_t2718_limits.py -- exports and global search take turns, search has a time limit.

Run: python3 backend/scripts/test_t2718_limits.py
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException                        # noqa: E402
from psycopg2.errors import QueryCanceled                # noqa: E402
from backend import main                                 # noqa: E402
from backend import router_search as RS                  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(f"  {'ok  ' if cond else 'FAIL'} {name} {'' if cond else detail}")
    if not cond:
        FAILS.append(name)


gated = {r.path for r in main.app.routes for d in getattr(r, "dependencies", [])
         if getattr(d.dependency, "__module__", "") == "backend.turn_gates"}
for path in ("/api/export/table", "/api/search"):
    check("takes turns: " + path, path in gated)


class Conn:
    rolled = 0

    def rollback(self):
        Conn.rolled += 1


class Cur:
    connection = Conn()

    def __init__(self, error):
        self.error = error

    def execute(self, *a):
        raise self.error


try:
    got = RS._search_one(Cur(QueryCanceled()), 1, "field_1", "abc")
except HTTPException as e:
    got = e.status_code
check("a stopped search answers 503", got == 503, got)
got = RS._search_one(Cur(ValueError()), 1, "field_1", "abc")
check("a table that cannot be searched leaves the next ones working", got == [] and Conn.rolled == 1, (got, Conn.rolled))

if FAILS:
    print(f"FAIL test_t2718_limits: {len(FAILS)} failed")
    sys.exit(1)
print("PASS test_t2718_limits")
