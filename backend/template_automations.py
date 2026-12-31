# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/template_automations.py -- T2593 C3: the automations an app template brings.
#
# "automations": [{"name": T, "on": TRIGGER, "if": [COND, ...], "steps": [STEP, ...]}]
#   TRIGGER  {"table", "event": "created" | "updated" | "deleted"}
#            {"table", "fields": [...]}              one of these fields changes
#            {"every": "HOUR" | "DAY", "hour", "minute"}
#   COND     ["status", "is" | "not", option]  ["price", "more" | "less", number]
#            ["invoices", "empty" | "filled"]        of the row that started it, all must hold
#   STEP     {"create": table, "set": {field: V}}    a new row
#            {"update": "row", "set": {...}}         the row that started it
#            {"update": "row.field", "set": {...}}   the first record that link of it names; it must be "filled" (T2742)
#            {"each": table, "where": [[f, "is", option] | [f, "before", "today"]], "set": {...}}
#            "is" also reads a formula that answers with the name of an option (T2626)
#   V        an option id for a select, a text or number, "@today", "@today+14", "@now",
#            "@row" (a link to the starting row), "@row.field"
#            "@row.start:month+3-01"  a day (01 to 28) of the month 3 months after that date (T2624)
#
# ONE ROW PER RUN. The steps read the FIRST row of what started the run. Rows entered one by one
# each start a run of their own; rows made in one batch (paste, import) start one run together, and
# only the first of them is handled. The manual says so (designer/templates.md).
#
# SWITCHED OFF. An automation is created and never published, so Baserow does not run it. The
# owner reads it in Workspace > Automations and switches it on there.
# NOTHING IS SENT (the maintainer, 2026-12-25). The notation has row steps only: no mail, no web request,
# no AI step. A new kind of step has to keep that.
#
# PURE except install() and undo() (of an install that failed), which go through `ops` (app_template_ops.BaserowOps).
import re
import uuid

from .page_templates import LANGS
from .template_fields import tr

EVENTS = {'created': 'local_baserow_rows_created', 'updated': 'local_baserow_rows_updated',
          'deleted': 'local_baserow_rows_deleted'}
_KEYS = {'name', 'on', 'if', 'steps'}
_TESTS = {'is': 3, 'not': 3, 'more': 3, 'less': 3, 'empty': 2, 'filled': 2}
_DAYS = re.compile(r'@today(?:\+(\d{1,3}))?\Z')
_MONTH = re.compile(r'@row\.([a-z][a-z0-9_]*):month\+(\d{1,2})-(0[1-9]|1\d|2[0-8])\Z')
_LISTS = ('link_row', 'multiple_select')
_READ_ONLY = ('autonumber', 'formula', 'lookup', 'count')
_EACH_LIMIT = 1000        # the most the editor offers. The server may give less (Baserow's default is 200): the run then
#                           says "rows left out" (automation_history.py) and the next run takes the rest (T2623)


def formula(text):
    return {'formula': text, 'version': '0.1', 'mode': 'simple'}


def _q(text):
    """A text in an automation formula. A doubled apostrophe is refused when the step is saved
    (422, measured 2026-12-25, T2621); the backslash is what this parser reads. Another
    backslash is an ordinary character and is not doubled (T2622; same as quoteText in formula.js)."""
    text = str(text)
    if "\\'" in text and '"' not in text:
        return '"' + text + '"'
    return "'" + text.replace("'", "\\'") + "'"


def month_days(n):
    """Days from the 1st of a month to about the middle of the month `n` months later."""
    return 14 + n * 304 // 10


class Builder:
    """The steps of one automation as Baserow writes them. `ids` is template_layouts.Ids.
    `trigger` is where the starting row is read from: "12.0" (a trigger hands over a list of
    rows, T2489) or "13" (the step that read the whole row)."""

    def __init__(self, spec, ids, tz=None):
        self.spec, self.ids, self.tz = spec, ids, tz
        self.on = spec['on']
        self.table = self.on.get('table')

    def _spec(self, tk, fk):
        return (self.ids.index.get(tk) or {}).get(fk) or {}

    def _table(self, tk):
        if tk not in self.ids.tables:
            self.ids.missing.add(f'"{tk}" is not a table')
            return 0
        return int(self.ids.tables[tk])

    def _fid(self, tk, fk):
        return int(self.ids.field(tk, fk)[6:].replace('None', '0'))

    def _row(self, trigger, fk, as_text=False):
        end, kind = '', self._spec(self.table, fk).get('type')
        if kind == 'single_select':
            end = '.value'
        elif kind in _LISTS and (as_text or kind == 'multiple_select'):
            end = '.*.value'
        return f"get('previous_node.{trigger}.{self.ids.field(self.table, fk)}{end}')"

    def trigger(self):
        """(node type, service)"""
        on = self.on
        if on.get('every'):
            return 'periodic', {'interval': on['every'], 'hour': int(on.get('hour') or 0), 'minute': int(on.get('minute') or 0),
                                **({'timezone': self.tz} if self.tz else {})}
        table = {'table_id': self._table(self.table)}
        if on.get('fields'):
            return 'local_baserow_fields_updated', {**table, 'field_ids': [self._fid(self.table, f) for f in on['fields']]}
        return EVENTS[on['event']], table

    def condition(self, trigger):
        parts = []
        for c in self.spec.get('if') or []:
            fk, test = c[0], c[1]
            if test in ('empty', 'filled'):
                parts.append(f"{'equal' if test == 'empty' else 'not_equal'}(concat({self._row(trigger, fk, True)}, ''), '')")
            elif test in ('more', 'less'):
                # an empty number ends a run with an error, and so does a computed one, which
                # Baserow hands over as text (T2606); add(x, 0) makes a number of it
                n = self._row(trigger, fk)
                parts.append(f"{'greater_than' if test == 'more' else 'less_than'}(add(if(is_empty({n}), 0, {n}), 0), {c[2]})")
            else:
                name = 'equal' if test == 'is' else 'not_equal'
                parts.append(f'{name}({self._row(trigger, fk)}, {_q(self.ids.label(self.table, fk, c[2]))})')
        out = parts[0] if parts else ''
        for p in parts[1:]:
            out = f'and({out}, {p})'
        return out

    def _value(self, trigger, tk, fk, v):
        days = _DAYS.match(v) if isinstance(v, str) else None
        if days:
            # not today(): Baserow cannot add a length of time to a bare date (a real run, 2026-12-25)
            return f"add(now(), to_duration('{days.group(1)}d'))" if days.group(1) else 'today()'
        month = _MONTH.match(v) if isinstance(v, str) else None
        if month:
            # Baserow adds days, not months: from the 1st it goes into the MIDDLE of the wanted month,
            # and only year and month of that are kept. So no month is skipped, whatever its length.
            first = f"datetime_format(to_datetime(concat({self._row(trigger, month.group(1))}, '')), 'YYYY-MM')"
            n = int(month.group(2))
            if n:
                first = f"datetime_format(add(to_datetime(concat({first}, '-01')), to_duration('{month_days(n)}d')), 'YYYY-MM')"
            return f"concat({first}, '-{month.group(3)}')"
        if v == '@now':
            return 'now()'
        if v == '@row':
            return f"get('previous_node.{trigger}.id')"
        if isinstance(v, str) and v.startswith('@row.'):
            return self._row(trigger, v[5:])
        if self._spec(tk, fk).get('type') == 'single_select':
            return _q(self.ids.label(tk, fk, v))
        return _q(self.ids.fill(v))

    def updated(self, step):
        """The table an "update" writes: its own, or the one its link leads to."""
        via = str(step.get('update') or '')[4:]
        return self._spec(self.table, via).get('to') if via else self.table

    def mappings(self, trigger, tk, values):
        return [{'field_id': self._fid(tk, fk), 'enabled': True, 'value': formula(self._value(trigger, tk, fk, v))}
                for fk, v in values.items()]

    def where(self, step):
        out = []
        for fk, test, v in step.get('where') or []:
            fid = self._fid(step['each'], fk)
            if test == 'before':
                out.append({'field': fid, 'type': 'date_is_before', 'value': _q(f'{self.tz or "UTC"}??today'), 'value_is_formula': False})
            elif self._spec(step['each'], fk).get('type') == 'formula':
                # a formula is text to Baserow: a select filter on it is no filter at all, and
                # the step then writes every row the other conditions leave (T2626)
                out.append({'field': fid, 'type': 'equal', 'value': _q(self.ids.label(step['each'], fk, v)), 'value_is_formula': False})
            else:
                oid = self.ids.options.get((step['each'], fk, v)) or self.ids.label(step['each'], fk, v)
                out.append({'field': fid, 'type': 'single_select_equal', 'value': _q(oid), 'value_is_formula': False})
        return out


# ------------------------------------------------------------------- the template file --

def _trigger_problems(on, index):
    if not isinstance(on, dict):
        return ['"on" is missing']
    if on.get('every'):
        return [] if on['every'] in ('HOUR', 'DAY') else [f'"{on["every"]}" is not HOUR or DAY']
    cols = index.get(on.get('table'))
    if cols is None:
        return [f'"{on.get("table")}" is not a table']
    if on.get('fields'):
        return [f'"{f}" is not a field of "{on["table"]}"' for f in on['fields'] if f not in cols]
    return [] if on.get('event') in EVENTS else [f'"{on.get("event")}" is not an event']


def _set_problems(tk, values, index, has_row):
    cols = index.get(tk)
    if cols is None:
        return [f'"{tk}" is not a table']
    if not isinstance(values, dict) or not values:
        return ['a step needs "set"']
    out = []
    for fk, v in values.items():
        if fk not in cols:
            out.append(f'"{fk}" is not a field of "{tk}"')
        elif cols[fk].get('type') in _READ_ONLY:
            out.append(f'"{tk}.{fk}" is computed')
        if isinstance(v, str) and v.startswith('@row') and not has_row:
            out.append(f'{v}: a schedule has no starting row')
        elif isinstance(v, str) and v.startswith('@') and not (_DAYS.match(v) or v in ('@now', '@row') or v.startswith('@row.')):
            out.append(f'"{v}" is not a known value')
    return out


def _step_problems(step, on, index):
    kinds = [k for k in ('create', 'update', 'each') if isinstance(step, dict) and step.get(k)]
    if len(kinds) != 1 or set(step) - {kinds[0], 'set', 'where'}:
        return ['a step is "create", "update" or "each", with "set"']
    has_row = bool(on.get('table')) and on.get('event') != 'deleted'
    if kinds[0] == 'update':
        base, _, via = str(step['update']).partition('.')
        if base != 'row' or not has_row:
            return ['"update" needs "row" and a trigger with a row']
        link = index[on['table']].get(via) or {}
        if via and link.get('type') != 'link_row':
            return [f'"{via}" is not a link of "{on["table"]}"']
        return _set_problems(link['to'] if via else on['table'], step.get('set'), index, True)
    tk = step[kinds[0]]
    out = _set_problems(tk, step.get('set'), index, has_row)
    if kinds[0] == 'each' and not step.get('where'):
        out.append('"each" needs "where": it would write every row of the table')
    for w in step.get('where') or []:
        if len(w) != 3 or w[1] not in ('is', 'before') or (w[1] == 'before' and w[2] != 'today'):
            out.append(f'{w} is not a condition')
        elif w[0] not in (index.get(tk) or {}):
            out.append(f'"{w[0]}" is not a field of "{tk}"')
        elif w[1] == 'is' and index[tk][w[0]].get('type') not in ('single_select', 'formula'):
            out.append(f'"{tk}.{w[0]}": "is" reads a select, or a formula with options')
    return out


def _loops(spec, index):
    """An automation that starts itself: it writes a table whose changes start it."""
    on = spec['on']
    for s in spec['steps']:
        via = str(s.get('update') or '')[4:]
        if via and [via, 'filled'] not in (spec.get('if') or []):      # an empty link would end the run with an error
            return [f'"{s["update"]}" needs the condition ["{via}", "filled"]']
        # a link can lead back to the table that starts it
        changed = index[on['table']][via]['to'] if via else on['table'] if s.get('update') else s.get('each')
        same = bool(changed) and changed == on.get('table')
        if on.get('event') == 'updated' and same:
            return ['it changes the rows it waits for: name the "fields" that start it']
        if on.get('event') == 'created' and s.get('create') == on['table']:
            return ['it would start itself for ever']
        if on.get('fields') and same and set(on['fields']) & set(s['set']):
            return ['it writes a field that starts it']
    return []


def problems(tpl, index, is_text):
    autos = tpl.get('automations')
    if autos is None:
        return []
    if not isinstance(autos, list) or not all(isinstance(a, dict) for a in autos):
        return ['automations must be a list of objects']
    out = []
    for n, a in enumerate(autos):
        mine = [f'unknown {sorted(set(a) - _KEYS)}'] if set(a) - _KEYS else []
        name = a.get('name')
        if not is_text(name) or (isinstance(name, dict) and set(LANGS) - set(name)):
            mine.append('"name" is missing in a language')
        mine += _trigger_problems(a.get('on'), index)
        if not mine:
            cols = index.get(a['on'].get('table')) or {}
            for c in a.get('if') or []:
                if len(c) < 2 or _TESTS.get(c[1]) != len(c) or c[0] not in cols:
                    mine.append(f'{c} is not a condition of the starting row')
            for s in a.get('steps') or []:
                mine += _step_problems(s, a['on'], index)
            mine += [] if a.get('steps') else ['it does nothing']
            mine += _loops(a, index) if not mine else []
        out += [f'automation {n + 1}: {p}' for p in mine]
    return out


def check(tpl, ids):
    """Builds every automation on made-up ids; what is missing lands in ids.missing."""
    for a in tpl.get('automations') or []:
        b = Builder(a, ids)
        b.trigger()
        b.condition(1)
        for s in a['steps']:
            b.mappings(1, s.get('create') or s.get('each') or b.updated(s), s['set'])
            b.where(s)


def names(tpl, lang):
    return [tr(a.get('name'), lang) for a in tpl.get('automations') or []]


# ------------------------------------------------------------------- install and undo --

def install(tpl, tenant_id, ops, ids, journal, checkpoint, tz=None):
    """Creates them, switched off. The id is in the journal before the first step is added."""
    for a in tpl.get('automations') or []:
        b = Builder(a, ids, tz)
        wf = ops.create_automation(tenant_id, tr(a['name'], ids.lang))
        journal['automations'].append(wf)
        checkpoint()
        kind, service = b.trigger()
        start = ops.add_step(tenant_id, wf, kind, service)
        at, output, row = start, None, f'{start}.0'
        if b.on.get('fields'):
            # "one of these fields changes" hands over ONLY those fields (a real run, 2026-12-25)
            at = ops.add_step(tenant_id, wf, 'local_baserow_get_row', {
                'table_id': b._table(b.table), 'row_id': formula(f"get('previous_node.{start}.0.id')")}, start)
            row = str(at)
        cond = b.condition(row)
        if cond:
            output = str(uuid.uuid4())      # a branch without a key of ours is an error 500 in Baserow
            at = ops.add_step(tenant_id, wf, 'router', {'default_edge_label': '', 'edges': [
                {'uid': output, 'label': tr(a['name'], ids.lang)[:60], 'condition': formula(cond)}]}, at)
        for s in a['steps']:
            at = _step(b, ops, tenant_id, wf, s, row, at, output)
            output = None
        ids.check()


def _step(b, ops, tenant_id, wf, s, row, at, output):
    if s.get('each'):
        tk = s['each']
        rows = ops.add_step(tenant_id, wf, 'local_baserow_list_rows', {
            'table_id': b._table(tk), 'filter_type': 'AND', 'filters': b.where(s), 'default_result_count': _EACH_LIMIT}, at, output=output)
        loop = ops.add_step(tenant_id, wf, 'iterator', {'source': f"get('previous_node.{rows}')"}, rows)
        ops.add_step(tenant_id, wf, 'local_baserow_update_row', {
            'table_id': b._table(tk), 'row_id': formula(f"get('current_iteration.{loop}.item.id')"),
            'field_mappings': b.mappings(row, tk, s['set'])}, loop, position='child')
        return loop
    tk = s.get('create') or b.updated(s)
    service = {'table_id': b._table(tk), 'field_mappings': b.mappings(row, tk, s['set'])}
    if s.get('update'):
        via = s['update'][4:]
        service['row_id'] = formula(f"get('previous_node.{row}.{b.ids.field(b.table, via)}.0.id')" if via else f"get('previous_node.{row}.id')")
    return ops.add_step(tenant_id, wf, f'local_baserow_{"create" if s.get("create") else "update"}_row', service, at, output=output)


def undo(tenant_id, journal, ops):
    """[what could not be removed], when an install is rolled back."""
    left = []
    for wf in journal.get('automations') or []:
        try:
            ops.delete_automation(tenant_id, wf)
        except Exception as e:      # noqa: BLE001 -- reported as a leftover
            left.append(f'automation {wf} ({type(e).__name__})')
    return left
