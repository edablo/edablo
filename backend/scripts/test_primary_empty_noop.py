#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_primary_empty_noop.py -- T1229.
#
# The primary/required rule in validate._validate_field guards a TRANSITION
# ("must not be emptied"), but it used to be decided from the incoming value
# alone. So a write that repeated the empty primary a row ALREADY had was
# rejected -- meaning a state that legally exists in every table (Baserow leaves
# the primary blank on every new row) could not be written back through the API.
#
# Pure logic, no DB and no HTTP: a stub cursor answers the one SELECT the check
# makes. What is asserted is the ASYMMETRY, which is the whole design:
#   already empty + UPDATE -> passes (a no-op erases nothing)
#   has a value  + UPDATE -> still refused (erasing a name stays impossible)
#   CREATE                -> unchanged (no row to compare against)
#   read fails            -> still refused (the doubt goes to the guard)
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from backend import validate  # noqa: E402

PASS = 0
FAIL = 0


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok  {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}")


class Cur:
    """Stub cursor: returns one stored value, or raises to simulate a read error."""

    def __init__(self, stored, boom=False):
        self.stored = stored
        self.boom = boom
        self.calls = 0

    def execute(self, sql, params=None):
        self.calls += 1
        if self.boom:
            raise RuntimeError("connection lost")

    def fetchone(self):
        return (self.stored,)


def field(primary=True, required=False):
    return {"id": 11714, "model": "textfield", "primary": primary,
            "required": required, "neg": True}


def code(err):
    return err["code"] if err else None


print("T1229 -- empty write on an already-empty primary")

# The reported case: row 14 of the sandbox Projects table holds NULL in Name.
for stored in (None, "", "   "):
    cur = Cur(stored)
    check(f"UPDATE repeating the empty primary passes (stored={stored!r})",
          validate._validate_field(cur, field(), None, 938, 14) is None)
    check(f"  and it actually consulted the row (stored={stored!r})", cur.calls == 1)

# The guard itself must be untouched: a named row still cannot be un-named.
cur = Cur("Mixer 02")
check("UPDATE that would erase an existing name is still refused",
      code(validate._validate_field(cur, field(), None, 938, 14)) == "required")
check("empty string is refused the same way as null",
      code(validate._validate_field(Cur("Mixer 02"), field(), "", 938, 14)) == "required")

# CREATE has no row to compare with -- behaviour must not drift.
cur = Cur(None)
check("CREATE with an explicitly empty primary is unchanged (still refused)",
      code(validate._validate_field(cur, field(), None, 938, None)) == "required")
check("  and it did NOT run a lookup with no row_id", cur.calls == 0)

# field_meta `required` rides the same branch and gets the same treatment.
check("a field_meta-required field passes when it is already empty",
      validate._validate_field(Cur(None), field(primary=False, required=True), None, 938, 14) is None)
check("a field_meta-required field is still refused when it holds a value",
      code(validate._validate_field(Cur("x"), field(primary=False, required=True), None, 938, 14)) == "required")

# Fail direction: a blocked no-op is a nuisance, a lost name is data loss.
check("a read error keeps the guard UP",
      code(validate._validate_field(Cur(None, boom=True), field(), None, 938, 14)) == "required")

# Ordinary fields were never in scope.
check("clearing a plain field is allowed as before",
      validate._validate_field(Cur("x"), field(primary=False), None, 938, 14) is None)

print(f"\n{'FAIL' if FAIL else 'PASS'}: {PASS} passed, {FAIL} failed")
sys.exit(1 if FAIL else 0)
