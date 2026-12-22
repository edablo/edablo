#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_raw_views.py
# E12 D2 -- per-tenant Raw Data saved views (router_rawdata D2 section) unit
# tests. No credentials, no network, repeatable, self-cleaning (throwaway
# tenant under the data volume, removed afterwards). Run from root:
#   python3 backend/scripts/test_raw_views.py
# Covers: _normalize_raw_views structural validation (body/views shape,
# viewId uniqueness, field coercion, hidden/roles passthrough, viewAccess
# defaults), _load_raw_views fail-safes (missing/corrupt file), and a full
# write/read round-trip preserving unknown typeConfig keys verbatim.
import os, sys, json, shutil
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.router_rawdata import (
    _normalize_raw_views, _load_raw_views, _default_raw_views, _raw_views_path,
    _RAW_VIEWS_MAX_VIEWS,
)
from backend.tenant_paths import tenant_data_root, DEFAULT_TENANT

TENANT = 'testrawd2'   # throwaway -> <root>-data/testrawd2/raw_views/
assert TENANT != DEFAULT_TENANT, 'the throwaway tenant must not be the default one'
TABLE = 99999

PASS = []
FAIL = []

def check(name, cond, extra=''):
    (PASS if cond else FAIL).append(name)
    print(('  OK   ' if cond else '  FAIL ') + name + ((' -- ' + extra) if (extra and not cond) else ''))

def expect_value_error(name, body):
    try:
        _normalize_raw_views(body)
        check(name, False, 'no ValueError raised')
    except ValueError:
        check(name, True)

def cleanup():
    root = tenant_data_root(TENANT)
    if os.path.isdir(root):
        shutil.rmtree(root, ignore_errors=True)

cleanup()
try:
    print('raw_views (E12 D2) tests:')

    # 1. Default shape
    d = _default_raw_views()
    check('default: empty views + open viewAccess',
          d == {'views': [], 'viewAccess': {'defaultViewId': None, 'allowUserSwitch': True}}, repr(d))

    # 2. Structural rejections -> ValueError
    expect_value_error('validate: non-dict body rejected', ['nope'])
    expect_value_error('validate: views non-list rejected', {'views': 'x'})
    expect_value_error('validate: too many views rejected',
                       {'views': [{'viewId': f'v{i}'} for i in range(_RAW_VIEWS_MAX_VIEWS + 1)]})
    expect_value_error('validate: non-dict view rejected', {'views': ['x']})
    expect_value_error('validate: missing viewId rejected', {'views': [{'name': 'A'}]})
    expect_value_error('validate: blank viewId rejected', {'views': [{'viewId': '   '}]})
    expect_value_error('validate: duplicate viewId rejected',
                       {'views': [{'viewId': 'a'}, {'viewId': 'a'}]})

    # 3. Coercion of a sparse / junk-typed view
    n = _normalize_raw_views({'views': [{
        'viewId': '  v1 ', 'name': '  ', 'type': 0,
        'userFilter': 'junk', 'typeConfig': ['junk'],
        'sort': 'junk', 'group': None, 'visibleFields': 7,
        'hidden': 'yes', 'roles': ['biuro', 42, 'manager'],
    }]})
    v = n['views'][0]
    check('coerce: viewId trimmed', v['viewId'] == 'v1', repr(v))
    check('coerce: blank name -> "View"', v['name'] == 'View')
    check('coerce: non-str type -> "table"', v['type'] == 'table')
    check('coerce: dict fields -> {}', v['userFilter'] == {} and v['typeConfig'] == {})
    check('coerce: list fields -> []', v['sort'] == [] and v['group'] == [] and v['visibleFields'] == [])
    check('coerce: non-bool hidden dropped', 'hidden' not in v)
    check('coerce: roles filtered to strings', v['roles'] == ['biuro', 'manager'], repr(v))

    # 4. Faithful passthrough of a well-formed view (unknown typeConfig keys kept)
    src = {'viewId': 'v2', 'name': 'Open orders', 'type': 'table',
           'userFilter': {'logicalOperator': 'and', 'conditions': [{'f': 1}]},
           'visibleFields': ['field_10'], 'sort': [{'field': 'field_10', 'dir': 'asc'}],
           'group': [{'field': 'field_11'}],
           'typeConfig': {'columns': {'field_10': {'visible': True}}, 'mysteryFlag': 123},
           'hidden': False, 'roles': []}
    n = _normalize_raw_views({'views': [src]})
    v = n['views'][0]
    check('passthrough: content preserved',
          v['name'] == 'Open orders' and v['userFilter'] == src['userFilter']
          and v['sort'] == src['sort'] and v['group'] == src['group']
          and v['hidden'] is False and v['roles'] == [], repr(v))
    check('passthrough: unknown typeConfig keys kept verbatim',
          v['typeConfig'] == src['typeConfig'], repr(v['typeConfig']))

    # 5. viewAccess normalization
    n = _normalize_raw_views({'views': [{'viewId': 'a'}, {'viewId': 'b'}],
                              'viewAccess': {'defaultViewId': 'ghost', 'allowUserSwitch': False}})
    check('viewAccess: bad defaultViewId -> first view', n['viewAccess']['defaultViewId'] == 'a')
    check('viewAccess: explicit False disables switch', n['viewAccess']['allowUserSwitch'] is False)
    n = _normalize_raw_views({'views': [{'viewId': 'a'}], 'viewAccess': {'allowUserSwitch': 'junk'}})
    check('viewAccess: non-False switch -> True', n['viewAccess']['allowUserSwitch'] is True)
    n = _normalize_raw_views({'views': []})
    check('viewAccess: empty views -> defaultViewId None', n['viewAccess']['defaultViewId'] is None)

    # 6. _load_raw_views fail-safes + round-trip
    check('load: missing file -> default', _load_raw_views(TENANT, TABLE) == _default_raw_views())
    path = _raw_views_path(TENANT, TABLE)
    os.makedirs(os.path.dirname(path), exist_ok=True)      # T2466: a read makes no folder
    with open(path, 'w', encoding='utf-8') as f:
        f.write('{not json')
    check('load: corrupt file -> default, no crash',
          _load_raw_views(TENANT, TABLE) == _default_raw_views())
    saved = _normalize_raw_views({'views': [src], 'viewAccess': {'defaultViewId': 'v2'}})
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(saved, f)
    got = _load_raw_views(TENANT, TABLE)
    check('round-trip: write -> load identical', got == saved, repr(got))

finally:
    cleanup()

print()
print(f'{len(PASS)} passed, {len(FAIL)} failed' + ((': ' + ', '.join(FAIL)) if FAIL else ''))
sys.exit(1 if FAIL else 0)
