#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_row_sort.py -- T1841: ORDER BY builder for the data endpoint.
# Pure logic, no DB:  python3 backend/scripts/test_row_sort.py
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402

from backend.row_sort import order_by_sql, DEFAULT  # noqa: E402

FAIL = 0


def check(name, cond):
    global FAIL
    print(("  ok  " if cond else "FAIL  ") + name)
    FAIL += 0 if cond else 1


def status(fn):
    try:
        fn()
    except HTTPException as e:
        return e.status_code
    return None


ROWS = [(1, "Name", "textfield"), (2, "Data", "datefield"), (3, "Link", "linkrowfield"),
        (4, "Tags", "multipleselectfield"), (5, "Secret", "numberfield")]

check("empty -> legacy order", order_by_sql("", ROWS, set()) == DEFAULT)
check("desc date + id tiebreak",
      order_by_sql("-field_2", ROWS, set()) == ' ORDER BY t."field_2" DESC NULLS LAST, t.id ASC')
check("explicit id kept once",
      order_by_sql("field_1,-id", ROWS, set()) == ' ORDER BY t."field_1" ASC NULLS LAST, t.id DESC')
check("id only", order_by_sql("-id", ROWS, set()) == " ORDER BY t.id DESC")
check("link refused 400", status(lambda: order_by_sql("field_3", ROWS, set())) == 400)
check("multiselect refused 400", status(lambda: order_by_sql("field_4", ROWS, set())) == 400)
check("unknown field 400", status(lambda: order_by_sql("field_99", ROWS, set())) == 400)
check("blocked field 403", status(lambda: order_by_sql("field_5", ROWS, {"field_5"})) == 403)
check("injection refused 400", status(lambda: order_by_sql('field_1"; DROP', ROWS, set())) == 400)
check("max 3 keys", order_by_sql("field_1,field_2,field_5,-id", ROWS, set()).count("NULLS LAST") == 3)
print("FAILED" if FAIL else "all passed")
sys.exit(1 if FAIL else 0)
