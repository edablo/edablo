#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2593 E1: computed fields, formats and field settings of an app template.

A small bike-rental template (nothing of a shipped one) goes through the real
validator, planner, preview and apply. The expected values are worked out by hand
below, never read back from the code under test.
    python3 backend/scripts/test_template_compute.py
"""
import copy, datetime, json, os, shutil, sys, tempfile
from zoneinfo import ZoneInfo
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
_TMP = tempfile.mkdtemp(prefix="t2593_")
os.environ["PANEL_DATA_DIR"] = _TMP
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend import app_templates as at, app_template_apply as ap
    from backend.tenant_paths import field_meta_dir
    from backend.scripts.app_template_fake import FakeBaserow, Killed
    from backend import access_audit
    access_audit.field_roles_changed = lambda *a, **k: None      # the audit log is a database table
except Exception as e:   # noqa: BLE001
    skip_import("test_template_compute", e)

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra != '' and not cond) else ""))


def w(en, de):
    return {'en': en, 'de': de, 'pl': en + ' pl', 'es': en + ' es', 'it': en + ' it'}


TODAY = datetime.date(2026, 7, 15)
TPL = {
    'id': 'bikes', 'label': w('Bikes', 'Räder'), 'category': 'Rental', 'description': w('Rental', 'Verleih'), 'icon': 'Bike',
    'tables': [
        {'key': 'bikes', 'name': w('Bikes', 'Räder'), 'primary': {'key': 'name', 'name': w('Bike', 'Rad')},
         'fields': [
             {'key': 'day_price', 'name': w('Day price', 'Tagespreis'), 'type': 'number', 'money': True},
             {'key': 'rides', 'name': w('Rides', 'Anzahl'), 'type': 'count', 'through': 'rentals'},
             {'key': 'earned', 'name': w('Earned', 'Umsatz'), 'type': 'formula', 'result': 'number',
              'money': True, 'formula': 'sum({rentals.value})'},
             {'key': 'last', 'name': w('Last out', 'Zuletzt'), 'type': 'formula', 'result': 'date',
              'formula': 'max({rentals.day})'},
             {'key': 'use', 'name': w('Use', 'Nutzung'), 'type': 'formula', 'result': 'text',
              'options': [{'id': 'none', 'label': w('Never', 'Nie'), 'color': 'gray'},
                          {'id': 'some', 'label': w("Rider's pick", 'Beliebt'), 'color': 'green'}],
              'formula': 'if({rides} > 0, {:some}, {:none})'}],
         'rows': [{'name': w('Red', 'Red'), 'day_price': 20}, {'name': w('Blue', 'Blue'), 'day_price': 12.5},
                  {'name': w('Old', 'Old'), 'day_price': 5}]},
        {'key': 'rentals', 'name': w('Rentals', 'Verleih'), 'primary': {'key': 'who', 'name': w('Who', 'Wer')},
         'fields': [
             {'key': 'nr', 'name': w('No.', 'Nr.'), 'type': 'autonumber'},
             {'key': 'bike', 'name': w('Bike', 'Rad'), 'type': 'link_row', 'to': 'bikes',
              'reverse': {'key': 'rentals', 'name': w('Rentals', 'Fahrten')}},
             {'key': 'day', 'name': w('Day', 'Tag'), 'type': 'date', 'time': True, 'format': 'EU'},
             {'key': 'days', 'name': w('Days', 'Tage'), 'type': 'number', 'suffix': w('days', 'Tage')},
             {'key': 'status', 'name': w('Status', 'Status'), 'type': 'single_select',
              'options': [{'id': 'open', 'label': w('Open', 'Offen'), 'color': 'blue'},
                          {'id': 'back', 'label': w('Back', 'Zurück'), 'color': 'green'}],
              'settings': {'default': 'open', 'required': True, 'transitions': [{'from': 'open', 'to': 'back'}]}},
             {'key': 'price', 'name': w('Price', 'Preis'), 'type': 'lookup', 'through': 'bike', 'target': 'day_price'},
             # declared before the field it needs: apply must order them itself
             {'key': 'late', 'name': w('Late', 'Spät'), 'type': 'formula', 'result': 'boolean',
              'formula': 'and({status} = {status:open}, {due} < today())'},
             {'key': 'value', 'name': w('Value', 'Wert'), 'type': 'formula', 'result': 'number', 'money': True,
              'formula': 'round(sum({bike.day_price}) * {days}, 2)'},
             {'key': 'due', 'name': w('Due', 'Fällig'), 'type': 'date'}],
         'rows': [{'who': w('Ann', 'Ann'), 'bike': [0], 'day': '@today-3T09:30', 'days': 2, 'status': 'open', 'due': '@today-1'},
                  {'who': w('Ben', 'Ben'), 'bike': [0], 'day': '@today-1T10:00', 'days': 1, 'status': 'back', 'due': '@today-1'},
                  {'who': w('Cy', 'Cy'), 'bike': [1], 'day': '@todayT08:00', 'days': 3, 'status': 'open'}]}],
    'pages': [{'key': 'rentals', 'label': w('Rentals', 'Verleih'), 'icon': 'List',
               'list': 'rentals', 'menu': 'work'},
              {'key': 'fleet', 'label': w('Fleet', 'Flotte'), 'icon': 'Bike', 'menu': 'stock', 'pageConfig': {
                  '_v': 3, 'views': [{'id': 'v', 'label': w('Fleet', 'Flotte'), 'sections': [{'id': 's', 'header': {}, 'body': {
                      'kind': 'composer', 'layout': [{'id': 'd', 'type': 'data', 'x': 0, 'y': 0, 'w': 24, 'h': 20, '_v': 2, 'config': {},
                       'shared': {'databaseId': 'baserow', 'tableId': '{{table:bikes}}', 'developerFilter': {
                           'logicalOperator': 'and', 'conditions': [{'field': '{{field:rentals__status}}', 'value': '{{optionId:rentals__status__open}}',
                                                                     'label': '{{option:rentals__status__open}}', 'go': '{{page:rentals}}'}]}},
                       'views': [{'viewId': 'g', 'name': w('Cards', 'Karten'), 'type': 'gallery', 'typeConfig': {}}]}]}}]}]}}],
    'menus': [{'key': 'work', 'label': w('Work', 'Arbeit'), 'icon': 'List'}, {'key': 'stock', 'label': w('Stock', 'Bestand'), 'icon': 'Bike'}],
    'cards': [
        {'table': 'rentals', 'name': w('Rental', 'Verleih'), 'header': ['who', 'status'],
         'print': {'title': w('Rental slip', 'Mietschein'), 'filename': 'Rental {record}'},
         'sections': [
             {'title': w('Flow', 'Ablauf'), 'icon': 'Workflow', 'color': 'amber', 'body': [
                 {'stages': 'status'},
                 {'buttons': [{'label': w('Take back', 'Zurücknehmen'), 'icon': 'Undo2', 'set': {'status': 'back', 'due': '@today'},
                               'confirm': w('Is the bike back?', 'Ist das Rad zurück?')}]}]},
             {'title': w('Details', 'Details'), 'body': [['who', 12], ['days', 6], ['value', 6], ['bike', 12], ['due', 24, 8]]},
             {'title': w('History', 'Verlauf'), 'collapsed': True, 'body': [{'history': True}]}]},
        {'table': 'bikes', 'name': w('Bike', 'Rad'), 'sections': [
            {'title': w('Rentals', 'Fahrten'), 'body': [
                ['name', 24], {'linked': 'rentals', 'columns': ['who', 'value'], 'sort': {'field': 'day', 'desc': True}},
                {'buttons': [{'label': w('New rental', 'Neuer Verleih'), 'form': 'rentals'}]}]}]}],
    'forms': [{'table': 'rentals', 'name': w('New rental', 'Neuer Verleih'), 'submit': w('Save', 'Speichern'),
               'required': ['who', 'bike'], 'sections': [{'title': w('Rental', 'Verleih'), 'body': [['who', 12], ['bike', 12]]}]}]}

problems = at.validate_template(copy.deepcopy(TPL))
ok('the bike template is valid', problems == [], problems)
ok('it is complete in every language', at.missing_translations(TPL) == [], at.missing_translations(TPL))


def broken(change):
    t = copy.deepcopy(TPL)
    change({f['key']: f for x in t['tables'] for f in x['fields']}, t)
    return at.validate_template(t)


for label, word, change in [
    ('a word in quotes', 'must be an option', lambda f, t: f['use'].update(formula="if({rides} > 0, 'Often', {:none})")),
    ('an unknown field', 'is not a field of this table', lambda f, t: f['value'].update(formula='{ghost} * 2')),
    ('an unknown option', 'is not an option', lambda f, t: f['late'].update(formula='{status} = {status:lost}')),
    ('an unknown function', 'not a function a template may use', lambda f, t: f['value'].update(formula='power({days}, 2)')),
    ('a wrong number of arguments', 'arguments', lambda f, t: f['value'].update(formula='round({days})')),
    ('a formula that does not parse', 'cannot be read', lambda f, t: f['value'].update(formula='({days} * 2')),
    ('a circle', 'computed from itself', lambda f, t: f['earned'].update(formula='{earned} + 1')),
    ('a count through a plain field', '"through" must name a link', lambda f, t: f['rides'].update(through='day_price')),
    ('a row setting a computed value', 'is computed', lambda f, t: t['tables'][1]['rows'][0].update(value=5)),
    ('a row setting a reverse link', 'is computed', lambda f, t: t['tables'][0]['rows'][0].update(rentals=[0])),
    ('a step to a missing option', 'a transition is', lambda f, t: f['status']['settings'].update(transitions=[{'to': 'x'}])),
    ('two fields with one name in German only', 'share the name "tag" (de)', lambda f, t: f['due']['name'].update(de='Tag')),
    ('two options with one name in Polish only', 'two options are called', lambda f, t: f['status']['options'][1]['label'].update(pl='Open pl')),
    ('a card showing an unknown field', 'is not a field of', lambda f, t: t['cards'][0]['sections'][1]['body'].append(['ghost', 6])),
    ('a related list through a plain field', 'is not a link', lambda f, t: t['cards'][1]['sections'][0]['body'][1].update(linked='day_price')),
    ('a button opening a missing form', 'does not exist', lambda f, t: t['cards'][1]['sections'][0]['body'][2]['buttons'][0].update(form='bikes')),
    ('a button setting a missing option', 'is not an option', lambda f, t: t['cards'][0]['sections'][0]['body'][1]['buttons'][0]['set'].update(status='lost')),
    ('a button that would send something', 'needs "set" or "form"', lambda f, t: t['cards'][0]['sections'][0]['body'][1]['buttons'].append({'label': 'x', 'url': 'mailto:a'})),
    ('an unknown widget on a card', 'unknown type', lambda f, t: t['cards'][0]['sections'][1]['body'].append({'type': 'hologram'})),
    ('a required field the form hides', 'required but not shown', lambda f, t: t['forms'][0]['required'].append('days')),
    ('a page in a missing menu section', 'not a menu section', lambda f, t: t['pages'][0].update(menu='attic')),
    ('an inline page with a dead placeholder', 'does not exist in this template', lambda f, t: t['pages'][1]['pageConfig'].update(x='{{table:ghost}}')),
    ('money on a text', 'belong to a number', lambda f, t: f['due'].update(money=True)),
]:
    got = broken(change)
    ok(f'refused: {label}', any(word in p for p in got), got)

t = copy.deepcopy(TPL)
t['cards'][0]['sections'][0]['title'] = 'Only English'
del t['pages'][1]['pageConfig']['views'][0]['label']['it']
ok('a card or page text in one language is reported', at.missing_translations(t)
   == ['card 0.sections[0].title', 'page 1.views[0].label'], at.missing_translations(t))

link = lambda to: {'type': 'link_row', 'to': to}  # noqa: E731
ok('rows are filled with link targets first, a circle does not hang it', [x['key'] for x in ap._fill_order([
    {'key': 'a', 'fields': [link('b')]}, {'key': 'b', 'fields': [link('c'), link('b')]}, {'key': 'c', 'fields': []},
    {'key': 'd', 'fields': [link('e')]}, {'key': 'e', 'fields': [link('d')]}])] == ['c', 'b', 'a', 'd', 'e'])

# ---- compiled formulas, in the tenant's words
plan = at.plan(TPL, lang='de', today=TODAY)
body = {(t['key'], f['key']): f['body'] for t in plan['tables'] for f in t['fields']}
ok('formula in German names', body[('rentals', 'late')]['formula'] ==
   "and(totext(field('Status')) = 'Offen', field('Fällig') < today())", body[('rentals', 'late')])
ok('lookup in German names', body[('bikes', 'earned')]['formula'] == "sum(lookup('Fahrten', 'Wert'))")
en = {(t['key'], f['key']): f for t in at.plan(TPL, lang='en', today=TODAY)['tables'] for f in t['fields']}
ok('an apostrophe in an option is escaped', "'Rider\\'s pick'" in en[('bikes', 'use')]['body']['formula'],
   en[('bikes', 'use')]['body'])
ok('money: 1.234,50 € in German, €1,234.50 in English',
   [body[('bikes', 'earned')][k] for k in ('number_prefix', 'number_suffix', 'number_separator')] == ['', '€', 'PERIOD_COMMA']
   and [en[('bikes', 'earned')]['body'][k] for k in ('number_prefix', 'number_suffix', 'number_separator')] == ['€', '', 'COMMA_PERIOD'])
order = plan['computed']
ok('a computed field comes after what it needs', order.index(['rentals', 'value']) < order.index(['bikes', 'earned'])
   and order.index(['bikes', 'rides']) < order.index(['bikes', 'use']), order)

# ---- a time of day is the wall clock of the person applying (July: Warsaw = UTC+2)
times = lambda tz: at.plan(TPL, today=TODAY, tz=tz)['tables'][1]['rows'][0]['day']  # noqa: E731
ok('09:30 in Warsaw is stored as 07:30 UTC', times(ZoneInfo('Europe/Warsaw')) == '2026-07-12T07:30:00Z', times(ZoneInfo('Europe/Warsaw')))
ok('09:30 without a zone stays as before', times(None) == '2026-07-12T09:30:00Z', times(None))

# ---- values, by hand: Red 20*2 + 20*1 = 60, Blue 12.5*3 = 37.5, Old nothing
pv = at.preview(TPL, lang='en', today=TODAY)
bikes, rentals = pv['tables']
val = lambda t, col: [r.get(col) for r in t['rows']]  # noqa: E731
ok('value per rental', val(rentals, 'Value') == [40.0, 20.0, 37.5], val(rentals, 'Value'))
ok('running number', val(rentals, 'No.') == [1, 2, 3])
ok('late: open and due before today only', val(rentals, 'Late') == [True, False, False], val(rentals, 'Late'))
ok('earned per bike', val(bikes, 'Earned') == [60.0, 37.5, 0.0], val(bikes, 'Earned'))
ok('count per bike', val(bikes, 'Rides') == [2, 1, 0], val(bikes, 'Rides'))
ok('last day out, empty when never', val(bikes, 'Last out') == ['2026-07-14', '2026-07-15', None], val(bikes, 'Last out'))
ok('text result is the option label', val(bikes, 'Use') == ["Rider's pick", "Rider's pick", 'Never'], val(bikes, 'Use'))
# T2738: a lookup of a lookup is one flat list, with the ids of the far table (measured on Baserow)
_far = {'people': {'mail': {'key': 'mail', 'type': 'email', '_table': 'people'}, 'login': {'key': 'login', 'type': 'formula', 'result': 'text', 'formula': 'lower({mail})', '_table': 'people'}},
        'visits': {'who': {'key': 'who', 'type': 'link_row', 'to': 'people', '_table': 'visits'}, 'of': {'key': 'of', 'type': 'link_row', 'to': 'guests', '_table': 'visits'},
                   'login': {'key': 'login', 'type': 'lookup', 'through': 'who', 'target': 'login', '_table': 'visits'}},
        'guests': {'visits': {'key': 'visits', 'type': 'link_row', 'to': 'visits', 'reverse_of': 'of', '_table': 'guests'},
                   'seen_by': {'key': 'seen_by', 'type': 'lookup', 'through': 'visits', 'target': 'login', '_table': 'guests'}}}
from backend import template_compute as tc  # noqa: E402
_got = tc.evaluate(_far, {'people': [{'mail': 'Anna@X.example'}, {'mail': 'b@x.example'}], 'visits': [{'who': [0, 1], 'of': [0]}, {'who': [1], 'of': [1]}],
                          'guests': [{}, {}, {}]}, datetime.date(2026, 12, 31), str)
ok('a lookup of a lookup: every person of every visit, in small letters',
   [g['seen_by'] for g in _got['guests']] == [[(0, 'anna@x.example'), (1, 'b@x.example')], [(1, 'b@x.example')], []], _got['guests'])
ok('a lookup of a lookup is accepted', not tc.check_field('guests', _far['guests']['seen_by'], _far))
ok('...but not one that ends at a link', tc.check_field('guests', _far['guests']['seen_by'], {**_far, 'visits': {**_far['visits'], 'login': {**_far['visits']['login'], 'target': 'boss'}},
                                                         'people': {**_far['people'], 'boss': {'type': 'link_row', 'to': 'people', '_table': 'people'}}}))
ok('lookup is a list of {id, value}', [[x['value'] for x in v] for v in val(rentals, 'Price')] == [[20], [20], [12.5]], val(rentals, 'Price'))
ok('the reverse link lists its rows', [len(v or []) for v in val(bikes, 'Rentals')] == [2, 1, 0], val(bikes, 'Rentals'))
kinds = {f['title']: f['uidt'] for f in bikes['fields']}
ok('computed fields answer the panel types', (kinds['Earned'], kinds['Last out'], kinds['Use'], kinds['Rides'])
   == ('FormulaNumber', 'FormulaDate', 'Formula', 'Count'), kinds)
json.dumps(pv)

# ---- apply: bodies, settings, and undo after every step
TENANT, APP = 'bikes', 7


def world(fb):
    files = {}
    for d, _x, names in os.walk(os.path.join(_TMP, TENANT)):
        for n in names:
            if '.history' not in d and n != 'app_templates.json':
                doc = json.load(open(os.path.join(d, n)))
                if isinstance(doc, dict):
                    doc.pop('_rev', None)
                files[os.path.join(d, n)] = doc
    return {i: t['name'] for i, t in fb.tables.items() if not t['trashed']}, files


def fresh():
    shutil.rmtree(os.path.join(_TMP, TENANT), ignore_errors=True)
    os.makedirs(field_meta_dir(TENANT), exist_ok=True)
    with open(os.path.join(field_meta_dir(TENANT), '5.json'), 'w') as f:
        json.dump({'mine': 1}, f)
    from backend.tenant_paths import sidebar_config_dir, NS_DRAFT
    with open(os.path.join(sidebar_config_dir(TENANT, NS_DRAFT), 'full_config.json'), 'w') as f:
        json.dump({'sections': []}, f)
    return FakeBaserow()


fb = fresh()
rec = ap.apply(TENANT, APP, TPL, fb, lang='en', today=TODAY)
rt, bt = rec['tables']['rentals'], rec['tables']['bikes']
made = {f['name']: (i, f) for i, f in fb.tables[rt]['fields'].items()}
bmade = {f['name']: (i, f) for i, f in fb.tables[bt]['fields'].items()}
ok('the reverse link has its own name', 'Rentals' in bmade, list(bmade))
ok('the lookup names the created fields', (made['Price'][1]['through_field_id'], made['Price'][1]['target_field_id'])
   == (made['Bike'][0], bmade['Day price'][0]), made['Price'])
ok('the count goes through the reverse link', bmade['Rides'][1]['through_field_id'] == bmade['Rentals'][0])
status_id, status = made['Status']
ok('a new row starts as Open', status['single_select_default'] == status['select_options'][0]['id'])
meta = json.load(open(os.path.join(field_meta_dir(TENANT), f'{rt}.json')))['fields']
ok('steps and required are field settings', meta == {f'field_{status_id}': {
    'required': True, 'transitions': [{'role': '*', 'from': 'Open', 'to': 'Back'}]}}, meta)
bmeta = json.load(open(os.path.join(field_meta_dir(TENANT), f'{bt}.json')))['fields']
ok('a text result has its colours', [o['color'] for o in bmeta[f'field_{bmade["Use"][0]}']['selectStyle']['options']]
   == ['gray', 'green'], bmeta)

def draft(folder, name):
    return json.load(open(os.path.join(folder(TENANT, 'draft'), f'{name}.json')))


from backend.tenant_paths import record_layouts_dir, record_forms_dir, page_configs_dir, sidebar_config_dir  # noqa: E402
st, bk = made['Status'], made['Bike'][0]
card = draft(record_layouts_dir, rt)
lay = card['layouts'][0]
ok('the card is the default of its table', (lay['layoutId'], lay['default'], card['clickLayoutId']) == ('rl_default', True, 'rl_default'))
ok('the card prints as a document', lay['toolbarConfig']['pdf']['enabled'] and lay['toolbarConfig']['pdf']['title'] == 'Rental slip')
flow = lay['sections'][0]['body']['widgets']
b0 = next(x for x in flow.values() if x['type'] == 'buttons')['config']['buttons'][0]
ok('the button sets the option by its label and today by the clock', b0['action']['values'] == {
    f'field_{st[0]}': 'Back', f'field_{made["Due"][0]}': {'mode': 'dynamic', 'src': 'today'}} and b0['confirm']['required'], b0)
grid = lay['sections'][1]['body']['grid']
ok('fields flow over 24 columns and wrap', [(g['x'], g['y'], g['w']) for g in grid] == [(0, 0, 12), (12, 0, 6), (18, 0, 6), (0, 4, 12), (0, 8, 24)], grid)
ok('a computed field cannot be edited on a card', [x['config']['editable'] for x in lay['sections'][1]['body']['widgets'].values()]
   == [True, True, False, True, True])
rel = next(x for x in draft(record_layouts_dir, bt)['layouts'][0]['sections'][0]['body']['widgets'].values() if x['type'] == 'linked')['config']
ok('the related list follows the reverse link and opens the card', rel['fieldId'] == f'field_{bmade["Rentals"][0]}'
   and rel['envelope']['shared']['tableId'] == rt and rel['envelope']['views'][0]['typeConfig']['recordLayoutId'] == 'rl_default')
form = draft(record_forms_dir, rt)['forms'][0]
ok('the form requires what it says', [x['config'].get('required') for x in form['sections'][0]['body']['widgets'].values()] == [True, True])
pages = [draft(page_configs_dir, p) for p in rec['pages']]
wid = lambda pg: pg['views'][0]['sections'][0]['body']['layout'][0]  # noqa: E731
tc0 = wid(pages[0])['views'][0]['typeConfig']
ok('a list opens the card and offers the form', (tc0['recordLayoutId'], tc0['allowEnlarge'], tc0['allowCreateRecord'], tc0['addFormId'])
   == ('rl_default', True, True, 'fm_default'), tc0)
c0 = wid(pages[1])['shared']['developerFilter']['conditions'][0]
ok('an inline page names real ids, options and pages', c0 == {'field': f'field_{st[0]}', 'value': str(st[1]['select_options'][0]['id']),
                                                             'label': 'Open', 'go': rec['pages'][0]}, c0)
side = draft(sidebar_config_dir, 'full_config')['sections']
ok('two menu sections, each with its page', [(x['label'], [p['id'] for p in x['subs']]) for x in side]
   == [('Work', rec['pages'][:1]), ('Stock', rec['pages'][1:])], side)
ok('nothing of it is live', not os.listdir(record_layouts_dir(TENANT, 'live')) and not os.listdir(record_forms_dir(TENANT, 'live')))
pre = {t['key']: t for t in at.preview(TPL, lang='de')['tables']}
ok('the preview carries the card and the form', pre['rentals']['recordLayouts']['layouts'][0]['name'] == 'Verleih'
   and pre['rentals']['recordForms']['forms'][0]['submitLabel'] == 'Speichern' and pre['bikes']['recordForms'] is None)

for step in ap.STEPS:
    fb = fresh(); before = world(fb)
    try:
        ap.apply(TENANT, APP, TPL, fb, today=TODAY, fail_after=step)
        ok(f'fail after {step} raises', False)
    except ap.ApplyFailed as e:
        ok(f'fail after {step}: exactly as before', world(fb) == before and e.rolled_back, world(fb))

fb = fresh(); before = world(fb); real = fb.create_field
fb.create_field = lambda tid, b: dict(real(tid, b), **({'error': 'bad type'} if b['type'] == 'formula' else {}))
try:
    ap.apply(TENANT, APP, TPL, fb, today=TODAY)
    ok('a formula Baserow marks as broken fails the apply', False)
except ap.ApplyFailed as e:
    ok('a formula Baserow marks as broken fails the apply', 'was refused' in str(e) and world(fb) == before, e)

fb = fresh(); before = world(fb)
def die(name, a):
    if name == 'create_field' and a[0] == 'Earned':
        raise Killed()
fb.fail_on = die
try:
    ap.apply(TENANT, APP, TPL, fb, today=TODAY)
except Killed:
    pass
fb.fail_on = None
ok('killed among the computed fields: the next call undoes it', ap.recover(TENANT, fb) and world(fb) == before)

shutil.rmtree(_TMP, ignore_errors=True)
print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
