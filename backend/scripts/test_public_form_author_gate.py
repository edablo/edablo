#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2393 -- a public create link on a table with "Who can see this table" set.

The visitor has no role, and an empty role set is shut out of every such table,
so every submission ended in 502 public_form_save_failed. The link's AUTHOR now
answers the visibility gates, with the roles they hold at submit time.

Real here: submit_public_form, create_row_core, _reject_hidden_write, the
table_access file, the field gate, unrestricted/hidden_for. Replaced: Baserow,
PG and the users table. The counterpart against a real server is in the ticket.

  python3 backend/scripts/test_public_form_author_gate.py
"""
import contextlib
import io
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from fastapi import HTTPException                       # noqa: E402
from backend import audit, upsert, tenant_users         # noqa: E402
from backend import baserow_rows_common as BRC          # noqa: E402
from backend import permissions_fields as PF            # noqa: E402
from backend import router_ai_fill as AIF               # noqa: E402
from backend import router_baserow_write as W           # noqa: E402
from backend import router_public_form as R             # noqa: E402
from backend import table_access as TA                  # noqa: E402

PASS, FAIL = 0, []


def check(label, cond, extra=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(label + ('' if extra is None else f'  [{extra}]'))


T, TID = 't', 10
tmp = tempfile.mkdtemp()
TA.tenant_settings_dir = lambda t: os.path.join(tmp, str(t))
COLS = {'Name': 'field_1', 'Salary': 'field_2', 'Mail': 'field_3'}
META = {}
PF._table_fields_and_links = lambda t: [(1, None), (2, None), (3, None)] if int(t) == TID else []
PF._field_meta_fields = lambda t, tenant=None: META
PF._dependency_graph = lambda: ({}, {}, {})


class _Conn:
    def cursor(self): return self
    def close(self): pass


BRC._pg = lambda: _Conn()
BRC.field_name_map = lambda cur, tid: dict(COLS)
BRC._row_scope_ids = lambda tid, current: None   # T2681: no row rule here; test_public_link_row_t2681 judges it
W._schema_maps = lambda tid: ({n: 'SingleLineText' for n in COLS}, {})
W._apply_create_defaults = lambda *a: None
W._field_title_to_col = lambda tid: dict(COLS)
W._strip_blocked_row = lambda cur, tid, row, *a: row
VALIDATED_AS = []
W.validate_write = lambda tid, payload, tenant, **kw: VALIDATED_AS.append(kw.get('roles')) or None
W.log_change = audit.log_change = R.log_change = lambda *a, **kw: None
AIF.spawn_recompute = lambda *a, **kw: None
SAVED, PATCHED = [], []
W._br_as_user = lambda cur, url, method, body: SAVED.append((cur['session']['login'], dict(body))) or {'id': 7}
R._public_patch_row = lambda tid, rid, values, syn, lid: PATCHED.append((rid, dict(values)))
R._rate_limit = lambda request: None
R.validate_write = lambda *a, **kw: None   # T2402: the upsert-match branch validates now; rules are judged in test_public_form_upsert_validate
R._guard_public = lambda link, request: None
R._guard.spend = lambda link, body: None           # T2638: judged in test_public_form_guard
R._uses.is_full = lambda link: False
R._uses.one_today = lambda link: contextlib.nullcontext()
R._claim_create_use = lambda lid: (1, None)
RELEASED = []
R._release_create_use = RELEASED.append

USERS = {
    'boss@x': {'roles': ['owner'], 'active': True},
    'tech@x': {'roles': ['role1'], 'active': True},
    'kadry@x': {'roles': ['role8'], 'active': True},
    'design@x': {'roles': ['role1'], 'active': True, 'designer': True},
    'gone@x': {'roles': ['owner'], 'active': False},
}
tenant_users.get_tenant_user = lambda login, tenant: USERS.get(login) if tenant == T else None
LINK = {}
R._load_link = lambda token: LINK


def submit(by, values=None, viewer=None, **link):
    SAVED.clear(); PATCHED.clear(); RELEASED.clear(); VALIDATED_AS.clear(); LINK.clear()
    LINK.update({'id': 5, 'tenant_id': T, 'table_id': TID, 'mode': 'create', 'created_by': by,
                 'editable_fields': ['Name', 'Salary', 'Mail'], 'prefill': {}, 'form_id': None})
    LINK.update(link)
    R._login_gate = lambda l, request: viewer
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        try:
            res = 200, R.submit_public_form('tok', None, {'values': values or {'Name': 'Ada'}})
        except HTTPException as e:
            res = e.status_code, e.detail
    return res[0], res[1], out.getvalue()


s, d, _ = submit('tech@x')
check('CONTROL no table setting: a submission is saved', s == 200 and len(SAVED) == 1, (s, d))
s, d, _ = submit('nobody@x')
check('CONTROL no table setting, unknown author: saved, as before', s == 200, (s, d))

# ── the table-level setting ──────────────────────────────────────────────────
TA.set_table_roles(T, TID, ['owner'])
s, d, _ = submit('boss@x')
check('owner-only table, link of the owner: SAVED (the T2393 bug)', s == 200 and SAVED == [('boss@x', {'Name': 'Ada'})], (s, d, SAVED))
check('...the field rules still judge a stranger, not the author', VALIDATED_AS == [set()], VALIDATED_AS)
TA.set_table_roles(T, TID, ['role8'])
check('table open to role8, link of a role8 person: saved', submit('kadry@x')[0] == 200)
# T2416 (the maintainer 2026-12-16): a designer sees every table like the owner, so a
# designer's link is no longer shut out by the table setting.
check('table open to role8, link of a designer (role1): saved -- a designer sees all data (T2416)',
      submit('design@x')[0] == 200)
for by, why in (('tech@x', 'a person whose role is shut out'),
                ('gone@x', 'a deactivated owner'), ('nobody@x', 'a deleted author')):
    s, d, log = submit(by)
    check(f'...link of {why}: refused, nothing saved, use returned', s == 502 and not SAVED and RELEASED == [5], (s, d))
    check('......the visitor reads the generic sentence, the log has the reason',
          d == R._GENERIC_SAVE_FAIL and 'status=403' in log and 'table=10' in log, (d, log))
USERS['kadry@x']['roles'] = ['role1']
check('the author loses the role: the same link stops saving', submit('kadry@x')[0] == 502)
USERS['kadry@x']['roles'] = ['role8']

# ── require-login links: the link is the authority, the person the signature ──
tech = {'tenant_id': T, 'session': {'login': 'tech@x'}, 'user': {'roles': ['role1']}}
s, d, _ = submit('kadry@x', viewer=tech)
check('sign-in link: saved under the signed-in person', s == 200 and SAVED[0][0] == 'tech@x', (s, d, SAVED))
check('...whose own role answers the field rules', VALIDATED_AS == [{'role1'}], VALIDATED_AS)
boss = {'tenant_id': T, 'session': {'login': 'boss@x'}, 'user': {'roles': ['owner']}}
check('...and an owner signing in does not revive a link whose author is shut out',
      submit('tech@x', viewer=boss)[0] == 502)

# ── matching an existing record ──────────────────────────────────────────────
R._project_form = lambda *a, **kw: {'editable': ['Name', 'Mail'], 'locked': [], 'required': set(),
                                    'upsertKey': 'Mail', 'visibleWhen': {}, 'fieldIdByName': {}, 'schemaMap': {}}
R._load_form = lambda *a, **kw: {'upsertKeyFieldId': 'field_3'}
R._merge_locks = lambda proj, values: dict(values)
R._apply_visibility = lambda proj, values: None
upsert.resolve_key_field = lambda tid, fid: {'fid': 3}
upsert.key_lock = lambda tid, fld: contextlib.nullcontext()
answers = {}
for by in ('kadry@x', 'tech@x'):
    for hit in ([], [42]):
        upsert.match_ids = lambda *a, _h=hit, **kw: list(_h)
        s, d, _ = submit(by, {'Name': 'Ada', 'Mail': 'a@b.c'}, form_id='f', allow_upsert=True)
        answers[by, bool(hit)] = (s, str(d), len(SAVED), len(PATCHED))
check('match link of an allowed author: inserts, or updates the match',
      (answers['kadry@x', False][0], answers['kadry@x', False][2:]) == (200, (1, 0))
      and (answers['kadry@x', True][0], answers['kadry@x', True][2:]) == (200, (0, 1)), answers)
check('match link of a shut-out author: the SAME refusal whether the key exists or not',
      answers['tech@x', False] == answers['tech@x', True] and answers['tech@x', True][0] == 502
      and answers['tech@x', True][2:] == (0, 0), answers)

# ── a field hidden by roleAccess ─────────────────────────────────────────────
TA.set_table_roles(T, TID, [])
META['field_2'] = {'roleAccess': ['role8']}
check('hidden field, author may see it: saved', submit('kadry@x', {'Salary': '1'})[0] == 200)
check('...author may not: refused', submit('tech@x', {'Salary': '1'})[0] == 502 and not SAVED)
check('...the same link without that field: saved', submit('tech@x', {'Name': 'Ada'})[0] == 200)
check('...as a fixed value of the link: refused too', submit('tech@x', prefill={'Salary': '1'})[0] == 502)
check('...a designer is not narrowed by field, as at mint time', submit('design@x', {'Salary': '1'})[0] == 200)
META.clear()
s, d, _ = submit('boss@x', {'Other': 'x'})
check('a field outside the form is still the generic 404, for an owner\'s link too', s == 404 and not SAVED, (s, d))

# ── T2460 (R2-14): a link to ONE existing record answers to its author too ───
FIELDS = [{'id': 1, 'name': 'Name', 'type': 'text'}, {'id': 2, 'name': 'Salary', 'type': 'text'},
          {'id': 3, 'name': 'Mail', 'type': 'text'}]
R._fields_for = lambda tid: FIELDS
R._row_for = lambda tid, rid: {'id': rid, 'Name': 'Ada', 'Salary': '900', 'Mail': 'a@b.c'}
R._field_meta_for = lambda *a, **kw: {}
R._bump_use_count = lambda lid: None
CLAIMED = []
R._claim_single_use = lambda lid: CLAIMED.append(lid) or True
UPD = dict(mode='update', row_id=42, editable_fields=['Name'], context_fields=['Salary'], single_use=True)


def opened(by, **link):
    LINK.clear()
    LINK.update({'id': 5, 'tenant_id': T, 'table_id': TID, 'created_by': by, 'prefill': {}, 'form_id': None,
                 'expires_at': None, **UPD, **link})
    R._login_gate = lambda l, request: None
    try:
        return 200, R.get_public_form('tok', None)
    except HTTPException as e:
        return e.status_code, e.detail


def both(by, **link):
    CLAIMED.clear()
    return opened(by, **link)[0], submit(by, **{**UPD, **link})[0], len(PATCHED), len(CLAIMED)


check('update link of an active author: opens and saves', both('tech@x') == (200, 200, 1, 1), both('tech@x'))
for by, why in (('gone@x', 'a deactivated'), ('nobody@x', 'a deleted')):
    check(f'update link of {why} author: dead, nothing written, the single use not spent',
          both(by) == (404, 404, 0, 0), both(by))
META['field_2'] = {'roleAccess': ['role8']}
check('update link showing a field its author may no longer see: dead', both('tech@x') == (404, 404, 0, 0), both('tech@x'))
check('...the same link without that field works', both('tech@x', context_fields=[]) == (200, 200, 1, 1))
check('...and so does the link of somebody who may see it', both('kadry@x') == (200, 200, 1, 1), both('kadry@x'))
META.clear()
TA.set_table_roles(T, TID, ['role8'])
check('update link whose author lost the table: dead', both('tech@x') == (404, 404, 0, 0), both('tech@x'))
check('...an author the table is open to: works', both('kadry@x') == (200, 200, 1, 1))
TA.set_table_roles(T, TID, [])

# ── unreadable rules refuse; other callers of the core are untouched ─────────
TA._CACHE.clear()
with open(TA.path_for(T), 'w') as f:
    f.write('{broken')
s, d, log = submit('tech@x')
check('unreadable table rules refuse the submission', s == 502 and not SAVED and 'status=503' in log, (s, log))
TA._CACHE.clear(); os.remove(TA.path_for(T))
TA.set_table_roles(T, TID, ['role8'])
try:
    W.create_row_core(TID, {'Name': 'x'}, tech, skip_edit_roles=True)
    check('without write_gate the core still judges its caller (403)', False)
except HTTPException as e:
    check('without write_gate the core still judges its caller (403)', e.status_code == 403)

print(f'{PASS} passed, {len(FAIL)} failed')
for f in FAIL:
    print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
