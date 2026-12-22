#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2432: a multi-select field's default (int8[] in Baserow) must travel as a
LIST in every REST body a structure restore or its Undo sends.

Measured on beta 2026-12-17 (sandbox, own tables): restore -> Undo of a renamed
multi-select field answered `Baserow 400 multiple_select_default: Expected a
list of items but got type "str"`, so the rename was never taken back. The
parameter was read through str() and stored as "[]"."""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from backend import schema_restore as sr  # noqa: E402

FAIL = 0


def chk(name, cond, detail=""):
    global FAIL
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else "  " + repr(detail)))
    FAIL += 0 if cond else 1


chk("an ARRAY column reads as a list", sr._jsonable([]) == [] and sr._jsonable([3, 4]) == [3, 4],
    sr._jsonable([3, 4]))
chk("scalars unchanged", sr._jsonable("x") == "x" and sr._jsonable(5) == 5 and sr._jsonable(None) is None)

row = {"point_name": "Tags", "point_options": [{"id": 1, "value": "X", "color": "blue"}]}
body = sr._payload_for(row, {"multiple_select_default": [], "x": None}, "multiple_select")
chk("restore body: default is a list, None dropped",
    body.get("multiple_select_default") == [] and "x" not in body, body)

# an undo entry written BEFORE the fix carries the text form
old_before = {"name": "Tagi", "type": "multiple_select", "multiple_select_default": "[]",
              "single_select_default": None}
rb = sr._rest_params(old_before)
chk("undo of an OLD entry: '[]' becomes []", rb.get("multiple_select_default") == [], rb)
chk("undo of an OLD entry: '[8518, 8519]' becomes a list",
    sr._rest_params({"multiple_select_default": "[8518, 8519]"}).get("multiple_select_default") == [8518, 8519])
chk("undo: None dropped, name kept", "single_select_default" not in rb and rb.get("name") == "Tagi", rb)
chk("a text param that is not a default is left alone",
    sr._rest_params({"date_format": "[EU]"}).get("date_format") == "[EU]")

print("FAILED %d" % FAIL if FAIL else "PASS test_schema_restore_array_param")
sys.exit(1 if FAIL else 0)
