#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2681: a public link to one record works while its author sees that record.

Pure: the users table, the table/field gate and the row rules are stubbed.

  python3 backend/scripts/test_public_link_row_t2681.py
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402

from backend import baserow_rows_common as rows  # noqa: E402
from backend import public_link_author as m  # noqa: E402
from backend import tenant_users  # noqa: E402

FAILS = []
STATE = {"scope": None, "asked": None}
tenant_users.get_tenant_user = lambda login, tenant: {"active": True, "roles": ["role1"]}
m.author_write_gate = lambda link: (lambda tid, names: None)


def _ids(tid, current):
    STATE["asked"] = current["session"]["login"]
    if STATE["scope"] == "broken":
        raise RuntimeError("rules unreadable")
    return STATE["scope"]


rows._row_scope_ids = _ids
LINK = {"id": 1, "tenant_id": "t", "table_id": 7, "row_id": 5, "created_by": "anna@a",
        "editable_fields": ["Name"], "context_fields": []}


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        FAILS.append(name)


def answer(scope):
    STATE["scope"] = scope
    try:
        m.update_author_wall(LINK, None, "gone")
    except HTTPException as e:
        return e.status_code, e.detail
    return 200, None


check("CONTROL no row rule: the link works", answer(None)[0] == 200)
check("CONTROL the author sees the record: it works", answer({5, 6})[0] == 200)
check("...and the rules are asked as the author", STATE["asked"] == "anna@a")
check("the author no longer sees the record: the same answer as a revoked link", answer({6}) == (404, "gone"))
check("rules that cannot be read: 503", answer("broken")[0] == 503)

sys.exit(1 if FAILS else 0)
