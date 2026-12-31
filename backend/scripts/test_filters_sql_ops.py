#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_filters_sql_ops.py
Regression guard for T185 filters_sql additions: the starts_with operator
(Baserow 2.3 parity) across the generic / number / single-select branches and
the new element-wise lookup branch (has_value_* fixed + numeric
has_value_higher/lower family + has_date_* family + array-level empty). Pure
python, zero DB: the fake cursor RAISES if any branch under test touches it,
proving these operators compile without database lookups. Exit 0 = all pass.

T883 extends it to the `boolean` operator on the two field shapes that are NOT a
native checkbox -- a scalar formula/rollup with a boolean result and a lookup of
a checkbox (a jsonb array of true/false) -- both of which the picker offers the
operator for and both of which used to compile to an empty WHERE.
"""
import json
import os
import sys

# KL-184: load through the PACKAGE, not as a top-level module. filters_sql has no
# second life as a script, so the fix belongs to the loader: putting backend/ on
# sys.path and importing `filters_sql` bare gives the module no parent package,
# and the first relative import inside it (`from .observability.swallow import
# swallow`, added by T1125) fails at import time with "attempted relative import
# with no known parent package". py_compile never sees it -- only this loop does,
# which is why it surfaced as red CI on a commit that touched neither this test
# nor any of its assertions.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from backend.filters_sql import _build_where_from_br_filters  # noqa: E402

PASS = 0
FAIL = 0


def chk_true(label, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("PASS  " + label)
    else:
        FAIL += 1
        print("FAIL  " + label + "  " + str(detail))


class NoDbCursor:
    """Raises on any use -- the operators under test must not hit the DB."""

    def execute(self, *a, **k):
        raise AssertionError("cursor touched: " + repr(a[:1]))

    def fetchone(self):
        raise AssertionError("cursor touched (fetchone)")

    def fetchall(self):
        raise AssertionError("cursor touched (fetchall)")


FIELD_ROWS = [
    (101, "Name", "textfield"),
    (102, "Qty", "numberfield"),
    (103, "Look", "lookupfield"),
    (104, "Sel", "singleselectfield"),
    (105, "When", "datefield"),
    (106, "Flag", "formulafield"),    # T883: scalar formula, boolean result
    (107, "Done", "booleanfield"),    # T883: native checkbox (control)
    (108, "STEP", "filefield"),       # T2267: attachment
]


def build(*conds, logic="AND"):
    import json as _j
    payload = _j.dumps({"filter_type": logic, "filters": list(conds), "groups": []})
    return _build_where_from_br_filters(NoDbCursor(), 900, payload, FIELD_ROWS)


def leaf(field, type_, value=""):
    return {"field": field, "type": type_, "value": value}


# ── starts_with: generic text ────────────────────────────────────
sql, params = build(leaf("field_101", "starts_with", "ab%c_d"))
chk_true("starts_with text -> ILIKE prefix", 'ILIKE' in sql and '"field_101"' in sql, sql)
chk_true("starts_with text -> %/_ escaped + trailing %",
         params == ["ab\\%c\\_d%"], params)

# ── starts_with: number branch ───────────────────────────────────
sql, params = build(leaf("field_102", "starts_with", "12"))
chk_true("starts_with number -> ::text ILIKE", '"field_102"::text ILIKE' in sql, sql)
chk_true("starts_with number param", params == ["12%"], params)

# ── starts_with: single select (option label join) ───────────────
sql, params = build(leaf("field_104", "starts_with", "Op"))
chk_true("starts_with select -> selectoption EXISTS",
         "database_selectoption" in sql and "ILIKE" in sql, sql)
chk_true("starts_with select params (fid, prefix)", params == [104, "Op%"], params)

# ── lookup: has_value_equal finally matches per element ──────────
sql, params = build(leaf("field_103", "eq", "X"))
chk_true("lookup eq -> element-wise EXISTS",
         "sonb_array_elements" in sql and "EXISTS" in sql and " = %s" in sql, sql)
chk_true("lookup eq param", params == ["X"], params)
sql, params = build(leaf("field_103", "neq", "X"))
chk_true("lookup neq -> NOT EXISTS", sql.strip().startswith("AND (NOT EXISTS") or "NOT EXISTS" in sql, sql)

# ── lookup: numeric family ───────────────────────────────────────
sql, params = build(leaf("field_103", "has_value_higher", "5"))
chk_true("lookup has_value_higher -> typeof guard + > ",
         "_typeof(elem->'value') = 'number'" in sql and "::numeric > %s" in sql, sql)
chk_true("lookup has_value_higher param float", params == [5.0], params)
sql, params = build(leaf("field_103", "has_not_value_lower_or_equal", "7.5"))
chk_true("lookup has_not_value_lower_or_equal -> NOT EXISTS <=",
         "NOT EXISTS" in sql and "::numeric <= %s" in sql, sql)
# T2298 (the maintainer 2026-11-30, Baserow semantics): a TEXT operand matches no row,
# its has_not_ twin every row; only a BLANK operand is still "no clause".
sql, params = build(leaf("field_103", "has_value_higher", "abc"))
chk_true("lookup numeric text operand -> FALSE", "FALSE" in sql and params == [], (sql, params))
sql, params = build(leaf("field_103", "has_not_value_higher", "abc"))
chk_true("lookup has_not_ numeric text operand -> TRUE", "TRUE" in sql and params == [], (sql, params))
sql, params = build(leaf("field_103", "has_value_higher", "1,5"))
chk_true("lookup numeric comma decimal -> 1.5", params == [1.5], (sql, params))
sql, params = build(leaf("field_103", "has_value_higher", " "))
chk_true("lookup numeric blank operand -> no clause", sql == "" and params == [], (sql, params))

# ── lookup: date family (value = 'startISO|endISO') ──────────────
sql, params = build(leaf("field_103", "has_date_within", "2026-01-01|2026-03-31"))
chk_true("lookup has_date_within -> range EXISTS",
         'COLLATE "C" >= %s' in sql and 'COLLATE "C" <= %s' in sql, sql)
chk_true("lookup has_date_within params", params == ["2026-01-01", "2026-03-31"], params)
sql, params = build(leaf("field_103", "has_not_date_equal", "2026-05-15|2026-05-15"))
chk_true("lookup has_not_date_equal point -> NOT EXISTS =",
         "NOT EXISTS" in sql and 'COLLATE "C" = %s' in sql, sql)
chk_true("lookup has_not_date_equal param", params == ["2026-05-15"], params)
sql, params = build(leaf("field_103", "has_date_equal", "2026-07-01|2026-07-31"))
chk_true("lookup has_date_equal period -> between",
         'COLLATE "C" >= %s' in sql and 'COLLATE "C" <= %s' in sql, sql)
sql, params = build(leaf("field_103", "has_date_before", "2026-02-01|2026-02-28"))
chk_true("lookup has_date_before uses period START", params == ["2026-02-01"], params)
sql, params = build(leaf("field_103", "has_date_on_or_before", "2026-02-01|2026-02-28"))
chk_true("lookup has_date_on_or_before uses period END", params == ["2026-02-28"], params)
sql, params = build(leaf("field_103", "has_date_after", "2026-02-01|2026-02-28"))
chk_true("lookup has_date_after uses period END", params == ["2026-02-28"], params)
chk_true("lookup date guard present (regex on ISO prefix)", "~ '^[0-9]" in sql, sql)

# ── lookup: emptiness axes ───────────────────────────────────────
sql, params = build(leaf("field_103", "has_empty_value"))
chk_true("lookup has_empty_value -> element-empty EXISTS",
         "EXISTS" in sql and "IS NULL OR" in sql, sql)
sql, params = build(leaf("field_103", "has_not_empty_value"))
chk_true("lookup has_not_empty_value -> NOT EXISTS", "NOT EXISTS" in sql, sql)
sql, params = build(leaf("field_103", "empty"))
chk_true("lookup array empty -> length 0",
         "_array_length" in sql and "= 0" in sql and "EXISTS" not in sql, sql)
sql, params = build(leaf("field_103", "not_empty"))
chk_true("lookup array not_empty -> length > 0", "> 0" in sql, sql)

# ── T883: the `boolean` operator on non-checkbox boolean fields ──
# Every assertion below used to produce an EMPTY where fragment (the operator
# matched no branch and the condition vanished), so the filter saved, reloaded
# and silently did nothing. Empty sql is the exact failure mode to guard.
def uleaf(field, type_, value, uidt):
    return {"field": field, "type": type_, "value": value, "fieldUidt": uidt}


sql, params = build(uleaf("field_103", "boolean", "true", "FormulaBoolean"))
chk_true("lookup boolean true -> EXISTS element = 'true'",
         sql and "EXISTS" in sql and "NOT EXISTS" not in sql and "= 'true'" in sql, sql)
sql, params = build(uleaf("field_103", "boolean", "false", "FormulaBoolean"))
chk_true("lookup boolean false -> NOT EXISTS (empty lookup counts as unchecked)",
         sql and "NOT EXISTS" in sql and "= 'true'" in sql, sql)
chk_true("lookup boolean takes no params (literal, not operand)", params == [], params)

sql, params = build(uleaf("field_106", "boolean", "true", "FormulaBoolean"))
chk_true("formula boolean true -> col = true",
         '"field_106" = true' in sql, sql)
sql, params = build(uleaf("field_106", "boolean", "false", "FormulaBoolean"))
chk_true("formula boolean false -> NULL or false",
         '"field_106" IS NULL' in sql and "= false" in sql, sql)

sql, params = build(uleaf("field_107", "boolean", "true", "Checkbox"))
chk_true("native checkbox unchanged", '"field_107" = true' in sql, sql)

# T2040: `neq` on a checkbox had no arm and was DROPPED (sandbox "Active",
# GlitchTip EDABLO-BACKEND-40/41) -- the filter matched every row. It is the
# negation of `eq` with the same reading of the operand.
sql, params = build(uleaf("field_107", "neq", "true", "Checkbox"))
chk_true("T2040 checkbox neq true -> NULL or false", '"field_107" IS NULL' in sql and "= false" in sql, sql)
sql, params = build(uleaf("field_107", "neq", "", "Checkbox"))
chk_true("T2040 checkbox neq <empty> -> col = true", '"field_107" = true' in sql, sql)

# a lookup keeps its element-wise vocabulary: the FormulaBoolean uidt must not
# drag it into the scalar checkbox branch (jsonb column, `= true` would throw).
# `has_value_equal` reaches the compiler as its legacy token 'eq' (utils.js
# OP_MAP), so that is what the guard sends.
sql, params = build(uleaf("field_103", "eq", "x", "FormulaBoolean"))
chk_true("lookup value-equal still element-wise despite FormulaBoolean uidt",
         "_array_elements" in sql and params == ["x"], (sql, params))

# ── T1155: every operator vocabulary the compiler is handed ──────
# Three vocabularies reach this one function: the legacy branch tokens, the
# FilterControl names (T874) and the names router_stat._eval_cond /
# router_links speak. A token missing from the alias table does not fail --
# it compiles to an EMPTY fragment, so the filter silently WIDENS and the
# caller gets a confident wrong number (T1155: a stat tile, a section badge
# and a section visibility rule all counted the whole table). Empty sql is
# therefore the assertion, on every token, for the field type that owns it.
class SelectCursor(NoDbCursor):
    """Answers only the option lookup (_resolve_select); anything else raises."""

    def __init__(self):
        self._rows = []

    def execute(self, *a, **k):
        q = a[0] if a else ""
        if "SELECT id, value, color FROM database_selectoption" in q:   # T2697: names that hold a comma
            self._rows = []
            return
        if "database_selectoption" in q and "SELECT id FROM" in q:
            self._rows = [(9001,)]
            return
        if "link_row_table_id" in q:
            self._rows = [(901, 77, 999)]     # (target table, relation id, twin field)
            return
        if '"primary"=true' in q:
            self._rows = [(910,)]
            return
        raise AssertionError("unexpected query: " + repr(q[:80]))

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return self._rows


MS_ROWS = FIELD_ROWS + [(108, "Tags", "multipleselectfield")]


def build_ms(cond):
    import json as _j
    payload = _j.dumps({"filter_type": "AND", "filters": [cond], "groups": []})
    return _build_where_from_br_filters(SelectCursor(), 900, payload, MS_ROWS)


# (field, uidt, operator, value) -> must compile to something
VOCAB = [
    # the T1155 headline: single-select, in the spelling a non-FilterControl
    # tree uses. Measured on sandbox table 938: truth 6, aggregate 16.
    ("field_104", "SingleSelect", "single_select_equal", "X"),
    ("field_104", "SingleSelect", "single_select_not_equal", "X"),
    ("field_104", "SingleSelect", "single_select_is_any_of", "X,Y"),
    ("field_104", "SingleSelect", "single_select_is_none_of", "X,Y"),
    ("field_104", "SingleSelect", "equal", "X"),
    ("field_104", "SingleSelect", "not_equal", "X"),
    # checkbox: the operand lives in the operator NAME, so no alias can carry it
    ("field_107", "Checkbox", "boolean_true", ""),
    ("field_107", "Checkbox", "boolean_false", ""),
    # dates, in the same non-FilterControl spelling
    ("field_105", "Date", "date_equals", "2026-01-01"),
    ("field_105", "Date", "date_not_equal", "2026-01-01"),
    ("field_105", "Date", "date_after", "2026-01-01"),
    ("field_105", "Date", "date_after_or_equal", "2026-01-01"),
    ("field_105", "Date", "date_before", "2026-01-01"),
    ("field_105", "Date", "date_before_or_equal", "2026-01-01"),
    # multi-select: every spelling, including the two the frontend sends
    ("field_108", "MultiSelect", "multiple_select_has", "Mystery"),
    ("field_108", "MultiSelect", "multiple_select_has_not", "Mystery"),
    ("field_108", "MultiSelect", "multiselect_has_any_of", "Mystery"),
    ("field_108", "MultiSelect", "multiselect_has_none_of", "Mystery"),
    ("field_108", "MultiSelect", "like", "Myst"),
    ("field_108", "MultiSelect", "unlike", "Myst"),
    ("field_108", "MultiSelect", "starts_with", "Myst"),
    ("field_108", "MultiSelect", "empty", ""),
    ("field_108", "MultiSelect", "not_empty", ""),
]
for _f, _u, _op, _v in VOCAB:
    _sql, _p = build_ms({"field": _f, "type": _op, "value": _v, "fieldUidt": _u})
    chk_true("vocab %-24s on %-12s -> compiles" % (_op, _u),
             bool(_sql.strip()), "EMPTY WHERE (condition silently dropped)")

# the multi-select junction, never the row table: a Baserow multiple-select has
# no "field_108" column, so any fragment naming one is a 500 waiting to happen.
for _op in ("multiple_select_has", "like", "empty"):
    _sql, _p = build_ms({"field": "field_108", "type": _op, "value": "Mystery", "fieldUidt": "MultiSelect"})
    chk_true("multiselect %-20s uses the junction, not a column" % _op,
             "database_multipleselect_108" in _sql and '"field_108"' not in _sql, _sql)

# has-any-of / has-none-of are opposites, and match by option id
_sql_any, _p_any = build_ms({"field": "field_108", "type": "multiple_select_has", "value": "Mystery", "fieldUidt": "MultiSelect"})
_sql_non, _p_non = build_ms({"field": "field_108", "type": "multiple_select_has_not", "value": "Mystery", "fieldUidt": "MultiSelect"})
chk_true("multiselect has-any-of -> EXISTS by option id",
         "EXISTS" in _sql_any and "NOT EXISTS" not in _sql_any and _p_any == [9001], (_sql_any, _p_any))
chk_true("multiselect has-none-of -> NOT EXISTS, same ids",
         "NOT EXISTS" in _sql_non and _p_non == [9001], (_sql_non, _p_non))

# boolean_true/false really do reach the checkbox arms (not just "non-empty")
_sql, _ = build_ms({"field": "field_107", "type": "boolean_true", "value": "", "fieldUidt": "Checkbox"})
chk_true("boolean_true -> col = true", '"field_107" = true' in _sql, _sql)
_sql, _ = build_ms({"field": "field_107", "type": "boolean_false", "value": "", "fieldUidt": "Checkbox"})
chk_true("boolean_false -> NULL or false", '"field_107" IS NULL' in _sql and "= false" in _sql, _sql)

# single_select_equal must be the SAME sql as its canonical spelling -- the bug
# was a second vocabulary drifting away from the first, not a missing feature.
_a, _pa = build_ms({"field": "field_104", "type": "single_select_equal", "value": "X", "fieldUidt": "SingleSelect"})
_b, _pb = build_ms({"field": "field_104", "type": "equal", "value": "X", "fieldUidt": "SingleSelect"})
chk_true("single_select_equal === equal (same sql, same params)", (_a, _pa) == (_b, _pb), (_a, _b))
_a, _pa = build_ms({"field": "field_104", "type": "single_select_not_equal", "value": "X", "fieldUidt": "SingleSelect"})
_b, _pb = build_ms({"field": "field_104", "type": "not_equal", "value": "X", "fieldUidt": "SingleSelect"})
chk_true("single_select_not_equal === not_equal", (_a, _pa) == (_b, _pb), (_a, _b))

# ── regression: plain date branch untouched ──────────────────────
sql, params = build(leaf("field_105", "lte", "2026-12-31"))
chk_true("date lte still DATE(col) <=", 'DATE("field_105") <= %s' in sql, sql)
chk_true("date lte param", params == ["2026-12-31"], params)

# ── regression: text ops untouched by the lookup branch ──────────
sql, params = build(leaf("field_101", "like", "abc"))
chk_true("text like unchanged", '"field_101"::text ILIKE %s' in sql and params == ["%abc%"], (sql, params))

# ── T2147 (audit 2026-11-04, attachment E K-3): a value is not a pattern ──
# "contains" is a literal substring (as in its Python twin, router_stat) and
# "contains word" goes to `~*`, a regular expression. Measured on PostgreSQL 15
# before the change: `a(`, `[` and `x*+` in a "contains word" filter were
# "invalid regular expression" -- an error on the whole read -- and "contains
# a_b" matched 'axb'.
from backend import filter_patterns as _P  # noqa: E402
sql, params = build(leaf("field_101", "like", "50%_a\\"))
chk_true("like: %, _ and backslash are literal", params == ["%50\\%\\_a\\\\%"], params)
sql, params = build(leaf("field_101", "unlike", "a_b"))
chk_true("unlike: the same escaping", params == ["%a\\_b%"], params)
sql, params = build(leaf("field_103", "like", "a_b"))
chk_true("lookup like: the same escaping", params == ["%a\\_b%"], params)
sql, params = build(leaf("field_101", "like_word", "a(b)[c].*+?{1}|^$"))
chk_true("like_word: every regexp metacharacter escaped",
         params == ["\\ma\\(b\\)\\[c\\]\\.\\*\\+\\?\\{1\\}\\|\\^\\$\\M"], params)
sql, params = build(leaf("field_101", "like_word", "plain"))
chk_true("like_word: a plain word is unchanged (control)", params == ["\\mplain\\M"], params)
sql, params = build(leaf("field_103", "like_word", "a("))
chk_true("lookup like_word: escaped too", params == ["\\ma\\(\\M"], params)
import re as _pyre  # noqa: E402
for _v in ("a(", "[", "x*+", "\\", "a|b", "{2}", "^$"):
    try:
        _pyre.compile(_P.word(_v).replace("\\m", "\\b").replace("\\M", "\\b"))
        _ok = True
    except _pyre.error:
        _ok = False
    chk_true("like_word %r compiles as a regular expression (was: an error on the read)" % _v, _ok)

# ── T2267 (GlitchTip #336): `like` on an attachment = filename contains ──
# Search over visible columns (utils/tabCounts.searchWhere) sends `contains` ->
# `like` on every column; on a file field it used to be DROPPED (swallow
# filters_sql.condition_dropped, ~1000 events/day on northwind BOM tab counts).
import backend.filter_ops as _fs  # noqa: E402  (the drop is reported there)
_dropped = []
_orig_swallow = getattr(_fs, "swallow", None)
if _orig_swallow is not None:
    def _spy(*a, **k):
        _dropped.append((a, k))
        return _orig_swallow(*a, **k)
    _fs.swallow = _spy
sql, params = build(leaf("field_108", "like", "1.1.1.2.3"))
chk_true("like on file -> EXISTS visible_name ILIKE",
         "(EXISTS (" in sql and "NOT EXISTS" not in sql and "visible_name" in sql and "ILIKE" in sql and '"field_108"' in sql, sql)
chk_true("like on file -> literal substring param", params == ["%1.1.1.2.3%"], params)
sql_f, params_f = build(leaf("field_108", "filename_contains", "1.1.1.2.3"))
chk_true("like on file == filename_contains (byte for byte)", (sql, params) == (sql_f, params_f), (sql, sql_f))
sql, params = build(leaf("field_108", "unlike", "x"))
chk_true("unlike on file -> NOT EXISTS", "(NOT EXISTS (" in sql and "visible_name" in sql, sql)
sql, params = build(leaf("field_101", "like", "q"), leaf("field_108", "like", "q"), logic="OR")
chk_true("search OR over text+file keeps BOTH terms", sql.count("ILIKE") == 2 and " OR " in sql, sql)
chk_true("no condition_dropped swallow for like/unlike on file", not _dropped, _dropped)
if _orig_swallow is not None:
    _fs.swallow = _orig_swallow

# ── T2423 (GlitchTip #374): an unfinished condition is editing, not a defect ──
# A condition just added in the builder has no value yet ('' or the link
# picker's '[]'). It is still dropped, but every preview refresh used to file it
# in GlitchTip; a genuinely unusable condition must stay reported.
from backend.filter_ops import is_unset_operand  # noqa: E402
for _v, _want in (("", True), (None, True), ("  ", True), ("[]", True), ("[ ]", True), ([], True),
                  ("[1]", False), ('[{"id": 3}]', False), ("x", False), ({"kind": "field"}, False), (0, False)):
    chk_true("is_unset_operand(%r) == %r" % (_v, _want), is_unset_operand(_v) is _want)
_dropped2 = []
_orig2 = _fs.swallow
_fs.swallow = lambda *a, **k: _dropped2.append((a, k))
_drops = []
sql, params = _build_where_from_br_filters(NoDbCursor(), 900, json.dumps(
    {"filter_type": "AND", "filters": [leaf("field_102", "eq", "")], "groups": []}), FIELD_ROWS, dropped=_drops)
chk_true("unfinished condition: no SQL (dropped, as before)", sql == "", sql)
chk_true("unfinished condition: still listed for an API caller", len(_drops) == 1, _drops)
chk_true("unfinished condition: NOT reported as a defect", not _dropped2, _dropped2)
sql, params = build(leaf("field_101", "no_such_operator", "x"))
chk_true("a real defect (unknown operator) is still reported", len(_dropped2) == 1, _dropped2)
sql, params = build(leaf("field_101", "no_such_operator", ""))
chk_true("...also with no value yet (an unknown operator is a defect either way)", len(_dropped2) == 2, _dropped2)
_fs.swallow = _orig2

# T2432: link empty / not_empty look through the junction to a LIVE target row.
# Baserow keeps the junction row when the target goes to the trash, and the grid
# shows that cell empty -- the filter used to count it as filled.
_LINK_ROWS = FIELD_ROWS + [(109, "Klient", "linkrowfield")]


class LinkCursor(SelectCursor):
    def execute(self, *a, **k):
        if "link_row_table_id" in (a[0] if a else ""):
            self._rows = [(109, 901, 77, 999, True)]   # (field, target table, relation, twin, multi)
            return
        return SelectCursor.execute(self, *a, **k)


for _op, _neg in (("not_empty", False), ("empty", True)):
    import json as _jj
    _p = _jj.dumps({"filter_type": "AND", "filters": [leaf("field_109", _op)], "groups": []})
    _sql, _par = _build_where_from_br_filters(LinkCursor(), 900, _p, _LINK_ROWS)
    chk_true("link %s: only links to rows NOT in the trash count" % _op,
             'database_table_901' in _sql and 'NOT ch.trashed' in _sql
             and _sql.count("NOT EXISTS") == (1 if _neg else 0), _sql)

print("\n%d passed, %d failed" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
