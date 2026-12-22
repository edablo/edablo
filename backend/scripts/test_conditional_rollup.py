#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_conditional_rollup.py
Regression guard for T9 conditional_rollup — the pure generator that compiles a
structured rollup/count + a FilterControl filter tree into a Baserow Formula
string. Run: python3 backend/scripts/test_conditional_rollup.py (pure python).

Covers BOTH modes (kind="rollup" sum/avg/min/max/count/every/any over a target
field, and kind="count" of the linked records), every supported Baserow filter
operator, AND/OR + nested groups + 3-way binary nesting, type-aware values,
unsupported-operator + broken-field verdicts, conditional lookup, free-form
rollup aggregation (`values`), rename-safety, and
normalize / validate. Exit 0 = all pass, 1 = any fail.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import backend.conditional_rollup as cr  # noqa: E402
from backend import rollup_join  # noqa: E402

PASS = 0
FAIL = 0


def chk(label, got, expected):
    global PASS, FAIL
    if got == expected:
        PASS += 1
        print("PASS  " + label)
    else:
        FAIL += 1
        print("FAIL  " + label + "\n        got      = " + repr(got)
              + "\n        expected = " + repr(expected))


def chk_true(label, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("PASS  " + label)
    else:
        FAIL += 1
        print("FAIL  " + label + "  " + detail)


# Live-schema fixtures (field_id -> name / type).
NAMES = {
    "field_8801": "Fees",      # link_row
    "field_8810": "Amount",    # number
    "field_8812": "Type",      # single_select
    "field_8814": "Qty",       # number
    "field_8816": "Done",      # boolean
}
TYPES = {
    "field_8801": "link_row",
    "field_8810": "number",
    "field_8812": "single_select",
    "field_8814": "number",
    "field_8816": "boolean",
}
LINK, AMOUNT, TYPE, QTY, DONE = "field_8801", "field_8810", "field_8812", "field_8814", "field_8816"
DATEF, CONTR = "field_8820", "field_8822"
NAMES["field_8820"], NAMES["field_8822"] = "PaidOn", "Contractor"
TYPES["field_8820"], TYPES["field_8822"] = "date", "link_row"


def C(field, operator, value=""):
    return {"type": "condition", "field": field, "operator": operator, "value": value}


def G(logical, *conds):
    return {"type": "group", "logicalOperator": logical, "conditions": list(conds)}


def F(logical, *conds):
    return {"logicalOperator": logical, "conditions": list(conds)}


def R(**kw):
    base = {
        "rollupId": "cr_test", "fieldId": None, "name": "X", "kind": "rollup",
        "linkFieldId": LINK, "targetFieldId": AMOUNT, "agg": "sum",
        "filter": F("and"),
    }
    base.update(kw)
    return base


def f(rollup, names=None, types=None):
    return cr.build_formula(rollup, names or NAMES, types or TYPES)


def cnt(cond, names=None):
    """Formula for a count over Fees with a single condition (handy for testing
    the operator mapper end to end)."""
    return f(R(kind="count", targetFieldId=None, filter=F("and", cond)), names)["formula"]


# ── literal escaping ─────────────────────────────────────────────
chk("literal: plain", cr._str_literal("Amount"), "'Amount'")
chk("literal: apostrophe -> double quotes", cr._str_literal("O'Brien"), '"O\'Brien"')
chk("literal: double quote -> single quotes", cr._str_literal('say "hi"'), "'say \"hi\"'")

# T2512 (R3-03-07): a backslash is an ordinary character of the text, never doubled;
# before the closing quote it used to swallow the quote (checked on Baserow's parser).
chk("literal: a backslash inside is left alone", cr._str_literal("C:\\dir"), "'C:\\dir'")
chk("literal: a backslash at the end does not swallow the quote",
    cr._str_literal("C:\\dir\\"), "left('C:\\dir\\ ', 7)")
chk("literal: both quotes and a backslash inside: the backslash is not doubled",
    cr._str_literal("a\\b'c\"d"), "'a\\b\\'c\"d'")
chk("literal: both quotes and a backslash before the quote",
    cr._str_literal("a\\'c\"d"), "concat(left('a\\ ', 2), \"'\", 'c\"d')")

# ── rollup aggregations (no filter) ──────────────────────────────
chk("rollup sum", f(R(agg="sum"))["formula"], "sum(lookup('Fees', 'Amount'))")
chk("rollup avg", f(R(agg="avg"))["formula"], "avg(lookup('Fees', 'Amount'))")
chk("rollup min", f(R(agg="min"))["formula"], "min(lookup('Fees', 'Amount'))")
chk("rollup max", f(R(agg="max"))["formula"], "max(lookup('Fees', 'Amount'))")
chk("rollup count", f(R(agg="count"))["formula"], "count(lookup('Fees', 'Amount'))")
chk("rollup every", f(R(agg="every"))["formula"], "every(lookup('Fees', 'Amount'))")
chk("rollup any", f(R(agg="any"))["formula"], "any(lookup('Fees', 'Amount'))")

# ── count mode ───────────────────────────────────────────────────
chk("count (no filter)", f(R(kind="count", targetFieldId=None))["formula"], "count(field('Fees'))")
chk("count + 1 cond", cnt(C(TYPE, "equal", "serwis")),
    "count(filter(field('Fees'), lookup('Fees', 'Type') = 'serwis'))")

# ── rollup + filter ──────────────────────────────────────────────
chk("rollup sum + 1 cond",
    f(R(filter=F("and", C(TYPE, "equal", "serwis"))))["formula"],
    "sum(filter(lookup('Fees', 'Amount'), lookup('Fees', 'Type') = 'serwis'))")

# ── junctions + nesting ──────────────────────────────────────────
chk("2 cond AND",
    f(R(filter=F("and", C(TYPE, "equal", "serwis"), C(QTY, "higher_than", "5"))))["formula"],
    "sum(filter(lookup('Fees', 'Amount'), and(lookup('Fees', 'Type') = 'serwis', lookup('Fees', 'Qty') > 5)))")
chk("2 cond OR",
    f(R(filter=F("or", C(TYPE, "equal", "serwis"), C(QTY, "higher_than", "5"))))["formula"],
    "sum(filter(lookup('Fees', 'Amount'), or(lookup('Fees', 'Type') = 'serwis', lookup('Fees', 'Qty') > 5)))")
chk("3 cond AND nested binary",
    f(R(filter=F("and", C(TYPE, "equal", "serwis"), C(QTY, "higher_than", "5"), C(DONE, "boolean", "true"))))["formula"],
    "sum(filter(lookup('Fees', 'Amount'), and(lookup('Fees', 'Type') = 'serwis', "
    "and(lookup('Fees', 'Qty') > 5, lookup('Fees', 'Done') = true))))")
chk("nested group (AND of cond + OR group)",
    f(R(filter=F("and", C(TYPE, "equal", "serwis"),
                 G("or", C(QTY, "higher_than", "5"), C(QTY, "lower_than", "2")))))["formula"],
    "sum(filter(lookup('Fees', 'Amount'), and(lookup('Fees', 'Type') = 'serwis', "
    "or(lookup('Fees', 'Qty') > 5, lookup('Fees', 'Qty') < 2))))")

# ── operator mapper ──────────────────────────────────────────────
def opx(cond):
    s = cnt(cond)
    # strip the count(filter(field('Fees'), …)) wrapper to the inner boolean
    return s[len("count(filter(field('Fees'), "):-2]

chk("op equal", opx(C(TYPE, "equal", "serwis")), "lookup('Fees', 'Type') = 'serwis'")
chk("op not_equal", opx(C(TYPE, "not_equal", "serwis")), "lookup('Fees', 'Type') != 'serwis'")
chk("op higher_than", opx(C(QTY, "higher_than", "5")), "lookup('Fees', 'Qty') > 5")
chk("op higher_than_or_equal", opx(C(QTY, "higher_than_or_equal", "5")), "lookup('Fees', 'Qty') >= 5")
chk("op lower_than", opx(C(QTY, "lower_than", "10")), "lookup('Fees', 'Qty') < 10")
chk("op lower_than_or_equal", opx(C(QTY, "lower_than_or_equal", "10")), "lookup('Fees', 'Qty') <= 10")
chk("op contains", opx(C(TYPE, "contains", "ser")), "contains(lookup('Fees', 'Type'), 'ser')")
chk("op contains_not", opx(C(TYPE, "contains_not", "ser")), "contains(lookup('Fees', 'Type'), 'ser') = false")
chk("op empty", opx(C(TYPE, "empty")), "isblank(lookup('Fees', 'Type'))")
chk("op not_empty", opx(C(TYPE, "not_empty")), "isblank(lookup('Fees', 'Type')) = false")
chk("op boolean true", opx(C(DONE, "boolean", "true")), "lookup('Fees', 'Done') = true")
chk("op boolean false", opx(C(DONE, "boolean", "false")), "lookup('Fees', 'Done') = false")
# -- T188: empty / not_empty on a LINK sub-field -> scalar count() helper -----
# A lookup() of a link field collapses to an aggregate inside filter(), so an
# inline isblank/totext/join loses per-row alignment. empty/not_empty on a link
# is compiled to lookup(link, <count-helper>) = 0 / > 0 instead, and the helper
# count(field(<link>)) is requested for the router to materialise on the target.
chk("op empty on link -> count helper = 0", opx(C(CONTR, "empty")),
    "lookup('Fees', '_cr_linkcount_8822') = 0")
chk("op not_empty on link -> count helper > 0", opx(C(CONTR, "not_empty")),
    "lookup('Fees', '_cr_linkcount_8822') > 0")
chk("scalar empty still uses isblank (not helper)", opx(C(TYPE, "empty")),
    "isblank(lookup('Fees', 'Type'))")
chk_true("link count helper name is id-based",
    cr._link_count_helper_name("field_8822") == "_cr_linkcount_8822")
_lh = f(R(filter=F("and", C(CONTR, "empty"))))
chk("link empty -> requiredHelpers records count(field(<link>))",
    _lh["requiredHelpers"],
    [{"name": "_cr_linkcount_8822", "targetLinkFieldId": "field_8822",
      "formula": "count(field('Contractor'))"}])
_lh2 = f(R(filter=F("or", C(CONTR, "empty"), C(CONTR, "not_empty"))))
chk("two conditions on same link -> one deduped helper",
    [h["name"] for h in _lh2["requiredHelpers"]], ["_cr_linkcount_8822"])
chk("scalar filter has no requiredHelpers",
    f(R(filter=F("and", C(TYPE, "empty"))))["requiredHelpers"], [])
# -- T190: collect_link_helpers (orphan-cleanup reconcile) ------------------
chk("collect: link empty -> one helper",
    [h["name"] for h in cr.collect_link_helpers(R(filter=F("and", C(CONTR, "empty"))), TYPES)],
    ["_cr_linkcount_8822"])
chk("collect: link empty+not_empty same field -> deduped",
    [h["name"] for h in cr.collect_link_helpers(R(filter=F("or", C(CONTR, "empty"), C(CONTR, "not_empty"))), TYPES)],
    ["_cr_linkcount_8822"])
chk("collect: scalar empty -> no helper",
    cr.collect_link_helpers(R(filter=F("and", C(TYPE, "empty"))), TYPES), [])
chk("collect: link membership op -> no helper",
    cr.collect_link_helpers(R(filter=F("and", C(CONTR, "link_row_has", "x"))), TYPES), [])
chk("collect: nested group link empty -> helper found",
    [h["name"] for h in cr.collect_link_helpers(R(filter=F("and", C(TYPE, "equal", "x"), G("or", C(CONTR, "empty")))), TYPES)],
    ["_cr_linkcount_8822"])
chk("collect: helper prefix constant", cr.LINK_COUNT_HELPER_PREFIX, "_cr_linkcount_")
# ── single-select "any of" / "none of" (T155) ───────────────────
chk("op single_select_is_any_of (1 opt)", opx(C(TYPE, "single_select_is_any_of", "serwis")),
    "lookup('Fees', 'Type') = 'serwis'")
chk("op single_select_is_any_of (multi -> OR)", opx(C(TYPE, "single_select_is_any_of", "serwis,handel")),
    "or(lookup('Fees', 'Type') = 'serwis', lookup('Fees', 'Type') = 'handel')")
chk("op single_select_is_none_of (1 opt)", opx(C(TYPE, "single_select_is_none_of", "serwis")),
    "and(isblank(lookup('Fees', 'Type')) = false, lookup('Fees', 'Type') != 'serwis')")
chk("op single_select_is_none_of (multi -> AND)", opx(C(TYPE, "single_select_is_none_of", "serwis,handel")),
    "and(isblank(lookup('Fees', 'Type')) = false, and(lookup('Fees', 'Type') != 'serwis', lookup('Fees', 'Type') != 'handel'))")
chk("op single_select empty options -> leaf dropped (no filter)",
    f(R(kind="count", targetFieldId=None, filter=F("and", C(TYPE, "single_select_is_any_of", "  "))))["formula"],
    "count(field('Fees'))")

# ── type-aware values ────────────────────────────────────────────
chk("value: numeric string -> bare", opx(C(QTY, "equal", "10")), "lookup('Fees', 'Qty') = 10")
chk("value: non-numeric on numeric -> quoted", opx(C(QTY, "equal", "abc")), "lookup('Fees', 'Qty') = 'abc'")
chk("value: int on text field -> quoted", opx(C(TYPE, "equal", 5)), "lookup('Fees', 'Type') = '5'")

# ── unsupported operators ────────────────────────────────────────
res_unsup = f(R(kind="count", targetFieldId=None, filter=F("and", C(TYPE, "contains_word", "x"))))
chk_true("unsupported: no formula", res_unsup["formula"] is None)
chk("unsupported: op reported", res_unsup["unsupportedOps"], ["contains_word"])
chk_true("unsupported: not broken", res_unsup["broken"] is False)
res_mixed = f(R(kind="count", targetFieldId=None,
                filter=F("and", C(TYPE, "equal", "x"), C(TYPE, "multiple_select_has", "y"))))
chk("unsupported: only the bad op reported", res_mixed["unsupportedOps"], ["multiple_select_has"])

# ── broken (deleted reference) ───────────────────────────────────
res_del_cond = f(R(filter=F("and", C(TYPE, "equal", "serwis"))),
                 names={k: v for k, v in NAMES.items() if k != TYPE})
chk_true("broken: deleted cond field", res_del_cond["broken"] is True)
chk("broken: cond field listed", res_del_cond["missingFields"], [TYPE])
chk_true("broken: no formula", res_del_cond["formula"] is None)
chk("broken: deleted link",
    f(R(filter=F("and", C(TYPE, "equal", "x"))), names={k: v for k, v in NAMES.items() if k != LINK})["missingFields"],
    [LINK])
chk("broken: deleted target",
    f(R(filter=F("and", C(TYPE, "equal", "x"))), names={k: v for k, v in NAMES.items() if k != AMOUNT})["missingFields"],
    [AMOUNT])
# broken (missing field) wins over unsupported
res_both = f(R(kind="count", targetFieldId=None,
               filter=F("and", C("field_8899", "equal", "x"), C(QTY, "date_is", "today"))))
chk_true("broken wins over unsupported", res_both["broken"] is True and res_both["missingFields"] == ["field_8899"])

# ── lookup (filtered array, no aggregation) ──────────────────────
chk("lookup (no filter)", f(R(kind="lookup"))["formula"], "lookup('Fees', 'Amount')")
chk("lookup + filter",
    f(R(kind="lookup", filter=F("and", C(TYPE, "equal", "serwis"))))["formula"],
    "filter(lookup('Fees', 'Amount'), lookup('Fees', 'Type') = 'serwis')")

# ── free-form rollup aggregation (`values` placeholder) ──────────
chk("aggFormula: sum(values) + filter",
    f(R(aggFormula="sum(values)", filter=F("and", C(TYPE, "equal", "serwis"))))["formula"],
    "sum(filter(lookup('Fees', 'Amount'), lookup('Fees', 'Type') = 'serwis'))")
chk("aggFormula: join(values) no filter",
    f(R(aggFormula="join(values, ', ')"))["formula"],
    "join(lookup('Fees', 'Amount'), ', ')")
chk("aggFormula: arithmetic + nesting",
    f(R(aggFormula="round(sum(values) * 1.23, 2)"))["formula"],
    "round(sum(lookup('Fees', 'Amount')) * 1.23, 2)")
chk("aggFormula: 'values' inside a string literal NOT substituted",
    f(R(aggFormula="join(values, 'values')"))["formula"],
    "join(lookup('Fees', 'Amount'), 'values')")
chk("aggFormula: longer identifier NOT substituted",
    f(R(aggFormula="count(values) + myvalues"))["formula"],
    "count(lookup('Fees', 'Amount')) + myvalues")
chk("aggFormula: blank -> falls back to preset agg",
    f(R(aggFormula="   ", agg="avg"))["formula"],
    "avg(lookup('Fees', 'Amount'))")

# ── rename-safety ────────────────────────────────────────────────
chk("rename-safe (Amount -> Kwota)",
    f(R(filter=F("and", C(TYPE, "equal", "serwis"))), names=dict(NAMES, **{AMOUNT: "Kwota"}))["formula"],
    "sum(filter(lookup('Fees', 'Kwota'), lookup('Fees', 'Type') = 'serwis'))")

# ── normalize ────────────────────────────────────────────────────
n1 = cr.normalize({"rollups": [{
    "linkFieldId": LINK, "targetFieldId": AMOUNT, "agg": "foo", "kind": "weird",
    "fieldId": "8810",  # no prefix -> dropped
    "filter": {"logicalOperator": "or", "conditions": [
        {"type": "condition", "field": TYPE, "operator": "equal", "value": "x"},
        {"type": "condition", "operator": "equal", "value": "y"},        # no field -> dropped
        {"type": "group", "logicalOperator": "and", "conditions": []},   # empty group -> dropped
    ]},
}]}, 865)
nr = n1["rollups"][0]
chk("normalize: _v + tableId", (n1["_v"], n1["tableId"]), (cr.SCHEMA_VERSION, 865))
chk("normalize: bad agg -> sum", nr["agg"], "sum")
chk("normalize: bad kind -> rollup", nr["kind"], "rollup")
chk("normalize: no-prefix fieldId -> None", nr["fieldId"], None)
chk("normalize: filter logicalOperator", nr["filter"]["logicalOperator"], "or")
chk("normalize: bad cond + empty group dropped", len(nr["filter"]["conditions"]), 1)
chk("normalize: kept condition field", nr["filter"]["conditions"][0]["field"], TYPE)
chk_true("normalize: rollupId generated", isinstance(nr["rollupId"], str) and nr["rollupId"].startswith("cr_"))
chk_true("normalize: idempotent", cr.normalize(n1, 865) == n1)
n_af = cr.normalize({"rollups": [R(rollupId="cr_af", aggFormula="  join(values, ', ')  ")]}, 865)["rollups"][0]
chk("normalize: aggFormula trimmed", n_af.get("aggFormula"), "join(values, ', ')")
n_af2 = cr.normalize({"rollups": [R(rollupId="cr_af2", aggFormula="   ")]}, 865)["rollups"][0]
chk_true("normalize: blank aggFormula dropped", "aggFormula" not in n_af2)

# ── validate ─────────────────────────────────────────────────────
ok = cr.normalize({"rollups": [R(rollupId="cr_a")]}, 865)
chk("validate: good rollup -> []", cr.validate(ok), [])
ok_count = cr.normalize({"rollups": [R(rollupId="cr_c", kind="count", targetFieldId=None)]}, 865)
chk("validate: count needs no target", cr.validate(ok_count), [])
ok_lookup = cr.normalize({"rollups": [R(rollupId="cr_lk", kind="lookup")]}, 865)
chk("validate: good lookup -> []", cr.validate(ok_lookup), [])
bad_lookup = cr.normalize({"rollups": [R(rollupId="cr_lb", kind="lookup", targetFieldId=None)]}, 865)
chk_true("validate: lookup missing target -> error", any("target" in e for e in cr.validate(bad_lookup)))
bad_target = cr.normalize({"rollups": [R(rollupId="cr_b", targetFieldId=None)]}, 865)
chk_true("validate: rollup missing target -> error", any("target" in e for e in cr.validate(bad_target)))
bad_link = cr.normalize({"rollups": [R(rollupId="cr_d", linkFieldId=None)]}, 865)
chk_true("validate: missing link -> error", any("link" in e for e in cr.validate(bad_link)))
dup = cr.normalize({"rollups": [R(rollupId="cr_x"), R(rollupId="cr_x")]}, 865)
chk_true("validate: duplicate rollupId -> error", any("duplicate" in e for e in cr.validate(dup)))
bad_filter = {"rollups": [{"rollupId": "cr_z", "linkFieldId": LINK, "kind": "rollup",
                           "targetFieldId": AMOUNT, "agg": "sum", "filter": "notadict"}]}
chk_true("validate: filter must be an object", any("filter" in e for e in cr.validate(bad_filter)))

# ── string escaping inside a real formula ────────────────────────
chk("escaping: apostrophe link name",
    cr.build_formula(R(kind="count", targetFieldId=None, filter=F("and", C(TYPE, "equal", "x"))),
                     {LINK: "O'Brien", TYPE: "Type"}, {LINK: "link_row", TYPE: "single_select"})["formula"],
    "count(filter(field(\"O'Brien\"), lookup(\"O'Brien\", 'Type') = 'x'))")


# ── T158/T185: date field compilation ────────────────────────────
# Point comparisons day-truncate the LHS (datetime lookups filter with day
# precision, parity with filters_sql DATE(col)).
TRUNC = "todate(datetime_format(lookup('Fees', 'PaidOn'), 'YYYY-MM-DD'), 'YYYY-MM-DD')"
WK = ("tonumber(datetime_format(%s, 'IYYY')) * 100 + "
      "tonumber(datetime_format(%s, 'IW'))")
chk("date is on/after exact",
    f(R(filter=F("and", C(DATEF, "date_is_on_or_after", "exact_date::2026-01-01"))))["formula"],
    "sum(filter(lookup('Fees', 'Amount'), " + TRUNC + " >= todate('2026-01-01', 'YYYY-MM-DD')))")
chk("date is exact",
    f(R(filter=F("and", C(DATEF, "date_is", "exact_date::2026-05-15"))))["formula"],
    "sum(filter(lookup('Fees', 'Amount'), " + TRUNC + " = todate('2026-05-15', 'YYYY-MM-DD')))")
chk("date before today",
    f(R(filter=F("and", C(DATEF, "date_is_before", "today"))))["formula"],
    "sum(filter(lookup('Fees', 'Amount'), " + TRUNC + " < today()))")
chk("date this_month membership",
    f(R(filter=F("and", C(DATEF, "date_is", "this_month"))))["formula"],
    "sum(filter(lookup('Fees', 'Amount'), and(year(lookup('Fees', 'PaidOn')) = year(today()), "
    "month(lookup('Fees', 'PaidOn')) = month(today()))))")
chk("date this_year not",
    f(R(filter=F("and", C(DATEF, "date_is_not", "this_year"))))["formula"],
    "sum(filter(lookup('Fees', 'Amount'), year(lookup('Fees', 'PaidOn')) != year(today())))")
chk("date day_of_month",
    f(R(filter=F("and", C(DATEF, "day_of_month_is", "15"))))["formula"],
    "sum(filter(lookup('Fees', 'Amount'), day(lookup('Fees', 'PaidOn')) = 15))")
chk("date empty (generic)",
    f(R(filter=F("and", C(DATEF, "empty"))))["formula"],
    "sum(filter(lookup('Fees', 'Amount'), isblank(lookup('Fees', 'PaidOn'))))")

# ── T185: full date_sub token set (offsets / periods / within spans) ─
def dop(op, token):
    s = f(R(kind="count", targetFieldId=None, filter=F("and", C(DATEF, op, token))))["formula"]
    return s[len("count(filter(field('Fees'), "):-2]

DTR = "todate(datetime_format(lookup('Fees', 'PaidOn'), 'YYYY-MM-DD'), 'YYYY-MM-DD')"
WK = ("tonumber(datetime_format(%s, 'IYYY')) * 100 + "
      "tonumber(datetime_format(%s, 'IW'))")
chk("T185 yesterday point", dop("date_is", "yesterday"),
    DTR + " = today() - date_interval('1 day')")
chk("T185 tomorrow on/before", dop("date_is_on_or_before", "tomorrow"),
    DTR + " <= today() + date_interval('1 day')")
chk("T185 one_month_ago after", dop("date_is_after", "one_month_ago"),
    DTR + " > today() - date_interval('1 month')")
chk("T185 days_ago::30 on/after", dop("date_is_on_or_after", "days_ago::30"),
    DTR + " >= today() - date_interval('30 days')")
chk("T185 weeks_from_now::2 before", dop("date_is_before", "weeks_from_now::2"),
    DTR + " < today() + date_interval('2 weeks')")
chk("T185 years_ago::1 is_not", dop("date_is_not", "years_ago::1"),
    DTR + " != today() - date_interval('1 years')")
chk("T185 bad N clamps to 1", dop("date_is", "days_ago::abc"),
    DTR + " = today() - date_interval('1 days')")
chk("T185 within past 14 days span", dop("date_is_within", "days_ago::14"),
    "and(" + DTR + " >= today() - date_interval('14 days'), " + DTR + " <= today())")
chk("T185 within next 3 months span", dop("date_is_within", "months_from_now::3"),
    "and(" + DTR + " >= today(), " + DTR + " <= today() + date_interval('3 months'))")
chk("T185 within one_year_ago span", dop("date_is_within", "one_year_ago"),
    "and(" + DTR + " >= today() - date_interval('1 year'), " + DTR + " <= today())")
chk("T185 within today stays a point", dop("date_is_within", "today"),
    DTR + " = today()")
chk("T185 within this_year stays period", dop("date_is_within", "this_year"),
    "year(lookup('Fees', 'PaidOn')) = year(today())")
_wk_l = WK % ("lookup('Fees', 'PaidOn')", "lookup('Fees', 'PaidOn')")
_wk_t = WK % ("today()", "today()")
_wk_n = WK % ("today() + date_interval('7 days')", "today() + date_interval('7 days')")
chk("T185 this_week membership", dop("date_is", "this_week"),
    "(" + _wk_l + ") = (" + _wk_t + ")")
chk("T185 next_week before (period key)", dop("date_is_before", "next_week"),
    "(" + _wk_l + ") < (" + _wk_n + ")")
_mo_l = "year(lookup('Fees', 'PaidOn')) * 100 + month(lookup('Fees', 'PaidOn'))"
_mo_n = "year(today() + date_interval('1 month')) * 100 + month(today() + date_interval('1 month'))"
chk("T185 next_month is", dop("date_is", "next_month"),
    "(" + _mo_l + ") = (" + _mo_n + ")")
chk("T185 next_year on/after", dop("date_is_on_or_after", "next_year"),
    "(year(lookup('Fees', 'PaidOn'))) >= (year(today()) + 1)")

# ── T884: PAST calendar periods (last_week / last_month / last_year) ─
# These are PERIOD tokens, not the single-day one_*_ago offsets, so they must
# compile to period-key comparisons — never to today() - interval.
_wk_p = WK % ("today() - date_interval('7 days')", "today() - date_interval('7 days')")
_mo_p = "year(today() - date_interval('1 month')) * 100 + month(today() - date_interval('1 month'))"
chk("T884 last_week membership", dop("date_is", "last_week"),
    "(" + _wk_l + ") = (" + _wk_p + ")")
chk("T884 last_week after (period key)", dop("date_is_after", "last_week"),
    "(" + _wk_l + ") > (" + _wk_p + ")")
chk("T884 last_month membership", dop("date_is", "last_month"),
    "(" + _mo_l + ") = (" + _mo_p + ")")
chk("T884 last_month before (period key)", dop("date_is_before", "last_month"),
    "(" + _mo_l + ") < (" + _mo_p + ")")
chk("T884 last_month is_not", dop("date_is_not", "last_month"),
    "(" + _mo_l + ") != (" + _mo_p + ")")
chk("T884 last_year on/before", dop("date_is_on_or_before", "last_year"),
    "(year(lookup('Fees', 'PaidOn'))) <= (year(today()) - 1)")
chk("T884 within last_month stays the period", dop("date_is_within", "last_month"),
    "(" + _mo_l + ") = (" + _mo_p + ")")
chk_true("T884 last_month is NOT the one_month_ago point",
         dop("date_is", "last_month") != dop("date_is", "one_month_ago"))

# ── T185: starts_with (Baserow 2.3 parity) ───────────────────────
chk("T185 starts_with", opx(C(TYPE, "starts_with", "ser")),
    "left(totext(lookup('Fees', 'Type')), 3) = 'ser'")
chk("T185 starts_with empty value -> leaf dropped",
    f(R(kind="count", targetFieldId=None, filter=F("and", C(TYPE, "starts_with", ""))))["formula"],
    "count(field('Fees'))")

# ── T158: linked-record compilation (name-based text contains) ───
V1 = json.dumps([{"id": 7, "label": "Northwind"}])
V2 = json.dumps([{"id": 7, "label": "Northwind"}, {"id": 9, "label": "ACME"}])
chk("link has -> exact name membership", cnt(C(CONTR, "link_row_has", V1)),
    "count(filter(field('Fees'), contains(concat('~#~', join(lookup('Fees', 'Contractor'), '~#~'), '~#~'), '~#~Northwind~#~')))")
chk("link has_not (2) -> AND exact-membership false", cnt(C(CONTR, "link_row_has_not", V2)),
    "count(filter(field('Fees'), and(contains(concat('~#~', join(lookup('Fees', 'Contractor'), '~#~'), '~#~'), '~#~Northwind~#~') = false, "
    "contains(concat('~#~', join(lookup('Fees', 'Contractor'), '~#~'), '~#~'), '~#~ACME~#~') = false)))")
chk("link contains (free text)", cnt(C(CONTR, "link_row_contains", "EDA")),
    "count(filter(field('Fees'), contains(totext(lookup('Fees', 'Contractor')), 'EDA')))")
chk("link has empty selection -> condition dropped", cnt(C(CONTR, "link_row_has", "[]")),
    "count(field('Fees'))")
chk_true("link has Northwind uses guarded literal (no bare Northwind substring)",
         "~#~Northwind~#~" in cnt(C(CONTR, "link_row_has", V1)) and "totext" not in cnt(C(CONTR, "link_row_has", V1)))
chk("link has (2) -> OR membership (any of)", cnt(C(CONTR, "link_row_has", V2)),
    "count(filter(field('Fees'), or(contains(concat('~#~', join(lookup('Fees', 'Contractor'), '~#~'), '~#~'), '~#~Northwind~#~'), "
    "contains(concat('~#~', join(lookup('Fees', 'Contractor'), '~#~'), '~#~'), '~#~ACME~#~'))))")
res_ex = f(R(filter=F("and", C(CONTR, "link_row_is_exactly", V1))))
chk_true("link is_exactly stays unsupported",
         res_ex["formula"] is None and res_ex["unsupportedOps"] == ["link_row_is_exactly"])

# T172: numeric display format normalization (sidecar persistence)
def _nf(**kw):
    return cr.normalize({"rollups": [R(rollupId="cr_fmt", **kw)]}, 865)["rollups"][0]
chk("format: full set persists",
    _nf(format={"decimals": 2, "separator": "SPACE_COMMA", "prefix": "$", "suffix": "zl"}).get("format"),
    {"decimals": 2, "separator": "SPACE_COMMA", "prefix": "$", "suffix": "zl"})
# T1150: prefix/suffix are stored STRIPPED -- Baserow trims them on a formula
# field, so an untrimmed sidecar value could never match the live field and the
# T192 no-op skip below would never fire for such a rollup.
chk("format: prefix/suffix whitespace trimmed",
    _nf(format={"prefix": " EU ", "suffix": " zl"}).get("format"),
    {"prefix": "EU", "suffix": "zl"})
chk_true("format: trimming is idempotent",
         cr.normalize(cr.normalize({"rollups": [R(rollupId="cr_ft", format={"suffix": " zl"})]}, 865),
                      865)["rollups"][0].get("format") == {"suffix": "zl"})
chk("format: decimals 0 kept", _nf(format={"decimals": 0}).get("format"), {"decimals": 0})
chk_true("format: absent -> no key", "format" not in _nf())
chk_true("format: empty dict -> no key", "format" not in _nf(format={}))
chk("format: out-of-range decimals dropped, rest kept",
    _nf(format={"decimals": 99, "suffix": "%"}).get("format"), {"suffix": "%"})
chk_true("format: bad separator dropped",
         "separator" not in (_nf(format={"decimals": 1, "separator": "NOPE"}).get("format") or {}))
chk_true("format: blank prefix/suffix dropped",
         _nf(format={"decimals": 3, "prefix": "  ", "suffix": ""}).get("format") == {"decimals": 3})
chk_true("format: survives idempotent normalize",
         cr.normalize(cr.normalize({"rollups": [R(rollupId="cr_fi", format={"decimals": 2})]}, 865), 865)["rollups"][0].get("format") == {"decimals": 2})

# T192: no-op skip predicates (entry_unchanged + live_field_matches) -- the
# save handler skips the Baserow PATCH for an entry that (a) is identical to
# its previous sidecar incarnation AND (b) whose live field already matches
# the generated artefact. Both must be conservative: any doubt -> False (push).
def _e(**kw):
    return cr.normalize({"rollups": [R(rollupId="cr_skip", **kw)]}, 865)["rollups"][0]

_ea = _e(name="A", filter=F("and", C(TYPE, "eq", "x")))
_eb = _e(name="A", filter=F("and", C(TYPE, "eq", "x")))
chk_true("skip: identical normalized entries -> unchanged", cr.entry_unchanged(_ea, _eb))
chk_true("skip: name change -> changed",
         not cr.entry_unchanged(_ea, _e(name="B", filter=F("and", C(TYPE, "eq", "x")))))
chk_true("skip: filter value change -> changed",
         not cr.entry_unchanged(_ea, _e(name="A", filter=F("and", C(TYPE, "eq", "y")))))
chk_true("skip: agg change -> changed",
         not cr.entry_unchanged(_e(name="A"), _e(name="A", agg="max")))
chk_true("skip: format change -> changed",
         not cr.entry_unchanged(_e(name="A", format={"decimals": 2}), _e(name="A")))
chk_true("skip: non-dict old -> changed", not cr.entry_unchanged(_ea, None))
chk_true("skip: non-dict new -> changed", not cr.entry_unchanged("x", _ea))

_live = {"type": "formula", "formula": "count(field('L'))", "name": "A",
         "formula_type": "number", "number_decimal_places": 0,
         "number_separator": "", "number_prefix": "", "number_suffix": ""}
chk_true("skip: live matches formula+name", cr.live_field_matches(_live, "count(field('L'))", "A", None))
chk_true("skip: live wrong type", not cr.live_field_matches({**_live, "type": "count"}, "count(field('L'))", "A", None))
chk_true("skip: live formula drift", not cr.live_field_matches(_live, "count(field('M'))", "A", None))
chk_true("skip: live name mismatch", not cr.live_field_matches(_live, "count(field('L'))", "B", None))
chk_true("skip: empty wanted name ignored", cr.live_field_matches(_live, "count(field('L'))", "", None))
chk_true("skip: number format match",
         cr.live_field_matches(_live, "count(field('L'))", "A", {"decimals": 0}))
chk_true("skip: number format mismatch",
         not cr.live_field_matches(_live, "count(field('L'))", "A", {"decimals": 2}))
chk_true("skip: format ignored on non-number result",
         cr.live_field_matches({**_live, "formula_type": "text"},
                               "count(field('L'))", "A", {"decimals": 2}))
# T1150: the pair that regressed -- a suffix typed with a leading space reaches
# live Baserow trimmed, so the skip only fires because normalize() trimmed the
# sidecar copy too. Fed the raw " zl" (a pre-T1150 sidecar) it correctly does
# NOT match, which is why such an entry pushes once and then heals.
_live_sfx = {**_live, "number_suffix": "zl"}
chk_true("skip: trimmed suffix matches live",
         cr.live_field_matches(_live_sfx, "count(field('L'))", "A",
                               _nf(format={"decimals": 0, "suffix": " zl"})["format"]))
chk_true("skip: legacy untrimmed suffix does not match live",
         not cr.live_field_matches(_live_sfx, "count(field('L'))", "A",
                                   {"decimals": 0, "suffix": " zl"}))
chk_true("skip: live None -> no match", not cr.live_field_matches(None, "x", "A", None))

# ── T709: joined text and its order ─────────────────────────────
# sort_contract.json lies next to Baserow patch p4 and is checked from both sides:
# here the panel must GENERATE those formulas, in the image build the patched
# Baserow must READ the order out of them.
_contract = json.load(open(os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "selfhosted", "baserow-patch", "sort_contract.json"), encoding="utf-8"))
J = {"field_1": ("Invoices", "link_row"), "field_2": ("Title", "text"), "field_3": ("Date", "date"),
     "field_4": ("Amount", "number"), "field_5": ("Status", "single_select"), "field_6": ("Paid", "boolean"),
     "field_7": ("Tags", "multiple_select"), "field_8": ("Net", "formula"), "field_9": ("Names", "formula"),
     "field_10": ("Elsewhere", "text"), "field_11": ("City", "lookup")}
JN = {k: v[0] for k, v in J.items()}
JT = {k: v[1] for k, v in J.items()}
JF = {k: {"id": int(k[6:]), "table_id": 20, "name": v[0], "type": v[1]} for k, v in J.items()}
JF["field_1"].update(table_id=10, link_row_table_id=20)
JF["field_8"]["formula_type"] = "number"
JF["field_9"]["formula_type"] = "array"
JF["field_11"]["formula_type"] = "array"
JF["field_10"]["table_id"] = 30


def S(*rules):
    return [{"fieldId": f_, "dir": d_} for f_, d_ in rules]


def join(names=JN, **kw):
    e = cr.normalize({"rollups": [{"kind": "rollup", "name": "X", "linkFieldId": "field_1",
                                   "targetFieldId": "field_2", "agg": "join", **kw}]})["rollups"][0]
    return cr.build_formula(e, names, JT, JF)


_cases = [c["formula"] for c in _contract["cases"]]
chk("contract: the probe", rollup_join.SORT_PROBE_FORMULA, _contract["probe"])
chk("contract 1: one date key", join(sort=S(("field_3", "desc")))["formula"], _cases[0])
chk("contract 2: filter, then a select and a number",
    join(sort=S(("field_5", "asc"), ("field_4", "desc")), separator="; ",
         filter=F("and", C("field_4", "higher_than", "5")))["formula"], _cases[1])
chk("contract 3: a number as value, text and boolean keys",
    join(targetFieldId="field_4", sort=S(("field_2", "asc"), ("field_6", "asc")))["formula"], _cases[2])
chk("contract: every case is generated here", len(_cases), 3)
chk("join without order or filter", join()["formula"], "join(lookup('Invoices', 'Title'), ', ')")
chk("join, new line", join(separator="\n")["formula"], "join(lookup('Invoices', 'Title'), '\n')")
chk("join, empty separator kept", join(separator="")["formula"], "join(lookup('Invoices', 'Title'), '')")
chk("join, quote in the separator", join(separator="'")["formula"], "join(lookup('Invoices', 'Title'), \"'\")")
chk("join of a number formula", join(targetFieldId="field_8")["formula"],
    "join(totext(lookup('Invoices', 'Net')), ', ')")
for _f, _why in (("field_7", "multi select"), ("field_9", "array formula"), ("field_11", "lookup")):
    chk_true("join: " + _why + " refused as value", "cannot be joined" in (join(targetFieldId=_f)["error"] or ""))
    chk_true("join: " + _why + " refused as key",
             "cannot be sorted" in (join(sort=S((_f, "asc")))["error"] or ""))
chk_true("join: a key from another table refused",
         "belong to the linked table" in (join(sort=S(("field_10", "asc")))["error"] or ""))
chk_true("join: a value from another table refused",
         "belong to the linked table" in (join(targetFieldId="field_10")["error"] or ""))
_gone = join({k: v for k, v in JN.items() if k != "field_3"}, sort=S(("field_3", "asc")))
chk("join: a deleted key is broken, not dropped", (_gone["broken"], _gone["missingFields"]), (True, ["field_3"]))
_n = cr.normalize({"rollups": [{"kind": "rollup", "agg": "join", "linkFieldId": "field_1", "targetFieldId": "field_2",
                                "sort": [{"fieldId": "field_3", "dir": "x", "hidden": True}, {"fieldId": "field_3", "dir": "desc"}, 7]}]})
chk("normalize: one rule per field, direction defaulted, extras dropped", _n["rollups"][0]["sort"], S(("field_3", "asc")))
chk("normalize: default separator", _n["rollups"][0]["separator"], ", ")
_n = cr.normalize({"rollups": [{"kind": "rollup", "agg": "sum", "linkFieldId": "field_1", "targetFieldId": "field_4",
                                "sort": S(("field_3", "asc")), "separator": "x"}]})["rollups"][0]
chk("normalize: no order outside join", ("sort" in _n, "separator" in _n), (False, False))


def _verr(**kw):
    return cr.validate(cr.normalize({"rollups": [{"kind": "rollup", "name": "X", "agg": "join", "linkFieldId": "field_1",
                                                  "targetFieldId": "field_2", **kw}]}))


chk("validate: a good join", _verr(sort=S(("field_3", "asc"))), [])
chk_true("validate: a separator ending with a backslash", _verr(separator="\\"))
chk_true("validate: a long separator", _verr(separator="x" * 21))
chk_true("validate: too many keys", _verr(sort=S(*[("field_%d" % i, "asc") for i in range(2, 8)])))

print("\n%d passed, %d failed" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
