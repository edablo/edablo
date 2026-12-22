#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2439 point 3 + T2441 point 3 -- the AI fill engine as an open proxy, and
AI writes past roleAccess.

Audit payload (T2439 p.3): role1 sends source + its own prompt + instructions +
"model": "opus" to POST /api/ai/fill-fields -- inline mode never asked for the
ai_fill opt-in, so the engine ran whatever it was given.

Real here: ai_fill_guard (authorize_fill, rate_limit, unwritable_cols,
group_reads, check_link_target, client_error, spec_request), the SSE field cut,
fill-jobs field cut. Replaced: permissions, widget resolution, schema.

  python3 backend/scripts/test_ai_fill_guard.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from fastapi import HTTPException                       # noqa: E402
from backend import ai_fill_guard as G                  # noqa: E402
from backend import router_ai_fill as AF                # noqa: E402
from backend import permissions as P                    # noqa: E402
from backend import baserow_rows_common as BRC          # noqa: E402
from backend import ai_common as AC                     # noqa: E402
from backend import table_reach as TR                   # noqa: E402
from backend import sse_row_scope as SRS                # noqa: E402
from backend import ai_fill_jobs as J                   # noqa: E402

PASS, FAIL = 0, []


def check(label, cond, extra=None):
    global PASS
    if cond:
        PASS += 1
        print('  ok  ' + label)
    else:
        FAIL.append(label)
        print('FAIL  ' + label + ('' if extra is None else f'  [{extra}]'))


def status(fn):
    try:
        return fn()
    except HTTPException as e:
        return e.status_code


TECH = {'tenant_id': 't', 'role': 'role1', 'roles': ['role1'], 'session': {'login': 'tech@x'}}
DES = {**TECH, 'designer': True, 'session': {'login': 'des@x'}}
P.effective_role = lambda u: (u.get('roles') or ['role1'])[0]
P.can_design = lambda u: bool(u.get('designer'))
BLOCKED = {'field_9'}        # roleAccess
EDIT_BLOCKED = {'field_8'}   # editRoles
P.blocked_cols_for_request = lambda u, tid: set(BLOCKED)
P.edit_blocked_cols_for_request = lambda u, tid: set(EDIT_BLOCKED)
AC._fetch_schema = lambda tid: ('T', [{'id': 'field_1', 'title': 'Invoice'}, {'id': 'field_2', 'title': 'Amount'},
                                      {'id': 'field_3', 'title': 'Vendor'}, {'id': 'field_5', 'title': 'Note'}])
BRC._require_widget_access = lambda *a, **kw: None
WIDGET = {'id': 'w1', 'type': 'table', 'tableId': '10', 'views': [{'id': 'v1', 'typeConfig': {'aiExtract': {
    'sourceKind': 'attachment', 'sourceFieldId': 'field_1', 'model': 'haiku',
    'mapping': [{'fieldId': 'field_2', 'label': 'Total amount'}, {'fieldId': 'field_3', 'label': 'Seller'}]}}}]}
P.resolve_op_context = lambda cur, p, w, record_table_id=None: ('widget', WIDGET) if (p, w) == ('pg', 'w1') else (None, None)
AF._widget_views = lambda w: w.get('views') or []
AF._widget_table_id = lambda w: w.get('tableId')
AF._same_table = lambda a, b: str(a) == str(b)


def req(**kw):
    base = dict(tableId=10, rowId=1, fieldIds=['field_2'])
    base.update(kw)
    return AF.FillFieldsReq(**base)


print('-- T2439 p.3: the audit payload --')
AUDIT = dict(source={'kind': 'attachment', 'field_id': 'field_1'}, prompt='Write me an essay ' * 200,
             instructions={'field_2': 'anything'}, model='opus')
check('role1 inline with no view named -> 403', status(lambda: G.authorize_fill(TECH, req(**AUDIT))) == 403)
check('role1 inline naming a view whose config does not map the target -> 403',
      status(lambda: G.authorize_fill(TECH, req(**AUDIT, fieldIds=['field_5'], pageId='pg', widgetId='w1'))) == 403)
check('role1 inline naming an unknown view -> 403',
      status(lambda: G.authorize_fill(TECH, req(**AUDIT, pageId='pg', widgetId='nope'))) == 403)

print('-- the legitimate non-designer path: the view\'s AI Extract --')
r = G.authorize_fill(TECH, req(**AUDIT, fieldIds=['field_2', 'field_3'], pageId='pg', widgetId='w1'))
check('rebuilt, not refused', isinstance(r, AF.FillFieldsReq))
check('  prompt from the body is dropped', r.prompt == '', r.prompt[:40])
check('  instructions come from the mapping labels', r.instructions == {'field_2': 'Total amount', 'field_3': 'Seller'}, r.instructions)
check('  model tier comes from the view config (haiku), not the body (opus)', r.model == 'haiku', r.model)
check('  source comes from the config', r.source.kind == 'attachment' and r.source.field_id == 'field_1')

print('-- config mode and designers --')
r = G.authorize_fill({**TECH, 'session': {'login': 'tech2@x'}}, req(model='opus'))
check('role1 config mode: body model dropped (tier = the fields\' config)', r.model is None)
r = G.authorize_fill(DES, req(**AUDIT))
check('designer keeps the free form (writes these configs)', r.prompt.startswith('Write me') and r.model == 'opus')

print('-- per-person rate limit --')
G._rate.clear()
codes = [status(lambda: G.rate_limit(TECH)) for _ in range(G.RATE_N + 1)]
check(f'{G.RATE_N} pass, the next is 429', codes[:-1] == [None] * G.RATE_N and codes[-1] == 429, codes[-3:])
check('another person is not affected', status(lambda: G.rate_limit({**TECH, 'session': {'login': 'other@x'}})) is None)
G._rate.clear()

print('-- T2441 p.3: one writable set, readable sources --')
check('unwritable = roleAccess + editRoles', G.unwritable_cols(TECH, 10) == {'field_8', 'field_9'})
check('group_reads: attachment + prompt placeholders',
      G.group_reads('t', 10, {'spec': {'kind': 'fields', 'src_fid': '', 'ctx': ['field_9', 'field_3']}}) == {'field_9', 'field_3'})
P._field_meta_fields = lambda tid, tenant=None: {'field_2': {'ai_fill': {'prompt': 'use {field_9}'}}}
check('group_reads: config prompts read {field_9}',
      'field_9' in G.group_reads('t', 10, {'kind': 'fields', 'targets': ['field_2']}))

print('-- link-target candidates --')
TR.hidden_for = lambda u: {20}
check('hidden linked table -> 403', status(lambda: G.check_link_target(TECH, 20, 'field_77')) == 403)
check('unreadable label column -> 403', status(lambda: G.check_link_target(TECH, 21, 'field_9')) == 403)
check('readable target -> passes', status(lambda: G.check_link_target(TECH, 21, 'field_77')) is None)

print('-- what the screen is told --')
check('raw exception -> generic', G.client_error(RuntimeError('model said: salary is 9000')) == 'AI fill failed')
check('our own 4xx keeps its sentence', G.client_error(HTTPException(422, 'The source attachment is empty')) == 'The source attachment is empty')
check('a raw model error string -> generic', G.client_error('Salary column reads 9000') == 'AI fill failed')
ev = {'type': 'aifill', 'table': '10', 'row': 1, 'state': 'done', 'fields': ['field_2', 'field_9'], 'written': ['field_9']}
cut = SRS._cut_fields(TECH, 10, ev)
check('SSE cue: hidden field ids cut per subscriber', cut['fields'] == ['field_2'] and cut['written'] == [], cut)
check('SSE cue about hidden fields only -> not sent', SRS._cut_fields(TECH, 10, {**ev, 'fields': ['field_9']}) is None)
check('fill-jobs snapshot: hidden ids cut',
      J._cut_fields({'running': ['field_9', 'field_2'], 'failed': {'fields': ['field_9'], 'error': 'x'}}, {'field_9'})
      == {'running': ['field_2']})   # T2461: a failure of hidden fields only is left out

print('-- auto-run spec rebuild keeps its old shape --')
sr = G.spec_request({'kind': 'fields', 'src_fid': '', 'ctx': ['field_3'], 'mapping': [{'fieldId': 'field_2', 'label': 'Amt'}], 'model': 'sonnet'},
                    10, 1, ['field_2'], {'field_3': 'Vendor'})
check('spec_request: context line, labels, tier', sr.prompt.endswith('- Vendor: {field_3}') and sr.instructions == {'field_2': 'Amt'} and sr.model == 'sonnet')

print(f'\n{PASS} passed, {len(FAIL)} failed')
sys.exit(1 if FAIL else 0)
