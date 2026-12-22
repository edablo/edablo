#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2414 p.2 -- link writes check the TARGET rows, validate and leave an audit row.

Before: add_link / batch_links checked the SOURCE row only. targetId / add ids
could name a trashed or missing row, a row hidden by the related table's row
rule, or one the picker's linkFilter excludes; remove could empty a required
link; nothing was validated or logged; a batch had no cap.

Offline: Postgres is a small fake that answers the three target queries; the
Baserow calls record what they were sent.
  python3 backend/scripts/test_link_targets.py
"""
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from fastapi import HTTPException                       # noqa: E402
from backend import router_links as RL                  # noqa: E402

PASS, FAIL = 0, []
def check(label, cond, extra=None):
    global PASS
    if cond: PASS += 1
    else: FAIL.append(label + ('' if extra is None else f'  [{extra}]'))

ALIVE = {1, 2, 3, 4}        # exist, not trashed
VISIBLE = {1, 2, 3}         # the role's row rule shows these
PICKABLE = {1, 2}           # the linkFilter lets these through
LAST = {}

class Cur:
    def execute(self, sql, params=None):
        ids = set(params[0])
        if 'NOT trashed' in sql:
            self.rows = [(i,) for i in ids & ALIVE]
        elif 'RS' in sql:
            self.rows = [(i,) for i in ids & VISIBLE]
        else:
            self.rows = [(i,) for i in ids & PICKABLE]
    def fetchall(self): return self.rows
class Conn:
    def cursor(self): return Cur()
    def close(self): pass

RL._pg = lambda: Conn()
RL.link_candidate_scope = lambda cur, cu, tid, fid, **kw: (20, 5, ' AND PICK', [])
RL.row_scope_id_clause = lambda cur, tid, cu: (' AND RS', [])
RL._ws.picker_current = lambda c: c
USER = {'tenant_id': 't', 'session': {'login': 'a@x'}, 'user': {'roles': ['role1'], 'role': 'role1'}}

def run(ids):
    try:
        RL._check_link_targets(USER, 10, 7, 99, ids, None, None)
        return 200
    except HTTPException as e:
        return e.status_code

check('visible, pickable target passes', run([1]) == 200)
check('several valid targets pass', run([1, 2]) == 200)
check('no new ids -> nothing asked', run([]) == 200)
check('missing/trashed row -> 422', run([9]) == 422, run([9]))
check('trashed row (alive set lacks it) -> 422', run([1, 9]) == 422)
ALIVE.add(4)
check('alive but hidden row -> 404 (same answer as a read)', run([4]) == 404, run([4]))
check('visible but excluded by linkFilter -> 422', run([3]) == 422, run([3]))
check('one bad id among good ones refuses the whole write', run([1, 3]) == 422)

# gate + audit wiring on the three handlers
SENT, LOG = [], []
RL.require_table_read = lambda cu, t, p=None, w=None: int(t)
RL._require_rows_in_scope = lambda *a, **k: None
RL.require_field_in_table = lambda f, t, cur=None: int(str(f).replace('field_', ''))
RL._perm_hidden_cols = lambda *a, **k: set()
RL._perm_field_blocked = lambda *a, **k: set()
RL._field_name_from_id = lambda fid: 'Rel'
RL._reject_hidden_write = lambda *a, **k: None
RL._require_widget_op = lambda *a, **k: None
RL._strip_blocked_row = lambda cu, t, res, p, w: res
CELL = [{'id': 1}]
RL._br_read = lambda path: {'Rel': list(CELL)}
RL._br_as_user = lambda cu, path, method, body: SENT.append(body) or body
import backend.audit as AU
AU.log_change = lambda action, tid, rid, changes, current=None, source='panel': LOG.append((action, tid, rid, changes))
VERR = {}
import backend.validate as V
V.validate_write = lambda tid, payload, tenant, row_id=None, roles=None, **k: VERR

def call(fn, **kw):
    SENT.clear(); LOG.clear()
    try:
        fn(table_id='10', field_id='field_99', row_id=7, pageId=None, widgetId=None, recordTableId=None, current=USER, **kw)
        return 200
    except HTTPException as e:
        return e.status_code

check('add_link: a good target is written', call(RL.add_link, body={'targetId': 2}) == 200 and SENT == [{'Rel': [1, 2]}], SENT)
check('add_link: ... and audited with old/new', LOG and LOG[0][0] == 'update' and LOG[0][3]['field_99'] == {'old': [1], 'new': [1, 2]}, LOG)
check('add_link: a hidden target is refused and NOT sent', call(RL.add_link, body={'targetId': 4}) == 404 and SENT == [])
check('add_link: re-adding a linked id is a quiet no-op (no target check)', call(RL.add_link, body={'targetId': 1}) == 200 and LOG == [])
VERR.update({'Rel': {'code': 'required'}})
check('add_link: validate_write refusal -> 422, nothing sent', call(RL.add_link, body={'targetId': 2}) == 422 and SENT == [])
check('remove_link: emptying a required link -> 422', call(RL.remove_link, body={'targetId': 1}) == 422 and SENT == [])
VERR.clear()
check('remove_link: allowed removal is written and audited', call(RL.remove_link, body={'targetId': 1}) == 200 and SENT == [{'Rel': []}] and LOG[0][3]['field_99']['new'] == [], (SENT, LOG))
check('batch_links: good add + audit', call(RL.batch_links, body={'add': [2]}) == 200 and SENT == [{'Rel': [1, 2]}] and len(LOG) == 1, (SENT, LOG))
check('batch_links: hidden id among adds refuses all', call(RL.batch_links, body={'add': [2, 4]}) == 404 and SENT == [])
check('batch_links: already linked id needs no re-check', call(RL.batch_links, body={'add': [1], 'remove': []}) == 200 and LOG == [])
check('batch_links: more than the cap -> 422', call(RL.batch_links, body={'add': list(range(1, RL._BATCH_MAX_IDS + 2))}) == 422)
check('batch_links: remove list is capped too', call(RL.batch_links, body={'remove': list(range(1, RL._BATCH_MAX_IDS + 2))}) == 422)

print(f"{PASS} passed, {len(FAIL)} failed")
for f in FAIL: print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
