#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2428 p.1-2 -- field WRITE routes ask the hidden-column rule the READ routes ask;
duplicate re-runs the tenant checks on a link target.
  python3 backend/scripts/test_rawdata_field_gates.py
"""
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from fastapi import HTTPException                       # noqa: E402
from backend import router_rawdata_fields as R           # noqa: E402

PASS, FAIL = 0, []
def check(l, c, x=None):
    global PASS
    if c: PASS += 1
    else: FAIL.append(l + ('' if x is None else f' [{x}]'))

class Reached(Exception): pass
CALLS = []
def br(path, **kw):
    CALLS.append((path, kw.get('method', 'GET')))
    if path.endswith('/7/'):
        return {'id': 7, 'name': 'Salary', 'type': 'link_row', 'link_row_table_id': 99}
    return []
R._require_schema_edit = lambda u: None
R.require_table_in_tenant = lambda t, ten: (_ for _ in ()).throw(HTTPException(404, 'Table not found')) if int(t) == 99 else None
R._require_field_in_table = lambda f, t: None
R.set_undo_session = lambda s: None
R.require_table_for_schema_edit = lambda t, ten, f=None, **k: None
R.guard_field_update = lambda *a, **k: None
R.guard_field_delete = lambda *a, **k: None
R._br_j = br
class _C:
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def execute(self, *a): pass
    def fetchall(self): return []
class _Cn:
    def cursor(self): return _C()
    def close(self): pass
R.pg_connect = lambda: _Cn()
USER = {'tenant_id': 't', 'user': {'roles': ['role1']}}

def call(fn, *a, **kw):
    CALLS.clear()
    try:
        fn(*a, **kw); return 200
    except HTTPException as e: return e.status_code
    except Reached: return 'reached'

R.blocked_cols_for_request = lambda u, t: {'field_7'}
check('duplicate of a hidden column -> 403, Baserow never asked', call(R.duplicate_raw_field, 5, 7, {'duplicate_data': True}, _user=USER) == 403 and CALLS == [], CALLS)
check('update of a hidden column -> 403', call(R.update_raw_field, 5, 7, {'name': 'x'}, _user=USER) == 403)
check('delete of a hidden column -> 403', call(R.delete_raw_field, 5, 7, _user=USER) == 403)
check('move of a hidden column -> 403', call(R.move_raw_field, 5, 7, {}, _user=USER) == 403)
check('options of a hidden column -> 403', call(R.add_select_options, 5, 7, {}, _user=USER) == 403)
R.blocked_cols_for_request = lambda u, t: set()
check('duplicate with a link target of another workspace -> 404 before any create', call(R.duplicate_raw_field, 5, 7, {}, _user=USER) == 404 and not any(m == 'POST' for _, m in CALLS), CALLS)
print(f"{PASS} passed, {len(FAIL)} failed")
for f in FAIL: print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
