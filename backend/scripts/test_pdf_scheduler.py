#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_scheduler.py -- T1401: the printed board is the
window the screen showed.

A scheduler block IS a table row, so labels come from the server's own re-fetch
(_view_rows, stubbed here) while lane, time and window come from the published
shape. What these pin is the seam between the two: a painter that reads times
from the ROW instead of the state silently loses every un-saved drag, and one
that ignores `lane`/`key` still draws a plausible board -- so the fixture puts
blocks in different lanes, on different resources, at different times.
    python3 backend/scripts/test_pdf_scheduler.py
"""
import os, sys
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend import pdf_record, pdf_instruments   # T1481: patch the matrix where the PAINTER reads it
    from backend.pdf_instruments import _render_scheduler, _sched_span
except Exception as e:   # noqa: BLE001
    skip_import("test_pdf_scheduler", e)

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))

W = {'type': 'scheduler', 'id': 'w1'}
ROWS = {7: 'Przeglad pompy', 3: 'Wymiana filtra', 5: 'Kalibracja'}
def _stub(state, current, page_id, wid):
    return ([{'kind': 'data', 'rowid': k, 'val': {'f_lb': v}, 'chips': {}} for k, v in ROWS.items()], False)
pdf_instruments._view_rows = _stub          # the server half, stubbed: this test is about the painter

D = 1788500000000                      # a fixed instant; all offsets are from it
def paint(sched, fids=('f_lb',)):
    return _render_scheduler(W, {'kind': 'scheduler', 'fieldIds': list(fids), 'scheduler': sched}, None, 'p1')

LANES = [{'key': 'A', 'label': 'Anna'}, {'key': 'B', 'label': 'Bartek'},
         {'key': '__none__', 'label': 'Unassigned', 'unassigned': True}]
BLOCKS = [{'rowid': 7, 'key': 'A', 'start': D, 'end': D + 3600000, 'lane': 0},
          {'rowid': 3, 'key': 'A', 'start': D + 1800000, 'end': D + 5400000, 'lane': 1},
          {'rowid': 5, 'key': 'B', 'start': D + 7200000, 'end': D + 9000000, 'lane': 0}]

h = paint({'lanes': LANES, 'blocks': BLOCKS, 'win': {'start': D, 'end': D + 86400000}, 'scale': 'day'})

# ── the board is the lanes, in the published order ──────────────────────────
ok("every lane printed", all(n in h for n in ('Anna', 'Bartek', 'Unassigned')))
ok("lane order preserved", h.index('Anna') < h.index('Bartek') < h.index('Unassigned'))
ok("empty lane says so, not omitted", 'sd-empty' in h)

# ── labels come from the SERVER's rows, never from the browser ──────────────
ok("labels re-fetched", all(v in h for v in ROWS.values()))
ok("a block under its own resource", h.index('Przeglad pompy') < h.index('Bartek'))
ok("row with no label falls back to its id",
   '#9' in paint({'lanes': [{'key': 'A', 'label': 'Anna'}],
                  'blocks': [{'rowid': 9, 'key': 'A', 'start': D, 'end': D + 60000, 'lane': 0}],
                  'win': {'start': D, 'end': D + 3600000}}))

# ── overlapping blocks stay in lane order, which is the packing on screen ───
ok("stacked blocks ordered by lane", h.index('Przeglad pompy') < h.index('Wymiana filtra'))

# ── no state / no lanes -> placeholder, never a blank board ────────────────
ok("no lanes -> placeholder", 'ph' in paint({'lanes': [], 'blocks': []}))
h2 = paint({'lanes': LANES, 'blocks': [], 'win': {'start': D, 'end': D + 86400000}})
ok("lanes with no blocks still print", 'Anna' in h2 and 'ph' not in h2)
ok("an empty window is not called a missing one", h2.count('sd-empty') == 3)

# ── times: the block's own span, and midnight is never ambiguous ───────────
# Screen parity, measured on real paper before it was asserted (T1401 E2E):
# the widget writes a block's hours with hhmm -- clock only -- and the lane band
# already carries the day, so a date on every block is text the screen never shows.
ok("same-day span is clock only, like hhmm", _sched_span(D, D + 3600000).count('-') == 0
   and ':' in _sched_span(D, D + 3600000))
ok("across-midnight span keeps both dates", _sched_span(D, D + 86400000).count('-') == 4)
ok("open-ended block still prints a start", _sched_span(D, None) != '')
ok("junk time degrades to empty, not a crash", _sched_span('nonsense', None) == '')

# ── a label is DATA and reaches paper: it must not carry markup ────────────
ROWS[7] = '<b>x</b>'
h3 = paint({'lanes': [{'key': 'A', 'label': 'Anna'}], 'blocks': [BLOCKS[0]], 'win': {'start': D, 'end': D + 3600000}})
ok("label escaped", '<b>x</b>' not in h3 and '&lt;b&gt;' in h3)
ROWS[7] = 'Przeglad pompy'
h4 = paint({'lanes': [{'key': 'A', 'label': '<i>lane</i>'}], 'blocks': [], 'win': {}})
ok("lane name escaped", '<i>lane</i>' not in h4 and '&lt;i&gt;' in h4)

# ── malformed shape degrades ───────────────────────────────────────────────
ok("junk blocks dropped", 'Anna' in paint({'lanes': [{'key': 'A', 'label': 'Anna'}],
                                           'blocks': [None, 'x'], 'win': {}}))

# ── T1509: the same board inside a LINKED record widget ────────────────────
# pdf_record's `linked` branch is the only path here that nothing covered, and
# it is where an instrument's state used to fall through to the table renderer
# and print "No visible columns" -- true of a table, meaningless for a board of
# lanes and blocks. T1420 grew the arm; this is what keeps it.
class _Ctx:
    def __init__(self, st):
        self.table_id, self.row_id, self.record, self.fmap = 7, 3, {}, {}
        self.states, self.current = {'wLinked': st}, None
    def display_labels(self):
        return {}

_ST = {'kind': 'scheduler', 'fieldIds': ['f_lb'],
       'scheduler': {'lanes': LANES, 'blocks': BLOCKS,
                     'win': {'start': D, 'end': D + 86400000}, 'scale': 'day'}}
out = pdf_record._render_record_widget({'type': 'linked', 'id': 'wLinked', 'config': {'envelope': {'views': [{'viewId': 'v', 'type': 'scheduler'}]}}}, _Ctx(_ST), 'p1')
ok('a scheduler in a linked widget is painted as a board',
   'Anna' in out and 'Bartek' in out, out[:160])
ok('...and the blocks come with it, not just the lanes',
   'Przeglad pompy' in out, out[:160])

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
