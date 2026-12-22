#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T684: tabs inside one record layout (backend/recordlayout_views.py), through the
real normalizer, merge, role strip and print path. No database, no network.
    python3 backend/scripts/test_record_views.py"""
import copy
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from backend.pdf_record import record_sections                                   # noqa: E402
from backend.recordlayout_perms import strip_record_layouts_for_role             # noqa: E402
from backend.recordlayout_schema import (merge_record_layouts, normalize_record_forms,   # noqa: E402
                                         normalize_record_layouts, validate_record_layouts)

passed = failed = 0


def ok(name, cond, got=None):
    global passed, failed
    if cond:
        passed += 1
    else:
        failed += 1
        print('FAIL', name, '' if got is None else repr(got)[:300])


def sec(sid, view=None, **header):
    s = {'id': sid, 'header': {'title': sid, **header},
         'body': {'kind': 'composer', 'grid': [], 'widgets': {}}}
    return {**s, 'viewId': view} if view else s


def env(sections, **extra):
    return {'layouts': [{'layoutId': 'rl_a', 'name': 'A', 'sections': sections, **extra}]}


def norm(cfg):
    return normalize_record_layouts(copy.deepcopy(cfg), 7)['layouts'][0]


def tabs(lay):
    return {s['id']: s.get('viewId') for s in lay['sections']}


V2 = [{'id': 'v1', 'label': 'One'}, {'id': 'v2', 'label': 'Two'}]

# normalize
l0 = norm(env([sec('a'), sec('b')]))
ok('no views: the layout gains nothing', 'views' not in l0 and tabs(l0) == {'a': None, 'b': None}, l0)
l1 = norm(env([sec('a'), sec('b', 'v2'), sec('c', 'gone')], views=V2))
ok('a section without a known tab goes to the first, explicitly', tabs(l1) == {'a': 'v1', 'b': 'v2', 'c': 'v1'}, tabs(l1))
ok('normalize is idempotent', norm({'layouts': [l1]}) == l1)
ok('a normalized layout validates', validate_record_layouts(normalize_record_layouts(env([sec('a')], views=V2), 7)) == [])
l2 = norm(env([sec('a', 'v1')], views=[]))
ok('views [] removes the tabs and the marks', 'views' not in l2 and tabs(l2) == {'a': None}, l2)
l3 = norm(env([sec('a')], views=['x', {'label': 5}, {'id': 'v1', 'hidden': 'yes'}, {'id': 'v1', 'label': 'twin'}]))
ok('junk, twins and a non-boolean hidden are cleaned', len(l3['views']) == 2 and l3['views'][1] == {'id': 'v1', 'label': ''}, l3['views'])
form = normalize_record_forms({'forms': [{'formId': 'fm', 'sections': [sec('a')]}]}, 7)['forms'][0]
ok('a form gets no tabs', 'views' not in form)

# merge: a client that does not know tabs
stored = normalize_record_layouts(env([sec('a', 'v1'), sec('b', 'v2')], views=V2), 7)
old = normalize_record_layouts(merge_record_layouts(env([sec('b'), sec('a'), sec('new')]), stored), 7)['layouts'][0]
ok('an old client keeps every section on its tab', tabs(old) == {'a': 'v1', 'b': 'v2', 'new': 'v1'} and len(old['views']) == 2, tabs(old))
undo = normalize_record_layouts(merge_record_layouts(env([sec('a'), sec('b')], views=[]), stored), 7)['layouts'][0]
ok('an explicit [] wins over the stored tabs', 'views' not in undo and tabs(undo) == {'a': None, 'b': None}, undo)
moved = normalize_record_layouts(merge_record_layouts(env([sec('a', 'v2'), sec('b', 'v2')], views=V2), stored), 7)['layouts'][0]
ok('a move sent by the client wins', tabs(moved) == {'a': 'v2', 'b': 'v2'}, tabs(moved))

# role strip
gated = normalize_record_layouts(env([sec('a', 'v1'), sec('b', 'v2', visibleTo=['role9']), sec('c', 'v3')],
                                     views=V2 + [{'id': 'v3', 'label': 'Three'}, {'id': 'v4', 'label': 'Empty'}]), 7)
who = {'roles': ['role1'], 'role': 'role1', 'tenant_id': 1}
out = strip_record_layouts_for_role(copy.deepcopy(gated), who)['layouts'][0]
ok('a role without access gets neither the section nor the name of its tab',
   'b' not in tabs(out) and [v['id'] for v in out['views']] == ['v1', 'v3', 'v4'], out['views'])
has = strip_record_layouts_for_role(copy.deepcopy(gated), {**who, 'roles': ['role9'], 'role': 'role9'})['layouts'][0]
ok('control: the role with access keeps the tab', 'b' in tabs(has) and len(has['views']) == 4)

# print
P = norm(env([sec('b', 'v2'), sec('a', 'v1'), sec('h', 'v3'), sec('a2', 'v1')],
             views=V2 + [{'id': 'v3', 'label': 'H', 'hidden': True}]))
ids = lambda **k: [s['id'] for s in record_sections(P, **k)]          # noqa: E731
ok('print without a tab: tab order, hidden left out', ids() == ['a', 'a2', 'b'], ids())
ok('print of one tab', ids(view_id='v2') == ['b'], ids(view_id='v2'))
ok('a hidden tab cannot be asked for', 'h' not in ids(view_id='v3'), ids(view_id='v3'))
ok('the role gate still runs per section',
   [s['id'] for s in record_sections(gated['layouts'][0], ['role1'])] == ['a', 'c'])
allh = norm(env([sec('a', 'v1'), sec('b', 'v2')], views=[{**v, 'hidden': True} for v in V2]))
ok('one tab always stays visible', [v.get('hidden') for v in allh['views']] == [None, True], allh['views'])
ok('a layout without tabs prints as before', [s['id'] for s in record_sections(l0)] == ['a', 'b'])

print(f'{passed} passed, {failed} failed')
sys.exit(1 if failed else 0)
