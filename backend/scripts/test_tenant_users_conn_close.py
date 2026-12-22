#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_tenant_users_conn_close.py -- T2432 point 3.

tenant_users read with `conn = _pg(); ...; conn.close()` in a straight line, so a
SQL error in between kept the pool connection checked out for good -- on the
login and /me paths. Every function here now goes through _pg_cursor (close in
`finally`). A fake pool counts what is open while every statement fails.

Run: python3 backend/scripts/test_tenant_users_conn_close.py
"""
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "backend"))

from backend import tenant_users as TU  # noqa: E402
from backend import tenant_manager as TM  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(f"  {'ok  ' if cond else 'FAIL'} {name} {'' if cond else detail}")
    if not cond:
        FAILS.append(name)


OPEN = {"n": 0}


class Cur:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, *a, **k):
        raise RuntimeError("column does not exist")

    def close(self):
        pass


class Conn:
    def __init__(self, *a, **k):
        OPEN["n"] += 1

    def cursor(self):
        return Cur()

    def close(self):
        OPEN["n"] -= 1

    def commit(self):
        pass

    def rollback(self):
        pass


TU.pg_connect = Conn
import backend.twofa as _twofa  # noqa: E402
_twofa.purge = lambda *a, **k: None   # delete_user_secret's second half: not under test
TM._pg = lambda: Conn()
TM._TENANT_CACHE["data"] = None
TU.tenant_users_table = lambda t: (77, {"email": "field_1", "active": "field_2", "role": "field_3"})
TU._USERS_FMAP_CACHE.clear()

calls = {
    "get_panel_user": lambda: TU.get_panel_user("a@example.org"),
    "get_platform_user": lambda: TU.get_platform_user("a@example.org"),
    "_tenant_user_fieldmap": lambda: TU._tenant_user_fieldmap(77),
    "list_tenant_users": lambda: TU.list_tenant_users("sandbox"),
    "get_user_record": lambda: TU.get_user_record("a@example.org", "sandbox"),
    "count_active_owners": lambda: TU.count_active_owners("sandbox"),
    "get_user_secret": lambda: TU.get_user_secret("sandbox", 1),
    "find_user_by_invite": lambda: TU.find_user_by_invite("sandbox", "tok"),
    "delete_user_secret": lambda: TU.delete_user_secret("sandbox", 1),
    "_legacy_platform_hash": lambda: TU._legacy_platform_hash(1),
    "tenant_manager.load registry": TM._load_tenants,
    "tenant_manager._registry_row_id": lambda: TM._registry_row_id("sandbox"),
}
print("test_tenant_users_conn_close")
for name, fn in calls.items():
    before = OPEN["n"]
    try:
        fn()
    except Exception:   # silent-ok: the assertion is about the connection, not the answer
        pass
    check("%s: a failing SQL returns its connection" % name, OPEN["n"] == before, OPEN)

if FAILS:
    print(f"FAIL test_tenant_users_conn_close: {len(FAILS)} failed")
    sys.exit(1)
print("PASS test_tenant_users_conn_close")
