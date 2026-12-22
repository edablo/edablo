#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2437 p1 (Gemini audit parts 22 + 29): 2FA must fail CLOSED on a database error.

Real twofa / tenant_auth / router_auth.login / twofa_policy / router_twofa; only the
database connection and the user lookups are replaced. A forced psycopg2
OperationalError stands for pool exhaustion or a timeout.

Before the fix: twofa._row swallowed the error -> totp_enabled False -> a FULL
session after the password alone; stored_kinds on a cold cache -> "off" for the
whole company; enrolled() passed anybody whose user row could not be read.
"""
import atexit
import os
import shutil
import sys
import tempfile

_TMP = tempfile.mkdtemp(prefix="t2437_")
os.environ["SESSION_FILE"] = os.path.join(_TMP, "sessions.json")
atexit.register(lambda: shutil.rmtree(_TMP, ignore_errors=True))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

import psycopg2  # noqa: E402
import psycopg2.errors  # noqa: E402
from fastapi import HTTPException  # noqa: E402

import auth  # noqa: E402
from backend import (router_auth, router_twofa, session_liveness, tenant_auth,  # noqa: E402
                     tenant_manager, twofa, twofa_policy)

FAILED = []


def check(name, got, want):
    if got == want:
        print(f"  ok  {name}")
    else:
        print(f"  FAIL {name}: got {got!r}, want {want!r}")
        FAILED.append(name)


MODE = {"db": "down"}


def fake_connect(*a, **k):
    if MODE["db"] == "down":
        raise psycopg2.OperationalError("connection pool exhausted")
    if MODE["db"] == "notable":
        class C:
            def cursor(self):
                class Cur:
                    def __enter__(s): return s
                    def __exit__(s, *e): return False
                    def execute(s, *a): raise psycopg2.errors.UndefinedTable("no table")
                return Cur()
            def close(self): pass
        return C()
    raise AssertionError(MODE)


twofa.pg_connect = fake_connect
twofa_policy.pg_connect = fake_connect


def http_status(fn, *a):
    try:
        fn(*a)
        return 200
    except HTTPException as e:
        return e.status_code


print("-- twofa._row: an error is not 'no row'")
check("db down -> 503", http_status(twofa.totp_enabled, "acme", 1), 503)
try:
    twofa.totp_enabled("acme", 1)
    check("TwofaUnavailable class", "no raise", "raise")
except twofa.TwofaUnavailable as e:
    check("TwofaUnavailable class, readable text", "try again" in e.detail, True)
MODE["db"] = "notable"
check("missing table (never set up) still reads as off", twofa.totp_enabled("acme", 1), False)
MODE["db"] = "down"
check("verify_code on db down -> 503, not 'Invalid code'",
      http_status(twofa.verify_code, "acme", 1, "123456"), 503)
check("recovery_left on db down -> 503", http_status(twofa.recovery_left, "acme", 1), 503)

print("-- tenant_login: password right + 2FA store down = no session")
USER = {"id": 7, "password_hash": "h", "active": True, "role": "owner", "roles": ["owner"],
        "name": "Boss"}
tenant_auth.get_tenant_user = lambda u, t: dict(USER) if u == "boss@example.org" else None
tenant_auth.verify_password = lambda p, h: p == "right"
tenant_auth.get_tenant = lambda t: {"name": "Acme"} if t == "acme" else None
before = len(auth.SESSIONS)
res = tenant_auth.tenant_login("boss@example.org", "right", tenant_id="acme")
check("answer", (res[0], res[3]), (None, "unavailable"))
check("no session minted", len(auth.SESSIONS), before)
check("wrong password is still 'invalid'",
      tenant_auth.tenant_login("boss@example.org", "wrong", tenant_id="acme")[3], "invalid")

print("-- POST /api/auth/login answers 503 with a readable error, not a failed attempt")
router_auth.tenant_login = tenant_auth.tenant_login
import backend.tenant_context as tc  # noqa: E402
tc.tenant_id_from_host = lambda host, include_inactive=False: "acme"
fails = []
router_auth._sign_in_failed = lambda ip, acct: fails.append(acct)
router_auth.log_auth = lambda *a, **k: None
router_auth.security_alerts.sign_in_failed = lambda *a, **k: fails.append("alert")


class Req:
    headers = {"host": "acme.example.com"}
    client = type("C", (), {"host": "10.0.0.9"})()
    cookies = {}


r = router_auth.login(Req(), username="boss@example.org", password="right", remember="")
import json  # noqa: E402
body = json.loads(r.body)
check("status 503", r.status_code, 503)
check("readable error key for Login.jsx", "temporarily unavailable" in body.get("error", ""), True)
check("no cookie", "set-cookie" in {k.lower() for k in r.headers.keys()}, False)
check("not counted as a failed sign-in", fails, [])
r = router_auth.login(Req(), username="boss@example.org", password="wrong", remember="")
check("a wrong password still 401 + counted", (r.status_code, len(fails) > 0), (401, True))

print("-- twofa_policy.stored_kinds: cold cache + error = 503, warm cache = last rule")
twofa_policy._POLICY.clear()
check("cold cache -> 503", http_status(twofa_policy.stored_kinds, "acme"), 503)
twofa_policy._POLICY["acme"] = (0, frozenset({"owner"}))      # expired, but known
check("expired known rule is kept on a blip", twofa_policy.stored_kinds("acme"), frozenset({"owner"}))
twofa_policy._POLICY.clear()
MODE["db"] = "notable"
check("never switched on anywhere -> off", twofa_policy.stored_kinds("acme"), frozenset())
MODE["db"] = "down"

print("-- twofa_policy.enrolled: unreadable user row is not a pass")
twofa_policy._ENROLLED.clear()
tenant_manager.get_user_record = lambda login, tid: None
for ans, want in ((None, 503), ("ok", 503), ("must_reset", 503), ("gone", 401), ("inactive", 401)):
    session_liveness.status = lambda login, tenant_id, _a=ans: _a
    check(f"no record, liveness={ans} -> {want}", http_status(twofa_policy.enrolled, "acme", "boss@example.org"), want)
tenant_manager.get_user_record = lambda login, tid: {"row_id": 7}
check("record ok, 2FA store down -> 503", http_status(twofa_policy.enrolled, "acme", "boss@example.org"), 503)

print("-- self-service disable on db down: 503, never a purge without the code")
purged = []
twofa.purge = lambda t, r: purged.append((t, r)) or True
router_twofa._self_identity = lambda current: ("acme", 7)
check("disable -> 503",
      http_status(router_twofa.twofa_disable, router_twofa.CodeRequest(code="000000"), {}), 503)
check("nothing purged", purged, [])

if FAILED:
    print(f"\n{len(FAILED)} FAILED")
    sys.exit(1)
print("\nall ok")
