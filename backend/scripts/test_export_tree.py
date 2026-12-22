#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_export_tree.py -- T2151 (audit S-28a): a table's hierarchy on
paper and in files. The walk is held to the screen's by a shared fixture; the rest
asserts what the reader gets: order, folding, indent, the level column, the footer.
    python3 backend/scripts/test_export_tree.py
"""
import csv
import io
import json
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend import export_tree as T
    from backend import pdf_views as V
    from backend import router_export as X
    from backend.pdf_record_synth import _synth_linked_state
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_export_tree", e)

fails = 0
def ok(name, cond, extra=None):
    global fails
    print(('PASS  ' if cond else 'FAIL  ') + name + ('' if cond or extra is None else '  => %r' % (extra,)))
    fails += 0 if cond else 1

# ---- the walk, against the screen's fixture ------------------------------------
cases = json.load(open(os.path.join(os.path.dirname(__file__), 'table_tree_cases.json'), encoding='utf-8'))['cases']
ok('the fixture carries cases', len(cases) >= 7, len(cases))
for c in cases:
    ids = [str(r[0]) for r in c['rows']]
    parents = {str(r[0]): (None if r[1] is None else str(r[1])) for r in c['rows']}
    op = None if c['open'] is None else {str(x) for x in c['open']}
    got = ['%s@%d/%s' % (n['id'], n['depth'], n['outline']) for n in T.walk(ids, parents, op)]
    ok(c['name'], got == c['expect'], got)

big = [str(i) for i in range(1, 501)]
bigp = {str(i): (str(i // 2) if i > 1 else None) for i in range(1, 501)}
got = [n['id'] for n in T.walk(big, bigp)]
ok('500-row forest: every row exactly once', len(got) == 500 and len(set(got)) == 500, len(got))

for mode, node, want in [('level', {'depth': 2, 'outline': '1.1.1'}, '3'), ('letter', {'depth': 1, 'outline': ''}, 'B'),
                         ('letter', {'depth': 27, 'outline': ''}, 'AB'), ('outline', {'depth': 2, 'outline': '2.1.3'}, '2.1.3'),
                         ('none', {'depth': 0, 'outline': '1'}, '')]:
    ok('lead label %s depth %d' % (mode, node['depth']), T.lead_label(node, mode) == want, T.lead_label(node, mode))

# ---- tree_plan ------------------------------------------------------------------
FMAP = {7: ('Parent', 'link_row')}
fid_int = lambda s: int(s[6:]) if str(s).startswith('field_') else None
ROWS = [{'id': 1, 'Parent': []}, {'id': 2, 'Parent': [{'id': 1, 'value': 'x'}]},
        {'id': 3, 'Parent': [{'id': 2, 'value': 'x'}]}, {'id': 4, 'Parent': []}]
rid = lambda r: r['id']
ORDER = [3, 2, 1, 0]    # the table's sort, not the id order

shown, meta, lead = T.tree_plan({}, ROWS, ORDER, FMAP, fid_int, rid)
ok('no hierarchy: order untouched, no lead override', shown == ORDER and meta == {} and lead is None)
shown, meta, lead = T.tree_plan({'hierarchy': {'parentFieldId': 'field_999'}}, ROWS, ORDER, FMAP, fid_int, rid)
ok('a parent field that is gone: flat, not an error', shown == ORDER and lead is None)
ok('the parent field is fetched even when it is no column',
   T.tree_fetch_fids({'hierarchy': {'parentFieldId': 'field_7'}}, FMAP, fid_int) == [7])

body = {'rowNumbers': 'index', 'hierarchy': {'parentFieldId': 'field_7', 'lead': 'level', 'open': [1]}}
shown, meta, lead = T.tree_plan(body, ROWS, ORDER, FMAP, fid_int, rid)
ok('a closed branch folds on paper too', [ROWS[i]['id'] for i in shown] == [4, 1, 2], [ROWS[i]['id'] for i in shown])
ok('the paper keeps a lead column the screen shows', lead == 'tree')
body = {'rowNumbers': 'none', 'hierarchy': {'parentFieldId': 'field_7', 'lead': 'level', 'open': [1]}}
ok('no lead column on screen: none on paper', T.tree_plan(body, ROWS, ORDER, FMAP, fid_int, rid)[2] == 'none')
body = {'format': 'csv', 'rowNumbers': 'none', 'hierarchy': {'parentFieldId': 'field_7', 'lead': 'none'}}
shown, meta, lead = T.tree_plan(body, ROWS, ORDER, FMAP, fid_int, rid)
ok('a file always gets the level, it has no indent', lead == 'tree' and meta['3']['lead'] == '3', (lead, meta))
ok('open absent = everything open (the record path)', len(shown) == 4, shown)

# ---- the three outputs -----------------------------------------------------------
def export_rows():
    rows = [{'kind': 'data', 'cells': ['Root'], 'chips': [None], 'rowid': 1,
             'tree': {'depth': 0, 'hasKids': True, 'lead': '1', 'outline': '1', 'id': '1'}},
            {'kind': 'data', 'cells': ['Child'], 'chips': [None], 'rowid': 2,
             'tree': {'depth': 1, 'hasKids': False, 'lead': '2', 'outline': '1.1', 'id': '2'}},
            {'kind': 'grandtotal', 'cells': ['Total'], 'chips': [None]}]
    h, m = T.apply_lead_column(['Name'], ['text'], rows, 'tree')
    return h, rows, m

h, rows, m = export_rows()
ok('the lead column is called Level', h == ['Level', 'Name'] and m[0] == '__rownum__', h)
ok('the lead cell is the label, a total has none', [r['cells'][0] for r in rows] == ['1', '2', ''], rows)

text = X._write_csv(h, rows).decode('utf-8-sig')
parsed = list(csv.reader(io.StringIO(text)))
ok('CSV: tree order and the level column', parsed[:3] == [['Level', 'Name'], ['1', 'Root'], ['2', 'Child']], parsed)

try:
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(X._write_xlsx(h, rows, m, 'x'))).active
    ok('XLSX: the child is indented in the first DATA column', ws.cell(row=3, column=2).alignment.indent == 1,
       ws.cell(row=3, column=2).alignment.indent)
    ok('XLSX: the lead column is not indented', not ws.cell(row=3, column=1).alignment.indent)
    ok('XLSX: a parent is bold', ws.cell(row=2, column=2).font.bold is True)
except ImportError:
    print('SKIP  openpyxl unavailable')

# _render_table: everything around the painter is stubbed, the painter is the point.
real = {k: getattr(V, k) for k in ('_build_export', '_build_row_paint', '_field_map')}
captured = {}
def fake_export(_tid, b, _cur, locale=None):
    captured.update(b)
    return h, rows, m, False
V._build_export, V._build_row_paint, V._field_map = fake_export, (lambda *a, **k: None), (lambda _t: {})
try:
    state = {'tableId': 1, 'columns': [{'fieldId': 'field_1'}], 'hierarchy': {'parentFieldId': 'field_7', 'lead': 'level', 'open': []}}
    html = V._render_table({'id': 'w'}, state, {}, 'p')
finally:
    for k, v in real.items():
        setattr(V, k, v)
ok('PDF: the print state reaches the export', captured.get('hierarchy', {}).get('parentFieldId') == 'field_7')
ok('PDF: a child is indented inside the first data cell', 'padding-left:15px' in html and '>Child<' in html, html)
ok('PDF: the lead cell is not indented', '<td class="a-left">2</td>' in html or '>2</td>' in html, html)
ok('PDF: a root parent is bold and shaded', 'font-weight:600' in html and 'background:#f3f4f6' in html, html)

# ---- the record path: no client, so the config has to carry it -----------------------
class Ctx:
    fmap = {5: ('Link', 'link_row')}
    record = {'Link': [{'id': 1}]}
widget = {'id': 'w', 'type': 'linked', 'config': {'fieldId': 'field_5', 'envelope': {
    'shared': {'tableId': 77},
    'views': [{'viewId': 'v', 'type': 'table', 'typeConfig': {'colOrder': ['field_7'], 'hierarchy': {'parentFieldId': 'field_7', 'lead': 'outline'}}}]}}}
_real_fm = sys.modules['backend.pdf_record_synth']._field_map
sys.modules['backend.pdf_record_synth']._field_map = lambda _t: FMAP
try:
    st = _synth_linked_state(widget, Ctx())
finally:
    sys.modules['backend.pdf_record_synth']._field_map = _real_fm
ok('record path: an unmounted table still prints its tree', (st or {}).get('hierarchy', {}).get('parentFieldId') == 'field_7', st)
ok('record path: fully open, since no client holds open state', 'open' not in st['hierarchy'], st['hierarchy'])

cal_widget = {'id': 'w', 'type': 'linked', 'config': {'fieldId': 'field_5', 'envelope': {
    'shared': {'tableId': 77},
    'views': [{'viewId': 'v', 'type': 'calendar', 'typeConfig': {'dateFieldId': 'field_7', 'endFieldId': 'field_7',
                                                                'specialDays': {'tableId': 9, 'dateFieldId': 'field_1'}}}]}}}
sys.modules['backend.pdf_record_synth']._field_map = lambda _t: FMAP
try:
    st = _synth_linked_state(cal_widget, Ctx())
finally:
    sys.modules['backend.pdf_record_synth']._field_map = _real_fm
ok('record path: an unmounted calendar keeps its special days', (st or {}).get('calendar', {}).get('specialDays', {}).get('tableId') == 9, st)
ok('record path: and the end of a run', st['calendar'].get('endFieldId') == 'field_7', st['calendar'])

# ---- T2274: the family a viewer filter keeps ------------------------------------
P = 'Rodzic'
def _r(i, p):
    return {'id': i, P: ([] if p is None else [{'id': p, 'value': 'x'}])}
DB = {1: _r(1, None), 2: _r(2, 1), 3: _r(3, 2), 4: _r(4, 1), 5: _r(5, 4), 6: _r(6, None)}
calls = []
def _fetch(ids):
    calls.append(sorted(ids))
    return [DB[int(i)] for i in ids if int(i) in DB]
anc = T.ancestor_closure([DB[3], DB[6]], P, lambda r: r['id'], _fetch)
ok('closure: climbs to the root, one fetch per level', sorted(r['id'] for r in anc) == [1, 2] and calls == [['2'], ['1']], (anc, calls))
calls.clear()
anc = T.ancestor_closure([DB[3], DB[2]], P, lambda r: r['id'], _fetch)
ok('closure: a parent already present is not fetched again', [r['id'] for r in anc] == [1] and calls == [['1']], calls)
calls.clear()
CY = {10: _r(10, 11), 11: _r(11, 10)}
anc = T.ancestor_closure([CY[10]], P, lambda r: r['id'], lambda ids: [CY[int(i)] for i in ids])
ok('closure: a parent cycle terminates', [r['id'] for r in anc] == [11], anc)
rows = [DB[i] for i in (1, 2, 3, 4, 5, 6)]
order, path = T.family_order(list(range(6)), rows, P, lambda r: r['id'], lambda i: rows[i]['id'] in (3, 6))
ok('family order: hits + ancestors in table order', [rows[i]['id'] for i in order] == [1, 2, 3, 6], order)
ok('family order: non-matching ancestors are path rows', path == {'1', '2'}, path)
order, path = T.family_order(list(range(6)), rows, P, lambda r: r['id'], lambda i: rows[i]['id'] == 1)
ok('family order: upward only', [rows[i]['id'] for i in order] == [1] and not path, (order, path))
FM = {7: ('Rodzic', 'link_row'), 8: ('Name', 'text')}
fid = lambda s: int(s.replace('field_', '')) if s else None
ok('family config: off without the flag', T.family_config({'hierarchy': {'parentFieldId': 'field_7'}}, FM, fid) == (None, None))
ok('family config: title + base WHERE with it',
   T.family_config({'hierarchy': {'parentFieldId': 'field_7', 'family': True, 'baseFilters': 'x'}}, FM, fid) == ('Rodzic', 'x'))
_shown, meta, _lead = T.tree_plan({'hierarchy': {'parentFieldId': 'field_7'}, 'format': 'csv'}, rows, [0, 1, 2, 5], FM, fid, lambda r: r['id'], frozenset({'1', '2'}))
ok('plan: a path row is marked, and a FILE says so in the level column', meta['1'].get('path') and meta['1']['lead'] == '1 (path)' and not meta['3'].get('path') and meta['3']['lead'] == '3', meta)

print('\n%s' % ('%d failed' % fails if fails else 'all passed'))
sys.exit(1 if fails else 0)
