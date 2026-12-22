#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2139: table-level role visibility ("who may see this table").

The case that asked for it (northwind, 2026-11-03): 869 Rozliczenia pracownikow was
read by role "Zadania" through the link 859.field_8615, and hiding it took 18
per-field roleAccess edits plus two on link fields -- with every FUTURE field
born open. Here the same shape is built on stubs (no database, throwaway
tenant_settings dir) and the table-level setting must do all of it at once:

  * the table drops out of table_reach for a role outside the list (also for a
    designer viewing as themselves, and through the one-hop link walk);
  * every field of the table is blocked -- including one added afterwards;
  * a link field INTO the table is blocked for every reader, and re-admitted
    as a masked column (value "No access", no id, no name) by the row readers;
  * a lookup elsewhere that reads the table through that link is blocked too;
  * an unreadable file refuses (it is a FieldMetaUnreadable), never opens.

  python3 backend/scripts/test_table_access.py
"""
import json, os, sys, tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
PASS, FAIL = 0, []


def ok(label, cond, extra=""):
    global PASS
    if cond:
        PASS += 1; print("PASS  " + label)
    else:
        FAIL.append(label); print("FAIL  " + label + ("  => " + str(extra) if extra else ""))


tmp = tempfile.mkdtemp()
from backend import table_access as ta
from backend import permissions_fields as pf
from backend import table_reach as tr
from backend.permissions_common import FieldMetaUnreadable
from fastapi import HTTPException

ta.tenant_settings_dir = lambda t: os.path.join(tmp, str(t))

# Schema stubs: 869 = hidden table (fields 1,2), 859 = visible table with a link
# 8615 -> 869, a lookup 8616 reading 869.field_2 THROUGH 8615, and a plain 8617.
CAT = {869: [(1, None), (2, None)], 859: [(8615, 869), (8616, None), (8617, None)]}
pf._table_fields_and_links = lambda t: CAT.get(int(t), [])
META = {}
pf._field_meta_fields = lambda t, tenant=None: META.get(int(t), {})
EDGES = {8616: {2, 8615}}
TABLE_OF = {1: 869, 2: 869, 8615: 859, 8616: 859, 8617: 859}
BY_TABLE = {859: [8616]}
pf._dependency_graph = lambda: (EDGES, TABLE_OF, BY_TABLE)

T = 'northwind'
ok('no file -> nothing hidden', ta.hidden_tables({'role1'}, T) == set())

ta.set_table_roles(T, 869, ['role8'])
with open(ta.path_for(T)) as f:
    ok('stored flat, one entry', json.load(f) == {'version': 1, 'tables': {'869': ['role8']}})
ok('role outside the list: table hidden', ta.hidden_tables({'role1'}, T) == {869})
ok('role in the list: visible', ta.hidden_tables({'role8'}, T) == set())
ok('composed roles: one listed role admits', ta.hidden_tables({'role1', 'role8'}, T) == set())
ok('owner: never hidden', ta.hidden_tables({'owner'}, T) == set())

b1 = pf.field_role_blocked_cols(869, {'role1'}, T)
ok('every field of the hidden table is blocked', b1 == {'field_1', 'field_2'}, b1)
ok('Kadry (role8) sees every field', pf.field_role_blocked_cols(869, {'role8'}, T) == set())

CAT[869].append((3, None)); pf_cache = getattr(pf, '_TA_CACHE', {}); pf_cache.clear()
ok('a field added later is blocked at once (inherits)',
   'field_3' in pf.field_role_blocked_cols(869, {'role1'}, T))

b2 = pf.field_role_blocked_cols(859, {'role1'}, T)
ok('a link INTO the hidden table is blocked for every reader', 'field_8615' in b2, b2)
ok('a lookup through that link is blocked (dependency walk)', 'field_8616' in b2, b2)
ok('an unrelated field stays visible', 'field_8617' not in b2, b2)
ok('role8: nothing on 859 blocked', pf.field_role_blocked_cols(859, {'role8'}, T) == set())

ok('the link is re-admitted as a MASKED column', pf.masked_link_cols(859, {'role1'}, T) == {'field_8615'})
ok('no mask for a role that may see the table', pf.masked_link_cols(859, {'role8'}, T) == set())
META[859] = {'field_8615': {'roleAccess': ['role8']}}
ok('a per-field roleAccess that hides the column wins over the mask',
   pf.masked_link_cols(859, {'role1'}, T) == set())
META.clear()

row = {'id': 7, 'Pracownik': [{'id': 12, 'value': 'Kowalski - 10/2026'}], 'Empty': [], 'x': 1}
pf.mask_link_values(row, {'Pracownik', 'Empty'})
ok('masked value: no id, no name', row['Pracownik'] == [{'id': None, 'value': 'No access', 'noAccess': True}], row)
ok('masked empty cell stays empty', row['Empty'] == [])
ok('unmasked cells untouched', row['x'] == 1 and row['id'] == 7)

# table_reach: the page shows 869 to everyone, yet role1 must not reach it.
tr._base_tables = lambda cur: {859, 869}
tr._hop_tables = lambda cur, base: {869}
caps = {}
tr.can_design = lambda cur: bool(caps.get('designer'))


def user(roles, view_as=None):
    sess = {'view_as': view_as} if view_as else {}
    return {'tenant_id': T, 'user': {'roles': roles}, 'session': sess}


r = tr.reachable_tables(user(['role1']))
ok('reachable set drops the hidden table (page AND hop)', r == {859}, r)
ok('role8 keeps it', 869 in tr.reachable_tables(user(['role8'])))
try:
    tr.require_table_reachable(user(['role1']), 869); ok('role1 refused on 869', False)
except HTTPException as e:
    ok('role1 refused on 869 (403)', e.status_code == 403)
caps['designer'] = True
try:
    tr.require_table_reachable(user(['role1']), 869); ok('designer (non-owner) refused too', False)
except HTTPException as e:
    ok('designer (non-owner) refused too (403)', e.status_code == 403)
caps.clear()
tr.require_table_reachable(user(['owner']), 869); ok('owner reads it', True)
ok('owner previewing role1 (View-As) is judged as role1', tr.hidden_for(user(['owner'], view_as=['role1'])) == {869}
   or tr.hidden_for(user(['owner'], view_as='role1')) == {869})

ta.set_table_roles(T, 869, ['owner'])
ok('"owner only" hides from every role', ta.hidden_tables({'role8'}, T) == {869})
ta.set_table_roles(T, 869, [])
ok('[] clears (everyone)', ta.load(T) == {})

# T2060: a table the panel creates is born owner-only; an old table without an
# entry stays open (no migration); a failed write drops the new table and raises.
dropped = []
ta.set_table_roles(T, 870, ['role8'])
ta.born_owner_only(T, 1500, lambda: dropped.append(1500))
ok('T2060 new table hidden from every non-owner role', 1500 in ta.hidden_tables({'role1', 'role8'}, T))
ok('T2060 owner still sees it', ta.hidden_tables({'owner'}, T) == set())
ok('T2060 existing entries untouched', ta.load(T).get(870) == ['role8'])
ok('T2060 a table with no entry stays open', 859 not in ta.hidden_tables({'role1'}, T))
ok('T2060 nothing dropped on success', dropped == [])
ta.set_table_roles(T, 1500, ['role1'])
ok('T2060 owner can open it to a role afterwards', 1500 not in ta.hidden_tables({'role1'}, T)
   and 1500 in ta.hidden_tables({'role2'}, T))
_real = ta.set_table_roles
def _boom(*a, **k):
    raise OSError("disk full")
ta.set_table_roles = _boom
try:
    ta.born_owner_only(T, 1501, lambda: dropped.append(1501)); ok('T2060 failed write raises', False)
except OSError:
    ok('T2060 failed write raises and drops the new table', dropped == [1501])
ta.set_table_roles = _real
ta.set_table_roles(T, 1500, []); ta.set_table_roles(T, 870, [])

with open(ta.path_for(T), 'w') as f:
    f.write('{"version": 1, "tables": {"869": ["role8"]')   # truncated write
ta._CACHE.clear()
try:
    ta.hidden_tables({'role1'}, T); ok('unreadable file refuses', False)
except FieldMetaUnreadable:
    ok('unreadable file refuses (FieldMetaUnreadable -> 503), never opens', True)

print("\n%d passed, %d failed" % (PASS, len(FAIL)))
sys.exit(1 if FAIL else 0)
