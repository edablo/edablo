#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_import_match.py -- T2433.

The verdicts an import with a key column gives on a whole file, run for real
with the two database reads stubbed. Exit 0 = all pass.
"""
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
from fastapi import HTTPException   # noqa: E402
from backend import import_match as M, upsert as U   # noqa: E402

fails = 0


def check(name, ok, detail=""):
    global fails
    print(("  ok   " if ok else "  FAIL ") + name + ("" if ok else f" -- {detail}"))
    fails += 0 if ok else 1


def refusal(fn, *a, **kw):
    try:
        fn(*a, **kw)
    except HTTPException as e:
        return e.status_code, str(e.detail)
    return None, ""


check("no mode means upsert", M.norm_mode(None, True) == "upsert")
check("an unknown mode is refused", refusal(M.norm_mode, "merge", True)[0] == 422)
for m in ("update", "create"):
    check(f"{m} without a key is refused, not read as append", refusal(M.norm_mode, m, False)[0] == 422)
check("update skips what did not match", M.skips("update", None) and not M.skips("update", [1]))
check("create skips what matched", M.skips("create", [1]) and not M.skips("create", None))
check("upsert skips nothing", not M.skips("upsert", [1]) and not M.skips("upsert", None))

check("fold joins ABC-1 and abc-1", U.norm_value("textfield", "ABC-1", True) == U.norm_value("textfield", "abc-1", True))
check("CONTROL without fold they differ", U.norm_value("textfield", "ABC-1") != U.norm_value("textfield", "abc-1"))
check("fold reaches letters outside ASCII", U.norm_value("textfield", "\u0141\u00dc", True) == "\u0142\u00fc")
check("a blank key never matches, folded or not", U.norm_value("textfield", "  ", True) is None)

FLD = {"fid": 7, "id": 7, "model": "textfield", "title": "Nr"}
table = {}
U.resolve_key_field = lambda tid, fid: FLD
U.match_ids_bulk = lambda tid, fld, values, current=None, fold=False: {
    k: v for k, v in table.items() if k in {U.norm_value("textfield", x, fold) for x in values}}

st, msg = refusal(M.preflight, 1, "field_7", {}, values=["A", "B", "A"], numbers=[2, 3, 9])
check("a repeated key names the SHEET rows", st == 422 and "rows 2 and 9" in msg, msg)
st, msg = refusal(M.preflight, 1, "field_7", {}, values=["A", "a"], fold=True)
check("with fold, A and a in one file repeat each other", st == 422, msg)
check("CONTROL with case they do not", refusal(M.preflight, 1, "field_7", {}, values=["A", "a"])[0] is None)

table.update({"a": [11], "dup": [12, 13]})
fld, found, values = M.preflight(1, "field_7", {}, rows=[{"Nr": "A"}, {"Nr": "new"}, {}], fold=True)
check("rows and bare values read alike; a miss and a blank are None",
      M.matched_ids(fld, found, values, True) == [11, None, None])
fld, found, values = M.preflight(1, "field_7", {}, values=["dup"])
check("a key the table holds twice is named", "dup" in (M.ambiguity(found, "Nr") or ""))
check("CONTROL a single match is not ambiguous", M.ambiguity({"a": [11]}, "Nr") is None)
table["hid"] = U.OUT_OF_SCOPE
st, msg = refusal(M.preflight, 1, "field_7", {}, values=["hid"])
check("a key on a row the caller may not see refuses the file", st == 422 and "outside the rows" in msg, msg)

print("PASS" if not fails else f"FAIL: {fails}")
sys.exit(1 if fails else 0)
