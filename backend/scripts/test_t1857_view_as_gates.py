#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_t1857_view_as_gates.py
# T1857 -- View-As is enforced by the server's data/interface gates (gate_roles).
#
# The bug: an owner previewing the Produkcja role set saw northwind "Panel Pracownika"
# fully populated, while the real Produkcja login got 403 on every read (the
# widget filters on fields whose roleAccess is owner-only). Every gate read
# effective_roles, which ignores session['view_as'], so the preview showed what
# the role is refused.
#
# Contract pinned here:
#   1. owner + session view_as=[X]  -> gates judge as X (narrowing);
#   2. owner without view_as        -> unchanged (owner);
#   3. NON-owner with a forged view_as (even 'owner') -> its own roles, nothing
#      gained -- the preview cannot widen;
#   4. view_as containing 'owner' or only junk -> falls back to the real set;
#   5. effective_roles itself is unchanged (admin/identity gates still see the
#      owner, so leaving View-As keeps working).
#
# Pure: NO network, NO PG, NO disk (field_meta seam stubbed, page config seam
# stubbed). Runs standalone and from the CI backend/scripts/test_*.py loop.
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
_envp = os.path.join(ROOT, '.env')
if os.path.exists(_envp):
    for _line in open(_envp):
        _line = _line.strip()
        if _line and not _line.startswith('#') and '=' in _line:
            _k, _v = _line.split('=', 1)
            os.environ.setdefault(_k, _v.strip().strip(chr(34)).strip(chr(39)))

import backend.permissions as perms
import backend.permissions_fields as perms_fields

PASS = []
FAIL = []


def check(name, cond, extra=''):
    (PASS if cond else FAIL).append(name)
    print(('  OK   ' if cond else '  FAIL ') + name + ((' -- ' + extra) if (extra and not cond) else ''))


def cur(roles, view_as=None, tenant_id='t'):
    """deps.get_current_user shape: REAL roles on user, View-As on the session."""
    return {'user': {'roles': roles}, 'role': roles[0] if roles else None,
            'tenant_id': tenant_id, 'session': {'view_as': view_as}}


PROD = ['role1', 'role4', 'role5', 'role6', 'role7']   # the northwind Produkcja set
OWNER = cur(['owner'])
OWNER_AS_PROD = cur(['owner'], view_as=PROD)

print('T1857 View-As enforced by the data gates:')

print('\n[1] gate_roles derivation')
check('owner, no preview -> owner', perms.gate_roles(OWNER) == {'owner'})
check('owner previewing Produkcja -> the Produkcja set', perms.gate_roles(OWNER_AS_PROD) == set(PROD))
check('owner previewing a scalar slot -> that slot', perms.gate_roles(cur(['owner'], view_as='role3')) == {'role3'})
check('preview naming owner is stripped -> falls back to owner',
      perms.gate_roles(cur(['owner'], view_as=['owner'])) == {'owner'})
check('preview of junk only -> falls back to owner',
      perms.gate_roles(cur(['owner'], view_as=['bogus'])) == {'owner'})
check('NON-owner with forged preview=owner gains nothing',
      perms.gate_roles(cur(['role2'], view_as=['owner'])) == {'role2'})
check('NON-owner with forged preview=role9 keeps its own roles',
      perms.gate_roles(cur(['role2'], view_as=['role9'])) == {'role2'})
check('no session key at all -> real roles', perms.gate_roles({'user': {'roles': ['owner']}, 'tenant_id': 't'}) == {'owner'})
check('preview_roles is the same derivation', perms.preview_roles(OWNER_AS_PROD) == perms.gate_roles(OWNER_AS_PROD))
check('effective_roles still ignores View-As (admin gates keep the owner)',
      perms.effective_roles(OWNER_AS_PROD) == {'owner'})

print('\n[2] field gates (the Panel Pracownika case)')
_TABLE = 859
_FM = {
    'field_8619': {'roleAccess': ['owner']},          # owner-only checkbox used by the page filter
    'field_8605': {'editRoles': ['owner']},           # everyone sees, only owner writes
    'field_9368': {},
}
_orig_fm = perms_fields._field_meta_fields
perms_fields._field_meta_fields = lambda table_id, tenant_id=None: _FM
try:
    check('owner: nothing blocked', perms.blocked_cols_for_request(OWNER, _TABLE) == set())
    check('owner previewing Produkcja: owner-only field blocked (same as the real login)',
          perms.blocked_cols_for_request(OWNER_AS_PROD, _TABLE) == {'field_8619'})
    check('real Produkcja login: owner-only field blocked',
          perms.blocked_cols_for_request(cur(PROD), _TABLE) == {'field_8619'})
    check('owner previewing Produkcja: owner-only write field blocked',
          perms.edit_blocked_cols_for_request(OWNER_AS_PROD, _TABLE) == {'field_8605'})
    check('owner without preview may write it', perms.edit_blocked_cols_for_request(OWNER, _TABLE) == set())
    # the exact 403 the real login gets from /data, now reproduced in the preview
    from fastapi import HTTPException
    from backend.filter_field_gate import reject_blocked_filter_fields
    _filters = '{"filter_type":"AND","filters":[],"groups":[{"filter_type":"OR","filters":[{"field":"field_8619","type":"boolean","value":"true"}],"groups":[]}]}'
    _rows = [(8619, 'Czy wyswietlac w zadaniach', 'booleanfield'), (8605, 'Nazwisko i imie', 'textfield')]

    def _status(current):
        try:
            reject_blocked_filter_fields(_filters, _rows, perms.blocked_cols_for_request(current, _TABLE))
            return 200
        except HTTPException as e:
            return e.status_code
    check('data filter gate: owner -> pass', _status(OWNER) == 200)
    check('data filter gate: owner previewing Produkcja -> 403 like the real login',
          _status(OWNER_AS_PROD) == 403, str(_status(OWNER_AS_PROD)))
    check('data filter gate: real Produkcja -> 403', _status(cur(PROD)) == 403)
finally:
    perms_fields._field_meta_fields = _orig_fm

print('\n[3] widget gate')
_CFG = {'pageId': 'pg_x', '_v': 3, 'views': [{'id': 'v1', 'label': 'V', 'sections': [
    {'id': 's1', 'header': {'visible': False}, 'body': {'kind': 'composer', 'layout': [
        {'id': 'w_office', 'type': 'master_detail', 'x': 0, 'y': 0, 'w': 24, 'h': 8,
         'config': {'envelope': {'_v': 2, 'type': 'data', 'shared': {
             'tableId': '859', 'permissions': {}}},
                    'visibleTo': ['role2'], 'ownerOnly': False}}]}}]}]}
_orig_load = perms._load_page_config
perms._load_page_config = lambda page_id, tenant_id=None: _CFG
try:
    check('owner reaches a role2-only widget', perms.is_widget_accessible(OWNER, 'pg_x', 'w_office') is True)
    check('owner previewing Produkcja is refused it (like the real login)',
          perms.is_widget_accessible(OWNER_AS_PROD, 'pg_x', 'w_office') is False)
    check('owner previewing role2 reaches it', perms.is_widget_accessible(cur(['owner'], view_as=['role2']), 'pg_x', 'w_office') is True)
finally:
    perms._load_page_config = _orig_load

print('\n%d passed, %d failed' % (len(PASS), len(FAIL)))
if FAIL:
    print('FAILED: ' + ', '.join(FAIL))
    sys.exit(1)
