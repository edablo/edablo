#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2678 -- GET /api/sidebar/config gives a caller who cannot design their own
menu entries only.

  python3 backend/scripts/test_t2678_sidebar_config.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend import router_sidebar as S                 # noqa: E402

FULL = {'globalColor': '#111', 'panel_roles': {'x': 1}, 'sections': [
    {'id': 'open', 'label': 'Open', 'subs': [{'id': 'a', 'label': 'Orders'},
                                            {'id': 'b', 'label': 'Payroll', 'ownerOnly': True},
                                            {'id': 'c', 'label': 'Parked', 'hidden': True}]},
    {'id': 'shut', 'label': 'Management', 'visibleTo': ['role2'], 'subs': [{'id': 'd', 'label': 'Board'}]}]}
DESIGN = [False]
S.interface_namespace = lambda current, draft: 'live'
S._sdir = lambda *a: '/nonexistent'
S._sf = lambda current, name, ns='live': name
S._read = lambda path, default: {'full_config.json': FULL, 'labels.json': {'b': 'Payroll'}}.get(path, default)
S._logo_file = lambda *a: (None, None)
S.can_design = lambda current: DESIGN[0]
S.gate_roles = lambda current: {'role1'}

got = S.get_sidebar_config(current={'tenant_id': 't'})
assert [s['id'] for s in got['full']['sections']] == ['open'], got
assert [s['id'] for s in got['full']['sections'][0]['subs']] == ['a'], got
assert not any(w in str(got) for w in ('Payroll', 'Management', 'Parked', 'Board')), got
assert got['labels'] == {} and len(FULL['sections']) == 2, got

DESIGN[0] = True
got = S.get_sidebar_config(current={'tenant_id': 't'})
assert got['full'] is FULL and got['labels'] == {'b': 'Payroll'}, got
print('OK')
