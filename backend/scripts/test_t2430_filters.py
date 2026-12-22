#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2430 point 1: the filter compiler does not trust the client's field type, caps
tree depth / size, and looks people up inside the table's workspace only.
Run: python3 backend/scripts/test_t2430_filters.py"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from fastapi import HTTPException  # noqa: E402
from backend.filters_sql import _build_where_from_br_filters
from backend.filter_limits import trusted_uidt as _trusted_uidt, MAX_FILTER_NODES
from backend.filter_tree_shape import MAX_FILTER_DEPTH  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(f"  {'ok  ' if cond else 'FAIL'} {name} {'' if cond else detail}")
    if not cond:
        FAILS.append(name)


class Cur:
    def __init__(self):
        self.calls = []
        self.rows = []

    def execute(self, sql, params=None):
        self.calls.append((sql, params))

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return None


ROWS = [(101, "Name", "textfield"), (102, "Qty", "numberfield")]


def build(tree, cur=None):
    return _build_where_from_br_filters(cur or Cur(), 7, json.dumps(tree), ROWS, tenant_id=None)


print("test_t2430_filters")
check("a text field keeps no client uidt", _trusted_uidt("Checkbox", "textfield") == "")
check("a formula keeps a known hint", _trusted_uidt("FormulaDate", "formulafield") == "FormulaDate")
check("a formula drops an unknown hint", _trusted_uidt("Checkbox", "formulafield") == "")
check("non-string uidt is empty", _trusted_uidt(["x"], "formulafield") == "")

sql_plain, _ = build({"filter_type": "AND", "filters": [{"type": "condition", "field": "field_101", "operator": "contains", "value": "a"}]})
sql_lie, _ = build({"filter_type": "AND", "filters": [{"type": "condition", "field": "field_101", "operator": "contains", "value": "a", "fieldUidt": "MultiSelect"}]})
check("a lying fieldUidt compiles exactly like none", sql_plain == sql_lie and sql_plain != "", (sql_plain, sql_lie))


def nest(n):
    t = {"filter_type": "AND", "filters": []}
    cur = t
    for _ in range(n):
        c = {"type": "group", "filter_type": "OR", "filters": []}
        cur["filters"].append(c)
        cur = c
    cur["filters"].append({"type": "condition", "field": "field_101", "operator": "contains", "value": "a"})
    return t


def code(fn):
    try:
        fn()
        return None
    except HTTPException as e:
        return e.status_code


check("depth at the limit is accepted", code(lambda: build(nest(MAX_FILTER_DEPTH - 1))) is None)
check("one level deeper is a 400, not a RecursionError", code(lambda: build(nest(MAX_FILTER_DEPTH))) == 400)
check("2000 levels is a 400", code(lambda: build(nest(2000))) == 400)
wide = {"filter_type": "AND", "filters": [{"type": "condition", "field": "field_101", "operator": "contains", "value": "a"}] * (MAX_FILTER_NODES + 5)}
check("too many conditions is a 400", code(lambda: build(wide)) == 400)
ok_wide = {"filter_type": "AND", "filters": [{"type": "condition", "field": "field_101", "operator": "contains", "value": "a"}] * 50}
check("50 conditions are fine", code(lambda: build(ok_wide)) is None)

cur = Cur()
cur.rows = []
build({"filter_type": "AND", "filters": [{"type": "condition", "field": "field_101", "operator": "x", "value": "x"}]}, cur)
user = {"filter_type": "AND", "filters": []}
ROWS.append((103, "Owner", "createdbyfield"))
cur2 = Cur()
_build_where_from_br_filters(cur2, 7, json.dumps({"filter_type": "AND", "filters": [{"type": "condition", "field": "field_103", "operator": "user_is", "value": "%"}]}), ROWS, tenant_id=None)
q = [c for c in cur2.calls if "auth_user" in c[0]]
check("a person lookup ran", bool(q), cur2.calls)
if q:
    check("it is joined to the table's workspace", "core_workspaceuser" in q[0][0] and "database_table" in q[0][0], q[0][0])
    check("the table id is a parameter", q[0][1][0] == 7, q[0][1])
    check("% is escaped", "%" not in str(q[0][1][1]).replace("\\%", ""), q[0][1])

print("FAILED: %s" % FAILS if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
