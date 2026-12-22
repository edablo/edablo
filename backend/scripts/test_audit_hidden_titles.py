#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2414 p.3 + p.4 -- the record history and the activity stream.

p.3: values of hidden columns were redacted, but `field_titles` came from a full
     SELECT of the table's fields -> the NAME of every hidden column ("Salary")
     reached a role that may not see it. Both endpoints must now leave them out.
p.4: GET /api/audit/record read panel.audit_log by (table_id, row_id) only: no
     tenant, no action allow-list (recovery_* admin actions were visible). It must
     filter like the stream does.

  python3 backend/scripts/test_audit_hidden_titles.py
"""
import json, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from backend import router_audit as RA                  # noqa: E402

PASS, FAIL = 0, []
def check(label, cond, extra=None):
    global PASS
    if cond: PASS += 1
    else: FAIL.append(label + ('' if extra is None else f'  [{extra}]'))

SQL = []
class Cur:
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def execute(self, sql, params=None):
        self.sql = ' '.join(str(sql).split()); SQL.append((self.sql, list(params or [])))
    def fetchall(self):
        if 'FROM database_field' in self.sql:
            if 'table_id = ANY' in self.sql:
                return [(10, 1, 'Name'), (10, 2, 'Salary')]
            return [(1, 'Name'), (2, 'Salary')]
        return []
    def fetchone(self): return [0]
class Conn:
    def cursor(self): return Cur()
    def close(self): pass
    def rollback(self): pass

RA.pg_connect = lambda **kw: Conn()
RA.require_table_in_tenant = lambda t, ten: None
RA.require_table_reachable = lambda u, t: None
RA._require_rows_in_scope = lambda *a: None
RA.purge_old = lambda: None
RA._preview_roles = lambda u: None
RA._rh.read_row_history = lambda cur, t, r: []
RA._row_scope_ids = lambda tid, cur: None
USER = {'tenant_id': 'tt', 'user': {'roles': ['role1']}}

RA.blocked_cols_for_request = lambda u, t: {'field_2'}
body = json.loads(RA.get_record_history(table_id=10, row_id=5, limit=50, offset=0, _user=USER).body)
check('record: a visible column keeps its name', body['field_titles'].get('field_1') == 'Name', body['field_titles'])
check('record: a hidden column name is NOT sent', 'field_2' not in body['field_titles'], body['field_titles'])
sel = [s for s in SQL if 'FROM panel.audit_log' in s[0]][0]
check('record: audit_log is filtered by tenant', 'tenant_id=%s' in sel[0] and sel[1][0] == 'tt', sel)
check('record: ... and by the row-action allow-list',
      'action = ANY(%s)' in sel[0] and any(isinstance(p, list) and 'update' in p for p in sel[1]), sel)
check('record: recovery_* admin actions are not in the allow-list',
      not any(isinstance(p, list) and any(str(a).startswith('recovery') for a in p) for p in sel[1]), sel[1])

RA.blocked_cols_for_request = lambda u, t: set()
body = json.loads(RA.get_record_history(table_id=10, row_id=5, limit=50, offset=0, _user=USER).body)
check('record CONTROL: a role with no hidden column gets every name', set(body['field_titles']) == {'field_1', 'field_2'}, body['field_titles'])

RA.blocked_cols_for_request = lambda u, t: {'field_2'}
RA._stream_scope = lambda u, ids: (set(ids), {})
body = json.loads(RA.get_tables_activity(ids='10', since=None, limit=50, offset=0, _user=USER).body)
check('stream: hidden column name is NOT sent', 'field_2' not in body['field_titles'].get('10', {}), body['field_titles'])
check('stream: visible column name is', body['field_titles'].get('10', {}).get('field_1') == 'Name', body['field_titles'])

print(f"{PASS} passed, {len(FAIL)} failed")
for f in FAIL: print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
