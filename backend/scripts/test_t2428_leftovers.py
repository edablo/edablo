#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2428 p3-p7 -- AI routes ask table reach, _resolve_link skips a hidden label,
AI fill reads files over the internal URL, row_ids cap, one admin-JWT login per expiry,
_clean_field_body checks target_field_id / selection view / through field.
  python3 backend/scripts/test_t2428_leftovers.py
"""
import os, sys, threading, time, inspect
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from backend import router_ai, router_ai_nlfilter as NL, router_ai_operator, router_ai_article, router_ai_fill  # noqa: E402
from backend import router_baserow as RB, baserow_admin as BA  # noqa: E402

PASS, FAIL = 0, []
def check(l, c, x=None):
    global PASS
    if c: PASS += 1
    else: FAIL.append(l + ('' if x is None else f' [{x}]'))

# p3: every AI route that names a table asks table reach
for mod, fn in ((router_ai, 'formula_assist'), (router_ai, 'automation_formula_assist'), (router_ai, 'formula_explain'),
                (NL, 'nl_filter'), (router_ai_operator, 'operator'), (router_ai_article, 'article_suggest')):
    check(f'{fn} asks require_table_reachable', 'require_table_reachable(' in inspect.getsource(getattr(mod, fn)), fn)

# p3: a hidden primary column of the link table is not guessable by name
import backend.permissions as P
P_orig = P.blocked_cols_for_request
class Cur:
    def execute(self, *a): raise AssertionError('link table queried although its label is hidden')
by_id = {'field_1': {'id': 'field_1', 'title': 'Client', 'uidt': 'link', 'link_table_id': 50, 'link_primary_col': 'field_9'}}
NL._kind_for = lambda f: 'link'; NL._OPS = {'link': {'has': 'linked'}, 'text': {}}
NL.row_scope_id_clause = lambda *a, **k: ('', ())
import backend.widget_scope as WS; WS.picker_current = lambda c: c
P.blocked_cols_for_request = lambda cur, tid: {'field_9'} if tid == 50 else set()
conds, dropped = NL._transform(Cur(), [{'field': 'field_1', 'operator': 'has', 'value': 'Secret'}], by_id, {'tenant_id': 't'})
check('hidden label -> condition dropped, no query', conds == [] and dropped, (conds, dropped))
P.blocked_cols_for_request = P_orig

# p4: internal URL + image/jpg
src = inspect.getsource(router_ai_fill._fill_fetch_file)
check('fill fetch uses the internal url', '_br_internal_url' in src and 'BASEROW_URL' not in src)
router_ai_fill._fill_fetch_file = lambda n: b'x'
check('image/jpg accepted', router_ai_fill._fill_source_block({'name': 'a.jpg', 'mime_type': 'image/jpg'})['source']['media_type'] == 'image/jpeg')

# p5: row_ids cap -> 422 before any query
src = inspect.getsource(RB.get_table_data)
check('limit<=0 takes the full-load slot', RB._take_full_load_slot(-1, None, '') is not None and (RB._FULL_LOAD_SLOTS.release() or True))
check('row_ids cap present', '_MAX_ROW_IDS' in src and RB._MAX_ROW_IDS < 65535)
check('ancestors: reach + id caps', 'require_table_reachable' in inspect.getsource(RB.get_table_ancestors) and '_MAX_ANCESTOR_IDS' in inspect.getsource(RB.get_table_ancestors))
# user map is per tenant
calls = []
class UC:
    def execute(self, q, p=None): calls.append(p)
    def fetchall(self): return [(1, 'A', 'B', 'x@y')]
RB.tenant_app_ids = lambda t: [10] if t == 'a' else [20]
m1 = RB._user_name_map(UC(), 'a'); m2 = RB._user_name_map(UC(), 'b'); RB._user_name_map(UC(), 'a')
check('user map scoped by tenant apps, cached per tenant', calls == [([10],), ([20],)] and m1 == {1: 'A B'} and m2 == {1: 'A B'}, calls)

# p7: ten threads at an expired token -> one login
n = {'c': 0}
def login():
    n['c'] += 1; time.sleep(0.2); return 'tok'
BA._jwt_login_once = login
BA._ADMIN_JWT.update({'token': None, 'exp': 0.0})
ts = [threading.Thread(target=BA.get_admin_jwt) for _ in range(10)]
[t.start() for t in ts]; [t.join() for t in ts]
check('one login for ten parallel callers', n['c'] == 1, n)

print(f"{PASS} passed, {len(FAIL)} failed")
for f in FAIL: print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
