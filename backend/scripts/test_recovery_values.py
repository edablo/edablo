#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2693: file and select values of a recovery sandbox edit are checked like a row write.

Run: python3 backend/scripts/test_recovery_values.py   (no database, no network)
"""
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from backend import recovery_values as RV  # noqa: E402

FAILS = []


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or detail is None else "  -> %r" % (detail,)))
    if not cond:
        FAILS.append(name)


class Cur:
    cell = [{"name": "held.pdf"}]

    def execute(self, *a):
        pass

    def fetchone(self):
        return (self.cell,)


RV.field_catalog = lambda cur, tid: [(1, "Files", "filefield"), (2, "Status", "singleselectfield"), (3, "N", "textfield")]
RV.select_options = lambda cur, fid: [(7, "Open", "blue")]
RV._fcg.check = lambda cur, tid, row, tenant, current, cells: (
    {k: 1 for k, (_f, v) in cells.items() if any(i["name"] != "mine.pdf" for i in v)})


def run(values, row=5):
    try:
        return RV.checked(Cur(), "snap", "database_table_1", 1, row, values, "t", {})
    except ValueError as e:
        return str(e)


check("a file the workspace may not read is refused", run({"1": '[{"name": "other.pdf"}]'}) == RV.NO_FILE)
check("...also written as bare names", run({"1": "held.pdf,other.pdf"}) == RV.NO_FILE)
check("...also on a new row", run({"1": [{"name": "held.pdf"}]}, row=None) == RV.NO_FILE)
check("what the cell holds stays", json.loads(run({"1": "held.pdf"})["1"]) == [{"name": "held.pdf"}])
check("an own file passes", json.loads(run({"1": [{"name": "mine.pdf"}]})["1"]) == [{"name": "mine.pdf"}])
check("a foreign option is refused", run({"2": "8"}, row=None) == RV.NO_OPTION)
check("an option of the field passes", run({"2": "7"}) == {"2": "7"})
check("other values pass untouched", run({"3": "text"}) == {"3": "text"})

if FAILS:
    sys.exit(1)
print("all passed")
