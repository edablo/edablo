# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/filters_lookup.py -- the LOOKUP registries of the filter compiler:
a lookup of a select, the element-wise lookup family (T185), and the date
operators on a lookup whose elements are dates (T1999).

Moved out of filters_sql.py (T1999) for the reason filters_user.py was (T1565):
filters_sql sat at its 1121-line cap and the fix had nowhere to land. The moved
builders are unchanged except that `_lk_date` now shares `_lk_day` with the new
date arm. filters_sql re-imports every registry name, so `FS._OPS_LOOKUP` still
resolves for test_filter_op_coverage.

T1999. A Lookup of a date field reports uidt FormulaDate (base_uidt Lookup), so
the picker offers the DATE operators and the wire carries fieldUidt=FormulaDate.
The date matcher dispatches on uidt and compiled `DATE("field_N")` -- on a jsonb
column, i.e. `function date(jsonb) does not exist`, a 500 on the whole read
(GlitchTip 130). `array_result` names the column shape instead of trusting the
uidt, and `_OPS_LOOKUP_DATE` reads each date operator element-wise: the row
matches when SOME element satisfies it, the reading the has_date_* family
already uses -- and the negated forms (neq, date_is_not) mean NO element
matches, like `neq` on a text lookup.
"""
from decimal import Decimal as _Dec
from . import date_tokens as _dtok
from .observability.swallow import swallow
from .filter_ops import parse_number_operand, is_blank_operand, number_text_answer   # T2298
from .option_names import lookup_option_names   # T2697

_JSB = "jsonb"


def array_result(c):
    """True when the column is the materialised jsonb ARRAY a lookup stores --
    a native lookup, or a formula/rollup whose result type is `array` (the
    conditional lookup of T1027 compiles to exactly that). One SELECT per
    formula condition, uncached, like `_numeric_formula_result`."""
    if c.fmodel == "lookupfield":
        return True
    if c.fmodel not in ("formulafield", "rollupfield"):
        return False
    try:
        c.cur.execute("SELECT formula_type FROM database_formulafield WHERE field_ptr_id=%s",
                      (int(c.fid),))
        r = c.cur.fetchone()
        return bool(r) and str(r[0] or "").lower() == "array"
    except Exception:
        # Falling back to "scalar" sends the condition to the date arm, which is
        # the 500 this function exists to prevent -- loud, never silent.
        swallow("filters_lookup.array_result", field_id=c.fid)
        return False


# ── Lookup of a select: match the option value inside the array ──
def _lookup_select(c):
    vals = lookup_option_names(c.cur, c.fid, c.val) if c.val else []
    if not vals:
        return ("false" if c.oper == "anyof" else "true", [])
    ph = ",".join(["%s"] * len(vals))
    coal = "COALESCE(%s, '[]'::%s)" % (c.col, _JSB)
    ex = ("EXISTS (SELECT 1 FROM %s_array_elements(%s) elem"
          " WHERE (elem->'value'->>'value') IN (%s))" % (_JSB, coal, ph))
    return (ex if c.oper == "anyof" else "NOT " + ex, list(vals))


_OPS_LOOKUP_SELECT = {"anyof": _lookup_select, "nanyof": _lookup_select}


# ── Python twin for router_stat._eval_cond (T2067) ───────────────
# The stat post-filter reads the same arrays as dicts. A lookup of a select is
# [{id, value: {id, color, value}}]; taking `value` alone compared the option
# DICT, so every select operator on such a field counted zero.
def elem_label(item) -> str:
    """One array element -> its label, as COALESCE(elem->'value'->>'value', elem->>'value')."""
    if not isinstance(item, dict):
        return str(item if item is not None else "")
    x = item.get("value")
    if isinstance(x, dict):
        x = x.get("value")
    if x is None or x == "":
        x = item.get("label")
    return str(x if x is not None else "")


def operand_list(value) -> list:
    """A select operand -> labels: comma-separated string, or a list (a list was
    str()-ed into "['W produkcji']" and matched nothing)."""
    if isinstance(value, (list, tuple)):
        return [str(v).strip() for v in value if str(v).strip()]
    return [v.strip() for v in str(value).split(",") if v.strip()]


def select_hit(val, value) -> bool:
    """anyof over a cell: single-select dict, chip/lookup array, or a scalar."""
    vals = operand_list(value)
    if isinstance(val, dict):
        return str(val.get("value") or val.get("id") or "") in vals
    if isinstance(val, list):
        return any(elem_label(v) in vals for v in val)
    return str(val or "") in vals


def lookup_text_hit(op, val, value):
    """eq/neq/like/unlike over a value-wrapped array, SOME-element-wise like
    `_lk_text` below. None = not this case (caller goes on). Before T2067 these
    compared str(the whole list): `has_value_equal` never matched, `contains`
    also matched keys and colours."""
    if op not in ("eq", "neq", "like", "unlike") or not isinstance(val, list) or not val \
            or not all(isinstance(i, dict) and "value" in i for i in val):
        return None
    labels = [elem_label(i) for i in val]
    if op in ("eq", "neq"):
        want = operand_list(value) if isinstance(value, (list, tuple)) else [str(value)]
        hit = any(lbl in want for lbl in labels)
    else:
        hit = any(str(value).lower() in lbl.lower() for lbl in labels)
    return hit if op in ("eq", "like") else not hit


# ── Lookup: element-wise over the materialized jsonb array (T185) ─
# Element value: select lookups nest {'value': {'value': ...}}, scalar lookups
# hold it directly -> COALESCE over both shapes.
def _lk_parts(c):
    coal = "COALESCE(%s, '[]'::%s)" % (c.col, _JSB)
    return coal, "%s_array_elements(%s) elem" % (_JSB, coal), \
        "COALESCE(elem->'value'->>'value', elem->>'value')"


def _lk_wrap(c, inner, params, negate):
    coal, elems, _ = _lk_parts(c)
    ex = "EXISTS (SELECT 1 FROM %s WHERE %s)" % (elems, inner)
    return (("NOT " + ex) if negate else ex, params)


def _lk_empty(c):
    coal, _, _ = _lk_parts(c)
    if c.oper == "empty":
        return ("(%s IS NULL OR %s_array_length(%s) = 0)" % (c.col, _JSB, coal), [])
    return ("(%s IS NOT NULL AND %s_array_length(%s) > 0)" % (c.col, _JSB, coal), [])


def _lk_has_empty(c):
    _, _, v = _lk_parts(c)
    return _lk_wrap(c, "(%s IS NULL OR %s = '')" % (v, v), [], c.oper == "has_not_empty_value")


def _lk_bool(c):
    """T883: a lookup of a Checkbox is an ARRAY of true/false, so the scalar "is
    checked" has no direct meaning here -- read it element-wise like the whole
    has_* family: checked = SOME element is true, not checked = no true element
    at all, which also makes an empty/absent lookup count as unchecked exactly
    the way NULL does in the checkbox branch."""
    _, _, v = _lk_parts(c)
    return _lk_wrap(c, "%s = 'true'" % v, [], c.sval.lower() not in ("true", "1"))


def _lk_text(c):
    _, _, v = _lk_parts(c)
    if c.oper in ("eq", "neq"):
        return _lk_wrap(c, "%s = %%s" % v, [c.sval], c.oper == "neq")
    if c.oper in ("like", "unlike"):
        return _lk_wrap(c, "%s ILIKE %%s" % v, [c.like_pat()], c.oper == "unlike")
    return _lk_wrap(c, "%s ~* %%s" % v, [c.word_pat()], c.oper == "unlike_word")


def _lk_length(c):
    n = c.num(int)
    if n is None:
        return None
    _, _, v = _lk_parts(c)
    return _lk_wrap(c, "CHAR_LENGTH(COALESCE(%s, '')) < %%s" % v, [n], False)


_LK_NUM_SYM = {"value_higher": ">", "value_higher_or_equal": ">=",
               "value_lower": "<", "value_lower_or_equal": "<="}


def _lk_num(c):
    n = c.num()
    if n is None:   # T2298: blank operand = dropped; TEXT = Baserow (no row, or every row for has_not_*)
        return None if is_blank_operand(c.val) else ("TRUE" if number_text_answer(c.oper) else "FALSE", [])
    negate = c.oper.startswith("has_not_")
    base = c.oper[8:] if negate else c.oper[4:]
    inner = ("%s_typeof(elem->'value') = 'number'"
             " AND (elem->>'value')::numeric %s %%s" % (_JSB, _LK_NUM_SYM[base]))
    return _lk_wrap(c, inner, [n], negate)


LK_NUM_OPS = frozenset(("has_not_" if neg else "has_") + b
                       for b in _LK_NUM_SYM for neg in (False, True))
_PY_CMP = {">": lambda a, b: a > b, ">=": lambda a, b: a >= b,
           "<": lambda a, b: a < b, "<=": lambda a, b: a <= b}


def lookup_num_hit(op, val, value):
    """Python twin of `_lk_num` for router_stat._eval_cond (T2262). The row
    matches when SOME element is a NUMBER satisfying the comparison; the
    `has_not_` form means NO such element, so an empty or absent lookup matches
    it. Same element rule as the SQL guard `jsonb_typeof(elem->'value') =
    'number'`: a numeric-looking string, a bool or a null element is never
    compared -- Baserow stores number lookups (decimals too) as jsonb numbers.
    T2298: the operand is read by filter_ops.parse_number_operand ("1,5" = 1.5,
    "1 000" is text). A TEXT operand gets Baserow's answer (no row; every row
    for has_not_*), exactly as `_lk_num` compiles it. Returns None only for a
    BLANK operand: the SQL half drops that one, and the caller says so."""
    n = parse_number_operand(value)
    if n is None:
        return None if is_blank_operand(value) else number_text_answer(op)
    negate = op.startswith("has_not_")
    cmp = _PY_CMP[_LK_NUM_SYM[op[8:] if negate else op[4:]]]
    items = val if isinstance(val, list) else []
    hit = any(isinstance(x, (int, float, _Dec)) and not isinstance(x, bool) and cmp(float(x), n)
              for x in ((i.get("value") if isinstance(i, dict) else None) for i in items))
    return not hit if negate else hit


def _lk_date(c):
    """value = 'startISO|endISO' -- the date_sub token is resolved by the caller
    per request (the client for a live grid, `date_tokens` for a saved tree), so
    a saved relative token stays relative."""
    a, _, b = c.sval.partition("|")
    a, b = a.strip(), (b.strip() or a.strip())
    if not a:
        return None
    # T2147 (S-21): the only date arm that sent its value to `::date` unchecked.
    # Parametrised, so never an injection -- but 'startISO|endISO' is whatever a
    # saved filter holds, and a value that is not a day is a cast error on the
    # WHOLE read (500/502) for every role with that filter. Dropped like every
    # sibling operator drops it (_lk_day_cmp, _date_cmp): never a 500.
    if not (_dtok.is_day(a) and _dtok.is_day(b)):
        return None
    negate = c.oper.startswith("has_not_")
    base = c.oper[8:] if negate else c.oper[4:]
    dcol, guard = _lk_day(c)
    if base in ("date_equal", "date_within"):
        if a == b:
            return _lk_wrap(c, "%s AND %s = %%s" % (guard, dcol), [a], negate)
        return _lk_wrap(c, "%s AND %s >= %%s AND %s <= %%s" % (guard, dcol, dcol), [a, b], negate)
    sym, edge = {"date_before": ("<", a), "date_on_or_before": ("<=", b),
                 "date_after": (">", b), "date_on_or_after": (">=", a)}[base]
    return _lk_wrap(c, "%s AND %s %s %%s" % (guard, dcol, sym), [edge], negate)


_OPS_LOOKUP = {
    "empty": _lk_empty, "not_empty": _lk_empty,
    "has_empty_value": _lk_has_empty, "has_not_empty_value": _lk_has_empty,
    "boolean": _lk_bool,
    "eq": _lk_text, "neq": _lk_text, "like": _lk_text, "unlike": _lk_text,
    "like_word": _lk_text, "unlike_word": _lk_text,
    "length_lt": _lk_length,
    **{("has_not_" if neg else "has_") + base: _lk_num
       for base in _LK_NUM_SYM for neg in (False, True)},
    **{("has_not_date_" if neg else "has_date_") + base: _lk_date
       for base in ("equal", "before", "on_or_before", "after", "on_or_after", "within")
       for neg in (False, True)},
}


def _lk_day(c):
    """(day expression, ISO guard) for one array element. The first ten characters are
    compared as text: ISO days sort as days, and a text that is no calendar day
    ("2024-x") is never cast, so it cannot fail the whole read."""
    _, _, v = _lk_parts(c)
    return ("left(%s, 10) COLLATE \"C\"" % v,
            "%s ~ '^[0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])($|[^0-9])'" % v)


_LK_DAY_CMP = {"eq": "=", "neq": "=", "lt": "<", "lte": "<=", "gt": ">", "gte": ">="}


def _lk_day_cmp(c):
    """A comparison with an already-resolved day -- what toWhereString sends."""
    day = _dtok.resolve_date_value(c.sval.strip() or "today")
    if not _dtok.is_day(day):
        return None
    dcol, guard = _lk_day(c)
    return _lk_wrap(c, "%s AND %s %s %%s" % (guard, dcol, _LK_DAY_CMP[c.oper]),
                    [day], c.oper == "neq")


def _lk_day_token(c):
    """A date operator with a token -- what a saved tree and the API send."""
    negate = c.oper == "date_is_not"
    pred = _dtok.date_predicates("date_is" if negate else c.oper, c.sval.strip())
    if not pred:
        return None
    join, cmps = pred
    if not all(_dtok.is_day(d) for _, d in cmps):
        return None
    dcol, guard = _lk_day(c)
    body = (" %s " % (join or "AND")).join("%s %s %%s" % (dcol, op) for op, _ in cmps)
    return _lk_wrap(c, "%s AND (%s)" % (guard, body), [d for _, d in cmps], negate)


_OPS_LOOKUP_DATE = {
    **_OPS_LOOKUP,
    **{op: _lk_day_cmp for op in _LK_DAY_CMP},
    **{op: _lk_day_token for op in _dtok.DATE_OP_BASE},
}
