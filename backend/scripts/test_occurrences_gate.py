#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_occurrences_gate.py
# T230 S1 -- occurrences extraction + role gates, stdlib-pure (no DB, no env):
# locks the fail-closed contract of backend/occurrences.py against synthetic
# v3 and legacy configs. Run from repo root:
#   python3 backend/scripts/test_occurrences_gate.py
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.occurrences import (            # noqa: E402
    occurrences_from_config, menu_pages_for_roles, _filter_active,
)

FAILS = []


def check(name, cond):
    print(('PASS ' if cond else 'FAIL ') + name)
    if not cond:
        FAILS.append(name)


def _v3(sections):
    return {'_v': 3, 'views': [{'sections': sections}]}


def _sec(widgets, header=None, sec_id='s1', kind='composer'):
    body = ({'kind': 'full_bleed', 'widget': widgets[0]}
            if kind == 'full_bleed' else {'kind': 'composer', 'layout': widgets})
    return {'id': sec_id, 'header': (header or {'title': 'Sec'}), 'body': body}


def _w(wid, table_id, perms=None, dev_filter=None, label='Widget', vtype='table'):
    return {
        'id': wid, 'type': 'data', '_v': 2,
        'shared': {'tableId': table_id,
                   'developerFilter': dev_filter or {'logic': 'and', 'conditions': []},
                   'permissions': perms or {}},
        'views': [{'viewId': 'v1', 'name': label, 'type': vtype}],
        'config': {'label': label},
    }


ANY = {'role1'}
OWNER = {'owner'}

# 1. basic match: widget on the target table is found; other table is not
cfg = _v3([_sec([_w('w1', 865), _w('w2', 861)])])
occ = occurrences_from_config(cfg, 865, ANY)
check('match: exactly one occurrence for table 865', len(occ) == 1 and occ[0]['widgetId'] == 'w1')
check('match: table id compared numerically ("865" == 865)',
      len(occurrences_from_config(_v3([_sec([_w('w3', '865')])]), 865, ANY)) == 1)

# 2. widget ownerOnly -> hidden for role1, visible for owner
cfg = _v3([_sec([_w('w1', 865, perms={'ownerOnly': True})])])
check('ownerOnly widget: hidden for role1', occurrences_from_config(cfg, 865, ANY) == [])
check('ownerOnly widget: visible for owner', len(occurrences_from_config(cfg, 865, OWNER)) == 1)

# 3. widget visibleTo any-overlap
cfg = _v3([_sec([_w('w1', 865, perms={'visibleTo': ['role2', 'role3']})])])
check('visibleTo widget: disjoint roles hidden', occurrences_from_config(cfg, 865, ANY) == [])
check('visibleTo widget: overlapping role visible',
      len(occurrences_from_config(cfg, 865, {'role1', 'role3'})) == 1)

# 4. v3 section-header gate cascades (fail-closed on the whole section)
cfg = _v3([_sec([_w('w1', 865)], header={'title': 'X', 'ownerOnly': True})])
check('section ownerOnly: hidden for role1', occurrences_from_config(cfg, 865, ANY) == [])
check('section ownerOnly: visible for owner', len(occurrences_from_config(cfg, 865, OWNER)) == 1)

# 5. full_bleed body shape
cfg = _v3([_sec([_w('w1', 865)], kind='full_bleed')])
check('full_bleed widget found', len(occurrences_from_config(cfg, 865, ANY)) == 1)

# 6. hasFilter flag: empty seed filter is NOT active; a real condition is
empty = {'logic': 'and', 'conditions': []}
real = {'logic': 'and', 'conditions': [{'fieldId': 'field_1', 'op': 'eq', 'value': 'x'}]}
check('_filter_active: empty seed false', _filter_active(empty) is False)
check('_filter_active: real condition true', _filter_active(real) is True)
check('_filter_active: nested group true',
      _filter_active({'logic': 'or', 'conditions': [{'logic': 'and', 'conditions': [{'fieldId': 'f'}]}]}) is True)
occ = occurrences_from_config(_v3([_sec([_w('w1', 865, dev_filter=real)])]), 865, ANY)
check('occurrence carries hasFilter', occ and occ[0]['hasFilter'] is True)

# 7. flat/stat widget: config.tableId path
cfg = _v3([_sec([{'id': 'st1', 'type': 'stat', 'config': {'tableId': 865, 'label': 'Sum'}}])])
occ = occurrences_from_config(cfg, 865, ANY)
check('stat widget via config.tableId found', len(occ) == 1 and occ[0]['viewTypes'] == ['stat'])

# 8. legacy v2 page: governing section_header gate applies
legacy = {'views': [{'layout': [
    {'id': 'sh', 'type': 'section_header', 'y': 0, 'x': 0, 'config': {'ownerOnly': True}},
    dict(_w('w1', 865), y=1, x=0),
]}]}
check('legacy: governed widget hidden for role1', occurrences_from_config(legacy, 865, ANY) == [])
check('legacy: governed widget visible for owner', len(occurrences_from_config(legacy, 865, OWNER)) == 1)

# 9. sidebar menu gating (hidden + visibleTo, owner bypass, url fallback)
full = {'sections': [
    {'id': 'ops', 'label': 'Operations', 'subs': [
        {'id': 'orders', 'label': 'Orders'},
        {'id': 'hrpage', 'label': 'HR', 'visibleTo': ['role9']},
        {'id': 'ghost', 'label': 'Ghost', 'hidden': True},
    ]},
    {'id': 'sec2', 'label': 'Hidden sec', 'hidden': True, 'subs': [{'id': 'p2', 'label': 'P2'}]},
    {'id': 'sec3', 'label': 'Mgmt', 'visibleTo': ['role9'], 'subs': [{'id': 'p3', 'label': 'P3'}]},
]}
pages = menu_pages_for_roles(full, ANY)
check('menu: visible page listed with url fallback',
      any(p['pageId'] == 'orders' and p['url'] == '/orders' for p in pages))
check('menu: visibleTo-disjoint page excluded', all(p['pageId'] != 'hrpage' for p in pages))
check('menu: hidden sub excluded', all(p['pageId'] != 'ghost' for p in pages))
check('menu: hidden section excluded entirely', all(p['pageId'] != 'p2' for p in pages))
check('menu: visibleTo section excluded for disjoint roles', all(p['pageId'] != 'p3' for p in pages))
check('menu: owner sees everything not hidden',
      {p['pageId'] for p in menu_pages_for_roles(full, OWNER)} == {'orders', 'hrpage', 'p3'})

# 9b. T700: master-detail nests its envelope under config.envelope — its table
# is one level deeper, and missing it made every such placement invisible.
md = {'id': 'wmd', 'type': 'master_detail', 'config': {'envelope': {
    '_v': 2, 'type': 'data',
    'shared': {'tableId': 865, 'developerFilter': {'logic': 'and', 'conditions': []}},
    'views': [{'viewId': 'default', 'name': 'Cards', 'type': 'list'}],
}}}
occ = occurrences_from_config(_v3([_sec([md])]), 865, ANY)
check('master-detail: nested envelope table found', len(occ) == 1 and occ[0]['widgetId'] == 'wmd')
check('master-detail: view type read from the nested envelope',
      occ and occ[0]['viewTypes'] == ['list'] and occ[0]['widgetLabel'] == 'Cards')
check('master-detail: other table still not matched',
      occurrences_from_config(_v3([_sec([md])]), 861, ANY) == [])
md_owner = {**md, 'config': {**md['config'], 'ownerOnly': True}}
check('master-detail: flat config perms still gate it (same rule as the canvas)',
      occurrences_from_config(_v3([_sec([md_owner])]), 865, ANY) == []
      and len(occurrences_from_config(_v3([_sec([md_owner])]), 865, OWNER)) == 1)
mdf = {'id': 'wmdf', 'type': 'master_detail', 'config': {'envelope': {
    'shared': {'tableId': 865,
               'developerFilter': {'logic': 'and',
                                   'conditions': [{'fieldId': 'field_1', 'op': 'eq'}]}},
}}}
occ = occurrences_from_config(_v3([_sec([mdf])]), 865, ANY)
check('master-detail: developer filter flagged from the nested envelope',
      len(occ) == 1 and occ[0]['hasFilter'] is True)

# 9c. T700: the page VIEW rung. A placement parked in a non-default view is
# unreachable without it — the jump lands on view 1 and nothing scrolls.
two_views = {'_v': 3, 'views': [
    {'id': 'v_one', 'sections': [_sec([_w('wa', 861)], sec_id='sa')]},
    {'id': 'v_two', 'sections': [_sec([_w('wb', 865)], sec_id='sb')]},
]}
occ = occurrences_from_config(two_views, 865, ANY)
check('pageViewId: names the view the section lives under',
      len(occ) == 1 and occ[0]['pageViewId'] == 'v_two' and occ[0]['sectionId'] == 'sb')
check('pageViewId: empty (not missing) for legacy flat pages',
      occurrences_from_config(legacy, 865, OWNER)[0]['pageViewId'] == '')

# 10. malformed input never raises
check('malformed cfg -> empty', occurrences_from_config(None, 865, ANY) == [])
check('malformed full_config -> empty', menu_pages_for_roles([], ANY) == [])

print()
if FAILS:
    print(f'{len(FAILS)} FAILED: {FAILS}')
    sys.exit(1)
print('ALL PASS')
