#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1650: the `since` parameter of GET /api/audit/tables is validated at the boundary.

WHY THIS IS PINNED. An unparseable `since` used to travel into the SQL, where
Postgres raised on the comparison and the proxy returned **502** -- a
"the server is down" answer to a typo in a query string. That has two costs: the
caller is sent looking for a dead backend, and every such request lands in
GlitchTip as a server crash, which is noise in the one channel that must carry
real ones.

THE ASSERTION THAT MATTERS MOST is not "it returns 400". It is that a rejection
NEVER degrades into `None`. Returning None is the cheap fix and it is worse than
the bug it replaces: the filter is silently dropped and the caller gets 200 with
the WHOLE audit stream -- more data than it asked for, without a word. 502 at
least shouts. A test that only checked for 400 would stay green through that
change, because the function would simply stop raising.

The helper is read out of the module with ast rather than imported: importing the
router drags in the app, the database and the auth stack, none of which this
question needs.

⚠ WHAT THIS FILE THEREFORE CANNOT SEE: because it supplies `datetime` and
`HTTPException` into the exec namespace itself, it passes just as well when the
MODULE forgot to import them -- measured, not supposed: this suite was 15/15
while router_audit.py was missing `from datetime import datetime`, which would
have been a NameError on the first mistyped `since` in production. The gate that
catches that is check_dead_imports (pyflakes over the real module). Do not read a
green run here as "the endpoint imports what it uses".
"""
import ast
import sys
from datetime import datetime
from pathlib import Path

from fastapi import HTTPException

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / 'backend' / 'router_audit.py'

passed = failed = 0


def check(name, cond, detail=''):
    global passed, failed
    if cond:
        passed += 1
        print('PASS  ' + name)
    else:
        failed += 1
        print('FAIL  ' + name + ('  => ' + str(detail) if detail else ''))


tree = ast.parse(SRC.read_text(encoding='utf-8'))
fns = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == '_parse_since']
check('the endpoint still validates `since` through _parse_since', len(fns) == 1,
      'the helper is gone or renamed -- repoint this test, do not delete it')
if not fns:
    print(f'\n{passed} passed, {failed} failed')
    sys.exit(1)

ns = {'datetime': datetime, 'HTTPException': HTTPException}
exec(compile(ast.Module(body=fns, type_ignores=[]), '<parse_since>', 'exec'), ns)
parse_since = ns['_parse_since']

# Everything the endpoint accepted before this ticket must still be accepted --
# a fix that narrowed the contract would break callers the bug never touched.
for good in ('2026-09-01', '2026-09-01T00:00:00', '2026-09-01T00:00:00Z', '2026-09-01T12:30:00+02:00'):
    # Caught rather than allowed to propagate: a narrowed validator raises HERE,
    # and an uncaught raise ends the run with a traceback instead of a line saying
    # WHICH accepted form stopped being accepted. Red either way; only one of the
    # two tells the next reader what broke.
    try:
        check(f'accepts the ISO form {good}', parse_since(good) == good)
    except HTTPException as e:
        check(f'accepts the ISO form {good}', False,
              f'now rejected ({e.detail}) -- the fix narrowed the contract and breaks callers the bug never touched')

check('an absent `since` stays absent', parse_since(None) is None)
check('an empty `since` stays absent', parse_since('') is None)

for bad in ('90d', 'wczoraj', 'not-a-date', '2026-13-45'):
    try:
        got = parse_since(bad)
        check(f'REJECTS {bad}', False,
              f'returned {got!r} instead of raising -- a dropped filter answers 200 with the whole stream')
    except HTTPException as e:
        check(f'rejects {bad} with 400', e.status_code == 400)
        check(f'...and the message names the offending value ({bad})', bad in str(e.detail), e.detail)

print(f'\n{passed} passed, {failed} failed')
sys.exit(1 if failed else 0)
