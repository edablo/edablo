#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_baserow_account_email.py -- T2159.

A PANEL LOGIN THAT BASEROW REFUSES MUST NOT END IN A 503 ON EVERY SAVE.
The panel accepts any `x@y.z` without spaces; Baserow's admin "create user"
runs Django's EmailValidator (ASCII local part, dotted domain with a letters
TLD). A login in the gap (`łukasz@example.org`, `ola@katering`) could sign in but
`POST /api/admin/users/` answered 400 and every write became "Could not
establish your Baserow write identity" (wingtip, GlitchTip 216/231/244).

Pinned here, with the transport stubbed (no database, no Baserow):
  1. an ordinary login is its own Baserow email (existing accounts unchanged);
  2. a login Baserow refuses gets a deterministic, immutable stand-in address,
     different per tenant, and provisioning uses it for create + login + store
     while the identity KEY stays the panel login;
  3. names and token names are cut to Baserow's column limits.

Run: python3 backend/scripts/test_baserow_account_email.py
"""
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

_STRICT = os.environ.get("EDABLO_STRICT_IMPORTS") == "1"

try:
    from backend import baserow_identity as BI
except Exception as e:                                  # noqa: BLE001
    print(f"{'FAIL' if _STRICT else 'SKIP'} test_baserow_account_email: backend import unavailable ({e})")
    sys.exit(1 if _STRICT else 0)

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f" -- {detail}" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


# 1. T2434: EVERY login gets a tenant-scoped stand-in -- a valid login no longer
#    passes through, because a Baserow account is global and a panel login is not.
for login in ("anna@example.org", "jan.kowalski+test@example.org", "łukasz@example.org",
              "ola@katering", "a..b@example.org", "zażółć@example.com", "a@b.123"):
    alias = BI.baserow_account_email("wingtip", login)
    check(f"stand-in for: {login}", alias.endswith("@" + BI.USER_ALIAS_DOMAIN) and alias != login, alias)
    check(f"stand-in is itself Baserow-valid: {login}", bool(BI._BR_EMAIL_RE.match(alias)), alias)
a1 = BI.baserow_account_email("wingtip", "łukasz@example.org")
check("deterministic", a1 == BI.baserow_account_email("wingtip", " ŁUKASZ@example.org "))
check("per tenant", a1 != BI.baserow_account_email("sandbox", "łukasz@example.org"))
check("same login, two companies -> two different accounts",
      BI.baserow_account_email("tenant-a", "jan@example.org") != BI.baserow_account_email("tenant-b", "jan@example.org"))
check("not in the bot domain (bots are filtered out of member lists)",
      not a1.endswith("@" + BI.BOT_EMAIL_DOMAIN))
check("legacy address = the login when Baserow takes it", BI.legacy_account_email("Anna@EXAMPLE.org") == "anna@example.org")
check("legacy address None when Baserow never took it", BI.legacy_account_email("ola@katering") is None)

# 2. provisioning wiring, transport stubbed
calls = {}
ACCOUNTS = {}            # email -> uid (auth_user)
WS = {}                  # uid -> set(workspace ids)
STORED = {}              # (tenant, login) -> (uid, email)
PW = []                  # uids whose password was set
NAMES = []
BI.has_token = lambda t, e: False
def _create(email, name, pw):
    calls.update(create=(email, name))
    if email in ACCOUNTS:
        return None
    ACCOUNTS[email] = 100 + len(ACCOUNTS); return ACCOUNTS[email]
BI._create_account = _create
BI._auth_user_id = lambda email: ACCOUNTS.get(email)
BI._email_of = lambda uid: next((e for e, u in ACCOUNTS.items() if u == uid), None)
BI._is_staff_or_super = lambda uid: uid == 1
BI._workspaces_of = lambda uid: set(WS.get(uid, set()))
BI._stored_identity = lambda t, login: STORED.get((t, login), (None, None))
BI._set_password = lambda uid, pw: PW.append(uid)
BI.ensure_workspace_member = lambda uid, ws: calls.update(member=(uid, ws)) or WS.setdefault(uid, set()).add(ws)
BI.login_jwt = lambda email, pw: calls.update(login=email) or "jwt"
BI.mint_scoped_token = lambda jwt, ws, app, name: calls.update(tokname=name) or ("key", 5)
BI.store_token = lambda t, key_user, key, **kw: calls.update(store=(key_user, kw.get("baserow_email"), kw.get("baserow_user_id")))
BI._set_name = lambda uid, name: NAMES.append(uid)

BI.provision_write_identity("wingtip", "łukasz@example.org", 1, 2, name="N" * 400)
check("create uses the stand-in", calls["create"][0] == a1, calls.get("create"))
check("name cut to 150", len(calls["create"][1]) == 150)
check("login uses the stand-in", calls["login"] == a1)
check("identity key stays the panel login", calls["store"][0] == "łukasz@example.org")
check("stored Baserow email is the stand-in", calls["store"][1] == a1)
check("token name within 100", len(calls["tokname"]) <= 100)

# 3. THE audit case: company A has jan@example.org on the OLD (bare-email) account,
#    company B adds the same login. B must get its own account; A's account keeps
#    its password, its name and its single workspace.
ACCOUNTS["jan@example.org"] = 50; WS[50] = {11}; STORED[("tenant-a", "jan@example.org")] = (50, "jan@example.org")
PW.clear(); NAMES.clear(); calls.clear()
BI.provision_write_identity("tenant-b", "jan@example.org", 22, 3, name="Jan B")
bmail = BI.baserow_account_email("tenant-b", "jan@example.org")
check("B gets a NEW account on its own address", calls["create"][0] == bmail and calls["store"][1] == bmail)
check("A's account password untouched", 50 not in PW, PW)
check("A's account not renamed", 50 not in NAMES, NAMES)
check("A's account not added to B's workspace", WS[50] == {11}, WS[50])
check("B's account is in B's workspace only", WS[ACCOUNTS[bmail]] == {22})

# 4. re-provision (dead token) for A: its own unshared account is kept and re-keyed
PW.clear(); calls.clear()
BI.provision_write_identity("tenant-a", "jan@example.org", 11, 2, name="Jan A")
check("A re-provision keeps its own account (via the token store)", calls["store"][2] == 50, calls.get("store"))
check("and logs in with that account's real address", calls["login"] == "jan@example.org")
check("no new account created for A", "create" not in calls, calls.get("create"))

# 5. a pre-T2434 account SHARED by two companies is never re-keyed by either
WS[50] = {11, 22}; STORED[("tenant-b", "jan@example.org")] = (50, "jan@example.org")
PW.clear(); calls.clear()
BI.provision_write_identity("tenant-b", "jan@example.org", 22, 3, name="Jan B")
check("shared legacy account: password NOT reset", 50 not in PW, PW)
check("shared legacy account: B moves to its own account", calls["store"][2] != 50 and calls["store"][1] == bmail)

# 6. the tenant-scoped address already exists but sits in ANOTHER workspace -> refuse
ACCOUNTS[BI.baserow_account_email("tenant-c", "x@example.org")] = 60; WS[60] = {99}
try:
    BI.provision_write_identity("tenant-c", "x@example.org", 33, 4)
    check("scoped address in a foreign workspace is refused", False)
except RuntimeError as e:
    check("scoped address in a foreign workspace is refused", "another workspace" in str(e), str(e))
# 7. admin never taken over
ACCOUNTS[BI.baserow_account_email("tenant-d", "adm@example.org")] = 1
try:
    BI.provision_write_identity("tenant-d", "adm@example.org", 44, 4)
    check("admin account refused", False)
except RuntimeError:
    check("admin account refused", True)

# 8. the store revoke is not shadowed any more (T2434)
import inspect
check("revoke_token(tenant_id, user_key) is the store revoke",
      list(inspect.signature(BI.revoke_token).parameters) == ["tenant_id", "user_key"])
check("Baserow-side delete has its own name", callable(getattr(BI, "delete_baserow_token", None)))

print(f"\n{'FAIL' if FAILS else 'OK'} test_baserow_account_email ({len(FAILS)} failing)")
sys.exit(1 if FAILS else 0)
