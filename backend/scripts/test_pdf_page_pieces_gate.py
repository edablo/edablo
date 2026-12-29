#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2460 (R2-15) -- what a role may not see or export does not reach a page PDF.

  * viewId of an ownerOnly view is refused (it printed the view's name and headings);
  * printing the WHOLE page leaves out a section whose header.pdf is shut to the role
    (only a request naming the section was refused, T2426);
  * /api/pdf/widget asks the export switch of the view on screen, not of the default one.

  python3 backend/scripts/test_pdf_page_pieces_gate.py
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from fastapi import HTTPException                       # noqa: E402
from backend import permissions as P                    # noqa: E402
from backend import router_pdf as PDF                   # noqa: E402
from backend import table_reach as TR                   # noqa: E402

PASS, FAIL = 0, []


def check(label, cond, extra=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(label + ('' if extra is None else f'  [{extra}]'))


def sec(sid, title, **hdr):
    return {'id': sid, 'header': {'title': title, **hdr}, 'body': {'kind': 'composer', 'layout': [
        {'id': 'w_' + sid, 'type': 'text', 'x': 0, 'y': 0, 'w': 24, 'h': 4, 'config': {'content': 'body ' + title}}]}}


GRID = {'id': 'w_grid', 'type': 'data', '_v': 2, 'shared': {'databaseId': 'baserow', 'tableId': None}, 'x': 0, 'y': 0, 'w': 24, 'h': 4,
        'viewAccess': {'defaultViewId': 'a'}, 'views': [
            {'viewId': 'a', 'type': 'table', 'typeConfig': {}},
            {'viewId': 'b', 'type': 'table', 'typeConfig': {'pdf': {'enabled': True, 'ownerOnly': True}}}]}
PAGE = {'_v': 3, '_gridRes': 2, 'pageId': 'p', 'views': [
    {'id': 'v1', 'label': 'Open', 'sections': [
        sec('s1', 'Public part'), sec('s2', 'Margins', pdf={'enabled': True, 'ownerOnly': True}),
        {'id': 's3', 'header': {}, 'body': {'kind': 'composer', 'layout': [GRID]}}]},
    {'id': 'v2', 'label': 'Board only', 'ownerOnly': True, 'sections': [sec('s9', 'Salaries')]}]}
fd, PATH = tempfile.mkstemp(suffix='.json')
os.write(fd, json.dumps(PAGE).encode()); os.close(fd)

ROLES = {'role1'}
for m in (P, TR):
    m.gate_roles = lambda current: set(ROLES)
P.preview_roles = lambda current: set(ROLES)
TR.unrestricted = lambda current: 'owner' in ROLES
TR.nav_page_blocked = lambda *a, **k: False
PDF.interface_namespace = lambda current, draft: 'live'
PDF._page_config_path = lambda *a: PATH
PDF.is_available = lambda: True
from backend import pdf_render as R                     # noqa: E402
R._perm_is_widget_accessible = lambda *a, **k: True
R._page_widget_visible = lambda *a, **k: True
R._page_section_visible = lambda *a, **k: True
HTML = []
PDF.html_to_pdf = lambda html, header, footer, **kw: HTML.append(html + header) or b'%PDF'


class Req:
    headers = {}


def call(fn, **body):
    HTML.clear()
    try:
        fn(Req(), {'pageId': 'p', **body}, {'tenant_id': 't', 'user': {'roles': list(ROLES)}, 'session': {}})
        return 200, HTML[-1]
    except HTTPException as e:
        return e.status_code, str(e.detail)


s, h = call(PDF.pdf_page, viewId='v2')
check('viewId of an ownerOnly view: 403', s == 403, (s, 'Salaries' in h, 'Board only' in h))
check('...and the refusal does not name it', 'Board only' not in h and 'Salaries' not in h)
s, h = call(PDF.pdf_page)
check('whole page: prints, the open section is there', s == 200 and 'Public part' in h, s)
check('...the section whose export is shut to the role is left out', 'Margins' not in h)
check('naming that section is still 403 (T2426)', call(PDF.pdf_page, sectionId='s2')[0] == 403)
check('widget export on its open default view: 200', call(PDF.pdf_widget, widgetId='w_grid')[0] == 200, call(PDF.pdf_widget, widgetId='w_grid'))
st = {'w_grid': {'viewId': 'b', 'viewType': 'table'}}
s, h = call(PDF.pdf_widget, widgetId='w_grid', widgetStates=st)
check('widget export on the view whose export is ownerOnly: 403', s == 403, s)
check('a widget of the ownerOnly view is not found', call(PDF.pdf_widget, widgetId='w_s9')[0] == 404, call(PDF.pdf_widget, widgetId='w_s9')[0])

ROLES = {'owner'}
s, h = call(PDF.pdf_page, viewId='v2')
check('CONTROL the owner prints the ownerOnly view', s == 200 and 'Salaries' in h, s)
s, h = call(PDF.pdf_page)
check('CONTROL the owner prints every section', s == 200 and 'Margins' in h and 'Public part' in h, s)
check('CONTROL the owner exports either view', call(PDF.pdf_widget, widgetId='w_grid', widgetStates=st)[0] == 200)

# T2678: the whole-page button and the two record buttons carry the same gate
ROLES = {'role1'}
OWNERS = {'enabled': True, 'ownerOnly': True}
s, h = call(PDF.pdf_page)
check('whole page without a button gate still prints', s == 200, s)
json.dump(dict(PAGE, views=[dict(PAGE['views'][0], pdf=OWNERS)] + PAGE['views'][1:]), open(PATH, 'w'))
check('whole page whose button is shut to the role: 403', call(PDF.pdf_page)[0] == 403)
check('...by viewId too', call(PDF.pdf_page, viewId='v1')[0] == 403)
check('...its open section keeps its own button', call(PDF.pdf_page, sectionId='s1')[0] == 200)
ROLES = {'owner'}
check('CONTROL the owner prints it', call(PDF.pdf_page)[0] == 200)
ROLES = {'role1'}
LAYOUT = {'layoutId': 'L', 'toolbarConfig': {'pdf': OWNERS},
          'sections': [{'id': 'r1', 'header': {'pdf': OWNERS}}, {'id': 'r2', 'header': {}}]}
PDF._load_record_layout = lambda *a: (5, LAYOUT)
PDF.is_available = lambda: False                       # 503 = the gates let it through
rec = {'tableId': 5, 'rowId': 1, 'layoutId': 'L'}
check('record button shut to the role: 403', call(PDF.pdf_record, **rec)[0] == 403)
check('record section button shut to the role: 403', call(PDF.pdf_record, sectionId='r1', **rec)[0] == 403)
check('record section without a gate passes', call(PDF.pdf_record, sectionId='r2', **rec)[0] == 503)
ROLES = {'owner'}
check('CONTROL the owner passes the record button', call(PDF.pdf_record, **rec)[0] == 503)

os.remove(PATH)
print(f'{PASS} passed, {len(FAIL)} failed')
for f in FAIL:
    print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
