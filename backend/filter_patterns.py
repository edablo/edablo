# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/filter_patterns.py -- the operand of a text filter, as the PATTERN its
SQL operator takes. Out of filters_sql because that file sits at its size cap
(T1565, T1999 moved code out for the same reason); pure functions, no imports
from the compiler.

T2147 (audit 2026-11-04, attachment E K-3). A filter value is something to FIND,
never a pattern -- and two of the three builders let the user steer one:

  contains       `%` + value + `%` with the value unescaped. `_` and `%` were
                 wildcards in SQL and literal characters in the Python twin of the
                 operator (router_stat: `value in cell`), so a stat tile and the
                 grid beside it could disagree on the same filter.
  contains word  goes to `~*`, a REGULAR EXPRESSION, but carried ILIKE's escaping
                 (% and _), which a regexp does not read. `a(` or `[` in the
                 filter was "parentheses () not balanced" -- an error on the whole
                 read, for every role carrying that filter.
"""
import re

_REGEX_META = re.compile(r"([\\.^$*+?()\[\]{}|])")


def like_literal(value):
    """`value` with ILIKE's own characters escaped (backslash first)."""
    return str(value).replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")


ilike_escape = like_literal     # T2443: the name to look for outside the filter compiler
SEARCH_MAX = 200


def search_text(q, max_len=SEARCH_MAX):
    """T2443: what a person typed into a search box, ready for `contains()`. Longer
    text is CUT, not refused: a pasted paragraph still finds the row that starts
    with it, and no query carries a pattern of unlimited size."""
    return str(q or "").replace("\x00", "").strip()[:max_len]


def contains(value):
    return "%" + like_literal(value) + "%"


def prefix(value):
    return like_literal(value) + "%"


def word(value):
    """A whole-word match for `~*`: every POSIX metacharacter escaped."""
    return r"\m" + _REGEX_META.sub(r"\\\1", str(value)) + r"\M"


# T2718: the day of an ISO date or time kept as text, for substring(). No cast: one cell
# that is no date must not stop the whole read.
ISO_DAY = r"^\s*[0-9]{4}-(?:0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])(?:[ T].*)?$"
