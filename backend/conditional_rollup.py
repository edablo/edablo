# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/conditional_rollup.py  (T9 / F18 — conditional rollups)
"""Pure generator for conditional rollups — the Airtable-style "rollup / count
with a filter" that Baserow has no native field for.

There is NO new field type. The panel keeps the native `rollup` and `count`
field editors; "conditional" is just a PROPERTY — the moment a filter is added,
the field is implemented as a generated Baserow **Formula** field instead of a
native rollup/count, and when the filter is cleared it converts back. The
structured config lives in a per-table sidecar (the single source of truth,
never parsed back) and is COMPILED here into the formula:

    rollup:  AGG( filter( lookup('Link', 'Target'), <filter> ) )
    count:   count( filter( field('Link'),          <filter> ) )

With an empty filter the filter() wrapper is dropped: AGG(lookup(...)) /
count(field(...)) — i.e. the same value a native rollup/count would produce.

The <filter> is the SAME nested filter tree the rest of the panel already uses
(components/FilterControl): {logicalOperator, conditions:[{field,operator,value}
| nested group]}, with `operator` being the Baserow backend filter type
(equal / not_equal / contains / higher_than / empty / boolean / ...) and `field`
a "field_XXXX" key of the LINKED (target) table. Reusing that tree means the
builder gets groups + the AI filter assist for free; this module just maps each
operator to a formula boolean and nests groups with and()/or().

This module is PURE — no DB, no HTTP, no Baserow. It is handed pre-resolved
{field_id -> name} and {field_id -> type} maps (the caller builds them from the
LIVE schema on every save, so a renamed field flows through automatically) and
returns the formula string plus a verdict. The router owns all I/O, and Baserow
itself validates the generated formula at field-save time (a bad function comes
back as a 422, surfaced per entry — it can never corrupt data).

Decisions locked with the maintainer (see docs/archive/PROMPT_T9_conditional_rollup.md):
  1. The sidecar is the only source of truth; the Baserow formula is a generated
     artefact, never round-tripped back into structured config (no parser).
  2. All field references are stored as STRING "field_XXXX" (D3), never ints.
  3. Rename-safe by construction: names are resolved from the live schema at
     build time, so we never rely on Baserow propagating a rename.
  4. A DELETED referenced field -> a gentle "broken" verdict, never a crash; an
     unsupported filter operator -> a clear "unsupported" verdict (no formula
     pushed), never a silently-loosened filter.
"""

import json
import re
import secrets

from . import rollup_join, rollup_limits

SCHEMA_VERSION = 1

# Aggregations valid for kind="rollup". Mirrors the native rollup function set
# (FieldEditorModal ROLLUP_FUNCTIONS / allowedRollupFns) so the SAME picker
# drives native and conditional rollups. Each maps to a Baserow array function
# (sum/avg/min/max/count/every/any all confirmed in baserow_formula_reference).
# "join" is ours, not Baserow's: rollup_join.py (T709).
ROLLUP_AGGS = ("sum", "avg", "min", "max", "count", "every", "any", "join")

# Baserow backend filter operators we can compile to a formula boolean today.
# Comparison ops -> infix; the rest are special-cased in _operator_expr. Any
# operator NOT here (date_*, link_row_*, multiple_select_*, contains_word,
# length_is_lower_than, has_file_type, ...) is reported as unsupported.
_CMP_OPS = {
    "equal": "=", "not_equal": "!=",
    "higher_than": ">", "higher_than_or_equal": ">=",
    "lower_than": "<", "lower_than_or_equal": "<=",
}
_DATE_OPS = frozenset({"date_is", "date_is_not", "date_is_before",
                       "date_is_on_or_before", "date_is_after", "date_is_on_or_after",
                       "date_is_within", "day_of_month_is"})
_LINK_OPS = frozenset({"link_row_has", "link_row_has_not",
                       "link_row_contains", "link_row_not_contains"})
SUPPORTED_FILTER_OPS = frozenset(
    set(_CMP_OPS) | {"contains", "contains_not", "empty", "not_empty", "boolean",
                     "starts_with",
                     "single_select_is_any_of", "single_select_is_none_of"}
    | set(_DATE_OPS) | set(_LINK_OPS)
)

# T185 date compilation. Empirically verified on live Baserow 2.3.1 (formula
# type endpoint + a runtime probe field): date_interval() EXISTS in this dialect
# (T158's "no date_interval" assumption was wrong), datetime_format() is a raw
# to_char passthrough (ISO-week tokens IYYY/IW work and IW is zero-padded), and
# date +/- interval arithmetic types fine inside filter(). So the FULL panel
# token set (DATE_SUB_OPTIONS) now compiles:
#   POINT tokens  (today / yesterday / tomorrow / one_*_ago / <unit>_ago::N /
#                  <unit>_from_now::N / exact_date) -> day-truncated LHS
#                  compared to today() +/- date_interval(...);
#   PERIOD tokens (last|this|next week/month/year, last_* added in T884) ->
#                  numeric period-key equality / ordering that stays relative on
#                  recompute (this_month / this_year keep their original
#                  year()/month() decomposition);
#   WITHIN        (date_is_within + a duration token) -> a span reaching
#                  to/from today(), mirroring FilterControl resolveWithinRange.
# The LHS is day-truncated for point/span comparisons so datetime lookups
# filter with day precision -- the same contract filters_sql.py enforces with
# DATE(col).
_EXACT_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DATE_CMP = {"date_is": "=", "date_is_within": "=", "date_is_not": "!=",
             "date_is_before": "<", "date_is_on_or_before": "<=",
             "date_is_after": ">", "date_is_on_or_after": ">="}

# T1173: the token NAMES come from `date_tokens`, the one place the vocabulary
# is written down. What cannot come from there is the arithmetic: `date_tokens`
# resolves a token to a concrete day on the SERVER clock, and this module
# compiles to a Baserow FORMULA that Baserow re-evaluates later, on its own.
# Resolving here would freeze the rollup to the day it was saved -- so this file
# shares the vocabulary and keeps its own evaluator, deliberately.
from .date_tokens import (N_TOKEN_UNITS as _N_TOKEN_UNITS,          # noqa: E402
                          NAMED_OFFSETS as _NAMED_OFFSETS,
                          split_token as _split_token)


def _interval(spec):
    return "date_interval('" + spec + "')"


def _tok_n(token):
    """Split 'days_ago::3' -> ('days_ago', 3), clamped. The split itself is
    `date_tokens.split_token` (T1173: one parser, not five); the clamp is local
    because only this file interpolates N into a SQL-ish interval literal."""
    tok, n = _split_token(token)
    return tok, max(0, min(n, 100000))


def _day_trunc(expr):
    """Day-truncate a date/datetime expr so comparisons stay day-precision even
    when the lookup target is a datetime (parity with filters_sql DATE(col))."""
    return "todate(datetime_format(" + expr + ", 'YYYY-MM-DD'), 'YYYY-MM-DD')"


def _week_key(expr):
    """ISO week as a single comparable number: IYYY * 100 + IW (IW is
    zero-padded/two-digit, so the composition is strictly ordered)."""
    return ("tonumber(datetime_format(" + expr + ", 'IYYY')) * 100 + "
            "tonumber(datetime_format(" + expr + ", 'IW'))")


def _month_key(expr):
    return "year(" + expr + ") * 100 + month(" + expr + ")"

_FIELD_KEY_RE = re.compile(r"^field_\d+$")
# Baserow field types whose values compare as bare numbers (no quotes).
_NUMERIC_TYPES = frozenset({"number", "rating", "autonumber", "duration", "count"})
_MAX_DEPTH = 25  # filter-tree recursion guard


# ───────────────────────── literal escaping ─────────────────────────

def _str_literal(s):
    """A Baserow formula string literal. Baserow accepts both ' and " quoting,
    so pick the quote the value does NOT contain (avoids most escaping); if it
    contains both, single-quote and escape the quote.

    T2512, checked against Baserow's own parser (convert_string_literal_token_to_string):
    a backslash means something ONLY in front of the literal's own quote. Inside
    the text it is an ordinary character, so it is never doubled; at the END it
    swallows the closing quote and the whole formula is a syntax error. No literal
    can hold such a text, so it is written with one more character and cut back."""
    s = "" if s is None else str(s)
    if s.endswith("\\"):
        return "left(" + _str_literal(s + " ") + ", " + str(len(s)) + ")"
    if "'" not in s:
        return "'" + s + "'"
    if '"' not in s:
        return '"' + s + '"'
    if "\\'" in s:   # both quotes AND a backslash before one: no single literal holds it
        return "concat(" + """, "'", """.join(_str_literal(p) for p in s.split("'")) + ")"
    return "'" + s.replace("'", "\\'") + "'"


def _field_ref(name):
    """field('Name') — reference a field of THIS table by its live title."""
    return "field(" + _str_literal(name) + ")"


def _lookup(link_name, target_name):
    """lookup('Link', 'Target') — array of one field's values across links."""
    return "lookup(" + _str_literal(link_name) + ", " + _str_literal(target_name) + ")"


def _num_str(num):
    """Compact numeric literal: drop the .0 from integer-valued floats."""
    f = float(num)
    return str(int(f)) if f.is_integer() else repr(f)


def _format_value(value, field_type):
    """Type-aware literal for the RHS of a condition. Numeric fields compare as
    bare numbers; booleans as true / false; everything else as a quoted string.
    A non-numeric value on a numeric field falls back to a quoted string."""
    t = (field_type or "").lower()
    if t == "boolean":
        if isinstance(value, bool):
            return "true" if value else "false"
        return "true" if str(value).strip().lower() in ("true", "1", "yes", "checked") else "false"
    if t in _NUMERIC_TYPES:
        try:
            return _num_str(value)
        except (TypeError, ValueError):
            return _str_literal(value)
    return _str_literal(value)


# ───────────────────────── filter-tree compiler ─────────────────────

def _nest_binary(op, exprs):
    """Baserow and()/or() are BINARY — nest right for three or more:
    and(a, and(b, c)). A single expr passes through; zero exprs -> None."""
    exprs = [e for e in exprs if e]
    if not exprs:
        return None
    # Joined once (T2695): growing the string per item copies it whole each time.
    return "".join([op + "(" + e + ", " for e in exprs[:-1]] + [exprs[-1], ")" * (len(exprs) - 1)])


def _date_point(token):
    """Baserow expr for a POINT (single-day) date token, else None. Covers
    today / yesterday / tomorrow / one_*_ago / <unit>_ago::N /
    <unit>_from_now::N / exact_date::YYYY-MM-DD."""
    if token == "today":
        return "today()"
    if not isinstance(token, str):
        return None
    if token.startswith("exact_date::"):
        d = token[len("exact_date::"):]
        if _EXACT_DATE_RE.match(d):
            return "todate(" + _str_literal(d) + ", 'YYYY-MM-DD')"
        return None
    if token in _NAMED_OFFSETS:
        spec, sign = _NAMED_OFFSETS[token]
        return "today() " + ("-" if sign < 0 else "+") + " " + _interval(spec)
    tok, n = _tok_n(token)
    if tok in _N_TOKEN_UNITS:
        unit, sign = _N_TOKEN_UNITS[tok]
        return ("today() " + ("-" if sign < 0 else "+") + " "
                + _interval(str(n) + " " + unit))
    return None


def _within_span(token):
    """(lo, hi) exprs for the 'is within' operator on a DURATION token -- a span
    reaching to/from today (FilterControl resolveWithinRange parity). Returns
    None for point/period tokens (they keep point/period-key semantics)."""
    if token in ("one_week_ago", "one_month_ago", "one_year_ago"):
        return ("today() - " + _interval(_NAMED_OFFSETS[token][0]), "today()")
    tok, n = _tok_n(token)
    if tok in _N_TOKEN_UNITS:
        unit, sign = _N_TOKEN_UNITS[tok]
        iv = _interval(str(n) + " " + unit)
        if sign < 0:
            return ("today() - " + iv, "today()")
        return ("today()", "today() + " + iv)
    return None


def _date_expr(op, lhs, token):
    """Compile a date condition (T158, expanded T185). POINT tokens compare the
    day-truncated LHS to today() +/- an interval (or an exact date); PERIOD
    tokens compare period keys so the period stays relative on recompute;
    date_is_within with a duration token spans to/from today. Unsupported
    tokens -> None."""
    token = token if isinstance(token, str) and token else "today"
    c = _DATE_CMP.get(op)
    if c is None:
        return None
    lhsd = _day_trunc(lhs)

    if op == "date_is_within":
        span = _within_span(token)
        if span:
            lo, hi = span
            return "and(" + lhsd + " >= " + lo + ", " + lhsd + " <= " + hi + ")"

    pt = _date_point(token)
    if pt is not None:
        return lhsd + " " + c + " " + pt
    y, ty = "year(" + lhs + ")", "year(today())"
    m, tm = "month(" + lhs + ")", "month(today())"
    if token == "this_year":
        table = {
            "date_is": y + " = " + ty, "date_is_within": y + " = " + ty,
            "date_is_not": y + " != " + ty,
            "date_is_before": y + " < " + ty, "date_is_on_or_before": y + " <= " + ty,
            "date_is_after": y + " > " + ty, "date_is_on_or_after": y + " >= " + ty,
        }
        return table.get(op)
    if token == "this_month":
        memb = "and(" + y + " = " + ty + ", " + m + " = " + tm + ")"
        not_memb = "or(" + y + " != " + ty + ", " + m + " != " + tm + ")"
        before = "or(" + y + " < " + ty + ", and(" + y + " = " + ty + ", " + m + " < " + tm + "))"
        on_before = "or(" + y + " < " + ty + ", and(" + y + " = " + ty + ", " + m + " <= " + tm + "))"
        after = "or(" + y + " > " + ty + ", and(" + y + " = " + ty + ", " + m + " > " + tm + "))"
        on_after = "or(" + y + " > " + ty + ", and(" + y + " = " + ty + ", " + m + " >= " + tm + "))"
        table = {
            "date_is": memb, "date_is_within": memb, "date_is_not": not_memb,
            "date_is_before": before, "date_is_on_or_before": on_before,
            "date_is_after": after, "date_is_on_or_after": on_after,
        }
        return table.get(op)

    # Remaining PERIOD tokens -> numeric period-key comparison. The key orders
    # periods chronologically, so plain =/!=/</<=/>/>= match the panel's
    # boundary semantics exactly (before a period == in an earlier period, on
    # or before == in the same or an earlier period, etc.).
    if token == "next_year":
        key, ref = y, ty + " + 1"
    elif token == "last_year":
        key, ref = y, ty + " - 1"
    elif token == "this_week":
        key, ref = _week_key(lhs), _week_key("today()")
    elif token == "next_week":
        key, ref = _week_key(lhs), _week_key("today() + " + _interval("7 days"))
    elif token == "last_week":
        key, ref = _week_key(lhs), _week_key("today() - " + _interval("7 days"))
    elif token == "next_month":
        nxt = "today() + " + _interval("1 month")
        key, ref = _month_key(lhs), _month_key(nxt)
    elif token == "last_month":
        # T884: month keys are year*100+month, so the January case resolves to
        # the previous year's December on its own.
        prv = "today() - " + _interval("1 month")
        key, ref = _month_key(lhs), _month_key(prv)
    else:
        return None
    return "(" + key + ") " + c + " (" + ref + ")"


def _link_labels(value):
    """Primary-name labels captured by the link picker value
    ('[{"id":1,"label":"Northwind"}]'). T158 matches links by NAME (this dialect can't
    compare link rows by id in a formula); a later rename needs a re-save."""
    if isinstance(value, str):
        try:
            arr = json.loads(value or "[]")
        except (ValueError, TypeError):
            return []
    elif isinstance(value, list):
        arr = value
    else:
        return []
    out = []
    for it in arr:
        if isinstance(it, dict):
            lbl = it.get("label")
            if isinstance(lbl, str) and lbl.strip():
                out.append(lbl.strip())
        elif isinstance(it, str) and it.strip():
            out.append(it.strip())
    return out


def _link_expr(op, lhs, value):
    """Compile a Links condition (T158). has (ANY of) / has_not (NONE of) do EXACT name membership
    (delimiter-guarded, single or multi links); contains/not_contains are a
    free-text substring. is_exactly is not compilable and never reaches here.
    has/has_not use the picker records (by label); contains/not_contains use a
    free-text substring. is_exactly is not compilable and never reaches here."""
    txt = "totext(" + lhs + ")"
    if op == "link_row_contains":
        return ("contains(" + txt + ", " + _str_literal(value) + ")") if str(value or "").strip() else None
    if op == "link_row_not_contains":
        return ("contains(" + txt + ", " + _str_literal(value) + ") = false") if str(value or "").strip() else None
    labels = _link_labels(value)
    if not labels:
        return None
    # Exact NAME membership, delimiter-guarded so a pick of 'Northwind' never matches
    # 'EDABLO2', and it holds whether the record links one row or many. SEP is a
    # sentinel unlikely to occur in a primary value; join() lets us control the
    # separator instead of trusting totext()'s internal one.
    sep = "~#~"
    wrapped = ("concat(" + _str_literal(sep) + ", join(" + lhs + ", "
               + _str_literal(sep) + "), " + _str_literal(sep) + ")")

    def _member(lbl):
        return "contains(" + wrapped + ", " + _str_literal(sep + lbl + sep) + ")"
    if op == "link_row_has":
        return _nest_binary("or", [_member(l) for l in labels])
    if op == "link_row_has_not":
        return _nest_binary("and", [_member(l) + " = false" for l in labels])
    return None


def _operator_expr(op, lhs, value, field_type, unsupported):
    """Map one Baserow backend filter operator to a formula boolean over `lhs`
    (a lookup() evaluated element-wise inside filter()). Unsupported operators
    are appended to `unsupported` and return None."""
    if op == "empty":
        return "isblank(" + lhs + ")"
    if op == "not_empty":
        return "isblank(" + lhs + ") = false"
    if op == "boolean":
        return lhs + " = " + _format_value(value, "boolean")
    if op in _CMP_OPS:
        return lhs + " " + _CMP_OPS[op] + " " + _format_value(value, field_type)
    if op == "contains":
        return "contains(" + lhs + ", " + _str_literal(value) + ")"
    if op == "contains_not":
        return "contains(" + lhs + ", " + _str_literal(value) + ") = false"
    if op == "starts_with":
        # Baserow 2.3 view-filter parity; no native startswith() function, so
        # compare the left() prefix. Verified typing on live 2.3.1.
        s = "" if value is None else str(value)
        if not s:
            return None
        return "left(totext(" + lhs + "), " + str(len(s)) + ") = " + _str_literal(s)
    if op in ("single_select_is_any_of", "single_select_is_none_of"):
        # Value is a comma-separated set of option labels (same shape the client
        # evaluator's valList() and config_integrity's _SELECT_EXACT_OPS use). A
        # single-select cell holds ONE label, so "any of" == OR of equals and
        # "none of" == non-empty AND none-of-them (mirrors tableHelpers.jsx).
        opts = [o.strip() for o in str(value or "").split(",") if o.strip()]
        if not opts:
            return None  # no options chosen -> leaf adds no constraint (dropped)
        if op == "single_select_is_any_of":
            return _nest_binary("or", [lhs + " = " + _format_value(o, field_type) for o in opts])
        return _nest_binary("and",
                            ["isblank(" + lhs + ") = false"]
                            + [lhs + " != " + _format_value(o, field_type) for o in opts])
    if op == "day_of_month_is":
        try:
            n = int(str(value).strip())
        except (TypeError, ValueError):
            return None
        return "day(" + lhs + ") = " + str(n)
    if op in _DATE_CMP:
        return _date_expr(op, lhs, value)
    if op in _LINK_OPS:
        return _link_expr(op, lhs, value)
    if op:
        unsupported.append(op)
    return None


def _compile_condition(c, link_name, id_to_name, id_to_type, missing, unsupported, helpers):
    fid = c.get("field")
    if not (isinstance(fid, str) and _FIELD_KEY_RE.match(fid)):
        return None
    name = id_to_name.get(fid)
    if not name:
        missing.append(fid)
        return None
    op = c.get("operator")
    ftype = id_to_type.get(fid)
    # empty / not_empty on a LINK sub-field: inside filter() a lookup() of a link
    # field collapses to an aggregate over the whole linked set (isblank / totext /
    # join all lose per-row alignment -- verified on live Baserow 2.3.1, T188), so
    # a per-row emptiness test is impossible inline. Route it through a scalar
    # count() helper materialised on the target table and referenced per row; the
    # router provisions that helper field before pushing this formula.
    if op in ("empty", "not_empty") and ftype == "link_row":
        hname = _link_count_helper_name(fid)
        helpers.append({"name": hname, "targetLinkFieldId": fid,
                        "formula": "count(" + _field_ref(name) + ")"})
        cnt = _lookup(link_name, hname)
        return cnt + (" = 0" if op == "empty" else " > 0")
    return _operator_expr(op, _lookup(link_name, name),
                          c.get("value"), ftype, unsupported)


def _compile_filter(node, link_name, id_to_name, id_to_type, missing, unsupported, helpers, depth=0):
    """Compile a FilterControl filter tree into a single formula boolean (or None
    when empty). Groups recurse and combine with and()/or()."""
    if not isinstance(node, dict) or depth > _MAX_DEPTH:
        return None
    conds = node.get("conditions")
    if not isinstance(conds, list):
        return None
    exprs = []
    for item in conds:
        if not isinstance(item, dict):
            continue
        if item.get("type") == "group":
            e = _compile_filter(item, link_name, id_to_name, id_to_type,
                                missing, unsupported, helpers, depth + 1)
        else:
            e = _compile_condition(item, link_name, id_to_name, id_to_type,
                                   missing, unsupported, helpers)
        if e:
            exprs.append(e)
    op = "or" if str(node.get("logicalOperator")).lower() == "or" else "and"
    return _nest_binary(op, exprs)


def _substitute_values(text, replacement):
    """Substitute the `values` placeholder in a rollup's free-form aggregation
    formula with the (filtered) array expression. Respects single/double quoted
    string literals and word boundaries, so a literal 'values' inside a string or
    a longer identifier is left untouched (Airtable-style `…(values)` convention)."""
    if len(replacement) * text.count("values") > rollup_limits.MAX_FORMULA_CHARS:   # T2695: repeated per word
        return None
    out = []
    i, n, quote = 0, len(text), None
    while i < n:
        ch = text[i]
        if quote is not None:
            out.append(ch)
            if ch == quote:
                quote = None
            i += 1
            continue
        if ch == "'" or ch == '"':
            quote = ch
            out.append(ch)
            i += 1
            continue
        if (text[i:i + 6] == "values"
                and (i == 0 or not (text[i - 1].isalnum() or text[i - 1] == "_"))
                and (i + 6 >= n or not (text[i + 6].isalnum() or text[i + 6] == "_"))):
            out.append(replacement)
            i += 6
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _dedup(seq):
    seen = set()
    return [x for x in seq if not (x in seen or seen.add(x))]


def _dedup_helpers(helpers):
    """Dedup helper requests by managed name (several conditions may target the
    same link field -> one shared count() helper)."""
    seen, out = set(), []
    for h in helpers:
        if h["name"] not in seen:
            seen.add(h["name"])
            out.append(h)
    return out


LINK_COUNT_HELPER_PREFIX = "_cr_linkcount_"


def _link_count_helper_name(field_id):
    """Stable panel-managed name for the scalar count() helper that materialises a
    link sub-field's per-row cardinality on the target table. Id-based so a rename
    of the link never changes it; the prefix marks it panel-managed."""
    n = field_id.split("_", 1)[1] if isinstance(field_id, str) and "_" in field_id else str(field_id)
    return LINK_COUNT_HELPER_PREFIX + n


def collect_link_helpers(rollup, id_to_type):
    """Every link-count helper a rollup's filter needs, walked straight from the
    condition tree (empty/not_empty on a link_row field) -- independent of whether
    the formula compiles. The router uses this to reconcile helper fields on the
    target table, including deleting orphans when a condition is removed. Returns a
    deduped list of {"name", "fieldId"}."""
    out = []

    def _walk(node):
        if not isinstance(node, dict):
            return
        for item in node.get("conditions") or []:
            if not isinstance(item, dict):
                continue
            if item.get("type") == "group":
                _walk(item)
                continue
            fid = item.get("field")
            if (isinstance(fid, str) and _FIELD_KEY_RE.match(fid)
                    and item.get("operator") in ("empty", "not_empty")
                    and id_to_type.get(fid) == "link_row"):
                out.append({"name": _link_count_helper_name(fid), "fieldId": fid})

    _walk(rollup.get("filter"))
    return _dedup_helpers(out)


# ───────────────────────── formula builder ──────────────────────────

def entry_unchanged(new_rollup, old_rollup):
    """T192: True when a normalized sidecar entry is byte-identical to its
    previous incarnation -- the user did not touch this rollup in the current
    save. Both sides must have passed normalize() (stable keys / value shapes),
    which holds for the incoming PUT body and for the sidecar written by the
    previous PUT. Any doubt (missing/odd shapes) -> False, i.e. push (safe)."""
    if not isinstance(new_rollup, dict) or not isinstance(old_rollup, dict):
        return False
    try:
        return (json.dumps(new_rollup, sort_keys=True, ensure_ascii=False)
                == json.dumps(old_rollup, sort_keys=True, ensure_ascii=False))
    except Exception:
        return False


def live_field_matches(live, formula, name, fmt):
    """T192: True when the LIVE Baserow field already equals the generated
    artefact we are about to push -- same type/formula/name and, for a
    number-result formula, the same display format (mirrors the T173 mapping).
    Pushing such a field again is a pure no-op recompute. A drifted field
    (manual Baserow edit) fails the match and gets healed by the normal push."""
    if not isinstance(live, dict) or live.get("type") != "formula":
        return False
    if live.get("formula") != formula:
        return False
    if name and live.get("name") != name:
        return False
    rt = live.get("array_formula_type") or live.get("formula_type")
    if isinstance(fmt, dict) and fmt and rt == "number":
        want = {"number_decimal_places": fmt.get("decimals", 0),
                "number_separator": fmt.get("separator") or "",
                "number_prefix": fmt.get("prefix") or "",
                "number_suffix": fmt.get("suffix") or ""}
        if any(live.get(k) != v for k, v in want.items()):
            return False
    return True


def build_formula(rollup, id_to_name, id_to_type, fields=None):
    """Compile one normalized rollup entry into a Baserow formula string.
    `fields` ({field_id: raw REST field}) is needed by agg "join" only.

    Returns:
        {"formula": str|None, "broken": bool, "missingFields": [field_id,...],
         "unsupportedOps": [op,...], "error": str|None}

    broken=True (with the dead field ids) -> a referenced field is gone from the
    live schema; the caller must NOT push a formula. unsupportedOps -> the filter
    uses an operator we can't compile yet (also no formula). `error` is any other
    config-level problem. All three are surfaced per entry; none corrupts data."""
    missing = []
    unsupported = []

    link_id = rollup.get("linkFieldId")
    link_name = id_to_name.get(link_id)
    if not link_name and link_id:
        missing.append(link_id)

    kind = rollup.get("kind")
    kind = kind if kind in ("rollup", "count", "lookup") else "rollup"

    # Compile the filter even when the link is dead, so the UI can report every
    # broken / unsupported reference in one pass.
    helpers = []
    cond = _compile_filter(rollup.get("filter"), link_name or "",
                           id_to_name, id_to_type, missing, unsupported, helpers)

    target_name = None
    if kind in ("rollup", "lookup"):
        target_id = rollup.get("targetFieldId")
        target_name = id_to_name.get(target_id)
        if not target_name and target_id:
            missing.append(target_id)
    missing += [k["fieldId"] for k in rollup.get("sort") or [] if not id_to_name.get(k["fieldId"])]

    missing = _dedup(missing)
    if missing:
        return {"formula": None, "broken": True, "missingFields": missing,
                "unsupportedOps": [], "error": None, "requiredHelpers": []}
    if unsupported:
        uo = _dedup(unsupported)
        return {"formula": None, "broken": False, "missingFields": [],
                "unsupportedOps": uo, "requiredHelpers": [],
                "error": "Unsupported filter operator(s): " + ", ".join(uo)}

    if kind == "count":
        base = _field_ref(link_name)
        inner = "filter(" + base + ", " + cond + ")" if cond else base
        formula = "count(" + inner + ")"
    else:
        arr = _lookup(link_name, target_name)
        filtered = "filter(" + arr + ", " + cond + ")" if cond else arr
        if kind == "lookup":
            # A conditional lookup is just the filtered array (rendered as a list).
            formula = filtered
        else:
            agg_formula = rollup.get("aggFormula")
            if isinstance(agg_formula, str) and agg_formula.strip():
                # Free-form aggregation (Airtable-style): `values` -> the filtered array.
                formula = _substitute_values(agg_formula.strip(), filtered)
                if formula is None:
                    return {"formula": None, "broken": False, "missingFields": [],
                            "unsupportedOps": [], "requiredHelpers": [],
                            "error": "The aggregation formula becomes too long"}
            else:
                agg = rollup.get("agg")
                if agg == "join":
                    values, marks, err = rollup_join.join_parts(   # T709
                        rollup, fields or {}, lambda fid: _lookup(link_name, id_to_name[fid]))
                    if err:
                        return {"formula": None, "broken": False, "missingFields": [],
                                "unsupportedOps": [], "requiredHelpers": [], "error": err}
                    cond = _nest_binary("and", [cond] + marks)
                    values = "filter(" + values + ", " + cond + ")" if cond else values
                    formula = "join(" + values + ", " + _str_literal(rollup["separator"]) + ")"
                elif agg not in ROLLUP_AGGS:
                    return {"formula": None, "broken": False, "missingFields": [],
                            "unsupportedOps": [], "requiredHelpers": [],
                            "error": "Unsupported aggregation '" + str(agg) + "'"}
                else:
                    formula = agg + "(" + filtered + ")"

    return {"formula": formula, "broken": False, "missingFields": [],
            "unsupportedOps": [], "error": None,
            "requiredHelpers": _dedup_helpers(helpers)}


# ───────────────────────── normalize / validate ─────────────────────

def _gen_id():
    return "cr_" + secrets.token_hex(4)


def _norm_field_id(v):
    return v if isinstance(v, str) and _FIELD_KEY_RE.match(v) else None


def _norm_filter(node, depth=0):
    """Sanitize a FilterControl filter tree to the keys we persist/compile.
    Drops malformed conditions and empty groups; caps recursion."""
    if not isinstance(node, dict) or depth > _MAX_DEPTH:
        return {"logicalOperator": "and", "conditions": []}
    conds_in = node.get("conditions")
    conds_in = conds_in if isinstance(conds_in, list) else []
    out = []
    for item in conds_in:
        if not isinstance(item, dict):
            continue
        if item.get("type") == "group":
            g = _norm_filter(item, depth + 1)
            if g["conditions"]:
                g["type"] = "group"
                if isinstance(item.get("id"), str):
                    g["id"] = item["id"]
                out.append(g)
            continue
        fid = item.get("field")
        op = item.get("operator")
        if not (isinstance(fid, str) and _FIELD_KEY_RE.match(fid)):
            continue
        if not (isinstance(op, str) and op):
            continue
        c = {"type": "condition", "field": fid, "operator": op,
             "value": item.get("value", "")}
        if isinstance(item.get("fieldUidt"), str):
            c["fieldUidt"] = item["fieldUidt"]
        if isinstance(item.get("id"), str):
            c["id"] = item["id"]
        out.append(c)
    return {"logicalOperator": "or" if str(node.get("logicalOperator")).lower() == "or" else "and",
            "conditions": out}


_VALID_SEPARATORS = frozenset({"", "COMMA_PERIOD", "PERIOD_COMMA", "SPACE_PERIOD", "SPACE_COMMA"})


def _norm_format(fmt):
    """T172: numeric display format for a number-result rollup/count (decimals /
    thousands separator / prefix / suffix). Baserow keeps these four columns on
    the formula field, so we persist them in the sidecar and re-apply them on
    every regen -- otherwise the generated Formula field is recreated with
    Baserow's default full precision (the 0,0000000000 symptom). Only valid keys
    survive; an empty/invalid dict -> None so a non-numeric conditional rollup
    (lookup / date result) is never polluted with number formatting."""
    if not isinstance(fmt, dict):
        return None
    out = {}
    dp = fmt.get("decimals")
    try:
        dp = int(dp)
    except (TypeError, ValueError):
        dp = None
    if dp is not None and 0 <= dp <= 10:
        out["decimals"] = dp
    sep = fmt.get("separator")
    if isinstance(sep, str) and sep in _VALID_SEPARATORS and sep:
        out["separator"] = sep
    # T1150: store prefix/suffix STRIPPED -- that is the only shape the live field
    # can ever hold. Baserow trims whitespace on number_prefix/number_suffix of a
    # `formula` field (probed on live Baserow 2.3.x: the same payload comes back
    # " EU "/" zl " on a `number` field and "EU"/"zl" on a `formula` field), and a
    # conditional rollup IS a formula field. Keeping the untrimmed value made the
    # sidecar disagree with the live field forever, which defeated the T192 no-op
    # skip (live_field_matches never matched) and forced the T173 format PATCH on
    # every single save. Legacy sidecars heal on their first save: one push, then
    # the normalized shape is written back and later saves are no-ops again.
    for k in ("prefix", "suffix"):
        v = fmt.get(k)
        if isinstance(v, str) and v.strip():
            out[k] = v.strip()
    return out or None


def _norm_rollup(it):
    if not isinstance(it, dict):
        return None
    rid = it.get("rollupId")
    if not (isinstance(rid, str) and rid):
        rid = _gen_id()
    kind = it.get("kind")
    kind = kind if kind in ("rollup", "count", "lookup") else "rollup"
    agg = it.get("agg") if it.get("agg") in ROLLUP_AGGS else "sum"
    out = {
        "rollupId": rid,
        "fieldId": _norm_field_id(it.get("fieldId")),
        "name": it.get("name").strip() if isinstance(it.get("name"), str) else "",
        "kind": kind,
        "linkFieldId": _norm_field_id(it.get("linkFieldId")),
        "targetFieldId": _norm_field_id(it.get("targetFieldId")),
        "agg": agg,
        "filter": _norm_filter(it.get("filter")),
    }
    af = it.get("aggFormula")
    if isinstance(af, str) and af.strip():
        out["aggFormula"] = af.strip()   # free-form rollup aggregation (`values` placeholder)
    elif kind == "rollup" and agg == "join":   # T709
        out.update(rollup_join.normalize(it, _norm_field_id))
    fmt = _norm_format(it.get("format"))
    if fmt:
        out["format"] = fmt   # T172: numeric display format
    return out


def normalize(cfg, table_id=None):
    """Legacy/partial config -> v1 envelope (additive, idempotent via _v)."""
    if not isinstance(cfg, dict):
        cfg = {}
    out = {"_v": SCHEMA_VERSION}
    tid = table_id if table_id is not None else cfg.get("tableId")
    if tid is not None:
        try:
            out["tableId"] = int(tid)
        except (TypeError, ValueError):
            pass
    items = cfg.get("rollups")
    items = items if isinstance(items, list) else []
    out["rollups"] = [r for r in (_norm_rollup(it) for it in items) if r]
    return out


def validate(cfg):
    """Structural validation for the PUT write path (shape only — broken / unsupported
    against the live schema is computed separately by build_formula). Returns a
    list of human-readable error strings (empty = ok)."""
    if not isinstance(cfg, dict):
        return ["conditional rollups config must be a JSON object"]
    items = cfg.get("rollups", [])
    if not isinstance(items, list):
        return ["'rollups' must be a list"]
    errs = []
    ids = set()
    for i, it in enumerate(items):
        if not isinstance(it, dict):
            errs.append("rollups[%d] must be an object" % i)
            continue
        rid = it.get("rollupId")
        if not (isinstance(rid, str) and rid):
            errs.append("rollups[%d] missing string 'rollupId'" % i)
        elif rid in ids:
            errs.append("rollups[%d] duplicate rollupId '%s'" % (i, rid))
        else:
            ids.add(rid)
        errs += rollup_limits.too_large(i, it)
        if not _norm_field_id(it.get("linkFieldId")):
            errs.append("rollups[%d] needs a link field (linkFieldId 'field_XXXX')" % i)
        kind = it.get("kind")
        if kind not in ("rollup", "count", "lookup"):
            errs.append("rollups[%d] kind must be 'rollup', 'count' or 'lookup'" % i)
        if kind in ("rollup", "lookup"):
            if not _norm_field_id(it.get("targetFieldId")):
                errs.append("rollups[%d] a %s needs a target field (targetFieldId)" % (i, kind))
            if kind == "rollup" and it.get("agg") not in ROLLUP_AGGS:
                errs.append("rollups[%d] aggregation must be one of %s" % (i, ", ".join(ROLLUP_AGGS)))
        errs += ["rollups[%d] %s" % (i, e) for e in rollup_join.problems(it)]
        f = it.get("filter")
        if f is not None and not isinstance(f, dict):
            errs.append("rollups[%d] 'filter' must be a filter object" % i)
    return errs


def target_outside(host_by_id, r, tenant_id):
    """T2428: True when the table this rollup's link points at is not in the caller's tenant
    (the save only checked the source table)."""
    from fastapi import HTTPException
    from .tenant_context import require_table_in_tenant
    lt = (host_by_id.get(r.get("linkFieldId")) or {}).get("link_row_table_id")
    if not lt:
        return False
    try:
        require_table_in_tenant(int(lt), tenant_id)
    except HTTPException:
        return True
    return False
