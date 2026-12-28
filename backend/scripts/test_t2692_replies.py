#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2692: what an answer carries follows the role.

The forms of a table are served as the caller is shown them; a parent row
without its table is no parent; a timeline shift asks the field gate before it
validates; a link chip is named by a column the role may see.

Real: the routes and helpers named above. Replaced: files, schema reads, writes.

    python3 backend/scripts/test_t2692_replies.py
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from fastapi import HTTPException                       # noqa: E402
from backend import permissions_fields as PF            # noqa: E402
from backend import router_recordform as R              # noqa: E402
from backend import router_timeline as TL               # noqa: E402
from backend import baserow_rows_common as BC           # noqa: E402
from backend import table_reach as TR                   # noqa: E402

FAILED = []


def check(name, cond, detail=""):
    print(("PASS  " if cond else "FAIL  ") + name + (("  => " + str(detail)) if detail and not cond else ""))
    if not cond:
        FAILED.append(name)


USER = {'tenant_id': 't', 'session': {}, 'user': {'roles': ['role1']}}
OWNER = {'tenant_id': 't', 'session': {}, 'user': {'roles': ['owner']}}

print('-- record forms --')
tmp = tempfile.mkdtemp()
w = lambda fid, **kw: {'type': 'field', 'config': dict(fieldId=fid, **kw)}
FORMS = {'forms': [{'formId': 'fm_a', 'name': 'A', 'alsoSet': {'field_1': {'field_2': 'x'}}, 'sections': [
    {'id': 's1', 'header': {}, 'body': {'widgets': {'a': w('field_1'), 'b': w('field_9', defaultValue='500', locked=True),
                                                    'c': dict(w('field_1'), config={'fieldId': 'field_1', 'visibleTo': ['role2']})},
                                        'grid': [{'i': 'a'}, {'i': 'b'}, {'i': 'c'}]}},
    {'id': 's2', 'header': {'visibleTo': ['role2'], 'title': 'Managers'}, 'body': {'widgets': {}, 'grid': []}},
]}]}
json.dump(FORMS, open(os.path.join(tmp, '10.json'), 'w'))
R._path = lambda tid, tenant, ns: os.path.join(tmp, f'{tid}.json')
R.require_table_in_tenant = R.require_table_reachable = lambda *a, **k: None
R.interface_namespace = lambda user, draft: 'live'
PF.field_role_blocked_cols = lambda tid, roles, tenant=None, if_open=False: {'field_9'}
DESIGNER = []
R.can_design = lambda user: bool(DESIGNER)


def served(user):
    return json.loads(R.get_record_forms('10', draft=0, user=user).body)['forms'][0]


f = served(USER)
body = f['sections'][0]['body']
check('a section of another role is not served', [s['id'] for s in f['sections']] == ['s1'], f['sections'])
check('nor a widget of another role, nor one on a hidden field', sorted(body['widgets']) == ['a'], body['widgets'])
check('...their grid cells go with them', [g['i'] for g in body['grid']] == ['a'], body['grid'])
check('alsoSet stays on the server', 'alsoSet' not in f)
DESIGNER.append(1)
f = served(USER)
check('a designer gets the stored form',
      len(f['sections']) == 2 and len(f['sections'][0]['body']['widgets']) == 3 and 'alsoSet' in f)
DESIGNER.clear()
check('so does the owner', len(served(OWNER)['sections']) == 2)

print('-- parent row --')
SEEN = []
R.add_linked_allowed = lambda *a, **kw: False
R._require_widget_access = R._require_widget_op = R._require_write_table = lambda *a, **kw: None
R._enforce_form = lambda tid, tenant, form, data, pctx, *a, **kw: SEEN.append(dict(pctx)) or {'stop': 'here'}
try:
    R.submit_record_form('10', {'formId': 'fm_a', 'data': {}, 'parentCtx': {'rowId': 512, 'linkFieldId': 3}},
                         pageId='p', widgetId='w', recordTableId=None, user=USER)
except HTTPException:
    pass
check('a row id without its table is dropped', SEEN == [{'linkFieldId': 3}], SEEN)

print('-- timeline shift --')
ORDER = []
TL.require_table_read = lambda *a: 10
TL._all_rows = lambda *a: [{'id': 1, 'Start': '2026-01-01'}]
TL._reject_hidden_write = lambda cur, p, w, tid, keys: ORDER.append(sorted(keys)) or (_ for _ in ()).throw(
    HTTPException(403, 'No access to this field'))
TL.validate_write = lambda *a, **kw: ORDER.append('validate') or {'Decision': {'from': 'secret'}}
try:
    TL.timeline_shift('10', {'rowId': 1, 'days': 0, 'startField': 'Decision', 'dependsField': 'x',
                             'rootPatch': {'Decision': None}}, current=USER)
    status = 200
except HTTPException as e:
    status = e.status_code
check('the field gate answers before any validation', status == 403 and ORDER == [['Decision']], (status, ORDER))

print('-- link chip label --')
BC.label_field = lambda cur, tid, models: (11, True)
def chip(*hidden):
    BC._perm_field_blocked = lambda current, tid: set(hidden)
    return BC.chip_label_col(None, 5, 'field_12', USER)


check('a visible label column stays', chip() == 'field_12')
check('a hidden one gives way to the primary', chip('field_12') == 'field_11')
check('both hidden: no column', chip('field_11', 'field_12') is None)

print('-- match key on a table no page shows --')
from backend import router_baserow_write as W           # noqa: E402
W.update_row_core = lambda *a, **kw: {'id': 7, 'Id': 7, 'Notes': 'stored'}
R._match_within_link_scope = lambda *a: True
R._merge_parent_links = lambda tid, rid, data, *a: data
R._upsert_match = lambda *a, **kw: [7]
for reach, expected in ((set(), False), ({10}, True), (None, True)):
    TR.reachable_tables = lambda user, reach=reach: reach
    res = json.loads(R._upsert_submit(10, 't', 'field_1', {}, {'Name': 'k'}, USER, {}, set(), set(), set(), None).body)
    check('reach %r: %s' % (reach, 'the record' if expected else 'the id alone'),
          ('Notes' in res) is expected and res['rowId'] == 7, res)

print("FAILED: %s" % FAILED if FAILED else "ALL PASS")
sys.exit(1 if FAILED else 0)
