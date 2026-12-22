#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Headless parity test for the SERVER twin of conditional form-field visibility
(backend/form_visibility.py).

Its client mirror is frontend/src/utils/formVisibility.js, asserted by
frontend/scripts/test_form_visibility.cjs -- and the two suites carry the SAME
fixture on purpose: a form is evaluated live in the browser and re-evaluated on
submit here, so any drift between the twins shows up as a field the user filled
and the server threw away (or a `required` the server demanded and the user
never saw). When a case is added on one side, mirror it on the other.

Pure stdlib -- no DB, no FastAPI.

Run: python3 backend/scripts/test_form_visibility.py   (exit 0 = all passed).
"""
import os
import sys

_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _REPO not in sys.path:
    sys.path.insert(0, _REPO)

# Imported through the PACKAGE, never as a bare top-level module: form_visibility
# reaches sideways with `from .date_tokens import ...` (T1073), and a relative
# import has no parent package when the file is loaded off backend/ directly.
# Same shape as backend/scripts/ci_failure_alert.py.
from backend import form_visibility as fv  # noqa: E402

n = 0
failed = 0


def ok(cond, label):
    global n, failed
    n += 1
    if not cond:
        failed += 1
        print("FAIL %d: %s" % (n, label))


def eq(a, b, label):
    ok(a == b and type(a) is type(b) or a == b, "%s (got %r, want %r)" % (label, a, b))


# --- fixture: the .cjs twin's schema/draft, in Baserow's raw shapes -----------
# by_id maps field_XXXX -> the raw Baserow field (name = title, type = kind);
# data is the submitted payload, keyed by field TITLE.
BY_ID = {
    "field_1": {"id": 1, "name": "Rodzaj", "type": "single_select"},
    "field_2": {"id": 2, "name": "Ile", "type": "number"},
    "field_3": {"id": 3, "name": "Opis", "type": "text"},
    "field_4": {"id": 4, "name": "Zgoda", "type": "boolean"},
    "field_5": {"id": 5, "name": "Tagi", "type": "multiple_select"},
    "field_6": {"id": 6, "name": "Osoba", "type": "link_row"},
    "field_7": {"id": 7, "name": "Uwagi", "type": "text"},
}
DATA = {
    "Rodzaj": {"id": 7, "value": "EP", "color": "blue"},
    "Ile": 5,
    "Opis": "bardzo pilne",
    "Zgoda": True,
    "Tagi": [{"id": 1, "value": "alfa"}, {"id": 2, "value": "beta"}],
    "Osoba": [{"id": 11, "value": "Jan Kowalski"}],
    # "Uwagi" absent on purpose -- empty / not_empty read a missing key
}


def value_of(fid, data=None):
    fld = BY_ID.get(fid)
    return (data if data is not None else DATA).get(fld["name"]) if fld else None


def L(conds, logic=None):
    out = {"conditions": conds}
    if logic:
        out["logic"] = logic
    return out


def ev(vw, data=None):
    return fv.eval_visible_when(vw, lambda f: value_of(f, data), BY_ID)


# --- legacy dialect through the real path (upgrade -> tree -> evaluator) ------
eq(ev(L([{"fieldId": "field_1", "op": "eq", "value": "EP"}])), True, "legacy eq matches a single-select label")
eq(ev(L([{"fieldId": "field_1", "op": "eq", "value": "XX"}])), False, "legacy eq misses a different option")
eq(ev(L([{"fieldId": "field_1", "op": "neq", "value": "XX"}])), True, "legacy neq is the negation")
eq(ev(L([{"fieldId": "field_3", "op": "contains", "value": "pilne"}])), True, "legacy contains hits a substring")
eq(ev(L([{"fieldId": "field_3", "op": "contains", "value": "PILNE"}])), True, "contains is case-insensitive")
eq(ev(L([{"fieldId": "field_3", "op": "contains", "value": "zimne"}])), False, "legacy contains misses")
eq(ev(L([{"fieldId": "field_3", "op": "not_contains", "value": "zimne"}])), True, "legacy not_contains is the negation")
eq(ev(L([{"fieldId": "field_2", "op": "gt", "value": 3}])), True, "legacy gt on a number")
eq(ev(L([{"fieldId": "field_2", "op": "gt", "value": 5}])), False, "gt is strict")
eq(ev(L([{"fieldId": "field_2", "op": "gte", "value": 5}])), True, "gte includes equality")
eq(ev(L([{"fieldId": "field_2", "op": "lt", "value": 9}])), True, "legacy lt on a number")
eq(ev(L([{"fieldId": "field_2", "op": "lte", "value": 4}])), False, "lte below the value")
eq(ev(L([{"fieldId": "field_3", "op": "not_empty"}])), True, "not_empty on a filled field")
eq(ev(L([{"fieldId": "field_3", "op": "empty"}])), False, "empty on a filled field")
eq(ev(L([{"fieldId": "field_7", "op": "empty"}])), True, "empty on a key the payload does not have")
eq(ev(L([{"fieldId": "field_7", "op": "not_empty"}])), False, "not_empty on a missing key")
eq(ev(L([{"fieldId": "field_4", "op": "eq", "value": True}])), True, "legacy checkbox eq true")
eq(ev(L([{"fieldId": "field_4", "op": "eq", "value": False}])), False, "legacy checkbox eq false")
eq(ev(L([{"fieldId": "field_5", "op": "has_any", "value": ["alfa"]}])), True, "has_any hits a multi-select option")
eq(ev(L([{"fieldId": "field_5", "op": "has_any", "value": ["gamma"]}])), False, "has_any misses")
eq(ev(L([{"fieldId": "field_5", "op": "has_none", "value": ["gamma"]}])), True, "has_none on an absent option")
eq(ev(L([{"fieldId": "field_5", "op": "has_none", "value": ["alfa"]}])), False, "has_none on a present option")
eq(ev(L([{"fieldId": "field_6", "op": "contains", "value": "Kowalski"}])), True, "legacy contains on a link reads the chip LABEL")
eq(ev(L([{"fieldId": "field_6", "op": "contains", "value": "11"}])), False, "a link chip id is NOT matched as text")
eq(ev(L([{"fieldId": "field_6", "op": "not_contains", "value": "Nowak"}])), True, "legacy not_contains on a link")

eq(ev(L([{"fieldId": "field_1", "op": "eq", "value": "EP"},
         {"fieldId": "field_2", "op": "gt", "value": 99}])), False, "default AND needs every condition")
eq(ev(L([{"fieldId": "field_1", "op": "eq", "value": "EP"},
         {"fieldId": "field_2", "op": "gt", "value": 99}], "or")), True, "logic:or needs one condition")

eq(ev(L([{"fieldId": "field_1", "op": "made_up"}])), True, "unknown LEGACY op is fail-open (visible)")
eq(ev({"logicalOperator": "and",
       "conditions": [{"field": "field_1", "operator": "made_up_tree_op", "value": "x"}]}), True,
   "unknown TREE operator is fail-open")
eq(ev({"conditions": []}), True, "an empty rule is always visible")
eq(ev(None), True, "no rule at all is always visible")

# --- tree dialect ------------------------------------------------------------
eq(ev({"logicalOperator": "and",
       "conditions": [{"field": "field_2", "operator": "higher_than", "value": "3"}]}), True, "tree leaf: higher_than")
eq(ev({"logicalOperator": "and",
       "conditions": [{"field": "field_1", "operator": "equal", "value": "EP"}]}), True, "tree leaf: equal on a select")
GROUP_HIT = {
    "logicalOperator": "and",
    "conditions": [
        {"field": "field_1", "operator": "equal", "value": "EP"},
        {"type": "group", "logicalOperator": "or", "conditions": [
            {"field": "field_3", "operator": "contains", "value": "zimne"},
            {"field": "field_2", "operator": "equal", "value": "5"},
        ]},
    ],
}
eq(ev(GROUP_HIT), True, "a nested OR group is satisfied by its second leaf")
import copy  # noqa: E402
GROUP_MISS = copy.deepcopy(GROUP_HIT)
GROUP_MISS["conditions"][1]["conditions"][1]["value"] = "99"
eq(ev(GROUP_MISS), False, "a nested group false makes the AND root false")
GROUP_OR_ROOT = copy.deepcopy(GROUP_MISS)
GROUP_OR_ROOT["logicalOperator"] = "or"
eq(ev(GROUP_OR_ROOT), True, "the root operator is honoured independently of the group")
eq(ev({"logicalOperator": "and", "conditions": [
    {"field": "field_2", "operator": "higher_than", "value": "3"},
    {"fieldId": "field_1", "op": "eq", "value": "EP"},
]}), True, "a half-migrated rule (tree leaf + legacy leaf) still evaluates")

# --- the mapping table -------------------------------------------------------
def up(vw):
    return fv.upgrade_visible_when(vw, BY_ID)


eq(up(L([{"fieldId": "field_6", "op": "eq", "value": "Jan"}]))["conditions"][0]["operator"],
   "link_row_contains", "eq on a link upgrades to link_row_contains")
eq(up(L([{"fieldId": "field_5", "op": "eq", "value": "alfa"}]))["conditions"][0]["operator"],
   "multiple_select_has", "eq on a multi-select upgrades to multiple_select_has")
eq(up(L([{"fieldId": "field_4", "op": "eq", "value": True}]))["conditions"][0]["operator"],
   "boolean", "eq on a checkbox upgrades to boolean")
eq(up(L([{"fieldId": "field_4", "op": "eq", "value": True}]))["conditions"][0]["value"],
   "true", "a boolean value becomes the string true")
eq(up(L([{"fieldId": "field_4", "op": "eq", "value": False}]))["conditions"][0]["value"],
   "false", "a false checkbox becomes the string false")
eq(up(L([{"fieldId": "field_5", "op": "has_any", "value": ["a", "b"]}]))["conditions"][0]["value"],
   "a,b", "an array value becomes a comma list")
eq(up(L([{"fieldId": "field_3", "op": "not_contains", "value": "x"}]))["conditions"][0]["operator"],
   "contains_not", "not_contains upgrades to contains_not")
eq(up(L([{"fieldId": "field_2", "op": "gte", "value": 1}]))["conditions"][0]["operator"],
   "higher_than_or_equal", "gte upgrades to higher_than_or_equal")
ok("value" not in up(L([{"fieldId": "field_3", "op": "empty"}]))["conditions"][0], "a valueless op carries no value")
eq(up(L([{"fieldId": "field_1", "op": "eq", "value": "EP"}]))["conditions"][0]["field"],
   "field_1", "fieldId becomes field (rename-safe id kept)")
eq(up(L([{"fieldId": "field_1", "op": "eq", "value": "EP"}], "or"))["logicalOperator"],
   "or", "logic:or becomes logicalOperator:or")
eq(up(L([{"fieldId": "field_1", "op": "eq", "value": "EP"}]))["logicalOperator"],
   "and", "the default logic is and")
eq(up(L([{"fieldId": "field_1", "op": "made_up"}])), None, "a rule of only unmappable ops upgrades to None (= visible)")
eq(up({"conditions": []}), None, "an empty rule upgrades to None")
eq(up(None), None, "no rule upgrades to None")
ALREADY_TREE = {"logicalOperator": "or", "conditions": [{"field": "field_1", "operator": "equal", "value": "EP"}]}
eq(up(ALREADY_TREE)["conditions"][0]["operator"], "equal", "a tree leaf passes through the upgrade untouched")
eq(up(ALREADY_TREE)["logicalOperator"], "or", "a tree root keeps its own operator")
ok("equal" in fv.VISIBILITY_OPS and "link_row_contains" in fv.VISIBILITY_OPS,
   "the whitelist carries the tokens the upgrade emits")
ok("date_is" in fv.VISIBILITY_OPS and "date_is_within" not in fv.VISIBILITY_OPS,
   "exact-date operators are in, the span operator stays out (T953)")

# T953 -- the same table as in test_form_visibility.cjs, case for case.
DATE_CASES = [
    ("date_is", "2026-09-01", "2026-09-01", True), ("date_is", "2026-09-02", "2026-09-01", False),
    ("date_is_not", "2026-09-02", "2026-09-01", True), ("date_is_not", "", "2026-09-01", False),
    ("date_is_before", "2026-08-31", "2026-09-01", True), ("date_is_before", "2026-09-01", "2026-09-01", False),
    ("date_is_on_or_before", "2026-09-01", "2026-09-01", True), ("date_is_on_or_before", "2026-09-02", "2026-09-01", False),
    ("date_is_after", "2026-09-02", "2026-09-01", True), ("date_is_after", "2026-09-01", "2026-09-01", False),
    ("date_is_on_or_after", "2026-09-01", "2026-09-01", True), ("date_is_on_or_after", None, "2026-09-01", False),
    ("date_is", "2026-09-01T23:30", "2026-09-01", True), ("date_is_after", "2026-09-01T23:30", "2026-09-01", False),
]
for _op, _cell, _day, _want in DATE_CASES:
    eq(fv.eval_leaf({"field": "field_9", "operator": _op, "value": "exact_date::" + _day}, _cell), _want,
       f"{_op} {_day} on {_cell!r}")

from backend.recordlayout_schema import _norm_visible_when, _SECTION_VW_OPS  # noqa: E402


def _stored(value, ops=None, op="date_is_before"):
    t = _norm_visible_when({"logicalOperator": "and", "conditions": [
        {"field": "field_9", "operator": op, "value": value}]}, ops)
    return t["conditions"][0]["value"] if t else None


eq(_stored("exact_date::2026-09-01"), "exact_date::2026-09-01", "a form rule stores an exact day")
for _bad in ("today", "days_ago::3", "exact_date", "exact_date::", "exact_date::2026-13-40", ""):
    eq(_stored(_bad), None, f"a form rule does not store {_bad!r}")
eq(_stored("exact_date::2026-09-01", op="date_is_within"), None, "nor the span operator")
eq(_stored("today", _SECTION_VW_OPS), "today", "control: a section still takes a relative date")
EMITTED = ["equal", "not_equal", "contains", "contains_not", "higher_than", "higher_than_or_equal",
           "lower_than", "lower_than_or_equal", "empty", "not_empty", "boolean",
           "multiple_select_has", "multiple_select_has_not", "link_row_contains", "link_row_not_contains"]
ok(all(op in fv.VISIBILITY_OPS for op in EMITTED), "every token the legacy upgrade can emit is whitelisted")

# --- the fields a rule READS -------------------------------------------------
eq(fv.visible_when_field_ids(L([{"fieldId": "field_1", "op": "empty"},
                                {"fieldId": "field_2", "op": "empty"}])),
   ["field_1", "field_2"], "legacy leaves report their controllers")
eq(fv.visible_when_field_ids(GROUP_HIT), ["field_1", "field_3", "field_2"],
   "a tree reports nested group controllers too")

# --- hidden_field_ids: the cascade fixpoint ----------------------------------
WIDGETS = {
    "w1": {"type": "field", "config": {"fieldId": "field_3",
                                       "visibleWhen": L([{"fieldId": "field_1", "op": "eq", "value": "EP"}])}},
    "w2": {"type": "field", "config": {"fieldId": "field_2",
                                       "visibleWhen": L([{"fieldId": "field_3", "op": "not_empty"}])}},
    "w3": {"type": "field", "config": {"fieldId": "field_1"}},
}
eq(len(fv.hidden_field_ids(WIDGETS, DATA, BY_ID)), 0, "both rules met: nothing hidden")
DATA_ZZ = dict(DATA, Rodzaj={"id": 9, "value": "ZZ"})
HID = fv.hidden_field_ids(WIDGETS, DATA_ZZ, BY_ID)
ok("field_3" in HID, "the controlled field hides when its rule fails")
ok("field_2" in HID, "and the field controlled by a HIDDEN field cascades hidden")
WIDGETS_OR = {
    "w1": WIDGETS["w1"],
    "w2": {"type": "field", "config": {"fieldId": "field_2", "visibleWhen": L([
        {"fieldId": "field_3", "op": "not_empty"},
        {"fieldId": "field_4", "op": "eq", "value": True},
    ], "or")}},
}
HID_OR = fv.hidden_field_ids(WIDGETS_OR, DATA_ZZ, BY_ID)
ok("field_3" in HID_OR, "OR case: the first field still hides")
ok("field_2" not in HID_OR, "OR case: the second condition keeps the dependent visible")
eq(len(fv.hidden_field_ids({"w": {"type": "field", "config": {"fieldId": "field_1"}}}, DATA, BY_ID)), 0,
   "no rules: nothing hidden")
eq(len(fv.hidden_field_ids(None, DATA, BY_ID)), 0, "no widgets: nothing hidden")
CYCLIC = {
    "a": {"type": "field", "config": {"fieldId": "field_3",
                                      "visibleWhen": L([{"fieldId": "field_2", "op": "not_empty"}])}},
    "b": {"type": "field", "config": {"fieldId": "field_2",
                                      "visibleWhen": L([{"fieldId": "field_3", "op": "not_empty"}])}},
}
ok(isinstance(fv.hidden_field_ids(CYCLIC, DATA, BY_ID), set), "a cyclic pair terminates instead of spinning")

# --- the leaf's other caller answer: unknown_op='false' ----------------------
eq(fv.eval_leaf({"field": "field_1", "operator": "made_up_tree_op", "value": "x"}, "EP", unknown_op="false"),
   False, "with unknown_op='false' an unimplemented operator is False, not dropped")

print(("FAILED " if failed else "OK ") + "%d/%d assertions" % (n - failed, n))
sys.exit(1 if failed else 0)
