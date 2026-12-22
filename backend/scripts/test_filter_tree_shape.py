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
