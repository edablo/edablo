#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_t1858_config_filter_exempt.py
# T1858 -- a widget's DESIGNER filter is exempt from the field roleAccess gate.
#
# The bug: northwind "Panel Pracownika" filters its employee list on checkbox fields
# that are owner-only. The frontend sends that developer filter inside
# `filters`; reject_blocked_filter_fields (T1423) could not tell it from a
# question the viewer asked and refused the whole read -> empty list for every
# non-owner.
#
# Contract pinned here:
#   1. the exact designer conditions on a hidden field pass;
#   2. the same field with another operator or value, or an extra condition on
#      it, is still refused (the T1423 oracle stays closed);
#   3. no exemption set -> byte-for-byte the old behaviour;
#   4. widget_config_filter_keys reads developerFilter, view userFilter and user
#      tabs from the enveloped (master-detail) widget -- live for a role, the draft for
#      a designer only, and only for the table the widget shows (T2444).
#
# Pure: NO network, NO PG, NO disk (page-config seam stubbed).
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

PASS = []
FAIL = []


def check(name, cond, extra=''):
    (PASS if cond else FAIL).append(name)
    print(('  OK   ' if cond else '  FAIL ') + name + ((' -- ' + extra) if (extra and not cond) else ''))


ROWS = [(8605, 'Nazwisko i imie', 'textfield'), (8619, 'Czy w zadaniach', 'booleanfield'),
        (8624, 'Czy w zam wych', 'booleanfield')]
BLOCKED = {'field_8619', 'field_8624'}

# The designer's filter as stored in the page config (FilterControl shape).
DEV = {'logicalOperator': 'and', 'conditions': [
    {'id': 'a', 'type': 'condition', 'field': 'field_8605', 'operator': 'not_equal', 'value': 'Zawadzka Ewa'},
    {'id': 'g', 'type': 'group', 'logicalOperator': 'or', 'conditions': [
        {'id': 'b', 'type': 'condition', 'field': 'field_8619', 'operator': 'boolean', 'value': 'true'},
        {'id': 'c', 'type': 'condition', 'field': 'field_8624', 'operator': 'boolean', 'value': 'true'}]}]}

# What the frontend actually sent for it (measured on production, 2026-10-12).
SENT = {'filter_type': 'AND', 'filters': [
    {'field': 'field_8605', 'type': 'neq', 'value': 'Zawadzka Ewa', 'fieldUidt': 'SingleLineText'}],
    'groups': [{'filter_type': 'OR', 'filters': [
        {'field': 'field_8619', 'type': 'boolean', 'value': 'true', 'fieldUidt': 'Checkbox'},
        {'field': 'field_8624', 'type': 'boolean', 'value': 'true', 'fieldUidt': 'Checkbox'}], 'groups': []}]}


def status(filters, exempt):
    try:
        gate.reject_blocked_filter_fields(json.dumps(filters), ROWS, BLOCKED, 'filter', exempt=exempt)
        return 200
    except HTTPException as e:
        return e.status_code


EXEMPT = gate.filter_leaf_keys(DEV)
print('T1858 designer filter exempt from the roleAccess gate:')
print('\n[1] keys')
check('config and request spell the same conditions identically',
      gate.filter_leaf_keys(DEV) == gate.filter_leaf_keys(SENT, ROWS),
      '%r vs %r' % (gate.filter_leaf_keys(DEV), gate.filter_leaf_keys(SENT, ROWS)))
check('not_equal canonicalised to neq', ('field_8605', 'neq', 'Zawadzka Ewa') in EXEMPT)

print('\n[2] gate')
check('no exemption -> 403 (old behaviour, the bug)', status(SENT, None) == 403)
check('designer filter exempt -> 200', status(SENT, EXEMPT) == 200)
probe = {'filter_type': 'AND', 'filters': [{'field': 'field_8619', 'type': 'boolean', 'value': 'false'}]}
check('same hidden field, other value -> still 403', status(probe, EXEMPT) == 403)
probe2 = {'filter_type': 'AND', 'filters': [{'field': 'field_8619', 'type': 'neq', 'value': 'true'}]}
check('same hidden field, other operator -> still 403', status(probe2, EXEMPT) == 403)
extra = json.loads(json.dumps(SENT))
extra['filters'].append({'field': 'field_8624', 'type': 'boolean', 'value': 'false'})
check('designer filter + own condition on a hidden field -> 403', status(extra, EXEMPT) == 403)
by_title = {'filter_type': 'AND', 'filters': [{'field': 'Czy w zadaniach', 'type': 'boolean', 'value': 'false'}]}
check('hidden field named by TITLE, not designer -> 403', status(by_title, EXEMPT) == 403)
visible_only = {'filter_type': 'AND', 'filters': [{'field': 'field_8605', 'type': 'contains', 'value': 'x'}]}
check('own condition on a VISIBLE field -> 200', status(visible_only, EXEMPT) == 200)

print('\n[3] widget_config_filter_keys')
WIDGET = {'id': 'w_md', 'type': 'master_detail', 'config': {'envelope': {'_v': 2, 'type': 'data',
          'shared': {'tableId': '859', 'developerFilter': DEV},
          'views': [{'viewId': 'default', 'userFilter': {}, 'typeConfig': {'userTabs': [
              {'id': 't1', 'label': 'Tab', 'filters': {'logicalOperator': 'and', 'conditions': [
                  {'type': 'condition', 'field': 'field_8624', 'operator': 'boolean', 'value': 'false'}]}}]}}]}}}
CFG = {'pageId': 'pg_x', '_v': 3, 'views': [{'id': 'v1', 'sections': [
    {'id': 's1', 'body': {'kind': 'composer', 'layout': [WIDGET]}}]}]}
_orig = pc._load_page_config
seen_ns = []
def _fake(page_id, tenant_id=None, namespace=None):
    seen_ns.append(namespace)
    return CFG if page_id == 'pg_x' else None
pc._load_page_config = _fake
import backend.table_reach as _tr
_tr.sidebar_config = lambda tenant, ns=None: {'sections': [{'id': 'a', 'subs': [{'url': '/panel/pg_x'}]}]}   # T2455: pg_x is a MENU page; a widget of an unlinked page lends nothing
try:
    ROLE = {'tenant_id': 't', 'user': {'roles': ['role1']}}
    keys = gate.widget_config_filter_keys(ROLE, 'pg_x', 'w_md', 859)
    check('developer filter keys found', EXEMPT <= keys, repr(keys))
    check('user tab filter keys found', ('field_8624', 'boolean', 'false') in keys)
    from backend.tenant_paths import NS_DRAFT
    check('an ordinary role: the draft is never consulted (T2444)', NS_DRAFT not in seen_ns, repr(seen_ns))
    seen_ns.clear()
    gate.widget_config_filter_keys({'tenant_id': 't', 'user': {'roles': ['role1'], 'designer': True}, 'read_draft': True}, 'pg_x', 'w_md', 859)
    check('a designer reading the draft: the draft is consulted', NS_DRAFT in seen_ns, repr(seen_ns))
    check('the same widget lends nothing to a question about another table (T2444)',
          gate.widget_config_filter_keys(ROLE, 'pg_x', 'w_md', 860) == set())
    check('no widget context -> empty', gate.widget_config_filter_keys({'tenant_id': 't'}, None, None, 859) == set())
    check('unknown widget -> empty', gate.widget_config_filter_keys({'tenant_id': 't'}, 'pg_x', 'nope', 859) == set())
    check('unknown page -> empty', gate.widget_config_filter_keys({'tenant_id': 't'}, 'pg_none', 'w_md', 859) == set())
finally:
    pc._load_page_config = _orig

print('\n%d passed, %d failed' % (len(PASS), len(FAIL)))
if FAIL:
    print('FAILED: ' + ', '.join(FAIL))
    sys.exit(1)
