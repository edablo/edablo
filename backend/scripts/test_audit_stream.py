#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_audit_stream.py -- T1537, the activity stream's two safety properties.

Run: python3 backend/scripts/test_audit_stream.py   (plain python, no DB, no network)

The stream reads panel.audit_log across MANY tables at once. Both ways it can go
wrong render perfectly and report nothing, so both are asserted here rather than
trusted:

  1. REDACTION IS PER TABLE. `blocked_cols_for_request` takes a table_id. One
     blocked set reused for a query spanning five tables shows a field hidden in
     table A through an entry from table B. `_stream_entries` is pure so this can
     be proven; the control below reproduces the bug and shows the guard catches it.

  2. ACTION CLASS IS A DECISION. `action` has 27 literal values across the
     backend, not three. Some ADMIN actions carry a table_id (recovery_*), so a
     query scoped "by table" would sweep them in. This scans every log_change /
     log_changes_bulk call site by AST and fails when an action is on NEITHER the
     row allowlist nor the explicit exclusion list -- so a new action added with a
     future feature cannot enter the stream silently. That is what stops this fix
     from having an expiry date.
"""
import ast
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.audit import AUDIT_ACTIONS, AUDIT_WRITER_FUNCS        # noqa: E402
from backend.router_audit import (            # noqa: E402
    _stream_entries, _parse_ids, _ROW_ACTIONS, _EXCLUDED_ACTIONS,
)

passed, failed = 0, []


def ok(name, cond, detail=None):
    global passed
    if cond:
        passed += 1
        print('  OK   ' + name)
    else:
        failed.append(name)
        print('  FAIL ' + name + ('  -- ' + repr(detail) if detail is not None else ''))


def row(rid, tid, changes, action='update'):
    return (rid, None, 'jan', action, changes, 'panel', tid, 500 + rid)


print('=== 1. redaction is applied PER TABLE ===')
# Same field id blocked in table 10, free in table 20 -- the case a single
# blocked set gets wrong while looking perfect.
blocked = {10: {'field_1'}, 20: set()}
titles = {10: {'field_1': 'Salary'}, 20: {'field_1': 'Colour'}}
rows = [row(1, 10, {'field_1': {'old': 'a', 'new': 'b'}}),
        row(2, 20, {'field_1': {'old': 'red', 'new': 'blue'}})]
out = _stream_entries(rows, blocked, titles)
ok('the blocked table is redacted', out[0]['changes']['field_1'] == {'redacted': True}, out[0]['changes'])
ok('the OTHER table is NOT redacted', out[1]['changes']['field_1'] == {'old': 'red', 'new': 'blue'}, out[1]['changes'])
ok('each entry carries its own table_id', [e['table_id'] for e in out] == [10, 20])
ok('each entry carries its row_id', [e['row_id'] for e in out] == [501, 502])

# The CONTROL: reproduce the bug (one set for every table) and show the property
# above actually distinguishes it. Without this, both assertions could be passing
# for a reason unrelated to per-table lookup.
one_set = {10: {'field_1'}, 20: {'field_1'}}
bug = _stream_entries(rows, one_set, titles)
ok('control: a shared blocked set DOES redact the free table',
   bug[1]['changes']['field_1'] == {'redacted': True}, bug[1]['changes'])

# A table absent from the maps must not silently redact-nothing for a table we
# meant to guard: assert the shape so the caller's contract stays visible.
none_known = _stream_entries(rows, {}, {})
ok('an unmapped table redacts nothing (caller must build both maps)',
   none_known[0]['changes']['field_1'] == {'old': 'a', 'new': 'b'})

print('\n=== 2. create/delete carry the whole row, and it redacts too ===')
crt = _stream_entries([row(3, 10, {'row': {'field_1': 'secret', 'field_2': 'fine'}}, 'create')],
                      blocked, titles)[0]
ok('a blocked field inside "row" is masked', crt['changes']['row']['field_1'] == {'redacted': True})
ok('a free field inside "row" survives', crt['changes']['row']['field_2'] == 'fine')
ok('the action travels', crt['action'] == 'create')

print('\n=== 3. legacy title-keyed rows still redact (pre-T85) ===')
legacy = _stream_entries([row(4, 10, {'Salary': {'old': 1, 'new': 2}})], blocked, titles)[0]
ok('a title-keyed change for a blocked field is masked',
   legacy['changes']['Salary'] == {'redacted': True}, legacy['changes'])
free = _stream_entries([row(5, 20, {'Colour': {'old': 1, 'new': 2}})], blocked, titles)[0]
ok('control: the same title in the FREE table is untouched',
   free['changes']['Colour'] == {'old': 1, 'new': 2}, free['changes'])

print('\n=== 4. table ids are parsed, not trusted ===')
ok('a plain list parses', _parse_ids('10,20,30') == [10, 20, 30])
ok('duplicates collapse, order kept', _parse_ids('20,10,20') == [20, 10])
ok('blanks are ignored', _parse_ids(' 10 , ,20 ') == [10, 20])
ok('empty means empty', _parse_ids('') == [])
try:
    _parse_ids('10,../etc/passwd')
    ok('a non-numeric id is refused', False, 'no exception')
except Exception as exc:
    ok('a non-numeric id is refused', '400' in repr(exc) or 'Not a table id' in repr(exc), repr(exc))

print('\n=== 5. every action the backend can write is CLASSIFIED ===')
actions, dynamic = set(), []
for path in sorted((ROOT / 'backend').rglob('*.py')):
    if 'scripts/' in str(path):
        continue
    try:
        tree = ast.parse(path.read_text(encoding='utf-8'))
    except SyntaxError:
        continue
    # T1788: kto liczy sie za pisarza -- lista w backend/audit.py, wspolna z
    # check_audit_actions.py. BLIZNIAK: ten test i tamta bramka robia ten sam skan
    # (bramka przy edycji, test w CI), wiec kazda zmiana w jednym musi trafic do
    # drugiego. Gdy `log_auth` doszedl tylko do bramki, ten test zaczerwienil sie
    # dwadziescia minut pozniej -- stad wspolna lista i ten akapit.
    _fndefs = {}
    for _d in ast.walk(tree):
        if isinstance(_d, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for _sub in ast.walk(_d):
                _fndefs.setdefault(id(_sub), _d)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        fn = node.func
        name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, 'id', None)
        if name not in AUDIT_WRITER_FUNCS:
            continue
        first = node.args[0]
        owner = _fndefs.get(id(node))
        if isinstance(first, ast.Constant) and isinstance(first.value, str):
            actions.add(first.value)
        elif (isinstance(first, ast.Name) and owner is not None
              and owner.name in AUDIT_WRITER_FUNCS
              and first.id in [a.arg for a in (owner.args.posonlyargs
                                               + owner.args.args
                                               + owner.args.kwonlyargs)]):
            pass    # wrapper podaje dalej WLASNY parametr -- to nie jest akcja wyliczana
        else:
            dynamic.append(f'{path.relative_to(ROOT)}:{node.lineno}')

ok('the scan found the audit writers at all', len(actions) > 10, len(actions))
# A computed action cannot be classified by reading the source, so it cannot be
# allowed to reach the stream unexamined either.
ok('no call site passes a computed action', not dynamic, dynamic)

known = set(_ROW_ACTIONS) | set(_EXCLUDED_ACTIONS)
unclassified = sorted(actions - known)
ok('every action is on the row list or the excluded list', not unclassified,
   'unclassified: ' + ', '.join(unclassified) if unclassified else None)

# The lists must not drift into fiction either.
stale = sorted(known - actions)
ok('no listed action has disappeared from the code', not stale, stale)
ok('the two lists do not overlap', not (set(_ROW_ACTIONS) & set(_EXCLUDED_ACTIONS)),
   sorted(set(_ROW_ACTIONS) & set(_EXCLUDED_ACTIONS)))

# T1773: the two lists are no longer lists -- they are VIEWS of audit.AUDIT_ACTIONS,
# which sits beside log_change. Asserted rather than assumed, because the failure
# mode of a half-done migration is silent: router_audit could keep a private copy,
# both would pass every test above, and they would drift the first time somebody
# edited the one they happened to open.
ok('the row list is exactly the registry entries marked rows=True',
   set(_ROW_ACTIONS) == {a for a, m in AUDIT_ACTIONS.items() if m['rows']})
ok('the excluded list is exactly the rest of the registry',
   set(_EXCLUDED_ACTIONS) == {a for a, m in AUDIT_ACTIONS.items() if not m['rows']})
ok('together they are the WHOLE registry -- no action is in neither view',
   set(_ROW_ACTIONS) | set(_EXCLUDED_ACTIONS) == set(AUDIT_ACTIONS))
ok('every registry entry carries a label, so no consumer can be handed a raw key',
   all((m.get('label') or '').strip() for m in AUDIT_ACTIONS.values()),
   sorted(a for a, m in AUDIT_ACTIONS.items() if not (m.get('label') or '').strip()))
# Named explicitly: these carry a table_id and would ride in on a naive filter.
for a in ('recovery_restore_schema', 'recovery_undo_restore', 'recovery_restore_rows'):
    ok(f'{a} is excluded (it carries a table_id)', a in _EXCLUDED_ACTIONS)

print()
print(f'{passed} passed, {len(failed)} failed' + (': ' + ', '.join(failed) if failed else ''))
sys.exit(1 if failed else 0)
