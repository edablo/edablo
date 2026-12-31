# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/template_compute.py -- T2593 E1: the COMPUTED fields of an app template.
#
# A template names its fields by KEY, Baserow formulas name them by the TITLE the
# tenant sees (which depends on the language). So a template formula is written
# with references and compiled to a Baserow formula at apply:
#
#   {price}              a field of this table (a single select reads as its label)
#   {visits.value}       every `value` of the rows linked through `visits`
#   {status:done}        the label of option `done` of the select field `status`
#   {:low}               the label of option `low` of THIS formula ("options")
#
#   if({status} = {status:done}, {price}, 0)
#   -> if(totext(field('Status')) = 'Done', field('Price'), 0)
#
# The same references are evaluated here on the sample rows, for the preview and
# for the check "the installed app counts what the story counts". Parsing and
# arithmetic are formula_eval's (one evaluator in the panel, not two); this
# module adds what that one has no data for: lookups through links, and a given
# day as today().
#
# PURE: no database, no disk.

import datetime as _dt
import re

from . import formula_eval as fe

COMPUTED = ('autonumber', 'formula', 'lookup', 'count')
RESULTS = ('number', 'text', 'date', 'boolean')

# Functions a template formula may use: (min, max) arguments, as Baserow takes
# them -- its and()/or()/greatest()/least() take exactly two.
FUNCS = {
    'if': (3, 3), 'and': (2, 2), 'or': (2, 2), 'not': (1, 1), 'isblank': (1, 1),
    'sum': (1, 1), 'count': (1, 1), 'max': (1, 1), 'min': (1, 1),
    'greatest': (2, 2), 'least': (2, 2), 'round': (2, 2), 'abs': (1, 1),
    'date_diff': (3, 3), 'today': (0, 0), 'todate': (2, 2), 'concat': (1, None),
    'totext': (1, 1), 'lower': (1, 1), 'datetime_format': (2, 2),
}
_REF = re.compile(r'\{(?:([a-z][a-z0-9_]*)(?:([.:])([a-z][a-z0-9_]*))?|:([a-z][a-z0-9_]*))\}')
# A quoted text in a formula is a unit, a date format or a calendar date. Words are
# options, so that they exist in every language.
_CODE_TEXT = re.compile(r"[YMDHhmisdw:/. 0-9-]*\Z")
_EMPTY_DATE = ('null',)


def _quote(text):
    return "'" + str(text).replace('\\', '\\\\').replace("'", "\\'") + "'"


def refs(formula):
    """[(kind, a, b)]: ('field', key, None) | ('lookup', link, key) | ('option', field or None, id)."""
    out = []
    for own, sep, second, mine in _REF.findall(formula or ''):
        if mine:
            out.append(('option', None, mine))
        elif sep == ':':
            out.append(('option', own, second))
        elif sep == '.':
            out.append(('lookup', own, second))
        else:
            out.append(('field', own, None))
    return out


def _option(spec, oid):
    return next((o for o in (spec or {}).get('options') or [] if o.get('id') == oid), None)


def result_of(spec, index):
    """What a field holds, for the reader of its value: number, text, date, boolean, select, link."""
    kind = spec.get('type')
    if kind == 'formula':
        return spec.get('result')
    if kind in ('number', 'count', 'autonumber'):
        return 'number'
    if kind == 'lookup':
        link = (index.get(spec.get('_table')) or {}).get(spec.get('through')) or {}
        target = (index.get(link.get('to')) or {}).get(spec.get('target'))
        return result_of(target, index) if target else None
    return {'date': 'date', 'boolean': 'boolean', 'single_select': 'select',
            'multiple_select': 'multiselect', 'link_row': 'link', 'file': 'file'}.get(kind, 'text')


# --------------------------------------------------------------- validation --

def _walk(node):
    yield node
    for child in node[1:]:
        if isinstance(child, tuple):
            yield from _walk(child)
        elif isinstance(child, list):
            for c in child:
                yield from _walk(c)


def _behind(spec, index):
    """The field a lookup shows, or None."""
    link = (index.get(spec.get('_table')) or {}).get(spec.get('through')) or {}
    return (index.get(link.get('to')) or {}).get(spec.get('target'))


def check_field(tk, spec, index):
    """Problems of one computed field against the template's own tables; [] = fine."""
    kind, cols = spec.get('type'), index.get(tk) or {}
    if kind in ('lookup', 'count'):
        link = cols.get(spec.get('through'))
        if not link or link.get('type') != 'link_row':
            return [f'"through" must name a link field of this table, not "{spec.get("through")}"']
        if kind == 'lookup':
            target = (index.get(link.get('to')) or {}).get(spec.get('target'))
            if not target:
                return [f'"{spec.get("target")}" is not a field of "{link.get("to")}"']
            if target.get('type') in ('link_row', 'file'):
                return ['a lookup of a link or a file is not supported: link the row directly']
            if target.get('type') == 'lookup':      # T2738: one step further, the database makes one flat list
                far = _behind(target, index)
                if not far or far.get('type') in ('link_row', 'lookup', 'file'):
                    return ['a lookup of a lookup must end at a plain field']
        return []
    if kind != 'formula':
        return []
    problems = []
    text = spec.get('formula')
    if not isinstance(text, str) or not text.strip():
        return ['a formula field needs "formula"']
    if spec.get('result') not in RESULTS:
        problems.append(f'"result" is one of {", ".join(RESULTS)}')
    if spec.get('options') and spec.get('result') != 'text':
        problems.append('only a formula with a text result can have options')
    for what, a, b in refs(text):
        if what == 'option':
            owner = cols.get(a) if a else spec
            if not _option(owner, b):
                problems.append(f'"{b}" is not an option of {a or "this formula"}')
        elif a not in cols:
            problems.append(f'"{a}" is not a field of this table')
        elif what == 'field' and cols[a].get('type') in ('lookup', 'multiple_select', 'file'):
            problems.append(f'"{a}" cannot be used in a formula: name the linked field as {{link.field}}')
        elif what == 'lookup':
            target = (index.get(cols[a].get('to')) or {}).get(b) if cols[a].get('type') == 'link_row' else None
            if not target:
                problems.append(f'"{a}.{b}" does not lead to a field')
            elif result_of(target, index) not in ('number', 'date', 'text', 'boolean') or target.get('type') == 'lookup':
                problems.append(f'"{a}.{b}": only numbers, dates, texts and checkboxes can be read through a link')
    bare = _REF.sub('0', text)
    if '{' in bare or '}' in bare:
        problems.append('a reference is {field}, {link.field}, {field:option} or {:option}')
        return problems
    try:
        ast = fe._Parser(fe._tokenize(bare)).parse()
    except fe.FormulaError as e:
        return problems + [f'the formula cannot be read: {e}']
    for node in _walk(ast):
        if node[0] == 'call':
            limits = FUNCS.get(node[1])
            if limits is None:
                problems.append(f'{node[1]}() is not a function a template may use')
            elif len(node[2]) < limits[0] or (limits[1] is not None and len(node[2]) > limits[1]):
                problems.append(f'{node[1]}() has {len(node[2])} arguments')
        elif node[0] == 'str' and not _CODE_TEXT.match(node[1]):
            problems.append(f'the text "{node[1]}" must be an option, so that every language has it')
        elif node[0] == 'cmp' and node[1] == '<>':
            problems.append('write != instead of <>')
    return problems


def _needs(tk, spec, index):
    """The fields [(table, field)] this one is computed from."""
    cols = index.get(tk) or {}
    if spec['type'] == 'lookup':
        return [((cols.get(spec['through']) or {}).get('to'), spec['target'])]
    if spec['type'] != 'formula':
        return []
    out = []
    for what, a, b in refs(spec['formula']):
        if what == 'field':
            out.append((tk, a))
        elif what == 'lookup':
            out.append(((cols.get(a) or {}).get('to'), b))
    return out


def order(index):
    """(computed fields in the order they can be created, fields caught in a circle)."""
    todo = {(tk, fk): s for tk, cols in index.items() for fk, s in cols.items()
            if s.get('type') in COMPUTED}
    out = []
    while todo:
        ready = [k for k, s in todo.items() if not any(n in todo for n in _needs(k[0], s, index))]
        if not ready:
            return out, sorted(todo)
        for k in ready:
            out.append(k)
            del todo[k]
    return out, []


# ------------------------------------------------------------------ compile --

def compile_formula(tk, spec, index, name_of, label_of):
    """The Baserow formula. `name_of(table, field)` and `label_of(option)` give the
    words of the tenant's language."""
    cols = index[tk]

    def one(m):
        own, sep, second, mine = m.groups()
        if mine or sep == ':':
            return _quote(label_of(_option(cols[own] if own else spec, mine or second)))
        if sep == '.':
            return f"lookup({_quote(name_of(tk, own))}, {_quote(name_of(cols[own]['to'], second))})"
        ref = f"field({_quote(name_of(tk, own))})"
        return f'totext({ref})' if cols[own].get('type') == 'single_select' else ref
    return _REF.sub(one, spec['formula'])


# ----------------------------------------------------------------- evaluate --

def _as_date(v):
    return fe._to_date(v) if v not in (None, '') else None


def _native(spec, value, index, label_of):
    """One stored sample value as the evaluator reads it."""
    kind = result_of(spec, index)
    if kind == 'date':
        return _as_date(value)
    if kind == 'number':
        return None if value is None else float(value)
    if kind == 'select':
        o = _option(spec, value)
        return label_of(o) if o else None
    return bool(value) if kind == 'boolean' else value


def _reduce(node, row, linked, today):
    """The parsed formula with every part formula_eval has no data for already
    replaced by its value (a literal node carries any value)."""
    if node[0] == 'call':
        name = node[1]
        if name == 'lookup':
            return ('str', linked(node[2][0][1], node[2][1][1]))
        if name == 'today':
            return ('str', _dt.datetime(today.year, today.month, today.day))
        if name == 'todate':
            text = node[2][0]
            return _EMPTY_DATE if text == ('str', '') else node
        args = [_reduce(a, row, linked, today) for a in node[2]]
        if name in ('max', 'min'):
            got = fe._eval(args[0], row)
            vals = [v for v in (got if isinstance(got, list) else [got]) if v is not None]
            return ('str', (max if name == 'max' else min)(vals) if vals else None)
        if name == 'date_diff' and any(fe._eval(a, row) is None for a in args):
            return ('null',)
        return ('call', name, args)
    out = tuple(_reduce(c, row, linked, today) if isinstance(c, tuple) else c for c in node)
    if out[0] == 'cmp' and out[1] not in ('=', '!='):
        # an empty value is neither before nor after anything, as in the database
        if any(fe._eval(side, row) is None for side in out[2:]):
            return ('bool', False)
    return out


def places(spec):
    """Decimal places of a number: money has two unless the template says otherwise."""
    return int(spec.get('decimals', 2 if spec.get('money') else 0) or 0)


def _shown(spec, value):
    """A result in the shape a sample row carries it."""
    result = spec.get('result')
    if result == 'number':
        if value is None:
            return None
        digits = places(spec)
        n = fe.round_half_up(fe._to_num(value), digits) + 0.0
        return n if digits else int(n)
    if result == 'date':
        d = _as_date(value)
        if d is None:
            return None
        return d.isoformat() if spec.get('time') else d.date().isoformat()
    if result == 'boolean':
        return fe._to_bool(value)
    return fe._to_text(value)


def evaluate(index, rows, today, label_of):
    """Computed values and reverse links for the sample rows.

    `rows` = {table: [{field: stored value}]} (a link is a list of row indexes, a
    select an option id). Returns the same shape holding ONLY what is computed:
    a reverse link is a list of indexes, a lookup a list of (index, value)."""
    out = {tk: [{} for _ in rows.get(tk) or []] for tk in index}
    for tk, cols in index.items():
        for fk, spec in cols.items():
            if spec.get('reverse_of'):
                for r in out[tk]:
                    r[fk] = []
                for i, src in enumerate(rows.get(spec['to']) or []):
                    for j in src.get(spec['reverse_of']) or []:
                        out[tk][j][fk].append(i)

    def raw(tk, i, fk):
        return out[tk][i][fk] if fk in out[tk][i] else (rows[tk][i] or {}).get(fk)

    def native(tk, i, fk):
        return _native(index[tk][fk], raw(tk, i, fk), index, label_of)

    for tk, fk in order(index)[0]:
        spec = index[tk][fk]
        ast = None
        if spec['type'] == 'formula':
            # compiled with KEYS as names, so the row below is keyed by them
            ast = fe._Parser(fe._tokenize(
                compile_formula(tk, spec, index, lambda _t, f: f, label_of))).parse()
        for i, cell in enumerate(out[tk]):
            if spec['type'] == 'autonumber':
                cell[fk] = i + 1
                continue
            if spec['type'] in ('count', 'lookup'):
                ids = raw(tk, i, spec['through']) or []
                to = index[tk][spec['through']]['to']
                if spec['type'] == 'count':
                    cell[fk] = len(ids)
                elif index[to][spec['target']].get('type') == 'lookup':
                    cell[fk] = [pair for j in ids for pair in raw(to, j, spec['target'])]
                else:
                    cell[fk] = [(j, raw(to, j, spec['target'])) for j in ids]
                continue

            def linked(link, target, i=i):
                to = index[tk][link]['to']
                return [native(to, j, target) for j in raw(tk, i, link) or []]
            row = {a: native(tk, i, a) for what, a, _b in refs(spec['formula']) if what == 'field'}
            cell[fk] = _shown(spec, fe._eval(_reduce(ast, row, linked, today), row))
    return out


# --------------------------------------------------------- for the demo page --

def steps(index, id_of, title_of, label_of):
    """The computed fields in the order to work them out, for a reader that has no formula parser
    (frontend/src/api/previewCompute.js): a formula travels as its parsed tree, with the table ids
    and field titles of the sample data. T2663"""
    def tree(tk, node):
        if isinstance(node, list):
            return [tree(tk, n) for n in node]
        if not isinstance(node, tuple):
            return node
        if node[0] == 'call' and node[1] == 'field':
            fk = node[2][0][1]
            return ['field', title_of(tk, fk), result_of(index[tk][fk], index)]
        if node[0] == 'call' and node[1] == 'lookup':
            link, target = node[2][0][1], node[2][1][1]
            to = index[tk][link]['to']
            return ['linked', title_of(tk, link), id_of(to), title_of(to, target), result_of(index[to][target], index)]
        return [tree(tk, n) for n in node]

    out = []
    for tk, fk in order(index)[0]:
        spec = index[tk][fk]
        step = {'table': id_of(tk), 'title': title_of(tk, fk), 'kind': spec['type']}
        if spec['type'] in ('count', 'lookup'):
            step['through'] = title_of(tk, spec['through'])
        if spec['type'] == 'lookup':
            to = index[tk][spec['through']]['to']
            step.update(to=id_of(to), target=title_of(to, spec['target']))
            if index[to][spec['target']].get('type') == 'lookup':
                step['flat'] = True
        if spec['type'] == 'formula':
            parsed = fe._Parser(fe._tokenize(compile_formula(tk, spec, index, lambda _t, f: f, label_of))).parse()
            step.update(tree=tree(tk, parsed), result=spec['result'], digits=places(spec), time=bool(spec.get('time')))
        out.append(step)
    return out


def link_pairs(index, id_of, title_of):
    """[table, field, other table, field there]: the two sides of every link."""
    return [[id_of(spec['to']), title_of(spec['to'], spec['reverse_of']), id_of(tk), title_of(tk, fk)]
            for tk, cols in index.items() for fk, spec in cols.items() if spec.get('reverse_of')]
