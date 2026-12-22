#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_search_one_connection.py -- T2435 point 6.

global_search held a pool connection while asking field_role_blocked_cols, which
may take a second one: with the pool nearly full, concurrent searches each held
one slot and waited for another (the T2269 deadlock shape). The role check now
runs before the connection is taken.

Run: python3 backend/scripts/test_search_one_connection.py
"""
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "backend"))

from backend import router_search as RS  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(f"  {'ok  ' if cond else 'FAIL'} {name} {'' if cond else detail}")
    if not cond:
        FAILS.append(name)


OPEN = {"n": 0, "max_during_role_check": 0}


class Cur:
    def execute(self, *a):
        pass

    def fetchall(self):
        return []


class Conn:
    def __init__(self):
        OPEN["n"] += 1

    def cursor(self):
        return Cur()

    def close(self):
        OPEN["n"] -= 1


def blocked(tid, roles, tenant):
    OPEN["max_during_role_check"] = max(OPEN["max_during_role_check"], OPEN["n"])
    return {"field_2"} if tid == 2 else set()


searched = []
RS.tenant_app_ids = lambda t: [1]
RS._load_schema = lambda app_ids: [
    {"table_id": 1, "table_name": "A", "primary_col": "field_1", "base_id": 1, "base_label": "b"},
    {"table_id": 2, "table_name": "B", "primary_col": "field_2", "base_id": 1, "base_label": "b"}]
RS._resolve_display_cols = lambda app_ids, tenant: {}
RS.reachable_tables = lambda user: None
RS.tenant_identity_table_id = lambda t: None
RS.gate_roles = lambda u: ["role1"]
RS.field_role_blocked_cols = blocked
RS.pg_connect = Conn
RS.row_scope_id_clause = lambda cur, tid, user: ("", ())
RS._search_one = lambda cur, tid, col, term, a="", b=(): searched.append(tid) or [{"id": 1}]
import backend.platform_tables as PT  # noqa: E402
PT.private_table_ids = lambda t: set()

print("test_search_one_connection")
RS.global_search(q="abc", _user={"tenant_id": "t", "user": {"roles": ["role1"]}})
check("the role check runs while this request holds NO pool connection",
      OPEN["max_during_role_check"] == 0, OPEN)
check("a table whose label column is blocked is still skipped", searched == [1], searched)
check("the connection is returned", OPEN["n"] == 0, OPEN)

if FAILS:
    print(f"FAIL test_search_one_connection: {len(FAILS)} failed")
    sys.exit(1)
print("PASS test_search_one_connection")
