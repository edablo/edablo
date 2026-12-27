#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2402 -- a public form that MATCHES an existing row answers to validate_write.

Before: the create-mode upsert branch called _public_patch_row straight away, so
a stranger who knew a key could write a value Min/Max, Unique or a stage
transition would have refused in update mode. Also pinned here: the single-use
claim now needs an unexpired link, and a row-scoped minter cannot mint an
upsert link.

  python3 backend/scripts/test_public_form_upsert_validate.py
"""
import contextlib
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from fastapi import HTTPException                       # noqa: E402
from backend import router_public_form as R            # noqa: E402
from backend import router_public_links as L           # noqa: E402
from backend import upsert                             # noqa: E402

PASS, FAIL = 0, []


def check(label, cond, extra=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(label + ('' if extra is None else f'  [{extra}]'))


PATCHED, CALLS = [], []
R.author_write_gate = lambda link: (lambda tid, keys: None)
R._load_form = lambda *a, **kw: {'upsertKeyFieldId': 'field_3'}
upsert.resolve_key_field = lambda tid, fid: {'fid': 3}
upsert.key_lock = lambda tid, fld: contextlib.nullcontext()
upsert.match_ids = lambda *a, **kw: [42]
R._public_patch_row = lambda tid, rid, vals, syn, lid: PATCHED.append((rid, dict(vals)))
import backend.router_baserow_write as W                 # noqa: E402
W.create_row_core = lambda *a, **kw: {'id': 1}
R._log_public_create = lambda *a, **kw: None

LINK = {'id': 5, 'tenant_id': 't', 'allow_upsert': True, 'form_id': 'f'}
PROJ = {'upsertKey': 'Mail'}
PAYLOAD = {'Mail': 'a@b.c', 'Qty': 99}


def run(verdict):
    PATCHED.clear(); CALLS.clear()
    def vw(tid, values, tenant, row_id=None, roles='unset', **kw):
        CALLS.append((tid, dict(values), tenant, row_id, roles))
        return verdict
    R.validate_write = vw
    try:
        R._public_create_or_update(10, LINK, PROJ, dict(PAYLOAD), dict(PAYLOAD), {})
        return 200
    except HTTPException as e:
        return e.status_code


check('match + rules say no: 422, nothing patched', run({'Qty': {'code': 'max', 'params': {}}}) == 422 and not PATCHED)
check('...the write was judged as a STRANGER (roles=None) on the matched row',
      CALLS and CALLS[0][3] == 42 and CALLS[0][4] is None and 'Mail' not in CALLS[0][1], CALLS)
check('match + rules say yes: patched', run({}) == 200 and PATCHED == [(42, {'Qty': 99})], PATCHED)

# ── single use needs an unexpired link ──────────────────────────────────────
SQL = []
class _Cur:
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def execute(self, sql, params=None): SQL.append(sql)
    def fetchone(self): return (1,)
class _Conn:
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def cursor(self): return _Cur()
    def close(self): pass
R._uses.pg_connect = lambda **kw: _Conn()   # T2638: the counters live in public_form_uses
R._claim_single_use(5)
check('single-use claim carries expires_at > now()', SQL and 'expires_at > now()' in SQL[0], SQL)

# ── a row-scoped minter cannot mint an upsert link ──────────────────────────
L.require_table_in_tenant = lambda tid, t: None
L._require_link_table = lambda *a, **kw: None
L._require_panel_link_right = lambda *a, **kw: None
L.mint_link = lambda *a, **kw: {'ok': True}
import backend.row_scope as RS                            # noqa: E402
cur = {'tenant_id': 't', 'session': {'login': 'x@x'}}
def mint(scope, **body):
    RS.row_scope_ids = lambda tid, current: scope
    try:
        return L.create_public_link({'tableId': 10, 'mode': 'create', **body}, cur)
    except HTTPException as e:
        return e.status_code
check('scoped role + allowUpsert: 403', mint({1, 2}, allowUpsert=True) == 403)
check('scoped role, plain create link: allowed', mint({1, 2}) == {'ok': True})
check('unscoped + allowUpsert: allowed', mint(None, allowUpsert=True) == {'ok': True})

print(f'{PASS} passed, {len(FAIL)} failed')
for f in FAIL:
    print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
