#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2535: search() takes the text first and the part second. The list under "Show formulas"
and the text for AI assist once said the opposite, and a formula written that way is always 0."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from backend.baserow_formula_reference import FORMULA_FUNCTIONS, FORMULA_SYNTAX
from backend.formula_eval import _f_search

fails = []
if _f_search(["abc-d", "-"]) != 4.0:
    fails.append("the evaluator no longer takes (text, part)")
listed = [f["signature"] for f in FORMULA_FUNCTIONS if f["name"] == "search"]
if listed != ["search(text, part)"]:
    fails.append("the list of formulas says %r" % listed)
if "search(text, part)" not in FORMULA_SYNTAX:
    fails.append("the AI text does not say search(text, part)")
if "haystack" in FORMULA_SYNTAX:
    fails.append("the AI text still names needle/haystack")
print("FAIL " + "; ".join(fails) if fails else "PASS search() is described as search(text, part)")
sys.exit(1 if fails else 0)
