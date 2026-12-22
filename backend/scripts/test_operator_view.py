#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_operator_view.py
# T1755 S2/S4 -- normalise_view: what survives from the model's answer, and what
# is REPORTED rather than dropped in silence. Pure, DB-free, model-free.
# Run from repo root:  python3 backend/scripts/test_operator_view.py
#
# The Operator answers with a whole view, and the dangerous failures are the
# quiet ones. A sort naming a field the caller cannot see does not raise: the
# client applies what it understands, so the user gets rows in an order they did
# not ask for, ordered by a value T1100 spent a ticket hiding from them. Every
# case below is one of those -- something that would otherwise be almost right.
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.scripts.skip_policy import skip_import          # noqa: E402

try:
    from backend.operator_schema import normalise_view, OPERATOR_SCHEMA
    from backend.ai_output import validate
except Exception as e:                                        # pragma: no cover
    skip_import("test_operator_view", e)

FAILS = []


def check(name, cond):
    print(('PASS ' if cond else 'FAIL ') + name)
    if not cond:
        FAILS.append(name)


# Two VISIBLE fields and one the caller may not see -- the role strip has
# already happened upstream (ai_common.visible_fields), so "hidden" here means
# simply "not in by_id", which is also what an INVENTED id looks like. They must
# behave identically, and that is one of the cases below.
BY_ID = {
    "field_1": {"id": "field_1", "title": "Due", "uidt": "Date"},
    "field_2": {"id": "field_2", "title": "Status", "uidt": "SingleSelect"},
}

# Stand-in for router_ai_nlfilter._transform: the filter half is ITS job and is
# tested in test_ai_evals.py. Here it only has to prove it is called and that
# what it drops is carried through.
def fake_transform(raw):
    conds, dropped = [], []
    for i, c in enumerate(raw or []):
        if isinstance(c, dict) and c.get("field") in BY_ID:
            conds.append({"id": "ai_%d" % i, "field": c["field"],
                          "operator": c.get("operator"), "value": c.get("value")})
        else:
            dropped.append("unknown field %s" % (c or {}).get("field"))
    return conds, dropped


def view(raw):
    return normalise_view(raw, BY_ID, fake_transform)


# ---- the happy shape --------------------------------------------------------
v = view({
    "where": {"logicalOperator": "and",
              "conditions": [{"field": "field_1", "operator": "date_is_before", "value": "today"}]},
    "sort": [{"fieldId": "field_1", "desc": False}],
    "group": [{"fieldId": "field_2"}],
    "columns": [{"fieldId": "field_2"}, {"fieldId": "field_1"}],
    "explanation": "Overdue tasks, oldest first.",
})
check('conditions come back through the filter validator', len(v["conditions"]) == 1)
check('sort survives with its direction', v["sort"] == [{"fieldId": "field_1", "desc": False}])
check('a group without desc defaults to ascending', v["group"] == [{"fieldId": "field_2", "desc": False}])
check('columns keep the order the model asked for',
      [c["fieldId"] for c in v["columns"]] == ["field_2", "field_1"])
check('the explanation is carried', v["explanation"].startswith("Overdue"))
check('nothing was dropped from a clean answer', v["dropped"] == [])

# ---- the quiet failures ----------------------------------------------------
v = view({"sort": [{"fieldId": "field_99", "desc": True}], "explanation": "x"})
check('a sort on an unknown field is DROPPED, not applied', v["sort"] == [])
check('...and says so', any("unknown or hidden" in d for d in v["dropped"]))
check('...naming the field id', any("field_99" in d for d in v["dropped"]))

# An id hidden by the role strip is indistinguishable from an invented one, and
# must stay that way: telling the model (or the user) which of the two it was
# would leak the existence of a field the role may not see.
v = view({"group": [{"fieldId": "field_secret"}], "explanation": "x"})
check('a hidden field is refused exactly like an invented one', v["group"] == [])
check('the report does not reveal whether it exists',
      all("hidden" in d or "unknown" in d for d in v["dropped"]))

v = view({"sort": [{"fieldId": "field_1"}, {"fieldId": "field_1", "desc": True}], "explanation": "x"})
check('the same field sorted twice keeps the FIRST and reports the second',
      v["sort"] == [{"fieldId": "field_1", "desc": False}]
      and any("twice" in d for d in v["dropped"]))

v = view({"columns": [{"fieldId": "field_1"}, {"fieldId": "field_1"}], "explanation": "x"})
check('a duplicated column is collapsed', [c["fieldId"] for c in v["columns"]] == ["field_1"])

v = view({"where": {"conditions": [{"field": "nope", "operator": "equal"}]}, "explanation": "x"})
check('a dropped CONDITION is reported too, not only sort/group',
      v["conditions"] == [] and any("unknown field" in d for d in v["dropped"]))

# ---- shapes the model actually produces ------------------------------------
check('a non-object answer degrades with a reason, never a crash',
      view("sorry, I cannot")["dropped"] != [])
check('a missing where is an empty filter, not an error', view({"explanation": "x"})["conditions"] == [])
check('omitted sort/group/columns stay EMPTY -- "no sort" is not "sort by nothing"',
      view({"explanation": "x"})["sort"] == [] and view({"explanation": "x"})["columns"] == [])
check('a non-list sort does not crash', view({"sort": "by date", "explanation": "x"})["sort"] == [])
check('a list of non-objects is skipped', view({"sort": ["field_1"], "explanation": "x"})["sort"] == [])
check('desc is coerced to a real boolean (a quoted "false" must not stay truthy)',
      view({"sort": [{"fieldId": "field_1", "desc": "false"}], "explanation": "x"})["sort"][0]["desc"] is True)

check('OR survives', view({"where": {"logicalOperator": "or"}, "explanation": "x"})["logicalOperator"] == "or")
check('anything else means AND',
      view({"where": {"logicalOperator": "maybe"}, "explanation": "x"})["logicalOperator"] == "and")

# ---- the schema this is validated against -----------------------------------
check('a clean answer validates against OPERATOR_SCHEMA',
      validate({"sort": [{"fieldId": "field_1", "desc": True}], "explanation": "x"},
               OPERATOR_SCHEMA) == [])
check('the schema refuses an answer with no explanation',
      validate({"sort": []}, OPERATOR_SCHEMA) != [])
check('the schema refuses a key it does not name',
      validate({"explanation": "x", "limit": 10}, OPERATOR_SCHEMA) != [])
check('the schema refuses a string desc',
      validate({"explanation": "x", "sort": [{"fieldId": "f", "desc": "false"}]},
               OPERATOR_SCHEMA) != [])

print()
if FAILS:
    print('FAILED %d:' % len(FAILS))
    for f in FAILS:
        print('  - ' + f)
    sys.exit(1)
print('operator view normalisation OK')
