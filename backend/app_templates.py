# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/app_templates.py -- T2294: APP templates (tables + pages + menu).
#
# A page template (page_templates.py, T1542) maps a layout onto tables the tenant
# already has. An APP template brings the tables with it: a bundle of tables with
# fields, the pages that read them, one menu section and optional sample rows.
# It is what lets a tenant with NOTHING start from something that works.
#
# THIS MODULE IS PURE (no DB, no HTTP, no disk writes): the catalogue, the
# validation of a template file, and the three projections of one template --
#   card()     what the gallery lists,
#   plan()     what apply has to create, in the tenant's language,
#   preview()  the same bundle rendered against FAKE ids, for the read-only
#              live preview in the browser (zero writes to the tenant).
# The side effects live in app_template_apply.py, which executes a plan and
# undoes it. Keeping the two apart is what lets the catalogue test prove every
# shipped template is internally consistent without a Baserow.
#
# FILE FORMAT (app_templates/<id>.json). Every human-readable string is
# {"en", "pl", "de", "es", "it"} -- decision 9 of T2294 (a Polish tenant gets Polish
# table names, field names, options and sample rows, not an English app inside a
# Polish panel), widened to all five panel languages by T2297. The validator
# still ACCEPTS a plain string (an export starts that way); missing_translations()
# is the completeness rule, and load_all() reports a shipped file that breaks it.
#   id, label, description, category, icon
#   tables: [{key, name, primary: {key, name},
#             fields: [{key, name, type, ...}],        # see FIELD_TYPES
#             rows:   [{<fieldKey>: value}]}]          # sample rows, optional
#   pages:  [{label, icon, template, map}              # a page template, mapped
#            | {label, icon, list: <tableKey>, columns: [fieldKey...]}
#            | {label, icon, pageConfig}]               # inline layout with
#              {{table:<tableKey>}} / {{field:<tableKey>__<fieldKey>}} (export)
#   menu:   {label, icon}
#   people: {table, emailField}    # optional: which table holds the people
#
# Sample values: a string "@today", "@today+3", "@today-10" is a date relative
# to the day of apply (a "deliveries today" tile must not read 0 a week after
# the file was written); "@me.name" / "@me.email" is the person applying; a
# link value is a LIST OF ROW INDEXES into the target table's rows.

import datetime
import json
import os
import re

from . import page_templates

APP_TEMPLATES_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'app_templates')

LANGS = page_templates.LANGS   # T2297: en, pl, de, es, it -- one tuple for both kinds
_KEY = re.compile(r'[a-z][a-z0-9_]{0,31}\Z')
_ID = re.compile(r'[a-z0-9_-]{1,64}\Z')
_REL_DAY = re.compile(r'@today(?:([+-])(\d{1,4}))?\Z')

# template type -> (Baserow REST type, Baserow model name, panel uidt).
# The model name is what page-template requirements are written in
# (page_templates.validate_mapping); the uidt is what the browser's schema
# endpoint answers, needed by preview(). One table so the three never drift.
FIELD_TYPES = {
    'text':            ('text', 'textfield', 'SingleLineText'),
    'long_text':       ('long_text', 'longtextfield', 'LongText'),
    'number':          ('number', 'numberfield', 'Number'),
    'boolean':         ('boolean', 'booleanfield', 'Checkbox'),
    'date':            ('date', 'datefield', 'Date'),
    'email':           ('email', 'emailfield', 'Email'),
    'phone_number':    ('phone_number', 'phonenumberfield', 'PhoneNumber'),
    'url':             ('url', 'urlfield', 'URL'),
    'single_select':   ('single_select', 'singleselectfield', 'SingleSelect'),
    'multiple_select': ('multiple_select', 'multipleselectfield', 'MultiSelect'),
    'link_row':        ('link_row', 'linkrowfield', 'LinkToAnotherRecord'),
}

# Baserow's select-option palette (the names its API accepts).
OPTION_COLORS = ('blue', 'green', 'red', 'yellow', 'orange', 'purple', 'cyan',
                 'pink', 'brown', 'gray', 'light-blue', 'light-green', 'light-red',
                 'light-yellow', 'light-orange', 'light-purple', 'light-cyan',
                 'light-pink', 'light-brown', 'light-gray', 'dark-blue', 'dark-green',
                 'dark-red', 'dark-yellow', 'dark-orange', 'dark-purple', 'dark-cyan',
                 'dark-pink', 'dark-brown', 'dark-gray')

# Fake ids for preview(): far above anything a real Baserow hands out, so the
# browser's preview layer can recognise them and no real table can collide.
PREVIEW_BASE = 900_000_000


class AppTemplateError(Exception):
    """A template file that does not hold together. Carries every problem found,
    not the first: fixing a template one round trip at a time is how a broken
    file ships."""

    def __init__(self, problems):
        self.problems = list(problems)
        super().__init__('; '.join(self.problems))


def tr(value, lang):
    """A template string in `lang`: plain strings pass through, {"en","pl",...}
    objects pick the language and fall back to English. The fallback is for a
    language the panel may add later; a SHIPPED template that needs it fails
    missing_translations() and the catalogue test (T2297)."""
    if isinstance(value, dict):
        v = value.get(lang)
        if v is None:
            v = value.get('en')
        if v is None and value:
            v = next(iter(value.values()))
        return '' if v is None else v
    return value


def _is_text(v):
    if isinstance(v, str):
        return bool(v.strip())
    return (isinstance(v, dict) and isinstance(v.get('en'), str) and bool(v['en'].strip())
            and all(k in LANGS and isinstance(x, str) for k, x in v.items()))


# ------------------------------------------------------------------ loading --

def load_app_template(template_id):
    """One app template in full, or None. The id is a FILE NAME off the wire, so
    it is held to the same safe alphabet as page templates."""
    if not template_id or not _ID.match(str(template_id)):
        return None
    path = os.path.join(APP_TEMPLATES_DIR, f'{template_id}.json')
    if not os.path.exists(path):
        return None
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def load_all():
    """[(id, template | None, error | None)] for every file, sorted. A broken
    file is REPORTED, never dropped -- a template that silently stops being
    offered is the quiet failure this whole family of modules refuses."""
    out = []
    if not os.path.isdir(APP_TEMPLATES_DIR):
        return out
    for name in sorted(os.listdir(APP_TEMPLATES_DIR)):
        if not name.endswith('.json'):
            continue
        tid = name[:-5]
        try:
            with open(os.path.join(APP_TEMPLATES_DIR, name), encoding='utf-8') as f:
                tpl = json.load(f)
            problems = validate_template(tpl)
            # T2297: a shipped template that is not in every panel language is
            # reported, not silently served in English to a German tenant.
            missing = missing_translations(tpl) if not problems else []
            if missing:
                problems.append(f'not translated ({len(missing)}): ' + ', '.join(missing[:5]))
            if tpl.get('id') != tid:
                problems.append(f'id "{tpl.get("id")}" does not match the file name')
            out.append((tid, tpl, '; '.join(problems) or None))
        except (OSError, ValueError) as e:
            out.append((tid, None, str(e)))
    return out


# --------------------------------------------------------------- validation --

# T2297: a sample value that may stay ONE string in every language -- a token
# resolved at apply ("@today+3", "@me.name") or a code with no lowercase word in
# it ("A-01", "SN-10231", "BX-300"). Anything with a word in it is content and
# is written per language ("natural local names, not word-by-word").
_NEUTRAL = re.compile(r'(@[a-z.+0-9-]+|[A-Z0-9][A-Z0-9/._ -]*)\Z')


def _complete(v):
    return isinstance(v, dict) and all(isinstance(v.get(l), str) and v[l].strip() for l in LANGS)


def missing_translations(tpl):
    """Paths of strings a person sees (gallery card, preview, what apply creates)
    that are NOT given in every language of LANGS. [] = complete. Kept apart
    from validate_template() on purpose: an export is structurally valid long
    before anyone translates it, while a SHIPPED template must be complete."""
    out = []

    def need(v, where):
        if not _complete(v):
            out.append(where)

    need(tpl.get('label'), 'label')
    need(tpl.get('description'), 'description')
    need((tpl.get('menu') or {}).get('label'), 'menu.label')
    for t in tpl.get('tables') or []:
        tk = t.get('key')
        need(t.get('name'), f'{tk}.name')
        need((t.get('primary') or {}).get('name'), f'{tk}.primary.name')
        types = {(t.get('primary') or {}).get('key'): 'text'}
        for f in t.get('fields') or []:
            types[f.get('key')] = f.get('type')
            need(f.get('name'), f'{tk}.{f.get("key")}.name')
            for o in f.get('options') or []:
                need(o.get('label'), f'{tk}.{f.get("key")}.option {o.get("id")}')
        for i, row in enumerate(t.get('rows') or []):
            for fk, v in row.items():
                kind = types.get(fk)
                if isinstance(v, dict):
                    need(v, f'{tk} row {i} {fk}')
                elif kind in ('text', 'long_text') and isinstance(v, str) and not _NEUTRAL.match(v):
                    out.append(f'{tk} row {i} {fk}')
    for i, p in enumerate(tpl.get('pages') or []):
        need(p.get('label'), f'page {i}.label')
    return out


def _field_index(tpl):
    """{tableKey: {fieldKey: fieldSpec}} with the primary included as type text."""
    out = {}
    for t in tpl.get('tables') or []:
        if not isinstance(t, dict):
            continue
        cols = {}
        prim = t.get('primary') or {}
        if isinstance(prim, dict) and prim.get('key'):
            cols[prim['key']] = {'key': prim['key'], 'name': prim.get('name'),
                                 'type': 'text', 'primary': True}
        for f in t.get('fields') or []:
            if isinstance(f, dict) and f.get('key'):
                cols.setdefault(f['key'], f)
        out[t.get('key')] = cols
    return out


def _check_value(spec, value, where, tpl, problems):
    kind = spec.get('type')
    if value is None:
        return
    if kind == 'link_row':
        target = next((t for t in tpl.get('tables') or [] if t.get('key') == spec.get('to')), None)
        n = len((target or {}).get('rows') or [])
        if not isinstance(value, list) or any(
                not isinstance(i, int) or isinstance(i, bool) or i < 0 or i >= n for i in value):
            problems.append(f'{where}: a link value is a list of row indexes into '
                            f'"{spec.get("to")}" (it has {n} rows)')
    elif kind in ('single_select', 'multiple_select'):
        wanted = value if kind == 'multiple_select' else [value]
        if kind == 'multiple_select' and not isinstance(value, list):
            problems.append(f'{where}: a multiple select value is a list of option ids')
            return
        ids = {o.get('id') for o in spec.get('options') or [] if isinstance(o, dict)}
        for v in wanted:
            if v not in ids:
                problems.append(f'{where}: "{v}" is not an option id of this field')
    elif kind == 'number':
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            problems.append(f'{where}: a number field needs a number')
    elif kind == 'boolean':
        if not isinstance(value, bool):
            problems.append(f'{where}: a checkbox needs true or false')
    elif kind == 'date':
        if not (isinstance(value, str) and (_REL_DAY.match(value)
                                            or re.match(r'\d{4}-\d{2}-\d{2}\Z', value))):
            problems.append(f'{where}: a date is "@today", "@today+N", "@today-N" or YYYY-MM-DD')
    else:
        if not (isinstance(value, str) or _is_text(value)):
            problems.append(f'{where}: expected text')


def validate_template(tpl):
    """Every problem with a template FILE; [] means it can be planned. Run by
    load_all() and by the catalogue test, so a broken template is caught at
    commit time rather than by a customer's failed (and rolled back) apply."""
    problems = []
    if not isinstance(tpl, dict):
        return ['the template is not an object']
    if not _ID.match(str(tpl.get('id') or '')):
        problems.append('id is missing or not [a-z0-9_-]')
    for k in ('label', 'description'):
        if not _is_text(tpl.get(k)):
            problems.append(f'{k} is missing (a string or {{"en","pl"}})')
    if not isinstance(tpl.get('category'), str) or not tpl.get('category'):
        problems.append('category is missing')
    tables = tpl.get('tables')
    if not isinstance(tables, list) or not tables:
        return problems + ['tables is empty']

    seen_tables = set()
    index = _field_index(tpl)
    for t in tables:
        if not isinstance(t, dict):
            problems.append('a table is not an object')
            continue
        tk = t.get('key')
        where = f'table "{tk}"'
        if not _KEY.match(str(tk or '')):
            problems.append(f'{where}: key must match [a-z][a-z0-9_]*')
        if tk in seen_tables:
            problems.append(f'{where}: duplicate table key')
        seen_tables.add(tk)
        if not _is_text(t.get('name')):
            problems.append(f'{where}: name is missing')
        prim = t.get('primary')
        if not (isinstance(prim, dict) and _KEY.match(str(prim.get('key') or ''))
                and _is_text(prim.get('name'))):
            problems.append(f'{where}: primary needs {{key, name}}')
        seen_fields = {(prim or {}).get('key')} if isinstance(prim, dict) else set()
        names = {str(tr((prim or {}).get('name'), 'en')).casefold()} if isinstance(prim, dict) else set()
        for f in t.get('fields') or []:
            if not isinstance(f, dict):
                problems.append(f'{where}: a field is not an object')
                continue
            fk = f.get('key')
            fw = f'{where} field "{fk}"'
            if not _KEY.match(str(fk or '')):
                problems.append(f'{fw}: key must match [a-z][a-z0-9_]*')
            if fk in seen_fields:
                problems.append(f'{fw}: duplicate field key')
            seen_fields.add(fk)
            if not _is_text(f.get('name')):
                problems.append(f'{fw}: name is missing')
            else:
                nm = str(tr(f.get('name'), 'en')).casefold()
                if nm in names:
                    problems.append(f'{fw}: two fields share the name "{tr(f.get("name"), "en")}"')
                names.add(nm)
            if f.get('type') not in FIELD_TYPES:
                problems.append(f'{fw}: unknown type "{f.get("type")}"')
                continue
            if f['type'] == 'link_row' and f.get('to') not in index:
                problems.append(f'{fw}: links to "{f.get("to")}", which is not a table of this template')
            if f['type'] in ('single_select', 'multiple_select'):
                opts = f.get('options')
                if not isinstance(opts, list) or not opts:
                    problems.append(f'{fw}: a select needs options')
                else:
                    ids = set()
                    for o in opts:
                        if not (isinstance(o, dict) and _KEY.match(str(o.get('id') or ''))
                                and _is_text(o.get('label')) and o.get('color') in OPTION_COLORS):
                            problems.append(f'{fw}: an option needs {{id, label, color}} with a Baserow colour')
                        elif o['id'] in ids:
                            problems.append(f'{fw}: duplicate option id "{o["id"]}"')
                        else:
                            ids.add(o['id'])
        for i, row in enumerate(t.get('rows') or []):
            if not isinstance(row, dict):
                problems.append(f'{where} row {i}: not an object')
                continue
            for fk, value in row.items():
                spec = index.get(tk, {}).get(fk)
                if spec is None:
                    problems.append(f'{where} row {i}: "{fk}" is not a field of this table')
                else:
                    _check_value(spec, value, f'{where} row {i} "{fk}"', tpl, problems)

    people = tpl.get('people')
    if people is not None:
        spec = index.get((people or {}).get('table'), {}).get((people or {}).get('emailField'))
        if not spec or spec.get('type') != 'email':
            problems.append('people: needs {table, emailField} naming an email field of this template')

    menu = tpl.get('menu')
    if not (isinstance(menu, dict) and _is_text(menu.get('label'))):
        problems.append('menu needs {label, icon}')
    pages = tpl.get('pages')
    if not isinstance(pages, list) or not pages:
        problems.append('pages is empty')
    for i, p in enumerate(pages or []):
        where = f'page {i}'
        if not isinstance(p, dict) or not _is_text(p.get('label')):
            problems.append(f'{where}: label is missing')
            continue
        if p.get('template'):
            problems.extend(_check_template_page(tpl, p, where, index))
        elif p.get('list'):
            cols = index.get(p['list'])
            if cols is None:
                problems.append(f'{where}: lists "{p["list"]}", which is not a table of this template')
            for c in p.get('columns') or []:
                if cols is not None and c not in cols:
                    problems.append(f'{where}: column "{c}" is not a field of "{p["list"]}"')
            for s in p.get('sort') or []:
                if cols is not None and not (isinstance(s, dict) and s.get('field') in cols):
                    problems.append(f'{where}: sort needs {{field, desc}} with a field of "{p["list"]}"')
            for f, px in (p.get('widths') or {}).items():
                if cols is not None and (f not in cols or not isinstance(px, int)):
                    problems.append(f'{where}: widths needs pixels for a field of "{p["list"]}"')
            if p.get('rowHeight', 0) not in (0, 1, 2, 4, 6):
                problems.append(f'{where}: rowHeight is 0, 1, 2, 4 or 6')
        elif isinstance(p.get('pageConfig'), dict):
            # an inline layout (what export_app_template.py writes): placeholders
            # are {{table:<tableKey>}} and {{field:<tableKey>__<fieldKey>}}
            raw = json.dumps(p['pageConfig'])
            for kind, key in set(page_templates._PLACEHOLDER.findall(raw)):
                if kind == 'table' and key not in index:
                    problems.append(f'{where}: {{{{table:{key}}}}} is not a table of this template')
                elif kind in ('field', 'fieldId'):
                    tk, _, fk = key.partition('__')
                    if fk not in index.get(tk, {}):
                        problems.append(f'{where}: {{{{{kind}:{key}}}}} is not a field of this template')
                elif kind not in ('table', 'field', 'fieldId'):
                    problems.append(f'{where}: {{{{{kind}:{key}}}}} is not supported in an inline page')
        else:
            problems.append(f'{where}: needs "template" (+ "map"), "list" or "pageConfig"')
    return problems


def _split_ref(ref):
    parts = str(ref or '').split('.')
    return (parts[0], parts[1]) if len(parts) == 2 else (None, None)


def _check_template_page(tpl, page, where, index):
    """A page that reuses a page template must satisfy what THAT template
    declares -- checked with the real validate_mapping against synthetic ids,
    so the rule is the one apply will meet and not a second copy of it."""
    problems = []
    pt = page_templates.load_template(page.get('template'))
    if not pt:
        return [f'{where}: page template "{page.get("template")}" does not exist']
    mapping, catalog, link_targets, people_tid = _synthetic_mapping(tpl, page, index)
    if mapping is None:
        return [f'{where}: map must give a table key for every table requirement and '
                f'"table.field" for every field requirement']
    for p in page_templates.validate_mapping(pt, mapping, catalog, link_targets=link_targets,
                                             people_table_id=people_tid):
        problems.append(f'{where} ({page["template"]}): {p}')
    return problems


def _ids(tpl):
    """Deterministic fake ids: {tableKey: tid}, {(tableKey, fieldKey): fid}."""
    tids, fids = {}, {}
    n = 0
    for ti, t in enumerate(tpl.get('tables') or []):
        tids[t.get('key')] = PREVIEW_BASE + ti + 1
        cols = [(t.get('primary') or {}).get('key')] + [f.get('key') for f in t.get('fields') or []]
        for fk in cols:
            n += 1
            fids[(t.get('key'), fk)] = PREVIEW_BASE + 1000 + n
    return tids, fids


def page_mapping(tpl, page, tids, fids):
    """The {tables, fields} mapping a page-template page needs, from this
    template's `map` and a set of ids (fake for preview, real for apply).
    Returns None when the map does not resolve."""
    pt = page_templates.load_template(page.get('template')) or {}
    pmap = page.get('map') or {}
    tables, fields = {}, {}
    for req in pt.get('requires') or []:
        key = req.get('key')
        ref = pmap.get(key)
        if req.get('kind') == 'table':
            if ref not in tids:
                return None
            tables[key] = tids[ref]
        else:
            tk, fk = _split_ref(ref)
            if (tk, fk) not in fids:
                return None
            fields[key] = fids[(tk, fk)]
    return {'tables': tables, 'fields': fields}


def _synthetic_mapping(tpl, page, index):
    tids, fids = _ids(tpl)
    mapping = page_mapping(tpl, page, tids, fids)
    if mapping is None:
        return None, None, None, None
    catalog, link_targets = {}, {}
    for tk, cols in index.items():
        catalog[tids[tk]] = {fids[(tk, fk)]: FIELD_TYPES[s['type']][1]
                             for fk, s in cols.items() if s.get('type') in FIELD_TYPES}
        link_targets[tids[tk]] = {fids[(tk, fk)]: tids.get(s.get('to'))
                                  for fk, s in cols.items() if s.get('type') == 'link_row'}
    people = tpl.get('people') or {}
    return mapping, catalog, link_targets, tids.get(people.get('table'))


# -------------------------------------------------------------- projections --

def card(tpl, lang='en'):
    """What the gallery lists for one app template."""
    return {
        'id': tpl['id'], 'kind': 'app',
        'label': tr(tpl.get('label'), lang),
        'description': tr(tpl.get('description'), lang),
        'category': tpl.get('category') or 'other',
        'icon': tpl.get('icon') or None,
        'creates': {'tables': len(tpl.get('tables') or []),
                    'pages': len(tpl.get('pages') or []),
                    'sampleRows': sum(len(t.get('rows') or []) for t in tpl.get('tables') or [])},
        'tableNames': [tr(t.get('name'), lang) for t in tpl.get('tables') or []],
        'pageNames': [tr(p.get('label'), lang) for p in tpl.get('pages') or []],
        # the page templates this bundle reuses -- lets the gallery offer
        # "use my own tables" when the tenant already has some (decision 4)
        'pageTemplates': [p['template'] for p in tpl.get('pages') or [] if p.get('template')],
    }


def catalog(lang='en'):
    """Gallery cards for every app template; broken files stay listed, marked."""
    out = []
    for tid, tpl, err in load_all():
        if tpl is None or err:
            out.append({'id': tid, 'kind': 'app', 'label': tid, 'description': '',
                        'category': 'other', 'icon': None, 'broken': err or 'unreadable',
                        'creates': {'tables': 0, 'pages': 0, 'sampleRows': 0},
                        'tableNames': [], 'pageNames': [], 'pageTemplates': []})
        else:
            out.append(card(tpl, lang))
    return out


def resolve_scalar(value, lang, today, me):
    """One sample value with its tokens resolved (dates, @me, language)."""
    value = tr(value, lang)
    if isinstance(value, str):
        m = _REL_DAY.match(value)
        if m:
            days = int(m.group(2) or 0) * (-1 if m.group(1) == '-' else 1)
            return (today + datetime.timedelta(days=days)).isoformat()
        if value == '@me.name':
            return (me or {}).get('name') or 'You'
        if value == '@me.email':
            return (me or {}).get('email') or 'you@example.com'
    return value


def unique_name(wanted, taken):
    """`wanted`, or `wanted 2`, `wanted 3`... -- the first one not in `taken`
    (a set of casefolded names). Decision 5: a clash gets a suffix, an existing
    table is never reused and never overwritten. The chosen name is added to
    `taken`, so two tables of one template cannot collide with each other."""
    name, n = wanted, 1
    while name.strip().casefold() in taken:
        n += 1
        name = f'{wanted} {n}'
    taken.add(name.strip().casefold())
    return name


def plan(tpl, lang='en', taken_names=(), today=None, me=None, with_rows=True):
    """What apply has to create, with every string in the tenant's language and
    every clash-prone name already resolved. Pure data; ids come later.

    {'tables': [{key, name, primary: {key, name},
                 fields: [{key, name, body}],            # body = Baserow REST body
                                                         #   (link_row carries 'to')
                 rows: [{fieldKey: resolved value}]}],
     'pages':  [...as in the template, labels translated],
     'menu':   {label, icon}, 'people': {...} | None}
    """
    problems = validate_template(tpl)
    if problems:
        raise AppTemplateError(problems)
    today = today or datetime.date.today()
    taken = {str(n).strip().casefold() for n in taken_names}
    out_tables = []
    for t in tpl['tables']:
        fields = []
        for f in t.get('fields') or []:
            body = {'type': FIELD_TYPES[f['type']][0]}
            if f['type'] == 'number':
                body['number_decimal_places'] = int(f.get('decimals') or 0)
                body['number_negative'] = bool(f.get('negative', False))
            elif f['type'] == 'date':
                body['date_format'] = 'ISO'
                if f.get('time'):
                    body['date_include_time'] = True
            elif f['type'] in ('single_select', 'multiple_select'):
                body['select_options'] = [{'value': tr(o['label'], lang), 'color': o['color']}
                                          for o in f['options']]
            fields.append({'key': f['key'], 'name': tr(f['name'], lang), 'type': f['type'],
                           'to': f.get('to'), 'body': body,
                           'options': [{'id': o['id'], 'value': tr(o['label'], lang),
                                        'color': o['color']} for o in f.get('options') or []]})
        rows = []
        if with_rows:
            for row in t.get('rows') or []:
                rows.append({fk: (v if isinstance(v, list) else resolve_scalar(v, lang, today, me))
                             for fk, v in row.items() if v is not None})
        out_tables.append({
            'key': t['key'], 'name': unique_name(tr(t['name'], lang), taken),
            'primary': {'key': t['primary']['key'], 'name': tr(t['primary']['name'], lang)},
            'fields': fields, 'rows': rows})
    pages = []
    for p in tpl['pages']:
        q = dict(p)
        q['label'] = tr(p['label'], lang)
        pages.append(q)
    return {'id': tpl['id'], 'label': tr(tpl['label'], lang), 'tables': out_tables,
            'pages': pages,
            'menu': {'label': tr(tpl['menu']['label'], lang),
                     'icon': tpl['menu'].get('icon') or tpl.get('icon') or None},
            'people': tpl.get('people') or None}


# --------------------------------------------------------- page config build --

_LIST_HEADER = {'visible': False, 'title': '', 'frameStyle': 'none', 'bgColor': 'none', 'buttons': []}


def list_page_config(table_id, column_field_ids, label, tag, sort=(), widths=None, row_height=0):
    """A plain one-table page: a full-width data widget in table view. Used for
    the supporting tables of a bundle (customers, categories) that no page
    template covers -- the same shape the shipped page templates use for their
    own list widget, so it is a layout the schema already accepts.
    `sort` = [(field id, descending)], `widths` = {field id: px}, `row_height` as in the
    panel: 0 = one line."""
    cols = [f'field_{int(fid)}' for fid in column_field_ids]
    return {
        '_v': 3,
        'views': [{
            'id': f'v_{tag}', 'label': label,
            'sections': [{
                'id': f's_{tag}', 'header': dict(_LIST_HEADER),
                'body': {'kind': 'composer', 'layout': [{
                    'id': f'w_{tag}', 'type': 'data', 'x': 0, 'y': 0, 'w': 24, 'h': 30,
                    'config': {'_initViewType': 'table'}, '_v': 2,
                    'shared': {'databaseId': 'baserow', 'tableId': str(int(table_id))},
                    'views': [{
                        'viewId': f'vw_{tag}', 'name': label, 'type': 'table',
                        'userFilter': {}, 'visibleFields': [], 'group': [],
                        'sort': [{'id': f'field_{int(fid)}', 'desc': desc} for fid, desc in sort],
                        'typeConfig': {'allowUserSearch': True,
                                       'columns': {c: {'visible': True} for c in cols},
                                       'colOrder': cols,
                                       **({'colWidths': {f'field_{int(f)}': px for f, px in widths.items()}} if widths else {}),
                                       **({'rowHeight': row_height} if row_height else {})}}],
                    'viewAccess': {'enabledTypes': ['table'], 'defaultViewId': f'vw_{tag}',
                                   'allowUserSwitch': False}}]}}]}]}


def build_page_config(tpl, page, tids, fids, tag, lang='en'):
    """The page config of one template page against a set of ids. Raises
    page_templates.TemplateProblem when a reused page template cannot render."""
    if page.get('template'):
        pt = page_templates.localized(page_templates.load_template(page['template']), lang)
        mapping = page_mapping(tpl, page, tids, fids)
        if not pt or mapping is None:
            raise page_templates.TemplateProblem(
                [f'page template "{page.get("template")}" cannot be mapped'])
        index = _field_index(tpl)
        models = {str(fids[(tk, fk)]): FIELD_TYPES[s['type']][1]
                  for tk, cols in index.items() for fk, s in cols.items()
                  if s.get('type') in FIELD_TYPES and (tk, fk) in fids}
        return page_templates.render(pt, mapping, field_models=models)
    if isinstance(page.get('pageConfig'), dict):
        mapping = {'tables': dict(tids),
                   'fields': {f'{tk}__{fk}': fid for (tk, fk), fid in fids.items()}}
        return page_templates.render({'pageConfig': page['pageConfig']}, mapping)
    tk = page['list']
    index = _field_index(tpl)
    cols = page.get('columns') or list(index[tk].keys())[:6]
    sort = [(fids[(tk, s['field'])], bool(s.get('desc'))) for s in page.get('sort') or []]
    return list_page_config(tids[tk], [fids[(tk, c)] for c in cols], tr(page.get('label'), lang), tag, sort,
                            {fids[(tk, f)]: px for f, px in (page.get('widths') or {}).items()}, page.get('rowHeight') or 0)


# ------------------------------------------------------------------ preview --

def preview(tpl, lang='en', today=None, me=None):
    """The whole bundle against FAKE ids, for the gallery's live preview: the
    schema in the shape the panel's schema endpoint answers, the sample rows in
    the shape its rows endpoint answers, and the page configs rendered by the
    SAME code apply uses. Nothing here touches the tenant."""
    p = plan(tpl, lang=lang, today=today, me=me, with_rows=True)
    tids, fids = _ids(tpl)
    tables = []
    row_ids = {}                      # tableKey -> [row id per index]
    for t in p['tables']:
        row_ids[t['key']] = [i + 1 for i in range(len(t['rows']))]
    opt_seq = 0
    for t in p['tables']:
        tk = t['key']
        fields = [{'id': f'field_{fids[(tk, t["primary"]["key"])]}',
                   'title': t['primary']['name'], 'uidt': 'SingleLineText',
                   'base_uidt': 'SingleLineText', 'primary': True, 'system': False}]
        opt_ids = {}
        for f in t['fields']:
            uidt = FIELD_TYPES[f['type']][2]
            fd = {'id': f'field_{fids[(tk, f["key"])]}', 'title': f['name'],
                  'uidt': uidt, 'base_uidt': uidt, 'primary': False, 'system': False}
            if f['options']:
                opts = []
                for o in f['options']:
                    opt_seq += 1
                    oid = PREVIEW_BASE + 500_000 + opt_seq
                    opt_ids[(f['key'], o['id'])] = {'id': oid, 'value': o['value'], 'color': o['color']}
                    opts.append({'id': oid, 'title': o['value'], 'color': o['color']})
                fd['options'] = opts
            if f['type'] == 'link_row':
                fd['link_row_table_id'] = tids[f['to']]
                fd['link_row_multiple_relationships'] = True
            if f['type'] == 'number':
                fd['number_decimal_places'] = f['body'].get('number_decimal_places', 0)
            if f['type'] == 'date':
                fd['date_format'] = 'ISO'
                fd['date_include_time'] = bool(f['body'].get('date_include_time'))
            fields.append(fd)
        by_key = {f['key']: f for f in t['fields']}
        titles = {t['primary']['key']: t['primary']['name']}
        titles.update({f['key']: f['name'] for f in t['fields']})
        # Rows in the shape the panel's /data endpoint answers: keyed by field
        # TITLE, a single select as its label, links and multi-selects as
        # [{id, value}] (router_baserow row projection).
        rows = []
        for i, row in enumerate(t['rows']):
            rid = row_ids[tk][i]
            out = {'Id': rid, 'id': rid, '_lmb': None}
            for fk, v in row.items():
                col = titles[fk]
                spec = by_key.get(fk)
                if spec is None:                      # the primary
                    out[col] = v
                elif spec['type'] == 'single_select':
                    out[col] = (opt_ids.get((fk, v)) or {}).get('value')
                elif spec['type'] == 'multiple_select':
                    out[col] = [{'id': opt_ids[(fk, x)]['id'], 'value': opt_ids[(fk, x)]['value']}
                                for x in v if (fk, x) in opt_ids]
                elif spec['type'] == 'link_row':
                    target = next(x for x in p['tables'] if x['key'] == spec['to'])
                    out[col] = [{'id': row_ids[spec['to']][j],
                                 'value': str(target['rows'][j].get(target['primary']['key'], ''))}
                                for j in v]
                else:
                    out[col] = v
            rows.append(out)
        tables.append({'id': str(tids[tk]), 'key': tk, 'title': t['name'],
                       'fields': fields, 'rows': rows})
    pages = []
    for i, pg in enumerate(p['pages']):
        cfg = build_page_config(tpl, pg, tids, fids, f'prev{i}', lang)
        cfg['pageId'] = f'tplpreview_{tpl["id"]}_{i}'
        pages.append({'label': pg['label'], 'icon': pg.get('icon') or None,
                      'template': pg.get('template') or None, 'pageConfig': cfg})
    return {'id': tpl['id'], 'label': p['label'], 'tables': tables, 'pages': pages}
