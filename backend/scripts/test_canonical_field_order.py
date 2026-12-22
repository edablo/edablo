#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_canonical_field_order.py
# T1290 -- the table's field order comes from its DEFAULT saved Raw Data view,
# not from Baserow's raw database_field.order. No credentials, no network,
# repeatable, self-cleaning (throwaway tenant under the data volume). Run from
# root:  python3 backend/scripts/test_canonical_field_order.py
# Covers: canonical_field_order (which view wins, junk keys, dedup, missing
# file) and _apply_canonical_order's placement of fields the canon has never
# seen -- the Python twin of sanitizeRawView in utils/rawDataEnvelope.js, so
# the two must agree on where a brand-new vs a duplicated field lands.
import os, sys, json, shutil
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.router_rawdata_views import canonical_field_order, _raw_views_path
from backend.router_baserow_schema import _apply_canonical_order
from backend.tenant_paths import tenant_data_root, DEFAULT_TENANT

TENANT = 'testfieldorder'   # throwaway -> <root>-data/testfieldorder/raw_views/
assert TENANT != DEFAULT_TENANT, 'the throwaway tenant must not be the default one'
TABLE = 99998

PASS, FAIL = [], []


def check(name, cond, extra=''):
    (PASS if cond else FAIL).append(name)
    print(('  OK   ' if cond else '  FAIL ') + name + ((' -- ' + extra) if (extra and not cond) else ''))


def cleanup():
    root = tenant_data_root(TENANT)
    if os.path.isdir(root) and TENANT in root:
        shutil.rmtree(root, ignore_errors=True)


def write_views(views, default_id):
    path = _raw_views_path(TENANT, TABLE)
    os.makedirs(os.path.dirname(path), exist_ok=True)      # T2466: a read makes no folder
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump({'views': views, 'viewAccess': {'defaultViewId': default_id,
                                                  'allowUserSwitch': True}}, fh)


def view(vid, col_order):
    return {'viewId': vid, 'name': vid, 'type': 'table', 'userFilter': {},
            'visibleFields': [], 'sort': [], 'group': [],
            'typeConfig': {'colOrder': col_order}}


def ids(fields):
    return [f['id'] for f in fields]


def keys(*id_list):
    """Field KEYS, the shape both colOrder and the /fields payload speak."""
    return [f'field_{i}' for i in id_list]


def fields_of(*id_list):
    return [{'id': f'field_{i}', 'name': f'f{i}'} for i in id_list]


cleanup()
try:
    # 1. canonical_field_order -- no file at all
    check('canon: no saved view -> empty (callers keep PG order)',
          canonical_field_order(TENANT, TABLE) == [])

    # 2. the DEFAULT view wins, not merely the first one in the list
    write_views([view('v1', ['field_3', 'field_1']),
                 view('v2', ['field_1', 'field_2', 'field_3'])], 'v2')
    check('canon: default view wins over the first entry',
          canonical_field_order(TENANT, TABLE) == keys(1, 2, 3))

    # 3. an unknown defaultViewId falls back to the first view
    write_views([view('v1', ['field_3', 'field_1'])], 'ghost')
    check('canon: unknown defaultViewId -> first view',
          canonical_field_order(TENANT, TABLE) == keys(3, 1))

    # 4. junk keys dropped, duplicates collapsed, order preserved
    write_views([view('v1', ['field_5', 'nonsense', 'field_x', 5, 'field_5', 'field_4'])], 'v1')
    check('canon: junk/dup keys dropped, order kept',
          canonical_field_order(TENANT, TABLE) == keys(5, 4))

    # 5. a hidden column still carries a position -- visibility is a separate
    #    map, so hiding a field in Raw Data must NOT move it in the pickers.
    v = view('v1', ['field_1', 'field_2', 'field_3'])
    v['typeConfig']['columns'] = {'field_2': {'visible': False}}
    write_views([v], 'v1')
    check('canon: hidden column keeps its position',
          canonical_field_order(TENANT, TABLE) == keys(1, 2, 3))

    # 6. _apply_canonical_order -- the plain reorder
    check('apply: empty canon -> untouched',
          ids(_apply_canonical_order(fields_of(1, 2, 3), [])) == keys(1, 2, 3))
    check('apply: reorders to the canon',
          ids(_apply_canonical_order(fields_of(1, 2, 3), keys(3, 1, 2))) == keys(3, 1, 2))
    check('apply: canon entry for a dead field is skipped',
          ids(_apply_canonical_order(fields_of(1, 2), keys(9, 2, 1))) == keys(2, 1))

    # 7. a brand-new field (true max PG order) lands at the VISUAL end, even
    #    when its PG predecessor sits early in the canon.
    check('apply: brand-new field -> end',
          ids(_apply_canonical_order(fields_of(1, 2, 3, 4), keys(3, 2, 1))) == keys(3, 2, 1, 4))
    check('apply: run of brand-new fields -> end, in PG order',
          ids(_apply_canonical_order(fields_of(1, 2, 3, 4, 5), keys(3, 2, 1))) == keys(3, 2, 1, 4, 5))

    # 8. a duplicated / "insert right" field (PG order just after its SOURCE)
    #    anchors next to that source's CURRENT displayed position.
    check('apply: duplicate anchors after its source',
          ids(_apply_canonical_order(fields_of(1, 9, 2, 3), keys(3, 2, 1))) == keys(3, 2, 1, 9))
    check('apply: mid-canon duplicate follows its source, not PG',
          ids(_apply_canonical_order(fields_of(1, 2, 9, 3), keys(3, 1, 2))) == keys(3, 1, 2, 9))
    # ...and one where the source is NOT last in the canon, so the anchor shows:
    check('apply: unseen field anchors after its PG predecessor',
          ids(_apply_canonical_order(fields_of(1, 9, 2, 3, 4), keys(3, 1, 2, 4))) == keys(3, 1, 9, 2, 4))

    # 9. an unseen field with no placed predecessor goes to the front
    check('apply: unseen field with no predecessor -> front',
          ids(_apply_canonical_order(fields_of(9, 1, 2, 3), keys(3, 1, 2))) == keys(9, 3, 1, 2))

    # 10. the shipped bug: a canon of bare ints matches nothing and the reorder
    #     no-ops in silence. Pin the shape so the two vocabularies cannot drift.
    check('apply: canon of bare ints is not a valid canon (would silently no-op)',
          ids(_apply_canonical_order(fields_of(1, 2, 3), [3, 2, 1])) == keys(1, 2, 3))
    check('canon: helper emits field KEYS, not bare ints',
          all(isinstance(k, str) and k.startswith('field_')
              for k in canonical_field_order(TENANT, TABLE)))

    # 11. every live field survives exactly once, whatever the canon says
    out = _apply_canonical_order(fields_of(1, 2, 3, 4, 5), keys(5, 99, 1))
    check('apply: no field lost, none duplicated',
          sorted(ids(out)) == sorted(keys(1, 2, 3, 4, 5)) and len(out) == 5, repr(ids(out)))

finally:
    cleanup()

print()
print(f'{len(PASS)} passed, {len(FAIL)} failed' + ((': ' + ', '.join(FAIL)) if FAIL else ''))
sys.exit(1 if FAIL else 0)
