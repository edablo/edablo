#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_t2301_dropped_conditions.py -- T2301: the panel is told
when a saved filter condition could not be built and the answer is WIDER.

What this pins (pure python, no database):
  * filters_sql tags every drop with `widens`:
      - a leaf in an AND chain widens;
      - a leaf in an OR group that keeps another alternative NARROWS (the
        all-columns search shape: an OR of `contains` over every column) --
        no marker for it;
      - an OR group left with nothing vanishes -> widens;
      - a widening drop inside a kept AND child of an OR still widens the OR;
      - an unknown field widens like any other leaf;
  * panel_dropped keeps only widening drops, one per (field, operator, reason),
    and carries the field's NAME for the tooltip;
  * the data read (router_baserow._scoped_where_or_422): the panel gets the
    drops back on a 200, an API caller still gets 422 with EVERY drop (T1999);
  * negative control: a filter that builds whole reports nothing.

    python3 backend/scripts/test_t2301_dropped_conditions.py
"""
import json
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402

try:
    from backend import filters_sql as FS
    from backend import router_baserow as RB
    from fastapi import HTTPException
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_t2301_dropped_conditions", e)

passed = failed = 0


def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond)
    failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))


FR = [(1, "Name", "textfield"), (2, "Files", "filefield"), (3, "Note", "textfield")]


def leaf(fid, op, val="x", uidt="SingleLineText"):
    return {"type": "condition", "field": "field_%d" % fid, "fieldUidt": uidt, "operator": op, "value": val}


def build(tree):
    d = []
    sql, params = FS._build_where_from_br_filters(None, 9, json.dumps(tree), FR, dropped=d)
    return sql, d


BAD = "no_such_op"   # never in the registry -> dropped, out loud

# 1. AND chain: the drop widens.
sql, d = build({"logicalOperator": "and", "conditions": [leaf(1, "contains"), leaf(3, BAD)]})
ok("AND: one leaf dropped, one kept", len(d) == 1 and sql, (sql, d))
ok("AND: the drop WIDENS", d and d[0]["widens"] is True, d)
ok("AND: the drop names the field", d and d[0].get("name") == "Note", d)
ok("AND: panel_dropped keeps it", [x["name"] for x in FS.panel_dropped(d)] == ["Note"], FS.panel_dropped(d))

# 2. OR with another alternative (the search shape): narrower, no marker.
sql, d = build({"logicalOperator": "or", "conditions": [leaf(1, "contains"), leaf(2, BAD, uidt="Attachment"),
                                                         leaf(3, "contains")]})
ok("OR search: still a WHERE", bool(sql), sql)
ok("OR search: the drop is recorded (API still sees it)", len(d) == 1, d)
ok("OR search: the drop NARROWS", d and d[0]["widens"] is False, d)
ok("OR search: panel_dropped is EMPTY -> no false marker", FS.panel_dropped(d) == [], FS.panel_dropped(d))

# 2b. the search OR AND-ed with a designer filter, as useTabCounts sends it.
sql, d = build({"logicalOperator": "and", "conditions": [
    leaf(3, "contains", "y"),
    {"type": "group", "logicalOperator": "or", "conditions": [leaf(1, "contains"), leaf(2, BAD, uidt="Attachment")]}]})
ok("AND(designer, OR search): no widening drop", FS.panel_dropped(d) == [] and len(d) == 1, d)

# 3. OR left with nothing: the group vanishes -> wider.
sql, d = build({"logicalOperator": "and", "conditions": [
    leaf(1, "contains"),
    {"type": "group", "logicalOperator": "or", "conditions": [leaf(2, BAD), leaf(3, BAD)]}]})
ok("OR emptied: both drops widen", len(d) == 2 and all(x["widens"] for x in d), d)
ok("OR emptied: panel shows both", len(FS.panel_dropped(d)) == 2, FS.panel_dropped(d))

# 3b. top-level OR that empties: no filter at all -> wider.
sql, d = build({"logicalOperator": "or", "conditions": [leaf(2, BAD), leaf(3, BAD)]})
ok("top OR emptied: no WHERE, both widen", sql == "" and all(x["widens"] for x in d) and len(d) == 2, (sql, d))

# 4. a WIDER alternative widens the OR.
sql, d = build({"logicalOperator": "or", "conditions": [
    leaf(1, "contains"),
    {"type": "group", "logicalOperator": "and", "conditions": [leaf(3, "contains"), leaf(2, BAD)]}]})
ok("OR(.., AND(kept, dropped)): the drop widens", len(d) == 1 and d[0]["widens"] is True, d)

# 4b. a vanished child of an OR that keeps another part: narrower.
sql, d = build({"logicalOperator": "or", "conditions": [
    leaf(1, "contains"),
    {"type": "group", "logicalOperator": "and", "conditions": [leaf(2, BAD)]}]})
ok("OR(kept, AND(dropped only)): the vanished alternative narrows", len(d) == 1 and d[0]["widens"] is False, d)

# 5. unknown field widens.
sql, d = build({"logicalOperator": "and", "conditions": [leaf(1, "contains"), leaf(999, "contains")]})
ok("unknown field: widens, reason says so", len(d) == 1 and d[0]["widens"] and d[0]["reason"] == "unknown field", d)

# 6. dedup across repeated layers (tab counts repeat the designer filter per tab).
dd = FS.panel_dropped([{"field": "field_3", "name": "Note", "operator": BAD, "reason": "r", "widens": True}] * 3
                      + [{"field": "field_3", "name": "Note", "operator": BAD, "reason": "r", "widens": False}])
ok("panel_dropped: one entry per (field, operator, reason)", len(dd) == 1, dd)
ok("panel_dropped: already-panel-shaped entries (no `widens`) pass", len(FS.panel_dropped(dd)) == 1)

# 7. negative control: a filter that builds whole reports nothing.
sql, d = build({"logicalOperator": "and", "conditions": [leaf(1, "contains"), leaf(3, "contains")]})
ok("NEGATIVE: whole filter -> no drops", d == [] and FS.panel_dropped(d) == [], d)
sql, d = build({"logicalOperator": "or", "conditions": [leaf(1, "contains"), leaf(2, "contains", uidt="Attachment")]})
ok("NEGATIVE: search over a file field builds (T2267) -> no drops", d == [] and bool(sql), (sql, d))


# 8. the data read: panel 200 + list, API 422 with every drop.
def fake_scoped_where(cur, tid, filters, field_rows, current, dropped=None):
    return FS._build_where_from_br_filters(cur, tid, filters, field_rows, dropped=dropped)


RB.scoped_where = fake_scoped_where
tree_and = json.dumps({"logicalOperator": "and", "conditions": [leaf(1, "contains"), leaf(3, BAD)]})
tree_or = json.dumps({"logicalOperator": "or", "conditions": [leaf(1, "contains"), leaf(3, BAD)]})

RB._is_api_request = lambda current, p, w: False
(where, params), pd = RB._scoped_where_or_422(None, 9, tree_and, FR, {}, "p", "w")
ok("panel read: 200 with dropped_conditions naming the field", [x["name"] for x in pd] == ["Note"] and where, pd)
(where, params), pd = RB._scoped_where_or_422(None, 9, tree_or, FR, {}, "p", "w")
ok("panel read, OR narrower: no dropped_conditions", pd == [], pd)
ok("panel read, OR narrower: keeps the built alternative", "ILIKE" in where, where)

RB._is_api_request = lambda current, p, w: True
for name, tree, n in (("AND", tree_and, 1), ("OR", tree_or, 1)):
    try:
        RB._scoped_where_or_422(None, 9, tree, FR, {}, None, None)
        ok("API read %s: 422 (T1999 unchanged)" % name, False, "no raise")
    except HTTPException as e:
        ok("API read %s: 422 lists every drop (T1999 unchanged)" % name,
           e.status_code == 422 and len(e.detail["dropped_conditions"]) == n, e.detail)
(where, params), pd = RB._scoped_where_or_422(None, 9, json.dumps({"logicalOperator": "and", "conditions": [leaf(1, "contains")]}),
                                              FR, {}, None, None)
ok("NEGATIVE: API read with a whole filter does not raise", pd == [] and where, (where, pd))

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
