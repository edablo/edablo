#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_stat_operator_coverage.py

Regression guard for the audit-2026-08-26 K-1 class: the PYTHON filter
evaluator behind /api/stat (`router_stat._eval_cond`) speaking a different
operator vocabulary from the SQL compiler (`filters_sql`) that answers the same
question for the same tile.

Two independent things are proven here, because the bug needed both to hide:

  1. COVERAGE -- every operator name `filters_sql` knows is either understood
     by `router_stat` (OP_ALIAS / CANONICAL_OPS) or listed in UNSUPPORTED_OPS
     as a deliberate gap. A name that is neither is the exact state K-1 was
     found in: `date_is_before` reached `_eval_cond`, matched no branch, and
     fell out of a fail-open default as True. This half FAILS when filters_sql
     learns a new operator and router_stat is left behind -- which is how the
     original divergence happened, silently, over months.

  2. BEHAVIOUR -- `date_is_before` and friends actually FILTER. Coverage alone
     would have passed on a wrong alias, so each date operator is run against
     rows on both sides of its boundary. The pre-fix behaviour is reproduced
     on purpose (by removing the aliases at runtime) to show that WITHOUT them
     both rows pass: a tile that counts the whole table and looks plausible.

Plus: an unevaluable operator must still answer WIDER (True -- the SQL half of
this endpoint drops such a condition too, and two policies for one tile would
mean two different numbers) while LOGGING the drop exactly once per condition,
not once per row.

Pure python, zero DB. Exit 0 = all pass.
"""
import logging
import os
import re
import sys

# KL-184: load through the PACKAGE, not as a top-level module -- these modules
# use relative imports and have no second life as scripts.
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, _ROOT)

from backend import router_stat as RS                      # noqa: E402
from backend.filters_sql import _OP_ALIASES                # noqa: E402
from backend import filters_sql as _FS                     # noqa: E402
from backend import filter_ops as _FO                      # noqa: E402

PASS = 0
FAIL = 0


def chk(label, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("PASS  " + label)
    else:
        FAIL += 1
        print("FAIL  " + label + "  " + str(detail))


def cond(field, operator, value="", uidt=""):
    return {"type": "condition", "field": field, "operator": operator,
            "value": value, "fieldUidt": uidt}


def ev(row, c, seen=None):
    return RS._eval_cond(row, c, {}, seen if seen is not None else set())


def classify(op):
    """How router_stat accounts for `op`: understood, deliberate gap, or NOT."""
    if op in RS.OP_ALIAS or op in RS.CANONICAL_OPS:
        return "known"
    if op in RS.UNSUPPORTED_OPS:
        return "unsupported"
    return "MISSING"


# ─────────────────────────────────────────────────────────────────
# 1. COVERAGE vs filters_sql
# ─────────────────────────────────────────────────────────────────
print("── coverage: filters_sql vocabulary ──")

# Both halves of the alias table are real names on the wire: the KEYS are what
# FilterControl / picker filters save into page configs, the VALUES are what
# `toWhereString` emits and what a tree authored in backend spelling carries.
# `_eval_cond` can be handed either.
FOREIGN = sorted(set(_OP_ALIASES) | set(_OP_ALIASES.values()))
missing = [op for op in FOREIGN if classify(op) == "MISSING"]
chk("every filters_sql operator is accounted for in router_stat (%d names)" % len(FOREIGN),
    not missing, "unaccounted: %r" % (missing,))

# The K-1 names specifically, spelled out so a future reader sees WHICH ones
# were lost and a regression names itself instead of hiding in a count.
#
# T1173 changed what "accounted for" MEANS for these six. They used to be
# aliased onto lt/gt/eq -- which fixed K-1 but truncated every PERIOD token,
# because `date_is this_month` then asked "is it the 1st of the month?". They
# are canonical now and evaluated as SPANS, through the same `date_tokens`
# functions the PDF renderer uses. So the assertion is no longer "aliases to
# lt": it is "this evaluator decides it itself".
K1_DATE_OPS = ("date_is", "date_is_not", "date_is_before",
               "date_is_on_or_before", "date_is_after", "date_is_on_or_after")
for op in K1_DATE_OPS:
    chk("%s is decided by router_stat itself" % op, op in RS.CANONICAL_OPS,
        "classify=%r" % (classify(op),))
    # ...and the SQL half must agree that it is a date operator rather than a
    # comparison, or the tile and the grid under it disagree again.
    chk("%s is a date operator on the SQL side too" % op, op in _FS._OPS_DATE,
        "not in filters_sql._OPS_DATE")

# The span reading is the point, so measure it rather than trusting the name:
# on 2026-08-27, `date_is this_month` must accept the 5th of THIS month.
import datetime as _pydt                                             # noqa: E402
import decimal as _dec                                               # noqa: E402 -- T2262
_this_month_day = _pydt.date.today().replace(day=5).isoformat()
chk("date_is this_month accepts a mid-month day (period, not first-of-month)",
    ev({"D": _this_month_day}, cond("D", "date_is", "this_month", "Date")))
chk("date_is this_month rejects a day outside the month",
    not ev({"D": "2001-03-15"}, cond("D", "date_is", "this_month", "Date")))

# T1173: `RS.OP_ALIAS` IS `filter_ops.OP_ALIASES` now -- one table, imported,
# not a second copy that can drift. That identity is the whole deliverable, so
# assert it: the day someone re-adds a private dict here, this line says so.
chk("router_stat reads the SHARED alias table", RS.OP_ALIAS is _FO.OP_ALIASES,
    "router_stat grew a private copy again")

# Every alias target must be something SOME consumer can decide. router_stat is
# allowed to declare a gap (UNSUPPORTED_OPS); what it may not do is alias a name
# onto something no branch handles -- a silent drop wearing a mapping.
bad_targets = sorted({v for v in RS.OP_ALIAS.values()
                      if v not in RS.CANONICAL_OPS and v not in RS.UNSUPPORTED_OPS})
chk("every alias target is decidable or a declared gap", not bad_targets, bad_targets)

# T1173: the alias table is shared now, so it necessarily CONTAINS names this
# evaluator declares as gaps (`contains_word` is a real FilterControl operator
# and `like_word` is a real thing router_stat cannot do). Overlap is therefore
# expected; what must hold instead is that the declaration is CONSISTENT --
# renaming a gap must not accidentally make it supported. So: UNSUPPORTED_OPS is
# closed under canonicalization.
leaky = sorted({op for op in RS.UNSUPPORTED_OPS
                if _FO.canonical_op(op) not in RS.UNSUPPORTED_OPS})
chk("UNSUPPORTED_OPS is closed under canonicalization", not leaky,
    "aliased into support: %r" % (leaky,))

# ── the vocabulary that is actually SAVED: FilterControl's own map ──
# This is the file the configs are written from, so it is the strongest
# statement of "what can reach _eval_cond". Parsed rather than duplicated,
# because a second copy would drift exactly like the one K-1 was about.
_JS = os.path.join(_ROOT, "frontend", "src", "components", "FilterControl", "utils.js")
if not os.path.exists(_JS):
    print("SKIP  FilterControl/utils.js not present (backend-only checkout)")
else:
    _src = open(_JS, encoding="utf-8").read()
    _m = re.search(r"const OP_TO_BACKEND = \{(.*?)\n\};", _src, re.S)
    pairs = re.findall(r"^\s*([A-Za-z_][A-Za-z0-9_]*):\s*'([a-z_0-9]+)'",
                       _m.group(1), re.M) if _m else []
    chk("OP_TO_BACKEND parsed from FilterControl/utils.js", len(pairs) >= 20,
        "found %d pairs -- map renamed or moved? do not let this check die quietly" % len(pairs))
    ui_missing = sorted({k for k, _ in pairs if classify(k) == "MISSING"} |
                        {v for _, v in pairs if classify(v) == "MISSING"})
    chk("every operator FilterControl saves is accounted for (%d names)" % len(pairs),
        not ui_missing, "unaccounted: %r" % (ui_missing,))

# ─────────────────────────────────────────────────────────────────
# 2. BEHAVIOUR: the date family filters
# ─────────────────────────────────────────────────────────────────
print("\n── behaviour: date operators actually filter ──")

EARLY = {"Due": "2026-05-15"}
LATE = {"Due": "2026-07-01"}
PIVOT = "2026-06-01"

CASES = [
    ("date_is_before",       EARLY, True),  ("date_is_before",       LATE,  False),
    ("date_is_after",        LATE,  True),  ("date_is_after",        EARLY, False),
    ("date_is_on_or_before", EARLY, True),  ("date_is_on_or_before", LATE,  False),
    ("date_is_on_or_after",  LATE,  True),  ("date_is_on_or_after",  EARLY, False),
    ("date_is",              {"Due": PIVOT}, True),
    ("date_is",              EARLY, False),
    ("date_is_not",          EARLY, True),  ("date_is_not", {"Due": PIVOT}, False),
]
for op, row, want in CASES:
    got = ev(row, cond("Due", op, PIVOT, "Date"))
    chk("%s  %s vs %s -> %s" % (op, row["Due"], PIVOT, want), got is want, "got %r" % (got,))

# Boundary day: on_or_before includes it, before does not.
chk("date_is_on_or_before includes the boundary day",
    ev({"Due": PIVOT}, cond("Due", "date_is_on_or_before", PIVOT, "Date")) is True)
chk("date_is_before excludes the boundary day",
    ev({"Due": PIVOT}, cond("Due", "date_is_before", PIVOT, "Date")) is False)

# ── the pre-fix world, reproduced ──
# The K-1 symptom was never really "an alias is missing" -- it was "a name this
# evaluator does not know answers TRUE", which counts the whole table and looks
# plausible. T1173 moved these six from the alias table into the evaluator's own
# date branch, so the way to reproduce the symptom is to take the OPERATOR away
# from that branch, not the alias. `DATE_OP_BASE` is what the branch consults.
_saved_base = dict(RS._dt.DATE_OP_BASE)
try:
    for op in K1_DATE_OPS:
        RS._dt.DATE_OP_BASE.pop(op, None)
    both = [ev(r, cond("Due", "date_is_before", PIVOT, "Date")) for r in (EARLY, LATE)]
    chk("WITHOUT the date branch date_is_before passes every row (the K-1 symptom)",
        both == [True, True], both)
finally:
    RS._dt.DATE_OP_BASE.clear()
    RS._dt.DATE_OP_BASE.update(_saved_base)
chk("date branch restored after the pre-fix simulation",
    RS._dt.DATE_OP_BASE == _saved_base)
chk("with the date branch back, date_is_before filters again",
    [ev(r, cond("Due", "date_is_before", PIVOT, "Date")) for r in (EARLY, LATE)] == [True, False])

# ── date TOKENS, not just literals (the second half of the same silence) ──
# `_resolve_date` used to know five spellings and answer TODAY for everything
# else, so a rule written against `this_month` or `exact_date::…` compared
# against today and looked fine.
chk("exact_date:: token resolves to its day",
    ev({"Due": "2026-05-15"}, cond("Due", "date_is", "exact_date::2026-05-15", "Date")) is True)
chk("exact_date:: token is not just 'today'",
    ev({"Due": "2026-05-15"}, cond("Due", "date_is", "exact_date::2026-05-16", "Date")) is False)
_today = RS._date.today().isoformat()
# T2396: an EMPTY date-formula cell must fail a date operator, not pass it wider
# (the rental demo's "inspections expired" alert counted 58 machines of 58).
for _uidt in ("FormulaDate", "Formula", ""):
    for _empty in (None, ""):
        _seen = set()
        chk(f"empty {_uidt or 'untyped'} cell ({_empty!r}) is not 'before today'",
            RS._eval_cond({"Due": _empty}, cond("Due", "date_is_before", "today", _uidt), {}, _seen) is False)
        chk(f"empty {_uidt or 'untyped'} cell ({_empty!r}) drops nothing", not _seen, _seen)
chk("FormulaDate cell before today still matches",
    ev({"Due": "2001-01-01"}, cond("Due", "date_is_before", "today", "FormulaDate")) is True)
chk("token 'today' still resolves", ev({"Due": _today}, cond("Due", "date_is", "today", "Date")) is True)
chk("legacy token 'oneWeekAgo' survived the switch to date_tokens",
    RS._resolve_date("oneWeekAgo") == RS._date.today() - RS._dt.timedelta(days=7),
    RS._resolve_date("oneWeekAgo"))
chk("token 'this_month' is the 1st, not today",
    RS._resolve_date("this_month").day == 1, RS._resolve_date("this_month"))

# ─────────────────────────────────────────────────────────────────
# 3. Unevaluable operators: WIDER, and out loud
# ─────────────────────────────────────────────────────────────────
print("\n── unevaluable operators warn instead of vanishing ──")


class Capture(logging.Handler):
    def __init__(self):
        logging.Handler.__init__(self, level=logging.WARNING)
        self.records = []

    def emit(self, record):
        self.records.append(record.getMessage())


cap = Capture()
RS._log.addHandler(cap)
_prev_level = RS._log.level
RS._log.setLevel(logging.WARNING)
try:
    seen = set()
    c = cond("Tags", "multiselect_has_all_of", "a,b", "MultiSelect")
    got = RS._eval_cond({"Tags": []}, c, {}, seen)
    chk("unsupported operator answers WIDER (True), matching the SQL half's drop", got is True, got)
    chk("...and says so", len(cap.records) == 1, cap.records)
    chk("...naming the field and the operator",
        cap.records and "Tags" in cap.records[0] and "multiselect_has_all_of" in cap.records[0],
        cap.records)
    chk("...and 'WIDER than saved' so it is greppable next to filters_sql",
        cap.records and "WIDER than saved" in cap.records[0], cap.records)

    # Dedup: _eval_cond runs once per ROW; 500 rows must not mean 500 lines.
    before = len(cap.records)
    for _ in range(500):
        RS._eval_cond({"Tags": []}, c, {}, seen)
    chk("500 more rows add no further warnings (per-request dedup)",
        len(cap.records) == before, len(cap.records) - before)

    # A different condition on the same run is still its own voice.
    cap.records[:] = []
    RS._eval_cond({"Who": []}, cond("Who", "user_is", "7", "Collaborators"), {}, seen)
    chk("a different (field, operator) warns on its own", len(cap.records) == 1, cap.records)

    # An unknown token no longer becomes a silent "today".
    cap.records[:] = []
    got = RS._eval_cond({"Due": "2026-05-15"},
                        cond("Due", "date_is_before", "next_fortnight", "Date"), {}, set())
    chk("unknown date token warns", len(cap.records) == 1 and "next_fortnight" in cap.records[0],
        cap.records)

    # T111-S4 literals: the strict dynamic-value rewrite must not invert.
    cap.records[:] = []
    chk("always_false blocks the row",
        RS._eval_cond({"x": 1}, cond("x", "always_false"), {}, set()) is False)
    chk("always_true passes the row",
        RS._eval_cond({"x": 1}, cond("x", "always_true"), {}, set()) is True)
    chk("neither of them warns (they are decided, not dropped)", not cap.records, cap.records)
finally:
    RS._log.removeHandler(cap)
    RS._log.setLevel(_prev_level)

# ─────────────────────────────────────────────────────────────────
# 4. Regression: the operators that already worked still do
# ─────────────────────────────────────────────────────────────────
print("\n── regression: existing operators unchanged ──")
chk("equal on text", ev({"Name": "abc"}, cond("Name", "equal", "abc")) is True)
chk("not_equal on text", ev({"Name": "abc"}, cond("Name", "not_equal", "abc")) is False)
chk("contains", ev({"Name": "abcdef"}, cond("Name", "contains", "cde")) is True)
chk("contains_not", ev({"Name": "abcdef"}, cond("Name", "contains_not", "zzz")) is True)
chk("unlike (backend spelling of contains_not)",
    ev({"Name": "abcdef"}, cond("Name", "unlike", "cde")) is False)
chk("higher_than", ev({"Qty": 7}, cond("Qty", "higher_than", "5")) is True)
chk("lower_than_or_equal", ev({"Qty": 5}, cond("Qty", "lower_than_or_equal", "5")) is True)
chk("empty", ev({"Name": ""}, cond("Name", "empty")) is True)
chk("not_empty", ev({"Name": "x"}, cond("Name", "not_empty")) is True)
chk("boolean_true on a lookup-wrapped checkbox (T885)",
    ev({"Ok": [{"id": 9, "value": True}]}, cond("Ok", "boolean_true")) is True)
chk("single_select_is_any_of",
    ev({"S": {"value": "Done"}}, cond("S", "single_select_is_any_of", "Done,New")) is True)
chk("date_before (legacy spelling) still filters",
    [ev(r, cond("Due", "date_before", PIVOT, "Date")) for r in (EARLY, LATE)] == [True, False])
chk("group AND", ev({"Qty": 7, "Name": "abc"},
                    {"type": "group", "logicalOperator": "and", "conditions": [
                        cond("Qty", "higher_than", "5"), cond("Name", "equal", "abc")]}) is True)
chk("group OR short-circuits to the true leaf",
    ev({"Qty": 1, "Name": "abc"},
       {"type": "group", "logicalOperator": "or", "conditions": [
           cond("Qty", "higher_than", "5"), cond("Name", "equal", "abc")]}) is True)

# ─────────────────────────────────────────────────────────────────
# 5. T2067: a LOOKUP of a single select nests the option one level deeper
# ─────────────────────────────────────────────────────────────────
print("\n── T2067: lookup of a select ──")
_opt = lambda i, v: {"id": i, "value": {"id": 100 + i, "color": "blue", "value": v}}
PROD = {"St": [_opt(1, "W produkcji")]}
DONE = {"St": [_opt(2, "Zakonczony")]}
BOTH = {"St": [_opt(2, "Zakonczony"), _opt(3, "W produkcji")]}
NONE = {"St": []}
rows = (PROD, DONE, BOTH, NONE)
for op in ("has_any_select_option_equal", "single_select_is_any_of"):
    chk(op + " on lookup->select matches the label",
        [ev(r, cond("St", op, "W produkcji", "Lookup")) for r in rows] == [True, False, True, False])
chk("has_any_select_option_equal with a LIST operand",
    [ev(r, cond("St", "has_any_select_option_equal", ["W produkcji"], "Lookup")) for r in rows]
    == [True, False, True, False])
chk("has_not_select_option_equal on lookup->select",
    [ev(r, cond("St", "has_not_select_option_equal", "W produkcji", "Lookup")) for r in rows]
    == [False, True, False, True])
chk("has_value_equal on lookup->select (some element)",
    [ev(r, cond("St", "has_value_equal", "W produkcji", "Lookup")) for r in rows]
    == [True, False, True, False])
chk("has_not_value_equal on lookup->select (no element)",
    [ev(r, cond("St", "has_not_value_equal", "W produkcji", "Lookup")) for r in rows]
    == [False, True, False, True])
chk("contains on lookup->select reads the label, not the colour",
    [ev(r, cond("St", "contains", "blue", "Lookup")) for r in rows] == [False] * 4
    and [ev(r, cond("St", "contains", "produk", "Lookup")) for r in rows] == [True, False, True, False])
chk("has_value_equal on a scalar lookup (no nesting) still works",
    ev({"N": [{"id": 1, "value": "abc"}]}, cond("N", "has_value_equal", "abc", "Lookup")) is True)
chk("multi-select anyof unchanged",
    ev({"M": [{"id": 1, "value": "A", "color": "red"}]}, cond("M", "multiple_select_has", "A")) is True)
chk("full post-filter counts lookup->select rows (ticket repro shape)",
    len(RS._full_post_filter(list(rows), {"logicalOperator": "and", "conditions": [
        cond("St", "has_any_select_option_equal", "W produkcji", "Lookup")]}, {})) == 2)

# ─────────────────────────────────────────────────────────────────
# 6. T2262: numeric has_value_* over a lookup (GlitchTip #332)
# ─────────────────────────────────────────────────────────────────
# The "Brak na magazynie" tab on northwind saves `has_value_lower_or_equal 0` on a
# Lookup of a stock number. It sat in UNSUPPORTED_OPS, so the tab count was the
# WHOLE table (4843) where the SQL half said 8. Element rule = the SQL guard
# `jsonb_typeof(elem->'value') = 'number'`: strings/bools/nulls never compare.
print("\n── T2262: lookup numeric has_value_* ──")
_n = lambda *vs: {"S": [{"id": i, "value": v} for i, v in enumerate(vs)]}
ZERO, NEG, POS, MULTI = _n(0), _n(-2.5), _n(25), _n(25, 0)
EMPTY, ABSENT, TXT, MIXED = {"S": []}, {"S": None}, _n("0", "-1"), _n(None, True, "0", 3)
NROWS = (ZERO, NEG, POS, MULTI, EMPTY, ABSENT, TXT, MIXED)
EXPECT = {   # operand 0, one bool per row of NROWS
    "has_value_lower_or_equal":      [True, True, False, True, False, False, False, False],
    "has_value_lower":               [False, True, False, False, False, False, False, False],
    "has_value_higher":              [False, False, True, True, False, False, False, True],
    "has_value_higher_or_equal":     [True, False, True, True, False, False, False, True],
}
for op, want in EXPECT.items():
    neg = op.replace("has_", "has_not_", 1)
    for name, exp in ((op, want), (neg, [not w for w in want])):
        s = set()
        got = [ev(r, cond("S", name, "0", "Lookup"), s) for r in NROWS]
        chk("%s 0 over lookup (empty, multi, text numbers)" % name, got == exp, got)
        chk("%s is evaluated, not dropped" % name, not s, s)
        chk("%s is decided by router_stat itself" % name, classify(name) == "known", classify(name))
chk("has_value_lower_or_equal: decimal operand and Decimal element",
    ev({"S": [{"id": 1, "value": _dec.Decimal("1.50")}]},
       cond("S", "has_value_lower_or_equal", "1.5", "Lookup")) is True)
_s = set()   # T2298 (the maintainer 2026-11-30): a TEXT operand gets Baserow's answer, not a drop
chk("text operand -> no row matches, nothing dropped (twin of _lk_num FALSE)",
    ev(POS, cond("S", "has_value_lower_or_equal", "abc", "Lookup"), _s) is False and not _s, _s)
chk("text operand on has_not_ -> every row matches (twin of _lk_num TRUE)",
    ev(POS, cond("S", "has_not_value_lower_or_equal", "abc", "Lookup"), _s) is True and not _s, _s)
chk("comma operand is a decimal: 25 <= '25,0'",
    ev(POS, cond("S", "has_value_lower_or_equal", "25,0", "Lookup"), _s) is True and not _s, _s)
chk("blank operand -> dropped WIDER, out loud (SQL half drops it too)",
    ev(POS, cond("S", "has_value_lower_or_equal", " ", "Lookup"), _s) is True and len(_s) == 1, _s)
chk("ticket repro shape: post-filter keeps only stock <= 0 rows",
    len(RS._full_post_filter(list(NROWS), {"logicalOperator": "and", "conditions": [
        cond("S", "has_value_lower_or_equal", "0", "Lookup")]}, {})) == 3)

print("\n%d passed, %d failed" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
