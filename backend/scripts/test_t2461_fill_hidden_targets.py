#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2461 (R2-28) -- POST /api/ai/fill-fields with an EMPTY fieldIds means "every AI
field of the table". The roleAccess check judged the ids in the request, so the
empty list passed it and the answer carried values of fields hidden from the role.

Real: fill_fields, authorize_fill, require_fill_access, run_fill up to and after the
model call. Replaced: schema, field_meta, database, the model.
  python3 backend/scripts/test_t2461_fill_hidden_targets.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from fastapi import HTTPException                       # noqa: E402
from backend import ai_fill_guard as G                  # noqa: E402
from backend import permissions as P                    # noqa: E402
from backend import row_access as RA                    # noqa: E402
from backend import router_ai_fill as AF                # noqa: E402

PASS, FAIL = 0, []


def check(label, cond, extra=None):
    global PASS
    if cond:
        PASS += 1
        print('  ok  ' + label)
    else:
        FAIL.append(label)
        print('FAIL  ' + label + ('' if extra is None else f'  [{extra}]'))


def f(n, title, model='textfield'):
    return {'id': f'field_{n}', 'fid': n, 'title': title, 'model': model, 'uidt': 'text'}


FIELDS = [f(1, 'Scan', 'filefield'), f(2, 'Summary'), f(9, 'Secret margin')]
AI = {'enabled': True, 'source': {'kind': 'fields'}, 'prompt': 'describe'}
META = {'field_2': {'ai_fill': AI}, 'field_9': {'ai_fill': AI}}
blocked = {'field_9'}
prompts = []


class Cur:
    def execute(self, *a): pass
    def fetchone(self): return (1,)
    def fetchall(self): return []


class Conn:
    def cursor(self): return Cur()
    def close(self): pass


def model(_m, _s, messages, **kw):
    prompts.append(str(messages[0]['content']))
    return '{"field_2": "visible", "field_9": "42 percent"}'


AF.require_table_in_tenant = lambda *a: None
AF.require_ai = lambda *a: None
AF.is_configured = lambda: True
AF._fetch_schema = lambda tid: ('T', [dict(x) for x in FIELDS])
AF.pg_connect = lambda **kw: Conn()
AF.call_messages = model
AF.validate_write = lambda *a, **kw: {}
P._field_meta_fields = lambda tid, tenant=None: META
P.effective_role = lambda u: u['role']
P.effective_roles = lambda u: {u['role']}
P.can_design = lambda u: False
hidden_for = lambda u, tid: set() if u['role'] == 'owner' else set(blocked)   # noqa: E731
P.blocked_cols_for_request = hidden_for
RA.blocked_cols_for_request = hidden_for
RA.require_row_access = lambda *a: None

TECH = {'tenant_id': 't', 'role': 'role1', 'session': {'login': 'tech@x'}}
OWNER = {'tenant_id': 't', 'role': 'owner', 'session': {'login': 'own@x'}}


def ask(who, ids):
    G._rate.clear()
    prompts.clear()
    try:
        return AF.fill_fields(AF.FillFieldsReq(tableId=10, rowId=1, fieldIds=ids), who)
    except HTTPException as e:
        return e


for ids in ([], ['', '  ']):
    r = ask(TECH, ids)
    check(f'{ids}: the visible AI field is filled', isinstance(r, dict) and r['values'] == {'field_2': 'visible'}, r)
    check(f'{ids}: the hidden field is in no part of the answer', 'field_9' not in str(r) and '42' not in str(r), r)
    check(f'{ids}: and is not computed (not in the prompt)', prompts and 'field_9' not in prompts[0] and 'Secret' not in prompts[0], prompts)

r = ask(TECH, ['field_9'])
check('hidden field named outright -> 403 as before', getattr(r, 'status_code', None) == 403, r)
blocked.add('field_2')
r = ask(TECH, [])
check('only hidden AI fields -> 400, no model call', getattr(r, 'status_code', None) == 400 and not prompts, (r, prompts))
check('  and the refusal names no field', 'Secret' not in str(getattr(r, 'detail', '')), r)
r = ask(OWNER, [])
check('the owner still gets every AI field', isinstance(r, dict) and set(r['values']) == {'field_2', 'field_9'}, r)

print(f'\n{PASS} passed, {len(FAIL)} failed')
sys.exit(1 if FAIL else 0)
