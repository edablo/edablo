#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_timer_colors.py -- T1413: the printed Timer carries
the colour rules the screen paints.

The trap this guards is not "the painter forgot to add a style". It is that the
print publisher narrows the fetch to the six columns the timer MAPS (start, end,
duration, note, link, primary), while a colour rule may read any column at all.
Narrowed away, the rule's field is simply absent from the printed row, the
condition evaluates against a missing value, and every entry prints uncoloured
while looking entirely correct -- no error, nothing to notice.

So the load-bearing assertion is the one bar chart asked for: a rule whose field
is NOT one of the mapped six must still paint. A rule on the note or the start
time would pass even with the bug and prove nothing.

Run: python3 backend/scripts/test_pdf_timer_colors.py   (plain python, no server)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from backend import pdf_instruments as PI                      # noqa: E402
from backend.pdf_common import _REFLECT_COLORS                 # noqa: E402

# Colour on paper is opt-in: the PDF button's "reflect colors" toggle sets this
# contextvar, and _build_row_paint returns None without it. A test that forgets
# it measures the toggle being off and calls it a missing feature.
_REFLECT_COLORS.set(True)

fails = []


def check(name, ok, detail=''):
    if not ok:
        fails.append(name + (' — ' + detail if detail else ''))
    print(('PASS  ' if ok else 'FAIL  ' + '') + name + (('  — ' + detail) if (detail and not ok) else ''))


# field 100 = start, 101 = note. 900 is the rule's field and is deliberately
# NOT one of the columns the timer maps -- that is the whole point.
START, NOTE, RULE_FIELD = '100', '101', '900'

WIDGET = {'id': 'w_timer', 'type': 'timer', 'config': {}}
STATE = {
    'kind': 'view', 'viewType': 'timer', 'tableId': 55,
    'fieldIds': [START, NOTE, RULE_FIELD],
    'colorRules': {'background': [], 'leftBorder': [], 'backgroundField': RULE_FIELD,
                   'leftBorderField': None},
    'timer': {'cols': {'start': START, 'note': NOTE, 'end': None, 'dur': None, 'link': None},
              'totalSeconds': 3600, 'runningRowId': 2},
}

ROWS = [
    {'kind': 'data', 'rowid': 1, 'label': 'Cutting',
     'val': {START: '2026-09-05 08:00', NOTE: 'Cutting'},
     'chips': {RULE_FIELD: [('Done', '#22c55e', '#ffffff')]}},
    {'kind': 'data', 'rowid': 2, 'label': 'Welding',
     'val': {START: '2026-09-05 09:00', NOTE: 'Welding'},
     'chips': {}},                                   # no chip -> no colour for this one
]


def render(state, rows=ROWS, reflect=True):
    """Drive the real painter with the row shape _view_rows produces."""
    orig_rows, orig_paint = PI._view_rows, PI._build_row_paint
    PI._view_rows = lambda st, cur, pid, wid: (rows, False)
    if not reflect:
        PI._build_row_paint = lambda *a, **k: None       # colour reflection off
    try:
        return PI._render_timer(WIDGET, state, {'tenant_id': 'northwind'}, 'pg_x')
    finally:
        PI._view_rows, PI._build_row_paint = orig_rows, orig_paint


# 1. THE assertion: the rule's field is outside the mapped six, and the row is
#    still painted. Fails if the publisher's narrowing ever drops rule columns.
html = render(STATE)
check('a rule on an UNMAPPED field still paints the row', 'background:' in html,
      'no background style in the output at all')
check('...and it is the row the chip belongs to, not both',
      html.count('style="background:') == 1,
      f"{html.count('style=')} styled rows")

# 2. The uncoloured entry stays uncoloured -- a painter that tints everything
#    the same would pass assertion 1 and be just as wrong.
first, second = html.split('tmr-row')[1], html.split('tmr-row')[2]
check('the entry without a chip is left alone', 'style=' not in second.split('>')[0])
check('the entry with a chip carries the style', 'style=' in first.split('>')[0])

# 3. Colour reflection off (the PDF button's own toggle) prints no colour --
#    _build_row_paint returns None and the painter must cope, not crash.
plain = render(STATE, reflect=False)
check('reflection off -> no styles', 'style="background' not in plain)
check('...but the entries still print', 'Cutting' in plain and 'Welding' in plain)

# 4. No colour rules configured at all: same, and still no crash.
bare = dict(STATE); bare['colorRules'] = None
check('no rules configured -> the sheet still renders', 'Cutting' in render(bare))

# 5. The running entry keeps its marker even when a rule paints its neighbour --
#    the live class is what tells the reader which stretch is still open.
check('the running entry is still marked live', 'tmr-live' in html)

print()
if fails:
    print(f'FAIL: {len(fails)} problem(s)')
    for f in fails:
        print('  - ' + f)
    sys.exit(1)
print('PASS: the printed timer paints what the screen paints')
