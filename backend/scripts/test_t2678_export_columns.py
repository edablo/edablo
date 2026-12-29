#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2678 -- an export carries no header and no group level of a column that is
left out for the caller's role.

  python3 backend/scripts/test_t2678_export_columns.py
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend import router_export as E                  # noqa: E402

E.require_table_in_tenant = lambda *a: None
E._perm_is_widget_accessible = lambda *a: True
E._require_export_context = lambda *a: None
E.role_columns = lambda current, tid, p=None, w=None: ({'field_2'} if current.get('narrow') else set(), set())
E._field_map = lambda tid: {1: ('Name', 'textfield'), 2: ('Margin', 'numberfield')}
E._number_field_fmts = lambda fids: {}
E._field_meta_fields = lambda *a: {}


class Resp:
    body = json.dumps({'list': [{'id': 1, 'Name': 'a'}]}).encode()


E.get_table_data = lambda **kw: Resp()
BODY = {'columns': [{'fieldId': 'field_1'}, {'fieldId': 'field_2'}], 'groupBy': [{'fieldId': 'field_2'}]}

headers, rows, _m, grouped = E._build_export(5, BODY, {'tenant_id': 't', 'narrow': True})
assert headers == ['Name'] and not grouped, (headers, grouped)
assert 'Margin' not in str(rows), rows
headers = E._build_export(5, dict(BODY, groupBy=[]), {'tenant_id': 't'})[0]
assert headers == ['Name', 'Margin'], headers
print('OK')
