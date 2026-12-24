#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2439 point 1 -- __before_id URL injection and id-keyed fields on row writes.

Audit payload: {"__before_id": "1&user_field_names=false", "field_9999": "x"}.
Every gate looks fields up by TITLE, so "field_9999" passed all of them, and the
raw __before_id appended a second user_field_names=false that Django reads last
-> Baserow wrote field_9999 by id. Now: __before_id is an int or 422, and a key
that is not a live field title is refused before any gate runs.

Real here: create_row_core, update_row_core, _refuse_unknown_keys, _before_row_id.
Replaced: Baserow, PG, validate_write, audit.

  python3 backend/scripts/test_row_write_key_injection.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from fastapi import HTTPException                       # noqa: E402
from backend import router_ai_fill as AIF               # noqa: E402
from backend import router_baserow_write as W           # noqa: E402
from backend import row_body_keys as K                  # noqa: E402

PASS, FAIL = 0, []


def check(label, cond, extra=None):
    global PASS
    if cond:
        PASS += 1
        print('  ok  ' + label)
    else:
        FAIL.append(label + ('' if extra is None else f'  [{extra}]'))
        print('FAIL  ' + label + ('' if extra is None else f'  [{extra}]'))


COLS = {'Name': 'field_1', 'Salary': 'field_2'}
W._schema_maps = lambda tid: ({n: 'SingleLineText' for n in COLS}, {1: 'Name', 2: 'Salary'})
W._apply_create_defaults = lambda *a: None
W._field_title_to_col = K._field_title_to_col = lambda tid: dict(COLS)
W._strip_blocked_row = lambda cur, tid, row, *a: row
W._reject_hidden_write = lambda *a, **kw: None
W.validate_write = lambda *a, **kw: None
W.log_change = lambda *a, **kw: None
AIF.spawn_recompute = lambda *a, **kw: None
SCOPE_CALLS = []
W._require_rows_in_scope = lambda cur, tid, ids: SCOPE_CALLS.append(list(ids))
CALLS = []
W._make_room = lambda *a: 0   # T2584: its own test is test_row_order
W._br_as_user = lambda cur, url, method, body: CALLS.append((url, method, dict(body or {}))) or {'id': 7}
USER = {'tenant_id': 't', 'session': {'login': 'u@x'}}


def status(fn):
    try:
        fn()
        return 200
    except HTTPException as e:
        return e.status_code


print('-- create: the exact audit payload --')
CALLS.clear()
st = status(lambda: W.create_row_core(10, {'__before_id': '1&user_field_names=false', 'field_9999': 'x'}, USER))
check('audit payload refused', st == 422, st)
check('nothing reached Baserow', CALLS == [], CALLS)

print('-- create: each half of the payload alone --')
CALLS.clear()
check('injected __before_id alone -> 422',
      status(lambda: W.create_row_core(10, {'__before_id': '1&user_field_names=false', 'Name': 'a'}, USER)) == 422)
check('id-keyed field alone -> 422',
      status(lambda: W.create_row_core(10, {'field_9999': 'x', 'Name': 'a'}, USER)) == 422)
check('stale/unknown title -> 422',
      status(lambda: W.create_row_core(10, {'Nope': 'x'}, USER)) == 422)
for bad in ('1x', '-3', '1.5', True, [1], {'a': 1}):
    check(f'__before_id {bad!r} -> 422',
          status(lambda: W.create_row_core(10, {'__before_id': bad, 'Name': 'a'}, USER)) == 422)
check('still nothing reached Baserow', CALLS == [], CALLS)

print('-- create: legal bodies keep working --')
CALLS.clear(); SCOPE_CALLS.clear()
check('plain title body -> 200', status(lambda: W.create_row_core(10, {'Name': 'a', 'Salary': '1'}, USER)) == 200)
check('URL has one user_field_names, no before', CALLS and CALLS[-1][0] == '/api/database/rows/table/10/?user_field_names=true', CALLS[-1:])
check('meta keys id/Id/order accepted and not sent',
      status(lambda: W.create_row_core(10, {'id': None, 'Id': None, 'order': '1', 'Name': 'b'}, USER)) == 200
      and set(CALLS[-1][2]) == {'Name'}, CALLS[-1:])
check('__before_id int -> 200', status(lambda: W.create_row_core(10, {'__before_id': 42, 'Name': 'c'}, USER)) == 200)
check('  URL carries before=42', CALLS[-1][0].endswith('&before=42'), CALLS[-1][0])
check('  __before_id not in the body sent to Baserow', '__before_id' not in CALLS[-1][2])
check('  before row checked against the row scope', [42] in SCOPE_CALLS, SCOPE_CALLS)
check('__before_id numeric string -> 200', status(lambda: W.create_row_core(10, {'__before_id': '42', 'Name': 'c'}, USER)) == 200)
check('__before_id null -> 200, no before', status(lambda: W.create_row_core(10, {'__before_id': None, 'Name': 'c'}, USER)) == 200
      and '&before' not in CALLS[-1][0])
check('empty body -> 200 (add-row with no values)', status(lambda: W.create_row_core(10, {}, USER)) == 200)

print('-- update: same key rule --')
CALLS.clear()
W.update_row_core.__globals__['swallowed'] = lambda *a, **kw: {}
check('update with field_9999 -> 422', status(lambda: W.update_row_core(10, 5, {'field_9999': 'x'}, USER)) == 422)
check('  nothing reached Baserow', CALLS == [], CALLS)

print('-- empty schema refuses instead of waving through --')
K._field_title_to_col = lambda tid: {}
check('no field list -> 503', status(lambda: W.create_row_core(10, {'Name': 'a'}, USER)) == 503)
W._field_title_to_col = K._field_title_to_col = lambda tid: dict(COLS)

print(f'\n{PASS} passed, {len(FAIL)} failed')
sys.exit(1 if FAIL else 0)
