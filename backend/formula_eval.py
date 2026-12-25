# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/formula_eval.py
"""T10 S3 - safe single-row preview evaluator for a SUBSET of Baserow formulas.

Used ONLY to show "what would this formula compute on this row" in the field
editor. It never reads the database and NEVER uses eval()/exec()/compile or
Python's ast on the formula text - it has its own tiny tokenizer + recursive-
descent parser and walks a small, whitelisted node tree. Anything it does not
understand raises FormulaUnsupported so the UI can say "preview unavailable"
instead of showing a wrong value. Baserow stays the real engine; this only
approximates the common cases (text, numbers, if/logic, dates, basic
link/lookup aggregation).

Public entry point: eval_formula(formula, row) -> (display:str|None, error:str|None, unsupported:bool)
`row` maps a field TITLE -> a python-native value (str / float / bool / None /
list[str] for multi-select & links / ISO date string).
"""

from __future__ import annotations
import re
import datetime as _dt
import math
from decimal import ROUND_HALF_UP, Decimal
from .observability.swallow import swallow


class FormulaError(Exception):
    """Formula could not be evaluated for preview (parse error, bad types, ...)."""


class FormulaUnsupported(FormulaError):
    """Formula uses a function/feature the preview evaluator does not implement."""


_MAX_LEN = 5000
_MAX_DEPTH = 60

# T1340: ceiling on any STRING VALUE the evaluator produces -- distinct from
# _MAX_LEN, which bounds the formula TEXT. Without it concatenation is a
# multiplier: a 2000-char formula holds ~180 `field('x')+` terms, so one 1 KB
# input becomes 0.18 MB, that result feeds the next formula as an input, and
# three links of the chain are gigabytes (K-2, audit 2026-09-02). A formula
# result is a CELL VALUE; 10 000 characters is far past anything a preview or a
# calculator legitimately shows. Public: router_calc caps its string inputs to
# the same number, so an input can never exceed what a result may be.
# NOTE: ten thousand, not ten billion. The first cut of this fix carried
# 10_000_000_000 here while its own comment said "10 000 characters" -- a cap
# a million times past the thing it caps stops nothing, and no gate can see the
# difference between two integer literals. [T1340]
MAX_VALUE_LEN = 10_000


def _cap_text(s):
    """The one place a produced string is measured. Raises FormulaError (which
    both entry points turn into a per-formula error message) instead of letting
    the value grow."""
    if len(s) > MAX_VALUE_LEN:
        raise FormulaError("Text value too long (over %d characters)" % MAX_VALUE_LEN)
    return s

# ── tokenizer ───────────────────────────────────────────────────────────────
_TOKEN_RE = re.compile(
    r"\s+"
    r"|(?P<NUMBER>\d+\.\d+|\d+)"
    r"|(?P<STRING>'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\")"
    r"|(?P<IDENT>[A-Za-z_][A-Za-z0-9_]*)"
    r"|(?P<OP><=|>=|<>|!=|[-+*/=<>(),])"
)


def _unescape(s: str) -> str:
    return re.sub(r"\\(.)", r"\1", s[1:-1])


def _tokenize(src: str):
    toks = []
    i, n = 0, len(src)
    while i < n:
        m = _TOKEN_RE.match(src, i)
        if not m or m.end() == i:
            raise FormulaError("Unexpected character: " + src[i])
        i = m.end()
        kind = m.lastgroup
        if kind is None:
            continue  # whitespace
        val = m.group()
        if kind == "NUMBER":
            toks.append(("num", float(val)))
        elif kind == "STRING":
            toks.append(("str", _unescape(val)))
        elif kind == "IDENT":
            toks.append(("ident", val))
        else:
            toks.append(("op", val))
    toks.append(("end", None))
    return toks


# ── parser (recursive descent) ──────────────────────────────────────────────
class _Parser:
    def __init__(self, toks):
        self.toks = toks
        self.pos = 0

    def _peek(self):
        return self.toks[self.pos]

    def _next(self):
        t = self.toks[self.pos]
        self.pos += 1
        return t

    def _expect_op(self, op):
        t = self._next()
        if t[0] != "op" or t[1] != op:
            raise FormulaError("Expected '" + op + "'")

    def parse(self):
        node = self._comparison(0)
        if self._peek()[0] != "end":
            raise FormulaError("Unexpected trailing input")
        return node

    def _comparison(self, depth):
        if depth > _MAX_DEPTH:
            raise FormulaError("Formula too deeply nested")
        left = self._additive(depth)
        t = self._peek()
        if t[0] == "op" and t[1] in ("=", "<>", "!=", "<", ">", "<=", ">="):
            self._next()
            right = self._additive(depth)
            return ("cmp", t[1], left, right)
        return left

    def _additive(self, depth):
        node = self._multiplicative(depth)
        while True:
            t = self._peek()
            if t[0] == "op" and t[1] in ("+", "-"):
                self._next()
                node = ("bin", t[1], node, self._multiplicative(depth))
            else:
                return node

    def _multiplicative(self, depth):
        node = self._unary(depth)
        while True:
            t = self._peek()
            if t[0] == "op" and t[1] in ("*", "/"):
                self._next()
                node = ("bin", t[1], node, self._unary(depth))
            else:
                return node

    def _unary(self, depth):
        t = self._peek()
        if t[0] == "op" and t[1] == "-":
            self._next()
            return ("neg", self._unary(depth))
        return self._primary(depth)

    def _primary(self, depth):
        t = self._next()
        if t[0] == "num":
            return ("num", t[1])
        if t[0] == "str":
            return ("str", t[1])
        if t[0] == "op" and t[1] == "(":
            node = self._comparison(depth + 1)
            self._expect_op(")")
            return node
        if t[0] == "ident":
            name = t[1]
            nt = self._peek()
            if nt[0] == "op" and nt[1] == "(":
                self._next()  # consume '('
                args = []
                if not (self._peek()[0] == "op" and self._peek()[1] == ")"):
                    args.append(self._comparison(depth + 1))
                    while self._peek()[0] == "op" and self._peek()[1] == ",":
                        self._next()
                        args.append(self._comparison(depth + 1))
                self._expect_op(")")
                return ("call", name.lower(), args)
            low = name.lower()
            if low in ("true", "false"):
                return ("bool", low == "true")
            if low == "blank":
                return ("null",)
            raise FormulaError("Unexpected name: " + name)
        raise FormulaError("Unexpected token")


# ── value coercion ──────────────────────────────────────────────────────────
def _numstr(v: float) -> str:
    v = float(v)
    if not v.is_integer():
        # T2494: 48.5 * 1.2 is 58.199999999999996 in binary; 15 digits are all a float keeps, and they say 58.2
        v = float(f"{v:.15g}")
    return str(int(v)) if v.is_integer() else str(v)


def _is_blank(v):
    return v is None or (isinstance(v, str) and v == "") or (isinstance(v, (list, tuple)) and len(v) == 0)


def _to_text(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        return _numstr(v)
    if isinstance(v, int):
        return str(v)
    if isinstance(v, (list, tuple)):
        return _cap_text(", ".join(_to_text(x) for x in v))
    if isinstance(v, (_dt.date, _dt.datetime)):
        return v.isoformat()
    return _cap_text(str(v))


def _to_num(v):
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, (int, float)):
        # T1427: an int has no size limit and a float does. Pydantic lets a JSON
        # integer of ~4300 digits through to here, so float(v) raising is CLIENT
        # INPUT, not a gap in the evaluator -- and until this arm existed it fell
        # into the defensive `except Exception` at the bottom of eval_formula,
        # which files a swallow() report. That made a tracker issue per request,
        # steered by whoever typed the number. A non-finite value is refused for
        # the same reason: 'inf' is not an answer to show in a calculator.
        try:
            n = float(v)
        except OverflowError:
            raise FormulaError("Number too large")
        if n != n or n in (float("inf"), float("-inf")):
            raise FormulaError("Number too large")
        return n
    if v is None or v == "":
        return 0.0
    if isinstance(v, str):
        try:
            n = float(v.strip())
        except ValueError:
            raise FormulaError("Not a number: " + v[:50])
        if not math.isfinite(n):      # T2409: "inf", "nan", "1e999" parse as floats too
            raise FormulaError("Number too large")
        return n
    raise FormulaError("Not a number")


def _to_int(v):
    """An integer argument (a length, a digit count): a huge or non-finite one is a
    FormulaError with a sentence, never an OverflowError that reaches the tracker. T2409"""
    n = _to_num(v)
    if abs(n) > 1e9:
        raise FormulaError("Number too large")
    return int(n)


def _to_bool(v):
    if isinstance(v, bool):
        return v
    if v is None:
        return False
    if isinstance(v, (int, float)):
        return v != 0
    if isinstance(v, str):
        return v.strip().lower() not in ("", "false", "0")
    if isinstance(v, (list, tuple)):
        return len(v) > 0
    return bool(v)


def _naive_utc(d):
    """One shape for every date: Baserow sends aware ISO strings (Z), today()/now() are
    naive, and aware minus naive is a TypeError. T2409"""
    if d.tzinfo is not None:
        d = d.astimezone(_dt.timezone.utc).replace(tzinfo=None)
    return d


def _to_date(v):
    if isinstance(v, _dt.datetime):
        return _naive_utc(v)
    if isinstance(v, _dt.date):
        return _dt.datetime(v.year, v.month, v.day)
    if isinstance(v, str) and v.strip():
        s = v.strip().replace("Z", "+00:00")
        try:
            return _naive_utc(_dt.datetime.fromisoformat(s))
        except ValueError:
            try:
                return _dt.datetime.fromisoformat(s[:10])
            except ValueError:
                raise FormulaError("Not a date: " + v)
    raise FormulaError("Not a date")


_FMT_MAP = [("YYYY", "%Y"), ("YY", "%y"), ("MMMM", "%B"), ("MMM", "%b"),
            ("MM", "%m"), ("DD", "%d"), ("HH", "%H"), ("mm", "%M"), ("ss", "%S")]


def _fmt_date(d, fmt):
    if len(fmt) > 200:
        raise FormulaError("Date format too long")
    out = fmt
    for tok, strf in _FMT_MAP:
        out = out.replace(tok, strf)
    return d.strftime(out)


def _arity(name, args, n):
    if len(args) != n:
        raise FormulaError(name + "() expects " + str(n) + " argument(s)")


# ── eager function registry (args already evaluated) ────────────────────────
def _f_concat(a): return _cap_text("".join(_to_text(x) for x in a))
def _f_not(a): _arity("not", a, 1); return not _to_bool(a[0])
def _f_length(a): _arity("length", a, 1); return float(len(_to_text(a[0])))
def _f_lower(a): _arity("lower", a, 1); return _to_text(a[0]).lower()
def _f_upper(a): _arity("upper", a, 1); return _to_text(a[0]).upper()
def _f_trim(a): _arity("trim", a, 1); return _to_text(a[0]).strip()
def _f_left(a): _arity("left", a, 2); return _to_text(a[0])[:max(0, _to_int(a[1]))]
def _f_right(a):
    _arity("right", a, 2)
    n = _to_int(a[1]); s = _to_text(a[0])
    return s[-n:] if n > 0 else ""
def _f_contains(a): _arity("contains", a, 2); return _to_text(a[1]) in _to_text(a[0])
def _f_search(a): _arity("search", a, 2); return float(_to_text(a[0]).find(_to_text(a[1])) + 1)
def _f_isblank(a): _arity("isblank", a, 1); return _is_blank(a[0])
def _f_when_empty(a): _arity("when_empty", a, 2); return a[1] if _is_blank(a[0]) else a[0]
def _f_tonumber(a): _arity("tonumber", a, 1); return _to_num(a[0])
def _f_totext(a): _arity("totext", a, 1); return _to_text(a[0])
def round_half_up(value, digits=0):
    """A half goes away from zero, as Postgres rounds a numeric (T2593): 382.50 * 0.19 is 72.68
    in the installed app, and Python's round() of the float 72.67499999999999 says 72.67. The
    fifteen digits a float is good for are taken first, so its dust does not decide."""
    v = float(value)
    if not math.isfinite(v) or abs(v) >= 1e15:
        return v
    return float(Decimal(f'{v:.15g}').quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP))


def _f_round(a):
    n = _to_int(a[1]) if len(a) > 1 else 0
    return round_half_up(_to_num(a[0]), max(-12, min(12, n)))
def _f_abs(a): _arity("abs", a, 1); return abs(_to_num(a[0]))
def _f_greatest(a): return max(_to_num(x) for x in a)
def _f_least(a): return min(_to_num(x) for x in a)
def _f_today(a): return _dt.datetime.now()
def _f_now(a): return _dt.datetime.now()
def _f_year(a): _arity("year", a, 1); return float(_to_date(a[0]).year)
def _f_month(a): _arity("month", a, 1); return float(_to_date(a[0]).month)
def _f_day(a): _arity("day", a, 1); return float(_to_date(a[0]).day)
def _f_date_diff(a):
    _arity("date_diff", a, 3)
    unit = _to_text(a[0]).lower(); d1 = _to_date(a[1]); d2 = _to_date(a[2])
    delta = d2 - d1
    if unit in ("day", "days", "dd", "d"): return float(delta.days)
    if unit in ("hour", "hours", "hh", "h"): return float(int(delta.total_seconds() // 3600))
    if unit in ("minute", "minutes", "mi"): return float(int(delta.total_seconds() // 60))
    if unit in ("second", "seconds", "ss", "s"): return float(int(delta.total_seconds()))
    if unit in ("week", "weeks", "w"): return float(delta.days // 7)
    if unit in ("month", "months", "m"): return float((d2.year - d1.year) * 12 + (d2.month - d1.month))
    if unit in ("year", "years", "y", "yyyy"): return float(d2.year - d1.year)
    raise FormulaError("Unknown date_diff unit: " + unit)
def _f_datetime_format(a):
    _arity("datetime_format", a, 2)
    try:
        return _cap_text(_fmt_date(_to_date(a[0]), _to_text(a[1])))
    except (ValueError, OverflowError) as e:
        raise FormulaError("Bad date format: " + str(e)[:60])
def _f_todate(a): return _to_date(a[0])
def _f_join(a):
    arr = a[0]; sep = _to_text(a[1]) if len(a) > 1 else ""
    if isinstance(arr, (list, tuple)): return _cap_text(sep.join(_to_text(x) for x in arr))
    return _to_text(arr)
def _f_count(a):
    arr = a[0]
    if isinstance(arr, (list, tuple)): return float(len(arr))
    return 0.0 if _is_blank(arr) else 1.0
def _f_sum(a):
    arr = a[0]
    if isinstance(arr, (list, tuple)): return float(sum(_to_num(x) for x in arr))
    return _to_num(arr)
def _f_avg(a):
    arr = a[0]
    if isinstance(arr, (list, tuple)) and arr: return float(sum(_to_num(x) for x in arr) / len(arr))
    return 0.0
def _f_any(a):
    arr = a[0]
    return any(_to_bool(x) for x in arr) if isinstance(arr, (list, tuple)) else _to_bool(arr)
def _f_every(a):
    arr = a[0]
    return all(_to_bool(x) for x in arr) if isinstance(arr, (list, tuple)) else _to_bool(arr)


_FUNCS = {
    "concat": _f_concat, "not": _f_not, "length": _f_length, "lower": _f_lower,
    "upper": _f_upper, "trim": _f_trim, "left": _f_left, "right": _f_right,
    "contains": _f_contains, "search": _f_search, "isblank": _f_isblank,
    "when_empty": _f_when_empty, "tonumber": _f_tonumber, "totext": _f_totext,
    "round": _f_round, "abs": _f_abs, "greatest": _f_greatest, "least": _f_least,
    "today": _f_today, "now": _f_now, "year": _f_year, "month": _f_month,
    "day": _f_day, "date_diff": _f_date_diff, "datetime_format": _f_datetime_format,
    "todate": _f_todate, "join": _f_join, "count": _f_count, "sum": _f_sum,
    "avg": _f_avg, "any": _f_any, "every": _f_every,
}

# T2207: (min, max) arguments for the functions above that do NOT check their own
# arity (max None = any number). Without it `sum()` reached a[0] and raised
# IndexError -- GlitchTip EDABLO-BACKEND-6L on trial1: the editor inserts
# `sum()` with the caret inside and the live preview evaluates it before the
# user has typed the argument. A wrong count is a user's half-typed formula,
# so it is a FormulaError with a sentence, not a tracker issue.
_ARGS = {
    "round": (1, 2), "greatest": (1, None), "least": (1, None),
    "today": (0, 0), "now": (0, 0), "todate": (1, 2), "join": (1, 2),
    "count": (1, 1), "sum": (1, 1), "avg": (1, 1), "any": (1, 1), "every": (1, 1),
}


def _check_args(name, args):
    lo, hi = _ARGS.get(name, (0, None))
    if len(args) < lo or (hi is not None and len(args) > hi):
        want = str(lo) if lo == hi else (str(lo) + "+" if hi is None else str(lo) + "-" + str(hi))
        raise FormulaError(name + "() expects " + want + " argument(s)")


# ── operators ───────────────────────────────────────────────────────────────
def _binop(op, a, b):
    if op == "+":
        if isinstance(a, str) or isinstance(b, str):
            # T1340: each side is already capped, the SUM is not -- cap the join.
            return _cap_text(_to_text(a) + _to_text(b))
        return _to_num(a) + _to_num(b)
    if op == "-": return _to_num(a) - _to_num(b)
    if op == "*": return _to_num(a) * _to_num(b)
    if op == "/":
        d = _to_num(b)
        if d == 0:
            raise FormulaError("Division by zero")
        return _to_num(a) / d
    raise FormulaError("Bad operator " + op)


def _compare(op, a, b):
    try:
        _to_num(a); _to_num(b)
        numeric = True
    except FormulaError:
        numeric = False
    if op in ("=", "<>", "!="):
        eq = (_to_num(a) == _to_num(b)) if numeric else (_to_text(a) == _to_text(b))
        return eq if op == "=" else (not eq)
    x, y = (_to_num(a), _to_num(b)) if numeric else (_to_text(a), _to_text(b))
    if op == "<": return x < y
    if op == ">": return x > y
    if op == "<=": return x <= y
    if op == ">=": return x >= y
    raise FormulaError("Bad comparison " + op)


# ── evaluator ───────────────────────────────────────────────────────────────
def _eval(node, row, depth=0):
    if depth > _MAX_DEPTH:
        raise FormulaError("Formula too deeply nested")
    kind = node[0]
    if kind == "num" or kind == "str" or kind == "bool":
        return node[1]
    if kind == "null":
        return None
    if kind == "neg":
        return -_to_num(_eval(node[1], row, depth + 1))
    if kind == "bin":
        return _binop(node[1], _eval(node[2], row, depth + 1), _eval(node[3], row, depth + 1))
    if kind == "cmp":
        return _compare(node[1], _eval(node[2], row, depth + 1), _eval(node[3], row, depth + 1))
    if kind == "call":
        return _eval_call(node[1], node[2], row, depth)
    raise FormulaError("Bad node")


def _eval_call(name, argnodes, row, depth):
    if name == "field":
        if len(argnodes) != 1:
            raise FormulaError("field() expects 1 argument")
        key = _eval(argnodes[0], row, depth + 1)
        if not isinstance(key, str):
            raise FormulaError("field() needs a field name in quotes")
        if key not in row:
            raise FormulaError("Unknown field: " + key)
        return row[key]
    if name == "if":
        if len(argnodes) != 3:
            raise FormulaError("if() expects 3 arguments")
        cond = _to_bool(_eval(argnodes[0], row, depth + 1))
        return _eval(argnodes[1] if cond else argnodes[2], row, depth + 1)
    if name == "and":
        return all(_to_bool(_eval(a, row, depth + 1)) for a in argnodes)
    if name == "or":
        return any(_to_bool(_eval(a, row, depth + 1)) for a in argnodes)
    args = [_eval(a, row, depth + 1) for a in argnodes]
    fn = _FUNCS.get(name)
    if fn is None:
        raise FormulaUnsupported(name + "() isn't supported in preview yet")
    _check_args(name, args)
    return fn(args)


def _display(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        # T1427: the same refusal _to_num makes on the way IN. Guarding only the
        # input left half the hole open, measured on beta: a=1e308 is a finite
        # input that passes, and `field('a') * 2` overflows during the
        # multiplication, so the widget showed a result of "inf". A calculator
        # that answers "inf" has not calculated anything.
        if v != v or v in (float("inf"), float("-inf")):
            raise FormulaError("Number too large")
        return _numstr(v)
    if isinstance(v, int):
        return str(v)
    if isinstance(v, (list, tuple)):
        return _cap_text(", ".join(_to_text(x) for x in v))
    if isinstance(v, _dt.datetime):
        return v.isoformat(sep=" ")
    if isinstance(v, _dt.date):
        return v.isoformat()
    return _cap_text(str(v))


def eval_formula(formula, row):
    """Evaluate `formula` against one row (title -> python value).
    Returns (display:str|None, error:str|None, unsupported:bool)."""
    if formula is None or not str(formula).strip():
        return ("", None, False)
    if len(formula) > _MAX_LEN:
        return (None, "Formula too long to preview", False)
    try:
        ast = _Parser(_tokenize(formula)).parse()
        return (_display(_eval(ast, row or {})), None, False)
    except FormulaUnsupported as e:
        return (None, str(e), True)
    except FormulaError as e:
        return (None, str(e), False)
    except RecursionError:
        return (None, "Formula too complex to preview", False)
    except Exception:  # defensive — a preview must never 500
        # T1300: every failure the evaluator ANTICIPATES has its own class above;
        # reaching this arm means a gap in the evaluator, which is worth a line
        # in the tracker even though the user sees the message either way.
        swallow("formula_eval.eval_formula")
        return (None, "Could not evaluate this formula", False)
