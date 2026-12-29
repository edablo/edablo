#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2695 -- what one request may build: Text widget copy, matrix and scheduler paper,
pivot texts, rollup formulas, "is any of" lists. Ordinary input reads as before.
    python3 backend/scripts/test_size_limits.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.scripts.skip_policy import skip_import   # noqa: E402

try:
    from backend import compose_text as CT, conditional_rollup as CR, filters_sql as FS
    from backend import pdf_instruments as PI
except ImportError as e:
    skip_import("test_size_limits", e)

FAILS = []


def ok(name, cond, detail=""):
    print(("  ok   " if cond else "  FAIL ") + name + ("" if cond else "  -> %r" % (str(detail)[:200],)))
    if not cond:
        FAILS.append(name)


# -- Text widget copy
look = CT.make_lookup({"A": "a", "L": ["x", "y"], "Long": "z" * 100_000}, {})
ok("replace still replaces", CT.resolve_tokens('{{A | replace("a","bb")}}', look) == "bb")
ok("join still joins", CT.resolve_tokens('{{L | join(" and ")}}', look) == "x and y")
grown = CT.resolve_tokens("{{A" + ' | replace("a","aa")' * 40 + "}}", look)
ok("a doubling chain stops growing", 0 < len(grown) <= CT.MAX_TOKEN_TEXT, len(grown))
out = CT.resolve_tokens('{{L | join("%s")}}' % ("-" * CT.MAX_TOKEN_TEXT), look)
ok("a huge separator is not used", out == "x, y", len(out))
out = CT.resolve_tokens("{{Long}}" * 1000, look)
ok("repeated tokens stop at the total", len(out) <= CT.MAX_RESOLVED + 100_000, len(out))
ok("one long value still prints", len(CT.resolve_tokens("{{Long}}", look)) == 100_000)

# -- matrix and scheduler paper
rows = [{"kind": "data", "rowid": 1, "val": {"f": "Pump " + "q" * 100_000}, "chips": {}}]
PI._view_rows = lambda *a: (rows, False)
PI._row_paint = lambda *a: None
lanes = [{"key": "a", "label": "Lane"}] * 500
state = {"fieldIds": ["f"], "matrix": {"rows": lanes, "cols": lanes[:200],
                                       "cells": [{"rowid": 1, "row": "a", "col": "a"}] * 3}}
html = PI._render_matrix({"id": "w"}, state, None, "p")
ok("one lane per key, each card once", html.count('class="mx-card"') == 3, html.count('class="mx-card"'))
ok("a card's text is cut", len(html) < 10_000, len(html))
state = {"fieldIds": ["f"], "scheduler": {"lanes": lanes, "blocks": [{"rowid": 1, "key": "a"}] * 3}}
html = PI._render_scheduler({"id": "w"}, state, None, "p")
ok("scheduler: each block once", html.count('class="sd-blk"') == 3 and len(html) < 10_000, len(html))

# -- rollups
ok("nesting is unchanged", CR._nest_binary("or", ["a", "b", "c"]) == "or(a, or(b, c))"
   and CR._nest_binary("and", ["a"]) == "a" and CR._nest_binary("or", []) is None)
ok("values is replaced", CR._substitute_values("sum(values)", "x") == "sum(x)")
ok("a result beyond any formula is refused", CR._substitute_values("values," * 5000, "y" * 1000) is None)
base = {"rollupId": "r", "kind": "count", "linkFieldId": "field_1"}
cond = {"type": "condition", "field": "field_2", "operator": "contains", "value": "v"}
ok("an ordinary rollup is valid",
   CR.validate({"rollups": [dict(base, filter={"conditions": [cond] * 20})]}) == [])
ok("a huge value is refused",
   CR.validate({"rollups": [dict(base, filter={"conditions": [dict(cond, value="v" * 60_000)]})]}) != [])
ok("a huge aggregation is refused", CR.validate({"rollups": [dict(base, aggFormula="values," * 5000)]}) != [])


# -- "is any of" lists
class _C:
    val = sval = ",".join(["NO"] * 1000 + ["Yes"])


ok("each listed item counts once", FS._Cond.csv.fget(_C()) == ["NO", "Yes"])

print("FAILED: %d" % len(FAILS) if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
