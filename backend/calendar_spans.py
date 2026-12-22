# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/calendar_spans.py
# T1811. Which DAYS does one calendar event occupy, and where does a given day
# sit inside its own run.
#
# ITS OWN MODULE FOR THE REASON THE SCREEN'S COPY IS ONE: these are pure
# functions over raw field values -- no rows, no schema, no HTML -- and that is
# what lets a test pull the REAL functions out instead of re-implementing them
# next to the assertions. frontend/src/widgets/Calendar/spans.js says the same
# thing about itself, and the two files are held to one case table,
# backend/scripts/calendar_span_cases.json.
#
# THE SECOND IMPLEMENTATION of the rule that lives on the screen in
# frontend/src/widgets/Calendar/spans.js::spanKeys
# (T1804) -- deliberately, not by oversight, and the reason is in the file it
# shares with the first: backend/scripts/calendar_span_cases.json. Short version:
# pdf_views._render_calendar already computes the month grid itself from `cursor`
# (the client sends `days` only for scales other than month, T278), so the server
# cannot be relieved of date arithmetic -- only given a second copy of it. Handing
# the row->day mapping to the client instead would make PAPER depend on what a
# browser happened to be showing, and /api/pdf is called without one.
#
# ⚠ The DST warning T1804 wrote against `daysBetween` does NOT apply here, and it
# reads as though it does. That hazard is a property of JavaScript's `Date`, which
# is an INSTANT: subtracting two of them and dividing by 86_400_000 loses a day on
# the 23-hour spring-forward. `datetime.date` has no time component at all, so
# `d + timedelta(days=1)` is exact by construction. This copy is the safer one.
#
# The two are pinned together by backend/scripts/test_calendar_span_parity.py,
# which reads the same case table the screen's test was written from -- drift
# between screen and paper then arrives RED instead of silent, which matters
# because neither side LOOKS broken when they disagree by a day.
import datetime as _dt

_MAX_SPAN_DAYS = 400


def _day_key(raw):
    """'YYYY-MM-DD' from a date or datetime value, or None when unreadable.

    Mirrors dayKey() on the screen: a datetime reduces to its day, anything that
    does not parse is None so the caller can SKIP the row rather than invent one.
    """
    if raw is None:
        return None
    s = raw if isinstance(raw, str) else str(raw)
    s = s[:10]
    try:
        _dt.date.fromisoformat(s)
    except ValueError:
        return None
    return s


def _span_keys(start_raw, end_raw, clamp_from=None, clamp_to=None):
    """Day keys this event occupies, ascending. Empty when the start is unreadable.

    Degrades exactly as the screen does, and the degradation is the point: an end
    that is empty, unreadable, or BEFORE the start yields the single start day --
    never a dropped row. A data-entry slip must not look like a deleted record.
    """
    s_k = _day_key(start_raw)
    if not s_k:
        return []
    e_k = _day_key(end_raw)
    if not e_k or e_k <= s_k:
        # The point case is NEVER clamped: it is the path every calendar in every
        # tenant takes today, and bounding it here would be a behaviour change
        # smuggled in as a guard.
        return [s_k]

    # ISO day keys compare lexicographically in the same order they compare as
    # dates, which is why these are string comparisons on both sides.
    frm = clamp_from if (clamp_from and clamp_from > s_k) else s_k
    to = clamp_to if (clamp_to and clamp_to < e_k) else e_k
    if frm > to:
        return []

    out = []
    d = _dt.date.fromisoformat(frm)
    one = _dt.timedelta(days=1)
    for _ in range(_MAX_SPAN_DAYS):
        k = d.isoformat()
        if k > to:
            break
        out.append(k)
        d += one
    return out


def _span_seg(start_raw, end_raw, key):
    """Where `key` sits inside this event's own run: (multi, first, last).

    Mirrors spanSeg() on the screen, including the part that looks like a bug and
    is not: a REVERSED pair reports as a point, because that is what _span_keys
    does with it -- the row is drawn once, on its start day, and the two halves
    must agree or a chip would claim to continue into a cell nothing painted.
    """
    s_k = _day_key(start_raw)
    e_k = _day_key(end_raw)
    if not s_k or not e_k or e_k <= s_k:
        return (False, True, True)
    return (True, key == s_k, key == e_k)


