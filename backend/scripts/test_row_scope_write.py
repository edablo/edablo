#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1757 -- the ROW boundary on the write side, exercised on the real helper.

The coverage gate beside this file proves the call is THERE. This one proves it
ANSWERS correctly, and the two questions fail in different ways: a call in the
wrong place passes the gate, and a correct predicate nobody calls passes this.

The assertions that matter most are the ones nobody types by hand:

  · None is NOT an empty set. `row_scope_ids` returns None for "nothing restricts
    this caller" and set() for "this caller sees nothing". Written as `if not ids`
    the two collapse, and the gate inverts -- everything-allowed becomes
    nothing-allowed, or the reverse, depending on which side of the condition it
    lands. The author of row_scope.py flagged this before a line of the helper
    existed; this is where that warning is kept.
  · 404, not 403 (the maintainer, 2026-09-19). A 403 confirms the row exists, which turns
    the write endpoint into a probe for exactly the rows the boundary hides.
  · A boundary that cannot read its own rule REFUSES (T1422), and refuses with
    503 -- the role was not denied, the rules were unavailable, and an owner
    needs to be sent to the file rather than to the user's permissions.

Run: python3 backend/scripts/test_row_scope_write.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from fastapi import HTTPException                       # noqa: E402
from backend import baserow_rows_common as BRC          # noqa: E402

PASS, FAIL = 0, []


def check(label, cond, detail=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(label + ('' if detail is None else f'  [{detail}]'))


class _Scope:
    """Swaps the boundary for a known answer; restores on exit so one case cannot
    leak into the next."""
    def __init__(self, answer):
        self.answer = answer
    def __enter__(self):
        self._orig = BRC._row_scope_ids
        if isinstance(self.answer, Exception):
            def boom(_tid, _current):
                raise self.answer
            BRC._row_scope_ids = boom
        else:
            BRC._row_scope_ids = lambda _tid, _current: self.answer
        return self
    def __exit__(self, *a):
        BRC._row_scope_ids = self._orig


def call(scope, ids, current=None):
    """-> None when allowed, or the HTTPException raised."""
    with _Scope(scope):
        try:
            BRC._require_rows_in_scope(current or {'id': 1}, 938, ids)
            return None
        except HTTPException as e:
            return e


# ── None vs empty set: the trap this helper is written around ────────────────
check('None means NO RESTRICTION -- every id passes',
      call(None, [1, 2, 999]) is None)
check('⚠ an EMPTY SET is the opposite of None: it restricts EVERYTHING',
      getattr(call(set(), [1]), 'status_code', None) == 404,
      call(set(), [1]))

# ── the ordinary answers ─────────────────────────────────────────────────────
check('an id inside the scope passes', call({1, 2, 3}, [2]) is None)
check('an id outside the scope is refused', call({1, 2, 3}, [7]) is not None)
check('...with 404, never 403 -- a 403 would confirm the row exists',
      getattr(call({1, 2, 3}, [7]), 'status_code', None) == 404,
      call({1, 2, 3}, [7]))
check('a batch entirely inside the scope passes', call({1, 2, 3}, [1, 2, 3]) is None)
check('ONE id out of scope refuses the whole batch',
      getattr(call({1, 2, 3}, [1, 2, 99]), 'status_code', None) == 404)
check('an empty id list is not a write and asks nothing',
      call(set(), []) is None)
check('...and neither is a None id list', call(set(), None) is None)

# String ids arrive from a JSON body; the boundary holds ints.
check('a numeric STRING id is compared as a number, not as text',
      call({1, 2, 3}, ['2']) is None)
check('...and a string id out of scope still refuses',
      getattr(call({1, 2, 3}, ['77']), 'status_code', None) == 404)
# A non-numeric id is somebody else's 422; this gate must not turn it into a 404
# that hides a plain bad request.
check('a non-numeric id is passed through, not converted into a boundary refusal',
      call({1, 2, 3}, ['abc']) is None)
check('a None id inside a list is skipped (move sends beforeId=None for "to the end")',
      call({1, 2, 3}, [1, None]) is None)

# ── failure to read the rule ─────────────────────────────────────────────────
boom = call(RuntimeError('overlay unreadable'), [1])
check('⚠ a boundary that cannot read its rule REFUSES rather than permits',
      boom is not None, boom)
check('...with 503: the role was not denied, the rules were unavailable',
      getattr(boom, 'status_code', None) == 503, boom)

# An HTTPException from deeper down is a real answer about this caller and must
# not be relabelled as "rules unavailable" -- row_scope now rejects a rule that
# will not compile, and that 422 has to reach the client intact.
passthru = call(HTTPException(status_code=422, detail='rule does not compile'), [1])
check('an HTTPException from the boundary travels UNCHANGED (422 stays 422)',
      getattr(passthru, 'status_code', None) == 422, passthru)

# ── the shape the router actually passes ─────────────────────────────────────
# bulk-patch hands in a comprehension over `items`; move hands in [row_id, beforeId].
check('the bulk-patch shape (list of ids pulled out of items) is accepted',
      call({5, 6}, [5, 6]) is None)
check('the move shape (row + the row it is placed before) refuses on EITHER',
      getattr(call({5}, [5, 6]), 'status_code', None) == 404)

print(f'{PASS} passed, {len(FAIL)} failed')
for f in FAIL:
    print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
