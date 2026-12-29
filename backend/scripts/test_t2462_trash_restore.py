#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2462 R2-05: the row rule and the delete right are asked BEFORE a trash restore
(second Gemini audit, 2026-12-18). No database: fakes in memory.

Run: python3 backend/scripts/test_t2462_trash_restore.py
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
os.environ.setdefault("SESSION_FILE", os.path.join(os.path.dirname(__file__), "_t2462_never_written.json"))

from fastapi import HTTPException  # noqa: E402

FAILED = []


def check(name, got, want):
    print(("  ok  " if got == want else "  FAIL ") + name + ("" if got == want else ": got %r, want %r" % (got, want)))
    if got != want:
        FAILED.append(name)


def call(fn, *a, **k):
    try:
        res = fn(*a, **k)
        if asyncio.iscoroutine(res):
            res = asyncio.run(res)
        return 200, res
    except HTTPException as e:
        return e.status_code, e.detail


ROLE1 = {"user": {"role": "role1", "roles": ["role1"]}, "role": "role1", "tenant_id": "sandbox",
         "session": {"login": "a@example.com"}}
OWNER = {"user": {"role": "owner", "roles": ["owner"]}, "role": "owner", "tenant_id": "sandbox",
         "session": {"login": "o@example.com"}}

print("R2-05 trash restore")
from backend import router_trash_api as T  # noqa: E402
from backend import deleted_rows as D  # noqa: E402
from backend import row_access as RA  # noqa: E402
from backend import row_scope as RS  # noqa: E402

BR, SQL = [], []
STATE = {"in_scope": True, "may_delete": True, "frag": ' AND ("field_1" = %s)'}


class Cur:
    """T2629: judge() reads (id, own delete, inside the rule); then the trash entry of the row."""
    def execute(self, sql, params=()):
        self.last = sql
        SQL.append((sql, list(params or ())))

    def fetchone(self):
        return None

    def fetchall(self):
        if self.last.startswith("SELECT t.id"):
            return [(5, True, STATE["in_scope"] and ", false FROM" not in self.last)]
        return [(1, 5, "x")] if self.last.startswith("SELECT id, trash_item_id") else []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Conn:
    def cursor(self):
        return Cur()

    def close(self):
        pass

    def rollback(self):
        pass

    def commit(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def scope_after(current, tid, ids):
    if not STATE["in_scope"]:
        raise HTTPException(404, "Row not found")


T._pg = lambda: Conn()
D.pg_connect = lambda *a, **k: Conn()
D._br_j = lambda path, method="GET", body=None, **k: BR.append((method, path)) or {}
T.require_table_in_tenant = T.require_table_for_restore = lambda *a, **k: None
T.log_changes_bulk = lambda *a, **k: None
RA._require_table_reach = lambda *a, **k: None
RA._require_rows_in_scope = scope_after
RS.row_scope_where = lambda cur, tid, current, field_rows=None: (STATE["frag"], ["x"])
try:
    from backend import op_reach as OR
    OR.may_delete_rows = lambda current, tid, offered=True: STATE["may_delete"]
except ImportError:
    pass
BODY = {"table_id": 77, "row_id": 5}

STATE["in_scope"] = False
code, det = call(T.restore_trash_row, BODY, current=ROLE1)
check("a row outside the rule -> 404", code, 404)
check("...in the words of a row that is not in the trash", det, "Row not in Baserow trash - cannot restore")
check("...and Baserow was never asked to restore it", BR, [])
STATE["in_scope"] = True
SQL.clear()
check("own row inside the rule -> 200", call(T.restore_trash_row, BODY, current=ROLE1)[0], 200)
check("...restored once, nothing put back", BR, [("PATCH", "/api/trash/restore/")])
check("the rule is asked of the ONE trashed row, id and rule params in order",
      bool(SQL) and "t.id = ANY(%s)" in SQL[0][0] and "field_1" in SQL[0][0] and SQL[0][1][-2:], ["x", [5]])
STATE["may_delete"] = False
BR.clear()
check("the role lost Delete on this table since -> 403", call(T.restore_trash_row, BODY, current=ROLE1)[0], 403)
check("...nothing restored", BR, [])
check("the owner is not bound by either", call(T.restore_trash_row, BODY, current=OWNER)[0], 200)
STATE["may_delete"] = True
STATE["frag"] = RS.DENY_SQL
BR.clear()
check("a table closed to the role -> 404, nothing restored",
      (call(T.restore_trash_row, BODY, current=ROLE1)[0], BR), (404, []))


def boom(*a, **k):
    raise RuntimeError("rules unreadable")


RS.row_scope_where = boom
check("a rule that cannot be read -> 503, nothing restored",
      (call(T.restore_trash_row, BODY, current=ROLE1)[0], BR), (503, []))

print("FAILED: %d" % len(FAILED) if FAILED else "all ok")
sys.exit(1 if FAILED else 0)
