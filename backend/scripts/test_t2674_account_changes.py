#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2674: invite links and owner actions follow account changes.

The real endpoints and the real SQL of panel.user_secrets, run on SQLite (the statements
used here are common to both databases; test_t2399_auth_links.py runs the token SQL on a
real PostgreSQL). Baserow, sessions and mail are stubbed.

Run: python3 backend/scripts/test_t2674_account_changes.py
"""
import atexit
import os
import shutil
import sqlite3
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
os.environ.setdefault("BASEROW_URL", "http://localhost")
_DIR = tempfile.mkdtemp(prefix="t2674_")
atexit.register(shutil.rmtree, _DIR, ignore_errors=True)
os.environ["SESSION_FILE"] = os.path.join(_DIR, "sessions.json")

from fastapi import HTTPException  # noqa: E402
from backend import (  # noqa: E402
    attempt_guard, invite_tokens as it, pg, router_auth as ra, router_provision as rp,
    security_alerts, tenant_manager as tm, tenant_users as tu, twofa,
)

FAILED = 0


def ok(name, cond, detail=""):
    global FAILED
    FAILED += 0 if cond else 1
    print(("PASS  " if cond else "FAIL  ") + name, "" if cond else detail)


# ── panel.user_secrets on SQLite ─────────────────────────────────────────────
DB = sqlite3.connect(":memory:")
DB.create_function("now", 0, lambda: "now")
DB.execute("ATTACH ':memory:' AS panel")
DB.execute("CREATE TABLE panel.user_secrets (tenant_id text, user_row_id bigint, password_hash text,"
           " invite text, invite_exp bigint, invite_hash text, updated_on text,"
           " PRIMARY KEY (tenant_id, user_row_id))")
STATEMENTS = []


class Cur:
    def __init__(self):
        self.c = DB.cursor()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, args=()):
        STATEMENTS.append(sql)
        self.c.execute(sql.replace("%s", "?"), tuple(args))

    def fetchone(self):
        return self.c.fetchone()


class Conn:
    def cursor(self):
        return Cur()

    def commit(self):
        DB.commit()

    def close(self):
        pass


it._HASH_READY = True
pg.pg_connect = lambda **k: Conn()
tu._pg = lambda: Conn()
tu._ensure_user_secrets_table = tm._ensure_user_secrets_table = lambda: None

# ── the people ───────────────────────────────────────────────────────────────
T = "acme"
FMAP = {"email": "f_email", "role": "f_role", "name": "f_name", "active": "f_active",
        "designer": "f_designer", "developer": "f_developer"}
PEOPLE = {
    "boss@example.org": {"row_id": 1, "roles": ["owner"]},
    "second@example.org": {"row_id": 2, "roles": ["owner", "role1"]},   # owner is not the last slot
    "anna@example.org": {"row_id": 3, "roles": ["role1"]},
    "dan@example.org": {"row_id": 4, "roles": ["role1"], "designer": True},
    "eve@example.org": {"row_id": 5, "roles": ["role1"], "developer": True},
}
CODES = {1: None}          # row id -> the valid code, None = no two-factor sign-in
WRITES, PURGED, ALERTS, REVOKED = [], [], [], []


def record(email, tenant):
    p = PEOPLE.get((email or "").strip().lower())
    return p and {**p, "role": p["roles"][-1], "email": email.strip().lower(), "tenant_id": tenant, "active": True}


def user(email, tenant):
    r = record(email, tenant)
    return r and {**r, "id": r["row_id"], "password_hash": "hash-of:pw-" + email.split("@")[0]}


for mod in (tm, tu, rp):
    mod.tenant_users_table = lambda t: (900, FMAP)
    mod.get_user_record = record
    mod.get_tenant_user = user
    mod.verify_password = lambda pw, h: h == "hash-of:" + pw
    mod.get_tenant = lambda t: {"name": "Acme"}
rp.require_owner = lambda current: None
rp.hash_password = lambda pw: "hash-of:" + pw
rp._safe_tenant = lambda t: t
rp.is_dev_tenant = lambda t: False
rp.validate_role_list = lambda roles: roles
rp.count_active_owners = lambda t: 2
rp.invalidate_tenant_cache = lambda: None
rp.refresh_session_roles = lambda *a: None
rp.refresh_session_capabilities = lambda *a: None
rp.account_links.lost_building = lambda *a: {}
rp.revoke_other_sessions = lambda login, *a, **k: REVOKED.append(login) or 1
rp.log_auth = ra.log_auth = lambda *a, **k: None
rp._find_user_row_id = lambda email, *a: (PEOPLE.get(email) or {}).get("row_id")
rp._add_row = lambda *a: WRITES.append(a) or 50
rp._br_j = lambda *a, **k: WRITES.append((a, k)) or {}
rp._totp_purge = lambda tenant, row: PURGED.append(row)
rp.baserow_identity.tenant_workspace_id = lambda t: None
rp.mailer.send_invite_email = lambda *a, **k: False
rp.mailer.invite_url = lambda t, tok: "https://acme.example.com/panel/invite/" + tok
security_alerts.alert = lambda kind, keys, title, lines, **k: ALERTS.append((kind, title, lines, k.get("hint")))
twofa.totp_enabled = lambda t, row: bool(CODES.get(row))
twofa.verify_code = lambda t, row, code: code == CODES[row]
ra._auth.revoke_sessions = lambda *a, **k: 1
# T2679: what is kept under an address, recorded instead of written
ENDS = []
rp.account_links.personal_tokens.active_count = lambda *a: 0
rp.account_links.personal_tokens.revoke_all = lambda t, login, by: ENDS.append(("tokens", login))
rp.account_links.ai_chat.forget_actor = lambda t, login: ENDS.append(("chats gone", login))
rp.account_links.ai_chat.move_actor = lambda t, old, new: ENDS.append(("chats move", old, new))


class Req:
    headers = {}
    cookies = {}
    client = type("C", (), {"host": "203.0.113.9"})()


BOSS = {"tenant_id": T, "session": {"login": "Boss@example.org"}}
ANNA = {"tenant_id": T, "session": {"login": "anna@example.org"}}


def link(row=3):
    return it.create_for_row(row, T, 900, FMAP)


def opens(token):
    return it._find_secret(T, token) is not None


def status(fn, *a):
    try:
        fn(*a)
        return 200, ""
    except HTTPException as e:
        return e.status_code, str(e.detail)


print("a link works until the account changes")
t = link()
ok("a fresh link opens", opens(t))
other = link(2)

STATEMENTS.clear()
rp.change_password(rp.PasswordChangeRequest(new_password="new-password", old_password="pw-anna"), Req(), ANNA)
ok("own password change ends the link", not opens(t))
wrote = [s for s in STATEMENTS if "password_hash = EXCLUDED.password_hash" in s]
ok("the password and the link are written by one statement", len(wrote) == 1 and "invite_exp = EXCLUDED" in wrote[0], wrote)
ok("the new password is stored", DB.execute(
    "SELECT password_hash FROM panel.user_secrets WHERE user_row_id=3").fetchone() == ("hash-of:new-password",))
ok("the link of another person still opens", opens(other))

t = link()
rp.change_password(rp.PasswordChangeRequest(new_password="new-password", email="anna@example.org"), Req(), BOSS)
ok("a password set by an owner ends the link", not opens(t))

t = link()
out = rp.update_user_email(rp.UserEmailRequest(email="anna@example.org", new_email="anna2@example.org"), BOSS)
ok("an e-mail change ends the link", not opens(t))
ok("...and keeps the password", DB.execute(
    "SELECT password_hash FROM panel.user_secrets WHERE user_row_id=3").fetchone() == ("hash-of:new-password",))
ok("...and signs the person out as before", out["requires_relogin"] and REVOKED[-1] == "anna@example.org", out)

t = link()
rp._br_j = lambda *a, **k: link_during.append(link()) or {}
link_during = []
rp.update_user_email(rp.UserEmailRequest(email="anna@example.org", new_email="anna2@example.org"), BOSS)
ok("a link made while the e-mail is being changed ends too", len(link_during) == 1 and not opens(link_during[0]))
rp._br_j = lambda *a, **k: WRITES.append((a, k)) or {}

t = link()
rp.update_user_email(rp.UserEmailRequest(email="anna@example.org", new_email="ANNA@example.org"), BOSS)
ok("the same e-mail again changes nothing: the link opens", opens(t))

out = ra.logout_everywhere(Req(), ANNA)
ok("sign out everywhere ends the link", not opens(t) and out == {"ok": True, "sessions_revoked": 1}, out)
t = link()
ok("a new link after it opens", opens(t))
ok("...and is used once", it.consume(t, T, 3, password_hash="h") and not opens(t))

print("an owner's own account")
for name, fn, args in (("new link", rp.new_invite, ()), ("2FA reset", rp.reset_user_twofa, (Req(),))):
    code, text = status(fn, rp.UserAccessRequest(email="boss@example.org", own_password="pw-boss"), *args, BOSS)
    ok("%s: refused, and the answer names the Account screen" % name, code == 409 and "Account" in text, (code, text))
ok("nothing was removed or written", PURGED == [] and DB.execute(
    "SELECT 1 FROM panel.user_secrets WHERE user_row_id=1").fetchone() is None)

print("an ordinary user: one click, as before")
ALERTS.clear()
out = rp.new_invite(rp.UserAccessRequest(email="anna@example.org"), BOSS)
ok("new link", opens(out["inviteToken"]))
TWOFA_ALERT = {
    False: ("wylaczono logowanie dwuetapowe",
            ["Konto: anna@example.org", "Zresetowal: Boss@example.org", "Adres IP: 203.0.113.9"],
            "jesli to nie wlasciciel konta, zakoncz jego sesje i zresetuj haslo."),
    True: ("two-factor sign-in was switched off",
           ["Account: anna@example.org", "Reset by: Boss@example.org", "IP address: 203.0.113.9"],
           "if the owner of the account did not do this, end its sessions and reset its password."),
}
real_mode = security_alerts.is_self_hosted
for self_hosted, texts in TWOFA_ALERT.items():
    security_alerts.is_self_hosted = lambda v=self_hosted: v
    ALERTS.clear()
    PURGED.clear()
    rp.reset_user_twofa(rp.UserAccessRequest(email="anna@example.org"), Req(), BOSS)
    ok("2FA reset", PURGED == [3], PURGED)
    ok("...sends the alert of switching 2FA off, all of it in %s" % ("English" if self_hosted else "Polish"),
       ALERTS == [("2fa_disabled", *texts)], ALERTS)
security_alerts.is_self_hosted = real_mode
status_ok, _ = status(rp.update_user_role, rp.UserRoleRequest(email="anna@example.org", roles=["role1", "role2"]), BOSS)
ok("a role other than owner", status_ok == 200)

print("another owner, and the role owner: the caller proves who they are")
ACTIONS = {
    "new link for an owner": lambda **p: rp.new_invite(rp.UserAccessRequest(email="second@example.org", **p), BOSS),
    "2FA reset of an owner": lambda **p: rp.reset_user_twofa(rp.UserAccessRequest(email="second@example.org", **p), Req(), BOSS),
    "e-mail of another owner": lambda **p: rp.update_user_email(
        rp.UserEmailRequest(email="second@example.org", new_email="second2@example.org", **p), BOSS),
    "e-mail of one's own owner account": lambda **p: rp.update_user_email(
        rp.UserEmailRequest(email="boss@example.org", new_email="boss2@example.org", **p), BOSS),
    "password of another owner": lambda **p: rp.change_password(
        rp.PasswordChangeRequest(new_password="new-password", email="second@example.org", **p), Req(), BOSS),
    "giving the role owner": lambda **p: rp.update_user_role(
        rp.UserRoleRequest(email="anna@example.org", roles=["role1", "owner"], **p), BOSS),
    "taking the role owner from another": lambda **p: rp.update_user_role(
        rp.UserRoleRequest(email="second@example.org", roles=["role2"], **p), BOSS),
    "new link for a designer": lambda **p: rp.new_invite(rp.UserAccessRequest(email="dan@example.org", **p), BOSS),
    "2FA reset of a developer": lambda **p: rp.reset_user_twofa(rp.UserAccessRequest(email="eve@example.org", **p), Req(), BOSS),
    "e-mail of a designer": lambda **p: rp.update_user_email(
        rp.UserEmailRequest(email="dan@example.org", new_email="dan2@example.org", **p), BOSS),
    "password of a designer": lambda **p: rp.change_password(
        rp.PasswordChangeRequest(new_password="new-password", email="dan@example.org", **p), Req(), BOSS),
    "taking Designer from another": lambda **p: rp.update_user_capabilities(
        rp.UserCapabilitiesRequest(email="dan@example.org", **p), BOSS),
    "taking Developer, Designer stays": lambda **p: rp.update_user_capabilities(
        rp.UserCapabilitiesRequest(email="eve@example.org", designer=True, **p), BOSS),
    "a new account with the role owner": lambda **p: rp.provision_user(
        rp.ProvisionUserRequest(tenant_id=T, email="new@example.org", roles=["owner"], **p), BOSS),
}


def fresh():
    attempt_guard.SIGN_IN_ACCOUNT._keys.clear()
    WRITES.clear(), PURGED.clear(), ALERTS.clear()


for name, act in ACTIONS.items():
    held = link(2)
    for label, proof in (("nothing", {}), ("a wrong password", {"own_password": "pw-second"})):
        fresh()
        code, text = status(lambda: act(**proof))
        ok("%s: refused with %s" % (name, label), code == 403, (code, text))
        ok("...and nothing changed", not WRITES and not PURGED and opens(held))
    fresh()
    code, text = status(lambda: act(own_password="pw-boss"))
    ok("%s: works with the own password" % name, code == 200, (code, text))
    CODES[1] = "123456"
    fresh()
    code, text = status(lambda: act(own_password="pw-boss", own_code="000000"))
    ok("%s: with 2FA on, refused without the right code" % name, code == 403 and not WRITES and not PURGED, (code, text))
    fresh()
    code, text = status(lambda: act(own_password="pw-boss", own_code="123456"))
    ok("%s: with 2FA on, works with password and code" % name, code == 200, (code, text))
    CODES[1] = None

fresh()
code, text = status(rp.change_password, rp.PasswordChangeRequest(new_password="new-password", old_password="pw-boss"), Req(), BOSS)
ok("an owner's own password: the current one is enough, as before", code == 200, (code, text))
code, _ = status(rp.update_user_email, rp.UserEmailRequest(email="second@example.org", new_email="SECOND@example.org"), BOSS)
ok("the same e-mail again for an owner: nothing to confirm", code == 200)
code, _ = status(rp.update_user_role, rp.UserRoleRequest(email="second@example.org", roles=["owner", "role2"]), BOSS)
ok("somebody who already is an owner: other roles change without the question", code == 200)
fresh()
code, _ = status(rp.update_user_capabilities, rp.UserCapabilitiesRequest(email="anna@example.org", designer=True), BOSS)
ok("giving Designer: no question, as before", code == 200 and WRITES[-1][1]["body"] == {"f_designer": True, "f_developer": False}, (code, WRITES))
code, _ = status(rp.update_user_capabilities, rp.UserCapabilitiesRequest(email="dan@example.org", designer=True), BOSS)
ok("a designer who stays one: no question", code == 200)
code, _ = status(rp.update_user_capabilities, rp.UserCapabilitiesRequest(email="anna@example.org"), BOSS)
ok("somebody without the flags: no question", code == 200)
EVE = {"tenant_id": T, "session": {"login": "Eve@example.org"}, "user": {"developer": True, "designer": True}}
code, _ = status(rp.update_user_capabilities, rp.UserCapabilitiesRequest(email="eve@example.org", designer=True), EVE)
ok("one's own Developer: no question, like one's own role owner", code == 200)
fresh()
for _ in range(5):
    status(lambda: ACTIONS["giving the role owner"](own_password="wrong"))
code, _ = status(lambda: ACTIONS["giving the role owner"](own_password="pw-boss"))
ok("five wrong passwords lock the question for a while, like signing in", code == 429, code)
fresh()
for _ in range(9):
    status(ACTIONS["giving the role owner"])
ok("asking without a password is not a failed attempt", attempt_guard.SIGN_IN_ACCOUNT.retry_after("acme:boss@example.org") == 0)

print("what is kept under an address (T2679)")
fresh()
del ENDS[:]
rp.update_user_email(rp.UserEmailRequest(email="anna@example.org", new_email="anna2@example.org"), BOSS)
ok("an e-mail change ends the tokens of both addresses and moves the chats",
   ENDS == [("tokens", "anna@example.org"), ("tokens", "anna2@example.org"), ("chats move", "anna@example.org", "anna2@example.org")], ENDS)
del ENDS[:]
rp.delete_user_secret = lambda *a: None
rp.delete_user(rp.UserDeleteRequest(email="anna@example.org"), BOSS)
ok("deleting an account ends its tokens and chats",
   ENDS == [("tokens", "anna@example.org"), ("chats gone", "anna@example.org")], ENDS)
del ENDS[:]
rp.provision_user(rp.ProvisionUserRequest(email="new@example.org", tenant_id=T, role="role1"), BOSS)
ok("a new account starts with nothing left under its address",
   ENDS == [("tokens", "new@example.org"), ("chats gone", "new@example.org")], ENDS)

print("%s" % ("ALL PASS" if not FAILED else "%d FAILED" % FAILED))
sys.exit(1 if FAILED else 0)
