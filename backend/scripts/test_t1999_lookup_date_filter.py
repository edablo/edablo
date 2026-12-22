#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_t1999_lookup_date_filter.py
T1999 regression guard, pure python (a fake cursor answers formula_type only).

1. A lookup of dates reports uidt FormulaDate. Its date conditions must compile
   ELEMENT-WISE over the jsonb array -- never `DATE("field_N")`, which on a jsonb
   column is `function date(jsonb) does not exist` (GlitchTip 130, a 500).
   Covered for a native lookupfield AND a formula whose result type is `array`
   (the conditional lookup), and the scalar FormulaDate control stays scalar.
2. A condition the compiler cannot build is reported through `dropped`, so the
   data endpoint can answer an API caller 422 instead of a silently wider list.
Exit 0 = all pass.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from backend.filters_sql import _build_where_from_br_filters  # noqa: E402

PASS = 0
FAIL = 0


def chk(label, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("PASS  " + label)
    else:
        FAIL += 1
        print("FAIL  " + label + "  " + str(detail))


FORMULA_TYPES = {202: "array", 203: "date"}


class Cur:
    """Answers `SELECT formula_type ... WHERE field_ptr_id=%s` and nothing else."""

    def __init__(self):
        self._r = None

    def execute(self, sql, params=()):
        if "database_formulafield" not in sql:
            raise AssertionError("unexpected query: " + sql[:60])
        ft = FORMULA_TYPES.get(int(params[0]))
        self._r = (ft, None) if ft else None

    def fetchone(self):
        return self._r


FIELD_ROWS = [
    (201, "Invoice dates", "lookupfield"),     # native lookup of a date
    (202, "Cond dates", "formulafield"),       # conditional lookup -> array formula
    (203, "Due", "formulafield"),              # scalar date formula (control)
    (204, "Done", "booleanfield"),
]


def build(*conds, dropped=None):
    payload = json.dumps({"filter_type": "AND", "filters": list(conds), "groups": []})
    return _build_where_from_br_filters(Cur(), 900, payload, FIELD_ROWS, dropped=dropped)


def leaf(field, op, value="", uidt="FormulaDate"):
    return {"field": field, "type": op, "value": value, "fieldUidt": uidt}


# ── 1. lookup of dates: element-wise, never DATE(jsonb) ──────────
for fid in (201, 202):
    col = '"field_%d"' % fid
    sql, params = build(leaf("field_%d" % fid, "date_is_within", "days_ago::365"))
    chk("f%d date_is_within token -> EXISTS over elements" % fid,
        "jsonb_array_elements" in sql and "EXISTS" in sql, sql)
    chk("f%d date_is_within: no DATE(col) on the jsonb column" % fid,
        ("DATE(%s)" % col) not in sql, sql)
    chk("f%d date_is_within: two ISO edges" % fid,
        len(params) == 2 and all(len(p) == 10 for p in params), params)

    sql, params = build(leaf("field_%d" % fid, "gte", "2026-01-01"))
    chk("f%d gte resolved day -> element >= day" % fid,
        "EXISTS" in sql and ">= %s" in sql and params == ["2026-01-01"], (sql, params))

    sql, params = build(leaf("field_%d" % fid, "neq", "2026-01-01"))
    chk("f%d neq -> NOT EXISTS element = day" % fid,
        "NOT EXISTS" in sql and "= %s" in sql, sql)

    sql, params = build(leaf("field_%d" % fid, "date_is_not", "today"))
    chk("f%d date_is_not -> NOT EXISTS" % fid, "NOT EXISTS" in sql, sql)

    sql, params = build(leaf("field_%d" % fid, "empty"))
    chk("f%d empty -> array length (lookup registry still reached)" % fid,
        "jsonb_array_length" in sql, sql)

# A lookup with fieldUidt Lookup keeps the pre-T1999 route (has_date_*).
sql, params = build(leaf("field_201", "has_date_after", "2026-01-01|2026-01-01", uidt="Lookup"))
chk("lookup has_date_after still compiles", "EXISTS" in sql and params == ["2026-01-01"], (sql, params))

# Control: a SCALAR date formula keeps the plain date arm.
sql, params = build(leaf("field_203", "gte", "2026-01-01"))
chk("scalar FormulaDate keeps DATE(col)", 'DATE("field_203") >= %s' in sql, sql)

# ── 2. dropped conditions are reported ───────────────────────────
dropped = []
# T2040: `neq` on a checkbox got its arm (it was a real gap, GlitchTip
# EDABLO-BACKEND-40/41), so the control is a text operator on a checkbox --
# `like` has no boolean arm and never will.
sql, params = build(leaf("field_204", "like", "tru", uidt="Checkbox"), dropped=dropped)
chk("Checkbox like is dropped (no builder)", sql == "", sql)
chk("...and reported with field + operator",
    len(dropped) == 1 and dropped[0]["field"] == "field_204" and dropped[0]["operator"] == "like",
    dropped)

dropped = []
build(leaf("field_999", "eq", "x", uidt="SingleLineText"), dropped=dropped)
chk("unknown field is reported", len(dropped) == 1 and dropped[0]["reason"] == "unknown field", dropped)

dropped = []
build(leaf("field_201", "gte", "2026-01-01"), dropped=dropped)
chk("a compiled condition reports nothing", dropped == [], dropped)

print("\n%d passed, %d failed" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
