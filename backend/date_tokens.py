# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1073: the Python half of the date-sub token vocabulary.

A date condition does not store a date. It stores a TOKEN -- `today`,
`days_ago::3`, `this_month`, `exact_date::2026-05-15` -- resolved to a concrete
inclusive [start, end] span at the moment the question is asked. The client does
that in FilterControl/utils.js (resolveDateValue / resolveDateRange /
resolveWithinRange); this module is its twin, and the two must agree or the
same rule answers differently on screen and in the PDF.

Which clock is right was the question T947 S4 parked, and it stays parked for
FORM FIELDS: there the server twin runs at submit and decides whether a value is
stripped, so a disagreement rejects a legitimate save. For a record SECTION the
server twin is only ever the PDF renderer, which runs here, on the server clock,
and is authoritative for the document by construction. `today` therefore means
the server's today, deliberately, and a document rendered a minute after midnight
in a distant timezone may fold a section the screen still showed. That is the
whole cost, and it is why sections could take the date family while form fields
could not.

TWO PARITY QUIRKS ARE REPRODUCED ON PURPOSE. They are bugs to no one until the
twins disagree about them, at which point they are the worst kind of bug -- the
kind that only shows up on four days a year.

  1. POINT tokens use JavaScript's Date.setMonth / setFullYear, which OVERFLOW:
     Aug 31 + 1 month is Oct 1, not Sep 30, because Sep 31 does not exist and JS
     rolls forward. T884 fixed this for PERIOD tokens (this_month & friends, via
     shift-from-the-1st) but deliberately left the point tokens alone, so
     `months_ago::1` still overflows on the client. _js_add_months reproduces it.
  2. A cell's day is taken by STRING SLICE, never by parsing. The stored value is
     compared as DATE(col) everywhere else in the stack, and parsing an ISO
     datetime into a local calendar shifts the day near midnight.
"""
import re
from calendar import monthrange
from datetime import date, timedelta

_EXACT_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}")


def _fmt(d):
    return d.isoformat()


def _add_d(b, n):
    return b + timedelta(days=n)


def _monday(b):
    """Monday of b's ISO week. JS reaches the same day the long way round
    (getDay() is Sunday-0, so Sunday steps back six days into the week that is
    ending); Python's weekday() is already Monday-0."""
    return b - timedelta(days=b.weekday())


def _first_of_month(b):
    return b.replace(day=1)


def _last_of_month(b):
    return b.replace(day=monthrange(b.year, b.month)[1])


def _shift_month(b, n):
    """T884 semantics: from the 1st, then shift. Never overflows."""
    f = _first_of_month(b)
    idx = (f.year * 12 + (f.month - 1)) + n
    return date(idx // 12, idx % 12 + 1, 1)


def _js_add_months(b, n):
    """JS Date.setMonth parity, overflow included -- see quirk 1 in the header."""
    target = _shift_month(b, n)
    last = monthrange(target.year, target.month)[1]
    if b.day <= last:
        return target.replace(day=b.day)
    return _shift_month(target, 1).replace(day=b.day - last)


def _js_add_years(b, n):
    """Same overflow rule one unit up: Feb 29 + 1 year is Mar 1."""
    try:
        return b.replace(year=b.year + n)
    except ValueError:                       # Feb 29 -> non-leap year
        return date(b.year + n, 3, 1)


def split_token(token):
    """'days_ago::3' -> ('days_ago', 3); a bare token -> (token, 1)."""
    tok, sep, n = str(token).partition("::")
    if not sep:
        return tok, 1
    try:
        return tok, (int(n) or 1)
    except (TypeError, ValueError):
        return tok, 1


def resolve_date_value(v, today=None):
    """A token -> ONE day (YYYY-MM-DD), or the token back when it is not one we
    know (the client returns `v` unchanged in that case, and an unknown token
    then simply never matches a real date)."""
    if not v:
        return ""
    today = today or date.today()
    v = str(v)
    if v.startswith("exact_date::"):
        return v[len("exact_date::"):]
    tok, n = split_token(v)
    if "::" in v:
        n_map = {
            "days_ago":        lambda: _add_d(today, -n),
            "days_from_now":   lambda: _add_d(today, n),
            "weeks_ago":       lambda: _add_d(today, -n * 7),
            "weeks_from_now":  lambda: _add_d(today, n * 7),
            "months_ago":      lambda: _js_add_months(today, -n),
            "months_from_now": lambda: _js_add_months(today, n),
            "years_ago":       lambda: _js_add_years(today, -n),
            "years_from_now":  lambda: _js_add_years(today, n),
        }
        return _fmt(n_map[tok]()) if tok in n_map else v
    named = {
        "today":         lambda: today,
        "yesterday":     lambda: _add_d(today, -1),
        "tomorrow":      lambda: _add_d(today, 1),
        "one_week_ago":  lambda: _add_d(today, -7),
        "last_week":     lambda: _add_d(_monday(today), -7),
        "this_week":     lambda: _monday(today),
        "next_week":     lambda: _add_d(_monday(today), 7),
        "one_month_ago": lambda: _js_add_months(today, -1),
        "last_month":    lambda: _shift_month(today, -1),
        "this_month":    lambda: _first_of_month(today),
        "next_month":    lambda: _shift_month(today, 1),
        "one_year_ago":  lambda: _js_add_years(today, -1),
        "last_year":     lambda: date(today.year - 1, 1, 1),
        "this_year":     lambda: date(today.year, 1, 1),
        "next_year":     lambda: date(today.year + 1, 1, 1),
        # legacy compat, same spellings the client still answers
        "oneWeekAgo":      lambda: _add_d(today, -7),
        "oneWeekFromNow":  lambda: _add_d(today, 7),
        "oneMonthAgo":     lambda: _js_add_months(today, -1),
        "oneMonthFromNow": lambda: _js_add_months(today, 1),
    }
    return _fmt(named[v]()) if v in named else v


def resolve_date_range(v, today=None):
    """A token -> inclusive (start, end). PERIOD tokens span their whole period
    so a boundary operator resolves against the right edge; everything else is a
    single day and start == end."""
    if not v:
        return ("", "")
    today = today or date.today()
    tok, _ = split_token(v)
    if tok == "last_week":
        s = _add_d(_monday(today), -7)
        return (_fmt(s), _fmt(_add_d(s, 6)))
    if tok == "this_week":
        s = _monday(today)
        return (_fmt(s), _fmt(_add_d(s, 6)))
    if tok == "next_week":
        s = _add_d(_monday(today), 7)
        return (_fmt(s), _fmt(_add_d(s, 6)))
    if tok == "last_month":
        b = _shift_month(today, -1)
        return (_fmt(b), _fmt(_last_of_month(b)))
    if tok == "this_month":
        return (_fmt(_first_of_month(today)), _fmt(_last_of_month(today)))
    if tok == "next_month":
        b = _shift_month(today, 1)
        return (_fmt(b), _fmt(_last_of_month(b)))
    if tok == "last_year":
        return ("%d-01-01" % (today.year - 1), "%d-12-31" % (today.year - 1))
    if tok == "this_year":
        return ("%d-01-01" % today.year, "%d-12-31" % today.year)
    if tok == "next_year":
        return ("%d-01-01" % (today.year + 1), "%d-12-31" % (today.year + 1))
    p = resolve_date_value(v, today)
    return (p, p)


def resolve_within_range(v, today=None):
    """The span 'is within' asks for. DURATION tokens reach to/from today (the
    Airtable "past / next N ..." reading); period and single-day tokens fall
    through to resolve_date_range, which is the ONE place a period's edges are
    computed."""
    if not v:
        return ("", "")
    today = today or date.today()
    tok, n = split_token(v)
    today_str = _fmt(today)
    ago = {
        "days_ago":      lambda: _add_d(today, -n),
        "weeks_ago":     lambda: _add_d(today, -n * 7),
        "months_ago":    lambda: _js_add_months(today, -n),
        "years_ago":     lambda: _js_add_years(today, -n),
        "one_week_ago":  lambda: _add_d(today, -7),
        "one_month_ago": lambda: _js_add_months(today, -1),
        "one_year_ago":  lambda: _js_add_years(today, -1),
    }
    if tok in ago:
        return (_fmt(ago[tok]()), today_str)
    fwd = {
        "days_from_now":   lambda: _add_d(today, n),
        "weeks_from_now":  lambda: _add_d(today, n * 7),
        "months_from_now": lambda: _js_add_months(today, n),
        "years_from_now":  lambda: _js_add_years(today, n),
    }
    if tok in fwd:
        return (today_str, _fmt(fwd[tok]()))
    return resolve_date_range(v, today)


_ISO_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def is_day(v):
    """True when `v` is a REAL calendar day written YYYY-MM-DD.

    The one guard every date operator runs before a value reaches a `::date`
    cast or `DATE(col) <op> %s`. T2147 (audit 2026-11-04, S-21): the four
    copies of this check tested the SHAPE only, so '2024-99-99' passed and
    PostgreSQL then refused the cast -- an error on the whole read, for every
    role carrying such a saved filter, not a filter that matches nothing.
    Shape AND calendar, in one place."""
    s = str(v)
    if not _ISO_DAY_RE.match(s):
        return False
    try:
        date.fromisoformat(s)
    except ValueError:
        return False
    return True


def cell_day(v):
    """A cell value -> its YYYY-MM-DD day, by string slice (quirk 2). '' when the
    cell holds nothing datelike; every comparison against '' is false, negations
    included, which is what SQL NULL does."""
    if v is None or v == "":
        return ""
    if isinstance(v, (list, tuple)):
        v = v[0] if v else ""
    if isinstance(v, dict):
        v = v.get("value") or v.get("date") or ""
    s = str(v).strip()
    return s[:10] if _EXACT_DATE_RE.match(s) else ""


def date_hit(day, base, a, b):
    """One day-vs-span comparison, mirroring the SQL each operator compiles to.
    YYYY-MM-DD compares lexicographically = chronologically."""
    if not day:
        return False
    if base in ("equal", "within"):
        return day == a if a == b else (a <= day <= b)
    if base == "before":
        return day < a
    if base == "on_or_before":
        return day <= b
    if base == "after":
        return day > b
    if base == "on_or_after":
        return day >= a
    return False


# operator -> the comparison base above, and whether it reads a WITHIN span.
DATE_OP_BASE = {
    "date_is": "equal",
    "date_is_not": "equal",
    "date_is_within": "within",
    "date_is_before": "before",
    "date_is_on_or_before": "on_or_before",
    "date_is_after": "after",
    "date_is_on_or_after": "on_or_after",
}


# ── The token VOCABULARY, as data (T1173) ────────────────────────
# Until T1173 there were FIVE date-token resolvers in the backend and each
# carried its own copy of these names -- so `months_ago::2` resolved in one
# place, silently became TODAY in another (router_stat, audit K-1) and was not
# understood at all in a third (filters_sql knew the literal 'today' and nothing
# else, which meant a saved link filter with any other token compiled to
# `DATE(col) < 'this_month'` and raised a 500).
#
# The resolvers above cannot ALL be replaced by one function, and that is not a
# gap: `conditional_rollup` compiles to a Baserow FORMULA that Baserow
# re-evaluates later, on its own clock -- resolving a token to a concrete day at
# compile time would freeze the rollup to the day it was saved. What it can
# share is the vocabulary itself, so the names live in exactly one file even
# where the arithmetic cannot.
#
# unit direction is -1 into the past, +1 into the future.
N_TOKEN_UNITS = {
    "days_ago":        ("days",   -1), "days_from_now":   ("days",   1),
    "weeks_ago":       ("weeks",  -1), "weeks_from_now":  ("weeks",  1),
    "months_ago":      ("months", -1), "months_from_now": ("months", 1),
    "years_ago":       ("years",  -1), "years_from_now":  ("years",  1),
}

# Named single-day offsets from today (interval spec, direction).
NAMED_OFFSETS = {
    "yesterday":     ("1 day",  -1), "tomorrow":     ("1 day",  1),
    "one_week_ago":  ("7 days", -1), "one_month_ago": ("1 month", -1),
    "one_year_ago":  ("1 year", -1),
}

# Tokens that name a SPAN, not a day. A boundary operator resolves against the
# right edge of these, which is why `resolve_date_range` exists at all.
PERIOD_TOKENS = frozenset({
    "last_week", "this_week", "next_week",
    "last_month", "this_month", "next_month",
    "last_year", "this_year", "next_year",
})


# ── Baserow's own value format ───────────────────────────────────
# `database_viewfilter.value` for a date filter is NOT a bare token: Baserow
# stores `<timezone>?<argument>?<token>` (e.g. `Europe/Brussels??this_month`,
# `Europe/Brussels?30?nr_days_ago`, `?2022-01-01?exact_date`). The link-picker
# view limit reads that table verbatim, so before T1173 it fed the whole string
# into `DATE(col) = %s` -- measured live: a 500 on every date-filtered view.
# Older rows carry a two-part or one-part value from before Baserow moved the
# token to the end; both shapes appear in this database today.
_NATIVE_TOKEN_ALIASES = {
    "nr_days_ago":        "days_ago",
    "nr_days_from_now":   "days_from_now",
    "nr_weeks_ago":       "weeks_ago",
    "nr_weeks_from_now":  "weeks_from_now",
    "nr_months_ago":      "months_ago",
    "nr_months_from_now": "months_from_now",
    "nr_years_ago":       "years_ago",
    "nr_years_from_now":  "years_from_now",
}

# Tokens that take the `<argument>` half as their operand, named in OUR
# vocabulary (the alias above is applied first).
_ARG_TOKENS = frozenset(N_TOKEN_UNITS) | {"exact_date"}

# Every token name the resolvers above answer to. A `<timezone>?<arg>` row with
# no third field leaves a bare number where the token should be, and a bare
# number is not a token -- without this check `Europe/Brussels?30` resolved to
# the literal string "30" and compiled into `DATE(col) < '30'`, i.e. the same
# 500 the parser was written to stop.
KNOWN_TOKENS = (frozenset(N_TOKEN_UNITS) | frozenset(NAMED_OFFSETS) | PERIOD_TOKENS
                | {"today", "exact_date", "oneWeekAgo", "oneWeekFromNow",
                   "oneMonthAgo", "oneMonthFromNow"})


def parse_native_view_value(value, filter_type=""):
    """A Baserow `database_viewfilter.value` -> the token vocabulary above.

    Returns '' when the value names no token; the caller then treats the
    condition as having no usable operand, exactly as it would for an empty
    FilterControl value.

    `filter_type` matters only for the two LEGACY Baserow types whose token is
    implied by the type rather than written in the value: `date_after_today`
    (no operand at all) and `date_within_days` (the operand is a bare number in
    the value's second field, with no token beside it).
    """
    s = "" if value is None else str(value)
    parts = s.split("?")
    tok = parts[2].strip() if len(parts) >= 3 else ""
    arg = parts[1].strip() if len(parts) >= 2 else ""

    if filter_type == "date_after_today":
        return "today"
    if filter_type == "date_within_days":
        # "within the next N days" -- the span reaches FROM today, which is what
        # `resolve_within_range` gives a *_from_now token.
        return ("days_from_now::" + arg) if arg.lstrip("-").isdigit() else "today"
    if filter_type == "date_equals_year":
        return "this_year"

    if not tok:
        # Two-part legacy rows put the token where the argument goes
        # (`Europe/Brussels?this_month`); a one-part row is a bare timezone and
        # names nothing.
        tok, arg = (arg, "")
        if not tok or "/" in tok:
            return ""

    tok = _NATIVE_TOKEN_ALIASES.get(tok, tok)
    if tok not in KNOWN_TOKENS:
        return ""
    if tok in _ARG_TOKENS and arg:
        return tok + "::" + arg
    return tok


# ── One date operator + one token -> the comparisons to make ─────
def date_predicates(operator, token, today=None):
    """(join, [(comparison, day), ...]) for one date condition, or None when the
    operator is not one of the seven date operators.

    This is the SERVER twin of FilterControl's `_condToFilter` date arm, and the
    reason it exists as data rather than as SQL: a PERIOD token spans several
    days, so `date_is this_month` is not one comparison but two joined by AND,
    and `date_is_not this_month` is two joined by OR. Compiling that inside the
    SQL builder is what made it easy to forget -- `filters_sql` aliased
    `date_is` to `eq` and compared against the FIRST day of the period, which is
    right on the 1st of the month and wrong on the other thirty.

    `comparison` is one of '=', '!=', '<', '<=', '>', '>=' so a caller can emit
    SQL, and `day` is always YYYY-MM-DD.
    """
    if operator not in DATE_OP_BASE:
        return None
    lo, hi = (resolve_within_range(token or "today") if operator == "date_is_within"
              else resolve_date_range(token or "today"))
    if not lo or not hi:
        return None
    if operator == "date_is_before":       return (None, [("<",  lo)])
    if operator == "date_is_on_or_after":  return (None, [(">=", lo)])
    if operator == "date_is_after":        return (None, [(">",  hi)])
    if operator == "date_is_on_or_before": return (None, [("<=", hi)])
    if operator == "date_is_not":
        if lo == hi:
            return (None, [("!=", lo)])
        return ("OR", [("<", lo), (">", hi)])
    # date_is and date_is_within: the day falls inside the span
    if lo == hi:
        return (None, [("=", lo)])
    return ("AND", [(">=", lo), ("<=", hi)])
