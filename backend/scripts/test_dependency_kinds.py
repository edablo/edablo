#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the config reverse index (backend/dependencies.py) SEES and what it
CALLS it -- pinned for conditional visibility (T947 S2).

Two separate questions, and T947 answers them differently:

1. DETECTION. The index matches the field token by VALUE (`field_XXXX` as a
   string anywhere in a config), not by key name. T947 renamed the leaf key from
   `fieldId` to `field` when the visibility rule became a condition tree -- so a
   key-name index would have gone blind and a deleted controller would have
   stopped raising "Where used". It did not, and this file is what keeps that
   true: both dialects must be found.

2. LABELLING. `_kind_for_path` walks the key path from the DEEPEST key outwards,
   so the generic `conditions` token used to claim visibility rules and call
   them "Filter" -- pointing whoever deletes the field at the view filters,
   while what actually breaks is a form field that quietly stops appearing.

Pure: no DB, no tenant files, no FastAPI -- only the two path helpers.

Run: python3 backend/scripts/test_dependency_kinds.py   (exit 0 = all passed).
"""
import os
import sys

_BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO = os.path.dirname(_BACKEND)
if _REPO not in sys.path:
    sys.path.insert(0, _REPO)

from backend.dependencies import _kind_for_path, _collect_all  # noqa: E402

n = 0
failed = 0


def ok(cond, label):
    global n, failed
    n += 1
    if not cond:
        failed += 1
        print("FAIL %d: %s" % (n, label))


def eq(got, want, label):
    ok(got == want, "%s (got %r, want %r)" % (label, got, want))


# --- 2. labelling -----------------------------------------------------------
eq(_kind_for_path(["config", "visibleWhen", "conditions", "field"]),
   "Visibility rule", "a T947 tree leaf under visibleWhen is a Visibility rule")
eq(_kind_for_path(["config", "visibleWhen", "conditions", "fieldId"]),
   "Visibility rule", "a legacy flat leaf under visibleWhen is one too")
eq(_kind_for_path(["config", "visibleWhen", "conditions", "conditions", "field"]),
   "Visibility rule", "a leaf nested in a GROUP keeps the label")
eq(_kind_for_path(["config", "filter", "conditions", "field"]),
   "Filter", "a view filter is still a Filter")
eq(_kind_for_path(["config", "userFilter", "conditions", "field"]),
   "Filter", "and so is a user filter")
eq(_kind_for_path(["config", "photoFieldId"]),
   "Card photo", "the specific tokens are untouched")
eq(_kind_for_path(["config", "someFieldId"]),
   "Field", "the *FieldId fallback is untouched")

# --- 1. detection: both dialects, groups included ---------------------------
WIDGETS = {
    "w1": {"type": "field", "config": {
        "fieldId": "field_100",
        # T947 tree, with a nested group
        "visibleWhen": {"logicalOperator": "and", "conditions": [
            {"id": "a1", "field": "field_200", "operator": "equal", "value": "EP"},
            {"type": "group", "logicalOperator": "or", "conditions": [
                {"id": "a2", "field": "field_300", "operator": "not_empty"},
            ]},
        ]},
    }},
    "w2": {"type": "field", "config": {
        "fieldId": "field_101",
        # pre-T947 flat rule, still readable on disk
        "visibleWhen": {"conditions": [{"fieldId": "field_400", "op": "empty"}]},
    }},
}
fields, tables = {}, {}
_collect_all(WIDGETS, [], fields, tables)

for fid in ("field_200", "field_300", "field_400"):
    ok(fid in fields, "the index finds controller %s" % fid)
ok("field_100" in fields and "field_101" in fields, "and the fields owning the rules")
eq(sorted(fields.get("field_200", set())), ["Visibility rule"],
   "a tree controller is labelled Visibility rule")
eq(sorted(fields.get("field_300", set())), ["Visibility rule"],
   "a controller inside a group as well")
eq(sorted(fields.get("field_400", set())), ["Visibility rule"],
   "and a legacy controller")

# A field id that appears ONLY as a dict KEY (colWidths-style) is still found --
# the guard that the value-matching walk did not quietly become key-matching.
fields2, tables2 = {}, {}
_collect_all({"config": {"colWidths": {"field_500": 120}}}, [], fields2, tables2)
ok("field_500" in fields2, "a field id used as a dict key is still indexed")

print(("FAILED " if failed else "OK ") + "%d/%d assertions" % (n - failed, n))
sys.exit(1 if failed else 0)
