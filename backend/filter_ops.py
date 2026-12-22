# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1173: ONE dictionary of filter-operator names for the whole backend.

A saved filter rule is a `{field, operator, value}` leaf, and until this module
existed the backend held TEN independent opinions about what an operator NAME
means -- `filters_sql`, `router_stat`, `router_links`, `conditional_rollup`,
`config_integrity`, `form_visibility`, `router_ai_nlfilter` and the client's own
`FilterControl/utils.js` each carried a private map. They did not agree, so the
SAME saved rule answered differently depending on which piece of the backend was
asked (audit 2026-08-26, K-1: a StatTile counting the whole table while the grid
beside it counted six rows). Every one of those maps was written the same way --
someone hit a name their code did not know and added that one name -- so the
class came back every time a new consumer appeared.

THREE VOCABULARIES reach the backend and they overlap without being equal:

  1. FilterControl (`OPERATORS` in utils.js) -- what a designer picks and what a
     page config stores: `date_is_before`, `single_select_is_any_of`,
     `higher_than`, `multiple_select_has`.
  2. `toWhereString` output -- the wire names the grid sends: `lt`, `anyof`,
     `gt`, `multiselect_has_any_of`. Historically the branch tokens of
     `filters_sql`, which is why they are the CANONICAL set here.
  3. Baserow's own filter types, stored in `database_viewfilter` and read by the
     link-picker view limit: `single_select_equal`, `date_is`, `contains_not`.

`OP_ALIASES` maps 1 and 3 onto 2. An alias only ADDS understanding: a canonical
name maps to itself by absence, so importing this module can never take a name
away from a consumer that already worked.

WHAT THIS MODULE DELIBERATELY DOES NOT UNIFY: the VALUE. The same operator
carries a different operand per vocabulary -- `single_select_equal` means the
option LABEL in a FilterControl tree and the option ID in a Baserow view filter,
and a date condition carries a bare token (`this_month`) in one and
`Europe/Brussels??this_month` in the other. Renaming an operator is safe;
rewriting its operand is not, so each reader still parses its own values (the
date half of that lives in `date_tokens`).

POLICY FOR AN UNKNOWN OPERATOR: drop it and SAY SO (`warn_dropped`). Never
fail-open (`True` lets every row through and the number looks plausible), never
a silent drop (the filter vanishes with nothing in the log to grep for). Both
were live here before this ticket: `router_stat` returned True, `router_links`
dropped in silence.
"""

import re
from decimal import Decimal as _Dec
from .observability.swallow import swallow   # T1510: a dropped condition is COUNTED, not only logged

# ── Canonical names ───────────────────────────────────────────────
# What a compiler/evaluator is allowed to branch on. Anything else is either an
# alias (below) or unknown.
CANONICAL_OPS = frozenset({
    # comparison / text
    "eq", "neq", "lt", "lte", "gt", "gte",
    "like", "unlike", "like_word", "unlike_word", "starts_with",
    "length_lt", "is_even_and_whole",
    "empty", "not_empty", "boolean",
    # single select (and formula-shown-as-select)
    "anyof", "nanyof",
    # date
    "day_of_month",
    "date_is", "date_is_not", "date_is_within",
    "date_is_before", "date_is_on_or_before",
    "date_is_after", "date_is_on_or_after",
    # multi select
    "multiselect_has_any_of", "multiselect_has_none_of", "multiselect_has_all_of",
    "multiselect_is_exactly", "multiselect_is_not_exactly", "multiselect_has_only",
    "multiselect_count_eq", "multiselect_count_gt", "multiselect_count_lt",
    "multiselect_count_gte", "multiselect_count_lte",
    # links
    "link_row_has", "link_row_has_not", "link_row_has_all_of",
    "link_row_is_exactly", "link_row_is_not_exactly", "link_row_has_only",
    "link_row_contains", "link_row_not_contains",
    "link_count_eq", "link_count_gt", "link_count_lt",
    "link_count_gte", "link_count_lte",
    # lookup (element-wise over the materialized jsonb array)
    "has_empty_value", "has_not_empty_value",
    "has_value_higher", "has_value_higher_or_equal",
    "has_value_lower", "has_value_lower_or_equal",
    "has_not_value_higher", "has_not_value_higher_or_equal",
    "has_not_value_lower", "has_not_value_lower_or_equal",
    "has_date_equal", "has_date_before", "has_date_on_or_before",
    "has_date_after", "has_date_on_or_after", "has_date_within",
    "has_not_date_equal", "has_not_date_before", "has_not_date_on_or_before",
    "has_not_date_after", "has_not_date_on_or_after", "has_not_date_within",
    # files
    "filename_contains", "has_file_type", "files_lower_than",
    # collaborators / user
    "user_is", "user_is_not", "user_is_exactly",
    # resolver-only literals (T111-S4): never authored in the UI, produced when a
    # dynamic reference resolves to nothing.
    "always_false", "always_true",
})

# ── Foreign spelling -> canonical ────────────────────────────────
# T874 / T1155 / K-1 history: every entry below was once a name that compiled to
# an EMPTY WHERE somewhere. Grouped by which vocabulary it comes from so the
# next name is added next to its siblings instead of at the bottom.
OP_ALIASES = {
    # -- FilterControl (utils.js OPERATORS) --------------------------------
    "equal":                    "eq",
    "not_equal":                "neq",
    "contains":                 "like",
    "contains_not":             "unlike",
    "contains_word":            "like_word",
    "doesnt_contain_word":      "unlike_word",
    "length_is_lower_than":     "length_lt",
    "higher_than":              "gt",
    "higher_than_or_equal":     "gte",
    "lower_than":               "lt",
    "lower_than_or_equal":      "lte",
    "single_select_is_any_of":  "anyof",
    "single_select_is_none_of": "nanyof",
    "multiple_select_has":      "multiselect_has_any_of",
    "multiple_select_has_not":  "multiselect_has_none_of",
    "day_of_month_is":          "day_of_month",
    "has_value_equal":          "eq",
    "has_not_value_equal":      "neq",
    "has_value_contains":       "like",
    "has_not_value_contains":   "unlike",
    "has_value_contains_word":  "like_word",
    "has_not_value_contains_word": "unlike_word",
    "has_value_length_is_lower_than": "length_lt",
    "has_any_select_option_equal": "anyof",
    "has_not_select_option_equal": "nanyof",
    "multiple_collaborators_has":     "user_is",
    "multiple_collaborators_has_not": "user_is_not",

    # -- Baserow's own filter types (database_viewfilter) ------------------
    # The date half is spelled the same as FilterControl's and needs no alias;
    # the select half does, and its ABSENCE is what made a StatTile count the
    # whole table (T1155).
    "single_select_equal":      "eq",
    "single_select_not_equal":  "neq",
    "date_equals":              "date_is",
    "date_not_equal":           "date_is_not",
    "date_after":               "date_is_after",
    "date_after_or_equal":      "date_is_on_or_after",
    "date_before":              "date_is_before",
    "date_before_or_equal":     "date_is_on_or_before",
    # Legacy Baserow date types. The T1173 ticket called these dead ("no emitter
    # creates them") -- they are not: `database_viewfilter` still carries rows of
    # both, written by Baserow's own UI before it switched to the timezone-
    # prefixed value format, and this backend reads that table verbatim for the
    # link-picker view limit. They are expressible as an operator + a token, so
    # they are aliased rather than deleted; `date_tokens.parse_native_view_value`
    # supplies the token half.
    "date_after_today":         "date_is_after",
    "date_within_days":         "date_is_within",
    "date_equals_year":         "date_is",

    # -- backend spellings that predate the canonical set ------------------
    "nlike":                    "unlike",
    "notempty":                 "not_empty",
    "boolean_true":             "boolean",   # operand lives in the NAME, see below
    "boolean_false":            "boolean",
}

# Operators whose OPERAND is carried by the name itself, so aliasing them is a
# rename AND a value rewrite. Kept out of the plain path deliberately: a caller
# that only renames would turn `boolean_false` into "is checked".
NAME_CARRIES_VALUE = {
    "boolean_true":  ("boolean", "true"),
    "boolean_false": ("boolean", "false"),
}

# Operators that take no operand -- an empty value is the whole condition, not a
# reason to drop it.
NO_VALUE_OPS = frozenset({
    "empty", "not_empty", "is_even_and_whole",
    "has_empty_value", "has_not_empty_value",
    "always_false", "always_true",
})


def canonical_op(op):
    """Any spelling -> the canonical name, unchanged when already canonical or
    simply unknown (the caller decides what to do with unknown; see
    `warn_dropped`). Never raises -- a filter tree is user data."""
    return OP_ALIASES.get(op, op)


# ── Number operands (T2298, the maintainer's decision 2026-11-30) ─────────
# ONE reading of "what number did the user type", shared by filters_sql (SQL),
# filters_lookup (lookup elements) and router_stat (in-memory), so a tab count
# and the list under it cannot disagree about the same saved filter.
#   * comma and dot are both the DECIMAL separator: "1,5" == "1.5" == 1.5;
#   * there are no thousands separators: "1 000" (any inner space) is TEXT,
#     and so is "1,000.5" -- it would be read as two separators;
#   * a TEXT operand on a number field follows Baserow: eq/lt/lte/gt/gte match
#     NO row, neq matches EVERY row (number_text_answer). Before T2298 the
#     condition was dropped, so the list got WIDER than what was saved.
#   * a BLANK operand is still "no filter" (dropped, out loud): Baserow ignores
#     an empty filter value too, and the UI sends one while a value is typed.
_NUM_RE = re.compile(r"^[+-]?(?:\d+(?:[.,]\d*)?|[.,]\d+)(?:[eE][+-]?\d+)?$")
NUM_CMP_OPS = frozenset(("eq", "neq", "lt", "lte", "gt", "gte"))
NUMERIC_UIDTS = frozenset(("Number", "Decimal", "Currency", "Percent", "Rating",
                           "AutoNumber", "Count", "FormulaNumber"))


def parse_number_operand(value):
    """float, or None when `value` is not a number under the rules above."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float, _Dec)):
        return float(value)
    s = str(value).strip()
    return float(s.replace(",", ".")) if _NUM_RE.match(s) else None


def is_blank_operand(value):
    return value is None or str(value).strip() == ""


def is_unset_operand(value):
    """T2423: the operand the builder writes for a condition whose value nobody
    has picked yet -- blank, or an empty record list ('[]' from the link picker).
    A half-built condition is a normal editing state, not a defect: it is still
    dropped, but it must not be reported as one."""
    if is_blank_operand(value):
        return True
    if isinstance(value, (list, tuple)):
        return not value
    return isinstance(value, str) and value.replace(" ", "") == "[]"


def number_text_answer(op):
    """Baserow's answer for a non-blank TEXT operand on a number field: only a
    NEGATED comparison (`neq`, `has_not_*`) holds, and then for every row."""
    return op == "neq" or op.startswith("has_not_")


def number_cmp_hit(op, cell, operand):
    """In-memory twin of filters_sql._num_cmp for one cell (router_stat).
    bool, or None for a blank operand (the caller drops it, like the SQL half).
    An empty cell is SQL NULL: it fails every comparison and passes `neq`."""
    b = parse_number_operand(operand)
    if b is None:
        return None if is_blank_operand(operand) else number_text_answer(op)
    a = None if isinstance(cell, (list, dict)) else parse_number_operand(cell)
    if a is None:
        return op == "neq"
    return {"eq": a == b, "neq": a != b, "lt": a < b, "lte": a <= b,
            "gt": a > b, "gte": a >= b}[op]


def is_numeric_cell(uidt, value):
    """The field is a number field: by its uidt, or by the cell's Python type."""
    return uidt in NUMERIC_UIDTS or (isinstance(value, (int, float, _Dec))
                                     and not isinstance(value, bool))


def split_named_operand(op, value):
    """(operator, value) with a name-carried operand unpacked.

    `boolean_true` / `boolean_false` are the only pair in any of the three
    vocabularies whose operand hides in the operator name. They used to fall
    through every if/elif chain untouched, because an alias table renames the
    operator and never touches the value."""
    pair = NAME_CARRIES_VALUE.get(op)
    return pair if pair else (canonical_op(op), value)


def warn_dropped(log, where, cond, operator, why="unknown operator"):
    """The ONE unknown-operator policy: drop the condition and name it in the
    log. Dropping makes the answer WIDER than what was saved -- that stays true,
    because two policies for one saved rule would mean two different numbers for
    one question -- but it stops being invisible.

    T1510: it also COUNTS. A dropped condition makes a tile answer for more rows
    than the saved filter allows, and until now the only trace was a line in the
    journal -- WARNING is a breadcrumb in the error system, not an event, so
    nothing read it. The count goes through swallow(), deliberately, rather than
    growing a second registry: swallow already has a counter, a log line and a
    reader (/panel/dev-stats -> the dev pill), and a second registry for the same
    question is how one question grows two numbers.

    `log` is the caller's logger, `where` its module tag, `cond` the leaf dict.

    T2423: a condition still waiting for its value (just added in the builder,
    nothing picked) is dropped all the same, but it is editing, not a defect --
    every preview refresh used to file it in GlitchTip -- so it is not counted.
    An operator the field does not know stays reported whatever its value."""
    c = cond if isinstance(cond, dict) else {}
    if is_unset_operand(c.get("value")) and why != "unknown operator":   # an unknown operator is a defect either way
        log.debug("[%s] unfinished condition skipped: field=%r operator=%r", where, c.get("field"), operator)
        return
    swallow('%s.condition_dropped' % where, why=why, operator=str(operator),
            field=str(c.get("field")), uidt=str(c.get("fieldUidt")))
    log.warning(
        "[%s] condition dropped (%s), filter is WIDER than saved: "
        "field=%r operator=%r uidt=%r value=%r",
        where, why, c.get("field"), operator, c.get("fieldUidt"),
        repr(c.get("value"))[:60])
