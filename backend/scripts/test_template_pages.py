#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2593 C2: the short page notation. One page with every widget of a made-up boat hire
goes through the check, the preview and the panel's own page validator.
    python3 backend/scripts/test_template_pages.py"""
import copy, json, os, sys
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend import app_templates as at
    from backend.pageconfig_schema import GRID_RES, validate_page_config
except Exception as e:   # noqa: BLE001
    skip_import("test_template_pages", e)

passed = failed = 0


def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(('PASS  ' if cond else 'FAIL  ') + label + (f'  {extra}' if extra and not cond else ''))


def T(en, pl):
    return {'en': en, 'pl': pl, 'de': en + ' (de)', 'es': en + ' (es)', 'it': en + ' (it)'}


STATE = [{'id': 'out', 'label': T('Out', 'Na wodzie'), 'color': 'blue'}, {'id': 'back', 'label': T('Back', 'Wrócił'), 'color': 'green'}]
TODAY = [['day', 'date_is', 'today']]
WIDGETS = [
    {'w': 'stat', 'at': [0, 0, 6, 8], 'table': 'trips', 'title': T('Out now', 'Teraz'), 'where': [['state', 'equal', 'out']], 'good': 'zero'},
    {'w': 'stat', 'at': [6, 0, 6, 8], 'table': 'trips', 'title': T('Income', 'Przychód'), 'agg': ['sum', 'price'], 'list': ['name'], 'suffix': '%'},
    {'w': 'data', 'at': [0, 8, 24, 20], 'table': 'trips', 'title': T('Trips', 'Rejsy'), 'where': [{'any': [['boat', 'me'], ['price', 'higher_than', 5]]}],
     'views': [{'as': 'table', 'cols': ['name', 'day', 'state'], 'sort': ['-day'], 'group': 'state', 'widths': {'name': 200}, 'print': T('Trips', 'Rejsy'),
                'selected': [{'label': T('Later', 'Później'), 'icon': 'CalendarPlus', 'set': {'day': '+2w'}}],
                'tabs': [{'id': 'back', 'label': T('Back', 'Wróciły'), 'where': [['state', 'equal', 'back']]}]},
               {'as': 'gallery', 'name': T('Cards', 'Karty'), 'main': 'name', 'more': ['day', 'state'], 'photo': 'photo', 'fit': 'cover',
                'actions': [{'label': T('Back', 'Wrócił'), 'icon': 'Check', 'set': {'state': 'back'}},
                            {'label': T('New', 'Nowy'), 'icon': 'Plus', 'form': 'trips'}]},
               {'as': 'kanban', 'main': 'name', 'stack': 'state', 'hide': ['back']},
               {'as': 'calendar', 'start': 'day', 'shows': 'name', 'color': 'state', 'scale': 'week'},
               {'as': 'timeline', 'start': 'day', 'shows': 'name', 'resource': 'boat'}]},
    {'w': 'scheduler', 'at': [0, 28, 24, 20], 'table': 'trips', 'resource': 'boat', 'start': 'day', 'shows': 'name', 'scale': 'day', 'edit': True,
     'phone': 'list', 'rows_where': [['size', 'higher_than', 4]]},
    {'w': 'chart', 'at': [0, 48, 12, 16], 'table': 'trips', 'kind': 'bar', 'x': 'day', 'bucket': 'month', 'y': ['sum', 'price'], 'by': 'state', 'where': TODAY},
    {'w': 'pivot', 'at': [12, 48, 12, 16], 'table': 'trips', 'rows': 'boat', 'metrics': [{'label': T('Trips', 'Rejsy')}, {'agg': ['sum', 'price'], 'where': TODAY}]},
    {'w': 'matrix', 'at': [0, 64, 12, 16], 'table': 'trips', 'rows': 'boat', 'cols': 'state', 'shows': 'name'},
    {'w': 'alerts', 'at': [12, 64, 12, 16], 'title': T('Look here', 'Uwaga'), 'rules': [
        {'label': T('Out', 'Na wodzie'), 'quiet': T('All back', 'Wszystkie wróciły'), 'table': 'trips', 'where': [['state', 'equal', 'out']]}]},
    {'w': 'text', 'at': [0, 80, 12, 6], 'body': T('**Hello**', '**Witaj**')},
    {'w': 'image', 'at': [12, 80, 12, 6], 'file': '{{file:logo.png}}', 'alt': T('Logo', 'Logo')},
    {'w': 'form', 'at': [0, 86, 24, 20], 'table': 'trips'}]
TPL = {'id': 'boats', 'label': T('Boats', 'Łodzie'), 'description': T('Boats', 'Łodzie'), 'category': 'rental', 'icon': 'Ship',
       'tables': [{'key': 'boats', 'name': T('Boats', 'Łodzie'), 'primary': {'key': 'name', 'name': T('Boat', 'Łódź')},
                   'fields': [{'key': 'size', 'name': T('Size', 'Rozmiar'), 'type': 'number'}], 'rows': [{'name': T('Red', 'Czerwona')}]},
                  {'key': 'trips', 'name': T('Trips', 'Rejsy'), 'primary': {'key': 'name', 'name': T('Trip', 'Rejs')},
                   'fields': [{'key': 'day', 'name': T('Day', 'Dzień'), 'type': 'date', 'time': True}, {'key': 'price', 'name': T('Price', 'Cena'), 'type': 'number'},
                              {'key': 'photo', 'name': T('Photo', 'Zdjęcie'), 'type': 'file'}, {'key': 'boat', 'name': T('Boat', 'Łódź'), 'type': 'link_row', 'to': 'boats'},
                              {'key': 'state', 'name': T('State', 'Stan'), 'type': 'single_select', 'options': STATE}],
                   'rows': [{'name': 'A', 'state': 'out', 'price': 5}]}],
       'forms': [{'table': 'trips', 'name': T('New trip', 'Nowy rejs'), 'sections': [{'title': T('Trip', 'Rejs'), 'body': [['name', 12]]}]}],
       'cards': [{'table': 'trips', 'name': T('Trip', 'Rejs'), 'sections': [{'title': T('Trip', 'Rejs'), 'body': [['name', 12]]}]}],
       'menu': {'label': T('Boats', 'Łodzie'), 'icon': 'Ship'},
       'pages': [{'label': T('Harbour', 'Port'), 'icon': 'Ship', 'sections': [{'title': T('Today', 'Dzisiaj'), 'icon': 'Sun', 'widgets': WIDGETS}]}]}

ok('the template is valid', at.validate_template(TPL) == [], at.validate_template(TPL))
ok('and complete in every language', at.missing_translations(TPL) == [], at.missing_translations(TPL))
pre = at.preview(TPL, lang='pl')
page = pre['pages'][0]['pageConfig']
errs = validate_page_config({**page, '_gridRes': GRID_RES})
ok('the panel accepts the page', errs == [], errs)
fid = {f['title']: f['id'] for t in pre['tables'] if t['key'] == 'trips' for f in t['fields']}
w = page['views'][0]['sections'][0]['body']['layout']
kinds = [x['type'] for x in w]
ok('every widget is there', kinds == ['stat', 'stat', 'data', 'scheduler', 'chart', 'pivot', 'matrix', 'alerts', 'text', 'image', 'wizard'], kinds)
ok('ids are unique', len({x['id'] for x in w}) == len(w))
c = w[0]['config']['filters']['conditions'][0]
ok('a filter names the option in the language of the tenant', (c['field'], c['operator'], c['value']) == (fid['Stan'], 'equal', 'Na wodzie'), c)
ok('a tile opens the columns of the table view', w[0]['config']['listTable']['colOrder'] == [fid['Rejs'], fid['Dzień'], fid['Stan']])
ok('...or the ones it names', w[1]['config']['listTable']['colOrder'] == [fid['Rejs']])
views = {v['type']: v['typeConfig'] for v in w[2]['views']}
ok('five views, switchable', list(views) == ['table', 'gallery', 'kanban', 'calendar', 'timeline'] and w[2]['viewAccess']['allowUserSwitch'])
t = views['table']
ok('the standard of a table: search, sort, filter, group; no import, export or empty row',
   all(t[k] for k in ('allowUserSearch', 'allowUserSort', 'userFilterButton', 'allowUserGrouping'))
   and not any(t[k] for k in ('allowExcelImport', 'allowExport', 'allowAddRow')))
ok('a click opens the card, + opens the form', all(v.get('recordLayoutId') == 'rl_default' for v in views.values())
   and t['allowCreateRecord'] and t['addFormId'] == 'fm_default')
g = w[2]['shared']['developerFilter']['conditions'][0]
ok('"one of them" and "me"', g['type'] == 'group' and g['logicalOperator'] == 'or'
   and (g['conditions'][0]['operator'], g['conditions'][0]['value']) == ('link_row_has', '{{currentUser}}'), g)
ok('"fit" of a gallery is written, and only there', [k for k, v in views.items() if 'photoFit' in v] == ['gallery'] and views['gallery']['photoFit'] == 'cover')
b = t['buttons'][0]
ok('T2607: a button for the ticked rows', b['action'] == {'kind': 'setValues', 'scope': 'selected', 'values': {fid['Dzień']: {'mode': 'dynamic', 'src': 'twoWeeksAfterValue'}}} and b['label'] == 'Później', b)
ok('T2607: a table to print carries its title', t['pdf']['enabled'] and t['pdf']['title'] == 'Rejsy' and not any('pdf' in v for k, v in views.items() if k != 'table'), t['pdf'])
a = views['gallery']['cardActions']
ok('buttons on a card set a value or open a form', a['left'] == {'label': 'Wrócił', 'icon': 'Check', 'type': 'set', 'fieldId': fid['Stan'], 'value': 'Wrócił'}
   and a['right']['type'] == 'form' and a['right']['formId'] == 'fm_default', a)
x = copy.deepcopy(TPL)
x['pages'][0]['sections'][0]['widgets'][2]['views'][1]['actions'][0]['set'] = {'state': 'back', 'day': '@today'}
ok('T2665: a button on a card may write the day too', at.validate_template(x) == [] and '"todayFieldId"' in json.dumps(at.preview(x)), at.validate_template(x))
ok('T2663: buttons on a card are always in view', a['buttons'] == 'always', a)
ok('no placeholder is left', '{{file' not in json.dumps(page) and '{{field' not in json.dumps(page))

for label, words, change in [
        ('an unknown fit', '"fit" is for a gallery', lambda s: s[2]['views'][1].update(fit='stretch')),
        ('a first tab that is not there', 'there is no tab', lambda s: s[2]['views'][0].update(opens='nope')),
        ('an unknown field', 'is not a field', lambda s: s[0]['where'].append(['wind', 'equal', 1])),
        ('an unknown operator', 'is not a filter operator', lambda s: s[0]['where'].append(['day', 'is_empty'])),
        ('an unknown option', 'is not an option', lambda s: s[0]['where'].append(['state', 'equal', 'sunk'])),
        ('an unknown table', 'is not a', lambda s: s[4].update(table='cars')),
        ('an unknown widget', 'unknown widget', lambda s: s[0].update(w='map')),
        ('two widgets on each other', 'on each other', lambda s: s[1].update(at=[5, 0, 6, 8])),
        ('a widget outside the page', '24 columns', lambda s: s[1].update(at=[20, 0, 6, 8])),
        ('a matrix without a select', 'single select', lambda s: s[6].update(cols='boat')),
        ('a form that does not exist', 'has no form', lambda s: s[10].update(table='boats')),
        ('a button that sets a date', 'cannot write', lambda s: s[2]['views'][1]['actions'][0].update(set={'day': '2026-01-01'})),
        ('a button that writes two values', 'writes one value', lambda s: s[2]['views'][1]['actions'][0].update(set={'state': 'back', 'price': 1})),
        ('today in a field that is no date', 'one date field', lambda s: s[2]['views'][1]['actions'][0].update(set={'state': 'back', 'price': '@today'})),
        ('rows of a planner without a link', 'needs a link', lambda s: s[3].update(resource='state')),
        ('a tile without a list', 'name the columns', lambda s: s[0].update(table='boats', where=[]))]:
    x = copy.deepcopy(TPL)
    change(x['pages'][0]['sections'][0]['widgets'])
    ok('refused: ' + label, any(words in p for p in at.validate_template(x)), at.validate_template(x))
for i, word in ((0, 'order'), (1, 'id')):
    x = copy.deepcopy(TPL)
    (x['tables'][1]['primary'] if i == 0 else x['tables'][1]['fields'][1]).update(name=T('Way', word))
    ok(f'a name Baserow keeps for itself is refused: {word}', any('reserved' in p and '(pl)' in p for p in at.validate_template(x)), at.validate_template(x))
x = copy.deepcopy(TPL); x['tables'][1]['primary'].update(name=T('Order', 'Zlecenie'))
ok('...in that spelling only', at.validate_template(x) == [], at.validate_template(x))
s = w[3]['config']
ok('a planner: a list on a phone, and which linked rows it shows', s['phoneDay'] == 'list'
   and [c['operator'] for c in s['resourceFilter']['conditions']] == ['higher_than'], s)
ok('a date with a time is named as the panel names it', next(f['uidt'] for t in pre['tables'] if t['key'] == 'trips' for f in t['fields'] if f['id'] == fid['Dzień']) == 'DateTime')
x = copy.deepcopy(TPL)
x['tables'][0]['fields'].append({'key': 'mail', 'name': T('Mail', 'Poczta'), 'type': 'email'})
x['tables'][0]['rows'] = [{'name': 'Red', 'mail': 'red@boats.example'}, {'name': 'Blue', 'mail': '@me.email'}]
x['people'] = {'table': 'boats', 'emailField': 'mail'}
got = json.dumps(at.preview(x, lang='en')['pages'][0]['pageConfig'])
ok('"me" in the preview is the person with my e-mail', '{{currentUser}}' not in got and '"value": "Blue"' in got)

# T2663: a barcode scanner, and a column drawn as a barcode
x = copy.deepcopy(TPL)
x['tables'][1]['fields'].append({'key': 'code', 'name': T('Code', 'Kod'), 'type': 'text'})
x['pages'][0]['sections'].append({'title': T('Scan', 'Skan'), 'widgets': [
    {'w': 'scanner', 'at': [0, 0, 12, 20], 'table': 'trips', 'title': T('Scan', 'Skan'), 'code': 'code', 'shows': 'name', 'hit': ['state']},
    {'w': 'data', 'at': [12, 0, 12, 20], 'table': 'trips', 'views': [{'as': 'table', 'cols': ['name', 'code'], 'codes': {'code': 'ean13'}, 'rowHeight': 'M', 'print': T('Codes', 'Kody')}]}]})
pre = at.preview(x, lang='pl') if at.validate_template(x) == [] else {'pages': [{'pageConfig': {}}], 'tables': []}
page = pre['pages'][0]['pageConfig']
fid = {f['title']: f['id'] for t in pre['tables'] if t['key'] == 'trips' for f in t['fields']}
ok('the panel accepts a scanner', page and validate_page_config({**page, '_gridRes': GRID_RES}) == [], at.validate_template(x))
scan, table = [y for y in page['views'][0]['sections'][1]['body']['layout']]
ok('a scanner reads its field and opens the card', (scan['type'], scan['config']['codeFieldId'], scan['config']['labelFieldId'], scan['config']['hitFields'], scan['config']['onHit'], scan['config']['recordLayoutId'])
   == ('scanner', fid['Kod'], fid['Rejs'], [{'fieldId': fid['Stan'], 'label': 'Stan'}], 'card', 'rl_default'), scan)
ok('a column is drawn as a barcode, the others are not', {k: v.get('codeAs') for k, v in table['views'][0]['typeConfig']['columns'].items()} == {fid['Rejs']: None, fid['Kod']: 'ean13'}, table['views'][0]['typeConfig']['columns'])
tc = table['views'][0]['typeConfig']
ok('a row height by name becomes the number the table knows', tc['rowHeight'] == 2, tc['rowHeight'])
ok('a table with barcodes prints a sheet of labels', {k: tc['pdf']['labels'][k] for k in ('enabled', 'codeFieldId', 'kind')} == {'enabled': True, 'codeFieldId': fid['Kod'], 'kind': 'ean13'}, tc['pdf'])
for label, words, change in [('a scanner on a number', 'reads a text field', lambda s: s[0].update(code='price')), ('a scanner with an unknown action', '"card" or "open"', lambda s: s[0].update(on='jump')),
                             ('a barcode in a column that is not there', 'must be a column', lambda s: s[1]['views'][0].update(codes={'price': 'qr'})), ('an unknown row height', 'a row height is one of', lambda s: s[1]['views'][0].update(rowHeight='huge')),
                             ('an unknown barcode', 'drawn as one of', lambda s: s[1]['views'][0].update(codes={'code': 'upc'}))]:
    y = copy.deepcopy(x)
    change(y['pages'][0]['sections'][1]['widgets'])
    ok('refused: ' + label, any(words in p for p in at.validate_template(y)), at.validate_template(y))

# the pages "of whoever is signed in", named for a workspace that has its own list of people
names = {i: at.card(t, 'en')['personalNames'] for i, t, e in at.load_all() if t and not e}
ok('a tab and a page of one person are named', names['clinic'] == ['My visits', 'My day'], names['clinic'])
ok('a shared page of one person too', names['team'] == ['My tasks'], names['team'])
ok('a template without such a page names none', names['crm'] == [], names['crm'])
x = copy.deepcopy(TPL); x['pages'][0]['sections'][0]['widgets'][7]['rules'][0]['quiet'] = 'All back'
ok('a text in one language is reported', any('quiet' in m for m in at.missing_translations(x)), at.missing_translations(x))

print(f'\n{passed} passed, {failed} failed')
sys.exit(1 if failed else 0)
