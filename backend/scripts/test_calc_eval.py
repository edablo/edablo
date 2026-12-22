#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# T1310 regression: the What-if calculator evaluates formulas over named inputs,
# chains results, and reports per-formula errors without failing the batch.
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from backend.router_calc import evaluate, CalcFormula  # noqa: E402

FAILS = []
def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond: FAILS.append(label)

F = lambda k, f, l="": CalcFormula(key=k, formula=f, label=l)
r = evaluate({"Price": 100, "Qty": 3, "Margin": 0.2},
             [F("net", "field('Price') * field('Qty')"),
              F("gross", "field('net') * (1 + field('Margin'))"),
              F("bad", "field('Nope') +"),
              F("txt", "concat('x', field('Qty'))")])
check("simple product", r["net"]["error"] is None and str(r["net"]["value"]).replace(" ", "") in ("300", "300.0"))
check("chained formula reads an earlier result", r["gross"]["error"] is None and str(r["gross"]["value"]).replace(" ", "").startswith("360"))
check("a broken formula reports its own error only", r["bad"]["error"] and r["net"]["error"] is None)
check("text result is returned as text", r["txt"]["error"] is None and str(r["txt"]["value"]).startswith("x"))
check("empty formula is empty, not an error", evaluate({}, [F("e", "")])["e"] == {"value": "", "error": None})
check("missing input reads as empty, not a crash", isinstance(evaluate({}, [F("m", "field('Missing')")])["m"], dict))
r2 = evaluate({"Price": 10}, [F("net", "field('Price') * 2", "Net"), F("gross", "field('Net') + 1")])
check("a later formula reads an earlier one by its LABEL", r2["gross"]["error"] is None and str(r2["gross"]["value"]).replace(" ", "") in ("21", "21.0"))

# T2192: every sign and function the formula bar offers is one this evaluator computes.
import re  # noqa: E402
_js = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "frontend/src/widgets/Calculator/formulaHelper.js"), encoding="utf-8").read()
_list = lambda name: re.findall(r"'([^']+)'", re.search(r"export const %s = \[(.*?)\]" % name, _js).group(1))
WANT = {"+": "8", "-": "4", "*": "12", "/": "3", "=": "false", "<>": "true", "<": "false", ">": "true", "<=": "false", ">=": "true"}
OPS = _list("OPERATORS") + _list("COMPARISONS")
check("the bar offers exactly the evaluator's signs", sorted(OPS) == sorted(WANT))
for op in OPS:
    got = evaluate({"a": 6, "b": 2}, [F("x", "field('a') %s field('b')" % op)])["x"]
    check("6 %s 2 = %s" % (op, WANT[op]), got == {"value": WANT[op], "error": None})
CALLS = {"if": ("if(1 = 1, 5, 6)", "5"), "and": ("and(1 = 1, 1 = 2)", "false"), "or": ("or(1 = 1, 1 = 2)", "true"), "not": ("not(1 = 2)", "true"),
         "round": ("round(2.345, 1)", "2.3"), "abs": ("abs(-4)", "4"), "greatest": ("greatest(1, 9, 3)", "9"), "least": ("least(4, 2, 3)", "2")}
check("every function button has a case here", sorted(_list("FUNCTIONS")) == sorted(CALLS))
for fn, (src, want) in CALLS.items():
    check("%s -> %s" % (src, want), evaluate({}, [F("x", src)])["x"] == {"value": want, "error": None})
print("\n%d failure(s)" % len(FAILS) if FAILS else "\nALL PASS")
sys.exit(1 if FAILS else 0)
