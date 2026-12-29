#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2719: table copies, restore, image addresses, proposal ids, key revoke, assignment notices.

  python3 backend/scripts/test_t2719_access.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from fastapi import HTTPException  # noqa: E402

from backend import notify_assignee, pg, proposal_row_ops, router_tokens, ssrf_guard, tenant_context  # noqa: E402
from backend.proposal import OpError  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(("  ok   " if cond else "  FAIL ") + name + ("" if cond else "  %s" % (detail,)))
    if not cond:
        FAILS.append(name)


def status(fn, *a):
    try:
        fn(*a)
    except HTTPException as e:
        return e.status_code
    return 200


class Cur:
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def execute(self, sql, params=None): self.sql = sql
    def fetchall(self): return [(70,)]
    def fetchone(self): return None


class Conn:
    def cursor(self): return Cur()
    def close(self): pass
    def __enter__(self): return self
    def __exit__(self, *a): return False


pg.pg_connect = lambda **kw: Conn()
tenant_context.tenant_app_ids = lambda t: [1, 2]
tenant_context._table_database_id = lambda t: 2
tenant_context.tenant_identity_table_id = lambda t: 5
tenant_context.private_table_ids = lambda t: set()
check("a copy of the identity table is not found", status(tenant_context.require_table_in_tenant, 70, "tt") == 404)
check("another table is", status(tenant_context.require_table_in_tenant, 71, "tt") == 200)

check("image address with a backslash",
      "backslash" in str(ssrf_guard.check_public_url("http://other.example:8080\\@cdn.example.com/a.png")))


def refused(kind, target):
    try:
        proposal_row_ops.check_ids(kind, target, "ops[0]")
    except OpError:
        return True
    return False


check("proposal id with a path", refused("automation.create", {"wfId": "12/publish"}))
check("proposal id as usual", not refused("automation.create", {"wfId": 12}) and
      not refused("row.update", {"tableId": "$table:a", "rowId": "3"}))


def boom(_):
    raise RuntimeError("timeout")


DELETED = []
router_tokens.baserow_identity.delete_token = boom
router_tokens._require_owner = lambda c: "tt"
router_tokens._registry_get = lambda t, r: {"baserow_token_id": 9, "name": "k"}
router_tokens._registry_delete = lambda t, r: DELETED.append(r)
check("revoke that fails says so", status(router_tokens.revoke_token, 1, {}) == 503)
check("and the key stays listed", DELETED == [])

from backend import permissions, router_comments, tenant_users  # noqa: E402

tenant_users.get_tenant_user = lambda login, t: {"roles": ["role1"], "active": True}
notify_assignee.pg_connect = lambda **kw: Conn()
notify_assignee._primary_field = lambda cur, t: (11, "Name")
Cur.fetchone = lambda self: (12,)
permissions.blocked_cols_for_request = lambda who, t: set()
router_comments._require_comment_row = lambda *a: None
check("assignee with access sees the name", notify_assignee._may_read("a", "tt", 3, 4, "Owner") == (True, True))
permissions.blocked_cols_for_request = lambda who, t: {"field_11"}
check("hidden name field", notify_assignee._may_read("a", "tt", 3, 4, "Owner") == (False, True))


def no(*a):
    raise HTTPException(404)


router_comments._require_comment_row = no
check("record out of reach", notify_assignee._may_read("a", "tt", 3, 4, "Owner") == (False, False))

import asyncio  # noqa: E402
from backend import router_trash_api  # noqa: E402

ASKED = []


def guard(table_id, tenant_id):
    ASKED.append(table_id)
    raise HTTPException(403, "registry")


router_trash_api.require_table_for_restore = guard
for route, body in ((router_trash_api.restore_trash_row, {"table_id": 3, "row_id": 1}),
                    (router_trash_api.restore_trash_rows, {"table_id": 4, "row_ids": [1]})):
    status(lambda: asyncio.run(route(body, {"tenant_id": "tt"})))
check("both restore routes ask the restore guard", ASKED == [3, 4], ASKED)

if FAILS:
    sys.exit("FAILED: %s" % FAILS)
print("OK")
