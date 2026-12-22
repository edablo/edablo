#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_number_format.py -- T1183 headless checks.
#
# backend/number_format.py is the ONE reader of a field's number format, shared
# by the chart axes/tooltip, the pivot's metric cells and -- since T1188 -- the
# CSV/XLSX/PDF export and the StatTile. Two of its rules were each paid for by
# shipping them wrong once (T1031 S16 and S17), so they are guarded here rather
# than left to the next reader's memory. Pure logic: the SQL side runs against a
# fake cursor, no database and no uvicorn.
#
# The T1188 block at the bottom guards the OTHER half of that consolidation: the
# two consumers that speak their own vocabulary must keep speaking it, and the
# export's two boundary rules (drop plain columns, strip affixes) must NOT have
# leaked into the shared reader -- pushing either one down would silently demote
# a real number in XLSX to text, or strip a suffix the chart wants raw.
#   python3 backend/scripts/test_number_format.py
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from backend.number_format import fetch_number_formats, format_for_agg  # noqa: E402

PASS = 0
FAIL = 0


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ok  " + name)
    else:
        FAIL += 1
        print("FAIL  " + name)


class FakeCursor:
    """Answers the two queries by table name and records what it was asked."""

    def __init__(self, number_rows=(), formula_rows=()):
        self.number_rows = list(number_rows)
        self.formula_rows = list(formula_rows)
        self.queries = []
        self._result = []

    def execute(self, sql, params=None):
        self.queries.append((sql, params))
        if "database_numberfield" in sql:
            wanted = set(params[0])
            self._result = [r for r in self.number_rows if r[0] in wanted]
        elif "database_formulafield" in sql:
            wanted = set(params[0])
            self._result = [r for r in self.formula_rows if r[0] in wanted]
        else:  # pragma: no cover - the module issues no other query
            raise AssertionError("unexpected query: " + sql)

    def fetchall(self):
        return self._result


EUR = (8582, 2, "SPACE_COMMA", "", "EUR")          # "Cena sprzedaży", northwind table 857
HOURS = (9101, 1, "SPACE_COMMA", "", "h")          # a rollup: formula field, T1031 S16

print("=== fetch_number_formats ===")
cur = FakeCursor(number_rows=[EUR])
got = fetch_number_formats(cur, [8582])
check("native number field", got == {8582: {"decimals": 2, "separator": "SPACE_COMMA", "prefix": "", "suffix": "EUR"}})
check("one query when nothing is missing", len(cur.queries) == 1)

cur = FakeCursor(number_rows=[EUR], formula_rows=[HOURS])
got = fetch_number_formats(cur, [8582, 9101])
check("T1031 S16: a rollup keeps its unit", got.get(9101, {}).get("suffix") == "h")
check("the formula query asks only for the ids the first one missed", cur.queries[1][1][0] == [9101])

cur = FakeCursor()
check("no ids -> no query at all", fetch_number_formats(cur, []) == {} and cur.queries == [])
check("falsy ids are dropped", fetch_number_formats(cur, [None, 0, ""]) == {} and cur.queries == [])
cur = FakeCursor(number_rows=[EUR])
check("a field with no number format is absent, not defaulted", fetch_number_formats(cur, [7]) == {})
cur = FakeCursor(number_rows=[(1, None, None, None, None)])
check("NULL columns read as empty, not None", fetch_number_formats(cur, [1])[1]
      == {"decimals": 0, "separator": "", "prefix": "", "suffix": ""})

print("=== format_for_agg ===")
fmt = {"decimals": 2, "separator": "SPACE_COMMA", "prefix": "", "suffix": "EUR"}
check("sum inherits the field's format", format_for_agg(fmt, "sum") == fmt)
check("min/max inherit too", format_for_agg(fmt, "max") == fmt)
# T1031 S17: twelve records are not twelve EUR.
check("count inherits nothing", format_for_agg(fmt, "count") is None)
check("distinct inherits nothing", format_for_agg(fmt, "distinct") is None)
check("count_distinct inherits nothing", format_for_agg(fmt, "count_distinct") is None)
check("agg case is ignored", format_for_agg(fmt, "COUNT") is None)
check("no field format -> nothing to inherit", format_for_agg(None, "sum") is None)
# T1031 S8: averaging a 0-decimal field must not round the answer away.
check("avg widens to 2 decimals", format_for_agg({"decimals": 0, "separator": "", "prefix": "", "suffix": ""}, "avg")["decimals"] == 2)
check("median widens to 2 decimals", format_for_agg({"decimals": 0, "separator": "", "prefix": "", "suffix": ""}, "median")["decimals"] == 2)
check("avg never NARROWS a 3-decimal field", format_for_agg({"decimals": 3, "separator": "", "prefix": "", "suffix": ""}, "avg")["decimals"] == 3)
out = format_for_agg(fmt, "avg")
out["decimals"] = 99
check("the caller gets a copy, not the shared map's row", fmt["decimals"] == 2)

print("=== T1188: export boundary (router_export._number_field_fmts) ===")
# The export wraps the shared read in its own policy. Both rules below live at
# THIS boundary on purpose; the assertions state why.
import backend.router_export as rx  # noqa: E402


class FakeConn:
    def __init__(self, cur):
        self._cur = cur
        self.closed = False

    def cursor(self):
        return self._cur

    def close(self):
        self.closed = True


def _with_cursor(module, cur):
    """Point a module's pg_connect at a FakeCursor for one call."""
    module.pg_connect = lambda: FakeConn(cur)


PLAIN = (5000, 0, "NONE", "", "")                  # nothing to render
UNTRIMMED = (5001, 0, "NONE", "", "  h  ")         # Baserow does not always trim
FORMULA_EUR = (5002, 2, "SPACE_COMMA", "", "EUR")  # a rollup/lookup: formula table

cur = FakeCursor(number_rows=[EUR, PLAIN, UNTRIMMED], formula_rows=[FORMULA_EUR])
_with_cursor(rx, cur)
got = rx._number_field_fmts([8582, 5000, 5001, 5002])
check("T1188: a numeric FORMULA field now reaches the export", got.get(5002) == ("", "EUR", 2, "SPACE_COMMA"))
check("T1188: a native number field is unaffected", got.get(8582) == ("", "EUR", 2, "SPACE_COMMA"))
check("export policy: a plain column is dropped (stays a real number in XLSX)", 5000 not in got)
check("export policy: affixes are stripped ('8  h' would be wrong)", got.get(5001) == ("", "h", 0, "NONE"))
check("export uppercases the separator (its own vocabulary)", got[8582][3] == "SPACE_COMMA")

cur = FakeCursor()
_with_cursor(rx, cur)
check("no columns -> no query, and no connection opened", rx._number_field_fmts([]) == {} and cur.queries == [])

# The rules above must NOT have been pushed down into the shared reader.
cur = FakeCursor(number_rows=[PLAIN, UNTRIMMED])
shared = fetch_number_formats(cur, [5000, 5001])
check("shared reader still returns a plain column (chart/pivot want it)", 5000 in shared)
check("shared reader returns the affix RAW, untrimmed", shared[5001]["suffix"] == "  h  ")

print("=== T1188: StatTile boundary (router_stat._fetch_number_field_meta) ===")
import backend.router_stat as rs  # noqa: E402

cur = FakeCursor(number_rows=[EUR])
_with_cursor(rs, cur)
meta = rs._fetch_number_field_meta(8582)
check("stat keeps its own key name (decimalPlaces, not decimals)", meta == {
    "prefix": "", "suffix": "EUR", "decimalPlaces": 2, "separator": "space_comma"})

cur = FakeCursor(formula_rows=[HOURS])
_with_cursor(rs, cur)
check("stat reads a rollup's unit through the shared reader", (rs._fetch_number_field_meta(9101) or {}).get("suffix") == "h")

cur = FakeCursor(number_rows=[(6000, 0, "WEIRD_TOKEN", "", "")])
_with_cursor(rs, cur)
check("stat maps an unknown separator to no_formatting, as before", (rs._fetch_number_field_meta(6000) or {}).get("separator") == "no_formatting")

cur = FakeCursor()
_with_cursor(rs, cur)
check("a field with no number format -> None, never a made-up default", rs._fetch_number_field_meta(7) is None)

print("")
print("passed %d, failed %d" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
