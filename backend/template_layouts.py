# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/template_layouts.py -- T2593 E2: record cards, create forms and inline pages
# of an app template.
#
# A card (what a click on a row opens) and a form (what "+" opens) are written short:
#
#   {"table": "rentals", "name": T, "header": ["who", "status"],
#    "print": {"title": T, "filename": "Rental {record}"},
#    "sections": [{"title": T, "icon": "Info", "color": "blue", "collapsed": false,
#                  "body": [ENTRY, ...]}]}
#
# ENTRY, flowing left to right over 24 columns:
#   ["day", 12]  ["note", 24, 8]  ["who", 12, 4, {"editable": false}]     a field
#   {"stages": "status"}                                                  the stage path
#   {"buttons": [{"label": T, "icon", "color", "confirm": T, "visibleWhen": {...},
#                 "set": {"status": "back", "day": "@now"} | "form": "table[.id]"}]}
#       a date also takes "+1w", "+2w" or "+4w": that many weeks after the date it holds (T2607)
#       "also": {"rental": {"status": "returned"}}   next to "set", or on a form: values for the
#       records linked in that field, written with the same press or submit (T2602)
#   {"linked": "rentals", "columns": [...], "sort": {"field", "desc"}, "h": 16}   related rows;
#       "widths": {field: px} for the columns that need another width than the usual one (T2663)
#   {"history": true}                                                     changes and comments
#   {"type": "text", "w": 24, "h": 6, "config": {...}}                    any record widget
#
# T is a text in every language. A configuration (inline page, "config") may hold such a
# text anywhere, and placeholders inside any string:
#   {{table:k}} {{field:t__f}} {{fieldId:t__f}} {{option:t__f__o}} (label)
#   {{optionId:t__f__o}} {{page:key}} {{card:t}} {{form:t}} {{file:name.jpg}}
#
# The table's first card without an "id" is its default: every widget on that table opens
# it. PURE: no database, no disk; the result went through the normaliser and the validator
# the server runs when a designer saves a card.

import re

from . import recordlayout_schema as rls
from . import template_compute as tc
from .public_form_free import OPT_IN
from .page_templates import LANGS, TemplateProblem
from .template_fields import tr

CARD_DEFAULT, FORM_DEFAULT = 'rl_default', 'fm_default'
COLS, ROW = 24, 4                 # one line of fields at GRID_RES 2, as the Designer writes it
_PH = re.compile(r'\{\{([A-Za-z]+):([a-z0-9_.-]+)\}\}')
_SEEN_BY_PEOPLE = frozenset(('title', 'label', 'name', 'description', 'message', 'text', 'help',
                             'submitLabel', 'placeholder', 'subtitle', 'body', 'quiet', 'alt', 'all'))
_WORD = re.compile(r'[^\W\d_]{2,}')
_DYNAMIC = {'@now': 'now', '@today': 'today', '@me': 'currentUser',
            '+1w': 'oneWeekAfterValue', '+2w': 'twoWeeksAfterValue', '+4w': 'fourWeeksAfterValue'}


def is_text(v):
    return isinstance(v, dict) and 'en' in v and set(v) <= set(LANGS)


class Ids:
    """What placeholders resolve to: real ids at apply, fake ones in the preview."""

    def __init__(self, index, lang, tables, fields, options=None, pages=None, files=None):
        self.index, self.lang = index, lang
        self.tables, self.fields = tables, fields
        self.options, self.pages, self.files = options or {}, pages or {}, files or {}
        self.missing = set()

    def field(self, tk, fk):
        fid = self.fields.get((tk, fk))
        if not fid:
            self.missing.add(f'"{fk}" is not a field of "{tk}"')
        return f'field_{fid}'

    def label(self, tk, fk, oid):
        spec = (self.index.get(tk) or {}).get(fk) or {}
        o = next((o for o in spec.get('options') or [] if o['id'] == oid), None)
        if not o:
            self.missing.add(f'"{oid}" is not an option of "{tk}.{fk}"')
            return ''
        return tr(o['label'], self.lang)

    def _one(self, m):
        kind, key = m.groups()
        parts = key.split('__')
        if kind == 'table' and key in self.tables:
            return str(self.tables[key])
        if kind in ('field', 'fieldId') and len(parts) == 2:
            return self.field(*parts)[0 if kind == 'field' else 6:]
        if kind == 'option' and len(parts) == 3:
            return self.label(*parts)
        if kind == 'optionId' and tuple(parts) in self.options:
            return str(self.options[tuple(parts)])
        if kind == 'page' and key in self.pages:
            return self.pages[key]
        if kind == 'file' and key in self.files:
            return self.files[key]
        if kind in ('card', 'form') and parts[0] in self.tables:
            return item_id(kind, parts[1] if len(parts) > 1 else None)
        self.missing.add(f'{m.group(0)} does not exist in this template')
        return m.group(0)

    def fill(self, value):
        """`value` with its texts in one language and its placeholders resolved."""
        if is_text(value):
            return self.fill(tr(value, self.lang))
        if isinstance(value, dict):
            return {(_PH.sub(self._one, k) if isinstance(k, str) else k): self.fill(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self.fill(v) for v in value]
        return _PH.sub(self._one, value) if isinstance(value, str) else value

    def check(self):
        if self.missing:
            raise TemplateProblem(sorted(self.missing))


def item_id(kind, key):
    return (CARD_DEFAULT if kind == 'card' else FORM_DEFAULT) if not key else ('rl_' if kind == 'card' else 'fm_') + key


# --------------------------------------------------------------- one entry --

def _field(ids, tk, entry, required):
    fk = entry[0]
    spec = (ids.index.get(tk) or {}).get(fk) or {}
    cfg = {'fieldId': ids.field(tk, fk), 'lastKnownTitle': tr(spec.get('name'), ids.lang),
           'editable': spec.get('type') not in tc.COMPUTED}
    if fk in required:
        cfg['required'] = True
    if len(entry) > 3:
        cfg.update(ids.fill(entry[3]))
    return {'type': 'field', 'config': cfg}


def _set_values(ids, tk, values):
    out = {}
    for fk, v in values.items():
        col = ids.field(tk, fk)
        spec = (ids.index.get(tk) or {}).get(fk) or {}
        if isinstance(v, str) and v.startswith('@row.'):      # the value of another field of the record (T2624)
            out[col] = {'mode': 'dynamic', 'src': 'otherField', 'field': ids.field(tk, v[5:])}
        elif isinstance(v, str) and v in _DYNAMIC:
            out[col] = {'mode': 'dynamic', 'src': _DYNAMIC[v]}
        elif spec.get('type') == 'single_select' and v is not None:
            out[col] = ids.label(tk, fk, v)
        else:
            out[col] = ids.fill(v)
    return out


def _also(ids, tk, b):
    out = {}
    for via, values in (b.get('also') or {}).items():
        link = (ids.index.get(tk) or {}).get(via) or {}
        if link.get('type') != 'link_row' or link.get('to') not in ids.tables:
            ids.missing.add(f'"{via}" is not a link of "{tk}"')
        else:
            out[ids.field(tk, via)] = _set_values(ids, link['to'], values)
    return {'alsoSet': out} if out else {}


def button(ids, tk, b, bid):
    """One button in the shape the Designer writes. No kind of it sends anything."""
    if b.get('set'):
        action = {'kind': 'setValues', 'values': _set_values(ids, tk, b['set']), **_also(ids, tk, b)}
    elif b.get('form'):
        to, _, form = b['form'].partition('.')
        action = {'kind': 'form', 'tableId': ids.fill('{{table:%s}}' % to), 'formId': item_id('form', form), 'url': ''}
    else:
        action = {}
        ids.missing.add('a button needs "set" or "form"')
    ask = ids.fill(b.get('confirm') or '')
    return {'id': bid, 'buttonId': bid, 'label': ids.fill(b.get('label') or ''), 'icon': b.get('icon') or 'Check',
            'color': b.get('color') or 'blue', 'roles': [], 'ownerOnly': False, 'hidden': False,
            'visibility': 'visible', 'action': action, 'confirm': {'required': bool(ask), 'message': ask},
            **({'visibleWhen': ids.fill(b['visibleWhen'])} if b.get('visibleWhen') else {})}     # T2742


def _linked(ids, tk, e, title, cards):
    link = (ids.index.get(tk) or {}).get(e['linked']) or {}
    to = link.get('to')
    if link.get('type') != 'link_row' or to not in ids.tables:
        ids.missing.add(f'"{e["linked"]}" is not a link of "{tk}"')
        return {'type': 'linked', 'config': {}}
    cols = [ids.field(to, c) for c in e.get('columns') or []]
    config = {'colOrder': cols, 'columns': {c: {'visible': True} for c in cols}, 'allowLink': False,
              'allowUnlink': False, 'titleMode': 'off',      # the section already carries the title
              **({'colWidths': {ids.field(to, k): px for k, px in e['widths'].items()}} if e.get('widths') else {}),
              **ids.fill(e.get('config') or {})}
    if to in cards:
        config.setdefault('recordLayoutId', CARD_DEFAULT)
        config.setdefault('allowEnlarge', True)
    sort = e.get('sort')
    view, kind = f'lv_{tk}_{e["linked"]}', e.get('view') or 'table'
    return {'type': 'linked', 'config': {
        'fieldId': ids.field(tk, e['linked']), 'title': title, 'size': 'default', 'titleMode': 'off',
        'descriptionMode': 'off', 'defaultViewType': kind, 'displayMode': view, 'allowLink': False, 'allowUnlink': False,
        'envelope': {'_v': 2, 'type': 'data',
                     'shared': {'databaseId': 'baserow', 'tableId': int(ids.tables[to]), 'permissions': {},
                                'developerFilter': {'logicalOperator': 'and', 'conditions': []}},
                     'views': [{'viewId': view, 'name': title, 'type': kind, 'userFilter': {}, 'visibleFields': [],
                                'sort': [{'id': ids.field(to, sort['field']), 'desc': bool(sort.get('desc'))}] if sort else [],
                                'group': [], 'typeConfig': config}],
                     'viewAccess': {'enabledTypes': [kind], 'defaultViewId': view, 'allowUserSwitch': False}}}}


def _entry(ids, tk, e, n, title, cards, required):
    """-> [(width, height, widget)] of one body entry."""
    if isinstance(e, list) and e and isinstance(e[0], str):
        return [(e[1] if len(e) > 1 else 12, e[2] if len(e) > 2 else ROW, _field(ids, tk, e, required))]
    if not isinstance(e, dict):
        ids.missing.add('a body entry is a list [field, width] or an object')
        return []
    w = e.get('w') or COLS
    if e.get('stages'):
        moves = ((ids.index.get(tk) or {}).get(e['stages']) or {}).get('settings') or {}
        # T2742: without rules the path has no buttons under it, so it takes half the room
        return [(w, e.get('h') or (6 if moves.get('transitions') else 3), {'type': 'stages', 'config': {'fieldId': ids.field(tk, e['stages']), 'pathOnly': True}})]
    if e.get('buttons'):
        return [(w, e.get('h') or ROW, {'type': 'buttons', 'config': {
            'buttons': [button(ids, tk, b, f'b_{tk}_{n}_{i}') for i, b in enumerate(e['buttons'])]}})]
    if e.get('linked'):
        return [(w, e.get('h') or 16, _linked(ids, tk, e, title, cards))]
    if e.get('history'):
        return [(12, 18, {'type': 'history', 'config': {'title': '', 'titleMode': 'off'}}),
                (12, 18, {'type': 'comments', 'config': {}})]
    return [(w, e.get('h') or 6, {'type': e.get('type'), 'config': ids.fill(e.get('config') or {})})]


# --------------------------------------------------------- cards and forms --

def _section(ids, tk, s, n, cards, required):
    title = ids.fill(s.get('title') or '')
    header = {'visible': bool(title), 'title': title, 'titleIcon': s.get('icon') or '',
              'bgColor': s.get('color') or 'none', 'frameStyle': 'border' if s.get('color') else 'none',
              'defaultCollapsed': bool(s.get('collapsed')), 'buttons': [], 'print': s.get('print') is not False,
              **ids.fill(s.get('header') or {})}
    grid, widgets, x, y, line = [], {}, 0, 0, 0
    for i, e in enumerate(s.get('body') or []):
        for j, (w, h, widget) in enumerate(_entry(ids, tk, e, f'{n}_{i}', title, cards, required)):
            w = max(1, min(COLS, int(w)))
            if x + w > COLS:
                x, y, line = 0, y + line, 0
            key = f'w_{n}_{i}_{j}'
            widgets[key] = widget
            grid.append({'i': key, 'x': x, 'y': y, 'w': w, 'h': int(h)})
            x, line = x + w, max(line, int(h))
    return {'id': f'sec_{tk}_{n}', 'header': header, 'body': {'kind': 'composer', 'grid': grid, 'widgets': widgets}}


def _head(ids, tk, keys):
    w = COLS // max(1, len(keys))
    return {'headerGrid': [{'i': f'h_{i}', 'x': i * w, 'y': 0, 'w': w, 'h': ROW} for i in range(len(keys))],
            'headerWidgets': {f'h_{i}': _field(ids, tk, [k, w, ROW, {'editable': False}], ()) for i, k in enumerate(keys)}}


def default_tables(tpl, kind):
    """Tables with a default card ('cards') or form ('forms')."""
    return {c.get('table') for c in tpl.get(kind) or [] if not c.get('id')}


def envelopes(tpl, ids, kind):
    """{table key: the record_layouts / record_forms file} for kind 'cards' / 'forms'."""
    one = 'card' if kind == 'cards' else 'form'
    id_key = 'layoutId' if one == 'card' else 'formId'
    cards, by_table = default_tables(tpl, 'cards'), {}
    for c in tpl.get(kind) or []:
        tk = c['table']
        required = c.get('required') or ()
        lid = item_id(one, c.get('id'))
        item = {id_key: lid, 'name': ids.fill(c['name']), 'default': not c.get('id'),
                **_head(ids, tk, c.get('header') or []),
                'sections': [_section(ids, tk, s, f'{lid}_{n}', cards, required) for n, s in enumerate(c['sections'])]}
        if c.get('print'):
            item['toolbarConfig'] = {'pdf': {
                'enabled': True, 'header': True, 'orientation': c['print'].get('orientation') or 'portrait', 'colors': True,
                'title': ids.fill(c['print'].get('title') or ''), 'filename': ids.fill(c['print'].get('filename') or ''),
                'visibleTo': [], 'ownerOnly': False}}
        if one == 'form':
            item.update(_also(ids, tk, c))
            item[OPT_IN] = True   # T2744
        if c.get('submit'):
            item['submitLabel'] = ids.fill(c['submit'])
        by_table.setdefault(tk, []).append(item)
    out = {}
    for tk, items in by_table.items():
        cfg = {'layouts' if one == 'card' else 'forms': items}
        env = (rls.normalize_record_layouts if one == 'card' else rls.normalize_record_forms)(cfg, ids.tables[tk])
        env['_gridRes'] = rls.GRID_RES
        if one == 'card' and tk in cards:
            env[rls.CLICK_LAYOUT_KEY] = CARD_DEFAULT
        errs = (rls.validate_record_layouts if one == 'card' else rls.validate_record_forms)(env)
        if errs:
            raise TemplateProblem([f'{one} of "{tk}": {e}' for e in errs[:3]])
        out[tk] = env
    ids.check()
    return out


def pin(cfg, tpl, tables):
    """Every data widget of a page opens the default card of its table and offers its
    default form, unless the page says otherwise. In place."""
    back = {str(v): k for k, v in tables.items()}
    cards, forms = default_tables(tpl, 'cards'), default_tables(tpl, 'forms')
    for view in cfg.get('views') or []:
        for sec in view.get('sections') or []:
            for w in (sec.get('body') or {}).get('layout') or []:
                tk = back.get(str((w.get('shared') or {}).get('tableId')))
                for v in (w.get('views') or []) if tk and w.get('type') == 'data' else []:
                    conf = v.setdefault('typeConfig', {})
                    if tk in cards:
                        conf.setdefault('recordLayoutId', CARD_DEFAULT)
                        conf.setdefault('allowEnlarge', True)
                    if tk in forms and v.get('type') == 'table' and conf.setdefault('allowCreateRecord', True):
                        conf.setdefault('addFormId', FORM_DEFAULT)
    return cfg


# --------------------------------------------------------------- validation --

def shape_problems(tpl, index):
    """Problems that would stop the code above; what remains is found by running it."""
    out = []
    for kind in ('cards', 'forms'):
        seen = set()
        for i, c in enumerate(tpl.get(kind) or []):
            where = f'{kind[:-1]} {i}'
            if not isinstance(c, dict) or c.get('table') not in index:
                out.append(f'{where}: "table" is not a table of this template')
                continue
            if (c['table'], c.get('id')) in seen:
                out.append(f'{where}: "{c["table"]}" has two of this id')
            seen.add((c['table'], c.get('id')))
            if not (is_text(c.get('name')) or isinstance(c.get('name'), str)):
                out.append(f'{where}: name is missing')
            if not isinstance(c.get('sections'), list) or not c['sections'] or not all(isinstance(s, dict) for s in c['sections']):
                out.append(f'{where}: sections is empty')
                continue
            shown = {e[0] for s in c['sections'] for e in s.get('body') or [] if isinstance(e, list) and e}
            out += [f'{where}: "{r}" is required but not shown' for r in c.get('required') or [] if r not in shown]
    known = {k: {(c.get('table'), c.get('id') or '') for c in tpl.get(k) or [] if isinstance(c, dict)} for k in ('cards', 'forms')}
    for b in _buttons(tpl.get('cards')):
        to, _, form = str(b.get('form') or '').partition('.')
        if b.get('form') and (to, form) not in known['forms']:
            out.append(f'a button opens the form "{b["form"]}", which does not exist')
    return out


def _buttons(node):
    if isinstance(node, dict):
        yield from (b for b in node.get('buttons') or [] if isinstance(b, dict))
        node = list(node.values())
    if isinstance(node, list):
        for v in node:
            yield from _buttons(v)


def untranslated(node, where):
    """Paths of texts in a card, form or inline page that exist in one language only."""
    if is_text(node):
        return [] if all(isinstance(node.get(x), str) and node[x].strip() for x in LANGS) else [where]
    out = []
    if isinstance(node, dict):
        for k, v in node.items():
            if k in _SEEN_BY_PEOPLE and isinstance(v, str) and _WORD.search(_PH.sub('', v)):
                out.append(f'{where}.{k}')
            else:
                out += untranslated(v, f'{where}.{k}')
    elif isinstance(node, list):
        for i, v in enumerate(node):
            out += untranslated(v, f'{where}[{i}]')
    return out
