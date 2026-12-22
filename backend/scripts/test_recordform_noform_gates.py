#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2439 point 2 -- the record-form submit and GET /api/field-meta.

(a) A table WITHOUT a designed form used to call create_row_core with
    skip_edit_roles=True although _enforce_form (which earns that exemption by
    stripping the role's blocked input) never ran -> editRoles off for the table.
(b) parentCtx.rowId was never checked against reach / the row scope.
(c) GET /api/field-meta handed every role the full rule set: who may read, edit
    and add, and the ai_fill prompts.

Real here: submit_record_form, _redact_fm_entry, get_field_meta.
Replaced: create_row_core, the gates the route runs before ours, the files.

  python3 backend/scripts/test_recordform_noform_gates.py
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from fastapi import HTTPException                       # noqa: E402
from backend import router_recordform as R              # noqa: E402
from backend import router_baserow as RB                # noqa: E402
from backend import table_reach as TR                   # noqa: E402
from backend import recordform_gates as G               # noqa: E402

PASS, FAIL = 0, []


def check(label, cond, extra=None):
    global PASS
    if cond:
        PASS += 1
        print('  ok  ' + label)
    else:
        FAIL.append(label)
        print('FAIL  ' + label + ('' if extra is None else f'  [{extra}]'))


tmp = tempfile.mkdtemp()
R.add_linked_allowed = lambda *a, **kw: False
R._require_widget_access = lambda *a, **kw: None
R._require_widget_op = lambda *a, **kw: None
R._require_write_table = lambda *a, **kw: None
R.require_table_in_tenant = lambda *a, **kw: None
R._path = lambda tid, tenant, ns: os.path.join(tmp, f'forms_{tid}.json')
R._tag_created = lambda res, skipped: res
CREATED = []
RB.create_row_core = lambda tid, data, user, p, w, skip_edit_roles=False, **kw: CREATED.append(skip_edit_roles) or {'id': 1}
REACH, SCOPE = [], []
TR.require_table_reachable = lambda user, tid: REACH.append(tid)
G._require_rows_in_scope = lambda user, tid, ids: SCOPE.append((tid, list(ids)))
# The REAL principal shape (deps.get_current_user): roles live on current['user'], top level has only the primary 'role'.
TECH = {'tenant_id': 't', 'role': 'role1', 'session': {'login': 'tech@x'}, 'user': {'roles': ['role1', 'role4'], 'role': 'role1'}}


def submit(body):
    try:
        R.submit_record_form('10', body, pageId='p', widgetId='w', recordTableId=None, user=TECH)
        return 200
    except HTTPException as e:
        return e.status_code


print('-- (a) a table with no designed form keeps editRoles --')
CREATED.clear()
check('submit -> 200', submit({'formId': None, 'data': {'Name': 'a'}}) == 200)
check('create_row_core called WITHOUT the edit-roles exemption', CREATED == [False], CREATED)

print('-- (b) parentCtx.rowId is reach- and scope-checked --')
REACH.clear(); SCOPE.clear()
check('parentCtx with row -> 200', submit({'data': {'Name': 'a'}, 'parentCtx': {'tableId': 20, 'rowId': '7'}}) == 200)
check('  parent table reach asked', REACH == [20], REACH)
check('  parent row scope asked', SCOPE == [(20, [7])], SCOPE)
check('parentCtx rowId not a number -> 422', submit({'data': {}, 'parentCtx': {'tableId': 20, 'rowId': '7 OR 1'}}) == 422)
G._require_rows_in_scope = lambda user, tid, ids: (_ for _ in ()).throw(HTTPException(404, 'Row not found'))
check('parent row outside scope -> 404', submit({'data': {}, 'parentCtx': {'tableId': 20, 'rowId': 9}}) == 404)

print('-- (c) field-meta rules are redacted for a non-designer --')
E = {'displayLabel': 'Pay', 'editRoles': ['owner', 'role3'], 'roleAccess': ['role1', 'role2'],
     'addRoles': ['role2'], 'transitions': {'a': ['b']},
     'ai_fill': {'enabled': True, 'prompt': 'SECRET PROMPT', 'instructions': ['x'], 'model': 'opus',
                 'source': {'kind': 'attachment', 'field_id': 'field_5', 'extra': 1}}}
r = R._redact_fm_entry(E, TECH)
check('editRoles without the caller -> ["owner"] (still "not you")', r['editRoles'] == ['owner'], r['editRoles'])
r4 = R._redact_fm_entry({'editRoles': ['role4'], 'roleAccess': ['role2', 'role4']}, TECH)
check('a SECOND role of the caller counts (role4)', r4['editRoles'] == ['role4'] and r4['roleAccess'] == ['role4'], r4)
check('roleAccess cut to the caller', r['roleAccess'] == ['role1'], r['roleAccess'])
check('addRoles without the caller -> ["owner"]', r['addRoles'] == ['owner'])
check('ai_fill keeps enabled + source kind/field only',
      r['ai_fill'] == {'enabled': True, 'source': {'kind': 'attachment', 'field_id': 'field_5'}}, r['ai_fill'])
check('prompt gone from the whole entry', 'SECRET PROMPT' not in json.dumps(r))
check('display + transitions untouched', r['displayLabel'] == 'Pay' and r['transitions'] == {'a': ['b']})
check('input entry not mutated', E['editRoles'] == ['owner', 'role3'] and 'prompt' in E['ai_fill'])

R.require_table_reachable = lambda user, tid: None   # T2512: own test, test_t2512_config_files.py
R._fm_path = lambda tid, tenant=None: os.path.join(tmp, f'fm_{tid}.json')
json.dump({'fields': {'field_1': E}}, open(R._fm_path(10), 'w'))
import backend.permissions as P                       # noqa: E402
P.blocked_cols_for_request = lambda user, tid: set()


def fm(user):
    return json.loads(R.get_field_meta('10', user=user).body)['fields']['field_1']


R.effective_role = lambda u: (((u.get('user') or {}).get('roles')) or [u.get('role')])[0]
R.can_design = lambda u: bool(u.get('designer'))
check('route: role1 gets the redacted entry', 'ai_fill' in fm(TECH) and 'prompt' not in fm(TECH)['ai_fill'])
check('route: a designer gets the full entry', fm({**TECH, 'designer': True})['ai_fill'].get('prompt') == 'SECRET PROMPT')
check('route: owner gets the full entry', fm({**TECH, 'role': 'owner', 'user': {'roles': ['owner'], 'role': 'owner'}})['editRoles'] == ['owner', 'role3'])

print(f'\n{PASS} passed, {len(FAIL)} failed')
sys.exit(1 if FAIL else 0)
