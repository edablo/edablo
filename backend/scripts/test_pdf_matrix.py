#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_matrix.py -- T1402: the printed matrix is the grid
on screen, cards in the cell the screen puts them in.

Fixture rule (bar chart, T1363): a fixture where the broken and the fixed output
coincide proves nothing. So no card here sits on the diagonal, the two axes have
DIFFERENT lane counts, and one card sits in two cells at once -- a painter that
swapped row for col, ignored the placement, or drew each row once would all fail.
    python3 backend/scripts/test_pdf_matrix.py
"""
import os, sys
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend import pdf_record, pdf_instruments   # T1481: patch the matrix where the PAINTER reads it
    from backend.pdf_instruments import _render_matrix
except Exception as e:   # noqa: BLE001
    skip_import("test_pdf_matrix", e)

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))

W = {'type': 'matrix', 'id': 'w1'}
ROWS = {1: ('Pompa P-1', 'pilne'), 2: ('Zawor Z-9', ''), 3: ('Silnik S-4', 'czeka')}
def _stub(state, current, page_id, wid):
    return ([{'kind': 'data', 'rowid': k, 'val': {'f_lb': v[0], 'f_ex': v[1]}, 'chips': {}}
             for k, v in ROWS.items()], False)
pdf_instruments._view_rows = _stub

def paint(mx, fids=('f_lb', 'f_ex')):
    return _render_matrix(W, {'kind': 'matrix', 'fieldIds': list(fids), 'matrix': mx}, None, 'p1')

# three row lanes x two column lanes: asymmetric on purpose
RL = [{'key': 'r1', 'label': 'Warsztat'}, {'key': 'r2', 'label': 'Teren'},
      {'key': '__none__', 'label': 'None', 'none': True}]
CL = [{'key': 'c1', 'label': 'Nowe'}, {'key': 'c2', 'label': 'Zrobione'}]
CELLS = [{'rowid': 1, 'row': 'r1', 'col': 'c2'},      # deliberately OFF the diagonal
         {'rowid': 2, 'row': 'r2', 'col': 'c1'},
         {'rowid': 3, 'row': 'r1', 'col': 'c1'},
         {'rowid': 3, 'row': 'r2', 'col': 'c1'}]      # same card in TWO cells
h = paint({'rows': RL, 'cols': CL, 'cells': CELLS})

ok("both axes printed", all(x in h for x in ('Warsztat', 'Teren', 'Nowe', 'Zrobione')))
ok("labels come from the server rows", all(v[0] in h for v in ROWS.values()))
ok("extra column printed when present", 'pilne' in h and 'czeka' in h)
ok("a card in two cells is drawn twice", h.count('Silnik S-4') == 2)
ok("row lane order preserved", h.index('Warsztat') < h.index('Teren') < h.index('None'))
ok("column header order preserved", h.index('Nowe') < h.index('Zrobione'))

# placement: 'Pompa P-1' is r1/c2, so it must fall AFTER the r1/c1 card in the same row
ok("placement respected, not just membership", h.index('Silnik S-4') < h.index('Pompa P-1'))

# a swapped painter would put Zawor Z-9 (r2/c1) in the first body row
first_row = h.split('<tr>')[2] if h.count('<tr>') > 2 else ''
ok("row/col not swapped", 'Zawor Z-9' not in first_row, first_row[:120])

ok("empty grid still prints its axes",
   'Warsztat' in paint({'rows': RL, 'cols': CL, 'cells': []}))
ok("no axes -> placeholder", 'ph' in paint({'rows': [], 'cols': CL, 'cells': []}))
ok("one axis missing -> placeholder", 'ph' in paint({'rows': RL, 'cols': [], 'cells': []}))

ROWS[1] = ('<b>x</b>', '')
ok("label escaped", '<b>x</b>' not in paint({'rows': RL, 'cols': CL, 'cells': [CELLS[0]]}))
ROWS[1] = ('Pompa P-1', 'pilne')
ok("lane name escaped",
   '<i>y</i>' not in paint({'rows': [{'key': 'r1', 'label': '<i>y</i>'}], 'cols': CL, 'cells': []}))
ok("row with no label falls back to its id",
   '#99' in paint({'rows': [{'key': 'r1', 'label': 'W'}], 'cols': CL,
                   'cells': [{'rowid': 99, 'row': 'r1', 'col': 'c1'}]}))
ok("junk cells dropped", 'Warsztat' in paint({'rows': RL, 'cols': CL, 'cells': [None, 'x']}))

# ── T1509: the same matrix inside a LINKED record widget ───────────────────
# The page path knows scheduler and matrix are painted from the INSTRUMENT
# registry; the record path did not, so their state fell through to the table
# renderer and printed "No visible columns" -- a true sentence about the wrong
# thing (this view has lanes and blocks, not columns). T1420 grew the arm; this
# is the contract that keeps it, because nothing else goes through pdf_record's
# `linked` branch for an instrument kind.
class _Ctx:
    def __init__(self, st):
        self.table_id, self.row_id, self.record, self.fmap = 7, 3, {}, {}
        self.states, self.current = {'wLinked': st}, None
    def display_labels(self):
        return {}

_ST = {'kind': 'matrix', 'fieldIds': ['f_lb', 'f_ex'],
       'matrix': {'rows': RL, 'cols': CL, 'cells': CELLS}}
# T2493: a state is painted only as a view the widget has
_LINKED = {'type': 'linked', 'id': 'wLinked', 'config': {'envelope': {'views': [{'viewId': 'v', 'type': 'matrix'}]}}}
out = pdf_record._render_record_widget(_LINKED, _Ctx(_ST), 'p1')
ok('a matrix in a linked widget is painted as a matrix',
   'Warsztat' in out and 'Nowe' in out, out[:160])
ok('...and NOT as a table complaining about columns',
   'No visible columns' not in out, out[:160])

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
