#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_user_ids_tenant_identity.py -- T2434.

Since T2434 a new write identity lives at user.<tenant>.<hash>@users.example.com.
A filter "Assigned = {{currentUser.email}}" (or {{currentUser}} for a person with
no display name, or a typed login) used to find the account only by auth_user
NAME or E-MAIL, so it came back EMPTY for that person: "my tasks" showed nothing.

This test drives the real compiler (_build_where_from_br_filters) on a
collaborator field with a fake cursor that answers the auth_user lookup the way
the database would, and checks:

  A. before the fix shape: the e-mail lookup alone finds nobody for an alias
     account -> the condition is `false` (this is the bug, reproduced through the
     same lookup the compiler runs)
  B. with the token store, the alias account id is in the SQL params
  C. an older account of the same person (found by e-mail) still matches too,
     and an id found twice is passed once (is_exactly counts the list)
  D. ANOTHER tenant's token store is never asked: the ref carries this tenant
  E. a display name (no '@') does not touch the token store
  F. a token-store failure (DB error or exhausted pool) answers 503, never a
     quietly shorter "my rows" list
  G. the collaborator cell carries the panel login, not the stand-in address
     (router_baserow source check: the browser-side filter compares it)

Run: python3 backend/scripts/test_user_ids_tenant_identity.py
"""
import json
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

_STRICT = os.environ.get("EDABLO_STRICT_IMPORTS") == "1"
try:
    from backend import filters_sql as FS
    from backend import baserow_identity as BI
    from backend.pg import PgError
except Exception as e:                                  # noqa: BLE001
    print(f"{'FAIL' if _STRICT else 'SKIP'} test_user_ids_tenant_identity: "
          f"backend import unavailable ({e})")
    sys.exit(1 if _STRICT else 0)

FAILS = []


def check(name, cond, detail=""):
    print(("  ok   " if cond else "  FAIL ") + name + ("" if cond else " " + str(detail)))
    if not cond:
        FAILS.append(name)


ALIAS_UID, LEGACY_UID = 501, 77
LOGIN = "anna@example.org"


class Cur:
    """auth_user: the alias account (name 'Anna', alias address) and an older
    account at the bare login. Anything else the compiler asks returns nothing."""
    ACCOUNTS = [(ALIAS_UID, "Anna", "", "user.acme.0123456789abcdef@users.example.com"),
                (LEGACY_UID, "Anna Old", "", LOGIN)]

    def __init__(self, with_legacy):
        self.with_legacy, self._rows = with_legacy, []

    def execute(self, sql, params=None):
        self._rows = []
        if "FROM auth_user" in sql:
            want = [str(w).lower() for w in params[-1]]   # T2430: (table id, names, e-mails) since the lookup is scoped to the workspace
            for uid, fn, ln, email in self.ACCOUNTS:
                if uid == LEGACY_UID and not self.with_legacy:
                    continue
                if (fn + " " + ln).strip().lower() in want or email.lower() in want:
                    self._rows.append((uid,))

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0] if self._rows else None


FIELD_ROWS = [(900, "Assigned", "multiplecollaboratorsfield")]


def compile_(val, with_legacy=False, tenant="acme", oper="user_is"):
    tree = json.dumps({"logicalOperator": "and",
                       "conditions": [{"field": "field_900", "operator": oper, "value": val}]})
    return FS._build_where_from_br_filters(Cur(with_legacy), 42, tree, FIELD_ROWS, tenant)


asked = []


def fake_store(tenant_id, login):
    asked.append((tenant_id, login))
    return frozenset({ALIAS_UID}) if (tenant_id, login.lower()) == ("acme", LOGIN) else frozenset()


real = BI.account_ids_for_login
try:
    # A. today's lookup alone (token store empty): nobody -> matches no row
    BI.account_ids_for_login = lambda t, l: frozenset()
    sql, params = compile_(LOGIN)
    check("A: e-mail lookup alone misses the alias account", "false" in sql and ALIAS_UID not in params, (sql, params))

    # B. token store of THIS tenant
    BI.account_ids_for_login = fake_store
    asked.clear()
    sql, params = compile_(LOGIN.upper())
    check("B: alias account id is matched", ALIAS_UID in params and "false" not in sql, (sql, params))
    check("D: asked this tenant only", asked and all(t == "acme" for t, _ in asked), asked)

    # C. legacy account still matches, no duplicates
    sql, params = compile_(LOGIN, with_legacy=True)
    check("C: older account (by e-mail) still matches", LEGACY_UID in params and ALIAS_UID in params, params)
    BI.account_ids_for_login = lambda t, l: frozenset({ALIAS_UID, LEGACY_UID})
    sql, params = compile_(LOGIN, with_legacy=True, oper="user_is_exactly")
    check("C: an id found twice is passed once (is_exactly counts)", params == [2, ALIAS_UID, LEGACY_UID, 2] or
          params == [2, LEGACY_UID, ALIAS_UID, 2], params)

    # D. another tenant gets nothing from acme's store
    BI.account_ids_for_login = fake_store
    asked.clear()
    sql, params = compile_(LOGIN, tenant="other")
    check("D: another tenant does not get acme's account", ALIAS_UID not in params, params)

    # E. display name: no token-store call, found by name
    asked.clear()
    sql, params = compile_("Anna")
    check("E: a display name does not ask the token store", not asked, asked)
    check("E: a display name still finds the account by name", ALIAS_UID in params, params)

    # F. store failure fails the request (503) -- DB error and an exhausted pool alike
    from fastapi import HTTPException
    for label, exc in (("db error", PgError("store down")), ("pool exhausted", HTTPException(503, "pool"))):
        def boom(t, l, exc=exc):
            raise exc
        BI.account_ids_for_login = boom
        try:
            compile_(LOGIN, with_legacy=True)
            check("F: %s -> 503" % label, False, "no exception")
        except HTTPException as e:
            check("F: %s -> 503 with a readable message" % label,
                  e.status_code == 503 and "Try again" in str(e.detail), (e.status_code, e.detail))
finally:
    BI.account_ids_for_login = real

# G. source check: collaborator e-mail comes from the tenant's login map
src = open(os.path.join(_ROOT, "backend", "router_baserow.py"), encoding="utf-8").read()
check("G: collaborator cell carries the panel login", "email = logins.get(uid) or email" in src
      and "panel_logins_by_uid(current[\"tenant_id\"])" in src)

if FAILS:
    print(f"FAIL test_user_ids_tenant_identity: {len(FAILS)} failed")
    sys.exit(1)
print("PASS test_user_ids_tenant_identity")
