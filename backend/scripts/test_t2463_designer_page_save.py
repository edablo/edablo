#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2463 (R2-36) -- a NON-owner designer can save a page when View-As is off.

Regression of T2416: gate_roles() adds 'owner' for every builder, so the old guard
`gate_roles(u) != effective_roles(u)` was always true for a designer whose real role
is not 'owner' -> 409 view_as_active on every save. Real permission helpers here (no
role mocks, unlike test_save_in_view_as.py): the guard must follow view_as_preview().
  python3 backend/scripts/test_t2463_designer_page_save.py
"""
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from fastapi import HTTPException                       # noqa: E402
from backend import router_pageconfig as PC             # noqa: E402
import backend.pat_inverse_guard as G                   # noqa: E402

PASS, FAIL = 0, []
def check(l, c, x=None):
    global PASS
    if c: PASS += 1
    else: FAIL.append(l + ('' if x is None else f' [{x}]'))

class Reached(Exception): pass
G.guard_page_save = lambda *a, **k: (_ for _ in ()).throw(Reached())   # first thing after the View-As guard

def user(roles, designer, view_as=None):
    return {'tenant_id': 't', 'user': {'roles': roles, 'designer': designer},
            'session': {'view_as': view_as} if view_as else {}}

def save(u):
    try:
        PC.save_page_config(None, 'p', {'pageId': 'p', 'views': []}, u); return 'passed'
    except Reached: return 'passed'
    except HTTPException as e:
        return (e.status_code, e.detail.get('error') if isinstance(e.detail, dict) else e.detail)

check('non-owner designer, View-As off: save goes on', save(user(['role1'], True)) == 'passed', save(user(['role1'], True)))
check('owner+designer, View-As off: save goes on', save(user(['owner'], True)) == 'passed')
check('non-owner designer, View-As on: 409', save(user(['role1'], True, ['role2'])) == (409, 'view_as_active'), save(user(['role1'], True, ['role2'])))
check('owner+designer, View-As on: 409', save(user(['owner'], True, ['role2'])) == (409, 'view_as_active'))
check('non-designer: 403', save(user(['role1'], False))[0] == 403)
print(f"{PASS} passed, {len(FAIL)} failed")
for f in FAIL: print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
