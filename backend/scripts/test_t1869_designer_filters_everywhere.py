#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_t1869_designer_filters_everywhere.py
# T1869 -- EVERY filter a designer stored on a widget is exempt from the field
# roleAccess gate, not only the five paths T1858 listed.
#
# The bug: northwind Biuro > Urlopy (pg_f8bfce, pivot w_mt33bd0y1b7, table 868) went
# to "No access to this field" for every non-owner role. Its rows.filter says
# "only employees shown in leave" on field_8617 of table 859 (owner-only), and
# two of its tabs filter on field_11207, transitively blocked. Neither tree was
# on T1858's list, and the link-dimension gate had no exemption at all.
#
# Contract pinned here:
#   1. the generic walk finds every designer tree on the widget: config.filters,
#      rows.filter, rows.group.filter, metrics[].filter, config.userTabs[].filters,
#      envelope developer filter / view filter / tabs, List Levels chain filters;
#   2. blocked_token_hits (the raw-scan gate of pivot metrics, link dimensions
#      and List Levels) admits exactly the designer's conditions and nothing else;
#   3. link_dim_filter_sql / link_target_filter_sql honour `exempt`;
#   4. a widget the caller may not open lends no exemption.
#
# Pure: NO network, NO PG, NO disk (page-config, permission and SQL seams stubbed).
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
_envp = os.path.join(ROOT, '.env')
if os.path.exists(_envp):
    for _line in open(_envp):
        _line = _line.strip()
        if _line and not _line.startswith('#') and '=' in _line:
            _k, _v = _line.split('=', 1)
            os.environ.setdefault(_k, _v.strip().strip(chr(34)).strip(chr(39)))

from fastapi import HTTPException
import backend.filter_field_gate as gate
import backend.permissions_common as pc
import backend.permissions as perms
import backend.link_dim_filter as ldf

PASS = []
FAIL = []


def check(name, cond, extra=''):
    (PASS if cond else FAIL).append(name)
    print(('  OK   ' if cond else '  FAIL ') + name + ((' -- ' + extra) if (extra and not cond) else ''))


def cond(field, op, value, uidt='Checkbox'):
    return {'id': 'c' + field[-4:], 'type': 'condition', 'field': field, 'fieldUidt': uidt,
            'operator': op, 'value': value}


def tree(*conds, logic='and'):
    return {'logicalOperator': logic, 'conditions': list(conds)}


# The live northwind pivot, trimmed to its filter-bearing keys (measured on production, 2026-10-13).
PIVOT = {'type': 'pivot', 'id': 'w_mt33bd0y1b7', 'config': {
    'tableId': '868',
    'rows': {'fieldId': 'field_8871',
             'group': {'fieldId': 'field_9129', 'filter': None},
             'filter': tree(cond('field_8617', 'boolean', 'true'))},
    'metrics': [{'_id': 'm1', 'label': 'UW', 'agg': 'count',
                 'filter': tree(cond('field_8872', 'equal', 'UW', 'SingleSelect'))},
                {'_id': 'm5', 'label': 'Brak', 'agg': 'count',
                 'filter': tree(cond('field_9138', 'not_empty', '', 'Formula'))}],
    'filters': tree(cond('field_8872', 'single_select_is_any_of', 'UW,UB', 'SingleSelect')),
    'userTabs': [{'id': 'tab_zqy35', 'label': 'Do ksiegowosci',
                  'filters': tree(cond('field_11207', 'boolean', 'true', 'FormulaBoolean'))},
                 {'id': 'all'}]}}

LEVELS = {'type': 'data', 'id': 'w_lv', 'shared': {'tableId': '938', 'developerFilter': {}},
          'views': [{'viewId': 'v', 'type': 'list', 'typeConfig': {'levels': {'chain': [
              {'tableId': 1096, 'linkFieldId': 'field_1',
               'filter': tree(cond('field_5001', 'boolean', 'true'))}]}}}]}

# toWhereString output for the same trees (FilterControl/utils._condToFilter).
SENT_ROWS = json.dumps({'filter_type': 'AND', 'filters': [
    {'field': 'field_8617', 'type': 'boolean', 'value': 'true', 'fieldUidt': 'Checkbox'}], 'groups': []})
SENT_TAB = json.dumps({'filter_type': 'AND', 'filters': [], 'groups': [   # andWhereStrings(widget, tab)
    {'filter_type': 'AND', 'filters': [{'field': 'field_8872', 'type': 'single_select_is_any_of', 'value': 'UW,UB'}], 'groups': []},
    {'filter_type': 'AND', 'filters': [{'field': 'field_11207', 'type': 'boolean', 'value': 'true', 'fieldUidt': 'FormulaBoolean'}], 'groups': []}]})

print('T1869 every designer filter exempt from the roleAccess gate:')

print('\n[1] generic walk over the widget config')
keys = set()
for t in gate._widget_config_trees(PIVOT):
    keys |= gate.filter_leaf_keys(t)
check('rows.filter collected (the Urlopy bug)', ('field_8617', 'boolean', 'true') in keys, repr(keys))
check('config.userTabs filter collected (the ksiegowosc tabs)', ('field_11207', 'boolean', 'true') in keys)
check('metric filters collected', ('field_9138', 'not_empty', '') in keys and any(k[0] == 'field_8872' and k[2] == 'UW' for k in keys))
check('widget filter collected', any(k[0] == 'field_8872' and k[2] == 'UW,UB' for k in keys))
check('null group filter is not a tree', all(isinstance(t, dict) for t in gate._widget_config_trees(PIVOT)))
lv = set()
for t in gate._widget_config_trees(LEVELS):
    lv |= gate.filter_leaf_keys(t)
check('List Levels chain filter collected', ('field_5001', 'boolean', 'true') in lv, repr(lv))
check('a filter tree is not mistaken for a widget: {} and {"id":"all"} skipped',
      not gate._is_filter_tree({}) and not gate._is_filter_tree({'id': 'all'}))

print('\n[2] blocked_token_hits')
B859 = {'field_8617'}
check('no exemption -> the hidden field is a hit (old behaviour)', gate.blocked_token_hits(SENT_ROWS, B859) == B859)
check('designer rows.filter exempt -> no hit', gate.blocked_token_hits(SENT_ROWS, B859, keys) == set())
probe = json.dumps({'filter_type': 'AND', 'filters': [{'field': 'field_8617', 'type': 'boolean', 'value': 'false'}]})
check('same hidden field, other value -> hit', gate.blocked_token_hits(probe, B859, keys) == B859)
both = json.dumps({'filter_type': 'AND', 'filters': [
    {'field': 'field_8617', 'type': 'boolean', 'value': 'true'},
    {'field': 'field_8617', 'type': 'boolean', 'value': 'false'}]})
check('designer condition + own probe on it -> hit', gate.blocked_token_hits(both, B859, keys) == B859)
in_value = json.dumps({'filter_type': 'AND', 'filters': [{'field': 'field_1', 'type': 'equal', 'value': 'field_8617'}]})
check('blocked token outside a field slot still counts (fail-closed)', gate.blocked_token_hits(in_value, B859, keys) == B859)
check('nothing blocked -> no hit', gate.blocked_token_hits(SENT_ROWS, set(), keys) == set())
check('empty filter -> no hit', gate.blocked_token_hits('', B859) == set())

print('\n[3] tab filter through the widget gate')
def status(filters, exempt):
    try:
        gate.reject_blocked_filter_fields(filters, [], {'field_11207'}, 'filter', exempt=exempt)
        return 200
    except HTTPException as e:
        return e.status_code
check('tab on a transitively hidden field, no exemption -> 403', status(SENT_TAB, None) == 403)
check('tab on a transitively hidden field, designer exempt -> 200', status(SENT_TAB, keys) == 200)

print('\n[4] link_dim_filter_sql / link_target_filter_sql honour exempt')
_saved = (ldf._blocked_cols, ldf.field_catalog, ldf._build_where_from_br_filters)
_saved2 = (ldf.require_table_in_tenant, ldf.row_scope_where)
ldf.require_table_in_tenant, ldf.row_scope_where = (lambda *a: 1), (lambda *a, **k: ('', []))
ldf._outside_reach = lambda *a: False   # T2692: test_t2692_reach.py
ldf._blocked_cols = lambda current, tid: {'field_8617'}
ldf.field_catalog = lambda cur, tid: [(8617, 'Czy wyswietlac w urlopach', 'booleanfield')]
ldf._build_where_from_br_filters = lambda cur, tid, frag, rows, tenant: (' AND t."field_8617" = TRUE', [])
CUR = {'tenant_id': 'northwind', 'role': 'role1'}
def dim(exempt):
    try:
        sql, _p = ldf.link_dim_filter_sql(None, CUR, 859, SENT_ROWS, 'lt', 'northwind', 'rows.filter', exempt=exempt)
        return 200, sql
    except HTTPException as e:
        return e.status_code, ''
try:
    check('rows.filter on hidden field, no exemption -> 403 (the bug)', dim(None)[0] == 403)
    st, sql = dim(keys)
    check('rows.filter on hidden field, designer exempt -> compiled', st == 200 and 'IN (SELECT t.id FROM "database_table_859"' in sql, sql)
    try:
        ldf.link_target_filter_sql(None, CUR, 859, probe, 'j."x"', 'northwind', exempt=keys)
        check('level/link filter probe on hidden field -> 403', False)
    except HTTPException as e:
        check('level/link filter probe on hidden field -> 403', e.status_code == 403)
finally:
    ldf._blocked_cols, ldf.field_catalog, ldf._build_where_from_br_filters = _saved
    ldf.require_table_in_tenant, ldf.row_scope_where = _saved2

print('\n[5] widget_config_filter_keys: the pivot, and only for a widget the caller may open')
CFG = {'pageId': 'pg_f8bfce', '_v': 3, 'views': [{'id': 'v1', 'sections': [
    {'id': 's1', 'body': {'kind': 'composer', 'layout': [PIVOT]}}]}]}
_orig_load, _orig_acc = pc._load_page_config, perms.is_widget_accessible
pc._load_page_config = lambda page_id, tenant_id=None, namespace=None: CFG if page_id == 'pg_f8bfce' else None
try:
    perms.is_widget_accessible = lambda current, page_id, widget_id: True
    k = gate.widget_config_filter_keys(CUR, 'pg_f8bfce', 'w_mt33bd0y1b7', 868)
    check('pivot widget resolved from the page, rows.filter + tab keys present',
          ('field_8617', 'boolean', 'true') in k and ('field_11207', 'boolean', 'true') in k, repr(k))
    perms.is_widget_accessible = lambda current, page_id, widget_id: False
    check('widget the role may not open lends nothing',
          gate.widget_config_filter_keys(CUR, 'pg_f8bfce', 'w_mt33bd0y1b7', 868) == set())
finally:
    pc._load_page_config, perms.is_widget_accessible = _orig_load, _orig_acc

print('\n%d passed, %d failed' % (len(PASS), len(FAIL)))
if FAIL:
    print('FAILED: ' + ', '.join(FAIL))
    sys.exit(1)
