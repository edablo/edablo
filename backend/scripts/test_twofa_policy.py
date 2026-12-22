#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2365: a company may require 2FA of chosen people. Off by default.

Real deps.get_current_user / twofa_policy / router_twofa; the session store is a
temp file, the database reads are replaced. SESSION_FILE before importing auth.
"""
import atexit
import os
import shutil
import sys
import tempfile
import time

_TMP = tempfile.mkdtemp(prefix="t2365_")
os.environ["SESSION_FILE"] = os.path.join(_TMP, "sessions.json")
atexit.register(lambda: shutil.rmtree(_TMP, ignore_errors=True))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402

import auth  # noqa: E402
from backend import deps, personal_tokens, router_twofa, tenant_auth, tenant_manager, twofa, twofa_policy  # noqa: E402

FAILED = []


def check(name, got, want):
    if got == want:
        print(f"  ok  {name}")
    else:
        print(f"  FAIL {name}: got {got!r}, want {want!r}")
        FAILED.append(name)


class Req:
    def __init__(self, path, token=None, headers=None):
        self.url = type("U", (), {"path": path})()
        self.cookies = {"edablo_session": token} if token else {}
        self.headers = headers or {}
        self.method = "GET"


def status(path, token=None, headers=None):
    try:
        deps.get_current_user(Req(path, token, headers))
        return 200
    except HTTPException as e:
        return e.status_code


def session(login, roles, designer=False, developer=False, remember=False):
    return tenant_auth.mint_session(login, {"name": login, "role": roles[-1], "roles": roles,
                                            "designer": designer, "developer": developer},
                                    "acme", remember=remember)


tenant_manager.get_tenant = lambda tid: {"name": "Acme"} if tid == "acme" else None
deps.tenant_id_from_host = lambda host: None
# T2441: sessions re-check the live account row (session_liveness); no database here.
from backend import session_liveness  # noqa: E402
session_liveness.status = lambda login, tenant_id: "ok"


def _live_rights(login, tenant_id):
    # T2465: rights come with the account check; here the "users table" is what
    # each test account signed in with.
    for s in auth.SESSIONS.values():
        if s.get("login") == login:
            pu = s["_pu"]
            return "ok", {"role": pu["role"], "roles": list(pu["roles"]),
                          "designer": pu["designer"], "developer": pu["developer"]}
    return "gone", None


session_liveness.account = _live_rights

owner = session("boss@example.org", ["owner"])
worker = session("jan@example.org", ["role1"])
designer = session("ola@example.org", ["role1"], designer=True)
developer = session("dev@example.org", ["role1"], developer=True)
enrolled_logins: set = set()
asked = []


def fake_enrolled(tenant, login):
    asked.append(login)
    return login in enrolled_logins


twofa_policy.enrolled = fake_enrolled
REAL_REQUIRED = twofa_policy.required_kinds
rule: set = set()
twofa_policy.required_kinds = lambda tenant: frozenset(rule)

print("-- off by default: nothing changes, nobody is even looked up")
for name, tok in (("owner", owner), ("worker", worker), ("designer", designer)):
    check(f"off: {name} works", status("/api/baserow/tables", tok), 200)
check("off: 2FA store never read", asked, [])

print("-- rule: owner")
rule.update({"owner"})
check("owner without 2FA is stopped", status("/api/baserow/tables", owner), 403)
check("worker is not", status("/api/baserow/tables", worker), 200)
check("designer is not", status("/api/baserow/tables", designer), 200)
for path in sorted(twofa_policy.ALLOWED):
    check(f"owner may reach {path}", status(path, owner), 200)
check("...but not another 2FA-like path", status("/api/auth/2fa/policy", owner), 403)
enrolled_logins.add("boss@example.org")
check("owner with 2FA works", status("/api/baserow/tables", owner), 200)

print("-- rule: designer / developer capabilities")
rule.clear(); rule.add("designer"); enrolled_logins.clear()
check("designer stopped", status("/api/sidebar", designer), 403)
check("developer (implies designer) stopped", status("/api/sidebar", developer), 403)
check("owner without the capability is not", status("/api/sidebar", owner), 200)
rule.clear(); rule.add("developer")
check("developer stopped", status("/api/sidebar", developer), 403)
check("designer is not", status("/api/sidebar", designer), 200)

print("-- 'Remember me' session is judged the same way, and keeps its lifetime")
rule.clear(); rule.add("owner")
long_tok = session("boss@example.org", ["owner"], remember=True)
check("30-day session stopped until enrolled", status("/api/x", long_tok), 403)
enrolled_logins.add("boss@example.org")
check("...then works", status("/api/x", long_tok), 200)
check("ttl is still 30 days", auth.get_session(long_tok)["ttl"], auth.SESSION_TTL_REMEMBER)

print("-- API tokens are not subject to the rule")
enrolled_logins.clear(); asked.clear()
personal_tokens.pat_principal_or_none = lambda req: (
    {"role": "owner", "tenant_id": "acme"} if req.headers.get("authorization") else None)
check("PAT of an owner without 2FA works",
      status("/api/baserow/tables", headers={"authorization": "Bearer edpat_x"}), 200)
check("...and the rule is not consulted for it", asked, [])

print("-- switching it on needs your own 2FA")
saved = []
twofa_policy.set_required_kinds = lambda t, roles, login: saved.append(list(roles)) or list(roles)
router_twofa._self_identity = lambda current: ("acme", 1)
router_twofa.log_auth = lambda *a, **k: None
router_twofa.client_ip = lambda r: "127.0.0.1"
router_twofa._policy_answer = lambda current: {"roles": saved[-1]}
cur = {"session": {"login": "boss@example.org"}, "tenant_id": "acme", "user": {"roles": ["owner"]}}


def put(roles, has_2fa, current=cur):
    twofa.totp_enabled = lambda t, r: has_2fa
    try:
        router_twofa.twofa_policy_put(router_twofa.PolicyRequest(roles=roles), None, current)
        return 200
    except HTTPException as e:
        return e.status_code


check("on without own 2FA refused", put(["owner"], False), 409)
check("nothing stored", saved, [])
check("on with own 2FA", put(["owner"], True), 200)
check("off never needs it", put([], False), 200)
check("unknown role refused", put(["admin"], True), 400)
check("non-owner refused", put(["owner"], True, {**cur, "user": {"roles": ["role1"]}}), 403)

print("-- a reset drops the cached answer")
twofa_policy._ENROLLED[("acme", "boss@example.org")] = time.time() + 60
for fn in twofa._ON_CHANGE:
    fn("acme")
check("cache cleared", twofa_policy._ENROLLED, {})

print("-- T2374: the server's emergency switch, self-hosted only")
from backend import bootstrap, control_plane  # noqa: E402
twofa_policy.required_kinds = REAL_REQUIRED
twofa_policy.stored_kinds = lambda tenant: frozenset({"owner"})
enrolled_logins.clear()


def with_switch(value, self_hosted):
    control_plane._self_hosted = lambda: self_hosted
    os.environ.pop("EDABLO_TWOFA_RULE", None)
    if value is not None:
        os.environ["EDABLO_TWOFA_RULE"] = value
    return status("/api/baserow/tables", owner)


check("no line: the rule is in force", with_switch(None, True), 403)
check("empty: in force", with_switch("", True), 403)
check("on: in force", with_switch("on", True), 403)
check("a typo does not open it", with_switch("offf", True), 403)
check("off: suspended", with_switch("off", True), 200)
check("OFF: suspended", with_switch(" OFF ", True), 200)
router_twofa.list_tenant_users = lambda t: [{"email": "boss@example.org", "active": True, "row_id": 1, "roles": ["owner"]}]
twofa.enabled_row_ids = lambda t: set()
view = router_twofa._policy_view("acme")
check("the screen keeps the saved rule and says it is suspended", (view["roles"], view["suspended"]), (["owner"], True))
check("off on our own servers is ignored", with_switch("off", False), 403)
check("...and the screen does not say suspended", router_twofa._policy_view("acme")["suspended"], False)

print("-- T2374: edablo reset-2fa")
purged = []
logged = []
import backend.audit as audit  # noqa: E402
audit.log_auth = lambda *a, **k: logged.append(a)
tenant_manager.get_user_record = lambda login, tid: {"row_id": 7} if (login, tid) == ("boss@example.org", "acme") else None
tenant_manager.tenant_for_subdomain = lambda sub, include_inactive=False: {"acme-address": "acme"}.get(sub)
bootstrap._home_tenant_id = lambda: "acme"
twofa.purge = lambda tid, row: purged.append((tid, row)) or True
check("unknown person: refused", bootstrap.reset_twofa("nobody@example.org"), 1)
check("unknown company: refused", bootstrap.reset_twofa("boss@example.org", "other"), 1)
check("...nothing removed, nothing logged", (purged, logged), ([], []))
check("the person", bootstrap.reset_twofa(" Boss@EXAMPLE.org "), 0)
check("by company address", bootstrap.reset_twofa("boss@example.org", "acme-address"), 0)
check("exactly that person, twice", purged, [("acme", 7)] * 2)
check("in the audit log", [a[0] for a in logged], ["auth.2fa_reset"] * 2)
twofa.purge = lambda tid, row: False
check("a failed removal is said out loud", bootstrap.reset_twofa("boss@example.org"), 1)
check("...and not logged as done", len(logged), 2)

if FAILED:
    print(f"\n{len(FAILED)} FAILED")
    sys.exit(1)
print("\nall ok")
