#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2621: the release review's points on the template installer and the retreat template.
    python3 backend/scripts/test_template_installer_t2621.py
No database, no network: Baserow and PostgreSQL are replaced by functions that fail."""
import copy, datetime, json, os, sys, tempfile
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
os.environ["PANEL_DATA_DIR"] = tempfile.mkdtemp(prefix="t2621_")
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend import (app_template_apply as ap, app_templates as at, automation_integration_guard as guard,
                         router_automations as ra, router_templates as rt, template_automations as ta)
    from backend.pg import PgError
    from backend.scripts.app_template_fake import FakeBaserow
    from backend.tenant_paths import sidebar_config_dir
except Exception as e:   # noqa: BLE001
    skip_import("test_template_installer_t2621", e)

passed = failed = 0


def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(('PASS  ' if cond else 'FAIL  ') + label + (f'  {extra}' if extra and not cond else ''))


def attempt(fn):
    try:
        return fn()
    except Exception as e:   # noqa: BLE001 -- the test reports it
        return f'raised {type(e).__name__}'


def refuse(*_a, **_k):
    raise PgError('connection refused')


# ---- point 6: the gallery opens although the database does not answer
OWNER = {'tenant_id': 't', 'roles': ['owner'], 'role': 'owner', 'session': {'role': 'owner', 'roles': ['owner']}}
rt._may_add_roles = lambda user: True
real_ops = rt.BaserowOps
rt.BaserowOps = type('Ops', (), {'free_role_slots': refuse, 'has_people_map': refuse})
got = attempt(lambda: rt._roles_offer(OWNER, [{'roleNames': ['Teacher']}]))
ok('6: no database: the roles are offered as "none left", no error', got == {'may': True, 'free': 0}, got)
got = attempt(lambda: rt._own_people(OWNER))
ok('6: no database: the people question answers no, no error', got is False, got)
rt.BaserowOps = real_ops

# ---- point 7: the id of a new automation survives whatever the hand-over of its mails does
RES = {'app_id': 1, 'workspace_id': 2, 'integration_id': 3}
guard.owner_recipient_ids = lambda *_a: [5]
ra._wf_bot_integration = lambda *_a: None


def baserow(patch):
    def call(path, method='GET', body=None, **_k):
        if method == 'POST':
            return {'id': 77, 'name': body['name']}
        return patch()
    return call


def timeout():
    raise TimeoutError('no answer')


for label, patch, want in (('it fails', timeout, 77), ('its answer is empty', dict, 77), ('it works', lambda: {'id': 77, 'x': 1}, 77)):
    ra._br_j = baserow(patch)
    got = attempt(lambda: ra.new_workflow(RES, 't', 'A').get('id'))
    ok(f'7: the hand-over of the mails: {label}: the id is kept', got == want, got)

# ---- point 8: automations cannot be made: the install takes everything back and says at which step
T = 'inst'
os.makedirs(sidebar_config_dir(T, 'draft'))
with open(os.path.join(sidebar_config_dir(T, 'draft'), 'full_config.json'), 'w') as f:
    json.dump({'sections': []}, f)
RETREAT = json.load(open(os.path.join(_ROOT, 'app_templates', 'retreat.json'), encoding='utf-8'))
fb = FakeBaserow()
fb.create_automation = lambda *_a: (_ for _ in ()).throw(RuntimeError('automations are off'))
try:
    ap.apply(T, 7, RETREAT, fb, lang='en', me={'name': 'A', 'email': 'a@example.com'}, actor='t', sample_rows=False)
    ok('8: the install fails', False)
except ap.ApplyFailed as e:
    ok('8: no automations: rolled back whole, the step is named', e.step == 'automations' and e.rolled_back
       and all(t.get('trashed') for t in fb.tables.values()), (e.step, e.leftovers))

# ---- point 9: the parser of automation formulas refuses 'It''s' and reads 'It\\'s'
ok('9: an apostrophe is written with a backslash', ta._q("It's") == "'It\\'s'" and ta._q('a\\b') == "'a\\b'", ta._q("It's"))

# ---- points 1 and 4: what the retreat template counts
TODAY = datetime.date(2026, 6, 15)
day = lambda n: f'@today{n:+d}'      # noqa: E731
tpl = copy.deepcopy(RETREAT)
tpl.pop('story', None)
ROWS = {
    'retreats': [{'name': 'Spring', 'start': day(-60), 'end': day(-55)}, {'name': 'Summer', 'start': day(30), 'end': day(35)}],
    'participants': [{'name': 'Cancelled before'}, {'name': 'Was here before'}, {'name': 'Waited before'}],
    'registrations': [
        {'name': 'c1', 'participant': [0], 'retreat': [0], 'status': 'cancelled'}, {'name': 'c2', 'participant': [0], 'retreat': [1], 'status': 'confirmed'},
        {'name': 'w1', 'participant': [1], 'retreat': [0], 'status': 'confirmed'}, {'name': 'w2', 'participant': [1], 'retreat': [1], 'status': 'confirmed'},
        {'name': 'l1', 'participant': [2], 'retreat': [0], 'status': 'waiting'}, {'name': 'l2', 'participant': [2], 'retreat': [1], 'status': 'confirmed'}],
    'payments': [{'name': n, 'registration': [r], 'kind': k, 'amount': 100, 'due': day(d), 'status': s} for n, r, k, d, s in (
        ('cancelled, rest', 0, 'rest', -5, 'expected'), ('cancelled, refund', 0, 'refund', -5, 'expected'), ('cancelled, received', 0, 'deposit', -90, 'received'),
        ('confirmed, late', 1, 'rest', -5, 'expected'), ('confirmed, later', 1, 'rest', 5, 'expected'))],
}
for t in tpl['tables']:
    t['rows'] = ROWS.get(t['key'], [])
seen = {t['key']: t for t in at.preview(tpl, lang='en', today=TODAY)['tables']}


def column(tk, title):
    return {r['Name'] if 'Name' in r else next(iter(r.values())): r.get(title) for r in seen[tk]['rows']}


names = {t['key']: {f['key']: f['name']['en'] for f in t['fields']} for t in tpl['tables']}
again = list(column('registrations', names['registrations']['returning_one']).values())
ok('1: only an earlier CONFIRMED retreat makes somebody "comes again"', [int(x or 0) for x in again] == [0, 0, 0, 1, 0, 0], again)
state = list(column('payments', names['payments']['state']).values())
state = [s.get('value', s.get('title')) if isinstance(s, dict) else s for s in state]
ok('4: a cancelled registration has no late payment, a refund still is one', state == ['Not needed', 'Late', 'Received', 'Late', 'Expected'], state)
print(f'{passed} passed, {failed} failed')
sys.exit(1 if failed else 0)
