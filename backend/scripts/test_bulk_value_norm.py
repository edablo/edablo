#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T827: pure-function regression tests for the multi-value write-shape
normalizer in backend/validate.py -- _ms_split (greedy multi-select string
segmentation against the known option set) and _normalize_write_value
(multi-select string -> value list, collaborators -> [{'id'}], link dicts ->
[ids]). No DB, no Baserow: these run everywhere, CI included."""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
try:
    from backend.validate import _ms_split, _normalize_write_value
except ImportError:  # script-style run (T801 dual-life import)
    sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
    from validate import _ms_split, _normalize_write_value

FAILS = []


def check(name, got, want):
    if got != want:
        FAILS.append(f"{name}: got {got!r}, want {want!r}")
        print(f"FAIL {name}: got {got!r}, want {want!r}")
    else:
        print(f"ok   {name}")


# -- _ms_split ----------------------------------------------------------------
check("split basic", _ms_split("A, B", ["A", "B"]), ["A", "B"])
check("split no-space", _ms_split("A,B", ["A", "B"]), ["A", "B"])
check("split single", _ms_split("A", ["A", "B"]), ["A"])
check("split empty", _ms_split("", ["A"]), [])
check("split none-ish", _ms_split("   ", ["A"]), [])
check("split unknown -> None", _ms_split("X, Y", ["A", "B"]), None)
check("split partial-unknown -> None", _ms_split("A, X", ["A", "B"]), None)
# option values may THEMSELVES contain commas -- longest match must win
check("split comma-in-option", _ms_split("A, B", ["A, B", "A", "B"]), ["A, B"])
check("split mixed comma-option", _ms_split("A, B, C", ["A, B", "C", "A", "B"]), ["A, B", "C"])
# prefix trap: 'A' is a prefix of 'AB' -- boundary check must reject mid-token
check("split prefix boundary", _ms_split("AB", ["A", "AB"]), ["AB"])
check("split duplicate values", _ms_split("A, A", ["A"]), ["A", "A"])

# -- _normalize_write_value ---------------------------------------------------
MS = {"model": "multipleselectfield", "option_values": ["A", "B"]}
check("norm ms string", _normalize_write_value(MS, "A, B"), ["A", "B"])
check("norm ms unsegmentable stays", _normalize_write_value(MS, "A, X"), "A, X")
check("norm ms list passthrough", _normalize_write_value(MS, ["A"]), ["A"])
check("norm ms empty string -> []", _normalize_write_value(MS, ""), [])

CO = {"model": "multiplecollaboratorsfield"}
check("norm collab strips extras",
      _normalize_write_value(CO, [{"id": 5, "name": "X", "email": "x@y"}]),
      [{"id": 5}])
check("norm collab bare id wrapped", _normalize_write_value(CO, [7]), [{"id": 7}])
check("norm collab mixed", _normalize_write_value(CO, [{"id": 1}, 2]), [{"id": 1}, {"id": 2}])
_bad = [{"name": "no-id"}]
check("norm collab unknown shape stays", _normalize_write_value(CO, _bad), _bad)

LN = {"model": "linkrowfield"}
check("norm link dicts -> ids", _normalize_write_value(LN, [{"id": 3, "value": "r"}, 4]), [3, 4])
_ids = [1, 2]
check("norm link plain ids untouched", _normalize_write_value(LN, _ids), _ids)
_nid = [{"value": "no-id"}]
check("norm link dict without id stays", _normalize_write_value(LN, _nid), _nid)

TX = {"model": "textfield"}
check("norm other model untouched", _normalize_write_value(TX, "A, B"), "A, B")
check("norm text blank untouched (only dates clear)", _normalize_write_value(TX, "  "), "  ")

# -- T2063: date strings Baserow refuses ("Date has wrong format") -------------
DT = {"model": "datefield", "include_time": False}
check("norm date empty string -> None (clear)", _normalize_write_value(DT, ""), None)
check("norm date whitespace -> None (clear)", _normalize_write_value(DT, "  "), None)
check("norm date trailing space trimmed", _normalize_write_value(DT, "2026-10-30 "), "2026-10-30")
_d = "2026-10-30"
check("norm date clean value is the SAME object", _normalize_write_value(DT, _d) is _d, True)
check("norm date None untouched", _normalize_write_value(DT, None), None)

try:
    from backend.validate import _parse_date
except ImportError:
    from validate import _parse_date
# Every 'False' below was measured on beta 2026-10-27 as a Baserow 422 that the
# old s[:10] check let through.
check("date-only: plain day ok", _parse_date("2026-10-30", False), True)
check("date-only: full ISO datetime refused", _parse_date("2026-10-30T09:41:00.000Z", False), False)
check("date-only: date + time with space refused", _parse_date("2026-10-30 09:41", False), False)
check("date-only: unpadded year refused", _parse_date("202-10-30", False), False)
check("date-only: day that does not exist refused", _parse_date("2026-09-31", False), False)
check("date-only: unpadded month refused", _parse_date("2026-1-30", False), False)
check("datetime: full ISO still ok", _parse_date("2026-10-30T09:41:00.000Z", True), True)
check("datetime: plain day still ok", _parse_date("2026-10-30", True), True)

if FAILS:
    print(f"\n{len(FAILS)} FAILED")
    sys.exit(1)
print("\nALL OK")
