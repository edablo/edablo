#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2426 -- a page config served CUT DOWN in View-As cannot be saved back.

Tab A (Designer) refetches while tab B is in View-As (the preview is in the
SESSION, so it holds for every tab); tab B leaves; tab A saves. Before: the
stripped copy overwrote the page -- the rev guard cannot notice, stripping keeps
the rev. Now: 409 while View-As is on, nothing written; 200-path untouched after.
  python3 backend/scripts/test_save_in_view_as.py
"""
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from fastapi import HTTPException                       # noqa: E402
from backend import router_pageconfig as PC             # noqa: E402

PASS, FAIL = 0, []
def check(l, c, x=None):
    global PASS
    if c: PASS += 1
    else: FAIL.append(l + ('' if x is None else f' [{x}]'))

class Reached(Exception): pass
PC.can_design = lambda u: True
import backend.pat_inverse_guard as G
G.guard_page_save = lambda *a, **k: (_ for _ in ()).throw(Reached())   # the first thing after the guard
PC_roles = {'preview': set()}
import backend.permissions_common as C
C.view_as_preview = lambda u: PC_roles['preview']   # T2463: the guard asks this, not gate_roles != effective_roles

def save():
    try:
        PC.save_page_config('p', {'pageId': 'p', 'views': []}, {'tenant_id': 't'}); return 200
    except Reached: return 'passed'
    except HTTPException as e: return (e.status_code, (e.detail or {}).get('error') if isinstance(e.detail, dict) else e.detail)

check('no View-As: the save goes on', save() == 'passed')
PC_roles['preview'] = {'role1'}
r = save()
check('View-As on (session-wide, any tab): 409 view_as_active', r == (409, 'view_as_active'), r)
PC_roles['preview'] = set()
check('after leaving View-As the same save goes on', save() == 'passed')
print(f"{PASS} passed, {len(FAIL)} failed")
for f in FAIL: print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
