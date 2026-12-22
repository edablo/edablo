#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2457 / R2-27 (Gemini re-audit 2026-12-18), two small ones.

a) DELETE /api/auth/avatar had no public-demo refusal: every visitor of the
   public demo shares one account, upload was refused for it (T2386) and
   delete was not, so any visitor could strip the shared account's picture.
b) router_twofa.login_2fa compared the request's company with a LITERAL default
   id instead of tenant_paths.DEFAULT_TENANT (what the password step uses), so
   an install with another default could never finish 2FA on the bare domain.

Real router_auth.delete_avatar and router_twofa.login_2fa; only the identity
lookup, the avatar write and the 2FA store are replaced.
"""
import atexit
import json
import os
import shutil
import sys
import tempfile

_TMP = tempfile.mkdtemp(prefix="t2457c_")
os.environ["PANEL_DATA_DIR"] = _TMP              # before tenant_paths is imported
os.environ["SESSION_FILE"] = os.path.join(_TMP, "sessions.json")
atexit.register(lambda: shutil.rmtree(_TMP, ignore_errors=True))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402

from backend import router_auth, router_twofa, twofa  # noqa: E402
import backend.tenant_context as tc  # noqa: E402

FAILED = []


def check(name, got, want):
    if got == want:
        print(f"  ok  {name}")
    else:
        print(f"  FAIL {name}: got {got!r}, want {want!r}")
        FAILED.append(name)


def status(fn, *a):
    try:
        fn(*a)
        return 200
    except HTTPException as e:
        return e.status_code


print("a) the shared demo account keeps its picture")
os.makedirs(os.path.join(_TMP, "demo-public"), exist_ok=True)
from backend import public_demo  # noqa: E402
with open(os.path.join(_TMP, "demo-public", public_demo.FILE), "w", encoding="utf-8") as fh:
    json.dump({"login": "demo@demo.edablo.example", "password": "shown"}, fh)
check("fixture: the demo login is recognised",
      public_demo.is_demo_login("demo-public", "demo@demo.edablo.example"), True)

WHO = {}
cleared = []
router_auth.get_current_user = lambda request: dict(WHO)
router_auth._set_avatar_file = lambda login, value, tenant_id=None: cleared.append((login, tenant_id))

WHO.update({"tenant_id": "demo-public", "session": {"login": "demo@demo.edablo.example"}})
check("demo account: DELETE /avatar -> 403", status(router_auth.delete_avatar, object()), 403)
check("demo account: nothing was cleared", cleared, [])
WHO.update({"tenant_id": "demo-public", "session": {"login": "owner@demo.edablo.example"}})
check("another account on the demo company may delete its own", status(router_auth.delete_avatar, object()), 200)
WHO.update({"tenant_id": "sandbox", "session": {"login": "someone@example.org"}})
check("an ordinary company is untouched", status(router_auth.delete_avatar, object()), 200)
check("both deletes reached the store", cleared,
      [("owner@demo.edablo.example", "demo-public"), ("someone@example.org", "sandbox")])

print("b) 2FA step on the bare domain follows DEFAULT_TENANT")


class Passed(Exception):
    """The request got past the company check."""


def past_the_check(key):
    raise Passed(key)


router_twofa.SIGN_IN_IP.retry_after = lambda key: 0
router_twofa.SIGN_IN_ACCOUNT.retry_after = past_the_check
twofa.peek_challenge = lambda ch: {"login": "boss@example.org", "tenant_id": "acme"}
HOST = {"tenant": None}
tc.tenant_id_from_host = lambda host, include_inactive=False: HOST["tenant"]


class Req:
    headers = {"host": "example.test"}
    client = type("C", (), {"host": "10.0.0.9"})()
    cookies = {}


def step():
    try:
        router_twofa.login_2fa(router_twofa.Login2FARequest(challenge="c", code="123456"), Req())
    except Passed:
        return "passed"
    except HTTPException as e:
        return e.status_code
    return "returned"


router_twofa.DEFAULT_TENANT = "acme"          # an install whose default company is not ours
check("bare domain, challenge of the default company -> accepted", step(), "passed")
router_twofa.DEFAULT_TENANT = "other"
check("bare domain, challenge of ANOTHER company -> 401", step(), 401)
HOST["tenant"] = "acme"
check("the company's own address -> accepted", step(), "passed")
HOST["tenant"] = "rival"
router_twofa.DEFAULT_TENANT = "acme"
check("another company's address -> 401, default or not", step(), 401)
from backend import tenant_paths  # noqa: E402
import importlib  # noqa: E402
check("the module default IS tenant_paths.DEFAULT_TENANT",
      importlib.reload(router_twofa).DEFAULT_TENANT, tenant_paths.DEFAULT_TENANT)

print()
if FAILED:
    print(f"FAILED: {len(FAILED)} -> {FAILED}")
    sys.exit(1)
print("ALL OK")
