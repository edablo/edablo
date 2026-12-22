#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2426 -- what a role that is shut out of a page, section or widget gets anyway.

  python3 backend/scripts/test_page_gates_t2426.py
"""
import copy
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from fastapi import HTTPException                       # noqa: E402
from backend import page_role_strip as S               # noqa: E402
from backend import router_pageconfig as PC            # noqa: E402
from backend import table_reach as TR                  # noqa: E402
from backend import router_pdf as PDF                  # noqa: E402
from backend import router_builder as B                # noqa: E402
from backend import router_import_presets as IP        # noqa: E402
from backend import router_codes as C                  # noqa: E402
from backend import router_calc as CALC                # noqa: E402

PASS, FAIL = 0, []


def check(label, cond, extra=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(label + ('' if extra is None else f'  [{extra}]'))


def status(fn, *a, **kw):
    try:
        fn(*a, **kw)
        return 200
    except HTTPException as e:
        return e.status_code


# ── pieces of a served page config ──────────────────────────────────────────
def page():
    return {'_v': 3, 'pageId': 'p', 'views': [
        {'id': 'v1', 'sections': [
            {'id': 's_open', 'header': {}, 'body': {'kind': 'composer', 'layout': [
                {'id': 'w_open', 'type': 'text', 'config': {}},
                {'id': 'w_owner', 'type': 'text', 'config': {'ownerOnly': True}},
                {'id': 'w_r1', 'type': 'text', 'config': {'visibleTo': ['role1']}},
                {'id': 'w_r2', 'type': 'text', 'config': {'visibleTo': ['role2']}}]}},
            {'id': 's_owner', 'header': {'ownerOnly': True, 'title': 'Salaries'}, 'body': {'kind': 'composer', 'layout': []}},
            {'id': 's_fb', 'header': {}, 'body': {'kind': 'full_bleed', 'widget': {'id': 'w_fb', 'config': {'ownerOnly': True}}}}]},
        {'id': 'v2', 'ownerOnly': True, 'sections': []}]}


def ids(cfg):
    out = []
    for v in cfg['views']:
        out.append(v['id'])
        for s in v['sections']:
            out.append(s['id'])
            b = s['body']
            out += [w['id'] for w in b.get('layout', [])]
            if b.get('widget'):
                out.append(b['widget']['id'])
    return out


got = ids(S.strip_blocked_pieces(page(), {'role1'}))
check('role1 keeps the open and role1 pieces', 'w_open' in got and 'w_r1' in got, got)
check('...loses ownerOnly widget, role2 widget, ownerOnly section, ownerOnly view',
      not ({'w_owner', 'w_r2', 's_owner', 'v2'} & set(got)), got)
check('...full-bleed ownerOnly widget is emptied', 'w_fb' not in got and 's_fb' in got, got)
check('owner set keeps everything', len(ids(S.strip_blocked_pieces(page(), {'owner'}))) == len(ids(page())))
shut = page(); shut['views'] = [shut['views'][1]]
check('every view shut: 403', status(S.strip_blocked_pieces, shut, {'role1'}) == 403)
legacy = {'views': [{'layout': [{'id': 'x', 'ownerOnly': True}]}]}
check('non-v3 config passes through untouched', S.strip_blocked_pieces(copy.deepcopy(legacy), {'role1'}) == legacy)

# ── the page-config gate is table_reach's: ownerOnly honoured, unreadable refuses ──
FULL = {'sections': [{'id': 'a', 'ownerOnly': True, 'subs': [{'url': '/panel/secret'}]},
                     {'id': 'b', 'subs': [{'url': '/panel/open'}, {'url': '/panel/vis', 'visibleTo': ['role2']}]}]}
TR.sidebar_config = lambda tenant, ns=None: FULL
TR.unrestricted = lambda current: False
TR.gate_roles = lambda current: {'role1'}
TR.gate_namespace = lambda current: 'live'
user = {'tenant_id': 't'}
check('ownerOnly section: page blocked (the old copy said readable)', PC._nav_page_blocked('secret', user) is True)
check('open page: readable', PC._nav_page_blocked('open', user) is False)
check('visibleTo of another role: blocked', PC._nav_page_blocked('vis', user) is True)
check('page absent from the menu AND from disk: unchanged (a missing page is not an unlinked one)', PC._nav_page_blocked('x_draft', user) is False)

# ── PDF: a blocked page does not print, a shut section export does not either ──
TR.nav_page_blocked = lambda current, pid, unlinked_blocks=False: pid == 'secret'
PDF.interface_namespace = lambda current, draft: 'live'
check('pdf _load_page: blocked page is 403', status(PDF._load_page, 'secret', user) == 403)
import backend.permissions as P                          # noqa: E402
P.gate_roles = lambda current: {'role1'}
cfg = {'views': [{'sections': [{'id': 's1', 'header': {'pdf': {'enabled': True, 'ownerOnly': True}}},
                               {'id': 's2', 'header': {'pdf': {'enabled': True, 'visibleTo': []}}},
                               {'id': 's3', 'header': {}}]}]}
check('section export ownerOnly: 403', status(PDF._require_section_export, user, cfg, 's1') == 403)
check('section export open: ok', status(PDF._require_section_export, user, cfg, 's2') == 200)
check('section without pdf object: ok', status(PDF._require_section_export, user, cfg, 's3') == 200)
check('no sectionId: ok', status(PDF._require_section_export, user, cfg, None) == 200)

# ── builder is for designers ────────────────────────────────────────────────
B.can_design = lambda current: bool(current.get('designer'))
check('builder: ordinary role 403', status(B.kinds, {'designer': False}) == 403)
check('builder: validate 403 for ordinary role',
      status(B.validate, B.ValidateReq(kind='x', config=None), {'designer': False}) == 403)
check('builder: designer reaches the route', status(B.kinds, {'designer': True}) == 200)

# ── import presets ──────────────────────────────────────────────────────────
IP.require_table_in_tenant = lambda tid, t: None
IP.require_table_reachable = lambda cur, tid: (_ for _ in ()).throw(HTTPException(403, 'no way'))
check('presets list: unreachable table 403', status(IP.list_presets, 5, user) == 403)
check('presets schema: unreachable table 403', status(IP.import_field_schema, 5, user) == 403)
IP.require_table_reachable = lambda cur, tid: None
IP._load_presets = lambda t, tid: [{'id': 'a', 'columns': [{'field_key': 'field_1', 'header': 'A', 'index': 0},
                                                           {'field_key': 'field_2', 'header': 'Pay', 'index': 1}],
                                    'defaults': {'field_2': 100, 'field_1': 'x'}}]
IP.blocked_cols_for_request = lambda cur, tid: {'field_2'}
import json                                              # noqa: E402
out = json.loads(IP.list_presets(5, user).body)['presets'][0]
check('presets: the blocked field leaves columns and defaults',
      [c['field_key'] for c in out['columns']] == ['field_1'] and out['defaults'] == {'field_1': 'x'}, out)

# ── caps ────────────────────────────────────────────────────────────────────
check('codes: a huge text is cut, the item survives', len(C.CodeItem(text='x' * 10 ** 6).text) == C.MAX_TEXT + 1)
try:
    CALC.CalcBody(inputs={str(i): 1 for i in range(CALC.MAX_INPUTS_BODY + 1)})
    check('calc: too many inputs refused at parse', False)
except Exception:
    check('calc: too many inputs refused at parse', True)

print(f'{PASS} passed, {len(FAIL)} failed')
for f in FAIL:
    print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
