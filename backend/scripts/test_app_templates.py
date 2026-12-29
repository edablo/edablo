#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_app_templates.py -- T2294: every shipped app template
holds together BEFORE a customer clicks "Use this template".

Pure: the catalogue, the validator and the three projections (card, plan,
preview). A broken template caught here costs a red test; caught on a tenant it
costs a failed apply and a rollback in front of the person we are trying to
convince the panel works.
    python3 backend/scripts/test_app_templates.py
"""
import datetime, importlib, json, os, re, sys
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402
from backend.template_stories import clinic as clinic_story  # noqa: E402
try:
    from backend import app_templates as at
    from backend import page_templates as pt
    from backend.pageconfig_schema import validate_page_config, GRID_RES
except Exception as e:   # noqa: BLE001
    skip_import("test_app_templates", e)

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))

ALL = at.load_all()
ok('the catalogue is not empty', len(ALL) >= 1)
DAY = datetime.date(2026, 3, 10)


def untranslated(node, path=''):
    """Paths of human-readable strings that are NOT {"en","pl"} objects.
    Decision 9: a Polish tenant must not get an English app."""
    out = []
    TEXT_KEYS = ('label', 'name', 'description')
    if isinstance(node, dict):
        for k, v in node.items():
            if k in TEXT_KEYS and not (isinstance(v, dict) and v.get('en') and v.get('pl')):
                out.append(f'{path}.{k}')
            elif k not in ('map', 'columns', 'rows', 'widths', 'set'):   # 'set' = values by field key
                out += untranslated(v, f'{path}.{k}')
    elif isinstance(node, list):
        for i, v in enumerate(node):
            out += untranslated(v, f'{path}[{i}]')
    return out


def real_phones(node):
    """Phone numbers that somebody could own: the pages are public (T2593)."""
    if isinstance(node, dict):
        return [x for v in node.values() for x in real_phones(v)]
    if isinstance(node, list):
        return [x for v in node for x in real_phones(v)]
    text = str(node) if isinstance(node, str) else ''
    return [n for n in re.findall(r'\+\d[\d ()/-]{7,}\d', text)
            if not re.fullmatch(r'\+44 20 7946 0\d{3}|\+49 30 23125 \d{3}', n)]


ok('the check finds a number that may be real', real_phones({'a': [{'en': 'call +48 000 100 201'}]}) == ['+48 000 100 201'])
ok('the stories take their numbers from those ranges', not real_phones([clinic_story.phone(n) for n in range(0, 1200, 7)]))
for tid, tpl, err in ALL:
    ok(f'{tid}: every phone number is from a range reserved for fiction', not real_phones(tpl), real_phones(tpl)[:3])
    ok(f'{tid}: parses and validates', tpl is not None and not err, err)
    if tpl is None or err:
        continue
    ok(f'{tid}: every label/name/description has en AND pl', not untranslated(tpl), untranslated(tpl)[:5])
    # T2297: every string a person sees, in ALL five panel languages -- names,
    # options, pages, menu AND sample rows. A missing one is a red test here,
    # never a quiet English fallback in front of a German customer.
    miss = at.missing_translations(tpl)
    ok(f'{tid}: every visible string is in {"/".join(at.LANGS)}', not miss, miss[:8])
    for lang in at.LANGS[2:]:
        c = at.card(tpl, lang)
        ok(f'{tid}/{lang}: the card is not the English card',
           c['label'] != at.card(tpl, 'en')['label'] and c['tableNames'] != at.card(tpl, 'en')['tableNames'],
           (c['label'], c['tableNames']))
    ok(f'{tid}: has sample rows (a preview on empty tables shows nothing)',
       all(len(t.get('rows') or []) >= 3 for t in tpl['tables']),
       [(t['key'], len(t.get('rows') or [])) for t in tpl['tables']])
    for lang in at.LANGS:
        plan = at.plan(tpl, lang=lang, today=DAY, me={'name': 'A', 'email': 'a@b.c'})
        names = [t['name'].casefold() for t in plan['tables']]
        ok(f'{tid}/{lang}: table names are distinct', len(set(names)) == len(names), names)
        for t in plan['tables']:
            fn = [t['primary']['name'].casefold()] + [f['name'].casefold() for f in t['fields']]
            ok(f'{tid}/{lang}: field names of "{t["key"]}" are distinct', len(set(fn)) == len(fn), fn)
            for f in t['fields']:
                vals = [o['value'] for o in f['options']]
                if vals:
                    ok(f'{tid}/{lang}: option labels of {t["key"]}.{f["key"]} are distinct '
                       f'(rows find their option by label)', len(set(vals)) == len(vals), vals)
        flat = json.dumps(plan['tables'], ensure_ascii=False)
        ok(f'{tid}/{lang}: no unresolved token in sample rows', '@today' not in flat and '@me.' not in flat)
        prev = at.preview(tpl, lang=lang, today=DAY)
        ok(f'{tid}/{lang}: preview ids are far outside any real id range',
           all(int(t['id']) > at.PREVIEW_BASE for t in prev['tables']))
        for pg in prev['pages']:
            cfg = dict(pg['pageConfig']); cfg['_gridRes'] = GRID_RES
            errs = validate_page_config(cfg)
            raw = json.dumps(cfg)
            ok(f'{tid}/{lang}: page "{pg["label"]}" is a valid page config with no placeholder left',
               not errs and '{{' not in raw.replace('{{currentUser}}', ''), errs[:3] if errs else raw[:0])
            tids = {str(t['id']) for t in prev['tables']}
            used = {w.get('shared', {}).get('tableId') or w.get('config', {}).get('tableId')
                    for v in cfg['views'] for s in v['sections'] for w in s['body']['layout']}
            ok(f'{tid}/{lang}: page "{pg["label"]}" reads only this template\'s tables', used - {None} <= tids, used)
        # every preview row is keyed by field TITLE (the panel's row shape)
        for t in prev['tables']:
            titles = {f['title'] for f in t['fields']} | {'Id', 'id', '_lmb'}
            ok(f'{tid}/{lang}: rows of "{t["key"]}" use only that table\'s field titles',
               all(set(r) <= titles for r in t['rows']))
    c = at.card(tpl, 'pl')
    ok(f'{tid}: card counts what apply creates',
       c['creates'] == {'tables': len(tpl['tables']), 'pages': len(tpl['pages']),
                        'sampleRows': sum(len(t.get('rows') or []) for t in tpl['tables'])})
    for p in tpl['pages']:
        if p.get('template'):
            ok(f'{tid}: reused page template "{p["template"]}" exists', pt.load_template(p['template']) is not None)

# ---- the validator refuses, and names what is wrong ------------------------
base = next(t for _i, t, e in ALL if t is not None and not at.validate_template(t))
def broken(mut):
    t = json.loads(json.dumps(base)); mut(t); return at.validate_template(t)
ok('a link to a table that is not in the template is refused',
   any('not a table of this template' in p for p in broken(
       lambda t: t['tables'][0]['fields'].append({'key': 'zz', 'name': 'Zz', 'type': 'link_row', 'to': 'nowhere'}))))
ok('an unknown field type is refused',
   any('unknown type' in p for p in broken(
       lambda t: t['tables'][0]['fields'].append({'key': 'zz', 'name': 'Zz', 'type': 'barcode'}))))
ok('a row naming a field the table does not have is refused',
   any('is not a field of this table' in p for p in broken(lambda t: t['tables'][0]['rows'].append({'ghost': 1}))))
ok('a select value that is not an option id is refused',
   any('is not an option id' in p for p in broken(
       lambda t: [r.update({next(f['key'] for f in t['tables'][0]['fields'] if f['type'] == 'single_select'): 'nope'})
                  for r in t['tables'][0]['rows'][:1]])))
ok('a page mapped onto a field of the wrong type is refused in the page template\'s own words',
   any('needs a' in p for p in broken(
       lambda t: [pg['map'].update({k: pg['map']['title'] for k in pg['map'] if k not in ('main', 'title')})
                  for pg in t['pages'] if pg.get('template')])) or not any(pg.get('template') for pg in base['pages']))
# T2297: the completeness rule is a rule -- one German string removed is caught
# and named, and the catalogue then reports the file instead of serving it.
def _drop_de(t):
    t['tables'][0]['name'].pop('de', None)
_t = json.loads(json.dumps(base)); _drop_de(_t)
_miss = at.missing_translations(_t)
ok('a template with one German table name removed is incomplete, and the path is named',
   _miss == [f"{_t['tables'][0]['key']}.name"], _miss)
_t = json.loads(json.dumps(base)); _t['tables'][0]['rows'][0][_t['tables'][0]['primary']['key']] = 'Plain English sample'
ok('a sample text value written once (not per language) is incomplete',
   any(' row 0 ' in m for m in at.missing_translations(_t)), at.missing_translations(_t))
_t = json.loads(json.dumps(base)); _t['tables'][0]['rows'][0][_t['tables'][0]['primary']['key']] = 'SN-10231'
ok('a code ("SN-10231") may stay one string', not any(' row 0 ' in m for m in at.missing_translations(_t)))
import tempfile, shutil
_tmp = tempfile.mkdtemp()
try:
    _broken = json.loads(json.dumps(base)); _drop_de(_broken)
    with open(os.path.join(_tmp, base['id'] + '.json'), 'w', encoding='utf-8') as _f:
        json.dump(_broken, _f)
    _old, at.APP_TEMPLATES_DIR = at.APP_TEMPLATES_DIR, _tmp
    _cards = at.catalog('de')
    at.APP_TEMPLATES_DIR = _old
    ok('the gallery lists that file as broken ("not translated"), not as an English card',
       _cards and 'not translated' in (_cards[0].get('broken') or ''), _cards[:1])
finally:
    shutil.rmtree(_tmp, ignore_errors=True)
try:
    at.plan({'id': 'x'}); ok('plan() refuses an invalid template', False)
except at.AppTemplateError as e:
    ok('plan() refuses an invalid template and lists the problems', len(e.problems) >= 2)

# ---- helpers ---------------------------------------------------------------
taken = {'orders', 'orders 2'}
ok('unique_name: a clash gets the first free suffix', at.unique_name('Orders', taken) == 'Orders 3')
ok('unique_name: the chosen name is reserved', at.unique_name('Orders', taken) == 'Orders 4')
ok('unique_name: no clash, no suffix', at.unique_name('Fresh', taken) == 'Fresh')
ok('dates are relative to the day of apply',
   at.resolve_scalar('@today+3', 'en', DAY, None) == '2026-03-13'
   and at.resolve_scalar('@today-10', 'en', DAY, None) == '2026-02-28'
   and at.resolve_scalar('@today', 'en', DAY, None) == '2026-03-10')
ok('tr falls back to English', at.tr({'en': 'A'}, 'pl') == 'A' and at.tr({'en': 'A', 'pl': 'B'}, 'pl') == 'B')
ok('a template id cannot leave the directory',
   at.load_app_template('../templates/zlecenia') is None and at.load_app_template('nope') is None)

# T2701: a reused page template takes this template's own words and columns
def _page(tid, lang, i=0):
    t = at.load_app_template(tid)
    ids = at.preview_ids(t, lang)
    cfg = at.build_page_config(t, t['pages'][i], ids, 't2701')
    widgets = {w['type']: w for w in cfg['views'][0]['sections'][0]['body']['layout']}
    return ids, cfg['views'][0]['label'], widgets


for tid, tk, cols in (('crm', 'deals', ['name', 'company', 'stage', 'value', 'close']),
                      ('orders', 'orders', ['name', 'customer', 'status', 'amount', 'due'])):
    ids, _, widgets = _page(tid, 'en')
    conf = widgets['data']['views'][0]['typeConfig']
    want = [f'field_{ids.fields[(tk, c)]}' for c in cols]
    ok(f'{tid}: the list shows {", ".join(cols)}', conf['colOrder'] == want and list(conf['columns']) == want, conf['colOrder'])

for lang, word, stage in (('en', 'Deals', 'Stage'), ('pl', 'Szanse sprzedaży', 'Etap'), ('de', 'Verkaufschancen', 'Phase'),
                          ('es', 'Oportunidades', 'Fase'), ('it', 'Trattative', 'Fase')):
    _, tab, widgets = _page('crm', lang)
    got = (tab, widgets['stat']['config']['title'], widgets['chart']['config']['x']['fieldLabel'])
    ok(f'crm {lang}: the tab, the tile and the chart speak of deals', got == (word, word, stage), got)

alone = pt.load_template('zlecenia')
ok('the page template alone still needs a table, a status and a name, nothing more',
   [r['key'] for r in alone['requires']] == ['main', 'status', 'title']
   and pt.render(alone, {'tables': {'main': 1}, 'fields': {'status': 2, 'title': 3}})['views'][0]['label'] == 'Orders')
crm = at.load_app_template('crm')
bad = json.loads(json.dumps(crm))
bad['pages'][0]['columns'] = ['name', 'zz']
bad['pages'][0]['words'] = {'Ordres': {'en': 'Deals'}}
found = at.validate_template(bad)
ok('an unknown column and a word the page does not say are refused',
   any('"zz"' in p for p in found) and any('"Ordres"' in p for p in found), found)
half = json.loads(json.dumps(crm))
del half['pages'][0]['words']['Orders']['de']
ok('own words are required in every language', 'page 0.words["Orders"]' in at.missing_translations(half))

# T2571: a list page may name the order of its rows
ok('a sample date can carry a time of day',
   at.resolve_scalar('@today+1T09:30', 'en', DAY, None) == '2026-03-11T09:30:00Z')
clinic = at.load_app_template('clinic')
no_time = json.loads(json.dumps(clinic))
for fld in next(t for t in no_time['tables'] if t['key'] == 'appointments')['fields']:
    fld.pop('time', None)
ok('a time of day on a plain date field is refused', any('time of day' in p for p in at.validate_template(no_time)))
long_word = json.loads(json.dumps(base))
long_word['tables'][0]['fields'].append({'key': 'zz_long', 'name': 'Zz', 'type': 'number', 'prefix': {'en': 'Open: ', 'de': 'Offene Reparaturen: '}})
ok('a number prefix Baserow would refuse is refused, in any language', any('longer than 10' in p and 'Reparaturen' in p for p in at.validate_template(long_word)), at.validate_template(long_word))

# T2662: a template marked "beta" is offered by the beta panel only, whoever releases to LIVE
marked = {tid for tid, t, _e in at.load_all() if t and t.get('beta')}
was_env = os.environ.pop('PANEL_ENV', None)
for env, shown in ((None, False), ('live', False), ('dev', True)):
    os.environ.pop('PANEL_ENV', None)
    if env:
        os.environ['PANEL_ENV'] = env
    listed = {c['id'] for c in at.catalog('en')}
    ok(f'PANEL_ENV={env}: templates marked beta are {"listed" if shown else "not listed"}, the others are', (marked <= listed if shown else not marked & listed) and 'crm' in listed, sorted(marked & listed))
    ok(f'PANEL_ENV={env}: offered() says the same', at.offered({'beta': True}) is shown and at.offered({}) is True)
os.environ.pop('PANEL_ENV', None)
if was_env is not None:
    os.environ['PANEL_ENV'] = was_env

memory = at.load_app_template('service-memory')
page = at.preview(memory)['pages'][0]
raw = str(page)
ok('a list page opens sorted by the field the template names', "'sort': [{'id': 'field_" in raw and "'desc': True}]" in raw, raw[:300])
ok('its column widths and row height reach the page', "'colWidths': {'field_" in raw and "'rowHeight': 1" in raw)
bad = {**memory, 'pages': [{**memory['pages'][0], 'sort': [{'field': 'nope'}]}]}
ok('a sort by an unknown field is refused', any('sort needs' in p for p in at.validate_template(bad)))
bad = {**memory, 'pages': [{**memory['pages'][0], 'widths': {'nope': 100}, 'rowHeight': 9}]}
ok('widths of an unknown field and a wrong row height are refused', len(at.validate_template(bad)) == 2, at.validate_template(bad))

# ---- T2665: what a role adds arrives whole, and a list button does what the card's button does ----
from backend import template_fields as tf, template_roles as tr_  # noqa: E402


def form_entries(form):
    """(field, its settings) of every field a form shows."""
    for s in form.get('sections') or []:
        for b in s.get('body') or []:
            if isinstance(b, list) and b and isinstance(b[0], str):
                yield b[0], (b[3] if len(b) > 3 else {})


def lost_on_add(tpl):
    """What a role that may add a record cannot save with the table's form: a required field it may
    not fill in (the form answers 422), or a default that is dropped without a word. The signed-in
    person is written by the server; a default the FIELD itself has is filled in by the database."""
    out, fields = [], {t['key']: {f['key']: f for f in t['fields']} for t in tpl['tables']}
    for role in tpl.get('roles') or []:
        for form in tpl.get('forms') or []:
            tk = form['table']
            a = tr_.access(role, tk)
            if not a or not a['add']:
                continue
            for fk, conf in form_entries(form):
                if tr_.may_edit(a, fk) and fk not in a['hide']:
                    continue
                where = f'{role["key"]}, {tk}, "{form["name"]["en"]}": {fk}'
                own = ((fields[tk].get(fk) or {}).get('settings') or {}).get('default')
                want = conf.get('defaultValue')
                if fk in (form.get('required') or []):
                    out.append(where + ' is required')
                elif conf.get('dynamicSource') not in (None, 'currentUser') or (
                        want is not None and want not in (own, '{{option:%s__%s__%s}}' % (tk, fk, own))):
                    out.append(where + ' loses its default')
    return out


def buttons(node):
    if isinstance(node, dict):
        if isinstance(node.get('set'), dict) and 'label' in node:
            yield node
        for v in node.values():
            yield from buttons(v)
    elif isinstance(node, list):
        for v in node:
            yield from buttons(v)


def table_buttons(node, tk=None):
    """(table, button) of every button on a page."""
    if isinstance(node, dict):
        tk = node['table'] if isinstance(node.get('table'), str) else tk
        if isinstance(node.get('set'), dict) and 'label' in node:
            yield tk, node
        for v in node.values():
            yield from table_buttons(v, tk)
    elif isinstance(node, list):
        for v in node:
            yield from table_buttons(v, tk)


def days_missing(tpl):
    """List buttons that move a record to a state without the day the card's button writes down."""
    out = []
    for tk, b in table_buttons(tpl['pages']):
        for c in (c for card in tpl.get('cards') or [] if card['table'] == tk for c in buttons(card)):
            states = {k: v for k, v in c['set'].items() if v != '@today'}
            miss = [k for k, v in c['set'].items() if v == '@today' and k not in b['set']]
            if states and miss and all(b['set'].get(k) == v for k, v in states.items()):
                out.append(f'{tk}, "{b["label"]["en"]}": {miss}')
    return out


for tid, tpl, _err in ALL:
    if tpl:
        ok(f'{tid}: a role that may add a record can save the form', not lost_on_add(tpl), lost_on_add(tpl))
        ok(f'{tid}: a button in a list writes the same day as the one on the card', not days_missing(tpl), days_missing(tpl))

for tid, tk in (('agency', 'projects'), ('construction', 'sites')):
    spec = next(f for t in at.load_app_template(tid)['tables'] if t['key'] == tk for f in t['fields'] if f['key'] == 'rate')
    rate = importlib.import_module(f'backend.template_stories.{tid}').RATE
    ok(f'{tid}: a record added by a role that does not see the rate gets the usual one', tf.body(spec, 'en').get('number_default') == rate, spec)
number = {'type': 'number', 'settings': {'default': 5}}
ok('a number may have a default', tf.check_field('t', number, {}) == [] and tf.settings(number, 'en') == {})
ok('a default that is no number is refused', all(tf.check_field('t', {'type': 'number', 'settings': {'default': v}}, {}) for v in ('5', True, None, [5])))
ok('a default finer than the field, or below zero where it cannot be, is refused', all(tf.check_field('t', {'type': 'number', 'settings': {'default': v}}, {}) for v in (4.5, -1)))
ok('a number without a default asks for none', 'number_default' not in tf.body({'type': 'number'}, 'en'))

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
