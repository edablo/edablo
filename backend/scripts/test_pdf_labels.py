#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1530 S2 -- the label sheet's layout, asserted without drawing a code.

What this cannot see, said up front: paper. It checks the arithmetic of the sheet
and the three states a label can be in. Whether 70 mm is really 70 mm on the page
is a question only a printed PDF answers, and it is listed on the ticket as such.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from backend.pdf_labels import (MAX_LABELS, label_geometry, label_kind, label_state, label_texts,
                                render_labels)

PASS = FAIL = 0


def ok(what, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('PASS ', what)
    else:
        FAIL += 1
        print('FAIL ', what, '--', detail)


def row(rid, val, field='f1'):
    # T2055: the shape pdf_data._view_rows ACTUALLY returns -- 'val', not 'cells'.
    # This helper used 'cells', which is the key label_texts wrongly read, so the
    # test and the bug agreed with each other and every real label was '(empty)'.
    return {'kind': 'data', 'rowid': rid, 'label': '', 'val': {field: val}, 'chips': {field: None}}


# A fake renderer: the layout must be testable without segno, and an injected one
# also lets a FAILING code be exercised, which the real one will not do on demand.
def fake_qr(items):
    out = []
    for it in items:
        t = it.get('text')
        if t == 'BOOM':
            out.append({'id': t, 'error': 'too long'})
        else:
            out.append({'id': t, 'uri': 'data:image/svg+xml,%s' % t})
    return out


# ── geometry ────────────────────────────────────────────────────────────────
g = label_geometry({})
ok('a sheet with no setup still has a shape', g['cols'] >= 1 and g['wMm'] > 0, str(g))
ok('the default is the common A4 sheet (3 across)', g['cols'] == 3, str(g['cols']))

g2 = label_geometry({'cols': '4', 'wMm': '50', 'gapMm': '0'})
ok('numbers sent as strings are read, not rejected',
   g2['cols'] == 4 and g2['wMm'] == 50 and g2['gapMm'] == 0, str(g2))

g3 = label_geometry({'cols': 900, 'wMm': -5, 'marginMm': 999})
ok('nonsense dimensions are CLAMPED, not refused',
   1 <= g3['cols'] <= 12 and g3['wMm'] >= 10 and g3['marginMm'] <= 40,
   str(g3) + ' -- a slider dragged too far must not stop the sheet printing')

ok('showText is on unless switched off', label_geometry({})['showText'] is True, '')
ok('and off when switched off', label_geometry({'showText': False})['showText'] is False, '')

# ── which rows become labels ────────────────────────────────────────────────
rows = [row(1, 'A1'), {'kind': 'group', 'label': 'G'}, row(2, ''), row(3, 'A1'), row(4, None)]
t = label_texts(rows, 'f1')
ok('group headers are not labels', len(t) == 4, str(t))
ok('a row with NO value still takes its place on the sheet', t[1] == '' and t[3] == '',
   str(t) + ' -- dropping it would shift every later label into the wrong box, and the reader peels by position')

# ── T2055: the row shape and the field spelling ─────────────────────────────
import inspect
from backend import pdf_data
ok("the helper's row key is the one _view_rows writes",
   "'val':" in inspect.getsource(pdf_data._view_rows),
   "_view_rows no longer builds 'val' rows -- update row() and label_texts together")
ok('a designer id (field_N) finds a value keyed N',
   label_texts([row(1, 'Z9', field='9161')], 'field_9161') == ['Z9'],
   str(label_texts([row(1, 'Z9', field='9161')], 'field_9161')))
ok('and the reverse',
   label_texts([row(1, 'Z9', field='field_9161')], '9161') == ['Z9'], '')

st = {'tableId': 5, 'fieldIds': ['field_1', 'field_2']}
ok('a preset code column outside the view is ADDED to the fetch',
   label_state(st, {'codeFieldId': 'field_7'})['fieldIds'] == ['field_1', 'field_2', 'field_7'],
   str(label_state(st, {'codeFieldId': 'field_7'})))
ok('in the state\'s own spelling',
   label_state({'fieldIds': [1, 2]}, {'codeFieldId': 'field_7'})['fieldIds'] == [1, 2, 7], '')
ok('a visible one is not duplicated',
   label_state(st, {'codeFieldId': '2'}) is st, '')
ok('and the caller\'s state is never mutated', st['fieldIds'] == ['field_1', 'field_2'], str(st))

# The dispatch: a TABLE view with labels on must reach the label path. It used to
# return the plain table first (T2055, wingtip 2026-10-26).
from backend import pdf_widget
src = inspect.getsource(pdf_widget._render_view)
ok('the label check comes BEFORE the table branch',
   0 <= src.find("_labels.get('on')") < src.find("return _render_table("),
   'a table view would print the table for every "Print labels" click')

# ── the sheet ───────────────────────────────────────────────────────────────
html = render_labels([row(1, 'A1'), row(2, 'B2')], {'codeFieldId': 'f1'}, qr=fake_qr)
ok('two rows make two labels', html.count('class="lb"') == 2, html[:120])
ok('the code is drawn', html.count('<img class="lb-q"') == 2, html[:120])
ok('the value is printed under the code by default', 'A1' in html and 'B2' in html, '')

html_not = render_labels([row(1, 'A1')], {'codeFieldId': 'f1', 'showText': False}, qr=fake_qr)
ok('and can be switched off', '<div class="lb-t">' not in html_not, html_not[:120])

# ── the three states a label can be in ──────────────────────────────────────
mixed = render_labels([row(1, 'A1'), row(2, ''), row(3, 'BOOM')], {'codeFieldId': 'f1'}, qr=fake_qr)
ok('an EMPTY value says so instead of leaving a blank box', '(empty)' in mixed, mixed[:200])
ok('a value that cannot be encoded says THAT instead', '(cannot encode)' in mixed, mixed[:200])
ok('and the good one is still drawn -- one bad row does not spoil the sheet',
   '<img class="lb-q"' in mixed, mixed[:200])

# ── dedupe ──────────────────────────────────────────────────────────────────
seen = {'n': 0}


def counting_qr(items):
    seen['n'] = len(items)
    return fake_qr(items)


dup = render_labels([row(i, 'SAME') for i in range(6)], {'codeFieldId': 'f1'}, qr=counting_qr)
ok('six identical values are DRAWN once', seen['n'] == 1, str(seen['n']))
ok('but still print six labels', dup.count('class="lb"') == 6,
   str(dup.count('class="lb"')) + ' -- dedupe is about drawing, never about how many stickers come out')

# ── refusals ────────────────────────────────────────────────────────────────
ok('no field chosen says which choice is missing',
   'No field chosen' in render_labels([row(1, 'A')], {}, qr=fake_qr), '')
ok('no records says so', 'No records' in render_labels([], {'codeFieldId': 'f1'}, qr=fake_qr), '')

over = render_labels([row(i, 'X%d' % i) for i in range(MAX_LABELS + 1)], {'codeFieldId': 'f1'}, qr=fake_qr)
ok('over the cap it REFUSES and names the number', str(MAX_LABELS + 1) in over and 'over the' in over, over[:160])
ok('and prints NO labels at all -- a partial sheet is the one output that must not exist',
   'class="lb"' not in over, over[:160])

# ── the symbology (T1530) ───────────────────────────────────────────────────
# The sheet used to call `qr_batch` unconditionally, so a column the reader had
# set to Code 128 printed as QR. Nothing errored: both are valid codes, and the
# disagreement is only visible to the scanner that refuses the sticker.
ok('an absent symbology is QR', label_kind({}) == 'qr', label_kind({}))
ok('a known symbology is honoured', label_kind({'kind': 'code128'}) == 'code128',
   label_kind({'kind': 'code128'}))
ok('an unknown symbology falls back to QR rather than reaching the renderer',
   label_kind({'kind': 'datamatrix'}) == 'qr',
   'every row would come back as an error, which reads as broken DATA, not a bad choice')

# The default path (no injected drawer) must reach code_batch with the sheet's
# kind -- asserted through the real renderer, because a spy on the injectable
# seam would prove only that the seam exists.
real = render_labels([row(1, 'ABC-123')], {'codeFieldId': 'f1', 'kind': 'code128'})
ok('the default drawer renders the chosen symbology', 'data:image/svg+xml' in real, real[:160])
ok('and an EAN-13 sheet refuses THAT value per label, not by failing the sheet',
   'cannot encode' in render_labels([row(1, 'not-a-number')], {'codeFieldId': 'f1', 'kind': 'ean13'}),
   'a sheet with one bad row still prints the other rows')

print('\n%d passed, %d failed' % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
