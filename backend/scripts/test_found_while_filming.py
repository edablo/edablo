#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_found_while_filming.py
"""T2517: faults the films found, backend half. Pure stubs, no server, no database.
  1. a table closed for the role is marked in the page config, an open one is not
  2. "Add customer" asks again when Baserow is busy, and then says what to do
  3. a today()/now() formula moves the workspace's clock first; nothing else does
  4. people deleted in Users are not offered, and doubt keeps a person
  5. table.create judges `fields` by the route's own rule"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from types import SimpleNamespace                                           # noqa: E402

from fastapi import HTTPException                                           # noqa: E402
from backend import formula_now, permissions, proposal, people_choices as rs   # noqa: E402
from backend import baserow_wait, router_provision as rp                    # noqa: E402
from backend.baserow_admin import BaserowBusy                               # noqa: E402

fails = []


def check(label, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + label + ((" -- %s" % (detail,)) if not cond else ""))
    if not cond:
        fails.append(label)


# 1
permissions.hidden_tables = lambda roles, tenant: {7}
permissions.field_role_blocked_cols = lambda t, r, tenant=None: {"field_1"} if int(t) == 7 else set()
permissions.masked_link_cols = lambda t, r, tenant=None: set()


def page(tid):
    return {"views": [{"layout": [{"type": "table", "shared": {"tableId": tid}, "views": [
        {"typeConfig": {"columns": {"field_1": {}}, "colOrder": ["field_1"]}}]}]}]}


def flag(cfg, roles):
    out = permissions.strip_hidden_columns_for_role(cfg, roles, "acme")
    return out["views"][0]["layout"][0]["views"][0]["typeConfig"].get("noTableAccess")


check("a closed table is marked", flag(page(7), {"role1"}) is True)
check("an open table is not", flag(page(8), {"role1"}) is None)
check("the owner's config is untouched", flag(page(7), {"owner"}) is None)

# 2
naps, calls = [], []
baserow_wait.time = SimpleNamespace(sleep=naps.append)


def busy(times):
    def f(path, method="GET", body=None, **kw):
        calls.append(path)
        if len(calls) <= times:
            raise BaserowBusy(409, "The table is still applying a previous change.")
        return {"id": 5}
    return f


rp._br_j = busy(1)
check("one refusal is not seen by the person", rp._br_wait("/x/", "POST", {}) == {"id": 5} and len(calls) == 2)
calls.clear()
rp._br_j = busy(99)
try:
    rp._br_wait("/x/", "POST", {})
    check("a lasting refusal is told", False)
except HTTPException as e:
    check("a lasting refusal is told, without naming a table",
          e.status_code == 409 and "try again" in e.detail and "table" not in e.detail.lower(), e.detail)
calls.clear()


def broken(path, method="GET", body=None, **kw):
    calls.append(path)
    raise HTTPException(502, "Baserow 500")


rp._br_j = broken
try:
    rp._br_wait("/x/", "POST", {})
except HTTPException:
    pass
check("any other error is not repeated (it may have written)", len(calls) == 1, calls)

# 3
T = formula_now.target_of
check("a new today() field", T("POST", "/api/database/fields/table/12/", {"formula": "today()"}) == ("table", 12))
check("a changed one, any case", T("PATCH", "/api/database/fields/9/", {"formula": "if(Now ()>field('A'),1,2)"}) == ("field", 9))
check("another formula", T("POST", "/api/database/fields/table/12/", {"formula": "field('Known')"}) is None)
check("a read, a row and a missing body", not any((
    T("GET", "/api/database/fields/9/", {"formula": "now()"}),
    T("PATCH", "/api/database/rows/table/9/1/", {"formula": "now()"}),
    T("PATCH", "/api/database/fields/9/", None))))


def no_db():
    raise HTTPException(503, "busy")


formula_now._pg = no_db
formula_now.refresh_before("POST", "/api/database/fields/table/12/", {"formula": "now()"})
check("no database connection does not stop the save", True)   # it would have raised above

# 4
rows = [(1, "Anna", "Lewis", "s1@x"), (2, "Lena", "Fischer", "s2@x"),
        (3, "Tom", "Reed", "s3@x"), (4, "Native", "", "native@x")]
logins = {1: "anna@example.org", 2: "lena@example.org", 3: "old-tom@example.org"}
rs.list_tenant_users = lambda t: [{"email": "anna@example.org", "name": "Anna Lewis"},
                                  {"email": "tom@example.org", "name": "Tom Reed"}]
kept = [r[0] for r in rs.without_deleted("acme", rows, logins)]
check("the deleted person goes; a changed e-mail and an account without a panel login stay",
      kept == [1, 3, 4], kept)
rs.list_tenant_users = lambda t: []
check("an unreadable user list hides nobody", len(rs.without_deleted("acme", rows, logins)) == 4)

# 5
R = proposal._table_create_reasons
op = lambda **p: SimpleNamespace(payload=p, where="ops[0]")                 # noqa: E731
check("name and fields pass", R(None, op(name="Vans", fields=["Plate"])) == [])
check("a name alone passes as before", R(None, op(name="Vans")) == [])
check("a field listed twice is refused with the reason", "twice" in str(R(None, op(name="V", fields=["A", "a"]))))

print("\n%d failed" % len(fails))
sys.exit(1 if fails else 0)
