#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2697 -- option names with a comma, required fields a role is not shown, values of
columns that only a recovery copy still has, stored names behind link cells.

  python3 backend/scripts/test_t2697_rows.py
"""
import asyncio
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.option_names import split_names            # noqa: E402
from backend.row_scope_options import gone_options      # noqa: E402
from backend import recovery_values as RV               # noqa: E402
from backend import permissions_common as PC            # noqa: E402
from backend import permissions_fields as PF            # noqa: E402
from backend import recordlayout_perms as RL            # noqa: E402

PASS, FAIL = 0, []


def check(label, cond, extra=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(label + ('' if extra is None else f'  [{extra}]'))


known = {'Smith, John', 'Open', 'A', 'B', 'A, B'}
check('a name with a comma stays whole', split_names('Smith, John, Open', known) == ['Smith, John', 'Open'])
check('parts that are all options read as before', split_names('A, B', known) == ['A', 'B'])
check('a gone name is still a name of its own', split_names('Gone, Open', known) == ['Gone', 'Open'])


class Cur:
    """database_selectoption of one field."""
    def __init__(self, options):
        self.options = options

    def execute(self, sql, args=None):
        self.rows = [(o,) for o in self.options]

    def fetchall(self):
        return self.rows


rows = [(1, 'Status', 'singleselectfield')]
said = gone_options(Cur(['Smith, John', 'Open']), [{'field': 'Status', 'operator': 'nanyof', 'value': 'Smith, John'}], rows)
check('"is none of" an option with a comma is not reported as gone', said == [], said)
said = gone_options(Cur(['Open']), [{'field': 'Status', 'operator': 'nanyof', 'value': 'Smith, John'}], rows)
check('...and is when the option is gone', len(said) == 2, said)


# ── required, judged on what the role is shown ───────────────────
def field(fid):
    return {'type': 'field', 'config': {'fieldId': fid, 'required': True}}


form = {'sections': [
    {'id': 's1', 'header': {}, 'body': {'widgets': {'a': field('field_1')}, 'grid': []}},
    {'id': 's2', 'header': {'ownerOnly': True}, 'body': {'widgets': {'b': field('field_2')}, 'grid': []}}]}
PC.can_design = lambda current: False
RL.gate_roles = lambda current: ['user']
PF.field_role_blocked_cols = lambda *a: set()
got = RL.unshown_form_fields(form, {'tenant_id': 't'}, 1)
check('a field of a section the role is not shown is not required', got == {'field_2'}, got)
PC.can_design = lambda current: True
check('a designer is shown everything', RL.unshown_form_fields(form, {}, 1) == set())


# ── a column only the copy still has ─────────────────────────────
class Snap:
    def __init__(self, model, data_type):
        self.model, self.data_type, self.row = model, data_type, None

    def execute(self, sql, args=None):
        text = str(sql)
        if 'database_field' in text:
            self.row = (self.model,) if self.model else None
        elif 'information_schema' in text:
            self.row = (self.data_type,)
        else:
            self.row = (None,)

    def fetchone(self):
        return self.row


RV.field_catalog = lambda cur, tid: []
RV.select_options = lambda cur, fid: [(10, 'x', '')]


def said(model, data_type, value):
    try:
        RV.checked(Snap(model, data_type), 's', 'database_table_1', 1, 5, {'7': value}, 't', {})
        return 'ok'
    except ValueError as e:
        return str(e)


check('a select column in the trash takes only its options', said('singleselectfield', 'integer', 99) == RV.NO_OPTION)
check('...and takes one of them', said('singleselectfield', 'integer', 10) == 'ok')
check('a purged file column can only be emptied', said(None, 'jsonb', '[{"name": "n"}]') == RV.NO_COLUMN)
check('...and emptied', said(None, 'jsonb', None) == 'ok')
check('a purged text column is as before', said(None, 'text', 'abc') == 'ok')

# ── a link cell and the row rule of the linked table ─────────────
from backend import row_link_mask as LM                 # noqa: E402


class Linked:
    def execute(self, sql, args=None):
        self.rows = [(1,)]

    def fetchall(self):
        return self.rows


LM.link_meta_many = lambda cur, ids: {5: (20, 0, 0, True)}
LM.row_scope_id_clause = lambda cur, tid, current: (' AND id = 1', [])
data = [{'id': 1, 'Client': [{'id': 1, 'value': 'Seen'}, {'id': 2, 'value': 'Secret name'}], 'Name': 'x'}]
LM.mask_hidden_links(Linked(), data, [(5, 'Client', 'linkrowfield')], {})
check('a hidden linked record keeps its id and loses its name',
      data[0]['Client'] == [{'id': 1, 'value': 'Seen'}, {'id': 2, 'value': 'No access'}], data[0]['Client'])
LM.row_scope_id_clause = lambda cur, tid, current: ('', [])
data = [{'Client': [{'id': 2, 'value': 'Name'}]}]
LM.mask_hidden_links(Linked(), data, [(5, 'Client', 'linkrowfield')], {})
check('a table with no row rule is as before', data[0]['Client'] == [{'id': 2, 'value': 'Name'}])

# T2678, T2703: a lookup of any column, through the same link
class Derived:
    asked = 0

    def execute(self, sql, args=None):
        if 'database_fielddependency' in sql:
            self.rows = [d for d in [(6, 5), (7, 5), (8, 5), (8, 9)] if d[0] in args[0]]   # 8: two links
        else:
            Derived.asked += 1
            self.rows = [(1,)]

    def fetchall(self):
        return self.rows


LM.row_scope_id_clause = lambda cur, tid, current: (' AND id = 1', [])
LM.link_meta_many = lambda cur, fids: {f: (20, 0, 0) for f in fids}
pair = [{'id': 1, 'value': 'Seen'}, {'id': 2, 'value': 'Other'}]
masked = [{'id': 1, 'value': 'Seen'}, {'id': 2, 'value': 'No access'}]
files = [{'id': 2, 'name': 'x.pdf', 'visible_name': 'x.pdf'}]
data = [{'Names': list(pair), 'Phones': files, 'Two': list(pair)}]
fields = [(6, 'Names', 'lookupfield'), (7, 'Phones', 'lookupfield'), (8, 'Two', 'formulafield')]
LM.mask_hidden_links(Derived(), data, fields, {})
check('a lookup of names reads No access for a hidden record', data[0]['Names'] == masked, data[0]['Names'])
check('a lookup of another column too, a file with no way to open it',
      data[0]['Phones'] == [{'id': 2, 'value': 'No access', 'visible_name': 'No access'}], data[0]['Phones'])
check('a formula over two links is as before', data[0]['Two'] == pair, data[0]['Two'])
check('one question per linked table, not per column or row', Derived.asked == 1, Derived.asked)
LM.row_scope_id_clause = lambda cur, tid, current: ('', [])
data = [{'Names': list(pair)}]
LM.mask_hidden_links(Derived(), data, fields[:1], {})
check('without a row rule a lookup is untouched', data[0]['Names'] == pair and Derived.asked == 1)

# ── a page filter that names a link field by its title ───────────
from backend import copy_import as CI                   # noqa: E402

ids = CI.Ids()
ids.tables, ids.rows = {1: 11, 2: 12}, {2: {34: 90}}
ids.by_table = {1: {'Client': 2}}
page = {'w': {'brTableId': 1, 'filters': [{'field': 'Client', 'operator': 'link_row_has', 'value': '34'}]}}
lost = set()
got = ids.rewrite(page, lost)['w']['filters'][0]['value']
check('the record of a page filter is renumbered', got == '90' and not lost, (got, lost))
ids.by_table = {1: {'Client': 2}, 3: {'Client': 4}}
lost = set()
got = ids.rewrite({'filters': [{'field': 'Client', 'operator': 'link_row_has', 'value': '34'}]}, lost)
check('a title of two tables with no table said is named in the report',
      got['filters'][0]['value'] == '0' and ('record', 34) in lost, (got, lost))

# ── live streams of one login ────────────────────────────────────
from fastapi import HTTPException                       # noqa: E402
from backend import live_limit as LL                    # noqa: E402

LL.load = lambda tenant: {1: {}}


def opened(mode):
    LL.rules_for_request = lambda current, tid: (mode, [])
    LL.LIVE_STREAMS._open.clear()
    held = []
    try:
        while len(held) < 300:
            held.append(asyncio.run(LL.open_stream({'tenant_id': 't', 'email': 'a'})))
    except HTTPException:
        pass
    return len(held)


import threading                                    # noqa: E402
asked_on = []
LL.load = lambda tenant: asked_on.append(threading.get_ident()) or {}


async def _from_loop():
    await LL.open_stream({'tenant_id': 't', 'email': 'b'})
    return threading.get_ident()


check('the rules are read off the event loop', asyncio.run(_from_loop()) != asked_on[-1])
LL.load = lambda tenant: {1: {}}
check('a login with a row rule holds 60 streams', opened('rules') == 60)
check('a login without one holds 200', opened('open') == 200)

from fastapi import Depends                           # noqa: E402,F401
from backend import turn_gates as TG   # noqa: E402
from backend.router_links import router as links_router   # noqa: E402
from backend.pdf_common import CARD_CHARS, _cell_html     # noqa: E402

long = 'x' * (CARD_CHARS * 3)
check('a card or calendar entry prints a bounded text',
      len(_cell_html({'chips': {}, 'val': {1: long}}, 1)) == CARD_CHARS + 1)
check('...also as a chip', long not in _cell_html({'chips': {1: [(long, None, None)]}, 'val': {}}, 1))
check('a short text is printed whole', _cell_html({'chips': {}, 'val': {1: 'abc'}}, 1) == 'abc')


def _raises(n):
    try:
        for _ in range(n):
            TG.avatar_turn({'tenant_id': 't', 'email': 'a'})
    except HTTPException as e:
        return e.status_code
    return None


check('a team worth of avatars is taken', _raises(30) is None)
check('after that they are paced', _raises(1) == 429)
route = next(r for r in links_router.routes if r.path.endswith('/options') and '/links/' in r.path)
check('the picker index waits for a slot',
      any(d.dependency is TG.picker_index_turn.dependency for d in route.dependencies))
check('...with more slots than one screen starts', TG.PICKER_INDEX.per_key >= 4)

print(f'{PASS} passed, {len(FAIL)} failed')
for f in FAIL:
    print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
