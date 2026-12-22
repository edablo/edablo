#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_automation_formula_check.py -- T2205.

An automation step whose formula calls an unknown function must be refused
BEFORE Baserow (which answers such a save with a bare 500), and nothing valid
may be refused. Stdlib only, no DB, no network.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from backend.automation_formula_check import describe_problems, unknown_functions  # noqa: E402

fails = []

CASES = {
    "equalget('previous_node.358.id')": ["equalget"],          # the trial2 formula
    "equal(get('previous_node.358.id'), 1)": [],
    "get('previous_node.337.field_17633') = false": [],
    "concat('equalget(x)', '')": [],                             # inside a string
    "concat('it''s equalget(', get('a'))": [],                   # doubled quote
    "concat('a\\'b equalget(', get('a'))": [],                   # backslash escape
    "EQUAL(get('a'), 1)": [],                                    # Baserow lower-cases
    "field('Name')": ["field"],
    "totext(get('a'))": ["totext"],
    "encode_uri_component(get('a'))": [],
    "": [],
}
for formula, want in CASES.items():
    got = unknown_functions(formula)
    if got != want:
        fails.append("%r -> %r, want %r" % (formula, got, want))

router = {"type": "router", "edges": [{"label": "Expired",
          "condition": {"formula": "equalget('previous_node.1.id')", "mode": "simple"}}]}
msgs = describe_problems(router)
if not (len(msgs) == 1 and "'equal' and 'get'" in msgs[0] and "Expired" in msgs[0]):
    fails.append("router message: %r" % msgs)

# Raw mode is plain text, never parsed by Baserow.
if describe_problems({"body_content": {"formula": "totext(1)", "mode": "raw"}}):
    fails.append("raw-mode formula was checked")

# The schema Baserow returns carries TABLE field formulas; an editor that echoes
# it back must not be refused for them (3 of 29 live nodes did, before the skip).
echoed = {"type": "local_baserow_rows_updated",
          "schema": {"items": {"properties": {"field_1": {"metadata": {
              "formula": "if(not(isblank(field('A'))), totext(1), '')"}}}}}}
if describe_problems(echoed):
    fails.append("schema metadata formula was checked")

if fails:
    print("FAIL automation formula check")
    for f in fails:
        print("  " + f)
    sys.exit(1)
print("PASS automation formula check -- %d formulas, router/raw/schema cases" % len(CASES))
