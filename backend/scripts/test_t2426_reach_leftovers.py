#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2426 part 26 leftovers -- record-layout / record-form GET ask table reach; the table list
names only reachable tables for a browser session; include_system is for owner/designer.
  python3 backend/scripts/test_t2426_reach_leftovers.py
"""
import os, sys, inspect
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from fastapi import HTTPException                       # noqa: E402
from backend import router_recordlayout as RL, router_recordform as RF, router_baserow_schema as S  # noqa: E402

PASS, FAIL = 0, []
def check(l, c, x=None):
    global PASS
    if c: PASS += 1
    else: FAIL.append(l + ('' if x is None else f' [{x}]'))
def code(fn, *a, **k):
    try: fn(*a, **k); return 200
    except HTTPException as e: return e.status_code

def deny(cur, tid):
    if int(tid) == 5: raise HTTPException(403, 'This table is not available for your role')
for m in (RL, RF):
    m.require_table_in_tenant = lambda t, ten: None
    m.require_table_reachable = deny
U = {'tenant_id': 't', 'user': {}}
check('record-layouts GET: table cut off -> 403', code(RL.get_record_layouts, '5', 0, U) == 403)
check('record-layouts GET: reachable table -> 200', code(RL.get_record_layouts, '6', 0, U) == 200)
check('record-forms GET: table cut off -> 403', code(RF.get_record_forms, '5', 0, U) == 403)
check('record-forms GET: reachable table -> 200', code(RF.get_record_forms, '6', 0, U) == 200)
check('layout handlers are sync def now', not inspect.iscoroutinefunction(RL.get_record_layouts) and not inspect.iscoroutinefunction(RL.put_record_layouts))
check('layout save is declared in audited_routes', any(r.endpoint.__name__ == 'put_record_layouts' for r in RL.router.routes))

# table list
class Cur:
    def execute(self, *a, **k): pass
    def fetchall(self): return [(1, 'Orders', 10, 'db'), (2, 'Salaries', 10, 'db'), (3, '_smoke_fixture', 10, 'db')]
class Cn:
    def cursor(self): return Cur()
    def close(self): pass
S._pg = lambda: Cn(); S.tenant_app_ids = lambda t: [10]
S.is_internal_table_name = lambda n: n.startswith('_smoke')
import backend.platform_tables as PT; PT.hidden_table_ids = lambda t: []
import backend.table_reach as TR; TR.hidden_for = lambda c: set()
import json
def titles(include, reach, designer, owner=False):
    TR.reachable_tables = lambda c: reach
    S.can_design = lambda c: designer
    S.effective_roles = lambda c: ['owner'] if owner else ['role1']
    return [t['title'] for t in json.loads(S.list_tables(include, U).body)['tables']]
check('browser role: only reachable tables named', titles(False, {1}, False) == ['Orders'])
check('owner: everything (None)', titles(False, None, False, True) == ['Orders', 'Salaries'])
check('role asking include_system gets no fixtures', titles(True, {1, 3}, False) == ['Orders'])
check('owner with include_system sees fixtures', titles(True, None, False, True) == ['Orders', 'Salaries', '_smoke_fixture'])
check('designer with include_system sees fixtures', titles(True, None, True) == ['Orders', 'Salaries', '_smoke_fixture'])
print(f"{PASS} passed, {len(FAIL)} failed")
for f in FAIL: print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
