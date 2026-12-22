#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# T1423 regression: a role may not filter BY a field it cannot SEE.
#
# The leak was an ORACLE, not a disclosure: the server stripped hidden COLUMNS
# from the answer but never looked at the CONDITION, so `count` over
# `Stawka > 1000` reported on a field the role never sees, and bisection reads
# the value out one bit at a time.
#
# The dangerous failure mode of the fix is a walker that misses a shape the
# COMPILER still applies -- the gate would pass and the oracle would stay open.
# Filter trees have three nesting forms (a "filters" list, a "conditions" list,
# and an inline entry with type == "group") and two ways to name a field (by
# "field_N" and by TITLE). So the last block below does not trust fixtures at
# all: it compiles each tree with the REAL compiler and asserts that every
# field_N the compiler put into SQL was also seen by the gate.
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from fastapi import HTTPException                                     # noqa: E402
from backend.filter_field_gate import (                               # noqa: E402
    filter_field_cols, reject_blocked_filter_fields)
from backend.filters_sql import _build_where_from_br_filters          # noqa: E402

FAILS = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label + ("  " + str(detail) if not cond else ""))
    if not cond:
        FAILS.append(label)


class NoDbCursor:
    def execute(self, *a, **k):
        raise AssertionError("cursor touched: " + repr(a[:1]))

    def fetchone(self):
        raise AssertionError("cursor touched (fetchone)")

    def fetchall(self):
        raise AssertionError("cursor touched (fetchall)")


FIELD_ROWS = [
    (101, "Name", "textfield"),
    (102, "Qty", "numberfield"),
    (777, "Stawka", "numberfield"),      # the hidden one throughout
]
BLOCKED = {"field_777"}


def J(o):
    return json.dumps(o)


def cond(field, op="higher_than", value="1000"):
    return {"type": "condition", "field": field, "operator": op, "value": value}


# --- the walker finds the field in every shape the compiler accepts ---------
shapes = {
    "flat filters list": {"filter_type": "AND", "filters": [cond("field_777")]},
    "legacy 'conditions' key": {"filter_type": "AND", "conditions": [cond("field_777")]},
    "nested under 'groups'": {"filter_type": "AND", "filters": [],
                              "groups": [{"filter_type": "OR", "filters": [cond("field_777")]}]},
    "inline entry with type=group": {"filter_type": "AND",
                                     "filters": [{"type": "group", "filters": [cond("field_777")]}]},
    "named by TITLE, not id": {"filter_type": "AND", "filters": [cond("Stawka")]},
    "buried three levels down": {"filter_type": "AND", "groups": [
        {"filter_type": "AND", "groups": [
            {"filter_type": "AND", "filters": [cond("field_777")]}]}]},
}
for name, tree in shapes.items():
    check("walker sees the hidden field: " + name,
          "field_777" in filter_field_cols(J(tree), FIELD_ROWS))

# --- the gate refuses, and only when it should ------------------------------
def gated(tree):
    try:
        reject_blocked_filter_fields(J(tree), FIELD_ROWS, BLOCKED, "filter")
    except HTTPException as e:
        return e.status_code
    return None


check("filtering on a blocked field is refused with 403",
      gated({"filter_type": "AND", "filters": [cond("field_777")]}) == 403)
check("the title form is refused too (an id-only gate is bypassable)",
      gated({"filter_type": "AND", "filters": [cond("Stawka")]}) == 403)
# CONTROLS: refusing everything would satisfy the assertions above.
check("CONTROL: filtering on a visible field is allowed",
      gated({"filter_type": "AND", "filters": [cond("field_102", "equal", "5")]}) is None)
check("CONTROL: an empty filter is allowed",
      gated({"filter_type": "AND", "filters": []}) is None)
check("CONTROL: no blocked fields at all -> nothing to refuse",
      reject_blocked_filter_fields(J({"filters": [cond("field_777")]}),
                                   FIELD_ROWS, set(), "filter") is None)
check("CONTROL: malformed JSON is not a 403 (the compiler applies no filter)",
      reject_blocked_filter_fields("{not json", FIELD_ROWS, BLOCKED, "filter") is None)

# --- equivalence with the real compiler ------------------------------------
# For each tree: whatever field_N the compiler emits into SQL, the gate must
# have seen. This is the assertion that survives someone inventing a fourth
# nesting form, because it asks the compiler rather than the test author.
import re                                                              # noqa: E402

CASES = [
    {"filter_type": "AND", "filters": [cond("field_777"), cond("field_102", "equal", "5")]},
    {"filter_type": "AND", "conditions": [cond("Stawka")]},
    {"filter_type": "OR", "filters": [{"type": "group", "filters": [cond("field_777")]},
                                      cond("field_101", "equal", "x")]},
    {"filter_type": "AND", "filters": [], "groups": [
        {"filter_type": "AND", "filters": [cond("Qty", "equal", "3")]}]},
]
for i, tree in enumerate(CASES):
    sql, _params = _build_where_from_br_filters(NoDbCursor(), 900, J(tree), FIELD_ROWS)
    in_sql = set(re.findall(r"field_\d+", sql))
    seen = filter_field_cols(J(tree), FIELD_ROWS)
    check("case %d: every column the compiler filtered on was seen by the gate" % i,
          in_sql <= seen, "sql=%s gate=%s" % (sorted(in_sql), sorted(seen)))
    check("case %d: the compiler produced a filter at all (not a vacuous pass)" % i,
          bool(in_sql), "sql was %r" % sql)

print()
if FAILS:
    print("%d FAILED:" % len(FAILS))
    for f in FAILS:
        print("  - " + f)
    sys.exit(1)
print("all T1423 filter-gate assertions passed")
