#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2559: the page behind a one-time link greets a NEW account and a RETURNING one
differently; `returning` comes from the sign-in history, and only a valid link gets it.

Run: python3 backend/scripts/test_t2559_invite_returning.py
"""
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, _ROOT)
os.environ.setdefault("BASEROW_URL", "http://localhost")

from backend import invite_tokens as it, pg, tenant_manager as tm  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(f"  {'ok  ' if cond else 'FAIL'} {name} {'' if cond else detail}")
    if not cond:
        FAILS.append(name)


ROW = []
SQL = []


class _Cur:
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def execute(self, sql, args=()): SQL.append(sql)
    def fetchone(self): return ROW[0]


class _Conn:
    def cursor(self): return _Cur()
    def close(self): pass


pg.pg_connect = lambda **k: _Conn()
it._find_secret = lambda tenant, tok: 7 if tok == "good" else None
FULL = {"email": "field_1", "must_reset": "field_2", "last_login": "field_3"}


def peek(fmap, must_reset, last_login, token="good"):
    tm.tenant_users_table = lambda t: (900, fmap)
    ROW[:] = [("A@example.org", must_reset, last_login)]
    return it.peek(token, "sandbox")


print("test_t2559_invite_returning")
check("invited, never signed in -> new", peek(FULL, True, None)["returning"] is False)
check("activated, password reset -> returning", peek(FULL, False, 1700000000)["returning"] is True)
check("password set at install, never signed in (admin-link) -> returning",
      peek(FULL, False, None)["returning"] is True)
check("operator's 'send reset' on an account in use (must_reset set) -> returning",
      peek(FULL, True, 1700000000)["returning"] is True)
check("no must_reset column, never signed in -> new",
      peek({"email": "field_1"}, None, None)["returning"] is False)
check("no must_reset column, has signed in -> returning",
      peek({"email": "field_1", "last_login": "field_3"}, None, 5)["returning"] is True)
SQL.clear()
check("a wrong link learns nothing", peek(FULL, False, 1, token="bad") is None)
check("...and the account's row is never read", SQL == [], SQL)

if FAILS:
    print("FAILED:", ", ".join(FAILS))
    sys.exit(1)
print("all passed")
