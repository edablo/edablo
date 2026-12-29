#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_field_meta.py
# E18 S0 -- panel-side field property overlay (recordlayout_schema
# normalize_field_meta / validate_field_meta + tenant_paths.field_meta_dir)
# unit tests. No credentials, no network, repeatable, self-cleaning
# (throwaway tenant under the data volume, removed afterwards). Run from root:
#   python3 backend/scripts/test_field_meta.py
# Covers: field_XXXX STRING keying (D3; digit-key coercion, junk keys
# dropped), roleAccess clamp to the role pool in canonical (cosmetic) order,
# displayLabel / linkReplacementText trimming, range cleaning (bools are NOT
# numbers) + min>max validation, optionality of every property (empty object
# valid), unknown-key passthrough, normalize idempotency, validate
# rejections, and a JSON file round-trip through field_meta_dir.
import os, sys, json, shutil
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.recordlayout_schema import (
    normalize_field_meta, validate_field_meta, FIELD_META_VERSION,
)
from backend.tenant_paths import field_meta_dir, tenant_data_root, DEFAULT_TENANT
from backend.roles_pool import ROLE_POOL, pool_index   # T65 opaque slots

TENANT = 'testfieldmeta'   # throwaway -> <root>-data/testfieldmeta/field_meta/
assert TENANT != DEFAULT_TENANT, 'the throwaway tenant must not be the default one'
TABLE = 99999

PASS = []
FAIL = []

def check(name, cond, extra=''):
    (PASS if cond else FAIL).append(name)
    print(('  OK   ' if cond else '  FAIL ') + name + ((' -- ' + extra) if (extra and not cond) else ''))

def cleanup():
    root = tenant_data_root(TENANT)
    if os.path.isdir(root):
        shutil.rmtree(root, ignore_errors=True)

cleanup()
try:
    print('field_meta (E18 S0) tests:')

    # 1. Optionality: empty / junk inputs are valid, canonical envelope comes back
    n = normalize_field_meta({})
    check('empty object -> {_v, fields:{}}',
          n == {'_v': FIELD_META_VERSION, 'fields': {}}, repr(n))
    check('empty normalize is valid', validate_field_meta(n) == [])
    n = normalize_field_meta(None, TABLE)
    check('non-dict body -> empty envelope + tableId',
          n == {'_v': FIELD_META_VERSION, 'tableId': TABLE, 'fields': {}}, repr(n))
    n = normalize_field_meta({'tableId': '865'})
    check('tableId coerced to int', n.get('tableId') == 865, repr(n))

    # 2. Keying: STRING field_XXXX (D3) -- canonical kept, digits prefixed, junk dropped
    n = normalize_field_meta({'fields': {
        'field_8473': {'displayLabel': 'A'},
        '8474':       {'displayLabel': 'B'},   # bare digits -> prefixed
        8475:         {'displayLabel': 'C'},   # int key (python-only) -> str -> prefixed
        'Field_1':    {'displayLabel': 'X'},   # wrong case -> dropped
        'field_x':    {'displayLabel': 'X'},   # non-digit id -> dropped
        'Kwota':      {'displayLabel': 'X'},   # title key -> dropped
    }})
    keys = set(n['fields'].keys())
    check('keying: canonical + coerced kept, junk dropped',
          keys == {'field_8473', 'field_8474', 'field_8475'}, repr(keys))
    check('keying: all keys are STRING field_XXXX (never int)',
          all(isinstance(k, str) and k.startswith('field_') for k in n['fields']),
          repr([type(k).__name__ for k in n['fields']]))
    check('keying: normalized output passes validate', validate_field_meta(n) == [])

    # 3. roleAccess: clamp to the role pool, dedupe, canonical (cosmetic) order
    n = normalize_field_meta({'fields': {'field_1': {
        'roleAccess': ['owner', 'junk', 42, 'role3', 'role4', 'role3']}}})
    got = n['fields']['field_1']['roleAccess']
    want = sorted({'role3', 'role4', 'owner'}, key=pool_index)
    check('roleAccess: clamped + deduped + pool order', got == want, repr(got))
    n = normalize_field_meta({'fields': {'field_1': {'roleAccess': [], 'displayLabel': 'X'}}})
    check('roleAccess: empty list dropped (== everyone == absent)',
          'roleAccess' not in n['fields']['field_1'], repr(n))
    n = normalize_field_meta({'fields': {'field_1': {'roleAccess': 'owner', 'displayLabel': 'X'}}})
    check('roleAccess: non-list dropped', 'roleAccess' not in n['fields']['field_1'])
    n = normalize_field_meta({'fields': {'field_1': {'roleAccess': ['junk']}}})
    check('roleAccess: all-junk -> entry empty -> field key dropped',
          'field_1' not in n['fields'], repr(n))

    # 3b. T112 editRoles: same pool/order rules as roleAccess (global WRITE allowlist)
    n = normalize_field_meta({'fields': {'field_1': {
        'editRoles': ['owner', 'junk', 42, 'role3', 'role4', 'role3']}}})
    got = n['fields']['field_1']['editRoles']
    want = sorted({'role3', 'role4', 'owner'}, key=pool_index)
    check('T112 editRoles: clamped + deduped + pool order', got == want, repr(got))
    n = normalize_field_meta({'fields': {'field_1': {'editRoles': [], 'displayLabel': 'X'}}})
    check('T112 editRoles: empty list dropped (== everyone == absent)',
          'editRoles' not in n['fields']['field_1'], repr(n))
    n = normalize_field_meta({'fields': {'field_1': {'editRoles': 'owner', 'displayLabel': 'X'}}})
    check('T112 editRoles: non-list dropped', 'editRoles' not in n['fields']['field_1'])
    check('T112 editRoles: validate rejects unknown roles',
          validate_field_meta({'fields': {'field_1': {'editRoles': ['junk']}}}) != [])
    check('T112 editRoles: validate accepts pool roles',
          validate_field_meta({'fields': {'field_1': {'editRoles': ['role3']}}}) == [])

    # 4. displayLabel / linkReplacementText: trim, blank/non-str dropped
    n = normalize_field_meta({'fields': {'field_1': {
        'displayLabel': '  Cena netto ', 'linkReplacementText': '   ',
    }, 'field_2': {'displayLabel': 7, 'linkReplacementText': 'Otworz'}}})
    check('label: trimmed', n['fields']['field_1']['displayLabel'] == 'Cena netto')
    check('label: blank linkReplacementText dropped',
          'linkReplacementText' not in n['fields']['field_1'])
    check('label: non-str displayLabel dropped',
          'displayLabel' not in n['fields']['field_2']
          and n['fields']['field_2']['linkReplacementText'] == 'Otworz', repr(n))

    # 5. range: numeric only (bools are NOT numbers), one-ended ok, empty dropped
    n = normalize_field_meta({'fields': {
        'field_1': {'range': {'min': 0, 'max': 100.5}},
        'field_2': {'range': {'min': True, 'max': 10}},   # bool min dropped
        'field_3': {'range': {'min': 'abc'}, 'displayLabel': 'X'},
        'field_4': {'range': 'junk', 'displayLabel': 'X'},
    }})
    check('range: numeric kept', n['fields']['field_1']['range'] == {'min': 0, 'max': 100.5})
    check('range: bool end dropped, numeric end kept',
          n['fields']['field_2']['range'] == {'max': 10}, repr(n['fields']['field_2']))
    check('range: all-invalid -> dropped', 'range' not in n['fields']['field_3'])
    check('range: non-dict -> dropped', 'range' not in n['fields']['field_4'])

    # 5b. E18-S4: unique / required booleans -- kept only when True, else dropped
    n = normalize_field_meta({'fields': {
        'field_1': {'unique': True, 'required': True},
        'field_2': {'unique': False, 'required': False, 'displayLabel': 'X'},
        'field_3': {'unique': 'yes', 'displayLabel': 'X'},   # non-bool truthy dropped
        'field_4': {'required': 1, 'displayLabel': 'X'},     # 1 is not True -> dropped
    }})
    check('S4: unique/required True kept',
          n['fields']['field_1'].get('unique') is True and n['fields']['field_1'].get('required') is True,
          repr(n['fields']['field_1']))
    check('S4: False flags dropped (== default)',
          'unique' not in n['fields']['field_2'] and 'required' not in n['fields']['field_2'])
    check('S4: non-bool unique dropped', 'unique' not in n['fields']['field_3'])
    check('S4: int 1 not treated as True', 'required' not in n['fields']['field_4'])
    check('S4: normalized flags pass validate', validate_field_meta(n) == [])
    bad = validate_field_meta({'fields': {'field_1': {'unique': 'x', 'required': 3}}})
    check('S4: validate rejects non-bool unique/required', len(bad) == 2, repr(bad))

    # 5c. E18-S9: checkbox / rating style {icon, color} -- kept as dict, drop invalid
    n = normalize_field_meta({'fields': {
        'field_1': {'checkboxStyle': {'icon': 'heart', 'color': 'red'}},
        'field_2': {'ratingStyle': {'icon': ' star ', 'color': 'orange'}},   # trimmed
        'field_3': {'checkboxStyle': {'icon': 5}, 'displayLabel': 'X'},       # non-str icon dropped
        'field_4': {'ratingStyle': {}, 'displayLabel': 'X'},                 # empty style dropped
        'field_5': {'checkboxStyle': 'junk', 'displayLabel': 'X'},           # non-dict dropped
        'field_6': {'checkboxStyle': {'color': 'blue'}},                     # icon optional
    }})
    check('S9: checkboxStyle kept', n['fields']['field_1'].get('checkboxStyle') == {'icon': 'heart', 'color': 'red'})
    check('S9: ratingStyle trimmed', n['fields']['field_2'].get('ratingStyle') == {'icon': 'star', 'color': 'orange'},
          repr(n['fields']['field_2']))
    check('S9: non-str icon dropped', 'checkboxStyle' not in n['fields']['field_3'])
    check('S9: empty style dropped', 'ratingStyle' not in n['fields']['field_4'])
    check('S9: non-dict style dropped', 'checkboxStyle' not in n['fields']['field_5'])
    check('S9: color-only style kept', n['fields']['field_6'].get('checkboxStyle') == {'color': 'blue'})
    check('S9: normalized styles pass validate', validate_field_meta(n) == [])
    bad = validate_field_meta({'fields': {'field_1': {'checkboxStyle': {'icon': 9}, 'ratingStyle': 'x'}}})
    check('S9: validate rejects bad style', len(bad) == 2, repr(bad))

    # 5d. E18-S10: sortAlphabetically boolean -- kept only when True, else dropped
    n = normalize_field_meta({'fields': {
        'field_1': {'sortAlphabetically': True},
        'field_2': {'sortAlphabetically': False, 'displayLabel': 'X'},
        'field_3': {'sortAlphabetically': 'yes', 'displayLabel': 'X'},   # non-bool truthy dropped
        'field_4': {'sortAlphabetically': 1, 'displayLabel': 'X'},       # 1 is not True -> dropped
    }})
    check('S10: sortAlphabetically True kept',
          n['fields']['field_1'].get('sortAlphabetically') is True, repr(n['fields']['field_1']))
    check('S10: False dropped (== default native order)',
          'sortAlphabetically' not in n['fields']['field_2'])
    check('S10: non-bool string dropped', 'sortAlphabetically' not in n['fields']['field_3'])
    check('S10: int 1 not treated as True', 'sortAlphabetically' not in n['fields']['field_4'])
    check('S10: normalized flag passes validate', validate_field_meta(n) == [])
    bad = validate_field_meta({'fields': {'field_1': {'sortAlphabetically': 'x'}}})
    check('S10: validate rejects non-bool sortAlphabetically', len(bad) == 1, repr(bad))

    # 5d2. T2266: dateAllowance -- the five modes kept, anything else dropped;
    # legacy pastDates ('block' / 'block_today') migrated, never kept under its own name
    n = normalize_field_meta({'fields': {
        'field_1': {'dateAllowance': 'future'},
        'field_2': {'dateAllowance': 'today_future'},
        'field_3': {'dateAllowance': 'today'},
        'field_4': {'dateAllowance': 'today_past'},
        'field_5': {'dateAllowance': 'past'},
        'field_6': {'dateAllowance': 'any', 'displayLabel': 'X'},   # default == absence
        'field_7': {'dateAllowance': True, 'displayLabel': 'X'},
        'field_8': {'pastDates': 'block'},
        'field_9': {'pastDates': 'block_today'},
        'field_10': {'pastDates': 'block', 'dateAllowance': 'past'},   # new key wins
        'field_11': {'pastDates': 'allow', 'displayLabel': 'X'},
    }})
    F = n['fields']
    for k, m in (('field_1', 'future'), ('field_2', 'today_future'), ('field_3', 'today'),
                 ('field_4', 'today_past'), ('field_5', 'past')):
        check(f'T2266: {m} kept', F[k].get('dateAllowance') == m, repr(F.get(k)))
    check('T2266: unknown mode dropped (== default)', 'dateAllowance' not in F['field_6'])
    check('T2266: non-string dropped', 'dateAllowance' not in F['field_7'])
    check('T2266: legacy block -> today_future', F['field_8'] == {'dateAllowance': 'today_future'}, repr(F.get('field_8')))
    check('T2266: legacy block_today -> future', F['field_9'] == {'dateAllowance': 'future'}, repr(F.get('field_9')))
    check('T2266: valid dateAllowance wins over legacy', F['field_10'] == {'dateAllowance': 'past'}, repr(F.get('field_10')))
    check('T2266: unknown legacy value dropped', F['field_11'] == {'displayLabel': 'X'}, repr(F.get('field_11')))
    check('T2266: normalised is idempotent', normalize_field_meta(n)['fields'] == F)
    check('T2266: normalized passes validate', validate_field_meta(n) == [])
    bad = validate_field_meta({'fields': {'field_1': {'dateAllowance': 'yesterday'}}})
    check('T2266: validate rejects unknown mode', len(bad) == 1, repr(bad))
    check('T2266: validate still accepts a legacy pastDates (old client)',
          validate_field_meta({'fields': {'field_1': {'pastDates': 'block'}}}) == [])
    bad = validate_field_meta({'fields': {'field_1': {'pastDates': 'yesterday'}}})
    check('T2266: validate rejects unknown legacy value', len(bad) == 1, repr(bad))

    # 5e. T26: maxFiles -- positive int kept (float coerced), <1/non-int/bool dropped
    n = normalize_field_meta({'fields': {
        'field_1': {'maxFiles': 3},
        'field_2': {'maxFiles': 3.0, 'displayLabel': 'X'},   # float coerced to int
        'field_3': {'maxFiles': 0, 'displayLabel': 'X'},     # < 1 dropped (== unlimited)
        'field_4': {'maxFiles': -2, 'displayLabel': 'X'},    # negative dropped
        'field_5': {'maxFiles': True, 'displayLabel': 'X'},  # bool dropped
        'field_6': {'maxFiles': 'abc', 'displayLabel': 'X'}, # non-number dropped
    }})
    check('T26: maxFiles positive int kept', n['fields']['field_1'].get('maxFiles') == 3, repr(n['fields']['field_1']))
    check('T26: float maxFiles coerced to int', n['fields']['field_2'].get('maxFiles') == 3)
    check('T26: maxFiles 0 dropped', 'maxFiles' not in n['fields']['field_3'])
    check('T26: maxFiles negative dropped', 'maxFiles' not in n['fields']['field_4'])
    check('T26: maxFiles bool dropped', 'maxFiles' not in n['fields']['field_5'])
    check('T26: maxFiles non-number dropped', 'maxFiles' not in n['fields']['field_6'])
    check('T26: normalized maxFiles passes validate', validate_field_meta(n) == [])
    bad = validate_field_meta({'fields': {'field_1': {'maxFiles': 0}}})
    check('T26: validate rejects maxFiles < 1', len(bad) == 1, repr(bad))
    bad = validate_field_meta({'fields': {'field_1': {'maxFiles': 'x'}}})
    check('T26: validate rejects non-int maxFiles', len(bad) == 1, repr(bad))

    # 5f. T981: selectStyle -- formula TEXT result rendered as a select chip
    n = normalize_field_meta({'fields': {
        'field_1': {'selectStyle': {'options': [{'value': 'TAK', 'color': 'yellow'},
                                                {'value': 'NIE', 'color': 'green'}],
                                    'fallback': 'NIE'}},
        'field_2': {'selectStyle': {'options': []}, 'displayLabel': 'X'},            # no option -> dropped
        'field_3': {'selectStyle': {'options': [{'value': '  '}, {'value': 'A'}]}},  # blank value skipped
        'field_4': {'selectStyle': {'options': [{'value': 'A'}], 'fallback': 'Z'}},  # dangling fallback dropped
        'field_5': {'selectStyle': 'junk', 'displayLabel': 'X'},                     # non-dict dropped
        'field_6': {'selectStyle': {'options': [{'value': 'A'}, {'value': 'A', 'color': 'red'}]}},  # dup: first wins
        'field_7': {'selectStyle': {'options': [{'value': ' TAK '}]}},               # value trimmed
    }})
    check('T981: options + fallback kept',
          n['fields']['field_1']['selectStyle'] == {
              'options': [{'value': 'TAK', 'color': 'yellow'}, {'value': 'NIE', 'color': 'green'}],
              'fallback': 'NIE'}, repr(n['fields']['field_1']))
    check('T981: empty options drops the key', 'selectStyle' not in n['fields']['field_2'])
    check('T981: blank option value skipped',
          n['fields']['field_3']['selectStyle']['options'] == [{'value': 'A'}])
    check('T981: fallback not naming an option dropped',
          'fallback' not in n['fields']['field_4']['selectStyle'])
    check('T981: non-dict selectStyle dropped', 'selectStyle' not in n['fields']['field_5'])
    check('T981: duplicate option value keeps the first',
          n['fields']['field_6']['selectStyle']['options'] == [{'value': 'A'}],
          repr(n['fields']['field_6']))
    check('T981: option value trimmed',
          n['fields']['field_7']['selectStyle']['options'] == [{'value': 'TAK'}])
    check('T981: normalized selectStyle passes validate', validate_field_meta(n) == [])
    bad = validate_field_meta({'fields': {'field_1': {'selectStyle': {'options': []}}}})
    check('T981: validate rejects empty options', len(bad) == 1, repr(bad))
    bad = validate_field_meta({'fields': {'field_1': {'selectStyle': {'options': [{'color': 'red'}]}}}})
    check('T981: validate rejects option without value', len(bad) == 1, repr(bad))
    bad = validate_field_meta({'fields': {'field_1': {'selectStyle': {'options': [{'value': 'A'}], 'fallback': 7}}}})
    check('T981: validate rejects non-string fallback', len(bad) == 1, repr(bad))

    # 6. Empty entry dropped; unknown extras preserved verbatim
    n = normalize_field_meta({'fields': {
        'field_1': {},
        'field_2': {'displayLabel': '', 'roleAccess': []},
        'field_3': {'mysteryFlag': 123, 'displayLabel': 'Keep'},
    }})
    check('empty entries dropped entirely',
          set(n['fields']) == {'field_3'}, repr(set(n['fields'])))
    check('unknown entry keys kept verbatim',
          n['fields']['field_3'] == {'mysteryFlag': 123, 'displayLabel': 'Keep'},
          repr(n['fields']['field_3']))

    # 7. Idempotency: normalize(normalize(x)) == normalize(x)
    messy = {'tableId': '861', 'fields': {
        '8473': {'displayLabel': ' A ', 'roleAccess': ['owner', 'junk'],
                 'range': {'min': True, 'max': 5}, 'extra': {'x': 1}},
        'field_9': {'linkReplacementText': 'Open'},
        'junk': {'displayLabel': 'X'},
    }}
    n1 = normalize_field_meta(messy)
    n2 = normalize_field_meta(n1)
    check('idempotent: second pass identical', n1 == n2, repr((n1, n2)))
    check('normalize output always valid', validate_field_meta(n1) == [])

    # 8. validate rejections (standalone correctness on raw, un-normalized input)
    check('validate: non-dict cfg rejected', validate_field_meta(['x']) != [])
    check('validate: fields non-dict rejected', validate_field_meta({'fields': []}) != [])
    check('validate: junk key rejected',
          any('field_<id>' in e for e in validate_field_meta({'fields': {'Kwota': {}}})))
    check('validate: int key rejected',
          validate_field_meta({'fields': {8473: {}}}) != [])
    check('validate: non-dict entry rejected',
          validate_field_meta({'fields': {'field_1': 'x'}}) != [])
    check('validate: non-str displayLabel rejected',
          validate_field_meta({'fields': {'field_1': {'displayLabel': 7}}}) != [])
    check('validate: roleAccess non-list rejected',
          validate_field_meta({'fields': {'field_1': {'roleAccess': 'owner'}}}) != [])
    check('validate: unknown role rejected',
          any('unknown roles' in e for e in
              validate_field_meta({'fields': {'field_1': {'roleAccess': ['ceo']}}})))
    check('validate: known roles accepted',
          validate_field_meta({'fields': {'field_1': {'roleAccess': list(ROLE_POOL)}}}) == [])
    check('validate: range non-dict rejected',
          validate_field_meta({'fields': {'field_1': {'range': 5}}}) != [])
    check('validate: range non-number end rejected',
          validate_field_meta({'fields': {'field_1': {'range': {'min': 'a'}}}}) != [])
    check('validate: range bool end rejected',
          validate_field_meta({'fields': {'field_1': {'range': {'min': True}}}}) != [])
    check('validate: range min > max rejected',
          any('min > max' in e for e in
              validate_field_meta({'fields': {'field_1': {'range': {'min': 9, 'max': 1}}}})))

    # 9. File round-trip through field_meta_dir (throwaway tenant, data volume)
    os.makedirs(tenant_data_root(TENANT), exist_ok=True)   # T2466: only an existing workspace gets folders
    d = field_meta_dir(TENANT)
    check('dir: throwaway tenant resolves OUTSIDE the repo',
          d.startswith(tenant_data_root(TENANT)) and not d.startswith(ROOT + os.sep), d)
    saved = normalize_field_meta({'fields': {
        'field_8473': {'displayLabel': 'Cena netto',
                       'linkReplacementText': 'Otworz oferte',
                       'roleAccess': ['owner', 'role3'],
                       'range': {'min': 0, 'max': 100}},
    }}, TABLE)
    path = os.path.join(d, f'{TABLE}.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(saved, f, ensure_ascii=False, indent=2)
    with open(path, encoding='utf-8') as f:
        loaded = json.load(f)
    check('round-trip: json write -> load identical', loaded == saved, repr(loaded))
    check('round-trip: re-normalize is a no-op',
          normalize_field_meta(loaded, TABLE) == saved)
    check('round-trip: string keys survive JSON',
          all(isinstance(k, str) for k in loaded['fields']))

    # 10. E18-S3: permissions.field_role_blocked_cols / blocked_cols_for_request
    # -- the global field security layer reads the same overlay files.
    print()
    print('field role-access (E18 S3) tests:')
    from backend.permissions import (
        field_role_blocked_cols, blocked_cols_for_request,
    )
    # T2444: no database here, and a missing dependency graph refuses (it has its own
    # test, test_dependency_graph_bounds.py) -- this block is about the overlay file.
    from backend import permissions_fields as _pf
    _pf._dependency_graph = lambda: ({}, {}, {})
    t2 = TABLE + 1
    p2 = os.path.join(d, f'{t2}.json')
    with open(p2, 'w', encoding='utf-8') as f:
        json.dump(normalize_field_meta({'fields': {
            'field_1': {'roleAccess': ['role3', 'owner']},
            'field_2': {'displayLabel': 'Open'},          # no restriction
            'field_3': {'roleAccess': ['owner']},
        }}, t2), f)
    check('S3: owner sees everything (bypass)',
          field_role_blocked_cols(t2, 'owner', TENANT) == set())
    got = field_role_blocked_cols(t2, 'role1', TENANT)
    check('S3: role1 blocked from restricted fields only',
          got == {'field_1', 'field_3'}, repr(got))
    got = field_role_blocked_cols(t2, 'role3', TENANT)
    check('S3: role3 passes role3-listed, blocked from owner-only',
          got == {'field_3'}, repr(got))
    check('S3: unrestricted field never blocked',
          'field_2' not in field_role_blocked_cols(t2, 'role1', TENANT))
    check('S3: table without overlay -> nothing blocked',
          field_role_blocked_cols(t2 + 1, 'role1', TENANT) == set())
    check('S3: junk table id -> nothing blocked',
          field_role_blocked_cols('junk', 'role1', TENANT) == set())
    cur_real = {'user': {'role': 'role1'}, 'role': 'role1', 'tenant_id': TENANT}
    got = blocked_cols_for_request(cur_real, t2)
    check('S3: blocked_cols_for_request uses the REAL role',
          got == {'field_1', 'field_3'}, repr(got))
    cur_viewas = {'user': {'role': 'owner'}, 'role': 'role1', 'tenant_id': TENANT}
    check('S3: View-As never blocks the owner (real role wins)',
          blocked_cols_for_request(cur_viewas, t2) == set())
    # mtime-keyed cache: rewrite the overlay -> next call sees the new rules
    _mt = os.path.getmtime(p2)
    with open(p2, 'w', encoding='utf-8') as f:
        json.dump(normalize_field_meta({'fields': {
            'field_1': {'roleAccess': ['role1', 'owner']},
        }}, t2), f)
    os.utime(p2, (_mt + 2, _mt + 2))
    check('S3: overlay rewrite (mtime bump) invalidates the cache',
          field_role_blocked_cols(t2, 'role1', TENANT) == set())
    os.remove(p2)
    check('S3: deleted overlay -> nothing blocked (cache dropped)',
          field_role_blocked_cols(t2, 'role3', TENANT) == set())

    # 11. T112: permissions.field_edit_blocked_cols / edit_blocked_cols_for_request
    # -- the global field WRITE allowlist reads the same overlay files.
    print()
    print('field edit-roles (T112) tests:')
    from backend.permissions import (
        field_edit_blocked_cols, edit_blocked_cols_for_request,
    )
    from backend import permissions_fields   # T2717: no database here, so no related fields
    permissions_fields._locked_from_the_other_side = lambda *a: set()
    t3 = TABLE + 2
    p3 = os.path.join(d, f'{t3}.json')
    with open(p3, 'w', encoding='utf-8') as f:
        json.dump(normalize_field_meta({'fields': {
            'field_1': {'editRoles': ['role3', 'owner']},
            'field_2': {'displayLabel': 'Open'},          # no restriction
            'field_3': {'editRoles': ['owner']},
        }}, t3), f)
    check('T112: owner edits everything (bypass)',
          field_edit_blocked_cols(t3, 'owner', TENANT) == set())
    got = field_edit_blocked_cols(t3, 'role1', TENANT)
    check('T112: role1 write-blocked from restricted fields only',
          got == {'field_1', 'field_3'}, repr(got))
    got = field_edit_blocked_cols(t3, 'role3', TENANT)
    check('T112: role3 passes role3-listed, blocked from owner-only',
          got == {'field_3'}, repr(got))
    check('T112: unrestricted field never write-blocked',
          'field_2' not in field_edit_blocked_cols(t3, 'role1', TENANT))
    check('T112: visibility (roleAccess) and write (editRoles) are independent',
          field_role_blocked_cols(t3, 'role1', TENANT) == set())
    cur_real = {'user': {'role': 'role1'}, 'role': 'role1', 'tenant_id': TENANT}
    got = edit_blocked_cols_for_request(cur_real, t3)
    check('T112: edit_blocked_cols_for_request uses the REAL role',
          got == {'field_1', 'field_3'}, repr(got))
    cur_viewas = {'user': {'role': 'owner'}, 'role': 'role1', 'tenant_id': TENANT}
    check('T112: View-As never write-blocks the owner (real role wins)',
          edit_blocked_cols_for_request(cur_viewas, t3) == set())
    os.remove(p3)
    check('T112: deleted overlay -> nothing write-blocked',
          field_edit_blocked_cols(t3, 'role1', TENANT) == set())

    # ---------------------------------------------------------------- T712
    # ai_fill.model is the ONE key of the config the store used to drop: the
    # picker in "Edit field... -> AI fill" wrote it, the panel read it back,
    # and router_ai_fill derived cfg_tiers from it -- but normalize threw it
    # away, so every config-mode fill silently ran on the sonnet default.
    # Measured through the live API before the fix: PUT {model:"haiku"} ->
    # GET returned ai_fill without a model key, while `prompt` from the SAME
    # payload came back intact.
    for tier in ('haiku', 'sonnet', 'opus'):
        af = normalize_field_meta({'fields': {'field_1': {'ai_fill': {
            'enabled': True, 'model': tier,
            'source': {'kind': 'attachment', 'field_id': 'field_9'},
            'prompt': 'x'}}}}, TABLE)['fields']['field_1']['ai_fill']
        check(f'T712: ai_fill.model survives normalize ({tier})',
              af.get('model') == tier, repr(af))
    af = normalize_field_meta({'fields': {'field_1': {'ai_fill': {
        'enabled': True, 'model': ' HAIKU ',
        'prompt': 'x'}}}}, TABLE)['fields']['field_1']['ai_fill']
    check('T712: model tier is trimmed and lowercased', af.get('model') == 'haiku', repr(af))
    # Control: a junk tier must NOT be stored -- the server whitelist would
    # reject it at fire time, which is a 400 on a config the panel accepted.
    af = normalize_field_meta({'fields': {'field_1': {'ai_fill': {
        'enabled': True, 'model': 'gpt-4', 'prompt': 'x'}}}}, TABLE)['fields']['field_1']['ai_fill']
    check('T712: unknown model tier is dropped, prompt is kept (control)',
          'model' not in af and af.get('prompt') == 'x', repr(af))
    check('T712: non-string model is a validation error',
          any('ai_fill.model' in e for e in
              validate_field_meta({'fields': {'field_1': {'ai_fill': {'model': 7}}}})))

finally:
    cleanup()

print()
print(f'{len(PASS)} passed, {len(FAIL)} failed' + ((': ' + ', '.join(FAIL)) if FAIL else ''))
sys.exit(1 if FAIL else 0)
