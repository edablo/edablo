# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/template_pages.py -- T2593 C2: the short notation for pages of an app template.
#
# A page {"label", "icon", "sections": [...]} becomes a complete page config. Written out
# in full one table widget is sixty lines; here it is one entry, and the standard of a
# good page (search, sort, filter and group on; import, export and empty new rows off;
# a tile opens its list) is a default instead of something to remember.
#
#   section  {"title", "text", "icon", "closed": true, "widgets": [...]}
#   widget   {"w": kind, "at": [x, y, w, h], "title", ...}, 24 columns wide:
#     stat       table, text, where, agg ["sum", field], good "zero" | "up", list [fields],
#                decimals, prefix, suffix
#     data       table, where, views [view, ...]; the first view is shown first
#     scheduler  table, resource, start, end, shows (a field), scale, hours [8, 18], color, where, edit,
#                load ["hours field", hours per person in the window] draws the workload,
#                rows_where (which rows of the linked table), phone ("list": the day scale is a list by hour on a phone)
#     chart      table, kind, x, bucket, y ["sum", field], by, where, sort, unit
#     pivot      table, rows, bucket, metrics [{label, agg [..], where}], where
#     matrix     table, rows, cols, shows (a field), color, where, edit
#     alerts     rules [{label, quiet, table, where, severity}]
#     text       body
#     image      file "{{file:name.jpg}}", alt
#     timer      table, start, end, hours (a number field), on (the link: what one works on), on_where, note,
#                person (link to the people table: who made the entry)
#     scanner    table, code (the text field that carries the barcode), shows (a field), hit [fields shown for a hit],
#                on "card" | "open" (what a hit does), add: true = an unknown code can be added (T2663)
#     form       table, form (an id, or left out for the default form): filled in step by step
#   view     {"as": "table", "cols": [...], "widths": {field: px}, "form": false,
#             "selected": [{"label", "icon", "color", "set": {field: value}}]}   buttons for the rows
#             the reader ticks (T2607); values as in a button of a card, "+2w" included;
#             "print": T = a PDF button, T is the title of the printed sheet
#             "tree": the link of a row to the row above it, in the same table: rows as a tree (T2626)
#             "codes": {field: "qr" | "code128" | "ean13"} draws the value as a barcode (T2663)
#             "import": true = rows can be imported from a CSV or Excel file (T2626)
#            {"as": "prodtree", "tree", "kind", "assembly" (option of "kind"), "shows", "photo", "project",
#             "done" [status field, option], "first": "simple" | "advanced" | "work",
#             "ops": [{"field", "status", "icon", "label", "person"}, in the order of work
#                     {"field", "order": supply status field, "finished": [options], "sent": [options]}]}   (T2626)
#            {"as": "gallery" | "kanban" | "list", "main", "more": [...], "photo", "size",
#             "fit" (gallery: "cover" fills the photo area, left out = the whole picture),
#             "actions": [left, right], "stack", "hide": [option ids],
#             "buttons": [{"label", "icon", "color", "form": "table[.form]"}] above the cards (T2742)}
#            {"as": "calendar" | "timeline" | "scheduler", "start", "end", "shows", ...}
#            calendar also: "hours": [8, 18] = day, 3 days and week with hours at the side (T2608),
#            "weekend": "show" | "collapse" | "hide", "add": true (a record can be added from the calendar)
#            each: "name", "sort": ["-field"], "group", "tabs": [{id, label, icon, where}],
#            "opens": a tab id (the tab shown first; left out = the tab of all records)
#   action   {"label", "icon", "set": {field: option id, number or text}} (no dates)
#            | {"label", "icon", "form": "table[.form]"} | {"label", "icon", "card": id}
#   where    [[field, operator, value], ...], all of them; {"any": [...]} = one of them.
#            A select takes its option id. Operator "me": the link is the person signed in;
#            on a text or a lookup: it holds the address they sign in with (small letters).
import json

from . import template_layouts as tl
from .filter_ops import CANONICAL_OPS, canonical_op
from .page_templates import TemplateProblem, load_template
from .template_fields import FIELD_TYPES, _FORMULA_UIDT, tr

GREEN, RED, BLUE = '#22c55e', '#ef4444', '#3b82f6'
_ROWS = {'S': 1, 'M': 2, 'L': 4, 'XL': 6}   # the table knows its row heights by number (tableHelpers.PX_MAP); a word it reads as the lowest row
_CODES = ('qr', 'code128', 'ean13')          # code_render.SYMBOLOGIES, without loading the drawing libraries
_LINES = ('table', 'list', 'gallery', 'kanban')
_TIMES = ('calendar', 'timeline', 'scheduler')
_SETTABLE = ('single_select', 'boolean', 'number', 'text', 'long_text', 'email', 'url', 'phone_number')


def _rule(color, op='otherwise', value=None):
    out = {'id': 'otherwise' if op == 'otherwise' else 'match', 'operator': op, 'color': color, 'applyBg': True}
    return out if value is None else {**out, 'value': value}


_GOOD = {'zero': [_rule(GREEN, '=', '0'), _rule(RED)], 'up': [_rule(GREEN)], None: [_rule(BLUE)]}


class Page:
    """Builds one page; `tag` makes its ids unique."""

    def __init__(self, tpl, ids, tag):
        self.tpl, self.ids, self.tag, self.n = tpl, ids, tag, 0
        self.cards, self.forms = tl.default_tables(tpl, 'cards'), tl.default_tables(tpl, 'forms')

    # ---- small parts ----------------------------------------------------------
    def new(self, kind):
        self.n += 1
        return f'{kind}_{self.tag}_{self.n}'

    def words(self, value):
        return self.ids.fill(value or '')

    def spec(self, tk, fk):
        spec = (self.ids.index.get(tk) or {}).get(fk)
        if spec is None:
            raise TemplateProblem([f'"{fk}" is not a field of "{tk}"'])
        return spec

    def f(self, tk, fk):
        self.spec(tk, fk)
        return self.ids.field(tk, fk)

    def name(self, tk, fk):
        return tr(self.spec(tk, fk)['name'], self.ids.lang)

    def uidt(self, tk, fk):
        spec = self.spec(tk, fk)
        if spec.get('primary'):
            return 'SingleLineText'
        if spec.get('type') == 'formula':
            return _FORMULA_UIDT.get(spec.get('result'), 'Formula')
        if spec.get('type') == 'date' and spec.get('time'):
            return 'DateTime'
        return FIELD_TYPES[spec.get('type') or 'link_row'][2]

    def table_id(self, tk):
        if tk not in self.ids.tables:
            raise TemplateProblem([f'"{tk}" is not a table of this template'])
        return str(self.ids.tables[tk])

    # ---- filters ----------------------------------------------------------------
    def where(self, tk, conds, joined='and'):
        return {'logicalOperator': joined, 'conditions': [self.cond(tk, c) for c in conds or []]}

    def cond(self, tk, c):
        if isinstance(c, dict):
            return {'id': self.new('g'), 'type': 'group', **self.where(tk, c['any'], 'or')}
        fk, op, value = c[0], c[1], c[2] if len(c) > 2 else ''
        if op == 'me':
            # a field of addresses holds the person's own one (T2738): a rule can so follow two links
            op, value = (('link_row_has', '{{currentUser}}') if self.spec(tk, fk).get('type') == 'link_row'
                         else ('equal', '{{currentUser.email}}'))
        elif value != '' and self.spec(tk, fk).get('options'):
            value = self.ids.label(tk, fk, value)
        if canonical_op(op) not in CANONICAL_OPS:         # dropped by the server without a word: it would show every row
            raise TemplateProblem([f'"{op}" on "{fk}" is not a filter operator'])
        return {'id': self.new('f'), 'type': 'condition', 'field': self.f(tk, fk), 'fieldUidt': self.uidt(tk, fk),
                'operator': op, 'value': str(value), '_fieldLabel': self.name(tk, fk)}

    # ---- views of a table --------------------------------------------------------
    def tabs(self, tk, tabs, first, opens=None):
        if opens and opens != 'all' and opens not in [t['id'] for t in tabs or []]:
            raise TemplateProblem([f'"opens": there is no tab "{opens}"'])
        if not tabs:
            return {}
        return {'allTab': {'id': 'all', 'label': self.words(first or ALL), 'icon': 'List'}, 'defaultTabId': opens or 'all',
                'userTabs': [{'id': t['id'], 'label': self.words(t['label']), 'icon': t.get('icon') or 'List',
                              'filters': self.where(tk, t['where'])} for t in tabs],
                'showTabCounts': True, 'filterPersistence': 'reset'}

    def action(self, tk, a):
        if not a:
            return None
        out = {'label': self.words(a['label']), 'icon': a.get('icon') or ''}
        if a.get('form'):
            to, _, key = a['form'].partition('.')
            return {**out, 'type': 'form', 'tableId': self.table_id(to), 'formId': tl.item_id('form', key or None)}
        if a.get('card'):
            return {**out, 'type': 'open', 'recordLayoutId': tl.item_id('card', a['card'])}
        days = [k for k, v in a['set'].items() if v == '@today']
        rest = [(k, v) for k, v in a['set'].items() if v != '@today']
        if len(rest) != 1 or len(days) > 1 or any(self.spec(tk, k).get('type') != 'date' for k in days):
            raise TemplateProblem(['a card button writes one value, and today into one date field at most'])
        (fk, value), = rest
        if self.spec(tk, fk).get('type') not in _SETTABLE:
            raise TemplateProblem([f'a card button cannot write "{fk}"'])
        if self.spec(tk, fk).get('options'):
            value = self.ids.label(tk, fk, value)
        return {**out, 'type': 'set', 'fieldId': self.f(tk, fk), 'value': value,
                **({'todayFieldId': self.f(tk, days[0])} if days else {}),
                **({'offWhen': [self.ids.label(tk, fk, o) for o in a['off']]} if a.get('off') else {})}      # T2742

    def color(self, tk, fk):
        return {'colorRules': {'backgroundField': self.f(tk, fk), 'backgroundFieldLabel': self.name(tk, fk),
                               'background': [], 'leftBorder': []}} if fk else {}

    def opens(self, tk):
        return {'recordLayoutId': tl.CARD_DEFAULT, 'allowEnlarge': True} if tk in self.cards else {}

    def columns(self, tk, cols):
        fids = [self.f(tk, c) for c in cols]
        return {'colOrder': fids, 'columns': {i: {'visible': True} for i in fids}}

    def as_table(self, tk, v):
        out = {**self.columns(tk, v['cols']), 'allowUserGrouping': True, 'allowExcelImport': False,
               'allowExport': False, 'allowAddRow': False}
        out['allowCreateRecord'] = tk in self.forms and v.get('form') is not False
        if out['allowCreateRecord']:
            out['addFormId'] = tl.item_id('form', v.get('form') or None)
        if v.get('import'):
            out['allowExcelImport'] = True
        if v.get('tree'):
            out['hierarchy'] = {'parentFieldId': self.above(tk, v['tree']), 'lead': 'level'}
        if v.get('widths'):
            out['colWidths'] = {self.f(tk, k): px for k, px in v['widths'].items()}
        for fk, kind in (v.get('codes') or {}).items():
            if fk not in v['cols'] or kind not in _CODES:
                raise TemplateProblem([f'"codes": "{fk}" must be a column of the view, drawn as one of {", ".join(_CODES)}'])
            out['columns'][self.f(tk, fk)]['codeAs'] = kind
        if v.get('rowHeight'):
            out['rowHeight'] = _ROWS.get(v['rowHeight'], v['rowHeight'])
            if out['rowHeight'] not in (0, *_ROWS.values()):
                raise TemplateProblem([f'a row height is one of {", ".join(_ROWS)}'])
        if v.get('print'):
            out['pdf'] = {'enabled': True, 'header': True, 'orientation': v.get('paper') or 'portrait', 'title': self.words(v['print'])}
            for fk, kind in list((v.get('codes') or {}).items())[:1]:      # a printed table has the numbers; the sheet of labels has the bars
                out['pdf']['labels'] = {'enabled': True, 'codeFieldId': self.f(tk, fk), 'codeFieldLabel': self.name(tk, fk), 'kind': kind}
        if v.get('selected'):
            out['buttons'] = [tl.button(self.ids, tk, b, self.new('b')) for b in v['selected']]
            for b in out['buttons']:
                b['action']['scope'] = 'selected'
        return out

    def above(self, tk, fk):
        """The link of a row to the row above it: a link of the table to itself."""
        if self.spec(tk, fk).get('type') != 'link_row' or self.spec(tk, fk).get('to') != tk:
            raise TemplateProblem([f'"tree" needs a link of "{tk}" to itself, "{fk}" is none'])
        return self.f(tk, fk)

    def as_prodtree(self, tk, v):
        ops, sent, finished = [], [], []
        for i, o in enumerate(v['ops']):
            op = {'id': f'op_{i}', 'fieldId': self.f(tk, o['field']), 'icon': o.get('icon') or 'CircleDot', 'hue': i,
                  'label': self.words(o.get('label') or self.spec(tk, o['field'])['name']), 'parallel': bool(o.get('parallel')), 'order': bool(o.get('order'))}
            if o.get('order'):
                op.update(statusFieldId='', orderStatusFieldId=self.f(tk, o['order']))
                finished += [self.ids.label(tk, o['order'], x) for x in o['finished']]
                sent += [self.ids.label(tk, o['order'], x) for x in o['sent']]
            else:
                op['statusFieldId'] = self.f(tk, o['status'])
            if o.get('person'):
                op['personFieldId'] = self.f(tk, o['person'])
            ops.append(op)
        out = {'parentFieldId': self.above(tk, v['tree']), 'labelFieldId': self.f(tk, v['shows']), 'operations': ops, 'opMarker': 'iconColor',
               'doneValue': self.ids.label(tk, *v['done']), 'defaultView': v.get('first') or 'simple', 'clickToRecords': True}
        if finished:
            out.update({'orderDoneStates': finished, 'orderStates': {'completed': finished, 'ordered': sent}})
        if v.get('kind'):
            out.update({'typeFieldId': self.f(tk, v['kind']), 'assemblyValue': self.ids.label(tk, v['kind'], v['assembly'])})
        for key, name in (('photo', 'thumbFieldId'), ('project', 'projectFieldId')):
            if v.get(key):
                out[name] = self.f(tk, v[key])
        return out

    def as_cards(self, tk, v):
        more = [{'fieldId': self.f(tk, c)} for c in v.get('more') or []]
        out = {'slot1FieldId': self.f(tk, v['main']), 'slot2Fields': more, 'cardSize': v.get('size') or 'M'}
        if v['as'] == 'gallery':            # a gallery reads "lines", the others the two slots
            out['lines'] = [{'size': 'main', 'visibility': 'always', 'fields': [{'fieldId': out['slot1FieldId']}]}] + [
                {'size': 'sub', 'visibility': 'always', 'fields': [c]} for c in more]
        if v.get('photo'):
            out['photoFieldId'] = self.f(tk, v['photo'])
        if v.get('fit'):
            if v['as'] != 'gallery' or v['fit'] not in ('contain', 'cover'):
                raise TemplateProblem(['"fit" is for a gallery: "contain" or "cover"'])
            out['photoFit'] = v['fit']
        if v['as'] == 'kanban':
            hidden = [str(self.ids.options.get((tk, v['stack'], o)) or '') for o in v.get('hide') or []]
            out.update({'stackFieldId': self.f(tk, v['stack']), 'hiddenColumns': hidden, 'showUncategorized': False,
                        'autoHeight': False, 'allowDrag': True})
        if v['as'] == 'list':               # a list grows with its rows; two hundred of them bury the page
            out.update({'autoHeight': False, 'heightCap': v.get('height') or 560})
        if v.get('actions'):
            left, right = (list(v['actions']) + [None])[:2]
            out['cardActions'] = {'buttons': 'always', 'left': self.action(tk, left), 'right': self.action(tk, right)}
        if v.get('buttons'):
            out['buttons'] = [tl.button(self.ids, tk, b, self.new('b')) for b in v['buttons']]
        return out

    def as_time(self, tk, v):
        kind, start, label = v['as'], self.f(tk, v['start']), self.f(tk, v['shows'])
        end = self.f(tk, v.get('end') or v['start'])
        out = self.color(tk, v.get('color'))
        if kind == 'calendar':
            return {**out, 'dateFieldId': start, 'dateFieldLabel': self.name(tk, v['start']), 'endFieldId': end,
                    'titleFieldId': label, 'titleFieldLabel': self.name(tk, v['shows']), 'eventSize': 'M', 'size': 'auto',
                    **({} if v.get('weekend') == 'show' else {'defaultWeekendMode': v.get('weekend') or 'collapse'}), **({'defaultScale': v['scale']} if v.get('scale') else {}),
                    # T2608: "hours": [8, 18] draws day, 3 days and week with hours at the side
                    **({'dayLayout': 'hours', 'dayStart': v['hours'][0], 'dayEnd': v['hours'][1]} if v.get('hours') else {}),
                    # "add": true = a record can be added from the calendar (by its form when the table has one)
                    **(({'allowAddRow': False, 'allowCreateRecord': True, 'addFormId': tl.item_id('form', None)} if tk in self.forms
                        else {'allowAddRow': True, 'allowCreateRecord': False}) if v.get('add') else {})}
        out.update({'startFieldId': start, 'endFieldId': end, 'labelFieldId': label, 'allowDragEdit': bool(v.get('edit')),
                    'allowOpenRecord': True})
        if kind == 'timeline':
            out.update({'zoom': v.get('scale') or 'month', 'rowHeight': 'M'})
            if v.get('resource'):
                out['groupFieldId'] = self.f(tk, v['resource'])
            return out
        hours = v.get('hours') or [8, 18]
        if v.get('load'):
            out.update({'hoursFieldId': self.f(tk, v['load'][0]), 'hoursUnit': 'hours', 'capacityHours': v['load'][1]})
        out.update({'resourceFieldId': self.f(tk, v['resource']), 'scale': v.get('scale') or 'week',
                    'dayStart': hours[0], 'dayEnd': hours[1], 'showUnassigned': bool(v.get('unassigned')), 'phoneDay': v.get('phone') or 'board'})
        if v.get('rows_where'):
            to = self.spec(tk, v['resource']).get('to')
            if not to:
                raise TemplateProblem([f'"rows_where" needs a link field, "{v["resource"]}" of "{tk}" is none'])
            out['resourceFilter'] = self.where(to, v['rows_where'])
        return out

    def view(self, tk, v, title):
        kind = v['as']
        make = {'table': self.as_table, 'prodtree': self.as_prodtree, **dict.fromkeys(_LINES[1:], self.as_cards), **dict.fromkeys(_TIMES, self.as_time)}.get(kind)
        if make is None:
            raise TemplateProblem([f'unknown view "{kind}"'])
        conf = make(tk, v)
        if kind in _LINES:
            conf = {'allowUserSearch': True, 'allowUserSort': True, 'userFilterButton': True, **conf}
        group = [{'fieldId': self.f(tk, v['group']), 'fieldName': self.name(tk, v['group']), 'desc': False}] if v.get('group') else []
        return {'viewId': self.new('v'), 'name': self.words(v.get('name') or title or VIEW), 'type': kind, 'userFilter': {},
                'visibleFields': conf.get('colOrder') or [], 'group': group,
                'sort': [{'id': self.f(tk, s.lstrip('-')), 'desc': s.startswith('-')} for s in v.get('sort') or []],
                'typeConfig': {**self.opens(tk), **conf, **self.tabs(tk, v.get('tabs'), v.get('all'), v.get('opens'))}}

    # ---- widgets --------------------------------------------------------------------
    def head(self, w):
        title = self.words(w.get('title'))
        return {'title': title, 'titleMode': 'visible' if title else 'off', 'headingSize': 'sm'}

    def agg(self, tk, agg):
        fn, fk = (list(agg) + [None])[:2] if agg else ('count', None)
        return fn, self.f(tk, fk) if fk else '', self.name(tk, fk) if fk else ''

    def w_stat(self, w):
        tk = w['table']
        fn, fid, _ = self.agg(tk, w.get('agg'))
        cols = w.get('list') or list_columns(self.tpl).get(tk)
        if not cols:
            raise TemplateProblem([f'a tile counts "{tk}", no page shows it as a table: name the columns in "list"'])
        out = {'tableId': self.table_id(tk), 'field': fid, 'aggregation': 'count_records' if fn == 'count' else fn,
               'filters': self.where(tk, w.get('where')), 'onClick': {'action': 'filtered_list'},
               'listTable': {**self.columns(tk, cols), **self.opens(tk)}, 'colorRules': _GOOD[w.get('good')],
               'title': self.words(w['title']), 'description': self.words(w.get('text')),
               'frameStyle': 'border', 'decimals': w.get('decimals', 0)}
        out.update({k: w[k] for k in ('prefix', 'suffix') if w.get(k)})
        return out

    def w_data(self, w):
        tk, title = w['table'], w.get('title')
        views = [self.view(tk, v, title) for v in w['views']]
        views[0]['typeConfig'].update(self.head(w) if title else {})
        return {'config': {}, '_v': 2,
                'shared': {'databaseId': 'baserow', 'tableId': self.table_id(tk),
                           'developerFilter': self.where(tk, w.get('where')), 'permissions': {}},
                'views': views,
                'viewAccess': {'enabledTypes': sorted({v['type'] for v in views}), 'defaultViewId': views[0]['viewId'],
                               'allowUserSwitch': len(views) > 1}}

    def w_scheduler(self, w):
        tk = w['table']
        return {**self.head(w), 'tableId': self.table_id(tk), **self.as_time(tk, {**w, 'as': 'scheduler'}),
                'filters': self.where(tk, w.get('where')), **self.opens(tk)}

    def w_chart(self, w):
        tk = w['table']
        fn, fid, label = self.agg(tk, w.get('y'))
        x = {'fieldId': self.f(tk, w['x']), 'fieldLabel': self.name(tk, w['x']), 'sort': w.get('sort') or 'x',
             'order': 'desc' if w.get('sort') == 'y' else 'asc', 'includeEmpty': False, 'filter': None}
        if w.get('bucket'):
            x['dateBucket'] = w['bucket']
        by = {'fieldId': self.f(tk, w['by']), 'fieldLabel': self.name(tk, w['by'])} if w.get('by') else None
        return {**self.head(w), 'tableId': self.table_id(tk), 'chartType': w['kind'], 'orientation': w.get('lie') and 'horizontal' or 'vertical',
                'stacking': 'standard' if by else 'none', 'legend': 'bottom' if by or w['kind'] in ('donut', 'pie') else 'none',
                'align': 'left', 'print': True, 'x': x, 'y': {'agg': fn, 'fieldId': fid, 'fieldLabel': label, 'label': label},
                'y2': None, 'group': by, 'filters': self.where(tk, w.get('where'))}

    def w_pivot(self, w):
        tk, metrics = w['table'], []
        for i, m in enumerate(w['metrics']):
            fn, fid, label = self.agg(tk, m.get('agg'))
            metrics.append({'_id': f'm{i}', 'label': self.words(m.get('label')) or label, 'agg': fn,
                            **({'fieldId': fid} if fid else {}),
                            **({'filter': self.where(tk, m['where'])} if m.get('where') else {})})
        rows = {'fieldId': self.f(tk, w['rows']), 'order': 'asc', **({'dateBucket': w['bucket']} if w.get('bucket') else {})}
        return {**self.head(w), 'tableId': self.table_id(tk), 'filters': self.where(tk, w.get('where')),
                'rows': rows, 'metrics': metrics}

    def w_matrix(self, w):
        tk = w['table']
        if self.spec(tk, w['cols']).get('type') != 'single_select':
            raise TemplateProblem(['the columns of a matrix are a single select'])
        return {**self.head(w), 'tableId': self.table_id(tk), 'rowFieldId': self.f(tk, w['rows']),
                'colFieldId': self.f(tk, w['cols']), 'labelFieldId': self.f(tk, w['shows']),
                'allowDragEdit': bool(w.get('edit')), 'showEmpty': bool(w.get('empty')), 'filters': self.where(tk, w.get('where')),
                **self.opens(tk), **self.color(tk, w.get('color'))}

    def w_alerts(self, w):
        return {**self.head(w), 'showQuiet': True, 'refreshSec': 60, 'rules': [
            {'key': f'r{i}', 'label': self.words(r['label']), 'quietLabel': self.words(r['quiet']),
             'tableId': self.table_id(r['table']), 'aggregation': 'count_records', 'op': 'gt', 'threshold': 0,
             'severity': r.get('severity') or 'amber', 'filters': self.where(r['table'], r['where'])}
            for i, r in enumerate(w['rules'])]}

    def w_text(self, w):
        return {**self.head(w), 'description': self.words(w['body'])}

    def w_image(self, w):
        name = self.words('{{file:%s}}' % w['file'].removeprefix('{{file:').removesuffix('}}'))
        mime = {'png': 'image/png', 'webp': 'image/webp'}.get(w['file'].removesuffix('}}').rpartition('.')[2], 'image/jpeg')
        return {'srcMode': 'upload', 'fileName': name, 'mimeType': mime, 'fit': w.get('fit') or 'contain', 'align': 'left',
                'alt': self.words(w.get('alt')), 'titleMode': 'off'}

    def w_timer(self, w):
        tk = w['table']
        out = {**self.head(w), 'tableId': self.table_id(tk), 'startFieldId': self.f(tk, w['start']), 'endFieldId': self.f(tk, w['end']),
               'durationFieldId': self.f(tk, w['hours']), 'durationUnit': 'hours', 'filters': self.where(tk, w.get('where')), **self.opens(tk)}
        if w.get('note'):
            out['noteFieldId'] = self.f(tk, w['note'])
        if w.get('person'):
            out['personFieldId'] = self.f(tk, w['person'])
        if w.get('on'):
            out['linkFieldId'] = self.f(tk, w['on'])
            if w.get('on_where'):
                out['linkFilter'] = self.where(self.spec(tk, w['on'])['to'], w['on_where'])
            if w.get('on_start'):               # T2742: [select field, from, to] of the record one works on
                to, (fk, was, then) = self.spec(tk, w['on'])['to'], w['on_start']
                out['linkStart'] = {'fieldId': self.f(to, fk), 'from': self.ids.label(to, fk, was), 'to': self.ids.label(to, fk, then)}
        return out

    def w_scanner(self, w):
        tk = w['table']
        if self.uidt(tk, w['code']) != 'SingleLineText':
            raise TemplateProblem([f'a scanner reads a text field, "{w["code"]}" of "{tk}" is none (a number loses its leading zeros)'])
        if w.get('on', 'card') not in ('card', 'open'):
            raise TemplateProblem(['"on" of a scanner is "card" or "open"'])
        return {**self.head(w), 'tableId': self.table_id(tk), 'codeFieldId': self.f(tk, w['code']), 'labelFieldId': self.f(tk, w['shows']) if w.get('shows') else '',
                'hitFields': [{'fieldId': self.f(tk, c), 'label': self.name(tk, c)} for c in w.get('hit') or []], 'onHit': w.get('on') or 'card',
                'allowAppend': bool(w.get('add')), 'startOnLoad': False, 'filters': self.where(tk, w.get('where')), **self.opens(tk)}

    def w_form(self, w):
        if w['table'] not in self.forms:
            raise TemplateProblem([f'"{w["table"]}" has no form'])
        return {**self.head(w), 'tableId': self.table_id(w['table']), 'formId': tl.item_id('form', w.get('form'))}

    def widget(self, w):
        make = getattr(self, 'w_' + str(w.get('w')), None)
        if make is None:
            raise TemplateProblem([f'unknown widget "{w.get("w")}"'])
        x, y, wide, high = w['at']
        if x < 0 or y < 0 or high < 1 or wide < 1 or x + wide > 24:
            raise TemplateProblem([f'a widget at {w["at"]} does not fit into 24 columns'])
        body = make(w)
        kind = 'wizard' if w['w'] == 'form' else w['w']
        return {'id': self.new('w'), 'type': kind, 'x': x, 'y': y, 'w': wide, 'h': high,
                **(body if kind == 'data' else {'config': body})}

    def section(self, s):
        placed = [w['at'] for w in s['widgets']]
        for i, a in enumerate(placed):
            for b in placed[:i]:
                if a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]:
                    raise TemplateProblem([f'the widgets at {b} and {a} lie on each other'])
        return {'id': self.new('sec'),
                'header': {'visible': bool(s.get('title')), 'title': self.words(s.get('title')),
                           'description': self.words(s.get('text')), 'titleIcon': s.get('icon') or None,
                           'headingSize': 'sm', 'frameStyle': 'none', 'bgColor': 'none', 'buttons': [],
                           'defaultCollapsed': bool(s.get('closed')), 'print': True},
                'body': {'kind': 'composer', 'layout': [self.widget(w) for w in s['widgets']]}}


ALL = {'en': 'All', 'pl': 'Wszystkie', 'de': 'Alle', 'es': 'Todos', 'it': 'Tutti'}
VIEW = {'en': 'View', 'pl': 'Widok', 'de': 'Ansicht', 'es': 'Vista', 'it': 'Vista'}


def personal_names(tpl, lang='en'):
    """The names of the pages, or of the tabs on a page, that show only the entries of whoever is
    signed in ("me" in their conditions). For an install into a workspace that has its own list
    of people: "me" finds nobody there, and they show everybody's."""
    found = []

    def look(node, name):
        if isinstance(node, dict):
            for k, v in node.items():
                if k == 'tabs' and isinstance(v, list):
                    for tab in v:
                        look(tab.get('where'), tab.get('label'))
                else:
                    look(v, name)
        elif isinstance(node, list):
            if len(node) == 2 and node[1] == 'me' and tr(name, lang) not in found:
                found.append(tr(name, lang))
            for x in node:
                look(x, name)

    for p in tpl.get('pages') or []:
        shared = load_template(p['template']) if p.get('template') else None
        look([['', 'me']] if '{{currentUser}}' in json.dumps(shared) else p.get('sections'), p.get('label'))
    return found


def list_columns(tpl):
    """{table: the columns of the first table view a page has of it}: what a tile opens."""
    out = {}
    for p in tpl.get('pages') or []:
        for s in p.get('sections') or []:
            for w in s.get('widgets') or []:
                for v in w.get('views') or []:
                    if v.get('as') == 'table':
                        out.setdefault(w['table'], v['cols'])
    return out


def build(tpl, page, ids, tag):
    p = Page(tpl, ids, tag)
    cfg = {'_v': 3, 'views': [{'id': p.new('view'), 'label': p.words(page['label']),
                               'sections': [p.section(s) for s in page['sections']]}]}
    ids.check()
    return cfg
