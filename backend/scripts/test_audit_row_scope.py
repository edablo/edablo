#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_audit_row_scope.py -- T2147 (audit 2026-11-04, S-16): a
record's history stops at the row boundary.

The hole this closes. GET /api/audit/record checked the tenant and the TABLE
(T1953) and then read panel.audit_log -- and, since T1980, Baserow's
database_rowhistory -- for whatever row id the caller named. A history is the
row's content over time, so a role whose row_scope rule hides a row could read
every value it ever held. GET /api/audit/tables (the activity stream) had the
same shape across whole tables. Neither module names `database_table_`, so
check_row_scope_coverage could not see them (that half is pinned by the gate's
own register; its negative control is in the commit message).

What this pins:
  1. /record: a row outside the caller's scope -> 404 BEFORE the database is
     opened; a row inside it, and a caller with no rule, proceed; a boundary
     that cannot read its rule -> 503.
  2. /tables: the scope is INSIDE the WHERE that both COUNT and the page use;
     a scoped table with no visible row contributes nothing; nothing left ->
     FALSE (an empty stream, never an unscoped one); unreadable rule -> 503.
Negative controls are marked NEG / CONTROL.

    python3 backend/scripts/test_audit_row_scope.py
"""
import json
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402

try:
    from fastapi import HTTPException
    from backend import baserow_rows_common as C
    from backend import router_audit as RA
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_audit_row_scope", e)

FAILS = []


def check(name, got, want):
    ok = got == want
    print(("  ok   " if ok else "  FAIL ") + name + ("" if ok else " -- got %r, want %r" % (got, want)))
    if not ok:
        FAILS.append(name)


USER = {"tenant_id": "t_test", "user": {"roles": ["role1"]}}
SCOPE = {}            # table id -> set of row ids, absent = no rule (None)
RAISES = [False]
OPENED = []


def fake_scope_ids(tid, current):
    if RAISES[0]:
        raise OSError("row_scope.json unreadable")
    return SCOPE.get(int(tid))


C._row_scope_ids = fake_scope_ids      # what _require_rows_in_scope asks
RA._row_scope_ids = fake_scope_ids     # what the stream asks
RA.require_table_in_tenant = lambda tid, tenant: None
RA.require_table_reachable = lambda user, tid: None
RA.purge_old = lambda: None
RA.blocked_cols_for_request = lambda user, tid: set()
RA._preview_roles = lambda user: None


class Cur:
    def __init__(self):
        self.sql = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=None):
        self.sql.append((" ".join(str(sql).split()), list(params or [])))

    def fetchall(self):
        return []

    def fetchone(self):
        return [0]


class Conn:
    def __init__(self):
        self.cur = Cur()

    def cursor(self):
        return self.cur

    def close(self):
        pass

    def rollback(self):
        pass


def fake_connect(**kw):
    c = Conn()
    OPENED.append(c)
    return c


RA.pg_connect = fake_connect
RA._rh.read_row_history = lambda cur, t, r: []


def record(row_id, table_id=10):
    del OPENED[:]
    try:
        RA.get_record_history(table_id=table_id, row_id=row_id, limit=50, offset=0, _user=USER)
        return 200, len(OPENED)
    except HTTPException as e:
        return e.status_code, len(OPENED)


print("[1] GET /api/audit/record")
SCOPE[10] = {1, 2}
check("a row inside the caller's scope is served", record(1), (200, 1))
check("NEG: a row outside it -> 404, and the database is never opened", record(3), (404, 0))
SCOPE.clear()
check("CONTROL: the same row for a caller with NO rule on the table is served", record(3), (200, 1))
SCOPE[10] = set()
check("NEG: a rule that admits no row -> 404 for every id", record(1), (404, 0))
RAISES[0] = True
check("NEG fail-closed: the rule will not read -> 503, never the history", record(1), (503, 0))
RAISES[0] = False
SCOPE.clear()

print("[2] the stream's table clause (pure)")
check("no rule anywhere: one ANY over the tables",
      RA._stream_table_clause([10, 11], {}), ("(table_id = ANY(%s))", [[10, 11]]))
check("a scoped table carries its own row list",
      RA._stream_table_clause([10], {11: [5, 6]}),
      ("(table_id = ANY(%s) OR (table_id = %s AND row_id = ANY(%s)))", [[10], 11, [5, 6]]))
check("NEG: a scoped table with NO visible row contributes nothing",
      RA._stream_table_clause([10], {11: []}), ("(table_id = ANY(%s))", [[10]]))
check("NEG: nothing left -> FALSE, not an unscoped stream",
      RA._stream_table_clause([], {11: []}), ("FALSE", []))

print("[3] GET /api/audit/tables")


def stream(ids):
    del OPENED[:]
    try:
        r = RA.get_tables_activity(ids=ids, since=None, limit=50, offset=0, _user=USER)
        return 200, OPENED[0].cur.sql, json.loads(r.body)
    except HTTPException as e:
        return e.status_code, [], None


SCOPE[11] = {5, 6}
code, sql, body = stream("10,11")
count_sql, count_params = sql[0]
page_sql, page_params = sql[1]
want = "(table_id = ANY(%s) OR (table_id = %s AND row_id = ANY(%s)))"
check("the scope is in the COUNT's WHERE", (code, want in count_sql), (200, True))
check("...and in the page's WHERE (total and page describe one list)", want in page_sql, True)
check("params: tenant, open tables, scoped table + its rows, actions",
      count_params[:4], ["t_test", [10], 11, [5, 6]])
check("the page query carries the same params plus limit/offset",
      page_params[:4] == count_params[:4] and page_params[-2:] == [50, 0], True)
SCOPE[10] = set()
SCOPE[11] = set()
code, sql, body = stream("10,11")
check("NEG: every table scoped to nothing -> WHERE ... FALSE, empty stream",
      (code, "AND FALSE AND" in sql[0][0], body["entries"], body["total"]), (200, True, [], 0))
SCOPE.clear()
code, sql, body = stream("10,11")
check("CONTROL: no rule -> the unscoped clause, as before",
      (code, "AND (table_id = ANY(%s)) AND action" in sql[0][0], sql[0][1][:2]), (200, True, ["t_test", [10, 11]]))
RAISES[0] = True
check("NEG fail-closed: the rule will not read -> 503, never the stream", stream("10,11")[0], 503)
RAISES[0] = False

print("%s -- %d failed" % ("FAIL" if FAILS else "PASS", len(FAILS)))
sys.exit(1 if FAILS else 0)
