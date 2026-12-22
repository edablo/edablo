#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2371 -- routes that DERIVE an answer from a row the caller names.

Measured on the sandbox 2026-12-15 as a role with a row rule: the AI fill
returned the name of a hidden row word for word and the value of a field hidden
from the role; a record tile counted the links of a hidden row; the two-hop
lookup listed them; an AI mark could be set on it. Every refusal below has its
counter-case: a visible row goes through, the owner is not narrowed.

Offline: the two boundaries are known answers, and the first thing after the
gates raises `Reached`.
Run: python3 backend/scripts/test_row_access_routes.py
"""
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
from backend import row_access as RA                    # noqa: E402
from backend import table_reach as TR                   # noqa: E402
from backend import router_stat as ST                   # noqa: E402
from backend import router_ai as AI                     # noqa: E402
from backend import router_ai_fill as FILL              # noqa: E402
from backend import router_ai_article as ART            # noqa: E402
from backend import ai_fill_jobs as JOBS                # noqa: E402
from backend import router_rawdata as RAW               # noqa: E402
from backend import router_rawdata_convert as CONV      # noqa: E402
from backend import link_scope as LS                    # noqa: E402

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
SCOPE = {3, 4, 5}        # rows of table 10 the role may see; 9 is hidden
HIDDEN = {'field_8'}     # a field of table 10 hidden from the role


def _own(cur):
    return 'owner' in cur['user']['roles']


def _reach(cur, tid):
    if not _own(cur) and int(tid) not in (10, 11):
        raise HTTPException(status_code=403, detail='This table is not available for your role')


def _tenant(tid, tenant):
    if int(tid) == 99:   # somebody else's table
        raise HTTPException(status_code=404, detail='Table not found')


def _scope(tid, cur):
    return None if _own(cur) else SCOPE


TR.require_table_reachable = _reach
BRC._row_scope_ids = _scope
RA.row_scope_ids = RAW.row_scope_ids = _scope
RA.blocked_cols_for_request = lambda cur, tid: set() if _own(cur) else HIDDEN
for m in (RA, ST, AI, FILL, ART, JOBS, RAW, CONV):
    m.require_table_in_tenant = _tenant
for m in (RA, ST, AI, JOBS, ART):   # T2428: article-suggest asks table reach too
    m.require_table_reachable = _reach


def trio(name, call, through='reached'):
    """call(current, row) -> (status, detail)."""
    r = call(TECH, 9)
    check(f'{name}: a row OUTSIDE the rule answers 404', r[0] == 404, r)
    r = call(TECH, 3)
    check(f'{name}: CONTROL a visible row goes through', r[0] == through, r)
    r = call(OWNER, 9)
    check(f'{name}: CONTROL the owner is not narrowed', r[0] == through, r)


# ── AI fill: the HTTP route ──────────────────────────────────────────────────
FILL.run_fill = _reached
# T2439 p.3: who may run INLINE mode is ai_fill_guard's question (test_ai_fill_guard.py); here only the row/field boundary is judged.
FILL._guard.authorize_fill = lambda cur, req: req
FILL.require_ai = lambda *a, **kw: None
FILL._guard.rate_limit = lambda cur: None


def fill(cur, row, table=10, **kw):
    kw.setdefault('source', FILL.FillSource(kind='fields'))
    return status(FILL.fill_fields, FILL.FillFieldsReq(tableId=table, rowId=row, **kw), current=cur)


trio('fill-fields', lambda c, r: fill(c, r, fieldIds=['field_7'], prompt='{field_6}'))
check('fill-fields: a table with no way to it answers 403', fill(TECH, 3, table=20, fieldIds=['field_7'])[0] == 403)
for label, kw in (
        ('a prompt that reads a hidden field', dict(fieldIds=['field_7'], prompt='copy {field_8}')),
        ('an instruction that reads a hidden field', dict(fieldIds=['field_7'], instructions={'field_7': 'copy {field_8}'})),
        ('a hidden field as the attachment source',
         dict(fieldIds=['field_7'], source=FILL.FillSource(kind='attachment', field_id='field_8'))),
        ('a hidden field as the target', dict(fieldIds=['field_8'])),
        ('a hidden target in config mode', dict(fieldIds=['field_8'], source=None))):
    check(f'fill-fields: {label} answers 403', fill(TECH, 3, **kw)[0] == 403, fill(TECH, 3, **kw))
    check(f'fill-fields: CONTROL the owner, {label}', fill(OWNER, 3, **kw)[0] == 'reached')
check('fill-fields: CONTROL config mode on visible fields', fill(TECH, 3, fieldIds=['field_7'], source=None)[0] == 'reached')
src = open(FILL.__file__, encoding='utf-8').read()
check('fill-fields: the background job runs the engine, not the HTTP gate', 'res = fill_fields(' not in src
      and src.count('res = run_fill(') == 2)

FILL.spawn_recompute = _reached
trio('recompute-check', lambda c, r: status(FILL.recompute_check, FILL.RecomputeCheckReq(tableId=10, rowId=r), current=c))

import backend.ai_gate as GATE                          # noqa: E402
GATE.require_ai = _reached
trio('fill-row', lambda c, r: status(JOBS.fill_row, JOBS.FillRowReq(tableId=10, rowId=r), current=c))

JOBS.snapshot = lambda tenant, tid: {'3': {'running': ['field_7']}, '9': {'running': ['field_7']}}
check('fill-jobs: a hidden row is not named', set(JOBS.fill_jobs(10, current=TECH)['rows']) == {'3'})
check('fill-jobs: CONTROL the owner sees both', set(JOBS.fill_jobs(10, current=OWNER)['rows']) == {'3', '9'})
check('fill-jobs: a table with no way to it answers 403', status(JOBS.fill_jobs, 20, current=TECH)[0] == 403)

# ── AI marks ─────────────────────────────────────────────────────────────────
AI.pg_connect = _reached
trio('AI mark', lambda c, r: status(AI.set_provenance, AI.ProvReq(tableId=10, rowId=r, fields=['field_7']), current=c))


class _Cur:
    def execute(self, *a):
        pass

    def fetchall(self):
        return [(3, 7), (9, 7)]


class _Conn:
    def cursor(self):
        return _Cur()

    def close(self):
        pass


AI.pg_connect = lambda **kw: _Conn()
AI._prov_ensure = lambda cur: None
check('AI marks: a hidden row is not named', AI.get_provenance(10, current=TECH)['cells'] == {'3': ['field_7']})
check('AI marks: CONTROL the owner sees both', set(AI.get_provenance(10, current=OWNER)['cells']) == {'3', '9'})
check('AI marks: a table with no way to it answers 403', status(AI.get_provenance, 20, current=TECH)[0] == 403)

ART.ai_suggest_enabled_for_request = _reached
trio('article-suggest', lambda c, r: status(
    ART.article_suggest, ART.ArticleSuggestReq(tableId=10, fieldId='field_7', query='abc', rowId=r), current=c))

# ── tiles inside a record ────────────────────────────────────────────────────
RA.is_widget_accessible = ST._perm_is_widget_accessible = lambda *a, **kw: True
ST._perm_field_blocked = lambda cur, tid: set()
ST._record_scope_ids = _reached
ST._dyn_source_values = _reached
ST.pg_connect = lambda *a, **kw: _Conn()
ST._get_meta = lambda tid: {'cols': {'A': 'field_1'}, 'ltar': {}}
from backend import stat_filter_gate as SG              # noqa: E402  (T2391: asks which record fields are hidden)
SG.blocked_cols_for_request = lambda cur, tid: set()
DYN = json.dumps({'logicalOperator': 'and', 'conditions': [
    {'field': 'field_1', 'operator': 'eq', 'value': {'kind': 'field', 'fieldId': 'field_2'}}]})


def stat(cur, row, host=10, link='field_7', filters=''):
    return status(ST.get_stat, tableId='11', aggregation='count_records', field='', where='', filters=filters,
                  pageId=None, widgetId=None, hostTable=str(host), hostRow=str(row), linkField=link, current=cur)


ST.narrow_ids = lambda ids, tid, cur: ids
trio('stat, linked records of the host', stat)
trio('stat, a condition valued from the host', lambda c, r: stat(c, r, link=None, filters=DYN))
check("stat: another tenant's host table answers 404 with NO linkField too", stat(OWNER, 3, host=99, link=None, filters=DYN)[0] == 404)
check('stat: a host table with no way to it answers 403', stat(TECH, 3, host=20)[0] == 403)
ST._stat_field_blocked = lambda *a: False
ST.ThreadPoolExecutor = _reached


def multi(cur, row):
    return status(ST.get_stat_multi, body={'formula': 'A', 'sources': {
        'A': {'tableId': 11, 'field': 'x', 'hostTable': 10, 'hostRow': row, 'linkField': 'field_7'}}}, current=cur)


trio('stat multi', multi)

# ── two-hop lookup, formula preview, picker ──────────────────────────────────
CONV._require_field_in_table = _reached
trio('lookup-link target rows', lambda c, r: status(
    CONV.lookup_link_target_rows, 10, r, '7', layoutId=None, recordWidgetId=None, draft=0, _user=c))
check('visible_ids: hidden targets are dropped, order kept', RA.visible_ids(TECH, 10, [5, 9, 3]) == [5, 3])
check('visible_ids: CONTROL the owner keeps all', RA.visible_ids(OWNER, 10, [5, 9, 3]) == [5, 9, 3])
check('lookup-link: the returned ids go through visible_ids',
      'ids = visible_ids(_user, target_tbl,' in open(CONV.__file__, encoding='utf-8').read())

RAW._require_schema_edit = lambda cur: None
ASKED = []


def _preview(tid, rid):
    ASKED.append(rid)
    return None, None, None, {}


RAW._preview_row = _preview
trio('formula-preview', lambda c, r: status(RAW.formula_preview, 10, {'formula': '1', 'rowId': r}, _user=c), through='ok')
ASKED.clear()
RAW.formula_preview(10, {'formula': '1'}, _user=TECH)
RAW.formula_preview(10, {'formula': '1'}, _user=OWNER)
check('formula-preview: the example row is a visible one; the owner keeps "any"', ASKED == [3, None], ASKED)

LS._perm_field_blocked = lambda cur, tid: set()
LS._link_display_col = lambda *a: ('field_1', None)
LS._perm_link_filter = lambda *a, **kw: json.loads(DYN)
LS._perm_collect_dyn = lambda lf: ({'field_2'}, False)
LS.require_field_in_table = lambda fid, tid, cur=None: int(fid)   # T2443: own test, test_tenant_ids.py
LS._perm_source_row_values = _reached


class _LinkCur:
    def execute(self, *a):
        pass

    def fetchone(self):
        return (11, None)


trio('link picker filtered by the host row', lambda c, r: status(
    LS.link_candidate_scope, _LinkCur(), c, 10, 7, rowId=str(r)))

# ── the gate finds a NEW file by itself ──────────────────────────────────────
_spec = importlib.util.spec_from_file_location(
    'gate', os.path.join(ROOT, 'backend', 'scripts', 'check_row_scope_write_coverage.py'))
gate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gate)
n, missing, unreadable, stale = gate.scan_rest(ROOT)
check('gate: the tree is clean and no exemption is stale', n > 0 and not (missing or unreadable or stale),
      (missing, unreadable, stale))

NEW = '''from fastapi import APIRouter
from pydantic import BaseModel
router = APIRouter()
class Req(BaseModel):
    rowId: int
def helper(current, r):
    %s
@router.post("/by-model")
def a(req: Req, current=None):
    return helper(current, req.rowId)
@router.post("/by-body")
def b(body: dict, current=None):
    return helper(current, (body.get("context") or {}).get("rowId"))
@router.get("/by-path/{row_id}")
def c(row_id: int, current=None):
    return helper(current, row_id)
@router.get("/no-row")
def d(current=None):
    return 1
'''


def _scan_new(line):
    tmp = tempfile.mkdtemp(prefix='t2371new')
    try:
        os.makedirs(os.path.join(tmp, 'backend'))
        with open(os.path.join(tmp, 'backend', 'router_tomorrow.py'), 'w', encoding='utf-8') as f:
            f.write(NEW % line)
        return {ep for _r, ep, _w, _n in gate.scan_rest(tmp)[1]}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


got = _scan_new('return r')
check('gate: RED on a router nobody listed -- model, body and path alike',
      got == {'POST /by-model', 'POST /by-body', 'GET /by-path/{row_id}'}, got)
check('gate: a comment naming the helper is not a call', len(_scan_new('return r  # require_row_access')) == 3)
check('gate: CONTROL green when the same-file function asks', not _scan_new('require_row_access(current, 1, [r])'))

print(f'{PASS} passed, {len(FAIL)} failed')
for f in FAIL:
    print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
