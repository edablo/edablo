#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_t111_dynamic_values.py
# T111 -- dynamic link-picker filter VALUES (condition value = a field of the
# source record, or the source record itself). Consolidates the three throwaway
# root-level scripts written during S0/S1/S4 (test_t111_s0/s1/s4.py), which the
# CI gate never ran because it only globs backend/scripts/test_*.py -- so the
# resolver, the most subtle part of the picker filter chain, was effectively
# untested in CI. Same house style as test_permissions.py: pure, stdlib only,
# no PG / network / disk; the DB cursor is faked.
#
# Covers:
#   * _resolve_dynamic_filter_values -- literal passthrough, {kind:field},
#     {kind:self}, nested groups, and the onEmpty contract (skip = drop the
#     condition; strict = rewrite it into an always_false/always_true literal).
#   * _collect_dynamic_filter_refs   -- which source columns the endpoint fetches.
#   * _source_row_values             -- scalar / single-select / link / self-link
#     source columns, and identifier validation.
#   * filters_sql                    -- the always_false / always_true literals
#     the strict path emits actually compile to a boolean WHERE fragment.
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.permissions import (                      # noqa: E402
    _resolve_dynamic_filter_values as R,
    _collect_dynamic_filter_refs as COLLECT,
    _source_row_values as SRC,
)
from backend.filters_sql import _build_where_from_br_filters as WHERE  # noqa: E402

PASS = []
FAIL = []


def check(name, cond, extra=''):
    (PASS if cond else FAIL).append(name)
    print(('  OK   ' if cond else '  FAIL ') + name + ((' -- ' + extra) if (extra and not cond) else ''))


def eq(name, got, exp):
    check(name, got == exp, 'got=%r exp=%r' % (got, exp))


SRC_VALS = {'field_full': 'granite', 'field_empty': '', 'field_list0': [], 'field_id': 7}


def cond(fid, on=None, op='link_row_has'):
    v = {'kind': 'field', 'fieldId': fid}
    if on:
        v['onEmpty'] = on
    return {'field': 'f', 'type': op, 'value': v}


print('\n--- _resolve_dynamic_filter_values: substitution ---')
lit = {'logicalOperator': 'AND', 'conditions': [{'field': 'x', 'type': 'link_row_has', 'value': 'v'}]}
eq('literal filter untouched (T101 back-compat)', R(lit, SRC_VALS, None), lit)
eq('{kind:field} -> source value',
   R({'logicalOperator': 'AND', 'conditions': [cond('field_full')]}, SRC_VALS, None)['conditions'],
   [{'field': 'f', 'type': 'link_row_has', 'value': 'granite'}])
# T1153: this used to assert `value: 42` -- the bare row id -- and passed, because
# nothing checked that filters_sql could READ what the resolver wrote. It cannot:
# json.loads(42) raises. 'this record' is only offered on a linked-record
# condition, so it resolves to the same literal shape the LinkedRecordPicker
# writes, and the same shape _source_row_values already produces for a link
# source column.
eq('{kind:self} -> the source row as a link literal',
   R({'logicalOperator': 'AND',
      'conditions': [{'field': 'f', 'type': 'link_row_has', 'value': {'kind': 'self'}}]},
     SRC_VALS, 42)['conditions'],
   [{'field': 'f', 'type': 'link_row_has', 'value': '[{"id": 42}]'}])
eq('{kind:self} shape matches what _source_row_values emits for a link column',
   R({'logicalOperator': 'AND',
      'conditions': [{'field': 'f', 'type': 'link_row_has', 'value': {'kind': 'self'}}]},
     SRC_VALS, 4)['conditions'][0]['value'],
   __import__('json').dumps([{'id': 4}]))
check('input never mutated', SRC_VALS['field_full'] == 'granite')

print('\n--- onEmpty: skip (default) ---')
for label, fid in (('empty string', 'field_empty'), ('empty list', 'field_list0'), ('missing field', 'field_gone')):
    eq('skip drops condition -- %s' % label,
       R({'logicalOperator': 'AND', 'conditions': [cond(fid)]}, SRC_VALS, None)['conditions'], [])
eq('skip drops {kind:self} with no source row',
   R({'logicalOperator': 'AND',
      'conditions': [{'field': 'f', 'type': 'link_row_has', 'value': {'kind': 'self'}}]},
     SRC_VALS, None)['conditions'], [])
eq('skip prunes only the empty leaf (literal sibling kept)',
   R({'logicalOperator': 'AND', 'conditions': [
       {'field': 'a', 'type': 'link_row_has', 'value': 'lit'}, cond('field_empty')]},
     SRC_VALS, None)['conditions'],
   [{'field': 'a', 'type': 'link_row_has', 'value': 'lit'}])
eq('skip drops a group left empty',
   R({'logicalOperator': 'AND', 'conditions': [
       {'type': 'group', 'logicalOperator': 'OR',
        'conditions': [cond('field_empty'), cond('field_gone')]}]},
     SRC_VALS, None)['conditions'], [])
_part = R({'logicalOperator': 'AND', 'conditions': [
    {'type': 'group', 'logicalOperator': 'OR',
     'conditions': [cond('field_full'), cond('field_empty')]}]}, SRC_VALS, None)
eq('partially empty group keeps its survivor',
   _part['conditions'][0]['conditions'],
   [{'field': 'f', 'type': 'link_row_has', 'value': 'granite'}])

print('\n--- onEmpty: strict (T111-S4 completed) ---')
# filters_sql SILENTLY OMITS a link/select condition whose value list is empty --
# which would WIDEN the picker, i.e. behave like skip. strict therefore rewrites
# the condition into an explicit boolean literal instead of leaving an empty value.
eq('strict + empty + positive op -> always_false (blocks)',
   R({'logicalOperator': 'AND', 'conditions': [cond('field_empty', 'strict')]}, SRC_VALS, None)['conditions'],
   [{'type': 'condition', 'field': 'f', 'operator': 'always_false', 'value': ''}])
eq('strict + empty + negated op -> always_true (has none of {} = all)',
   R({'logicalOperator': 'AND', 'conditions': [cond('field_empty', 'strict', 'link_row_has_not')]},
     SRC_VALS, None)['conditions'],
   [{'type': 'condition', 'field': 'f', 'operator': 'always_true', 'value': ''}])
eq('strict + {kind:self} with no source row -> always_false',
   R({'logicalOperator': 'AND', 'conditions': [
       {'field': 'f', 'operator': 'link_row_has', 'value': {'kind': 'self', 'onEmpty': 'strict'}}]},
     SRC_VALS, None)['conditions'],
   [{'type': 'condition', 'field': 'f', 'operator': 'always_false', 'value': ''}])
eq('strict + NON-empty -> ordinary substitution, no rewrite',
   R({'logicalOperator': 'AND', 'conditions': [cond('field_full', 'strict')]}, SRC_VALS, None)['conditions'],
   [{'field': 'f', 'type': 'link_row_has', 'value': 'granite'}])

print('\n--- filters_sql compiles the strict literals ---')
_sql, _p = WHERE(None, 700, __import__('json').dumps(
    {'logicalOperator': 'AND', 'conditions': [
        {'type': 'condition', 'field': 'f', 'operator': 'always_false', 'value': ''}]}), [])
check('always_false -> false fragment', _sql.strip() == 'AND (false)', 'sql=%r' % _sql)
_sql, _p = WHERE(None, 700, __import__('json').dumps(
    {'logicalOperator': 'AND', 'conditions': [
        {'type': 'condition', 'field': 'f', 'operator': 'always_true', 'value': ''}]}), [])
check('always_true -> true fragment', _sql.strip() == 'AND (true)', 'sql=%r' % _sql)
check('strict literals take no params', _p == [])

print('\n--- _collect_dynamic_filter_refs ---')
eq('literal filter -> nothing to fetch', COLLECT(lit), (set(), False))
eq('nested dynamic refs collected',
   COLLECT({'logicalOperator': 'AND', 'conditions': [
       {'type': 'group', 'logicalOperator': 'OR', 'conditions': [
           {'field': 'f1', 'type': 'link_row_has', 'value': {'kind': 'field', 'fieldId': 'field_9'}},
           {'field': 'f2', 'type': 'link_row_has_not', 'value': {'kind': 'self'}}]},
       {'field': 'f3', 'type': 'link_row_has', 'value': {'kind': 'field', 'fieldId': 'field_7'}}]}),
   ({'field_9', 'field_7'}, True))
eq('filters/filter_type envelope variant',
   COLLECT({'filter_type': 'AND', 'filters': [
       {'field': 'f', 'type': 'link_row_has', 'value': {'kind': 'field', 'fieldId': 'field_3'}}]}),
   ({'field_3'}, False))


class FakeCur:
    """Routes by query kind: linkrowfield lookup / selectoption lookup /
    relation read / plain scalar SELECT."""

    def __init__(self, row, linkrows=None, relids=None, options=None):
        self._row = row
        self._linkrows = list(linkrows) if linkrows is not None else []
        self._relids = list(relids) if relids is not None else []
        self._options = list(options) if options is not None else []
        self.executed = []
        self._mode = None

    def execute(self, q, p=None):
        self.executed.append((q, p))
        r = repr(q)
        if 'database_linkrowfield' in r:
            self._mode = 'link'
        elif 'database_selectoption' in r:
            self._mode = 'opt'
        elif 'database_relation' in r:
            self._mode = 'rel'
        else:
            self._mode = 'scalar'

    def fetchone(self):
        return self._row

    def fetchall(self):
        return {'link': self._linkrows, 'rel': self._relids, 'opt': self._options}.get(self._mode, [])


print('\n--- _source_row_values ---')
fc = FakeCur(('granite', 42), linkrows=[])
eq('scalar columns mapped', SRC(fc, '700', 777, ['field_9', 'field_5']),
   {'field_9': 'granite', 'field_5': 42})
check('isolated in a SAVEPOINT', any(str(q) == 'SAVEPOINT t111_src' for q, _ in fc.executed))

# T111-S3b: a single-select column holds the OPTION ID, but filters_sql matches a
# select condition by option TEXT -- translate, so the saved-row path and the
# unsaved-form ctx path (which sends the label) feed filters_sql the same shape.
# T1486: the option rows widened to (field_id, id, value, colour, order) when
# this lookup moved onto schema_lookup.select_options_many -- the canon reads
# the colour and the stored order for the callers that surface them. The NULL
# colour on the second row is deliberate: it is the shape the canon normalises.
fco = FakeCur((3,), linkrows=[], options=[(9, 3, 'Granite', 'blue', 0),
                                          (9, 4, 'Marble', None, 1)])
eq('single-select option id -> option text', SRC(fco, '700', 1, ['field_9']), {'field_9': 'Granite'})
fcn = FakeCur((11,), linkrows=[], options=[])
eq('plain number left alone', SRC(fcn, '700', 1, ['field_9']), {'field_9': 11})

fcl = FakeCur(None, linkrows=[(9, 800, 55, None, True)], relids=[(4,), (6,)])
eq('link source field -> [{"id":N}] JSON shape', SRC(fcl, '700', 1, ['field_9']),
   {'field_9': '[{"id": 4}, {"id": 6}]'})
fcs = FakeCur(None, linkrows=[(9, 700, 62, None, True)], relids=[(3,), (5,)])
eq('self-referential link read from from_/to_ columns', SRC(fcs, '700', 1, ['field_9']),
   {'field_9': '[{"id": 3}, {"id": 5}]'})

fcb = FakeCur(('x',))
eq('invalid field ids dropped', SRC(fcb, '700', 1, ['field_x; DROP', 'oops', 'field_']), {})
check('no query issued for all-invalid ids', fcb.executed == [])
eq('missing source row -> {}', SRC(FakeCur(None, linkrows=[]), '700', 1, ['field_9']), {})
eq('non-numeric table id -> {}', SRC(FakeCur(('x',)), 'abc', 1, ['field_9']), {})

print('\n--- T1153: resolver -> filters_sql, the hop that was never tested ---')
# The bug lived exactly here: both halves were tested in isolation and agreed
# with themselves. A link condition is compiled by the LinkToAnotherRecord
# branch, so the fake cursor has to answer the link-meta lookup.


class LinkCur:
    """Enough of a cursor for filters_sql's link branch: field rows come in as an
    argument, link meta (target table, relation id, twin field id) from
    database_linkrowfield."""

    def __init__(self, rel=(1096, 1514, None)):
        self._rel = rel
        self._q, self._p = '', None

    def execute(self, q, p=None):
        self._q, self._p = str(q), p

    def fetchone(self):
        return self._rel

    def fetchall(self):
        # T1347: link meta is read through schema_lookup.link_meta_many --
        # (field_ptr_id, target, relation, twin, multiple) for ANY(%s) ids.
        if 'database_linkrowfield' in self._q and self._p:
            return [(self._p[0][0], self._rel[0], self._rel[1], self._rel[2], True)]
        return []


# A CROSS-table link: the filtered table is 938, the field points at 1096.
FIELDS = [(13772, 'T874 Link', 'linkrowfield')]


def compile_one(value, op='link_row_has'):
    tree = {'logicalOperator': 'AND', 'conditions': [
        {'type': 'condition', 'field': 'field_13772', 'operator': op, 'value': value}]}
    return WHERE(LinkCur(), 938, __import__('json').dumps(tree), FIELDS)


_lit_sql, _lit_p = compile_one('[{"id": 42}]')
check('literal link value compiles to an EXISTS with the id as a param',
      'EXISTS' in _lit_sql and _lit_p == [42], 'sql=%r params=%r' % (_lit_sql, _lit_p))

_resolved = R({'logicalOperator': 'AND', 'conditions': [
    {'type': 'condition', 'field': 'field_13772', 'operator': 'link_row_has',
     'value': {'kind': 'self'}}]}, {}, 42)['conditions'][0]['value']
_dyn_sql, _dyn_p = compile_one(_resolved)
check('{kind:self} compiles to the SAME fragment as the literal it stands for',
      (_dyn_sql, _dyn_p) == (_lit_sql, _lit_p),
      'dyn=%r/%r lit=%r/%r' % (_dyn_sql, _dyn_p, _lit_sql, _lit_p))

# The regression that started T1153: a bare id used to compile to NOTHING, so the
# picker widened. Whatever shape a record reference arrives in, it must narrow.
for label, v in (('bare int', 42), ('numeric string', '42'),
                 ('list of ids', [42]), ('list of {id}', [{'id': 42}])):
    _s, _p = compile_one(v)
    check('a link value as %s still narrows (never silently drops)' % label,
          'EXISTS' in _s and _p == [42], 'sql=%r params=%r' % (_s, _p))

_s, _p = compile_one('[]')
check('an empty link value still compiles to nothing (unchanged)', _s.strip() == '' and _p == [],
      'sql=%r' % _s)

# is_exactly with no ids means "has NO links at all" -- so a dropped value there
# did not merely widen, it inverted. Same shapes, same answer.
_ex_sql, _ex_p = compile_one('[{"id": 42}]', 'link_row_is_exactly')
_ex2_sql, _ex2_p = compile_one(42, 'link_row_is_exactly')
check('is_exactly reads a bare id as the id, not as "no links"',
      (_ex2_sql, _ex2_p) == (_ex_sql, _ex_p) and 'COUNT' in _ex2_sql,
      'got=%r/%r want=%r/%r' % (_ex2_sql, _ex2_p, _ex_sql, _ex_p))

# T1153, second half: a SELF-referential link (the ONLY shape the UI offers
# "this record" for) names its junction sides from_/to_, not table<id>model_id
# twice. Building the latter is not a wrong filter, it is a 500.
def compile_self(value, op='link_row_has'):
    tree = {'logicalOperator': 'AND', 'conditions': [
        {'type': 'condition', 'field': 'field_14509', 'operator': op, 'value': value}]}
    return WHERE(LinkCur((938, 1572, None)), 938,
                 __import__('json').dumps(tree), [(14509, 'Parent', 'linkrowfield')])


_self_sql, _self_p = compile_self('[{"id": 1}]')
check('self-referential link compiles against from_/to_ columns',
      'from_table938model_id' in _self_sql and 'to_table938model_id' in _self_sql
      and 'r."table938model_id"' not in _self_sql and _self_p == [1],
      'sql=%r params=%r' % (_self_sql, _self_p))
_selfdyn = R({'logicalOperator': 'AND', 'conditions': [
    {'type': 'condition', 'field': 'field_14509', 'operator': 'link_row_has',
     'value': {'kind': 'self'}}]}, {}, 1)['conditions'][0]['value']
check('{kind:self} on a self-referential link compiles like its literal',
      compile_self(_selfdyn) == (_self_sql, _self_p), 'got=%r' % (compile_self(_selfdyn),))
check('a cross-table link is untouched by that branch',
      'from_table' not in compile_one('[{"id": 42}]')[0])

_junk_sql, _junk_p = compile_one('not a record at all')
check('junk text yields no ids (and no crash)', _junk_p == [], 'params=%r' % (_junk_p,))

print('\n%d passed, %d failed' % (len(PASS), len(FAIL)))
if FAIL:
    print('FAILED: ' + ', '.join(FAIL))
    sys.exit(1)
