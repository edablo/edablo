#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_calc_limits.py -- T1340 (audit 2026-09-02, K-2).

POST /api/calc/eval is reachable by ANY signed-in user, and until T1340 nothing
bounded the SIZE of what it built. Concatenation is a multiplier: one formula
holds ~50 `field('x')+` terms before the depth guard bites, each result rejoins
the row as an input to the next formula, so a 1 KB input becomes 50 KB, then
2.5 MB, then 125 MB. Measured on the sandbox before the fix: 5 formulas ->
http=200, 11 111 167 bytes.

Three layers are pinned here, because each one alone leaves a hole:
  * formula_eval.MAX_VALUE_LEN  -- no single VALUE may exceed one cell's worth,
  * router_calc.MAX_ROW_CHARS   -- no CHAIN may accumulate past a megabyte,
  * the Pydantic bound on inputs -- the request cannot seed either of the above.

The first assertion is the one that fails if the cap is deleted: with the cap
lifted the chain's first formula returns a 50 000-character value, which is
exactly what the ceiling exists to stop (verified by temporarily raising
MAX_VALUE_LEN while writing this test).

Run: python3 backend/scripts/test_calc_limits.py   (pure python, no DB, no server)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import backend.router_calc as RC                       # noqa: E402
from backend.formula_eval import MAX_VALUE_LEN         # noqa: E402

FAILS = []


def check(name, got, want):
    if got == want:
        print("  ok   %s" % name)
    else:
        print("  FAIL %s -- got %r, want %r" % (name, got, want))
        FAILS.append(name)


def check_true(name, cond, detail=""):
    check(name + (" " + detail if detail and not cond else ""), bool(cond), True)


def body(inputs, formulas):
    """Through the real Pydantic model, so its bounds are part of the test."""
    return RC.CalcBody(inputs=inputs, formulas=formulas)


def chain(n_terms, n_formulas, input_chars):
    """f0 = x+x+x…, f1 = f0+f0+f0…, … -- the growth shape from the audit."""
    out, prev = [], "x"
    for i in range(n_formulas):
        out.append({"key": "f%d" % i,
                    "formula": "+".join(["field('%s')" % prev] * n_terms),
                    "label": "L%d" % i})
        prev = "L%d" % i
    return body({"x": "A" * input_chars}, out)


print("T1340 -- /api/calc/eval size limits")

print("(a) a concatenation chain cannot grow")
b = chain(50, 3, 1000)
res = RC.evaluate(b.inputs, b.formulas)
sizes = {k: len(str(v.get("value") or "")) for k, v in res.items()}
check_true("no result exceeds MAX_VALUE_LEN", all(n <= MAX_VALUE_LEN for n in sizes.values()),
           "sizes=%r" % (sizes,))
check_true("the whole answer stays small", sum(sizes.values()) <= MAX_VALUE_LEN,
           "total=%d" % sum(sizes.values()))
check_true("the growing formula reports an error", res["f0"]["error"] is not None,
           "f0=%r" % (res["f0"],))
check("the chain's later links cannot read a value that was refused",
      res["f2"]["value"], None)

print("(b) an ordinary calculation is untouched")
b = body({"Qty": 3, "Price": 2.5, "Currency": "EUR"}, [
    {"key": "net", "formula": "field('Qty') * field('Price')", "label": "Net"},
    {"key": "vat", "formula": "round(field('Net') * 0.23, 2)", "label": "VAT"},
    {"key": "gross", "formula": "field('Net') + field('VAT')", "label": "Gross"},
    {"key": "label", "formula": "concat('Total: ', field('Gross'), ' ', field('Currency'))",
     "label": "Label"},
])
res = RC.evaluate(b.inputs, b.formulas)
check("net", res["net"], {"value": "7.5", "error": None})
check("vat reads the previous result by label", res["vat"], {"value": "1.73", "error": None})
check("gross", res["gross"], {"value": "9.23", "error": None})
check("text output", res["label"], {"value": "Total: 9.23 EUR", "error": None})

print("(c) the accumulated row has its own ceiling")
_orig = RC.MAX_ROW_CHARS
RC.MAX_ROW_CHARS = 200          # small enough that a legitimate-sized chain trips it
try:
    b = body({"x": "A" * 60}, [
        {"key": "a", "formula": "field('x') + field('x')", "label": "Alpha"},
        {"key": "b", "formula": "field('Alpha') + field('x')", "label": "Beta"},
    ])
    res = RC.evaluate(b.inputs, b.formulas)
    check_true("the formula that overflows the row is refused",
               res["a"]["error"] is not None, "a=%r" % (res["a"],))
    check_true("and the error names it", "Alpha" in (res["a"]["error"] or ""),
               "a=%r" % (res["a"],))
    check_true("a refused result never joins the row",
               "Unknown field" in (res["b"]["error"] or ""), "b=%r" % (res["b"],))
finally:
    RC.MAX_ROW_CHARS = _orig

print("(d) the request cannot seed the chain")
try:
    body({"x": "A" * (MAX_VALUE_LEN + 1)}, [])
    check("oversized input value rejected", "accepted", "rejected")
except Exception as e:                                  # pydantic.ValidationError
    check("oversized input value rejected", type(e).__name__, "ValidationError")
try:
    body({"k" * (RC.MAX_INPUT_KEY + 1): 1}, [])
    check("oversized input key rejected", "accepted", "rejected")
except Exception as e:
    check("oversized input key rejected", type(e).__name__, "ValidationError")
b = body({"x": "A" * 10}, [])
check("an ordinary input still validates", b.inputs, {"x": "A" * 10})

# ── T1427: a number the evaluator cannot represent ──────────────────────────
# Pydantic lets a JSON integer of ~4300 digits through (5000 is refused as "number
# out of range"), so `field('a')*2` reached float() with an int no float can hold.
# OverflowError is not a FormulaError, so it fell into eval_formula's defensive
# `except Exception`, which calls swallow() -- a tracker issue per request, with
# the trigger chosen by whoever typed the number. It belongs with "Not a number",
# not in the arm that means "the evaluator has a gap".
from backend.formula_eval import eval_formula                # noqa: E402

for label, val in (("a 4000-digit integer", int("9" * 4000)),
                   ("+infinity", float("inf")),
                   ("-infinity", float("-inf")),
                   ("NaN", float("nan"))):
    value, err, unsupported = eval_formula("field('a') * 2", {"a": val})
    check("%s is refused, not swallowed" % label, (value, err), (None, "Number too large"))
    check_true("%s is not reported as an evaluator gap" % label, not unsupported)

# Guarding the INPUT alone left half the hole open, measured on beta: 1e308 is a
# finite value that passes _to_num, and the multiplication is where it overflows,
# so the widget answered "inf". A calculator that answers "inf" has not
# calculated anything -- the result is refused the same way the input is.
for label, val, formula in (("an operation that overflows", 1e308, "field('a') * 2"),
                            ("an operation that overflows negative", -1e308, "field('a') * 2")):
    value, err, unsupported = eval_formula(formula, {"a": val})
    check("%s is refused, not shown as inf" % label, (value, err), (None, "Number too large"))

# CONTROL: the refusal must be about the SIZE, not about large-looking input in
# general -- a limiter that also rejects ordinary numbers is a broken calculator.
check_true("a representable 1e308 still evaluates on its own",
           eval_formula("field('a')", {"a": 1e308})[0] is not None)
check_true("...and so does an operation that stays in range",
           eval_formula("field('a') / 2", {"a": 1e308})[0] is not None)
check("a big but representable number still evaluates",
      eval_formula("field('a') * 2", {"a": 10 ** 300})[0] is not None, True)
check("an ordinary number still evaluates", eval_formula("field('a') * 2", {"a": 7})[0], "14")
check("a numeric string still evaluates", eval_formula("field('a') * 2", {"a": "3.5"})[0], "7")
check("text is still refused with its OWN message, not this one",
      eval_formula("field('a') * 2", {"a": "abc"})[1], "Not a number: abc")

print("")
if FAILS:
    print("FAILED: %d" % len(FAILS))
    for f in FAILS:
        print("  - %s" % f)
    sys.exit(1)
print("all calc-limit checks passed")
