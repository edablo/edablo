# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pdf_limits.py -- T2493 (Gemini re-audit, R2-67/68/71/75): what one printed
# document may hold, and how a number out of a browser is read.
#
# A print state is JSON the browser wrote. A painter that loops over it, or does
# arithmetic on it, needs two things: a ceiling, and a number that is a number. Both
# live here so a painter names its limit instead of growing a private copy.
#
# THE RULE (the maintainer): a print never drops anything silently. cut() hands back the
# sentence that belongs under what it shortened; doc_note() is for the one kind of cut
# that has no single place on the sheet (pictures).
#
# The numbers were chosen against the real configurations and data of every tenant
# (measured 2026-12-21): colour rules per channel 3, options per select field 49, tree
# levels 4; tables have 248 / 155 / 69 / 67 fields at most, and 200 printed columns is
# the ceiling the Excel export already has.
import contextvars as _cv
import functools
import math

from .observability.swallow import swallowed
from .pdf_common import _placeholder, widget_id_of

MAX_COLOR_RULES = 30        # per channel; EACH is a query over the table
MAX_TABLE_COLUMNS = 200     # the export's own ceiling (_MAX_EXPORT_COLUMNS)
MAX_TABLE_CELLS = 400_000   # rows x columns of one table
MAX_CARDS = 2000            # cards of one view, every group / lane together
MAX_KANBAN_COLUMNS = 200
MAX_TREE_DEPTH = 12
MAX_LANES = 500             # scheduler lanes, matrix rows, timeline groups
MAX_MATRIX_COLUMNS = 200
MAX_BLOCKS = 5000           # scheduler blocks, matrix cards, timeline bars
MAX_LINES = 500             # rows of an instrument's list (scans, alerts, timer entries)
MAX_CHIPS = 300             # chips of one group on the production tree
MAX_STOPS = 200             # stops of a route on paper
MAX_CAL_DAYS = 366
MAX_TIMELINE_DAYS = 3660
MAX_AXIS = 400
MAX_EDGES = 2000
MAX_CHART_PX = 2000
MAX_HTML_CHARS = 60_000_000 # a whole document, pictures included, before it goes to Chromium


def safe_float(v, default=0.0, lo=None, hi=None):
    """`v` as a FINITE float inside [lo, hi], or `default`. NaN and infinity are the two
    floats Python happily carries into '%d' and int(), where they raise."""
    if isinstance(v, bool):
        return default
    try:
        f = float(v)
    except (TypeError, ValueError, OverflowError):
        return default
    if not math.isfinite(f):
        return default
    if lo is not None and f < lo:
        return float(lo)
    if hi is not None and f > hi:
        return float(hi)
    return f


def safe_int(v, default=0, lo=None, hi=None):
    """`v` as an int inside [lo, hi], or `default` ('12', 12.0 and 12.7 are all 12)."""
    if isinstance(v, int) and not isinstance(v, bool):
        n = v
    else:
        f = safe_float(v, None)
        if f is None:
            return default
        n = int(f)
    if lo is not None and n < lo:
        return lo
    if hi is not None and n > hi:
        return hi
    return n


def as_list(v):
    return v if isinstance(v, list) else []


def as_dict(v):
    return v if isinstance(v, dict) else {}


def dicts(v):
    """The dict members of a list out of a print state."""
    return [x for x in as_list(v) if isinstance(x, dict)]


class PrintError(ValueError):
    """A refusal whose text is written FOR the reader; the router shows it as it is.
    Any other error is logged and answered with a general sentence (R2-71)."""


# What a painter raises on a shape it did not expect. An HTTPException is a decision of a
# gate and still ends the print.
_SHAPE_ERRORS = (TypeError, ValueError, OverflowError, AttributeError, KeyError, IndexError, ArithmeticError)


def paint_guard(paint):
    """Decorator for the function that paints ONE widget. When its state cannot be painted
    THIS widget says so and the reason goes to the log; the rest of the document still
    prints (R2-71, R2-75)."""
    @functools.wraps(paint)
    def guarded(w, *args, **kw):
        try:
            return paint(w, *args, **kw)
        except PrintError:
            raise
        except _SHAPE_ERRORS:
            return swallowed('pdf_limits.paint_guard', _placeholder('Not printed — this widget could not be drawn'),
                             widget_id=widget_id_of(w), type=str(w.get('type') or ''))
    return guarded


# (part of the state, its list, ceiling, the word the reader sees). None = the state itself.
_STATE_LISTS = (
    (None, 'columns', MAX_TABLE_COLUMNS, 'columns'), (None, 'fieldIds', MAX_TABLE_COLUMNS, 'fields'),
    ('kanban', 'columns', MAX_KANBAN_COLUMNS, 'board columns'),
    ('scheduler', 'lanes', MAX_LANES, 'scheduler lanes'), ('scheduler', 'blocks', MAX_BLOCKS, 'scheduler blocks'),
    ('matrix', 'rows', MAX_LANES, 'matrix rows'), ('matrix', 'cols', MAX_MATRIX_COLUMNS, 'matrix columns'),
    ('matrix', 'cells', MAX_BLOCKS, 'matrix cards'), ('scanner', 'recent', MAX_LINES, 'scans'),
    ('alerts', 'rules', MAX_LINES, 'alert rules'), ('route', 'stops', MAX_STOPS, 'route stops'),
    ('route', 'legs', MAX_STOPS + 2, 'route legs'), ('route', 'legend', 20, 'legend entries'),
    ('calendar', 'days', MAX_CAL_DAYS, 'calendar days'), ('prodtree', 'groups', MAX_CARDS, 'production tree lines'),
)
_ID_LISTS = ('fieldIds', 'days')      # these hold plain values; every other list holds objects


def cap_state(st):
    """Bound every list a painter loops over; what is cut is said at the end of the
    document. A list of the wrong shape becomes an empty one."""
    for part, key, limit, what in _STATE_LISTS:
        box = st if part is None else st.get(part)
        if not isinstance(box, dict) or key not in box:
            continue
        items = as_list(box[key]) if key in _ID_LISTS else dicts(box[key])
        if len(items) > limit:
            doc_note('Only the first %d of %d %s are printed' % (limit, len(items), what))
            items = items[:limit]
        if part is None:
            st[key] = items
        else:
            st[part] = {**st[part], key: items}
    return st


def cut_note(left, what):
    """The sentence under something that was shortened; '' when nothing was."""
    return _placeholder('+ %d more %s (not printed — too many for one document)' % (left, what)) if left > 0 else ''


def cut(items, limit, what):
    """-> (the first `limit` items, the sentence that says how many are missing)."""
    items = items if isinstance(items, list) else list(items)
    return items[:limit], cut_note(len(items) - limit, what)


_DOC_NOTES = _cv.ContextVar('pdf_doc_notes', default=None)


def reset_doc_notes():
    _DOC_NOTES.set([])


def doc_note(msg):
    """Say something once at the end of the document."""
    notes = _DOC_NOTES.get()
    if notes is not None and msg not in notes:
        notes.append(msg)


def doc_notes_html():
    return ''.join(_placeholder(m) for m in (_DOC_NOTES.get() or []))
