#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2411 p.3 -- the XLSX is a write-only workbook and still carries what the old one did:
real numbers and dates, text that starts with = as text, merged group rows, header style,
frozen header, widths, chip colours, subtotal/grand-total styling; a legacy scoped export
with a made-up widget id is counted, and refused once the switch is off or recordTableId is named.
  python3 backend/scripts/test_export_xlsx_writeonly.py
"""
import io, os, sys, datetime as dt
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from openpyxl import load_workbook                      # noqa: E402
from fastapi import HTTPException                       # noqa: E402
from backend import router_export as E                   # noqa: E402

PASS, FAIL = 0, []
def check(l, c, x=None):
    global PASS
    if c: PASS += 1
    else: FAIL.append(l + ('' if x is None else f' [{x}]'))

rows = [
    {'kind': 'group', 'cells': ['Group A', '', '', '']},
    {'kind': 'data', 'cells': ['=1+1', 5, '2026-12-17', True], 'chips': [None, None, None, None]},
    {'kind': 'data', 'cells': ['-5', -5, '2026-12-17T10:30:00Z', False], 'chips': [[('x', '#FF0000', '#FFFFFF')], None, None, None]},
    {'kind': 'subtotal', 'cells': ['', 0, '', '']},
    {'kind': 'grandtotal', 'cells': ['Total', 0, '', '']},
]
raw = E._write_xlsx(['Name', 'Qty', 'When', 'Ok'], rows, ['singlelinetextfield', 'numberfield', 'datefield', 'booleanfield'], 'Sheet: bad/name')
ws = load_workbook(io.BytesIO(raw)).active
check('sheet title cleaned', ws.title == 'Sheet  bad name', ws.title)
check('header text + bold', ws['A1'].value == 'Name' and ws['A1'].font.bold)
check('frozen header', ws.freeze_panes == 'A2')
check('group row merged', 'A2:D2' in {str(r) for r in ws.merged_cells.ranges}, ws.merged_cells.ranges)
check('= text stays text', ws['A3'].value == '=1+1' and ws['A3'].data_type == 's', (ws['A3'].value, ws['A3'].data_type))
check('"-5" text stays text, -5 number stays number', ws['A4'].value == '-5' and ws['B4'].value == -5 and ws['B4'].data_type == 'n')
check('date is a real date', isinstance(ws['C3'].value, dt.datetime) and ws['C3'].number_format == 'yyyy-mm-dd', (ws['C3'].value, ws['C3'].number_format))
check('datetime is a real datetime', ws['C4'].value == dt.datetime(2026, 12, 17, 10, 30), ws['C4'].value)
check('bool as Yes/No', ws['D3'].value == 'Yes' and ws['D4'].value == 'No')
check('chip fill and font', ws['A4'].fill.fgColor.rgb.endswith('FF0000') and ws['A4'].font.color.rgb.endswith('FFFFFF'))
check('grand total styled', ws['A6'].font.bold and ws['A6'].border.top.style == 'thin')
check('column width set', ws.column_dimensions['A'].width >= 8)

# legacy scoped export switch
import backend.bulk_guard as BG
E._perm_is_widget_accessible = lambda *a, **k: True
E._perm_resolve_op_context = lambda cur, page, wid, **k: ('scoped', None)
E.require_table_in_tenant = lambda *a: None
BG.create_open_without_widget = lambda cur: cur.get('open', False)
def code(body, cur, env=None):
    if env is None: os.environ.pop('EXPORT_LEGACY_SCOPED', None)
    else: os.environ['EXPORT_LEGACY_SCOPED'] = env
    try:
        E._build_export(5, dict(body, scopeRowIds=[1]), dict(cur, tenant_id='t'))
    except HTTPException as e: return e.status_code
    except Exception: return 'past-gate'
    return 200
user = {'open': False}
check('old tab (no recordTableId) is refused by default (T2455)', code({'widgetId': '__linked__', 'pageId': 'p'}, user) == 403)
check('...and passes, counted, with the switch on', code({'widgetId': '__linked__', 'pageId': 'p'}, user, '1') == 'past-gate')
check('made-up id WITH recordTableId -> 403 even with the switch on', code({'widgetId': '__linked__', 'pageId': 'p', 'recordTableId': '9'}, user, '1') == 403)
check('switch off -> old tab refused', code({'widgetId': '__linked__', 'pageId': 'p'}, user, '0') == 403)
check('owner/designer unaffected', code({'widgetId': '__linked__', 'pageId': 'p', 'recordTableId': '9'}, {'open': True}) == 'past-gate')

# T2448 p2: a drill-list export that names its host widget is judged by THAT widget's switch
_host = {'ok': True, 'resolves': True}
def _resolve(cur, page, wid, **k):
    if wid == '__linked__': return ('scoped', None)
    return ('widget', {'id': wid}) if _host['resolves'] else ('scoped', None)
def _resolve_t5(cur, page, wid, **k):   # the host widget shows table 5 (the exported one)
    if wid == '__linked__': return ('scoped', None)
    return ('widget', {'id': wid, 'tableId': 5}) if _host['resolves'] else ('scoped', None)
E._perm_resolve_op_context = _resolve_t5
E._perm_widget_op_allowed = lambda cur, w, op: _host['ok']
import backend.table_reach as TR
TR.unrestricted = lambda cur: False
TR._link_hop = lambda base, roles, tenant: {5} if 7 in base else set()
_host.update(ok=True, resolves=True)
check('host widget allows -> past the gate, no legacy needed', code({'widgetId': '__linked__', 'pageId': 'p', 'hostWidgetId': 'w1'}, user, '0') == 'past-gate')
_host.update(ok=False)
check('host widget forbids export -> 403', code({'widgetId': '__linked__', 'pageId': 'p', 'hostWidgetId': 'w1'}, user) == 403)
_host.update(ok=True, resolves=False)
check('host id that resolves nowhere falls back to the legacy rule (closed when switch is 0)', code({'widgetId': '__linked__', 'pageId': 'p', 'hostWidgetId': 'nope'}, user, '0') == 403)
# T2417 follow-up (release review): the host counts only for the table it shows or its card leads to,
# and only for the drill-list placeholder '__linked__'
_host.update(ok=True, resolves=True)
E._perm_resolve_op_context = _resolve      # host widget {'id': w1}: reads no table
check('host that does not lead to the exported table -> 403', code({'widgetId': '__linked__', 'pageId': 'p', 'hostWidgetId': 'w1'}, user, '0') == 403)
def _resolve_link(cur, page, wid, **k):   # host shows table 7, whose link field leads to 5
    if wid in ('__linked__', 'other'): return ('scoped', None)
    return ('widget', {'id': wid, 'tableId': 7})
E._perm_resolve_op_context = _resolve_link
check('host whose card links to the exported table -> past the gate', code({'widgetId': '__linked__', 'pageId': 'p', 'hostWidgetId': 'w1'}, user, '0') == 'past-gate')
check('hostWidgetId ignored unless widgetId is __linked__ (legacy rule, closed at 0)', code({'widgetId': 'other', 'pageId': 'p', 'hostWidgetId': 'w1'}, user, '0') == 403)
TR.unrestricted = lambda cur: True
E._perm_resolve_op_context = _resolve
check('owner/designer: host need not show the table', code({'widgetId': '__linked__', 'pageId': 'p', 'hostWidgetId': 'w1'}, user, '0') == 'past-gate')
print(f"{PASS} passed, {len(FAIL)} failed")
for f in FAIL: print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
