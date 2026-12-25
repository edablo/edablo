#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_sign_in_store_down (T2605): a database error while the user is being read is not
a wrong password. Sign-in answers 503, opens no session and counts no failed try, the
same for an address that exists and one that does not. Outside a sign-in the readers
keep answering None / {}.

Real login route, tenant_auth and tenant_users; only the connection is a fake.

    python3 backend/scripts/test_sign_in_store_down.py
"""
import atexit
import json
import os
import shutil
import sys
import tempfile

_TMP = tempfile.mkdtemp(prefix="t2605_")
os.environ["SESSION_FILE"] = os.path.join(_TMP, "sessions.json")
atexit.register(lambda: shutil.rmtree(_TMP, ignore_errors=True))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

import psycopg2  # noqa: E402
import psycopg2.errors  # noqa: E402

import auth  # noqa: E402
from backend import router_auth, tenant_auth, tenant_manager, tenant_users as tu, twofa  # noqa: E402
import backend.tenant_context as tc  # noqa: E402

FAILS = []


def check(name, got, want):
    print(("  ok   " if got == want else "  FAIL ") + name + ("" if got == want else ": got %r, want %r" % (got, want)))
    if got != want:
        FAILS.append(name)


HASH = tu.hash_password("right")
FAIL = {}          # which read fails: "fields" | "row" | "secret" -> the error


class Cur:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, q, params=()):
        what = "fields" if "database_field" in q else "secret" if "user_secrets" in q else "row"
        if what in FAIL:
            raise FAIL[what]
        if what == "fields":
            self.rows = [(1, "email"), (2, "active"), (3, "role"), (4, "password_hash")]
        elif what == "row":
            self.rows = [(7, "known@x.test", IN_TABLE["hash"], "role1", True)] if params[0] == "known@x.test" else []
        else:
            self.rows = [(HASH, None, None)] if params[1] == 7 else []

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None


class Conn:
    def cursor(self):
        return Cur()

    def close(self):
        pass


IN_TABLE = {"hash": ""}
tu._pg = Conn
tenant = {"id": "acme", "active": True, "users_table_id": 77}
tenant_manager.get_tenant = tenant_auth.get_tenant = lambda t: tenant if t == "acme" else None
twofa.totp_enabled = lambda *a: False
tc.tenant_id_from_host = lambda host, include_inactive=False: "acme"
counted, logged = [], []
router_auth._sign_in_failed = lambda ip, acct: counted.append(acct)
router_auth.log_auth = lambda action, *a, **k: logged.append(action)
router_auth.security_alerts.sign_in_failed = lambda *a, **k: counted.append("alert")


class Req:
    headers = {"host": "acme.example.com"}
    client = type("C", (), {"host": "10.0.0.9"})()
    cookies = {}


def sign_in(user, password):
    """(status, error text, cookie set, new sessions, counted)"""
    tu._USERS_FMAP_CACHE.clear()
    counted.clear()
    before = len(auth.SESSIONS)
    r = router_auth.login(Req(), username=user, password=password, remember="")
    return (r.status_code, json.loads(r.body).get("error"), "set-cookie" in {k.lower() for k in r.headers.keys()},
            len(auth.SESSIONS) - before, bool(counted))


DOWN = (503, "Sign-in is temporarily unavailable. Try again in a moment.", False, 0, False)
ERRORS = {"the database is down": psycopg2.OperationalError("down"), "a refused statement": psycopg2.errors.QueryCanceled("x")}

print("each of the three reads fails")
for what in ("fields", "row", "secret"):
    for label, err in ERRORS.items():
        FAIL.clear()
        FAIL[what] = err
        check(f"{what}, {label}: right password", sign_in("known@x.test", "right"), DOWN)
        check(f"{what}, {label}: wrong password", sign_in("known@x.test", "wrong"), DOWN)
        check(f"{what}, {label}: an address nobody has", sign_in("ghost@x.test", "wrong"), DOWN)
check("the log names it", set(logged), {"auth.login_unavailable"})

print("outside a sign-in the readers answer as before")
FAIL.clear()
FAIL.update({k: ERRORS["the database is down"] for k in ("fields", "row", "secret")})
tu._USERS_FMAP_CACHE.clear()
check("_tenant_user_fieldmap", tu._tenant_user_fieldmap(77), None)
check("get_tenant_user", tu.get_tenant_user("known@x.test", "acme"), None)
check("get_user_secret", tu.get_user_secret("acme", 7), {})

print("a missing secrets table is the old fallback, not an outage")
FAIL.clear()
FAIL["secret"] = psycopg2.errors.UndefinedTable("no table")
IN_TABLE["hash"] = HASH
r = sign_in("known@x.test", "right")
check("password from the users table signs in", (r[0], r[3], r[4]), (200, 1, False))
check("wrong password", sign_in("known@x.test", "wrong")[0::4], (401, True))
IN_TABLE["hash"] = ""

print("a healthy database")
FAIL.clear()
r = sign_in("known@x.test", "right")
check("right password signs in", (r[0], r[2], r[3], r[4]), (200, True, 1, False))
wrong, ghost = sign_in("known@x.test", "wrong"), sign_in("ghost@x.test", "wrong")
check("wrong password: 401 and counted", (wrong[0], wrong[3], wrong[4]), (401, 0, True))
check("an unknown address gets the same answer", ghost, wrong)

if FAILS:
    print("FAILED (%d): %s" % (len(FAILS), ", ".join(FAILS)))
    sys.exit(1)
print("test_sign_in_store_down: all checks passed")
