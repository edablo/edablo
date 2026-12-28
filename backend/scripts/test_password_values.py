#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2693: a Password column is never handed out, compared or sorted by -- only whether it is set.

Run: python3 backend/scripts/test_password_values.py   (no database, no network)
"""
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from backend import filters_sql as F  # noqa: E402
from backend.row_sort import order_by_sql  # noqa: E402
from backend.schema_lookup import HIDDEN_VALUE, masked, secret_cols  # noqa: E402

FAILS = []
ROWS = [(1, "Name", "textfield"), (2, "Key", "passwordfield")]


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or detail is None else "  -> %r" % (detail,)))
    if not cond:
        FAILS.append(name)


check("a set value is not handed out", masked("passwordfield", "pbkdf2$abc") == HIDDEN_VALUE)
check("an empty one stays empty", masked("passwordfield", None) is None and masked("passwordfield", "") == "")
check("other fields are untouched", masked("textfield", "abc") == "abc")
check("the secret columns of a table", secret_cols(ROWS) == {"field_2"})

for op in ("contains", "eq", "higher_than"):
    dropped = []
    sql, params = F._build_where_from_br_filters(
        None, 1, json.dumps({"filter_type": "AND", "filters": [{"field": "field_2", "type": op, "value": "a"}]}),
        ROWS, dropped=dropped)
    check("%s on a password compares nothing, and says so" % op, "field_2" not in sql and len(dropped) == 1, (sql, dropped))
sql, _ = F._build_where_from_br_filters(
    None, 1, json.dumps({"filter_type": "AND", "filters": [{"field": "field_2", "type": "not_empty"}]}), ROWS)
check("'is not empty' still works", "field_2" in sql, sql)
check("a sort on it is skipped", "field_2" not in order_by_sql("field_2,-field_1", ROWS, set()))

if FAILS:
    sys.exit(1)
print("all passed")
