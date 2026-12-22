#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_record_stages.py -- T2390: a record card with a stage path
prints. Pure python, no tenant: the context is built by hand and the option list is
given instead of read from the database.
    python3 backend/scripts/test_pdf_record_stages.py

THE BUG THIS PINS: _render_stages treated its context as a dict (ctx.get('field_map'))
while every caller hands it a _RecordCtx, so the record PDF of any layout with a
`stages` widget answered HTTP 500 (AttributeError). The demo bookings card has one.
"""
import os, sys
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend import pdf_record
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_pdf_record_stages", e)

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))

OPTS = {'Requested': 'blue', 'Confirmed': 'green', 'Handed over': 'orange', 'Returned': 'gray'}

def ctx_for(value):
    c = pdf_record._RecordCtx(1780, 7, {'Status': value}, {20778: ('Status', 'singleselectfield')}, {}, None)
    c._colors[20778] = dict(OPTS)            # what _select_option_colors would read
    return c

w = {'type': 'stages', 'config': {'fieldId': 'field_20778'}}
html = pdf_record._render_stages(w, ctx_for('Handed over'))
ok('renders without an exception', isinstance(html, str) and html)
ok('every stage is on paper, in order', all(s in html for s in OPTS) and html.index('Requested') < html.index('Returned'), html)
ok('the current stage is marked', 'underline">3. Handed over' in html, html)
ok('a value given as {value} is read too', 'underline">2. Confirmed' in pdf_record._render_stages(w, ctx_for({'id': 2, 'value': 'Confirmed'})))
ok('a field the card no longer knows prints a placeholder', 'no field picked' in pdf_record._render_stages({'type': 'stages', 'config': {'fieldId': 'field_1'}}, ctx_for('x')))
c = ctx_for('x'); c._colors[20778] = {}
ok('a field without options prints a placeholder', 'no options' in pdf_record._render_stages(w, c))

# T2460 (R2-16): a field the role may not read is ABSENT from the row (get_table_data
# strips it). Its options are data too: nothing of the stage path may print.
c = pdf_record._RecordCtx(1780, 7, {'Name': 'x'}, {20778: ('Status', 'singleselectfield')}, {}, None)
c._colors[20778] = dict(OPTS)
ok('a field blocked for the role prints nothing, not its options', pdf_record._render_stages(w, c) == '', pdf_record._render_stages(w, c))
ok('CONTROL an empty but readable field still prints the path', 'Requested' in pdf_record._render_stages(w, ctx_for(None)))

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
