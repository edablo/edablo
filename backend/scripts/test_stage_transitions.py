#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1756 -- the stage TRANSITION gate, exercised on the real predicate.

The gate answers one question: given a role (or the automation caller), a stage a
record is in, and a stage it is being moved to, is that move allowed? Everything
else in the feature -- the editor, the migration, the widget -- exists to write
the rules this predicate reads.

WHY IT IS TESTED HERE AND NOT ONLY THROUGH THE API: the dangerous answers are the
ones nobody types by hand. "No rules at all" must mean UNRESTRICTED (or every
field in every tenant breaks the day this ships), while "rules, none matching"
must mean REFUSED (or the feature gates nothing). Those two differ by one
character in a config file and by everything in consequence.

Run: python3 backend/scripts/test_stage_transitions.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.validate import _transition_allowed, _transition_errors   # noqa: E402
from backend.field_meta_schema import TRANSITION_AUTOMATION, TRANSITION_CREATE   # noqa: E402

PASS, FAIL = 0, []


def check(label, cond, detail=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(label + ('' if detail is None else f'  [{detail}]'))


R_FWD = [{'role': 'role1', 'from': 'Nowe', 'to': 'W toku'}]
R_ANY_ROLE = [{'role': '*', 'from': 'Nowe', 'to': 'W toku'}]
R_ANY_FROM = [{'role': 'role1', 'from': '*', 'to': 'Cancelled'}]
R_BOT = [{'role': TRANSITION_AUTOMATION, 'from': '*', 'to': '*'}]
R_ENTRY = [{'role': '*', 'from': TRANSITION_CREATE, 'to': 'Nowe'}]

# ── the move a rule names ────────────────────────────────────────────────────
check('the named role may make the named move',
      _transition_allowed(R_FWD, ['role1'], 'Nowe', 'W toku'))
check('another role may not make it',
      not _transition_allowed(R_FWD, ['role2'], 'Nowe', 'W toku'))
check('the named role may not make a move nobody wrote (skipping a stage)',
      not _transition_allowed(R_FWD, ['role1'], 'Nowe', 'Gotowe'))
check('...nor the same move BACKWARDS -- direction is the whole point',
      not _transition_allowed(R_FWD, ['role1'], 'W toku', 'Nowe'))
check("'*' on role admits any role",
      _transition_allowed(R_ANY_ROLE, ['role9'], 'Nowe', 'W toku'))
check("'*' on from admits any origin",
      _transition_allowed(R_ANY_FROM, ['role1'], 'Gotowe', 'Cancelled'))
check('a multi-role user is judged on the SET (any overlap grants)',
      _transition_allowed(R_FWD, ['role2', 'role1'], 'Nowe', 'W toku'))
check('owner bypasses, like every other role gate in this codebase',
      _transition_allowed(R_FWD, ['owner'], 'Gotowe', 'Nowe'))

# ── the two absences, which are opposite ─────────────────────────────────────
check('RULES PRESENT but none matching -> REFUSED (this is the feature)',
      not _transition_allowed(R_FWD, ['role2'], 'Gotowe', 'Nowe'))
check('an EMPTY rule list refuses too -- a list that permits nothing permits nothing',
      not _transition_allowed([], ['role1'], 'Nowe', 'W toku'))
# ⚠ NO ROLE is a role set, not a bypass -- the public-form case. It matches '*'
# and nothing else, and it never gets the owner bypass. The earlier wording here
# claimed "unknown is refused", which is true only for per-role rules and would
# have read as a stronger guarantee than the code gives.
check('no role is refused by a PER-ROLE rule',
      not _transition_allowed(R_FWD, None, 'Nowe', 'W toku'))
check("...and ADMITTED by a '*' rule, which is what makes a public form usable",
      _transition_allowed(R_ANY_ROLE, None, 'Nowe', 'W toku'))
check('no role never gets the owner bypass',
      not _transition_allowed([{'role': 'owner', 'from': '*', 'to': 'X'}], None, 'A', 'X'))

# ── the automation caller ────────────────────────────────────────────────────
check('the bot matches a rule written for it',
      _transition_allowed(R_BOT, None, 'Nowe', 'Gotowe', is_automation=True))
check("a wildcard DESTINATION is honoured (the seeded bot row is any -> any)",
      _transition_allowed([{'role': '*', 'from': 'Nowe', 'to': '*'}], ['role1'], 'Nowe', 'anything'))
check("the bot matches a '*' role rule as well",
      _transition_allowed(R_ANY_ROLE, None, 'Nowe', 'W toku', is_automation=True))
check('⚠ the bot does NOT inherit a PER-ROLE rule -- it is one caller, not everyone',
      not _transition_allowed(R_FWD, None, 'Nowe', 'W toku', is_automation=True))
check("...and a human never borrows the bot's row",
      not _transition_allowed(R_BOT, ['role1'], 'Nowe', 'Gotowe'))
check('the bot is not owner-bypassed either (owner is a role, the bot is a caller)',
      not _transition_allowed(R_FWD, ['owner'], 'Nowe', 'Gotowe', is_automation=True))

# ── create: the record entering the workflow ─────────────────────────────────
check('an entry rule lets a record be created in the stage it names',
      _transition_allowed(R_ENTRY, ['role2'], TRANSITION_CREATE, 'Nowe'))
check('...and not in a later one',
      not _transition_allowed(R_ENTRY, ['role2'], TRANSITION_CREATE, 'Gotowe'))
check('an ordinary move rule is NOT an entry rule',
      not _transition_allowed(R_FWD, ['role1'], TRANSITION_CREATE, 'W toku'))

# ── the whole-payload pass: what the write boundary actually calls ───────────
class _Cur:
    """Enough cursor to answer one stage read; `value` None = the row did not read."""
    def __init__(self, value):
        self.value = value
    def execute(self, *_a, **_k):
        pass
    def fetchone(self):
        return None if self.value is _MISSING else (self.value,)


_MISSING = object()
OPTS = {1: 'Nowe', 2: 'W toku', 3: 'Gotowe', 4: 'Inne'}
SCHEMA = {'Etap': {'id': 15422, 'model': 'singleselectfield', 'transitions': R_FWD, 'option_labels': OPTS},
          'Notes': {'id': 15423, 'model': 'longtextfield', 'transitions': None}}

errs = _transition_errors(_Cur('Nowe'), 938, {'Etap': 'Gotowe'}, SCHEMA, 7, ['role1'], False)
check('a forbidden move is reported on the FIELD, with the code and the allowed set',
      list(errs) == ['Etap'] and errs['Etap']['code'] == 'transition_not_allowed'
      and errs['Etap']['params']['from'] == 'Nowe' and errs['Etap']['params']['to'] == 'Gotowe'
      and errs['Etap']['params']['allowed'] == ['W toku'], errs)
check('an allowed move reports nothing',
      _transition_errors(_Cur('Nowe'), 938, {'Etap': 'W toku'}, SCHEMA, 7, ['role1'], False) == {})
check('a field with no workflow is not the gate\'s business',
      _transition_errors(_Cur('Nowe'), 938, {'Notes': 'x'}, SCHEMA, 7, ['role2'], False) == {})
check('writing the SAME value is not a move and is never refused',
      _transition_errors(_Cur('Gotowe'), 938, {'Etap': 'Gotowe'}, SCHEMA, 7, ['role2'], False) == {})
check('⚠ a row that will not read is REFUSED, not assumed empty',
      _transition_errors(_Cur(_MISSING), 938, {'Etap': 'W toku'}, SCHEMA, 7, ['role1'], False)
      .get('Etap', {}).get('code') == 'transition_unreadable')
check('create (no row id) is judged as an ENTRY, not as a move from nothing',
      _transition_errors(_Cur('x'), 938, {'Etap': 'Nowe'}, SCHEMA, None, ['role1'], False)
      .get('Etap', {}).get('params', {}).get('from') == TRANSITION_CREATE)

# ── T2444 p2: every shape Baserow accepts for an option is judged by its TITLE ─
from backend import validate as V   # noqa: E402
V._audit_transition_denied = lambda *a, **k: None   # no audit database here; each attempt waits for a connection
R_CLEAR = R_FWD + [{'role': 'role1', 'from': '*', 'to': ''}]


def move(val, rules=R_FWD, opts=OPTS, frm='Nowe'):
    sch = {'Etap': {'id': 1, 'model': 'singleselectfield', 'transitions': rules, 'option_labels': opts}}
    return _transition_errors(_Cur(frm), 938, {'Etap': val}, sch, 7, ['role1'], False).get('Etap', {}).get('code')


for shape in ({'id': 3}, 3, '3', {'id': '3'}, 'Gotowe', ' Gotowe ', {'value': 'Gotowe'}, {'id': 3, 'value': 'W toku'}):
    check(f'T2444 forbidden stage sent as {shape!r} is refused', move(shape) == 'transition_not_allowed', move(shape))
for shape in ({'id': 2}, 2, '2', {'value': 'W toku'}, {'id': 2, 'value': 'Gotowe'}):
    check(f'T2444 allowed stage sent as {shape!r} passes', move(shape) is None, move(shape))
check('T2444 {"id": N} is not read as "clear" where clearing is allowed', move({'id': 3}, R_CLEAR) == 'transition_not_allowed')
for shape in (99, {'id': 99}, {'id': 99, 'value': 'W toku'}, '99', 'nope', {'id': 'x'}, True, [2]):
    check(f'T2444 {shape!r} names no option -> refused', move(shape) == 'invalid_option', move(shape))
check('T2444 a number that is one id and another title is not certain -> refused',
      move('2', opts={2: 'W toku', 5: '2'}) == 'invalid_option')
check('T2444 the same stage by id is not a move', move({'id': 3}, frm='Gotowe') is None)

from fastapi import HTTPException   # noqa: E402
from backend.permissions_common import FieldMetaUnreadable   # noqa: E402


class _Conn:
    def cursor(self):
        return self

    def close(self):
        pass


def _unreadable(*_a, **_k):
    raise FieldMetaUnreadable('field_meta 938 could not be read')


_keep = (V.pg_connect, V.field_catalog_with_primary, V._field_meta_fields, V.locked_value_titles, V.is_machine_rows)
V.pg_connect, V.locked_value_titles, V.is_machine_rows = _Conn, lambda *a: set(), lambda *a: False
V.field_catalog_with_primary = lambda cur, tid: [(15423, 'Notes', 'longtextfield', False)]


def _write():
    try:
        return V.validate_write(938, {'Notes': 'x'}, 'tst', 7, ['role1'])
    except HTTPException as e:
        return e.status_code


V._field_meta_fields = _unreadable
check('T2444 rules that will not read refuse the write (503), not "no workflow"', _write() == 503, _write())
V._field_meta_fields = lambda *a: {}
check('T2444 CONTROL no rules at all -> the write passes', _write() == {}, _write())
(V.pg_connect, V.field_catalog_with_primary, V._field_meta_fields, V.locked_value_titles, V.is_machine_rows) = _keep

# A vacuous `check(..., True)` stood here for one edit and is exactly the shape
# that makes a suite read greener than it is; the assertion is real now.
_WILD = [{'role': 'role1', 'from': 'Nowe', 'to': '*'},
         {'role': 'role1', 'from': 'Nowe', 'to': 'W toku'}]
_WILD_SCHEMA = {'Etap': {'id': 15422, 'model': 'singleselectfield', 'transitions': _WILD, 'option_labels': OPTS}}
check("...but a wildcard destination is never LISTED back as an option",
      _transition_errors(_Cur('Inne'), 938, {'Etap': 'Gotowe'}, _WILD_SCHEMA, 7, ['role2'], False)
      .get('Etap', {}).get('params', {}).get('allowed') == [],
      _transition_errors(_Cur('Inne'), 938, {'Etap': 'Gotowe'}, _WILD_SCHEMA, 7, ['role2'], False))

# ── the designer write window on field_meta (T1756, the maintainer via coordinator) ───
# A designer may change `transitions` through PUT /api/field-meta and nothing
# else. The check is a DIFF against what is on disk, not a look at what the body
# mentions: our own client PUTs the whole envelope back, so "the body only
# contains transitions" would refuse every legitimate save.
from backend.router_recordform import _designer_fm_diff, _DESIGNER_WRITABLE_FM_KEYS   # noqa: E402

OLD = {'field_1': {'editRoles': ['role1'], 'transitions': [{'role': '*', 'from': 'A', 'to': 'B'}]}}
same = dict(OLD)
check('echoing the envelope back unchanged touches NO key',
      _designer_fm_diff(same, OLD) == set(), _designer_fm_diff(same, OLD))
only_tr = {'field_1': {'editRoles': ['role1'], 'transitions': [{'role': '*', 'from': 'A', 'to': 'C'}]}}
check('changing only transitions touches only that key',
      _designer_fm_diff(only_tr, OLD) == {'transitions'}, _designer_fm_diff(only_tr, OLD))
check('...and that key is the one a designer may write',
      _designer_fm_diff(only_tr, OLD) <= _DESIGNER_WRITABLE_FM_KEYS)
both = {'field_1': {'editRoles': ['role2'], 'transitions': [{'role': '*', 'from': 'A', 'to': 'C'}]}}
check('⚠ transitions AND editRoles in one body is caught -- never a silent half-write',
      sorted(_designer_fm_diff(both, OLD) - _DESIGNER_WRITABLE_FM_KEYS) == ['editRoles'],
      _designer_fm_diff(both, OLD))
check('adding a field entry with a security key is caught too',
      'roleAccess' in _designer_fm_diff({**OLD, 'field_9': {'roleAccess': ['owner']}}, OLD))
check('REMOVING a security key is a change as much as adding one',
      _designer_fm_diff({'field_1': {'transitions': OLD['field_1']['transitions']}}, OLD) == {'editRoles'},
      _designer_fm_diff({'field_1': {'transitions': OLD['field_1']['transitions']}}, OLD))

# ── the SHARED case table (T1758): the Python half of the parity gate ───────
# The same file frontend/scripts/test_transition_parity.cjs reads. The rule is
# implemented twice -- here it DECIDES, in JS it decides what to OFFER -- and two
# implementations of one rule drift silently: the panel offers a move this refuses
# (a button that 422s) or withholds one this allows (a feature that looks broken).
# Neither is visible from inside one language, which is why the cases live in a
# file rather than in either suite.
import json   # noqa: E402

_CASES = os.path.join(ROOT, 'backend', 'scripts', 'transition_parity_cases.json')
with open(_CASES, encoding='utf-8') as _f:
    _table = json.load(_f)
_cases = _table.get('cases') or []
check('the shared case table has cases (an empty one would make this vacuous)',
      len(_cases) >= 10, len(_cases))
for _c in _cases:
    _got = _transition_allowed(_c.get('rules') or [], _c.get('roles') or [],
                               _c.get('from'), _c.get('to'))
    check(f"Python agrees with the recorded answer: {_c.get('name')}",
          _got == _c.get('allowed'), f"expected {_c.get('allowed')}, got {_got}")

print(f'{PASS} passed, {len(FAIL)} failed')
for f in FAIL:
    print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
