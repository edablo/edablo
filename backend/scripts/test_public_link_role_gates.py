#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2370 -- the four signed-in public-link routes are judged by the ROLE.

A public link reads its context fields and writes its editable ones WITHOUT an
account (the submit runs with skip_edit_roles), so minting, listing and revoking
one is as strong as reading and writing those fields. Until T2370 the routes
asked only "signed in, table in the workspace". Measured on the sandbox
2026-12-14, as a role with a row rule, one hidden and one read-only field: a
link to a row outside the rule showing the hidden field on a public URL, a link
making the read-only field editable, the full URL list of a table the role has
no way to, and a 200 on revoking the owner's link.

What is asserted here, each with its counter-case (owner / designer unchanged):
  mint    403 hidden field in context · 403 read-only or hidden field as editable
          or prefill · 404 row outside the boundary · 403 table with no way to it
  list    same table/row gates · a link the caller could not have minted is absent
  revoke  author, owner or designer only · 404 for a link on a table/row out of reach
  fields  hidden fields absent · read-only ones not offered as editable
  key     the automation key path (mint_link with no gate) is untouched

Offline: every database and config read is replaced by a known answer.
Run: python3 backend/scripts/test_public_link_role_gates.py
"""
import datetime
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from fastapi import HTTPException                       # noqa: E402
from backend import router_public_form as PFORM         # noqa: E402
from backend import router_public_links as R            # noqa: E402
from backend import public_form_mint as M               # noqa: E402
from backend import table_reach as TR                   # noqa: E402
from backend import permissions as P                    # noqa: E402
from backend import baserow_rows_common as BRC          # noqa: E402

PASS, FAIL = 0, []


def check(label, cond, detail=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(label + ('' if detail is None else f'  [{detail}]'))


def status(fn, *a, **kw):
    """-> ('ok', result) or (http status, detail)."""
    try:
        return 'ok', fn(*a, **kw)
    except HTTPException as e:
        return e.status_code, e.detail


# ── the world: table 10 (reachable), table 20 (no way to it) ─────────────────
FIELDS = [
    {'id': 1, 'name': 'Name', 'type': 'text', 'primary': True},
    {'id': 2, 'name': 'Notes', 'type': 'long_text'},      # hidden from the role
    {'id': 3, 'name': 'Owner', 'type': 'text'},           # read-only for the role
    {'id': 4, 'name': 'Status', 'type': 'text'},
]
OWNER = {'tenant_id': 't', 'session': {'login': 'boss@x'}, 'user': {'roles': ['owner']}}
TECH = {'tenant_id': 't', 'session': {'login': 'tech@x'}, 'user': {'roles': ['role1']}}
OTHER = {'tenant_id': 't', 'session': {'login': 'other@x'}, 'user': {'roles': ['role1']}}
SCOPE = {3, 4, 5}          # rows of table 10 the role may see; None for the owner


def _is_owner(cur):
    return 'owner' in ((cur or {}).get('user') or {}).get('roles', [])


def _reach(current, tid):
    if not _is_owner(current) and int(tid) != 10:
        raise HTTPException(status_code=403, detail='This table is not available for your role')


R.require_table_in_tenant = lambda tid, tenant: None
M.require_table_in_tenant = lambda tid, tenant: None
R._ensure_table = PFORM._ensure_table = lambda: None
M.validate_write = lambda *a, **kw: None     # prefill validation reads the schema from PG
R._fields_for = PFORM._fields_for = lambda tid: FIELDS      # mint_link reads them from the public module
PFORM._row_for = lambda tid, rid: {'id': rid}
PFORM._base_url_for = lambda tenant: 'https://t.example'   # the tenant registry is in PG: 20 s per link where there is none
TR.require_table_reachable = _reach
TR.unrestricted = _is_owner
P.blocked_cols_for_request = lambda cur, tid: set() if _is_owner(cur) else {'field_2'}
P.edit_blocked_cols_for_request = lambda cur, tid: set() if _is_owner(cur) else {'field_3'}
BRC._row_scope_ids = lambda tid, cur: None if _is_owner(cur) else SCOPE
# T2437 p3: the panel-right check (a widget offering the link) has its own test,
# test_public_link_panel_right.py; here the role holds that right.
R._panel_offers_link = lambda cur, tid, mode: True


class _Cur:
    def __init__(self, db):
        self.db, self.last = db, None
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def execute(self, sql, args=None):
        self.db.sql.append(' '.join(sql.split()))
        s = sql.lstrip().upper()
        if s.startswith('INSERT'):
            self.db.inserted.append(args)
            self.last = [(99, datetime.datetime(2030, 1, 1))]
        elif s.startswith('UPDATE'):
            self.db.revoked.append(args[0])
            self.last = [(args[0],)]
        elif 'FROM PANEL.FORM_LINKS WHERE ID' in ' '.join(s.split()):
            row = self.db.links.get(args[0])
            self.last = [(row['table_id'], row['mode'], row['row_id'], row['by'])] if row else []
        else:   # the list query
            self.last = self.db.list_rows
    def fetchone(self): return self.last[0] if self.last else None
    def fetchall(self): return list(self.last or [])


class _DB:
    def __init__(self):
        self.sql, self.inserted, self.revoked, self.links, self.list_rows = [], [], [], {}, []
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def cursor(self): return _Cur(self)
    def close(self): pass


DB = _DB()
R.pg_connect = lambda **kw: DB
M.pg_connect = lambda **kw: DB


def mint(current, **body):
    DB.inserted.clear()
    body.setdefault('tableId', 10)
    body.setdefault('mode', 'update')
    if body['mode'] == 'update':
        body.setdefault('rowId', 3)
    body.setdefault('editableFields', ['Name'])
    return status(R.create_public_link, body=body, current=current)


# ── mint ─────────────────────────────────────────────────────────────────────
s, d = mint(TECH, contextFields=['Status'])
check('CONTROL a role mints a link on a visible row with visible, editable fields', s == 'ok', (s, d))
check('...and the row is written to the database', len(DB.inserted) == 1)

s, d = mint(TECH, contextFields=['Notes'])
check('a field HIDDEN from the role is refused as context (403)', s == 403, (s, d))
check('...nothing was inserted', not DB.inserted)
check('...and the answer does not name the hidden field', 'Notes' not in str(d), d)

s, d = mint(TECH, editableFields=['Owner'])
check('a field READ-ONLY for the role is refused as editable (403)', s == 403, (s, d))
s, d = mint(TECH, editableFields=['Notes'])
check('a field hidden from the role is refused as editable (403)', s == 403, (s, d))
s, d = mint(TECH, mode='create', prefill={'Owner': 'x'})
check('a read-only field is refused as PREFILL -- a prefill is a write (403)', s == 403, (s, d))
s, d = mint(TECH, contextFields=['Owner'])
check('CONTROL a read-only field is fine as CONTEXT: the role may read it', s == 'ok', (s, d))

s, d = mint(TECH, rowId=9)
check('a row OUTSIDE the role\'s row boundary answers 404, like every read of it', s == 404, (s, d))
check('...nothing was inserted', not DB.inserted)
s, d = mint(TECH, tableId=20, mode='create')
check('a table the role has no way to answers 403', s == 403, (s, d))

s, d = mint(OWNER, rowId=9, contextFields=['Notes'], editableFields=['Owner'])
check('CONTROL the owner mints on any row with any field', s == 'ok', (s, d))
s, d = mint(OWNER, tableId=20, mode='create')
check('CONTROL the owner mints on any table', s == 'ok', (s, d))

# The gate runs on the lists AS STORED -- inside mint_link, after a designed
# form has been projected -- and the automation key passes no gate at all.
seen = []
DB.inserted.clear()
M.mint_link('t', 'key@x', {'tableId': 10, 'rowId': 9, 'mode': 'update',
                           'editableFields': ['Owner'], 'contextFields': ['Notes']})
check('CONTROL the automation key (mint_link with no gate) mints as before (T852)',
      len(DB.inserted) == 1)
DB.inserted.clear()
M.mint_link('t', 'x', {'tableId': 10, 'mode': 'create', 'editableFields': ['Name'],
                       'contextFields': ['Status'], 'prefill': {'Owner': 'v'}},
            field_gate=lambda tid, e, c, p: seen.append((tid, e, c, p)))
check('mint_link hands the gate the table and the three resolved lists',
      seen == [(10, ['Name'], ['Status'], ['Owner'])], seen)


def _refuse(tid, e, c, p):
    raise HTTPException(status_code=403, detail='gate')


DB.inserted.clear()
s, d = status(M.mint_link, 't', 'x', {'tableId': 10, 'rowId': 3, 'mode': 'update',
                                      'editableFields': ['Name']}, field_gate=_refuse)
check('a gate that refuses stops the mint BEFORE the insert', s == 403 and not DB.inserted, (s, DB.inserted))

# ── list ─────────────────────────────────────────────────────────────────────
NOW = datetime.datetime(2030, 1, 1, tzinfo=datetime.timezone.utc)


def _row(lid, row_id, ef, cf, by='boss@x', upsert=False, prefill=None, form=None):
    return (lid, f'tok{lid}', row_id, ef, cf, None, NOW, True, None, None, 0, by, NOW, None,
            form, False, upsert, prefill or {}, None, None)


DB.list_rows = [
    _row(1, 3, ['Name'], ['Status']),      # plain link on a visible row
    _row(2, 9, ['Name'], []),              # row outside the boundary
    _row(3, 3, ['Name'], ['Notes']),       # carries a hidden field
    _row(4, 4, ['Owner'], []),             # makes a read-only field editable
]


def listed(current, **kw):
    kw.setdefault('tableId', 10)
    kw.setdefault('rowId', None)
    kw.setdefault('mode', 'update')
    s, d = status(R.list_public_links, current=current, **kw)
    return s, ([l['id'] for l in d['links']] if s == 'ok' else d)


s, ids = listed(TECH)
check('the list shows a role ONLY the links it could have minted', (s, ids) == ('ok', [1]), (s, ids))
s, ids = listed(OWNER)
check('CONTROL the owner sees every link', (s, ids) == ('ok', [1, 2, 3, 4]), (s, ids))
s, ids = listed(TECH, rowId=9)
check('listing the links of a row outside the boundary answers 404', s == 404, (s, ids))
s, ids = listed(TECH, tableId=20, mode='create')
check('listing the links of a table with no way to it answers 403', s == 403, (s, ids))

# T2460 (R2-13): the list hands out the same URL the mint does, so it asks for the
# same right to share, and an upsert link is not shown to a role bounded by rows.
from backend import row_scope as RS                      # noqa: E402
RS.row_scope_ids = lambda tid, cur: None if _is_owner(cur) else SCOPE
_links = DB.list_rows
DB.list_rows = [_row(5, None, ['Name'], []), _row(6, None, ['Name'], [], upsert=True),
                _row(7, None, ['Name'], [], prefill={'Owner': 'x'})]
s, ids = listed(TECH, mode='create')
check('a row-bounded role is not shown an UPSERT link, nor one prefilling a read-only field',
      (s, ids) == ('ok', [5]), (s, ids))
check('CONTROL the owner sees all three', listed(OWNER, mode='create') == ('ok', [5, 6, 7]), listed(OWNER, mode='create'))
RS.row_scope_ids = lambda tid, cur: None
check('CONTROL a role with no row rule sees the upsert link it could have made',
      listed(TECH, mode='create') == ('ok', [5, 6]), listed(TECH, mode='create'))
# T2735: a link with a form is listed by the lists the form has now.
_forms = {'fm_ok': {'editable': ['Name'], 'locked': [('Status', {})], 'unsupported_free': []},
          'fm_ro': {'editable': ['Owner'], 'locked': [], 'unsupported_free': []},
          'fm_hid': {'editable': ['Name'], 'locked': [('Notes', {})], 'unsupported_free': []}}
R._project_form = lambda tenant, tid, fid: _forms.get(fid)
DB.list_rows = [_row(8, None, ['Name'], [], form='fm_ok'), _row(9, None, ['Name'], [], form='fm_ro'),
                _row(10, None, ['Name'], [], form='fm_hid'), _row(11, None, ['Name'], [], form='fm_gone')]
s, ids = listed(TECH, mode='create')
check('a form link is judged by its form of today', (s, ids) == ('ok', [8, 11]), (s, ids))
check('CONTROL the owner sees them all', listed(OWNER, mode='create') == ('ok', [8, 9, 10, 11]))
R._panel_offers_link = lambda cur, tid, mode: mode == 'update'
check('a role the panel offers no create link gets no create links (403)', listed(TECH, mode='create')[0] == 403, listed(TECH, mode='create'))
check('...and the owner still does', listed(OWNER, mode='create')[0] == 'ok')
R._panel_offers_link = lambda cur, tid, mode: True
DB.list_rows = _links

# ── revoke ───────────────────────────────────────────────────────────────────
DB.links = {
    1: {'table_id': 10, 'mode': 'update', 'row_id': 3, 'by': 'tech@x'},
    2: {'table_id': 10, 'mode': 'update', 'row_id': 3, 'by': 'boss@x'},
    3: {'table_id': 10, 'mode': 'update', 'row_id': 9, 'by': 'boss@x'},
    4: {'table_id': 20, 'mode': 'create', 'row_id': None, 'by': 'boss@x'},
}


def revoke(current, lid):
    DB.revoked.clear()
    s, d = status(R.revoke_public_link, link_id=lid, current=current)
    return s, list(DB.revoked)


check('CONTROL the author revokes their own link', revoke(TECH, 1) == ('ok', [1]), revoke(TECH, 1))
s, done = revoke(TECH, 2)
check('somebody else\'s link is refused (403) and NOT revoked', (s, done) == (403, []), (s, done))
s, done = revoke(OTHER, 1)
check('...for every non-author of the same role too', (s, done) == (403, []), (s, done))
s, done = revoke(TECH, 3)
check('a link on a row outside the boundary answers 404 -- as if it did not exist',
      (s, done) == (404, []), (s, done))
s, done = revoke(TECH, 4)
check('a link on a table with no way to it answers 404', (s, done) == (404, []), (s, done))
check('an unknown link id answers 404', revoke(TECH, 77)[0] == 404)
for lid in (1, 2, 3, 4):
    s, done = revoke(OWNER, lid)
    check(f'CONTROL the owner revokes any link (#{lid})', (s, done) == ('ok', [lid]), (s, done))

# ── fields ───────────────────────────────────────────────────────────────────
s, d = status(R.public_link_field_candidates, tableId=10, current=TECH)
by = {f['name']: f for f in d['fields']} if s == 'ok' else {}
check('the field list does not offer a field hidden from the role', s == 'ok' and 'Notes' not in by, (s, list(by)))
check('...and a read-only field is listed but NOT as editable or prefillable',
      'Owner' in by and not by['Owner']['editable'] and not by['Owner']['prefill'], by.get('Owner'))
check('CONTROL an ordinary field stays editable', bool(by.get('Name', {}).get('editable')))
s, d = status(R.public_link_field_candidates, tableId=20, current=TECH)
check('the field list of a table with no way to it answers 403', s == 403, (s, d))
s, d = status(R.public_link_field_candidates, tableId=10, current=OWNER)
by = {f['name']: f for f in d['fields']} if s == 'ok' else {}
check('CONTROL the owner is offered every field, editable',
      set(by) == {'Name', 'Notes', 'Owner', 'Status'} and by['Owner']['editable'], by)

# ── a rule set that cannot be read refuses ───────────────────────────────────
_orig = P.blocked_cols_for_request


def _boom(cur, tid):
    raise RuntimeError('field_meta unreadable')


P.blocked_cols_for_request = _boom
s, d = mint(TECH, contextFields=['Status'])
check('unreadable field rules REFUSE the mint (503), never "nothing is hidden"', s == 503, (s, d))
P.blocked_cols_for_request = _orig

print(f'{PASS} passed, {len(FAIL)} failed')
for f in FAIL:
    print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
