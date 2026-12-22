#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# T140 S1 regression: uniform SQL-identifier coercion helper (tbl/rel/col).
# Headless & DB-free: pure string-building functions, no connection needed.
# Auto-discovered by edablo-build-ok (backend/scripts/test_*.py).
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from fastapi import HTTPException  # noqa: E402
from backend import sql_ident as sid  # noqa: E402

FAILS = []


def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        FAILS.append(label)


# ── happy path: int-typed / numeric-string ids build the right name ──
check("tbl(123) == database_table_123", sid.tbl(123) == "database_table_123")
check("tbl('456') coerces string digits", sid.tbl("456") == "database_table_456")
check("rel(45) == database_relation_45", sid.rel(45) == "database_relation_45")
check("rel('45') coerces string digits", sid.rel("45") == "database_relation_45")
check("col(6789) == field_6789", sid.col(6789) == "field_6789")
check("col('6789') coerces string digits", sid.col("6789") == "field_6789")

# bool is an int subclass in Python -- make sure it still coerces sanely
check("tbl(True) == database_table_1", sid.tbl(True) == "database_table_1")


# ── guard: non-numeric / injection-shaped input -> HTTPException 422 ──
def _expect_422(fn, *args):
    try:
        fn(*args)
        return False
    except HTTPException as e:
        return e.status_code == 422
    # silent-ok: the question is "did it raise a 422"; anything else is a truthful no
    except Exception:
        return False


check("tbl('1;DROP') -> 422", _expect_422(sid.tbl, "1;DROP"))
check("tbl('1 OR 1=1') -> 422", _expect_422(sid.tbl, "1 OR 1=1"))
check("tbl(None) -> 422", _expect_422(sid.tbl, None))
check("tbl('') -> 422", _expect_422(sid.tbl, ""))
check("tbl('abc') -> 422", _expect_422(sid.tbl, "abc"))
check("tbl('1.5') -> 422 (int() rejects a fractional STRING)",
      _expect_422(sid.tbl, "1.5"))
check("rel('1;DROP') -> 422", _expect_422(sid.rel, "1;DROP"))
check("col('1;DROP') -> 422", _expect_422(sid.col, "1;DROP"))
check("tbl([1]) -> 422 (no exotic type falls through)", _expect_422(sid.tbl, [1]))

# a fractional float id truncates silently -- documenting existing int()
# semantics (not a new behaviour introduced by this helper); no known call
# site ever passes a float id, but the truncation is worth pinning down.
check("tbl(1.5) == database_table_1 (int()-native float truncation)",
      sid.tbl(1.5) == "database_table_1")

# ── summary ──────────────────────────────────────────────────────
print(f"\n{len(FAILS)} failures")
if FAILS:
    sys.exit(1)
print("ALL PASS")
