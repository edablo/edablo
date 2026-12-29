#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2696 -- the statements of one totals request share one time limit."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from fastapi import HTTPException                               # noqa: E402
from psycopg2.errors import QueryCanceled                       # noqa: E402
from backend import query_budget as Q                           # noqa: E402

FAIL = 0


def chk(label, cond, detail=""):
    global FAIL
    FAIL += 0 if cond else 1
    print(("PASS  " if cond else "FAIL  ") + label + ("" if cond else "  " + str(detail)))


class Cur:
    def __init__(self):
        self.sql = []

    def execute(self, sql, params=None):
        self.sql.append((sql, params))


def status(fn):
    try:
        fn()
    except HTTPException as e:
        return e.status_code


cur = Cur()
b = Q.TimeBudget(cur, 10)
b.arm()
time.sleep(0.02)
b.arm()
left = [p[0] for s, p in cur.sql]
chk("each statement gets what is left, for this transaction only",
    all("SET LOCAL statement_timeout" in s for s, _p in cur.sql) and 9000 < left[1] < left[0] <= 10001, cur.sql)
chk("nothing left is a 503", status(Q.TimeBudget(Cur(), 0).arm) == 503)


def stopped():
    with Q.TimeBudget(Cur(), 5).limit():
        raise QueryCanceled()


chk("a stopped statement is a 503", status(stopped) == 503)
for f in ("router_aggregate.py", "router_pivot.py"):
    src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), f)).read()
    chk(f + " uses it", "TimeBudget(cur)" in src or "limited_cursor(conn)" in src)

sys.exit(1 if FAIL else 0)
