#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2371 -- the routes NEXT TO the row-write router ask the same two boundaries.

T1757 put the row boundary on router_baserow_write.py and wrote a gate for that
one file. Measured on the sandbox 2026-12-14, as a role with a row rule (and
with that person's API token):
  * link / unlink / batch on a row outside the rule: 200, and the row echoed back;
  * the comment thread of such a row: read, written, streamed; a comment in a
    table the role has no way to: resolved;
  * delete, duplicate, move and an empty create in a table no page of the role
    shows, by naming a widget of another table (no field in the request, so the
    field gate had nothing to refuse);
  * the options of a select in such a table: read, and extended;
  * link-usage, link-children and their count for a row outside the rule.

Every assertion has its counter-case: the SAME call on a visible row / reachable
table goes through, and the owner is not narrowed anywhere.

Offline: boundaries are replaced by known answers and the first thing AFTER the
gates raises `Reached`, so "refused before the row was touched" is observable.
Run: python3 backend/scripts/test_row_table_boundary_routes.py
"""
import asyncio
import importlib.util
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from fastapi import HTTPException                       # noqa: E402
from backend import baserow_rows_common as BRC          # noqa: E402
from backend import table_reach as TR                   # noqa: E402
from backend import permissions as P                    # noqa: E402
from backend import router_links as RL                  # noqa: E402
from backend import router_baserow_write as W           # noqa: E402
from backend import router_comments as C                # noqa: E402
from backend import router_baserow_schema as S          # noqa: E402
from backend import router_recordform as RF             # noqa: E402
from backend import router_public_form as PF            # noqa: E402
from backend import router_public_upload as U           # noqa: E402
from backend import file_tokens as FT                   # noqa: E402
from backend import edablo_mode as EM                   # noqa: E402

PASS, FAIL = 0, []


def check(label, cond, detail=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(label + ('' if detail is None else f'  [{detail}]'))


class Reached(Exception):
    """The gates let the request through to the work behind them."""


def _reached(*a, **kw):
    raise Reached()


def status(fn, *a, **kw):
    try:
        return 'ok', fn(*a, **kw)
    except HTTPException as e:
        return e.status_code, e.detail
    except Reached:
        return 'reached', None


OWNER = {'tenant_id': 't', 'session': {'login': 'boss@x'}, 'user': {'roles': ['owner'], 'role': 'owner'}}
TECH = {'tenant_id': 't', 'session': {'login': 'tech@x'}, 'user': {'roles': ['role1'], 'role': 'role1'}}
PAT = {'tenant_id': 't', 'session': {'login': 'tech@x', 'pat': 'tok1'}, 'user': {'roles': ['role1'], 'role': 'role1'}}
SCOPE = {3, 4, 5}        # rows of table 10 the role may see


def _is_owner(cur):
    return 'owner' in ((cur or {}).get('user') or {}).get('roles', [])


def _reach(current, tid):
    """Table 10: a page of the role shows it. Table 20: nothing leads there."""
    if not _is_owner(current) and int(tid) != 10:
        raise HTTPException(status_code=403, detail='This table is not available for your role')


TR.require_table_reachable = _reach
TR.unrestricted = _is_owner
TR.hidden_for = lambda cur: set()
TR.reachable_tables = lambda cur: None if _is_owner(cur) else {10}
BRC._row_scope_ids = lambda tid, cur: None if _is_owner(cur) else SCOPE
BRC._perm_resolve_op_context = lambda *a, **kw: (None, None)
BRC._perm_page_section_header = lambda *a, **kw: None

# ── 1. link routes ───────────────────────────────────────────────────────────
RL.require_table_in_tenant = lambda tid, tenant: None
RL.require_field_in_table = lambda fid, tid, cur=None: int(str(fid).replace('field_', ''))   # T2443: own test, test_tenant_ids.py
RL.require_table_reachable = _reach
RL._row_scope_ids = BRC._row_scope_ids         # link-children-count reads the scope set itself
RL.require_table_read = lambda cur, t, p=None, w=None: (_reach(cur, int(t)), int(t))[1]   # T2443: tenant + widget + reach in one call (own test: test_table_read_gate)
RL._perm_hidden_cols = _reached                # the first thing after the gates
for name, fn, extra in (
        ('add link', RL.add_link, {'body': {'targetId': 1}}),
        ('remove link', RL.remove_link, {'body': {'targetId': 1}}),
        ('batch links', RL.batch_links, {'body': {'add': [1]}})):
    for who, cur in (('session', TECH), ('token', PAT)):
        kw = dict(table_id='10', field_id='field_7', pageId=None, widgetId=None,
                  recordTableId=None, current=cur, **extra)
        s, d = status(fn, row_id=9, **kw)
        check(f'{name}: a row OUTSIDE the rule answers 404 ({who})', s == 404, (s, d))
        s, d = status(fn, row_id=3, **kw)
        check(f'{name}: CONTROL a row inside the rule goes through ({who})', s == 'reached', (s, d))
        s, d = status(fn, row_id=3, **{**kw, 'table_id': '20'})
        check(f'{name}: a table with no way to it answers 403 ({who})', s == 403, (s, d))
    s, d = status(fn, row_id=9, table_id='20', field_id='field_7', pageId=None, widgetId=None,
                  recordTableId=None, current=OWNER, **extra)
    check(f'{name}: CONTROL the owner is not narrowed', s == 'reached', (s, d))

RL._pg = _reached
s, d = status(RL.link_usage, table_id='10', row_ids='3,9', current=TECH)
check('link-usage: one row outside the rule refuses the call (404)', s == 404, (s, d))
s, d = status(RL.link_usage, table_id='20', row_ids='3', current=TECH)
check('link-usage: a table with no way to it answers 403', s == 403, (s, d))
s, d = status(RL.link_usage, table_id='10', row_ids='3,4', current=TECH)
check('link-usage: CONTROL visible rows go through', s == 'reached', (s, d))
s, d = status(RL.link_usage, table_id='20', row_ids='9', current=OWNER)
check('link-usage: CONTROL the owner is not narrowed', s == 'reached', (s, d))

RL._perm_field_blocked = _reached
s, d = status(RL.link_children, table_id='10', body={'rowId': 9, 'linkFieldId': 7}, current=TECH)
check('link-children: the children of a row outside the rule answer 404', s == 404, (s, d))
s, d = status(RL.link_children, table_id='10', body={'rowId': 3, 'linkFieldId': 7}, current=TECH)
check('link-children: CONTROL a visible parent goes through', s == 'reached', (s, d))
s, d = status(RL.link_children, table_id='10', body={'rowId': 9, 'linkFieldId': 7}, current=OWNER)
check('link-children: CONTROL the owner is not narrowed', s == 'reached', (s, d))

RL._perm_field_blocked = lambda cur, tid: set()
RL._link_related_table = lambda fid: (11, None)
RL.widget_config_filter_keys = lambda *a, **kw: set()
RL._pg = _reached
s, d = status(RL.link_children_count, table_id='10', body={'rowIds': [9, 8], 'linkFieldId': 7}, current=TECH)
check('link-children-count: parents outside the rule are ABSENT, and the database is not asked',
      s == 'ok' and json.loads(d.body) == {'counts': {}}, (s, d))
s, d = status(RL.link_children_count, table_id='10', body={'rowIds': [3, 9], 'linkFieldId': 7}, current=TECH)
check('link-children-count: CONTROL a visible parent is counted', s == 'reached', (s, d))
s, d = status(RL.link_children_count, table_id='10', body={'rowIds': [9], 'linkFieldId': 7}, current=OWNER)
check('link-children-count: CONTROL the owner is not narrowed', s == 'reached', (s, d))

# ── 2. row writes: the TABLE boundary ────────────────────────────────────────
W.require_table_in_tenant = lambda tid, tenant: None
W.require_table_for_row_delete = lambda tid, tenant: None
W._require_widget_access = _reached            # the first thing after the table gate
CTX = dict(pageId=None, widgetId=None, recordTableId=None)   # T2444: no widget named -> the reach decides
WRITES = (
    ('PATCH row', W.patch_table_record, {'row_id': 3, 'body': {}}),
    ('create row', W.create_table_row, {'body': {}}),
    ('duplicate row', W.duplicate_table_row, {'row_id': 3}),
    ('delete row', W.delete_table_row, {'row_id': 3}),
    ('bulk delete', W.bulk_delete_table_rows, {'body': {'ids': [3]}}),
    ('bulk create', W.bulk_create_table_rows, {'body': {'rows': [{}]}}),
    ('bulk patch', W.bulk_patch_table_rows, {'body': {'items': [{'id': 3}]}}),
    ('bulk duplicate', W.bulk_duplicate_table_rows, {'body': {'ids': [3]}}),
    ('move row', W.move_table_row, {'row_id': 3, 'body': {'beforeId': None}}),
)
for name, fn, extra in WRITES:
    for who, cur in (('session', TECH), ('token', PAT)):
        s, d = status(fn, table_id='20', current=cur, **CTX, **extra)
        check(f'{name}: a table the role has no way to answers 403 ({who})', s == 403, (s, d))
        s, d = status(fn, table_id='10', current=cur, **CTX, **extra)
        check(f'{name}: CONTROL a reachable table goes through ({who})', s == 'reached', (s, d))
    s, d = status(fn, table_id='20', current=OWNER, **CTX, **extra)
    check(f'{name}: CONTROL the owner is not narrowed', s == 'reached', (s, d))

# A create may land in a table the role cannot READ when the widget it names is
# ABOUT that table (the write-only form, T2147) -- the table gate must not close it.
BRC._perm_resolve_op_context = lambda *a, **kw: ('widget', {'config': {'tableId': 20}})
s, d = status(W.create_table_row, table_id='20', current=TECH, body={}, **CTX)
check('create row: CONTROL a widget that names the table still creates there (write-only form)',
      s == 'reached', (s, d))
BRC._perm_resolve_op_context = lambda *a, **kw: ('widget', {'config': {'tableId': 10}})
s, d = status(W.create_table_row, table_id='20', current=TECH, body={}, **CTX)
check('create row: a widget of ANOTHER table does not buy a create (403)', s == 403, (s, d))
s, d = status(W.delete_table_row, table_id='20', row_id=3, current=TECH, **CTX)
check('delete row: ...nor a delete', s == 403, (s, d))
BRC._perm_resolve_op_context = lambda *a, **kw: (None, None)

_orig_reach = TR.require_table_reachable
TR.require_table_reachable = lambda cur, tid: (_ for _ in ()).throw(RuntimeError('sidebar unreadable'))
s, d = status(W.delete_table_row, table_id='10', row_id=3, current=TECH, **CTX)
check('a reach that cannot be computed REFUSES (503), never "reachable"', s == 503, (s, d))
TR.require_table_reachable = _orig_reach

# ── 3. comments ──────────────────────────────────────────────────────────────
C.require_table_in_tenant = lambda tid, tenant: None
C.require_table_reachable = _reach
C.ensure_comments_table = lambda: None


class _Cur:
    def __init__(self, db): self.db, self.last = db, None
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def execute(self, sql, args=None):
        s = ' '.join(sql.split()).upper()
        if s.startswith('SELECT TABLE_ID'):
            row = self.db.comments.get(args[0])
            cols = [c.strip() for c in s[len('SELECT'):s.index('FROM')].split(',')]
            self.last = [tuple(row[c.lower()] for c in cols)] if row else []
        elif s.startswith('SELECT'):
            self.last = []
        else:
            self.db.writes.append(s.split()[0])
            self.last = [(1, 'a', 'b', None, 0, None, False)]
    def fetchone(self): return self.last[0] if self.last else None
    def fetchall(self): return list(self.last or [])


class _DB:
    def __init__(self): self.comments, self.writes = {}, []
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def cursor(self): return _Cur(self)
    def close(self): pass


DB = _DB()
DB.comments = {
    1: {'table_id': 10, 'row_id': 3, 'author': 'tech@x', 'body': 'in'},
    2: {'table_id': 10, 'row_id': 9, 'author': 'tech@x', 'body': 'out'},
    3: {'table_id': 20, 'row_id': 3, 'author': 'tech@x', 'body': 'closed table'},
    4: {'table_id': 20, 'row_id': 9, 'author': 'boss@x', 'body': 'owner, anywhere'},
}
C.pg_connect = lambda **kw: DB
C.comments_stream.push = lambda *a, **kw: None
C._notify_mentions = lambda *a, **kw: None


def wrote(fn, *a, **kw):
    DB.writes.clear()
    s, d = status(fn, *a, **kw)
    return s, list(DB.writes)


check('comments list: a row outside the rule answers 404',
      wrote(C.list_comments, table_id=10, row_id=9, current=TECH)[0] == 404)
check('comments list: CONTROL a visible row',
      wrote(C.list_comments, table_id=10, row_id=3, current=TECH)[0] == 'ok')
check('comments list: a table with no way to it answers 403',
      wrote(C.list_comments, table_id=20, row_id=3, current=TECH)[0] == 403)
s, w = wrote(C.add_comment, C.CommentIn(table_id=10, row_id=9, body='x'), current=TECH)
check('comment add: a row outside the rule answers 404 and writes nothing', (s, w) == (404, []), (s, w))
s, w = wrote(C.add_comment, C.CommentIn(table_id=10, row_id=3, body='x'), current=TECH)
check('comment add: CONTROL a visible row is written', (s, w) == ('ok', ['INSERT']), (s, w))
for name, call in (
        ('edit', lambda cid, cur: wrote(C.edit_comment, cid, C.CommentPatch(body='y'), current=cur)),
        ('resolve', lambda cid, cur: wrote(C.resolve_comment, cid, C.ResolveIn(resolved=True), current=cur)),
        ('delete', lambda cid, cur: wrote(C.delete_comment, cid, current=cur))):
    s, w = call(2, TECH)
    check(f'comment {name}: on a row outside the rule answers 404 and writes nothing',
          (s, w) == (404, []), (s, w))
    s, w = call(3, TECH)
    check(f'comment {name}: in a table with no way to it answers 403 and writes nothing',
          (s, w) == (403, []), (s, w))
    s, w = call(1, TECH)
    check(f'comment {name}: CONTROL on a visible row is written', s == 'ok' and len(w) == 1, (s, w))
    s, w = call(4, OWNER)
    check(f'comment {name}: CONTROL the owner is not narrowed', s == 'ok' and len(w) == 1, (s, w))

C.comments_stream.register = lambda *a, **kw: object()


def _stream(row, cur):
    try:
        asyncio.run(C.stream(request=None, table_id=10, row_id=row, current=cur))
        return 'ok'
    except HTTPException as e:
        return e.status_code


check('comment stream: a row outside the rule answers 404', _stream(9, TECH) == 404, _stream(9, TECH))
check('comment stream: CONTROL a visible row subscribes', _stream(3, TECH) == 'ok')
check('comment stream: CONTROL the owner subscribes to any row', _stream(9, OWNER) == 'ok')

# ── 5. select options ────────────────────────────────────────────────────────
FIELD_TABLE = {7: 10, 8: 10, 9: 20}     # 8 = hidden from the role, 9 = table with no way to it
S._br_j = lambda path, **kw: {'table_id': FIELD_TABLE[int(path.rstrip('/').split('/')[-1])],
                              'type': 'single_select',
                              'select_options': [{'id': 1, 'value': 'Open', 'color': 'blue'}]}
S.require_field_in_tenant = lambda fid, tenant: FIELD_TABLE[int(fid)]   # T2462: the tenant check comes first
S._perm_field_blocked = lambda cur, tid: set() if _is_owner(cur) else {'field_8'}
from backend import permissions_fields as PFI          # noqa: E402
PFI.can_add_on_field = lambda cur, tid, col: True
PFI.adding_switched_on = lambda cur, tid, fid: True      # T2735
S.set_undo_session = lambda *a, **kw: None
OPTS = (
    ('read options', lambda fid, cur: status(S.list_select_options, field_id=fid, current=cur)),
    ('add option', lambda fid, cur: status(S.add_select_option, field_id=fid, body={'value': 'Open'},
                                           current=cur, x_edablo_session=None)),
    ('manage options', lambda fid, cur: status(S.manage_select_options, field_id=fid,
                                               body={'options': [{'id': 1, 'value': 'Open'}]},
                                               current=cur, x_edablo_session=None)),
)
for name, call in OPTS:
    check(f'{name}: a field HIDDEN from the role answers 403', call(8, TECH)[0] == 403, call(8, TECH))
    check(f'{name}: a field of a table with no way to it answers 403', call(9, TECH)[0] == 403, call(9, TECH))
    check(f'{name}: CONTROL a visible field', call(7, TECH)[0] == 'ok', call(7, TECH))
    check(f'{name}: CONTROL the owner reads/extends any field', call(9, OWNER)[0] == 'ok' and call(8, OWNER)[0] == 'ok')

# ── 4. field-meta overlay ────────────────────────────────────────────────────
_tmp = tempfile.mkdtemp(prefix='t2371fm')
with open(os.path.join(_tmp, 'fm.json'), 'w') as f:
    json.dump({'_v': 1, 'fields': {'field_1': {'displayLabel': 'Shown'},
                                   'field_2': {'displayLabel': 'Cost price'}}}, f)
RF._fm_path = lambda tid, tenant=None: os.path.join(_tmp, 'fm.json')
RF.require_table_in_tenant = lambda tid, tenant: None
P.blocked_cols_for_request = lambda cur, tid: {'field_2'} if int(tid) == 10 else {'field_1', 'field_2'}
RF.require_table_reachable = _reach   # T2512
got = json.loads(RF.get_field_meta('10', user=TECH).body)['fields']
check('field-meta: the overlay of a field blocked for the role is not served', set(got) == {'field_1'}, got)
got = json.loads(RF.get_field_meta('20', user=TECH).body)['fields']
check('field-meta: a table whose every field is blocked answers the EMPTY overlay', got == {}, got)
got = json.loads(RF.get_field_meta('20', user=OWNER).body)['fields']
check('field-meta: CONTROL the owner gets the whole overlay', set(got) == {'field_1', 'field_2'}, got)
shutil.rmtree(_tmp, ignore_errors=True)

# ── 6. public upload honours "require login" ─────────────────────────────────
U._load_link = lambda token: {'id': 1, 'table_id': 10, 'tenant_id': 't', 'require_login': REQ[0], 'editable_fields': []}
U._rate_limit = lambda request: None   # T2442: the upload door now paces per IP first
U._guard_public = lambda link, request: None
U._guard.allow_file = lambda link, request: None   # T2638: judged in test_public_form_guard
U._rate_ok = _reached                           # the first thing after the gates
REQ, WHO = [True], [None]
PF._optional_user = lambda request: WHO[0]


def _upload():
    try:
        asyncio.run(U.upload_for_public_form('tok', request=None))
        return 'ok'
    except HTTPException as e:
        return e.status_code
    except Reached:
        return 'reached'


check('public upload: a require-login link refuses a visitor with no session (401)', _upload() == 401, _upload())
WHO[0] = {'tenant_id': 't'}
check('public upload: CONTROL the same link with a session goes through', _upload() == 'reached', _upload())
REQ[0], WHO[0] = False, None
check('public upload: CONTROL a link without require-login stays open to strangers', _upload() == 'reached', _upload())

# ── 6. file tokens: the default of a self-hosted installation ────────────────
_env = {k: os.environ.get(k) for k in ('FILE_TOKEN_KEY', 'FILE_TOKEN_ENFORCE')}
os.environ['FILE_TOKEN_KEY'] = 'k' * 32
_sh = EM.is_self_hosted
for self_hosted, raw, want, label in (
        (True, None, True, 'self-hosted, variable unset -> ENFORCED'),
        (False, None, True, 'our platform, variable unset -> ENFORCED (T2434)'),
        (True, '0', False, 'self-hosted, explicitly 0 -> grace (the operator decided)'),
        (False, '1', True, 'our platform, explicitly 1 -> enforced (unchanged)')):
    EM.is_self_hosted = lambda v=self_hosted: v
    if raw is None:
        os.environ.pop('FILE_TOKEN_ENFORCE', None)
    else:
        os.environ['FILE_TOKEN_ENFORCE'] = raw
    check(f'file tokens: {label}', FT.enforce_mode() is want, FT.enforce_mode())
os.environ.pop('FILE_TOKEN_KEY')
os.environ.pop('FILE_TOKEN_ENFORCE', None)
EM.is_self_hosted = lambda: True
check('file tokens: no key -> grace whatever the mode (a missing key must not brick files)',
      FT.enforce_mode() is False)
EM.is_self_hosted = _sh
for k, v in _env.items():
    if v is not None:
        os.environ[k] = v

# ── the coverage gate: red when a call is removed ────────────────────────────
_spec = importlib.util.spec_from_file_location(
    'gate', os.path.join(ROOT, 'backend', 'scripts', 'check_row_scope_write_coverage.py'))
gate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gate)
checked, missing, unreadable = gate.scan(ROOT)
check('gate: the tree as it stands is clean', not missing and not unreadable, (missing, unreadable))
check('gate: it scans the link and the comment routers, not one file',
      {'backend/router_links.py', 'backend/router_comments.py',
       'backend/router_baserow_write.py'} <= set(gate.TARGETS))


def _mutated(rel, old, new=''):
    """Scan a copy of the three routers with ONE call removed from `rel`."""
    tmp = tempfile.mkdtemp(prefix='t2371gate')
    try:
        for r in gate.TARGETS:
            os.makedirs(os.path.dirname(os.path.join(tmp, r)), exist_ok=True)
            with open(os.path.join(ROOT, r), encoding='utf-8') as f:
                src = f.read()
            if r == rel:
                assert old in src, f'{old!r} not in {rel}'
                src = src.replace(old, new)
            with open(os.path.join(tmp, r), 'w', encoding='utf-8') as f:
                f.write(src)
        return gate.scan(tmp)[1]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


m = _mutated('backend/router_links.py', '_require_rows_in_scope(current, tid, [row_id])', 'pass')
eps = {ep for _rel, ep, _why, _need in m}
check('gate: RED when the row call is removed from the link routes (add, remove, batch)',
      len(m) == 3 and all('/links/' in e for e in eps), m)
m = _mutated('backend/router_comments.py', '_require_comment_row(current, table_id, row_id)\n    ensure', 'ensure')
check('gate: RED when the comment list stops asking about the row', len(m) == 1 and m[0][1] == 'GET ', m)
m = _mutated('backend/router_baserow_write.py', '    _require_table_reach(current, tid)', '    pass')
check('gate: RED when the table gate is removed from the row writes', len(m) == 7, m)
m = _mutated('backend/router_baserow_write.py', '    _require_write_table(current, tid, pageId, widgetId, recordTableId)', '    pass')
check('gate: RED when the table gate is removed from the creates', len(m) == 2, m)

print(f'{PASS} passed, {len(FAIL)} failed')
for f in FAIL:
    print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
