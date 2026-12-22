#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2493 (Gemini re-audit, R2-65/69/72/73/76/79): a print state says what the reader was
LOOKING AT; what the widget IS comes from its setup.

Everything runs through the entry points a request reaches (render_widget, the drill,
widget and record builders). The painters' data calls are replaced by recorders, so the
assertion is always "which table / widget / view did the server act on".

    python3 backend/scripts/test_pdf_state_scope.py
"""
import json
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from fastapi import HTTPException
    from fastapi.responses import JSONResponse
    from backend import (pdf_data, pdf_form, pdf_record, pdf_render as R, pdf_special_days,
                         pdf_widget as W, router_baserow, router_pivot, router_stat,
                         tenant_context)
except Exception as e:   # noqa: BLE001
    skip_import("test_pdf_state_scope", e)

passed = failed = 0


def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond)
    failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)[:300]) if (extra and not cond) else ""))


CUR = {'tenant_id': 't1', 'user': {'id': 1, 'role': 'owner', 'roles': ['owner']}, 'user_id': 1}
seen = []


def fake_export(tid, body, current, locale=None):
    seen.append({'tid': int(tid), 'wid': body.get('widgetId'), 'page': body.get('pageId'), 'rec': body.get('recordTableId')})
    return ['A'], [{'kind': 'data', 'rowid': 1, 'cells': ['x'], 'chips': [None]}], ['textfield'], False


def tenant_gate(tid, tenant):
    if int(tid) >= 900:
        raise HTTPException(404, 'Table not found')


fmap_reads = []


def fake_fmap(tid):
    fmap_reads.append(int(tid))
    return {1: ('A', 'textfield'), 2: ('Pic', 'filefield'), 5: ('Link', 'linkrowfield'), 7: ('Sig', 'filefield')}


for mod in (pdf_data, pdf_special_days, pdf_form, pdf_record, W, R, sys.modules['backend.pdf_views']):
    if hasattr(mod, '_field_map'):
        mod._field_map = fake_fmap
    if hasattr(mod, '_build_export'):
        mod._build_export = fake_export
    if hasattr(mod, 'require_table_in_tenant'):
        mod.require_table_in_tenant = tenant_gate
tenant_context.require_table_in_tenant = tenant_gate
sys.modules['backend.pdf_paint']._build_row_paint = W._build_row_paint = lambda *a, **k: None
sys.modules['backend.pdf_views']._build_row_paint = lambda *a, **k: None
sys.modules['backend.pdf_views']._raw_cells = lambda *a, **k: {}
photo = []
W._photo_map = lambda tid, fid, *a, **k: photo.append((tid, fid)) or {}


def data(views, table=10, wid='w1', wtype='data', **cfg):
    return {'id': wid, 'type': wtype, 'shared': {'tableId': table}, 'views': views, 'config': cfg}


def paint(w, st):
    seen.clear(), photo.clear()
    try:
        return W.render_widget(w, {'w1': st}, CUR, 'p1')
    except Exception as exc:   # noqa: BLE001 -- the assertion reads it
        return 'RAISED %s: %s' % (type(exc).__name__, exc)


TBL = [{'viewId': 'v1', 'type': 'table', 'typeConfig': {}}]
LIST = [{'viewId': 'v1', 'type': 'list', 'typeConfig': {'photoFieldId': 'field_2'}}]
cols = [{'fieldId': 'field_1'}]

# 1. table
paint(data(TBL), {'kind': 'view', 'viewType': 'table', 'tableId': 10, 'columns': cols})
ok('the widget prints its own table', [s['tid'] for s in seen] == [10], seen)
for t in (11, '11', 999, 'x'):
    h = paint(data(TBL), {'kind': 'view', 'viewType': 'table', 'tableId': t, 'columns': cols})
    ok('table %r from the browser is never read' % (t,), not seen and 'Not printed' in h, (seen, h))
h = paint(data(LIST), {'kind': 'view', 'viewType': 'list', 'tableId': 11, 'fieldIds': ['field_1'], 'card': {}})
ok('nor through a card view', not seen and 'Not printed' in h, (seen, h))
paint(data(TBL), {'kind': 'view', 'viewType': 'table', 'tableId': 10, 'columns': cols, 'actionWidgetId': 'w_other', 'pageId': 'p9', 'widgetId': 'w_other'})
ok('rows are read on behalf of THIS widget and page', seen and seen[0]['wid'] == 'w1' and seen[0]['page'] == 'p1', seen)

# 2. view kinds
h = paint(data(TBL), {'kind': 'view', 'viewType': 'kanban', 'tableId': 10, 'fieldIds': ['field_1'], 'kanban': {}})
ok('a view the widget does not have is refused', not seen and 'Not printed' in h, (seen, h))
h = paint(data(TBL), {'kind': 'scheduler', 'tableId': 10, 'scheduler': {'lanes': [{'key': 'a', 'label': 'FORGED'}]}})
ok('an instrument the widget does not have is refused', 'FORGED' not in h, h)
h = paint(data(TBL), {'kind': 'view', 'viewType': 'prodtree', 'tableId': 10, 'prodtree': {'groups': [{'name': 'FORGED'}]}})
ok('a snapshot-painted view the widget does not have is refused', 'FORGED' not in h, h)

# 3. what is setup inside a state
paint(data(LIST), {'kind': 'view', 'viewType': 'list', 'tableId': 10, 'fieldIds': ['field_1'], 'card': {'photoFieldId': 'field_2'}})
ok('the card photo of the setup prints', photo == [(10, 'field_2')], photo)
paint(data(LIST), {'kind': 'view', 'viewType': 'list', 'tableId': 10, 'fieldIds': ['field_1'], 'card': {'photoFieldId': 'field_7'}})
ok('another picture column does not', photo == [], photo)
CAL = [{'viewId': 'v1', 'type': 'calendar', 'typeConfig': {'dateFieldId': 'field_1', 'labelImageFieldId': 'field_2', 'specialDays': {'tableId': 20, 'dateFieldId': 'field_1'}}}]
marks = []
W.special_day_marks = lambda cfg, *a, **k: marks.append(cfg) or ({}, '')
real_cal, W._render_calendar = W._render_calendar, lambda rows, cal, **k: ((k.get('special') or (lambda a, b: None))('2026-01-01', '2026-01-31'), json.dumps(cal))[1]
cal_state = lambda **c: {'kind': 'view', 'viewType': 'calendar', 'tableId': 10, 'fieldIds': ['field_1'], 'calendar': c}
paint(data(CAL), cal_state(specialDays={'tableId': 20, 'dateFieldId': 'field_9', 'color': '#ff0000'}))
ok('special days read the table AND the fields of the setup', marks and marks[0].get('dateFieldId') == 'field_1' and marks[0].get('color') == '#ff0000', marks)
marks.clear()
paint(data(CAL), cal_state(specialDays={'tableId': 21, 'dateFieldId': 'field_1'}))
ok('special days of another table are dropped', not marks, marks)
h = paint(data(CAL), cal_state(labelImageFieldId='field_7'))
ok('a label picture column outside the setup is dropped', 'field_7' not in h, h)
W._render_calendar = real_cal
sheet = []
W.render_labels = lambda rows, cfg=None: sheet.append(cfg) or '<labels/>'
lab = {'kind': 'view', 'viewType': 'table', 'tableId': 10, 'columns': cols, 'fieldIds': ['field_1'], 'labels': {'on': True, 'codeFieldId': 'field_1'}}
h = paint(data(TBL), lab)
ok('label sheets the designer did not turn on print the view', not sheet and '<table' in h, (sheet, h[:80]))
h = paint(data([{'viewId': 'v1', 'type': 'table', 'typeConfig': {'pdf': {'labels': {'enabled': True}}}}]), lab)
ok('label sheets the designer turned on print', h.endswith('<labels/>'), h[:80])
for junk in ('x', 5, ['a']):
    h = paint(data(LIST), {'kind': 'view', 'viewType': 'list', 'tableId': 10, 'fieldIds': ['field_1'], 'card': junk if junk != ['a'] else None, 'labels': junk if junk != ['a'] else None})
    ok('a %s where an object belongs does not break the page' % type(junk).__name__, not h.startswith('RAISED'), h)

# 4. order of checks: the tenant comes before the schema
fmap_reads.clear()
try:
    pdf_data._view_rows({'tableId': 999, 'fieldIds': ['field_1']}, CUR, 'p1', 'w1')
    ok('_view_rows refuses a table of another tenant', False)
except HTTPException:
    ok('_view_rows refuses before it reads the schema', 999 not in fmap_reads, fmap_reads)
fmap_reads.clear()
pdf_special_days.special_day_marks({'tableId': 999, 'dateFieldId': 'field_1'}, '2026-01-01', '2026-01-31', CUR, 'p1', 'w1')
ok('special_day_marks refuses before it reads the schema', 999 not in fmap_reads, fmap_reads)

# 5. pivot, stat, wizard
piv = []
router_pivot._pivot_aggregate = lambda tid, body, cur, loc: piv.append((tid, body.get('pageId'), body.get('widgetId'))) or (_ for _ in ()).throw(RuntimeError('relation "secret_table" does not exist'))
h = paint(data([], wtype='pivot', tableId=10), {'viewType': 'pivot', 'tableId': 10, 'body': {'pageId': 'p9', 'widgetId': 'w9', 'tableId': 77, 'rows': {}}})
ok('the pivot asks for its own table, page and widget', piv == [('10', 'p1', 'w1')], piv)
ok('a pivot error does not print its text', 'secret_table' not in h, h)
stat, multi = [], []
router_stat.get_stat = lambda **k: stat.append(k) or JSONResponse({'value': 7})
router_stat.get_stat_multi = lambda body, current: multi.append(body) or JSONResponse({'value': 9})
tile = {'id': 'w1', 'type': 'stat', 'config': {'tableId': '10', 'aggregation': 'sum', 'field': 'field_1'}}
paint(tile, {'kind': 'stat', 'mode': 'single', 'query': {'tableId': '11', 'aggregation': 'max', 'field': 'field_9', 'where': '(x,eq,1)', 'hostTable': '12', 'hostRow': '3', 'linkField': 'field_5'}})
s = stat[-1] if stat else {}
ok('a stat tile asks for the table, field and function of its setup', (s.get('tableId'), s.get('aggregation'), s.get('field')) == ('10', 'sum', 'field_1'), s)
ok('...drops a condition written for another table, and any record of the browser', not s.get('where') and s.get('hostTable') is None, s)
paint(tile, {'kind': 'stat', 'mode': 'single', 'query': {'tableId': '10', 'aggregation': 'sum', 'field': 'field_1', 'where': '(x,eq,1)', 'filters': '{"conditions": []}'}})
ok('...and keeps the condition on screen for its own table', stat[-1].get('where') == '(x,eq,1)' and stat[-1].get('filters') == '{"conditions": []}', stat[-1])
paint(tile, {'kind': 'stat', 'mode': 'multi', 'query': {'sources': {'A': {'tableId': 11, 'fn': 'max', 'field': 'field_9'}}, 'formula': 'A*1000'}})
ok('a single tile cannot be turned into a formula over other tables', not multi, multi)
mt = {'id': 'w1', 'type': 'stat', 'config': {'multiAgg': {'formula': 'A-B', 'sources': {'A': {'tableId': 10, 'fn': 'sum', 'field': 'field_1'}, 'B': {'tableId': 20, 'fn': 'count_records'}}}}}
paint(mt, {'kind': 'stat', 'mode': 'multi', 'query': {'formula': 'A+B', 'sources': {'A': {'tableId': 10, 'fn': 'max', 'field': 'field_9', 'where': '(y,eq,2)'}, 'C': {'tableId': 30}}}})
m = multi[-1] if multi else {}
ok('a formula tile keeps its own formula, sources and fields', m.get('formula') == 'A-B' and sorted(m.get('sources') or {}) == ['A', 'B'] and m['sources']['A']['field'] == 'field_1' and m['sources']['A']['where'] == '(y,eq,2)', m)
picked = []
pdf_form.pick_form = lambda cfg, fid: picked.append(fid)
pdf_form.normalize_record_forms = lambda cfg, tid: picked.append(tid) or {}
wz = {'id': 'w1', 'type': 'wizard', 'config': {'tableId': 10, 'formId': 'f_mine'}}
pdf_form._render_wizard(wz, {'kind': 'wizard', 'tableId': 11, 'formId': 'f_other', 'step': 0, 'draft': {}}, CUR, 'p1')
ok('the wizard prints the table and form of its setup', picked == [10, 'f_mine'], picked)

# 6. beta label: escaped once
h = paint(data(TBL), {'kind': 'beta', 'label': 'A & B <i>' + 'x' * 5000})
ok('the beta label is escaped once and cut', 'A &amp; B &lt;i&gt;' in h and '&amp;amp;' not in h and len(h) < 400, h[:200])

# 7. sections: Print off, and the page's own condition
def page(header, w):
    return {'views': [{'id': 'v', 'sections': [{'id': 's1', 'header': header, 'body': {'layout': [w]}}]}]}


R._perm_is_widget_accessible = lambda *a, **k: True
txt = {'id': 'w1', 'type': 'text', 'config': {'title': 'T', 'html': '<p>SECRET</p>'}}


def build(fn, *a, **k):
    try:
        return fn(*a, **k)[0]
    except ValueError as exc:
        return '!' + str(exc)


ok('a widget of a printing section prints', 'SECRET' in build(R.build_widget_documents, page({}, txt), 'p1', 'w1', CUR))
ok('a widget of a section with Print off does not', 'SECRET' not in build(R.build_widget_documents, page({'print': False}, txt), 'p1', 'w1', CUR))
own = {**txt, 'config': {**txt['config'], 'pdf': {'enabled': True}}}
ok('...unless its own PDF button is switched on', 'SECRET' in build(R.build_widget_documents, page({'print': False}, own), 'p1', 'w1', CUR))
ok('the drill list keeps its own switch', 'excluded' not in build(R.build_drill_documents, page({'print': False}, txt), 'p1', 'w1', '10', CUR))
hidden = {'visibleWhen': {'source': 'stat'}}
pdf_record._stat_section_condition = lambda *a, **k: False
ok('a widget of a section its condition hides does not', build(R.build_widget_documents, page(hidden, own), 'p1', 'w1', CUR).startswith('!'))
ok('nor does its drill', build(R.build_drill_documents, page(hidden, own), 'p1', 'w1', '10', CUR).startswith('!'))

# 8. record card: the host table travels, the signature of a hidden field says nothing
layouts = {'layouts': [{'layoutId': 'l1', 'sections': [{'id': 's1', 'header': {}, 'body': {'grid': [{'i': 'k1'}], 'widgets': {'k1': None}}}]}]}
linked = {'id': 'k1', 'type': 'linked', 'config': {'fieldId': 'field_5', 'envelope': {'shared': {'tableId': 10}, 'views': TBL}}}
ctx = pdf_record._RecordCtx(30, 4, {'Id': 4, 'Link': [{'id': 1}]}, fake_fmap(30), {'k1': {'kind': 'view', 'viewType': 'table', 'tableId': 10, 'columns': cols, 'scopeRowIds': [1]}}, CUR)
seen.clear()
pdf_record._render_record_widget(linked, ctx, None)
ok('a linked list names its card to the export gate', seen and seen[0].get('rec') == 30 and seen[0]['wid'] == 'k1', seen)
seen.clear()
paint(data(TBL), {'kind': 'view', 'viewType': 'table', 'tableId': 10, 'columns': cols})
ok('...and nothing of it stays for the next page widget', seen and seen[0].get('rec') is None, seen)
stat.clear()
router_stat._record_scope_ids = lambda t, r, f, cur=None: (10, {1})
rs = {'id': 'k2', 'type': 'stat', 'config': {'fieldId': 'field_5', 'stat': {'aggregation': 'sum', 'field': 'field_1', 'title': 'Linked total'}}}
ctx.states = {'k2': {'kind': 'stat', 'mode': 'single', 'query': {'tableId': 11, 'aggregation': 'count_records', 'hostTable': 30, 'hostRow': 99, 'linkField': 'field_5'}}}
h = pdf_record._render_record_widget(rs, ctx, None)
s = stat[-1] if stat else {}
ok('a tile on a record card counts the rows of THIS record', (s.get('hostTable'), s.get('hostRow'), s.get('linkField'), s.get('tableId')) == ('30', '4', 'field_5', '10'), s)
ctx.states = {}
h = pdf_record._render_record_widget(rs, ctx, None)
ok('...also when it was never open on screen', '>7<' in h, h)
sig = {'id': 'k3', 'type': 'signature', 'config': {'fieldId': 'field_7'}}
ok('a signature field hidden from the role prints nothing', pdf_record._render_signature(sig, ctx) == '', pdf_record._render_signature(sig, ctx))
stg = {'id': 'k4', 'type': 'stages', 'config': {'fieldId': 'field_1'}}
ok('stages of a hidden field print nothing (T2460)', pdf_record._render_stages(stg, ctx) == '')

# 9. master-detail: setup's layout, and an end to the chain
import tempfile  # noqa: E402
import backend.permissions as P  # noqa: E402
import backend.tenant_paths as TP  # noqa: E402
tmp = tempfile.mkdtemp(prefix='t2493_')
md_view = [{'viewId': 'm', 'type': 'master_detail', 'typeConfig': {'recordLayoutId': 'l1'}}]
inner = {'type': 'linked', 'config': {'fieldId': 'field_5', 'envelope': {'shared': {'tableId': 10}, 'views': md_view}}}
card = lambda lid, html, extra=None: {'layoutId': lid, 'name': lid, 'sections': [{'id': 's', 'header': {'title': html}, 'body': {
    'grid': [{'i': 'k1', 'x': 0, 'y': 0, 'w': 12, 'h': 2}, {'i': 'k9', 'x': 0, 'y': 3, 'w': 12, 'h': 2}],
    'widgets': {'k9': {'type': 'text', 'config': {'html': '<p>%s</p>' % html}}, **(extra or {})}}}]}
json.dump({'layouts': [card('l1', 'MINE', {'k1': inner}), card('l2', 'OTHER')]}, open(os.path.join(tmp, '10.json'), 'w'))
TP.record_layouts_dir = lambda *a, **k: tmp
P.interface_namespace = lambda *a, **k: 'live'
row_calls = []


def fake_rows(**k):
    row_calls.append((k.get('table_id'), k.get('widgetId')))
    if len(row_calls) > 40:
        raise RecursionError('no end')
    return JSONResponse({'list': [{'Id': 1, 'A': 'x', 'Link': [{'id': 1}]}]})


router_baserow.get_table_data = fake_rows
md_state = {'kind': 'view', 'viewType': 'master_detail', 'tableId': 10, 'selectedRowId': 1, 'recordLayoutId': 'l2'}
md = {'id': 'w1', 'type': 'master_detail', 'config': {'recordLayoutId': 'l1', 'envelope': {'shared': {'tableId': 10}, 'views': LIST}}}
pdf_data._PAGE_STATES.set({'k1': dict(md_state)})
h = paint(md, md_state)
ok('a master-detail prints the layout of its setup', 'MINE' in h and 'OTHER' not in h, h[:300])
ok('its row is read on behalf of the widget', row_calls and row_calls[0] == ('10', 'w1'), row_calls[:2])
ok('a card inside a card stops after two levels, and says so', len(row_calls) <= 3 and 'record inside a record' in h, (len(row_calls), h[-200:]))
row_calls.clear()
ok('a table widget cannot be turned into a master-detail', not row_calls and 'MINE' not in paint(data(TBL), md_state) and not row_calls, row_calls)

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
