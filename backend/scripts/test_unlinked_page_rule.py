#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2426 p.1 (the maintainer 2026-12-17): a page with no menu entry is readable only by owner
and designer, unless it has its own role list.
  python3 backend/scripts/test_unlinked_page_rule.py
"""
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from backend import table_reach as TR                    # noqa: E402
import backend.permissions_common as PCM                 # noqa: E402

PASS, FAIL = 0, []
def check(l, c, x=None):
    global PASS
    if c: PASS += 1
    else: FAIL.append(l + ('' if x is None else f' [{x}]'))

FULL = {'sections': [{'id': 'a', 'subs': [{'url': '/panel/menu_page'}]}]}
CFG = {
    'menu_page': {'views': [{'sections': []}]},
    'x_test': {'views': [{'sections': []}]},                                        # no role list
    'x_open_view': {'views': [{'visibleTo': ['role2'], 'sections': []}]},          # own list: role2
    'x_top': {'visibleTo': ['role1'], 'views': []},                                # own list at the top: role1
    'x_empty_list': {'visibleTo': [], 'views': [{'visibleTo': [], 'sections': []}]},
}
TR.sidebar_config = lambda tenant, ns=None: FULL
TR.gate_namespace = lambda current: 'live'
PCM._load_page_config = lambda pid, tenant=None, ns=None: CFG.get(pid)

def blocked(pid, roles, unrestricted=False, unlinked=True):
    TR.unrestricted = lambda current: unrestricted
    TR.gate_roles = lambda current: roles
    return TR.nav_page_blocked({'tenant_id': 't'}, pid, unlinked_blocks=unlinked)

R1 = {'role1'}
check('menu page: readable (unchanged)', blocked('menu_page', R1) is False)
check('unlinked page without a role list: blocked for an ordinary role', blocked('x_test', R1) is True)
check('...also with an empty role list', blocked('x_empty_list', R1) is True)
check('unlinked page: owner reads it', blocked('x_test', {'owner'}, unrestricted=True) is False)
check('unlinked page: designer (unrestricted) reads it', blocked('x_test', R1, unrestricted=True) is False)
check('own view list names the role: readable', blocked('x_open_view', {'role2'}) is False)
check('own view list names another role: blocked', blocked('x_open_view', R1) is True)
check('own top-level list names the role: readable', blocked('x_top', R1) is False)
check('page that exists nowhere is not "unlinked": not blocked', blocked('no_such_page', R1) is False)
check('built-in pages are never blocked', blocked('home', R1) is False and blocked('default', R1) is False)
check('unlinked_blocks=False still asks the menu only', blocked('x_test', R1, unlinked=False) is False)
TR.unrestricted = lambda current: False
check('T2455: the default blocks an unlinked page (the widget gates use it)', TR.nav_page_blocked({'tenant_id': 't'}, 'x_test') is True)
print(f"{PASS} passed, {len(FAIL)} failed")
for f in FAIL: print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
