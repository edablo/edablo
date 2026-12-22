#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_scanner.py -- T1397: the printed scanner is the hit
LOG the screen showed, not the camera and not a data view.

The scanner's print state is browser-only history, so these cases are literal:
no _view_rows, no ids, no re-fetch. What they pin is screen parity -- the same
words, the same order, and nothing the screen does not show. Self-skips when the
import chain is unavailable (CI without backend deps).
    python3 backend/scripts/test_pdf_scanner.py
"""
import os, sys
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend.pdf_instruments import _render_scanner
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_pdf_scanner", e)

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))

W = {'type': 'scanner', 'id': 'w1'}
def paint(scanner):
    return _render_scanner(W, {'kind': 'scanner', 'scanner': scanner} if scanner is not None else {}, None, 'p1')

S = lambda code, status, label='', rowId=None, at=1788500000000: {
    'code': code, 'status': status, 'label': label, 'rowId': rowId, 'at': at}

# ── nothing on screen -> placeholder, never an empty sheet ───────────────────
ok("no state at all -> placeholder", 'ph' in paint(None) and 'nothing had been scanned' in paint(None))
ok("empty log, no card -> placeholder", 'ph' in paint({'recent': [], 'hit': None}))
ok("empty log is NOT an empty scan sheet", 'sc-cap' not in paint({'recent': [], 'hit': None}))

# ── a found scan shows the row's LABEL, never the word 'found' ───────────────
h = paint({'recent': [S('5901234', 'found', label='Zawór kulowy DN50')]})
ok("found prints the label", 'Zawór kulowy DN50' in h)
ok("found never prints the status word", '>found<' not in h)

# ── the other three outcomes use the screen's own words ─────────────────────
ok("added -> 'added'", 'added' in paint({'recent': [S('X1', 'added')]}))
ok("many -> 'several'", 'several' in paint({'recent': [S('X2', 'many')]}))
ok("missing -> 'not found'", 'not found' in paint({'recent': [S('X3', 'missing')]}))
ok("unknown status degrades to 'not found'", 'not found' in paint({'recent': [S('X4', 'whatever')]}))

# ── order is the screen's: newest first, exactly as published ───────────────
h = paint({'recent': [S('AAA', 'found', label='first'), S('BBB', 'missing'), S('CCC', 'added')]})
ok("log order preserved", h.index('AAA') < h.index('BBB') < h.index('CCC'),
   [h.index('AAA'), h.index('BBB'), h.index('CCC')])

# ── screen parity: no timestamp column, because the widget renders none ─────
ok("published 'at' is not painted", '1788500000000' not in h and '178850' not in h)

# ── the open card, when there is one ────────────────────────────────────────
ok("hit card, one match", '1 match' in paint({'recent': [], 'hit': {'code': 'Z9', 'count': 1}}))
ok("hit card, several matches", '3 matches' in paint({'recent': [], 'hit': {'code': 'Z9', 'count': 3}}))
ok("hit card, miss", 'no match' in paint({'recent': [], 'hit': {'code': 'Z9', 'count': 0}}))
ok("card alone is enough to print", 'ph' not in paint({'recent': [], 'hit': {'code': 'Z9', 'count': 1}}))

# ── T2311: the fields picked for the hit card are on the screen, so on paper ─
_hit = {'code': 'Z9', 'count': 1, 'records': [
    {'label': 'Racket', 'fields': [{'label': 'Price', 'text': 'EUR 12.50'}, {'label': 'Stock', 'text': ''}]}]}
h = paint({'recent': [], 'hit': _hit})
ok("hit fields: label, value, and '-' for an empty one", 'Racket' in h and 'Price: EUR 12.50' in h and 'Stock: -' in h, h)
h = paint({'recent': [], 'hit': {**_hit, 'records': ['junk', {'label': '<i>x</i>', 'fields': ['junk', {'label': '<b>', 'text': '<u>'}]}]}})
ok("hit fields: escaped, junk dropped", '<i>' not in h and '<b>' not in h and '<u>' not in h and 'junk' not in h, h)

# ── a scanned code is DATA: it must not be able to inject markup ────────────
h = paint({'recent': [S('<script>alert(1)</script>', 'missing')]})
ok("code is escaped", '<script>' not in h and '&lt;script&gt;' in h)
h = paint({'recent': [S('OK', 'found', label='<b>bold</b>')]})
ok("label is escaped", '<b>bold</b>' not in h and '&lt;b&gt;' in h)

# ── shape tolerance: a malformed entry must not take the page down ─────────
h = paint({'recent': [None, 'nonsense', S('GOOD', 'found', label='kept')]})
ok("junk log entries dropped, good one kept", 'kept' in h)
ok("hit of the wrong type ignored", 'ph' not in paint({'recent': [S('A', 'added')], 'hit': 'nonsense'}))

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
