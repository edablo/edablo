#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_automation_formula_catalog.py — T1061.

The automation editor and the AI prompt are fed by two constants that describe
the SAME thing: the Baserow runtime formula registry.

  AUTOMATION_FORMULA_SYNTAX     prose, goes into the model prompt
  AUTOMATION_FORMULA_FUNCTIONS  structured, goes into the editor's palette

Nothing forces them to agree, and disagreement is expensive in one direction:
a function offered by the palette (or suggested by the model) that the engine
does not have is not a wrong answer -- Baserow validates the formula when the
service is SAVED and raises InvalidRuntimeFormula, which it does not catch, so
the panel gets an HTTP 500 and the node cannot be written at all (T1055).

So this guard checks three things, all stdlib-pure (no DB, no network):
  1. every catalogue entry is well formed and unique;
  2. no entry names a FIELD-only function -- the exact trap T1055 fixed;
  3. every catalogue name is mentioned in the prose reference, so the two
     cannot drift apart silently.
"""
import re
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

try:
    from backend.baserow_formula_reference import (AUTOMATION_FORMULA_FUNCTIONS,
                                                   AUTOMATION_FORMULA_SYNTAX)
except ImportError:                                   # run as a plain script
    from baserow_formula_reference import (AUTOMATION_FORMULA_FUNCTIONS,
                                           AUTOMATION_FORMULA_SYNTAX)

# Functions that exist ONLY in the field-formula language. Each one of these in
# the automation palette is a 500 waiting for the first user who clicks it.
FIELD_ONLY = {
    "field", "totext", "tonumber", "not", "todate", "date_diff", "when_empty",
    "isblank", "lookup", "regex_replace", "left", "right", "search",
    "split_part", "trim", "count", "any", "every", "row_id", "button", "link",
}

GROUPS = {"reference", "text", "number", "logic", "date", "array", "other"}

fails = []
seen = set()

for fn in AUTOMATION_FORMULA_FUNCTIONS:
    name = fn.get("name")
    if not name:
        fails.append("entry without a name: %r" % (fn,))
        continue
    if name in seen:
        fails.append("%s: listed twice" % name)
    seen.add(name)
    if name in FIELD_ONLY:
        fails.append("%s: FIELD-only function in the automation catalogue "
                     "(this is the T1055 bug -- it cannot be saved)" % name)
    if fn.get("group") not in GROUPS:
        fails.append("%s: unknown group %r (the picker would drop it to the "
                     "bottom ungrouped)" % (name, fn.get("group")))
    sig = fn.get("signature") or ""
    if not sig.startswith(name):
        fails.append("%s: signature %r does not start with the name" % (name, sig))
    if not (fn.get("note") or "").strip():
        fails.append("%s: no note (the palette shows an empty second line)" % name)
    if name not in AUTOMATION_FORMULA_SYNTAX:
        fails.append("%s: in the catalogue but not in AUTOMATION_FORMULA_SYNTAX "
                     "-- the palette and the AI prompt have drifted apart" % name)

# and the other direction: a function named in the prose should be offered too,
# so the model cannot suggest something the user then cannot find or verify.
# FIELD_ONLY names are exempt -- the prose names them ON PURPOSE, to say they do
# NOT exist here, and that warning is the most valuable line in the reference.
# So instead of ignoring them we assert they are each written as a prohibition.
prose_names = set(re.findall(r"\b([a-z_]{2,})\(", AUTOMATION_FORMULA_SYNTAX))
for banned in sorted(FIELD_ONLY & prose_names):
    if ("NO " + banned + "(") not in AUTOMATION_FORMULA_SYNTAX:
        fails.append("%s: named in AUTOMATION_FORMULA_SYNTAX without a 'there is NO %s()' "
                     "warning -- reads as if it were available" % (banned, banned))
IGNORE_PROSE = {"cond", "condition", "x", "a", "b", "n", "d", "text", "list",
                "value", "search", "format", "min", "max", "places", "key",
                "separator", "replacement", "index", "object", "datetime",
                "duration", "when_true", "when_false", "field_", "previous_node",
                "current_iteration", "item"}
missing = sorted(n for n in prose_names - seen - IGNORE_PROSE - FIELD_ONLY)
if missing:
    fails.append("named in AUTOMATION_FORMULA_SYNTAX but missing from the "
                 "catalogue: %s" % ", ".join(missing))

if fails:
    print("FAIL automation formula catalogue")
    for f in fails:
        print("  - " + f)
    sys.exit(1)

print("PASS automation formula catalogue — %d functions, in sync with the prose reference"
      % len(AUTOMATION_FORMULA_FUNCTIONS))
sys.exit(0)
