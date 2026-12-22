#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2506: who may ask whom "Preview as user" can show, and what the answer carries.
No database, no network.   python3 backend/scripts/test_view_as_users.py"""
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
from fastapi import HTTPException                          # noqa: E402
from backend import router_system as R, tenant_manager     # noqa: E402

failed = 0


def check(what, cond, info=""):
    global failed
    failed += not cond
    print("%s  %s %s" % ("PASS" if cond else "FAIL", what, "" if cond else info))


asked = []
tenant_manager.list_tenant_users = lambda tid: asked.append(tid) or [
    {"row_id": 1, "email": "ann@example.com", "name": "Ann", "roles": ["owner"], "role": "owner", "active": True},
    {"row_id": 2, "email": "bob@example.com", "name": "", "roles": ["role1", "junk"], "role": "role1", "active": True},
    {"row_id": 3, "email": "eve@example.com", "name": "Eve", "roles": [], "role": None, "active": True}]


def who(role, view_as=None, **flags):
    return {"tenant_id": "acme", "role": role, "user": dict({"role": role, "roles": [role]}, **flags),
            "session": {"login": "x", "view_as": view_as}}


def ask(current):
    try:
        return R.view_as_users(current)["users"]
    except HTTPException as e:
        return e.status_code


people = ask(who("role2", designer=True))
check("a designer who is not the owner gets the people of their own company", isinstance(people, list) and len(people) == 3
      and asked == ["acme"], people)
check("name and roles, nothing else; no address", all(set(u) == {"name", "roles"} for u in people)
      and "@" not in str(people), people)
check("only real role slots; nobody's empty set hides as a role", [u["roles"] for u in people] == [["owner"], ["role1"], []], people)
check("the owner gets the same list", ask(who("owner")) == people)
check("also from inside a preview (the way back stays open)", ask(who("role2", ["role1"], designer=True)) == people)
check("everybody else is refused", ask(who("role1")) == 403)
check("a forged preview opens nothing", ask(who("role1", ["owner"])) == 403)
print("\n%d failed" % failed)
sys.exit(1 if failed else 0)
