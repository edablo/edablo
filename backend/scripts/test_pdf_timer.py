#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_timer.py -- T1398: the printed time sheet is the list
the clock shows. Pure python: _view_rows is stubbed, so this exercises the painter
and nothing else. Self-skips when the import chain is unavailable.
    python3 backend/scripts/test_pdf_timer.py

The fixture is built so a LAZY painter cannot pass it -- the point the T1363 work
made the hard way: if broken and correct output coincide, a green run proves
nothing. So:
  * two stretches share one task, and their durations differ -- a painter that
    printed the COLLAPSED groups (the shape the screen shows) emits one line
    where three are required;
  * the running stretch has no duration, so a painter that re-added the printed
    lines instead of using the screen's total lands on a different number;
  * one row's project differs from its note, so dropping the project is visible.
"""
import os, re, sys
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    import backend.pdf_instruments as pdf_instruments   # T1481: patch the matrix where the PAINTER reads it
    from backend.pdf_instruments import render_instrument, _fmt_span, _clock
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_pdf_timer", e)

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))

W = {'id': 'w_tm', 'type': 'timer', 'config': {}}
COLS = {'start': 'field_1', 'end': 'field_2', 'dur': 'field_3', 'note': 'field_4', 'link': 'field_5'}
ROW = lambda rid, note, link, a, b, d: {
    'kind': 'data', 'rowid': rid, 'label': note,
    'val': {'field_1': a, 'field_2': b, 'field_3': d, 'field_4': note, 'field_5': link}, 'chips': {}}

ROWS = [
    ROW(11, 'czyszczenie', 'Auto C5', '11:57', '12:30', '33 min'),
    ROW(12, 'lakierowanie', 'Auto C5', '12:30', '13:00', '30 min'),
    ROW(13, 'czyszczenie', 'Auto C5', '13:00', '', ''),          # still running: no end, no duration
]
STATE = {'kind': 'view', 'viewType': 'timer', 'tableId': '900',
         'scopeRowIds': [11, 12, 13], 'rowOrder': [11, 12, 13],
         'fieldIds': ['field_1', 'field_2', 'field_3', 'field_4', 'field_5'], 'filters': '',
         'timer': {'cols': COLS, 'totalSeconds': 3780 + 1800, 'runningRowId': 13, 'durationUnit': None}}

_stub_rows = ROWS
pdf_instruments._view_rows = lambda state, current, page_id, wid: (list(_stub_rows), False)
html = render_instrument(W, 'timer', STATE, None, 'p1')

lines = re.findall(r'<div class="tmr-row[^"]*">(.*?)</div>\s*(?=<div class="tmr-(?:row|total)|</div>)', html, re.S)
ok('every stretch prints, not the collapsed task', html.count('tmr-row') == 3, html.count('tmr-row'))
ok('the repeated task appears twice', html.count('czyszczenie') == 2, html.count('czyszczenie'))
ok('the project prints beside the note', 'Auto C5' in html)
ok('a closed stretch shows its span', '11:57 – 12:30' in html, html[:400])
# The export matrix hands back the field's full display value; the screen's list
# shows clock times only, and the sheet's subject IS the day -- so the date must
# not survive onto the line. Measured on beta before this: "2026-09-04 08:03".
ok('a dated display value prints as the clock time', _clock('2026-09-04 11:57') == '11:57')
ok('an ISO T separator is handled too', _clock('2026-09-04T09:05') == '09:05')
ok('anything not dated is left exactly as the grid rendered it',
   (_clock('11:57'), _clock(''), _clock('yesterday')) == ('11:57', '', 'yesterday'))
ok('the running stretch reads "now", not "open"', '13:00 – now' in html and '13:00 – open' not in html)
ok('the running stretch is marked', 'tmr-live' in html)
ok('only the running stretch is marked', html.count('tmr-live') == 1, html.count('tmr-live'))

# The screen's total (1 h 33 min) is NOT the sum of the printed durations (1 h 03),
# because the running stretch has no end yet. Paper must show the screen's number.
ok("the total is the screen's, not a re-add of the lines", 'Total today: 1 h 33 min' in html, html[-160:])
ok('_fmt_span mirrors the widget', (_fmt_span(20), _fmt_span(1500), _fmt_span(7200), _fmt_span(7500))
   == ('< 1 min', '25 min', '2 h', '2 h 05 min'))

# --- the boundary the contract turns on -------------------------------------
_stub_rows = []
empty = render_instrument(W, 'timer', STATE, None, 'p1')
ok('a day with nothing logged prints a placeholder, not a blank sheet', 'Not printed' in empty, empty[:120])
ok('no print state at all -> placeholder naming the reason',
   'clock was not on screen' in render_instrument(W, 'timer', None, None, 'p1'))
ok('an unregistered widget type is still unsupported, not a timer',
   'timer' not in render_instrument({'id': 'x', 'type': 'nope', 'config': {}}, 'nope', {}, None, 'p1').lower())

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
