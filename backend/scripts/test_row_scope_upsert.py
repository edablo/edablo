#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_row_scope_upsert.py -- T1764.

A KEY IS NOT AN ID, AND THAT MAKES THIS THE QUIETER HOLE.

T1757 closed the write endpoints that ADDRESS a row by id -- seven call sites,
guarded by an AST gate that reads this router. `upsert` never names an id: it
matches on a KEY (an order number, an e-mail, a barcode) and writes whatever
that key finds. So an import, or a form with "Match on", could update a row the
caller cannot see without ever mentioning it. Measured on beta before the fix:
a Technician scoped to three rows posted a one-row import keyed on a name
belonging to somebody else and got HTTP 200, `updated: [6]`, with that row's
contents replaced.

It is worse than the id hole for a reason that has nothing to do with severity
of access: an id has to be learned, while a key is the value a business already
publishes on invoices and labels. The AST gate cannot see this path and says so
in its own header, which is why the register carries it by hand.

THE THIRD ANSWER. `match_ids` had two: a list (possibly empty) and REFUSE. A
key that matches a row outside the boundary is neither, and collapsing it into
either is a different silent bug:
    read as "no match"  -> CREATE: a duplicate of a record the caller will
                           never see, so nobody reports it and the data forks
    read as "match"     -> UPDATE: somebody else's row, which is the bug itself
Hence OUT_OF_SCOPE, non-falsy like REFUSE so `if not matched: create` raises
instead of guessing.

WHAT IS DELIBERATELY NOT SCOPED: the PUBLIC form. No session means no role,
which means no boundary to be inside or outside of -- the same reading T1756
and T1757 gave the write side (the maintainer, 2026-09-19). It is written in the code at
the call site, not left to be inferred from silence.

Pure python: the boundary is injected, so no database and no tenant are needed
to pin the decision table.

Run: python3 backend/scripts/test_row_scope_upsert.py
"""
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

_STRICT = os.environ.get("EDABLO_STRICT_IMPORTS") == "1"

try:
    from backend import upsert as U
except Exception as e:                                  # noqa: BLE001
    print(f"{'FAIL' if _STRICT else 'SKIP'} test_row_scope_upsert: "
          f"backend import unavailable ({e})")
    sys.exit(1 if _STRICT else 0)

FAILS = []


def check(name, cond, detail=""):
    if cond:
        print(f"  ok   {name}")
    else:
        print(f"  FAIL {name} {detail}")
        FAILS.append(name)


print("the sentinel refuses to be read as a boolean, like REFUSE")
check("OUT_OF_SCOPE exists and is its own thing",
      U.OUT_OF_SCOPE is not U.REFUSE and repr(U.OUT_OF_SCOPE) == "<upsert.OUT_OF_SCOPE>")
raised = False
try:
    bool(U.OUT_OF_SCOPE)
except TypeError:
    raised = True
check("bool(OUT_OF_SCOPE) raises -- `if not matched: create` cannot slip through", raised)
check("and the message says which two branches it must not fall into",
      "duplicate" in str(U._OutOfScope.__doc__) and "somebody else" in str(U._OutOfScope.__doc__))

print()
print("_scoped: the decision table, with the boundary injected")
# visible=None means "no boundary here" -- NOT "nothing visible". The two read
# alike at a call site and mean opposite things.
check("no boundary -> the match is returned untouched",
      U._scoped([7], None) == [7])
check("no boundary, no match -> still no match",
      U._scoped([], None) == [])
check("matched INSIDE the boundary -> the match",
      U._scoped([3], {3, 4, 5}) == [3])
check("matched OUTSIDE -> OUT_OF_SCOPE",
      U._scoped([6], {3, 4, 5}) is U.OUT_OF_SCOPE)
check("no match at all, with a boundary -> [] (a plain create)",
      U._scoped([], {3, 4, 5}) == [])
check("an EMPTY boundary is not 'no boundary': a match is out of scope",
      U._scoped([3], set()) is U.OUT_OF_SCOPE)

print()
print("ANY match outside refuses -- narrowing to the visible one would be worse")
# If a key matched two rows and one is hidden, returning just the visible one
# updates a row while a second row silently holds the same key. That is the
# ambiguity the duplicate-key refusal already exists to prevent, reached from
# the other side.
check("one inside, one outside -> OUT_OF_SCOPE (not the inside one)",
      U._scoped([3, 6], {3, 4, 5}) is U.OUT_OF_SCOPE)
check("both inside -> both returned, and the caller's own duplicate check fires",
      U._scoped([3, 4], {3, 4, 5}) == [3, 4])

print()
print("visible_ids: no session means no boundary, and that is the PUBLIC form")
check("current=None -> None (no boundary), never an empty set",
      U.visible_ids(999, None) is None)
# The distinction matters: None passes everything through _scoped untouched,
# whereas set() would make EVERY match out of scope and break the public link.
check("...and None is what keeps the public form working, not what breaks it",
      U._scoped([6], U.visible_ids(999, None)) == [6])

print()
if FAILS:
    print(f"FAIL test_row_scope_upsert: {len(FAILS)} check(s) failed: {', '.join(FAILS)}")
    sys.exit(1)
print("PASS test_row_scope_upsert")
