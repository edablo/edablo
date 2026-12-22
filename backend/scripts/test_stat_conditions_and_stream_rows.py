#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2391 -- a tile condition as an oracle, and row ids on the live stream.

PART 1. The routes run for real over page, record-layout and field settings
written to a temporary data directory; only the database is replaced, and the
replacement RECORDS which fields of the host record were read. "The hidden field
was never read" is the assertion, not only "403".

PART 2. Real queues, real broadcast(), real event_stream(); the SQL answer to
"which of these ids are visible" is the stub. The SQL itself was run against the
sandbox (evidence in the ticket).

Run: python3 backend/scripts/test_stat_conditions_and_stream_rows.py
"""
import asyncio
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
DATA = tempfile.mkdtemp(prefix='t2391-')
os.environ['PANEL_DATA_DIR'] = DATA

from fastapi import HTTPException                       # noqa: E402
from backend import tenant_paths as TP                  # noqa: E402
from backend import router_stat as ST                   # noqa: E402
from backend import stat_filter_gate as GATE            # noqa: E402
from backend import filter_field_gate as FFG            # noqa: E402
from backend import permissions_fields as PF            # noqa: E402
from backend import table_reach as TR                   # noqa: E402
from backend import sse, sse_row_scope as SRS           # noqa: E402
from backend import router_webhook as RW                # noqa: E402

PASS, FAIL = 0, []


def check(label, ok, detail=None):
    global PASS
    if ok:
        PASS += 1
    else:
        FAIL.append(label + ('' if detail is None else f'  [{detail}]'))


# Table 10 = the host record (field_2 visible, field_8 HIDDEN, field_7 the link).
# Table 11 = what the tile counts (field_1 Amount visible, field_9 Cost HIDDEN).
T = 'tst'
TECH = {'tenant_id': T, 'session': {'login': 'tech@x'}, 'user': {'roles': ['role1'], 'role': 'role1'}}
OWNER = {'tenant_id': T, 'session': {'login': 'boss@x'}, 'user': {'roles': ['owner'], 'role': 'owner'}}
DESIGNER = {'tenant_id': T, 'session': {'login': 'des@x'}, 'read_draft': True,
            'user': {'roles': ['role1'], 'role': 'role1', 'designer': True}}


def cond(field, op, value):
    return {'id': 'c', 'type': 'condition', 'field': field, 'operator': op, 'value': value}


def tree(*conds):
    return {'logicalOperator': 'and', 'conditions': list(conds)}


def host(fid):
    return {'kind': 'field', 'fieldId': fid}


STORED = cond('field_1', 'gt', host('field_8'))        # designer: Amount > the record's hidden field
STORED_COST = cond('field_9', 'gt', '1000')            # designer: hidden Cost > 1000
STORED_BOTH = cond('field_9', 'gt', host('field_2'))   # hidden Cost > a visible field of the record


def tile(*conds, **kw):
    return {'type': 'stat', 'i': kw.pop('i', None), 'config': {'fieldId': 'field_7', 'stat': {'filters': tree(*conds)}, **kw}}


def section(sid, widgets, header):
    return {'id': sid, 'header': header, 'body': {'grid': [], 'widgets': widgets}}


def put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f)


put(os.path.join(TP.record_layouts_dir(T), '10.json'), {'_v': 2, 'tableId': 10, 'defaultLayoutId': 'lay', 'layouts': [{
    'layoutId': 'lay', 'name': 'Card', 'sections': [
        section('sec_a', {'w_dyn': tile(STORED), 'w_both': tile(STORED_BOTH), 'w_cost': tile(STORED_COST), 'w_plain': tile(),
                          'w_owner': tile(STORED, ownerOnly=True)},
                {'title': 'A', 'visibleWhen': {'source': 'stat', 'stat': {'tableId': 11, 'filters': tree(STORED)},
                                               'rule': {'operator': 'not_empty'}}}),
        section('sec_shut', {'w_shut': tile(STORED)}, {'title': 'B', 'visibleTo': ['role2']})]}]})
put(os.path.join(TP.record_layouts_dir(T, TP.NS_DRAFT), '10.json'), {'_v': 2, 'tableId': 10, 'defaultLayoutId': 'lay', 'layouts': [{
    'layoutId': 'lay', 'name': 'Card', 'sections': [section('sec_a', {'w_new': tile(STORED)}, {'title': 'A'})]}]})
put(os.path.join(TP.field_meta_dir(T), '10.json'), {'fields': {'field_8': {'roleAccess': ['owner']}}})
put(os.path.join(TP.field_meta_dir(T), '11.json'), {'fields': {'field_9': {'roleAccess': ['owner']}}})


class _Conn:
    def cursor(self):
        return self

    def close(self):
        pass


READ = []          # host fields whose value was fetched
EVALUATED = []     # trees that reached the evaluator


def _source_values(cur, table_id, row_id, refs):
    READ.extend(refs)
    return {r: '500' for r in refs}


def _post_filter(rows, filters, meta, dropped=None):
    EVALUATED.append(filters)
    return rows


ST.pg_connect = lambda *a, **kw: _Conn()
ST._dyn_source_values = _source_values
ST._full_post_filter = _post_filter
ST._get_meta = lambda tid: {'cols': {'Amount': 'field_1', 'Cost ': 'field_9'}, 'ltar': {}}
ST._fetch_all = lambda *a, **kw: [{'Id': 1, 'Amount': 700}]
ST._record_scope_ids = lambda *a, **kw: (11, {1})
ST.narrow_ids = lambda ids, tid, cur: ids
from backend import row_access as RA   # noqa: E402 -- T2443: get_stat asks require_table_read
for _m in (ST, RA):
    _m.require_table_in_tenant = lambda *a: None
    _m.require_table_reachable = lambda *a: None
RA.is_widget_accessible = lambda *a: True
ST.require_host_row = lambda *a: None
TR.nav_page_blocked = lambda *a: False
TR.reachable_tables = lambda cur: {10, 11}   # T2444: the card of table 10 is open to the role
# the hidden set from the settings on disk, without the database walk over formulas
_blocked = lambda cur, tid: set() if 'owner' in PF.gate_roles(cur) else {           # noqa: E731
    c for c, e in PF._field_meta_fields(tid, T).items() if 'role1' not in (e.get('roleAccess') or ['role1'])}
ST._perm_field_blocked = GATE.blocked_cols_for_request = _blocked
check('fixture: field_8 and field_9 are hidden from the role',
      (_blocked(TECH, 10), _blocked(TECH, 11), _blocked(OWNER, 10)) == ({'field_8'}, {'field_9'}, set()),
      (_blocked(TECH, 10), _blocked(TECH, 11)))


def run(fn, **kw):
    READ.clear()
    EVALUATED.clear()
    try:
        return 200, json.loads(fn(**kw).body)
    except HTTPException as e:
        return e.status_code, e.detail


def stat(cur, flt, widget=None, page='pg', where='', table='10'):
    return run(ST.get_stat, tableId='11', aggregation='count_records', field='', where=where,
               filters=flt if isinstance(flt, str) else json.dumps(flt), pageId=page, widgetId=widget,
               hostTable=table, hostRow='3' if table else None, linkField='field_7' if table else None, current=cur)


def multi(cur, flt, widget=None):
    return run(ST.get_stat_multi, current=cur, body={'formula': 'A', 'pageId': 'pg', 'widgetId': widget, 'sources': {
        'A': {'tableId': 11, 'field': 'Amount', 'fn': 'count', 'filters': flt, 'hostTable': 10, 'hostRow': 3,
              'linkField': 'field_7'}}})


# ── the value of a condition taken from a hidden field of the record ─────────
for name, ask in (('stat', stat), ('multi', multi)):
    r = ask(TECH, tree(STORED))
    check(f'{name}: own condition on a hidden record field -> 403', r[0] == 403, r)
    check(f'{name}: ...and the hidden field was never read', READ == [], READ)
    r = ask(TECH, tree(STORED), widget='w_plain')
    check(f'{name}: the same, naming a tile that does not store it -> 403', r[0] == 403 and not READ, r)
    r = ask(TECH, tree(STORED), widget='w_dyn')
    check(f"{name}: CONTROL the designer's stored condition is evaluated", r[0] == 200 and READ == ['field_8'], (r, READ))
    r = ask(TECH, tree(cond('field_1', 'lt', host('field_8'))), widget='w_dyn')
    check(f'{name}: stored field, another operator -> 403', r[0] == 403 and not READ, r)
    r = ask(TECH, tree(cond('field_2', 'gt', host('field_8'))), widget='w_dyn')
    check(f'{name}: stored value, another field -> 403', r[0] == 403 and not READ, r)
    r = ask(TECH, tree(STORED), widget='w_shut')
    check(f'{name}: a section the role may not open lends nothing', r[0] == 403 and not READ, r)
    r = ask(TECH, tree(STORED), widget='w_owner')
    check(f'{name}: an owner-only tile lends nothing', r[0] == 403 and not READ, r)
    r = ask(TECH, tree(cond('field_1', 'gt', host('field_2'))))
    check(f'{name}: CONTROL own condition on a VISIBLE record field', r[0] == 200 and READ == ['field_2'], (r, READ))
    r = ask(OWNER, tree(STORED))
    check(f'{name}: CONTROL the owner is not narrowed', r[0] == 200 and READ == ['field_8'], (r, READ))
    r = ask(DESIGNER, tree(STORED))
    check(f'{name}: CONTROL a designer previews an unsaved condition', r[0] == 200 and READ == ['field_8'], (r, READ))
    r = ask({**DESIGNER, 'read_draft': False}, tree(STORED))
    # T2416: a designer sees all data, so the field is not hidden from him even
    # outside the draft; the "only while designing" refusal is pinned by TECH above.
    check(f'{name}: ...and outside the draft too -- a designer sees all data (T2416)', r[0] == 200, r)
    r = ask({**TECH, 'read_draft': True}, tree(STORED))
    check(f'{name}: the draft header does nothing for a non-designer', r[0] == 403 and not READ, r)
    r = ask(TECH, tree(STORED), widget='w_new')
    check(f'{name}: T2444 a tile that exists only in the draft is nobody\'s but a designer\'s', r[0] == 403 and not READ, r)
    r = ask(DESIGNER, tree(STORED), widget='w_new')
    check(f'{name}: ...and the designer still previews it', r[0] == 200, r)
    r = ask(TECH, tree(STORED, cond('field_1', 'lt', '9')), widget='w_dyn')
    check(f'{name}: CONTROL a section filter on a visible field may be added', r[0] == 200, r)
    r = ask(TECH, tree(STORED, cond('field_1', 'lt', host('field_0008'))), widget='w_dyn')
    check(f'{name}: the hidden field spelled field_0008 -> 403', r[0] == 403 and not READ, r)
    # ── the condition itself on a hidden field of the counted table ──────────
    r = ask(TECH, tree(cond('field_9', 'gt', '1001')), widget='w_cost')
    check(f'{name}: hidden counted field, own threshold -> 403', r[0] == 403 and not EVALUATED, r)
    r = ask(TECH, tree(STORED_COST), widget='w_cost')
    check(f"{name}: CONTROL the designer's threshold is evaluated", r[0] == 200 and len(EVALUATED) == 1, r)
    r = ask(TECH, tree(STORED_BOTH), widget='w_both')
    check(f'{name}: CONTROL stored: hidden counted field against the record', r[0] == 200 and READ == ['field_2'], r)

r = stat(TECH, tree(STORED), widget='sec_a')
check('"show when" of a section asks with the section id', r[0] == 200 and READ == ['field_8'], r)

# ── shapes the evaluator reads and the gate used to miss ─────────────────────
probe = cond('field_9', 'gt', '1000')
deep = probe
for _ in range(25):
    deep = {'type': 'group', 'logicalOperator': 'and', 'conditions': [deep]}
for label, flt in (('an empty "filters" beside "conditions"', {'filters': [], **tree(probe)}),
                   ('"filters": null beside "conditions"', {'filters': None, **tree(probe)}),
                   ('25 nested groups', tree(deep)),
                   ('the field by a title ending in a space', tree(cond('Cost ', 'gt', '1000'))),
                   ('field_0009', tree(cond('field_0009', 'gt', '1000')))):
    r = stat(TECH, flt, table=None)
    check(f'shape, {label} -> 403', r[0] == 403 and not EVALUATED, r)
    r = multi(TECH, flt)
    check(f'shape in multi, {label} -> 403', r[0] == 403 and not EVALUATED, r)
    check(f'shape, {label}: CONTROL owner', stat(OWNER, flt, table=None)[0] == 200)
check('key order of a stored value is not a difference',
      FFG.filter_leaf_keys(tree(cond('field_1', 'gt', {'kind': 'field', 'fieldId': 'field_8'})))
      == FFG.filter_leaf_keys(tree(cond('field_1', 'gt', {'fieldId': 'field_8', 'kind': 'field'}))))

# ── PART 2: the stream ───────────────────────────────────────────────────────
VISIBLE = {3, 4, 5}
SRS.row_scope_ids = lambda tid, cur: None if 'owner' in cur['user']['roles'] else set(VISIBLE)
STATE = {'error': False, 'rule': True}


def _visible(cur, tid, ids):
    if STATE['error']:
        raise OSError('database away')
    return set(ids) & VISIBLE if STATE['rule'] else None


SRS._visible = _visible
# No database here, and a missing dependency graph refuses (T2444, its own test:
# test_dependency_graph_bounds.py) -- the cue would be dropped for that reason.
from backend import permissions_fields as _PF   # noqa: E402
_PF._dependency_graph = lambda: ({}, {}, {})


async def stream(events, cur=TECH):
    """What the browser of `cur` receives for a list of broadcasts / callables."""
    cut = RW._row_cut(cur, ['10'])
    q = sse.register('pg', ['10'], T)
    out, gen = [], sse.event_stream('pg', ['10'], q, cut)
    await gen.__anext__()                                # connected
    try:
        for ev in events:
            if callable(ev):
                ev()
                continue
            if 'row' in ev:
                sse._offer_table_event('10', {'type': 'aifill', 'table': '10', **ev})
            else:
                await sse.broadcast('10', **ev)
            await sse.broadcast('10')                    # a marker every stream gets
            while True:
                data = json.loads((await gen.__anext__()).split('data: ', 1)[1])
                if data.get('type') != 'aifill' and 'changed' not in data and not STATE['error']:
                    break
                out.append(data)
                if STATE['error'] and len(out) == 2:
                    break
    finally:
        sse.unregister('pg', ['10'], q, T)
    return out


def ids(got):
    return [(e.get('changed'), e.get('deleted')) for e in got]


got = asyncio.run(stream([dict(changed=[3, 9], deleted=[])]))
check('stream: only the visible id is named', ids(got) == [([3], [])], got)
got = asyncio.run(stream([dict(changed=[9], deleted=[]), dict(changed=[], deleted=[8])]))
check('stream: an event about hidden rows only is not sent', got == [], got)
got = asyncio.run(stream([dict(changed=[], deleted=[4, 9])]))
check('stream: a deleted visible row is named, a hidden one is not', ids(got) == [([], [4])], got)
got = asyncio.run(stream([dict(changed=[3, 9], deleted=[8])], cur=OWNER))
check('stream: CONTROL the owner gets every id', ids(got) == [([3, 9], [8])], got)
got = asyncio.run(stream([lambda: VISIBLE.discard(5), dict(changed=[5], deleted=[]), dict(changed=[5], deleted=[])]))
check('stream: a row that leaves the rule is named ONCE, so the screen drops it', ids(got) == [([5], [])], got)
got = asyncio.run(stream([lambda: VISIBLE.add(12), dict(changed=[12], deleted=[]),
                          lambda: VISIBLE.discard(12), dict(changed=[12], deleted=[])]))
check('stream: a row that entered and left is named both times', ids(got) == [([12], []), ([12], [])], got)
got = asyncio.run(stream([dict(row=9, state='running', fields=['field_7']), dict(row=3, state='running', fields=['field_7'])]))
check('stream: the AI fill cue of a hidden row is not sent', [e['row'] for e in got] == [3], got)
STATE['rule'] = False
got = asyncio.run(stream([dict(changed=[9], deleted=[])]))
check('stream: CONTROL a table without a rule names every id', ids(got) == [([9], [])], got)
STATE.update(rule=True, error=True)
got = asyncio.run(stream([dict(changed=[3, 9], deleted=[])]))
check('stream: rules that cannot be read -> the table only, no ids',
      got and all('changed' not in e and 'deleted' not in e and e['table'] == '10' for e in got), got)
STATE['error'] = False


def _broken(tid, cur):
    raise OSError('rules unreadable')


SRS.row_scope_ids = _broken
try:
    RW._row_cut(TECH, ['10'])
    r = 'opened'
except HTTPException as e:
    r = e.status_code
check('stream: rules unreadable at connect -> 503, never an uncut stream', r == 503, r)
src = open(RW.__file__, encoding='utf-8').read()
check('the route hands the cut to the stream', 'event_stream(page_id, table_ids, q, cut)' in src)

shutil.rmtree(DATA, ignore_errors=True)
print(f'{PASS} passed, {len(FAIL)} failed')
for f in FAIL:
    print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
