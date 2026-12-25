#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_formula_eval.py
Regression guard for T10 S3 formula_eval (the safe single-row preview evaluator).
Run: python3 backend/scripts/test_formula_eval.py   (pure python, no DB, no deps)

Exercises the real evaluator against synthetic rows: text/number/logic/date
functions, link/multiselect array aggregation, operators, comparisons, and the
graceful-failure paths (unsupported function, unknown field, parse error,
division by zero). Exit 0 = all pass, 1 = any fail.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from backend.formula_eval import eval_formula  # noqa: E402

PASS = 0
FAIL = 0


def chk(label, formula, row, exp_value=None, exp_error=False, exp_unsupported=False):
    global PASS, FAIL
    value, error, unsupported = eval_formula(formula, row)
    ok = True
    detail = ""
    if exp_error:
        ok = error is not None
        detail = "expected an error, got value=%r" % (value,)
        if exp_unsupported:
            ok = ok and unsupported
            detail = "expected unsupported error, got error=%r unsupported=%r" % (error, unsupported)
    else:
        ok = error is None and value == exp_value
        detail = "got value=%r error=%r, expected %r" % (value, error, exp_value)
    if ok:
        PASS += 1
        print("PASS  " + label + "  => " + repr(value if not exp_error else error))
    else:
        FAIL += 1
        print("FAIL  " + label + "  " + detail)


print("=== text ===")
chk("concat", "concat(field('First'), ' ', field('Last'))", {"First": "Ada", "Last": "Lovelace"}, "Ada Lovelace")
chk("upper", "upper(field('x'))", {"x": "abc"}, "ABC")
chk("lower", "lower('HeLLo')", {}, "hello")
chk("trim", "trim('  hi  ')", {}, "hi")
chk("length", "length(field('x'))", {"x": "hello"}, "5")
chk("left", "left(field('x'), 3)", {"x": "abcdef"}, "abc")
chk("right", "right(field('x'), 2)", {"x": "abcdef"}, "ef")
chk("contains true", "contains(field('x'), 'cd')", {"x": "abcdef"}, "true")
chk("contains false", "contains(field('x'), 'zz')", {"x": "abcdef"}, "false")
chk("search position", "search('abcdef', 'cd')", {}, "3")

print("=== number ===")
chk("multiply fields", "field('Qty') * field('Price')", {"Qty": 3.0, "Price": 2.5}, "7.5")
chk("no binary tail (T2494)", "field('Price') * 1.2", {"Price": 48.5}, "58.2")
chk("binary tail of a whole number", "field('x') * 100", {"x": 1.1}, "110")
chk("small steps stay", "field('x') / 3", {"x": 1.0}, "0.333333333333333")
chk("add numbers", "field('a') + field('b')", {"a": 2.0, "b": 3.0}, "5")
chk("concat via + (text)", "field('a') + field('b')", {"a": "x", "b": "y"}, "xy")
chk("round", "round(field('x'), 1)", {"x": 3.14159}, "3.1")
# T2593: a half goes away from zero, as in Postgres; float dust below the half does not decide
chk("round half cent", "round(field('x') * 0.19, 2)", {"x": 382.5}, "72.68")
chk("round half even digit", "round(field('x'), 0)", {"x": 2.5}, "3")
chk("round negative half", "round(field('x'), 0)", {"x": -2.5}, "-3")
chk("round below half", "round(field('x'), 2)", {"x": 72.6749}, "72.67")
chk("round huge", "round(field('x'), 12)", {"x": 1e20}, "100000000000000000000")
chk("abs", "abs(0 - field('x'))", {"x": 5.0}, "5")
chk("greatest", "greatest(field('a'), field('b'), 10)", {"a": 3.0, "b": 7.0}, "10")
chk("tonumber", "tonumber('42') + 1", {}, "43")
chk("division by zero", "field('x') / 0", {"x": 5.0}, exp_error=True)

print("=== logic ===")
chk("if many", "if(field('Qty') > 2, 'many', 'few')", {"Qty": 3.0}, "many")
chk("if few", "if(field('Qty') > 2, 'many', 'few')", {"Qty": 1.0}, "few")
chk("nested if", "if(field('n') = 1, 'one', if(field('n') = 2, 'two', 'other'))", {"n": 2.0}, "two")
chk("and", "and(field('a'), field('b'))", {"a": True, "b": False}, "false")
chk("or", "or(field('a'), field('b'))", {"a": True, "b": False}, "true")
chk("not", "not(field('a'))", {"a": False}, "true")
chk("isblank true", "isblank(field('x'))", {"x": ""}, "true")
chk("when_empty fallback", "when_empty(field('Nick'), field('First'))", {"Nick": "", "First": "Ada"}, "Ada")
chk("when_empty keep", "when_empty(field('Nick'), field('First'))", {"Nick": "Ace", "First": "Ada"}, "Ace")
chk("eq number", "field('a') = 5", {"a": 5.0}, "true")
chk("neq", "field('a') <> 5", {"a": 4.0}, "true")
chk("ge", "field('a') >= 10", {"a": 10.0}, "true")

print("=== dates ===")
chk("date_diff day", "date_diff('day', field('A'), field('B'))", {"A": "2026-01-01", "B": "2026-01-10"}, "9")
chk("date_diff month", "date_diff('month', field('A'), field('B'))", {"A": "2026-01-15", "B": "2026-04-15"}, "3")
chk("datetime_format", "datetime_format(field('D'), 'YYYY-MM-DD')", {"D": "2026-01-09T12:00:00"}, "2026-01-09")
chk("year", "year(field('D'))", {"D": "2026-01-09"}, "2026")
chk("month", "month(field('D'))", {"D": "2026-01-09"}, "1")

print("=== arrays (links / multi-select) ===")
chk("join", "join(field('Tags'), ', ')", {"Tags": ["a", "b", "c"]}, "a, b, c")
chk("count", "count(field('Links'))", {"Links": ["x", "y"]}, "2")
chk("count blank", "count(field('Links'))", {"Links": []}, "0")
chk("sum", "sum(field('Nums'))", {"Nums": [1.0, 2.0, 3.0]}, "6")

print("=== graceful failure ===")
chk("unsupported function", "regex_replace(field('x'), 'a', 'b')", {"x": "a"}, exp_error=True, exp_unsupported=True)
chk("unknown field", "field('Nope')", {"x": 1.0}, exp_error=True)
chk("parse error", "concat(", {}, exp_error=True)
chk("blank formula", "", {}, "")

# today()/now() must not error and should look date-ish (non-deterministic value)
v, e, _u = eval_formula("datetime_format(today(), 'YYYY')", {})
if e is None and v and len(v) == 4:
    PASS += 1
    print("PASS  today() year => " + repr(v))
else:
    FAIL += 1
    print("FAIL  today() year  got value=%r error=%r" % (v, e))

# T2207 (GlitchTip EDABLO-BACKEND-6L): a wrong argument count is a half-typed
# formula, never a crash. sum() reached a[0] and raised IndexError, which the
# catch-all turned into "Could not evaluate: ..." AND a tracker issue. Sweep every
# registered function with 0..4 arguments: none may reach the catch-all.
from backend.formula_eval import _FUNCS  # noqa: E402
for _name in sorted(_FUNCS):
    for _n in range(5):
        _f = _name + "(" + ", ".join(["'1'"] * _n) + ")"
        _v, _e, _u = eval_formula(_f, {})
        if _e and _e.startswith("Could not evaluate"):
            FAIL += 1
            print("FAIL  %s reached the catch-all: %s" % (_f, _e))
        else:
            PASS += 1
chk("sum() asks for its argument", "sum()", {}, exp_error=True)
chk("sum(field) still works", "sum(field('L'))", {"L": [1, 2]}, exp_value="3")

print()
if FAIL:
    print("FAIL %d / %d" % (FAIL, PASS + FAIL))
    sys.exit(1)
print("OK %d passed" % PASS)
sys.exit(0)
