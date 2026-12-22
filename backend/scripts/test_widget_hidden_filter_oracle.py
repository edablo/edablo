#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2460 (R2-15) -- a column the WIDGET hides from a role (visibleTo) cannot be
asked about through a filter: chart, footer aggregate, tab counts.

The three routes refused such a column as an axis or a metric (T2411) but judged
the FILTER by roleAccess alone, so `count where Salary > 900` answered.

  python3 backend/scripts/test_widget_hidden_filter_oracle.py
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from fastapi import HTTPException                       # noqa: E402
from backend import router_aggregate as RA              # noqa: E402
from backend import router_chart as RC                  # noqa: E402

PASS, FAIL = 0, []


def check(label, cond, extra=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(label + ('' if extra is None else f'  [{extra}]'))


class _Reached(Exception):
    """The filter gate let the request through to the query."""


def _scoped(*a, **kw):
    raise _Reached()


class _Conn:
    def cursor(self): return self
    def close(self): pass
    def rollback(self): pass


ROWS = [(1, 'Name', 'textfield'), (2, 'Salary', 'numberfield')]
EXEMPT = set()
for m in (RA, RC):
    m.field_catalog = lambda cur, tid: ROWS
    m._perm_field_blocked = lambda cur, tid: set()                     # no roleAccess anywhere
    m._perm_hidden_cols = lambda cur, p, w: {'field_2'} if w == 'w1' else set()
    m.widget_config_filter_keys = lambda *a: EXEMPT
    m.scoped_where = _scoped
RA._pg = RC.pg_connect = lambda *a, **k: _Conn()
RA.require_table_in_tenant = RA.require_table_reachable = lambda *a, **k: None
RA._perm_is_widget_accessible = lambda *a, **k: True
RC.require_table_read = lambda cur, tid, p, w: int(tid)
RC._fetch_number_formats = lambda *a, **k: {}
RC._dim_sql = lambda *a, **k: ('t."field_1"', 'text', '', None)
ME = {'tenant_id': 't', 'user': {'roles': ['role1']}, 'session': {'login': 'a@x'}}


def where(col, op='higher_than', val='900'):
    return json.dumps({'filter_type': 'AND', 'filters': [{'field': col, 'type': op, 'value': val}], 'groups': []})


def ask(fn, *a):
    try:
        fn(*a)
        return 'answered'
    except _Reached:
        return 'allowed'
    except HTTPException as e:
        return e.status_code


def chart(w, flt):
    return ask(RC._chart_aggregate, 10, {'pageId': 'p', 'widgetId': w, 'x': {'fieldId': 1},
                                         'y': {'agg': 'count'}, 'filters': flt}, ME, None)


def footer(w, flt):
    return ask(RA.aggregate_table, '10', {'pageId': 'p', 'widgetId': w, 'filters': flt, 'aggregations': []}, ME)


def tabs(w, flt):
    RA._tab_count_cache.clear()
    return ask(RA.tab_counts, '10', {'pageId': 'p', 'widgetId': w, 'filters': {'a': flt}}, ME)


for name, fn in (('chart', chart), ('footer', footer), ('tab counts', tabs)):
    check(f'{name}: filter on a column this widget hides: 403', fn('w1', where('field_2')) == 403, fn('w1', where('field_2')))
    check(f'{name}: CONTROL filter on a visible column passes', fn('w1', where('field_1')) == 'allowed', fn('w1', where('field_1')))
    check(f'{name}: CONTROL a widget that hides nothing passes', fn('w2', where('field_2')) == 'allowed', fn('w2', where('field_2')))
from backend.filter_field_gate import filter_leaf_keys   # noqa: E402
EXEMPT |= filter_leaf_keys(where('field_2'), ROWS)
for name, fn in (('chart', chart), ('footer', footer), ('tab counts', tabs)):
    check(f"{name}: CONTROL the designer's own condition on it still runs (T1858)", fn('w1', where('field_2')) == 'allowed', fn('w1', where('field_2')))
    check(f'{name}: ...but not a different value', fn('w1', where('field_2', val='901')) == 403)

print(f'{PASS} passed, {len(FAIL)} failed')
for f in FAIL:
    print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
