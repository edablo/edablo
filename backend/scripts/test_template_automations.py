#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2593 C3: the automations an app template brings -- switched off, sending nothing,
and gone when an install fails. Baserow is a fake here; the steps were run on beta.
    python3 backend/scripts/test_template_automations.py"""
import copy, json, os, sys, tempfile
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
os.environ["PANEL_DATA_DIR"] = tempfile.mkdtemp(prefix="t2593a_")
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend import app_templates as at, app_template_apply as ap, automation_formula_check as afc
    from backend.scripts.app_template_fake import FakeBaserow
    from backend.tenant_paths import sidebar_config_dir
except Exception as e:   # noqa: BLE001
    skip_import("test_template_automations", e)

passed = failed = 0


def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(('PASS  ' if cond else 'FAIL  ') + label + (f'  {extra}' if extra and not cond else ''))


T = 'autos'
os.makedirs(sidebar_config_dir(T, 'draft'))
with open(os.path.join(sidebar_config_dir(T, 'draft'), 'full_config.json'), 'w') as f:
    json.dump({'sections': []}, f)
CLINIC = json.load(open(os.path.join(_ROOT, 'app_templates', 'clinic.json')))
SAFE = {'local_baserow_rows_created', 'local_baserow_rows_updated', 'local_baserow_rows_deleted', 'local_baserow_fields_updated',
        'periodic', 'router', 'iterator', 'local_baserow_list_rows', 'local_baserow_get_row', 'local_baserow_create_row', 'local_baserow_update_row'}


def refused(change, words):
    t = copy.deepcopy(CLINIC)
    change(t['automations'])
    found = at.validate_template(t)
    ok(f'refused: {words}', any(words in p for p in found), found)


refused(lambda a: a[0]['steps'].append({'email': 'x', 'set': {'a': 1}}), 'a step is "create", "update" or "each"')
refused(lambda a: a[1]['steps'][0]['set'].update(open=1), 'is computed')
refused(lambda a: a[3]['steps'][0].pop('where'), 'every row of the table')
refused(lambda a: a[3]['steps'][0]['set'].update(name='@row.name'), 'no starting row')
refused(lambda a: a[0].update(on={'table': 'requests', 'event': 'updated'}), 'it changes the rows it waits for')
refused(lambda a: a[1]['if'][0].__setitem__(2, 'nope'), 'is not an option')
refused(lambda a: a[0].update(name={'en': 'Only English'}), 'missing in a language')

# T2742: a step can write the record a link of the starting row names
RENTAL = json.load(open(os.path.join(_ROOT, 'app_templates', 'rental.json')))
fb = FakeBaserow()
ap.apply(T, 7, RENTAL, fb, lang='en', me={'name': 'A', 'email': 'a@example.com'}, actor='t', sample_rows=False)
machine = next(s for a in fb.automations.values() if 'Serious damage' in a['name'] for s in a['steps'] if s['type'] == 'local_baserow_update_row')
ok('serious damage takes the machine out of hire', '.0.id' in json.dumps(machine) and 'In service' in json.dumps(machine), machine)
for change, words in ((lambda a: a['if'].remove(['equipment', 'filled']), 'needs the condition'),
                      (lambda a: a['steps'][1].update(update='row.damage'), 'is not a link of')):
    t = copy.deepcopy(RENTAL)
    change(next(a for a in t['automations'] if 'Serious damage' in a['name']['en']))
    ok(f'refused: {words}', any(words in p for p in at.validate_template(t)), at.validate_template(t))

# T2728: a link can lead back to the table whose changes start the automation
from backend import template_automations as ta   # noqa: E402
INDEX = {k: {'state': {'type': 'text'}, 'note': {'type': 'text'}, 'next': {'type': 'link_row', 'to': 'jobs'},
             'other': {'type': 'link_row', 'to': 'parts'}} for k in ('jobs', 'parts')}
for on, step, words in (
        ({'event': 'updated'}, ('next', 'note'), 'it changes the rows it waits for'),
        ({'fields': ['state']}, ('next', 'state'), 'it writes a field that starts it'),
        ({'fields': ['state']}, ('next', 'note'), None),
        ({'event': 'updated'}, ('other', 'note'), None),
        ({'fields': ['state']}, ('other', 'state'), None)):
    found = ta.problems({'automations': [{'name': 'x', 'on': {'table': 'jobs', **on}, 'if': [[step[0], 'filled']],
                                          'steps': [{'update': 'row.' + step[0], 'set': {step[1]: 'y'}}]}]}, INDEX, lambda n: isinstance(n, str))
    ok(f'{on}: writes "{step[1]}" of the record in "{step[0]}": ' + (words or 'allowed'),
       (len(found) == 1 and words in found[0]) if words else not found, found)

for lang, done in (('en', 'Done'), ('pl', None)):
    fb = FakeBaserow()
    rec = ap.apply(T, 7, CLINIC, fb, lang=lang, me={'name': 'A', 'email': 'a@example.com'}, actor='t', sample_rows=False)
    ok(f'{lang}: four automations', len(rec['automations']) == 4 and set(rec['automations']) == set(fb.automations))
    steps = [s for a in fb.automations.values() for s in a['steps']]
    ok(f'{lang}: only steps on rows, none that sends', {s['type'] for s in steps} <= SAFE, {s['type'] for s in steps} - SAFE)
    text = json.dumps(steps)
    ok(f'{lang}: no web address, no unknown function, no field left open',
       'http' not in text and 'field_None' not in text and not afc.unknown_functions(' '.join(
           x['value']['formula'] for s in steps for x in s['service'].get('field_mappings') or [])), text[:300])
    inv = fb.automations[rec['automations'][1]]['steps']
    ok(f'{lang}: the invoice hangs on the branch, after the condition', [s['type'] for s in inv] == ['local_baserow_fields_updated', 'local_baserow_get_row', 'router', 'local_baserow_create_row']
       and inv[3]['after'] == inv[2]['id'] and inv[3]['output'] == inv[2]['service']['edges'][0]['uid'], inv)
    cond = inv[2]['service']['edges'][0]['condition']['formula']
    ok(f'{lang}: a number is compared as a number, also when it comes as text or empty', 'greater_than(add(if(is_empty(' in cond, cond)
    ok(f'{lang}: the condition reads the label of this language', (f"'{done}'" in cond) if done else "'Done'" not in cond, cond)
    ok(f'{lang}: a watched field: the whole row is read first', f"previous_node.{inv[1]['id']}.field_" in cond and f"{inv[0]['id']}.0" not in cond, cond)
    new = fb.automations[rec['automations'][2]]['steps']       # T2621: a change of status does not start it for a new row
    ok(f'{lang}: a visit entered as done gets its invoice too, and never a second one', new[0]['type'] == 'local_baserow_rows_created'
       and new[-1]['type'] == 'local_baserow_create_row' and CLINIC['automations'][2]['if'] == CLINIC['automations'][1]['if']
       and ['invoices', 'empty'] in CLINIC['automations'][2]['if'] and CLINIC['automations'][2]['steps'] == CLINIC['automations'][1]['steps'],
       [s['type'] for s in new])
    loop = fb.automations[rec['automations'][3]]['steps']
    ok(f'{lang}: the loop writes its own row', loop[3]['position'] == 'child' and loop[3]['after'] == loop[2]['id']
       and loop[3]['service']['row_id']['formula'] == f"get('current_iteration.{loop[2]['id']}.item.id')", loop)

# T2624: a day of a later month, from any start: never a month skipped or named twice
import datetime as dt   # noqa: E402
from backend import template_automations as ta   # noqa: E402
bad = []
for d in range(1500):
    start = (dt.date(2026, 1, 1) + dt.timedelta(days=d)).replace(day=1)
    for n in range(1, 25):
        got, m = start + dt.timedelta(days=ta.month_days(n)), start.month - 1 + n
        if (got.year, got.month) != (start.year + m // 12, m % 12 + 1):
            bad.append((start, n, got))
ok('the days added always end in the wanted month', not bad, bad[:3])
PROPERTY = json.load(open(os.path.join(_ROOT, 'app_templates', 'property.json')))
fb = FakeBaserow()
rec = ap.apply(T, 7, PROPERTY, fb, lang='en', me={'name': 'A', 'email': 'a@example.com'}, actor='t', sample_rows=False)
rents = [s for s in fb.automations[rec['automations'][0]]['steps'] if s['type'] == 'local_baserow_create_row']
text = [json.dumps(s['service']) for s in rents]
ok('twelve rents, counted from the start of the lease and not from today', len(rents) == 12 and all('to_datetime(concat(get(' in x and 'now()' not in x and 'today()' not in x for x in text)
   and "'-01')" in text[0] and "'-03')" in text[0] and "to_duration('348d')" in text[11] and not afc.unknown_functions(' '.join(text)), text[1][:600])
nxt = next(a for a in PROPERTY['automations'] if a['name']['en'].startswith('Inspection done'))
ok('an inspection that has its next one gets no second', ['next_on', 'empty'] in nxt['if'] and any(s.get('update') and 'next_on' in s['set'] for s in nxt['steps']))

# T2626: a condition on a formula (it answers with the name of an option) is a text filter. The select
# filter there before it did not fit the field, and every order in production was sent to the check.
PROD = json.load(open(os.path.join(_ROOT, 'app_templates', 'production.json')))
for lang, built in (('en', 'Built'), ('de', 'Gebaut')):
    fb = FakeBaserow()
    rec = ap.apply(T, 7, PROD, fb, lang=lang, me={'name': 'A', 'email': 'a@example.com'}, actor='t', sample_rows=False)
    found = [s['service']['filters'] for a in fb.automations.values() for s in a['steps'] if s['type'] == 'local_baserow_list_rows']
    ok(f'{lang}: a select is filtered as a select, a formula as text', len(found) == 1 and [f['type'] for f in found[0]] == ['single_select_equal', 'equal']
       and found[0][1]['value'] == f"'{built}'", found)
bad = copy.deepcopy(PROD)
next(a for a in bad['automations'] if 'each' in a['steps'][0])['steps'][0]['where'][1] = ['quantity', 'is', '5']
ok('refused: "is" on a number', any('reads a select' in p for p in at.validate_template(bad)), at.validate_template(bad))

fb = FakeBaserow()
real = fb.add_step
fb.add_step = lambda *a, **k: (_ for _ in ()).throw(RuntimeError('no')) if a[2] == 'iterator' else real(*a, **k)
try:
    ap.apply(T, 7, CLINIC, fb, lang='en', me={'name': 'A', 'email': 'a@example.com'}, actor='t', sample_rows=False)
    ok('a failed step fails the install', False)
except ap.ApplyFailed:
    ok('a failed step rolls everything back', not fb.automations and all(t.get('trashed') for t in fb.tables.values()))
print(f'{passed} passed, {failed} failed')
sys.exit(1 if failed else 0)
