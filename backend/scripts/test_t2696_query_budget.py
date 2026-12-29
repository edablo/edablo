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
@Q.answers_when_stopped()
def decorated():
    raise QueryCanceled()


chk("a statement stopped anywhere in a decorated calculation is a 503", status(decorated) == 503)

# the footer and the pivot, over a database that stops the statements holding `stop`
from backend import router_aggregate as RA, router_pivot as RP   # noqa: E402


class Db(Cur):
    stop = ""

    def cursor(self):
        return self

    def execute(self, sql, params=None):
        if self.stop in sql:
            raise QueryCanceled()

    def fetchone(self):
        return [0]

    def fetchall(self):
        return []

    def rollback(self):
        pass

    close = rollback


for mod in (RA, RP):
    mod.require_table_read = mod.require_table_in_tenant = lambda *a: 5
    mod.require_table_reachable = mod.reject_blocked_filter_fields = lambda *a, **k: None
    mod._perm_is_widget_accessible = lambda *a, **k: True
    mod.field_catalog = lambda *a: [(1, "A", "numberfield")]
    mod._perm_field_blocked = mod._perm_hidden_cols = lambda *a: set()
    mod.scoped_where = lambda *a, **k: ("", [])
    mod.widget_config_filter_keys = lambda *a: set()
RA._pg = RP.pg_connect = Db


def footer(stop, agg=()):
    Db.stop = stop
    body = {"aggregations": [{"fieldId": "field_1", "aggType": a} for a in agg]}
    return status(lambda: RA.aggregate_table("5", body, current={"tenant_id": "t"}))


def pivot(stop):
    Db.stop = stop
    body = {"rows": {"fieldId": "field_1"}, "metrics": [{"agg": "count"}]}
    return status(lambda: RP._pivot_aggregate("5", body, {"tenant_id": "t"}, None))


chk("footer: a stopped row count is a 503", footer("COUNT(*)") == 503)
chk("footer: a stopped column total is a 503", footer('COUNT("field_1")', ["filled"]) == 503)
chk("pivot: a stopped matrix is a 503", pivot("GROUP BY") == 503)
chk("pivot: a stopped grand total is a 503", pivot("SELECT COUNT") == 503)

for f in ("router_aggregate.py", "router_pivot.py"):
    src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), f)).read()
    chk(f + " uses it", "TimeBudget(cur)" in src or "limited_cursor(conn)" in src)

sys.exit(1 if FAIL else 0)
