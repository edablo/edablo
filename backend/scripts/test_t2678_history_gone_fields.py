#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2678 -- history values of a field that no longer exists, where field or table
settings apply to the reader.

  python3 backend/scripts/test_t2678_history_gone_fields.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend import permissions_fields as PF            # noqa: E402
from backend import table_access as TA                  # noqa: E402
from backend.router_audit import _gone_cols, _redact_changes   # noqa: E402

TITLES = {'field_1': 'Name'}
ENTRIES = [{'field_1': {'old': 'a', 'new': 'b'}, 'field_2': {'old': 5, 'new': 6}},
           {'row': {'field_1': 'a', 'field_3': 7, 'Legacy title': 'x'}}, None]
gone = _gone_cols(ENTRIES, TITLES)
assert gone == {'field_2', 'field_3'}, gone
out = _redact_changes(ENTRIES[1], gone, set())
assert out['row'] == {'field_1': 'a', 'field_3': {'redacted': True}, 'Legacy title': 'x'}, out

TA.hidden_tables = lambda roles, tenant: set()
PF._tenant_restricts_fields = lambda tenant: False
assert not PF.field_rules_apply({'role1'}, 't')          # nothing is set: history unchanged
PF._tenant_restricts_fields = lambda tenant: True
assert PF.field_rules_apply({'role1'}, 't')
assert not PF.field_rules_apply({'owner'}, 't')
print('OK')
