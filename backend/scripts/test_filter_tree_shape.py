#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_filter_tree_shape.py
T2317 (GlitchTip 357): `GET /tables/860/data?filters=[]&limit=3` from a
python-requests client answered 500 -- AttributeError: 'list' object has no
attribute 'get' in filters_sql.build_group, because the compiler assumed the
decoded tree is a dict. Contract guarded here: a malformed filter tree never
reaches the compiler as an exception other than HTTP 422, and an EMPTY tree
(`[]`, `{}`, `null`) means "no filter" exactly like an absent parameter.

Pure python, zero DB: the fake cursor raises if any branch touches it.
Exit 0 = all pass.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from fastapi import HTTPException  # noqa: E402
from backend.filters_sql import _build_where_from_br_filters  # noqa: E402

PASS = 0
FAIL = 0


def chk(label, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("PASS  " + label)
    else:
        FAIL += 1
        print("FAIL  " + label + "  " + str(detail))


class NoDbCursor:
    def execute(self, *a, **k):
        raise AssertionError("cursor touched: " + repr(a[:1]))

    def fetchone(self):
        raise AssertionError("cursor touched (fetchone)")

    def fetchall(self):
        raise AssertionError("cursor touched (fetchall)")


FIELD_ROWS = [(101, "Name", "textfield")]


def run(raw):
    """-> ('ok', result) | ('422', detail) | ('crash', repr)."""
    try:
        return ("ok", _build_where_from_br_filters(NoDbCursor(), 860, raw, FIELD_ROWS))
    except HTTPException as e:
        return (str(e.status_code), e.detail)
    except Exception as e:  # noqa: BLE001 -- the defect under test IS an unexpected class
        return ("crash", repr(e))


# 1. The exact request from GlitchTip 357, and its empty siblings: no filter.
for raw in ("[]", "{}", "null"):
    got = run(raw)
    chk("empty tree %s -> no filter, no exception" % raw, got == ("ok", ("", [])), got)

# 2. Shapes the compiler cannot read: a clean 422, never a 500.
LEAF = {"type": "condition", "field": "field_101", "operator": "equal", "value": "x"}
BAD = {
    "non-empty top-level list": json.dumps([LEAF]),
    "top-level number": "5",
    "top-level string": json.dumps("abc"),
    "filters is a dict": json.dumps({"filter_type": "AND", "filters": {"a": 1}}),
    "condition is a list": json.dumps({"filter_type": "AND", "filters": [[LEAF]]}),
    "condition is a string": json.dumps({"filter_type": "AND", "filters": ["x"]}),
    "groups item is a list": json.dumps({"filter_type": "AND", "filters": [], "groups": [[LEAF]]}),
    "nested group's filters is a list of lists": json.dumps(
        {"filter_type": "AND", "filters": [{"type": "group", "filters": [[LEAF]]}]}),
}
for label, raw in BAD.items():
    got = run(raw)
    chk("%s -> 422" % label, got[0] == "422", got)
    chk("%s -> detail names the shape" % label, got[0] == "422" and "filter" in str(got[1]).lower(), got)

# 2b. T2659 (GlitchTip 468-470): the shape of the CONDITION, not only of the tree.
for label, leaf in {
        "field is a number": {"field": 5, "operator": "eq", "value": "x"},
        "field is null (never skipped: that would widen a rule)": {"field": None, "operator": "eq", "value": "x"},
        "field is a list": {"field": ["a"], "operator": "eq", "value": "x"},
        "operator is an object": {"field": "Name", "operator": {"a": 1}, "value": "x"},
        "type is a list": {"field": "Name", "type": ["eq"], "value": "x"}}.items():
    for where, tree in (("top", {"filters": [leaf]}), ("group", {"filters": [{"type": "group", "conditions": [leaf]}]})):
        got = run(json.dumps(tree))
        chk("%s (%s) -> 422" % (label, where), got[0] == "422", got)

# 2c. T2659: the parts of a request body, and the endpoints that read them.
from backend.filter_tree_shape import filter_text, normalized_filter_tree, object_list, object_part  # noqa: E402
from backend import router_aggregate, router_chart, router_export, router_pivot, router_stat, stat_filter_gate, stat_formula  # noqa: E402


def code(fn, *a, **k):
    try:
        fn(*a, **k)
        return 200
    except HTTPException as e:
        return e.status_code
    except Exception as e:  # noqa: BLE001
        return repr(e)


OK = json.dumps({"filters": [LEAF]})
BADTREE = json.dumps({"filters": [{"field": 5, "value": "x"}]})
chk("filter_text: absent and empty are no filter", all(filter_text(v) == "" for v in (None, "", [], {})))
chk("filter_text: a good tree comes back as sent", filter_text(OK) == OK)
chk("filter_text: text that is no JSON is left to the compiler (T1300)", filter_text("abc{") == "abc{")
for v in ([1], {"filters": [LEAF]}, 5, BADTREE):
    chk("filter_text %r -> 422" % (v,), code(filter_text, v) == 422)
chk("object_part: absent -> {}", object_part(None, "x") == {} and object_part({"a": 1}, "x") == {"a": 1})
chk("object_part: list / text -> 422", code(object_part, [1], "x") == 422 and code(object_part, "x", "x") == 422)
chk("object_list: [1] -> 422, [{}] passes", code(object_list, [1], "m") == 422 and object_list([{}], "m") == [{}])
chk("stat: the designer's unfinished condition (field null) still passes",
    normalized_filter_tree({"conditions": [{"field": None}]}, stored=True) == {"conditions": [{"field": None}]})
chk("stat: a numeric field does not", code(normalized_filter_tree, {"conditions": [{"field": 5}]}, stored=True) == 422)
for v in ("abc{", [1], 5, {"filters": [[1]]}):
    chk("stat source filters %r -> 422" % (v,), code(stat_filter_gate.source_filters, {"filters": v}) == 422)
chk("a formula source that is a list -> 422", code(stat_formula.check_multi_limits, {"A": [1]}, "A") == 422)

for m in (router_pivot, router_chart):
    m.require_table_read = lambda *a, **k: 860
CUR = {"tenant_id": "t", "user": {}, "session": {}}
X = {"fieldId": 101}
for label, body in {
        "filters is an object": {"filters": {"filters": [LEAF]}, "rows": X, "metrics": [{}]},
        "filters with a numeric field": {"filters": BADTREE, "rows": X, "metrics": [{}]},
        "rows is a list": {"rows": [1], "metrics": [{}]}, "rows is text": {"rows": "x", "metrics": [{}]},
        "metrics [1]": {"rows": X, "metrics": [1]}, "group is a list": {"rows": {**X, "group": [1]}, "metrics": [{}]},
        "rows.filter is an object": {"rows": {**X, "filter": {"a": 1}}, "metrics": [{}]}}.items():
    chk("pivot: %s -> 422" % label, code(router_pivot._pivot_aggregate, "860", body, CUR, "en") == 422)
for label, body in {
        "filters is a list": {"filters": [1], "x": X}, "filters with a numeric field": {"filters": BADTREE, "x": X},
        "x is a list": {"x": [1]}, "y is a list": {"x": X, "y": [1]}, "y2 is a list": {"x": X, "y2": [1]},
        "group is a list": {"x": X, "group": [1]}}.items():
    chk("chart: %s -> 422" % label, code(router_chart._chart_aggregate, "860", body, CUR, "en") == 422)
for m in (router_aggregate,):
    m.require_table_in_tenant = m.require_table_reachable = lambda *a, **k: None
    m._perm_is_widget_accessible = lambda *a, **k: True
chk("aggregate: numeric field -> 422", code(router_aggregate.aggregate_table, "860", {"filters": BADTREE}, CUR) == 422)
chk("tab-counts: numeric field -> 422", code(router_aggregate.tab_counts, "860", {"filters": {"a": BADTREE}}, CUR) == 422)
router_export._require_export_context = router_export.require_table_reachable = lambda *a, **k: None
router_export.require_table_in_tenant = lambda *a, **k: None
router_export._perm_is_widget_accessible = lambda *a, **k: True
router_export._field_map = lambda tid: {101: ("Name", "textfield")}
for label, extra in {"numeric field": {"filters": BADTREE}, "filters is a list": {"filters": [1]}}.items():
    got = code(router_export._build_export, 860, {"columns": [{"fieldId": 101}], **extra}, CUR)
    chk("export: %s -> 422" % label, got == 422, got)
router_stat.require_table_read = lambda *a, **k: None
STAT = dict(tableId="860", aggregation="count_records", field="", pageId=None, widgetId=None, hostTable=None,
            hostRow=None, linkField=None, current=CUR)
chk("stat: where with a numeric field -> 422", code(router_stat.get_stat, filters=OK, where=BADTREE, **STAT) == 422)

# 3. Well-formed trees are untouched by the shape check.
GOOD = json.dumps({"filter_type": "AND", "filters": [LEAF],
                   "groups": [{"filter_type": "OR", "filters": [LEAF]}]})
got = run(GOOD)
chk("well-formed tree with groups compiles", got[0] == "ok" and '"field_101"' in got[1][0], got)
got = run(json.dumps({"logicalOperator": "and", "conditions": [LEAF]}))
chk("connector shape (logicalOperator/conditions) compiles", got[0] == "ok" and '"field_101"' in got[1][0], got)
got = run(json.dumps({"filter_type": "AND", "filters": [{"type": "group", "filter_type": "OR", "filters": [LEAF]}]}))
chk("inline {type:group} compiles", got[0] == "ok" and '"field_101"' in got[1][0], got)

print("\n%d passed, %d failed" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
