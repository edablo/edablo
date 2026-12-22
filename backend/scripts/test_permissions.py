#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_permissions.py
# T119 -- unit tests for backend/permissions.py, the most security-critical
# module in the repo. A permission regression is the ONE bug class a client
# never reports: a restricted role that suddenly SEES too much does not know it
# sees too much. GlitchTip catches nothing (no exception thrown); the smoke test
# logs in as owner (sees everything). Deterministic tests are the only defence.
#
# Pure: NO network, NO PG, NO Baserow, NO disk. Two seams are stubbed:
#   * permissions_fields._field_meta_fields -> canned per-field overlay (disk read)
#   * tenant_manager.is_dev_tenant      -> controllable (can_develop's dev gate)
# Everything else is called for real. Runs anywhere python3 does; picked up by
# edablo-build-ok (backend/scripts/test_*.py glob) and standalone:
#   python3 backend/scripts/test_permissions.py
#
# Roles are OPAQUE SLOTS (T65): the canonical pool is owner + role1..role20; the
# legacy semantic labels (technik/biuro/manager/hr) are now only per-tenant
# DISPLAY names and DO NOT validate as pool roles. These tests therefore assert
# on canonical slots (as PROMPT_T119 section 1 requires) -- a test written with
# 'biuro' would silently exercise coerce-to-empty, not real overlap.
#
# Supersedes the older backend/scripts/test_roles.py (T56), which predated T65
# and asserted on the now-invalid legacy labels. This file is the single source
# of role/permission test truth (INSTRUKCJA: "dwie kopie tej samej logiki =
# dlug -> scal w jedno zrodlo").
#
# OUT OF SCOPE (deliberately, not gaps -- these do NOT live in permissions.py):
#   * The two-layer editability model's per-widget `editable` toggle that only
#     NARROWS the global editRoles -- enforced in the front + the router choke
#     point, not here.
#   * _reject_hidden_write / edit_blocked_cols wiring + form-path exemption
#     create_row_core(skip_edit_roles=True) -- all in router_baserow.py. This
#     file tests the PRIMITIVES the choke point consumes (field_edit_blocked_cols
#     / edit_blocked_cols_for_request); endpoint-level wiring = a future item.
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
# Defensive .env load (repo pattern) so a heavier transitive import (tenant_manager)
# resolves its config the same way the running service does. setdefault -> never
# clobbers an already-set var; PANEL_ENV is snapshot + explicitly driven below.
_envp = os.path.join(ROOT, '.env')
if os.path.exists(_envp):
    for _line in open(_envp):
        _line = _line.strip()
        if _line and not _line.startswith('#') and '=' in _line:
            _k, _v = _line.split('=', 1)
            os.environ.setdefault(_k, _v.strip().strip(chr(34)).strip(chr(39)))

import backend.permissions as perms
# T1482: the three per-field axes moved to permissions_fields. The stub below
# has to land on the module that OWNS the function -- patching the re-export
# on `perms` would leave the real disk read in place and quietly test nothing.
import backend.permissions_fields as perms_fields
import backend.tenant_manager as tm

PASS = []
FAIL = []


def check(name, cond, extra=''):
    (PASS if cond else FAIL).append(name)
    print(('  OK   ' if cond else '  FAIL ') + name + ((' -- ' + extra) if (extra and not cond) else ''))


def cur(roles=None, role=None, view_as=None, tenant_id='t',
        developer=None, designer=None):
    """Fake deps.get_current_user dict. REAL role(s) live on current['user'];
    current['role'] is the View-As-adjusted scalar and MUST be ignored by every
    enforcement path (effective_roles reads the real record)."""
    user = {}
    if roles is not None:
        user['roles'] = roles
    if role is not None:
        user['role'] = role
    if developer is not None:
        user['developer'] = developer
    if designer is not None:
        user['designer'] = designer
    return {'user': user, 'role': view_as or role or 'role1', 'tenant_id': tenant_id}


print('T119 permissions.py unit tests (opaque slots, T65):')

# ── 1. coerce_roles / validate_role_list (T56 set semantics, T65 slots) ──────
print('\n[1] coerce_roles / validate_role_list')
check('coerce scalar', perms.coerce_roles('role2') == {'role2'})
check('coerce csv', perms.coerce_roles('role2,role4') == {'role2', 'role4'})
check('coerce list', perms.coerce_roles(['role2', 'role4']) == {'role2', 'role4'})
check('coerce drops unknown', perms.coerce_roles('role2,bogus') == {'role2'})
check('coerce legacy label is NOT a pool role (T65)', perms.coerce_roles('biuro') == set())
check('coerce None -> empty', perms.coerce_roles(None) == set())
check('coerce empty -> empty', perms.coerce_roles('') == set())
check('coerce case/space', perms.coerce_roles(' ROLE2 , Role4 ') == {'role2', 'role4'})
check('validate canonical order', perms.validate_role_list(['role4', 'role2']) == ['role2', 'role4'])
check('validate owner sorts first (pool_index 0)', perms.validate_role_list(['owner', 'role2']) == ['owner', 'role2'])
check('validate dedupe', perms.validate_role_list(['role4', 'role4']) == ['role4'])
check('validate rejects unknown -> None', perms.validate_role_list(['role2', 'bogus']) is None)
check('validate empty -> None', perms.validate_role_list([]) is None)
check('validate non-list -> None', perms.validate_role_list('role2') is None)

# ── 2. effective_roles / effective_role (View-As IGNORED) ────────────────────
print('\n[2] effective_roles / effective_role (View-As ignored)')
check('eff_roles from roles list', perms.effective_roles(cur(roles=['role2', 'role4'])) == {'role2', 'role4'})
check('eff_roles legacy scalar', perms.effective_roles(cur(role='role3')) == {'role3'})
check('eff_roles owner', perms.effective_roles(cur(role='owner')) == {'owner'})
check('eff_roles ignores View-As scalar',
      perms.effective_roles(cur(roles=['role2'], view_as='owner')) == {'role2'})
check('eff_role highest slot of set', perms.effective_role(cur(roles=['role2', 'role4'])) == 'role4')
check('eff_role owner wins', perms.effective_role(cur(roles=['role2', 'owner'])) == 'owner')
check('eff_role single', perms.effective_role(cur(roles=['role2'])) == 'role2')
check('eff_role multi != owner', perms.effective_role(cur(roles=['role2', 'role4'])) != 'owner')

# ── 3. capabilities / can_design (T63 capability-only) ───────────────────────
print('\n[3] capabilities / can_design')
check('cap developer IMPLIES designer',
      perms.capabilities({'user': {'developer': True}}) == {'designer': True, 'developer': True})
check('cap designer only',
      perms.capabilities({'user': {'designer': True}}) == {'designer': True, 'developer': False})
check('cap owner has NO implied capability',
      perms.capabilities({'user': {'roles': ['owner']}}) == {'designer': False, 'developer': False})
check('cap empty dict', perms.capabilities({}) == {'designer': False, 'developer': False})
check('cap non-dict', perms.capabilities(None) == {'designer': False, 'developer': False})
check('can_design designer True', perms.can_design({'user': {'designer': True}}) is True)
check('can_design developer True (via implication)', perms.can_design({'user': {'developer': True}}) is True)
check('can_design bare owner False', perms.can_design({'user': {'roles': ['owner']}}) is False)
check('can_design no capability False', perms.can_design({'user': {'roles': ['role2']}}) is False)

# ── 4. can_develop (dev-tenant gate + T84 beta-build branch) ─────────────────
print('\n[4] can_develop (dev-tenant gate + beta PANEL_ENV branch)')
_orig_idt = tm.is_dev_tenant
_orig_env = os.environ.get('PANEL_ENV')


def _set_env(v):
    if v is None:
        os.environ.pop('PANEL_ENV', None)
    else:
        os.environ['PANEL_ENV'] = v


try:
    # can_develop does `from .tenant_manager import is_dev_tenant` at call time,
    # reading the attribute off the module object -> setattr here is picked up,
    # and the real is_dev_tenant (needs the tenant registry) is never invoked.
    tm.is_dev_tenant = lambda tid: tid == 'DEVTEN'
    dev_user = {'user': {'developer': True}, 'tenant_id': 'DEVTEN'}
    client_user = {'user': {'developer': True}, 'tenant_id': 'northwind'}
    nondev = {'user': {'designer': True}, 'tenant_id': 'DEVTEN'}

    _set_env(None)
    check('can_develop developer + dev-tenant -> True', perms.can_develop(dev_user) is True)
    check('can_develop developer + client-tenant off-beta -> False', perms.can_develop(client_user) is False)
    check('can_develop non-developer (designer) -> False', perms.can_develop(nondev) is False)

    _set_env('dev')  # T84-S6: DEV build (beta) unlocks a client tenant for a developer
    check('can_develop client-tenant + PANEL_ENV=dev (beta) -> True', perms.can_develop(client_user) is True)
    check('can_develop non-developer stays False on beta', perms.can_develop(nondev) is False)

    _set_env('live')  # LIVE build never matches the beta branch
    check('can_develop client-tenant + PANEL_ENV=live -> False', perms.can_develop(client_user) is False)
finally:
    tm.is_dev_tenant = _orig_idt
    _set_env(_orig_env)

# ── 5. can_access_widget (widget-level any-overlap + owner god-mode) ─────────
print('\n[5] can_access_widget (widget-level)')
check('widget owner god-mode over ownerOnly', perms.can_access_widget({'owner'}, {'ownerOnly': True}) is True)
check('widget ownerOnly denies non-owner', perms.can_access_widget({'role3'}, {'ownerOnly': True}) is False)
check('widget no visibleTo -> all', perms.can_access_widget({'role2'}, {}) is True)
check('widget non-dict perms -> all', perms.can_access_widget({'role2'}, None) is True)
check('widget visibleTo no overlap -> deny', perms.can_access_widget({'role2'}, {'visibleTo': ['role3']}) is False)
check('widget visibleTo overlap -> allow', perms.can_access_widget({'role2', 'role3'}, {'visibleTo': ['role3']}) is True)
check('widget union role2+role4 sees role4-only widget',
      perms.can_access_widget({'role2', 'role4'}, {'visibleTo': ['role4']}) is True)
check('widget accepts scalar (match)', perms.can_access_widget('role2', {'visibleTo': ['role2']}) is True)
check('widget accepts scalar (no match)', perms.can_access_widget('role2', {'visibleTo': ['role3']}) is False)

# ── 6. hidden_fields_for_role (per-column visibleTo, most-restrictive) ───────
print('\n[6] hidden_fields_for_role')
check('hidden owner sees all',
      perms.hidden_fields_for_role({'owner'}, [{'field_1': {'visibleTo': ['role4']}}]) == set())
check('hidden any-overlap visible, others hidden',
      perms.hidden_fields_for_role({'role2', 'role4'}, [{
          'field_1': {'visibleTo': ['role4']},   # visible via role4
          'field_2': {'visibleTo': ['role3']},   # hidden (no overlap)
          'field_3': {},                          # unrestricted
      }]) == {'field_2'})
check('hidden most-restrictive across views',
      perms.hidden_fields_for_role({'role4'}, [
          {'field_1': {'visibleTo': ['role4']}},  # one view allows role4
          {'field_1': {'visibleTo': ['role2']}},  # another excludes -> hidden
      ]) == {'field_1'})

# ── 7. Three per-field axes: roleAccess / editRoles / addRoles ───────────────
# All three read the field_meta overlay via permissions_fields._field_meta_fields; we
# stub that seam so the axis logic is exercised with ZERO disk. Owner bypasses
# each axis; empty/absent list == everyone.
print('\n[7] field_meta axes: roleAccess (visibility) / editRoles (write) / addRoles (+New)')
_TABLE = 999
_FM = {
    'field_1': {'roleAccess': ['role2'], 'editRoles': ['role3'], 'addRoles': ['role4']},
    'field_2': {'roleAccess': [], 'editRoles': [], 'addRoles': []},   # explicitly unrestricted
    'field_3': {},                                                    # no keys -> unrestricted
}
_orig_fm = perms_fields._field_meta_fields
perms_fields._field_meta_fields = lambda table_id, tenant_id=None: _FM
try:
    # -- roleAccess (visibility) --
    check('roleAccess: role2 sees field_1', perms.field_role_blocked_cols(_TABLE, {'role2'}) == set())
    check('roleAccess: role5 blocked from field_1', perms.field_role_blocked_cols(_TABLE, {'role5'}) == {'field_1'})
    check('roleAccess: owner bypass', perms.field_role_blocked_cols(_TABLE, {'owner'}) == set())
    check('roleAccess: empty list -> visible to all',
          'field_2' not in perms.field_role_blocked_cols(_TABLE, {'role9'}))
    check('roleAccess: no table -> none blocked', perms.field_role_blocked_cols(None, {'role5'}) == set())

    # -- editRoles (write, T112) --
    check('editRoles: role3 may write field_1', perms.field_edit_blocked_cols(_TABLE, {'role3'}) == set())
    check('editRoles: role2 read-only on field_1 (sees but cannot write)',
          perms.field_edit_blocked_cols(_TABLE, {'role2'}) == {'field_1'})
    check('editRoles: owner bypass', perms.field_edit_blocked_cols(_TABLE, {'owner'}) == set())
    check('editRoles: empty list -> everyone edits',
          'field_2' not in perms.field_edit_blocked_cols(_TABLE, {'role9'}))

    # -- request wrappers resolve REAL role, View-As IGNORED --
    view_as_owner_role5 = {'user': {'roles': ['role5']}, 'role': 'owner', 'tenant_id': 't'}
    check('blocked_cols_for_request uses REAL role (View-As=owner ignored)',
          perms.blocked_cols_for_request(view_as_owner_role5, _TABLE) == {'field_1'})
    view_as_owner_role2 = {'user': {'roles': ['role2']}, 'role': 'owner', 'tenant_id': 't'}
    check('edit_blocked_cols_for_request uses REAL role (View-As=owner ignored)',
          perms.edit_blocked_cols_for_request(view_as_owner_role2, _TABLE) == {'field_1'})

    # -- addRoles (+New affordance, T101-S2) --
    check('addRoles: field_add_roles reads the list', perms.field_add_roles(_TABLE, 'field_1') == ['role4'])
    check('can_add owner bypass',
          perms.can_add_on_field({'user': {'roles': ['owner']}, 'tenant_id': 't'}, _TABLE, 'field_1') is True)
    check('can_add role4 allowed',
          perms.can_add_on_field({'user': {'roles': ['role4']}, 'tenant_id': 't'}, _TABLE, 'field_1') is True)
    check('can_add role2 denied',
          perms.can_add_on_field({'user': {'roles': ['role2']}, 'tenant_id': 't'}, _TABLE, 'field_1') is False)
    check('can_add empty addRoles -> anyone',
          perms.can_add_on_field({'user': {'roles': ['role9']}, 'tenant_id': 't'}, _TABLE, 'field_2') is True)
finally:
    perms_fields._field_meta_fields = _orig_fm

# ── 8. Storage-layer role parser (tenant_manager, mirrors coerce_roles) ──────
print('\n[8] tenant_manager storage parser (_parse_roles / _primary_role)')
check('parse scalar', tm._parse_roles('role1') == ['role1'])
check('parse csv canonical order', tm._parse_roles('role4,role2') == ['role2', 'role4'])
check('parse json list', tm._parse_roles('["role4","role1"]') == ['role1', 'role4'])
check('parse empty -> floor role1', tm._parse_roles('') == ['role1'])
check('parse garbage -> floor role1', tm._parse_roles('bogus') == ['role1'])
check('parse dedupe', tm._parse_roles('role4,role4') == ['role4'])
check('parse owner sorts first', tm._parse_roles('owner,role2') == ['owner', 'role2'])
check('primary highest slot', tm._primary_role(['role2', 'role4']) == 'role4')
check('primary owner wins', tm._primary_role(['role2', 'owner']) == 'owner')
check('primary empty -> floor role1', tm._primary_role([]) == 'role1')
check('primary single', tm._primary_role(['role1']) == 'role1')

# -- 9. _governing_view_perms (page-VIEW allowlist, T861) --------------------
# The view gate shipped INERT: the panel wrote its allowlist to `roles` and no
# reader on either side ever looked at it, so "Office only" left the view in
# front of every role for months. That is exactly the bug class this file's
# header opens with -- nobody reports seeing too much. Tested on the RESOLVER
# rather than through is_widget_accessible on purpose: that one fails OPEN on a
# config it cannot load (T312), so a disk-seam test could pass on an empty read
# and prove nothing.
print('\n[9] _governing_view_perms (page-view level)')
_V3 = {'_v': 3, 'views': [
    {'id': 'v_open', 'sections': [
        {'id': 's1', 'body': {'kind': 'composer', 'layout': [{'id': 'w_open', 'type': 'table'}]}}]},
    {'id': 'v_office', 'visibleTo': ['role2'], 'sections': [
        {'id': 's2', 'body': {'kind': 'composer', 'layout': [{'id': 'w_office', 'type': 'table'}]}}]},
    {'id': 'v_legacy', 'roles': ['role2'], 'sections': [
        {'id': 's3', 'body': {'kind': 'full_bleed', 'widget': {'id': 'w_legacy', 'type': 'table'}}}]},
    {'id': 'v_owner', 'ownerOnly': True, 'sections': [
        {'id': 's4', 'body': {'kind': 'composer', 'layout': [{'id': 'w_owner', 'type': 'table'}]}}]},
]}
_V2 = {'views': [{'id': 'v2a', 'roles': ['role3'], 'layout': [{'id': 'w_v2', 'type': 'table'}]}]}
_gvp = perms._governing_view_perms

check('view unrestricted -> no allowlist', _gvp(_V3, 'w_open')['visibleTo'] is None)
check('view unrestricted allows any role',
      perms.can_access_widget({'role1'}, _gvp(_V3, 'w_open')) is True)
check('view visibleTo denies outsider',
      perms.can_access_widget({'role1'}, _gvp(_V3, 'w_office')) is False)
check('view visibleTo allows listed role',
      perms.can_access_widget({'role2'}, _gvp(_V3, 'w_office')) is True)
check('view legacy roles key read as visibleTo',
      _gvp(_V3, 'w_legacy') == {'visibleTo': ['role2'], 'ownerOnly': False})
check('view legacy roles denies outsider (full_bleed descent)',
      perms.can_access_widget({'role1'}, _gvp(_V3, 'w_legacy')) is False)
check('view ownerOnly denies every business role',
      perms.can_access_widget({'role2', 'role4'}, _gvp(_V3, 'w_owner')) is False)
check('view ownerOnly still lets owner through',
      perms.can_access_widget({'owner'}, _gvp(_V3, 'w_owner')) is True)
check('view v2 flat layout resolves too',
      _gvp(_V2, 'w_v2') == {'visibleTo': ['role3'], 'ownerOnly': False})
check('view unknown widget -> None (caller decides)', _gvp(_V3, 'w_nope') is None)
check('view non-dict cfg -> None', _gvp(None, 'w_open') is None)

# -- 10. resolve_op_context: WHICH namespace the operation gate reads (T882) ---
# The gate (T838) refuses an export whose page/widget pair resolves to nothing.
# Reading live-only made "not published yet" indistinguishable from "no context",
# so a widget the designer had just added could not be exported until Publish.
# The seam here is the disk read: _load_page_config is stubbed to RECORD the
# namespace it was asked for, so the test asserts the routing (and the can_design
# gate on it) without touching the data volume.
print('\n[10] resolve_op_context namespace (draft vs live, T882)')
_OPS_CFG = {'_v': 3, 'views': [{'id': 'v1', 'sections': [
    {'id': 's1', 'body': {'kind': 'composer', 'layout': [{'id': 'w_draft', 'type': 'table'}]}}]}]}
_seen_ns = []
_real_lpc = perms._load_page_config
perms._load_page_config = lambda pid, tid=None, ns=None: (_seen_ns.append(ns), _OPS_CFG)[1]
try:
    _designer = cur(roles=['role2'], designer=True)
    _enduser  = cur(roles=['role2'])

    _seen_ns.clear()
    _k, _w = perms.resolve_op_context(_designer, 'pg_x', 'w_draft', draft=True)
    check('designer + draft -> draft namespace', _seen_ns == [perms.NS_DRAFT], str(_seen_ns))
    check('designer + draft resolves the widget', _k == 'widget' and _w is not None)

    _seen_ns.clear()
    perms.resolve_op_context(_enduser, 'pg_x', 'w_draft', draft=True)
    check('end user + draft -> live namespace (gate holds)', _seen_ns == [perms.NS_LIVE], str(_seen_ns))

    _seen_ns.clear()
    perms.resolve_op_context(_designer, 'pg_x', 'w_draft')
    check('no draft flag -> live namespace (default)', _seen_ns == [None], str(_seen_ns))

    check('unknown widget still refuses (draft is not a free pass)',
          perms.resolve_op_context(_designer, 'pg_x', 'w_nope', draft=True) == (None, None))
    check('scoped request classifies without a widget',
          perms.resolve_op_context(_designer, None, None, scoped=True) == ('scoped', None))
finally:
    perms._load_page_config = _real_lpc

# -- 11. _governing_section_perms: the v3 SECTION cascade (T1141) -------------
# This resolver was written for the pre-v3 shape -- a `section_header` WIDGET in
# a flat layout -- and a v3 page has none, so it answered None for every widget
# on every page and the section Access tab gated nothing while looking like it
# did. Same failure MODE as the T861 view gate above (an allowlist nobody read),
# different cause: there the key was wrong, here the shape moved out from under
# a working reader. Both directions are asserted below -- the v3 branch AND the
# legacy scan, which stays live for configs that really are flat.
print('\n[11] _governing_section_perms (v3 sections + legacy section_header)')
_V3SEC = {'_v': 3, 'views': [{'id': 'v1', 'sections': [
    {'id': 's_open', 'header': {'title': 'Open'},
     'body': {'kind': 'composer', 'layout': [{'id': 'w_open', 'type': 'table'}]}},
    # The headline case from the maintainer's report: the section shuts role1 out, the
    # widget inside explicitly lists role1. The parent wins.
    {'id': 's_office', 'header': {'visibleTo': ['role2']},
     'body': {'kind': 'composer', 'layout': [
         {'id': 'w_in_office', 'type': 'table', 'shared': {'permissions': {'visibleTo': ['role1']}}}]}},
    {'id': 's_owner', 'header': {'ownerOnly': True},
     'body': {'kind': 'full_bleed', 'widget': {'id': 'w_fb', 'type': 'table'}}},
]}]}
_LEGACY = {'views': [{'id': 'v1', 'layout': [
    {'id': 'sh1', 'type': 'section_header', 'x': 0, 'y': 0, 'config': {'visibleTo': ['role3']}},
    {'id': 'w_legacy', 'type': 'table', 'x': 0, 'y': 1},
]}]}
_gsp = perms._governing_section_perms

check('v3 section without an allowlist resolves (not None)', _gsp(_V3SEC, 'w_open') == {})
check('v3 unrestricted section allows any role',
      perms.can_access_widget({'role1'}, _gsp(_V3SEC, 'w_open')) is True)
check('v3 section visibleTo resolves off header',
      _gsp(_V3SEC, 'w_in_office') == {'visibleTo': ['role2']})
check('SECTION DENIES A WIDGET THAT LISTS THE ROLE (the T1141 report)',
      perms.can_access_widget({'role1'}, _gsp(_V3SEC, 'w_in_office')) is False)
check('v3 section visibleTo allows a listed role',
      perms.can_access_widget({'role2'}, _gsp(_V3SEC, 'w_in_office')) is True)
check('v3 section ownerOnly denies a business role (full_bleed descent)',
      perms.can_access_widget({'role2'}, _gsp(_V3SEC, 'w_fb')) is False)
check('v3 section ownerOnly still lets owner through',
      perms.can_access_widget({'owner'}, _gsp(_V3SEC, 'w_fb')) is True)
check('v3 unknown widget -> None (caller decides)', _gsp(_V3SEC, 'w_nope') is None)
check('legacy section_header cascade still resolves',
      _gsp(_LEGACY, 'w_legacy') == {'visibleTo': ['role3']})
check('legacy section_header denies outsider',
      perms.can_access_widget({'role1'}, _gsp(_LEGACY, 'w_legacy')) is False)
check('section resolver on a non-dict -> None', _gsp(None, 'w_open') is None)

print('\n%d passed, %d failed' % (len(PASS), len(FAIL)))
if FAIL:
    print('FAILED: ' + ', '.join(FAIL))
    sys.exit(1)
