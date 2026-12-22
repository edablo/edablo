#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2461 (R2-33) -- what GET /api/ai/fill-jobs and the `aifill` SSE cue tell a role
about a job on fields hidden from it: nothing, and never the text of an error that
may name the hidden field ("Field 'Secret margin' has no AI fill enabled").
  python3 backend/scripts/test_t2461_fill_jobs_hidden.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend import ai_fill_jobs as J                   # noqa: E402
from backend import permissions as P                    # noqa: E402
from backend import sse_row_scope as SRS                # noqa: E402

PASS, FAIL = 0, []


def check(label, cond, extra=None):
    global PASS
    if cond:
        PASS += 1
        print('  ok  ' + label)
    else:
        FAIL.append(label)
        print('FAIL  ' + label + ('' if extra is None else f'  [{extra}]'))


J._push = lambda *a, **kw: None
J.require_table_in_tenant = lambda *a: None
J.require_table_reachable = lambda *a: None
J.visible_ids = lambda cur, tid, ids: ids
hide = {'field_9'}
P.blocked_cols_for_request = lambda u, tid: set(hide)
WHO = {'tenant_id': 't', 'session': {'login': 'x'}}
ERR = "Field 'Secret margin' has no valid AI source configured"

J.begin('t', 10, 1, ['field_9'])                        # running, hidden only
J.end('t', 10, 2, ['field_9'], error=ERR)               # failed, hidden only
J.begin('t', 10, 3, ['field_2', 'field_9'])             # running, mixed
J.end('t', 10, 4, ['field_2', 'field_9'], error=ERR)    # failed, mixed
J.end('t', 10, 5, ['field_2'], error='Attachment is empty')   # failed, visible only
rows = J.fill_jobs(10, WHO)['rows']
check('a job on hidden fields only -> no entry (running, failed)', '1' not in rows and '2' not in rows, rows)
check('mixed, running: the visible field only', rows.get('3') == {'running': ['field_2']}, rows.get('3'))
check('mixed, failed: the visible field, a general error',
      rows.get('4') == {'failed': {'fields': ['field_2'], 'error': 'AI fill failed'}}, rows.get('4'))
check('visible only: the reason is kept', rows.get('5') == {'failed': {'fields': ['field_2'], 'error': 'Attachment is empty'}}, rows.get('5'))
check('the hidden field is named nowhere', 'Secret' not in str(rows) and 'field_9' not in str(rows), rows)

ev = {'type': 'aifill', 'table': '10', 'row': 4, 'state': 'failed', 'written': [], 'error': ERR}
cut = SRS._cut_fields(WHO, 10, {**ev, 'fields': ['field_2', 'field_9']})
check('SSE cue, mixed: a general error', cut and cut['error'] == 'AI fill failed' and cut['fields'] == ['field_2'], cut)
cut = SRS._cut_fields(WHO, 10, {**ev, 'fields': ['field_2'], 'error': 'Attachment is empty'})
check('SSE cue, visible only: the reason is kept', cut['error'] == 'Attachment is empty', cut)
cut = SRS._cut_fields(WHO, 10, {**ev, 'state': 'done', 'fields': ['field_2', 'field_9'], 'error': None})
check('SSE cue without an error stays without one', cut['error'] is None, cut)
hide.clear()
check('a role that sees every field gets the reason', J.fill_jobs(10, WHO)['rows']['2']['failed']['error'] == ERR)

print(f'\n{PASS} passed, {len(FAIL)} failed')
sys.exit(1 if FAIL else 0)
