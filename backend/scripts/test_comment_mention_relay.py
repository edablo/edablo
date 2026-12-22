#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2437 p2 (Gemini audit parts 22, 27, 28): comment @mentions must not be an
open mail relay.

Real router_comments.add_comment / edit path helpers and real notif_email; the
database, the user table and the row gate are replaced. Payload as in the audit:
a role1 comment with <span data-mention="victim@external"> -- before the fix every
such address got notify() and, with no notif_prefs row, a mail from our domain.
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402
from pydantic import ValidationError  # noqa: E402

from backend import notif_email, router_comments as RC  # noqa: E402
import backend.tenant_users as TU  # noqa: E402
from backend.permissions_common import effective_roles  # noqa: E402

FAILED = []


def check(name, got, want):
    if got == want:
        print(f"  ok  {name}")
    else:
        print(f"  FAIL {name}: got {got!r}, want {want!r}")
        FAILED.append(name)


def status(fn, *a, **k):
    try:
        fn(*a, **k)
        return 200
    except HTTPException as e:
        return e.status_code


def mention(login):
    return f'<span data-mention="{login}">@{login}</span>'


USERS = {
    ("ala@example.org", "acme"): {"active": True, "roles": ["role1"], "role": "role1"},
    ("boss@example.org", "acme"): {"active": True, "roles": ["role2", "owner"], "role": "role2"},
    ("hidden@example.org", "acme"): {"active": True, "roles": ["role9"], "role": "role9"},
    ("gone@example.org", "acme"): {"active": False, "roles": ["role1"], "role": "role1"},
    ("other@example.org", "beta"): {"active": True, "roles": ["owner"], "role": "owner"},
}
TU.get_tenant_user = lambda login, tid: USERS.get(((login or "").strip().lower(), tid))
TU.list_tenant_users = lambda tid: [{"email": k[0], **v} for k, v in USERS.items() if k[1] == tid]

GATED = []


def fake_row_gate(current, table_id, row_id):
    roles = effective_roles(current)        # the REAL principal shape must carry roles
    GATED.append((current["session"]["login"], sorted(roles)))
    if "role9" in roles:                     # a row rule hides row 5 from role9
        raise HTTPException(404, "Not found")


RC._require_comment_row = fake_row_gate
NOTIFIED = []
RC.notify = lambda rec, kind, title, **k: NOTIFIED.append(rec)
RC.ensure_comments_table = lambda: None
RC.comments_stream.push = lambda *a, **k: None


class Cur:
    def __init__(self, parent_ok=True):
        self.parent_ok = parent_ok
        self.last = ""

    def __enter__(self): return self
    def __exit__(self, *e): return False

    def execute(self, sql, args=()):
        self.last = sql

    def fetchone(self):
        if self.last.startswith("SELECT 1"):
            return (1,) if self.parent_ok else None
        return (1, "ala@example.org", "x", None, 0, None, False)


class Conn:
    def __init__(self, parent_ok=True): self.c = Cur(parent_ok)
    def __enter__(self): return self
    def __exit__(self, *e): return False
    def cursor(self): return self.c
    def close(self): pass


RC.pg_connect = lambda **k: Conn()
ME = {"tenant_id": "acme", "session": {"login": "ala@example.org"},
      "user": {"roles": ["role1"], "role": "role1"}, "role": "role1"}

print("-- the audit payload: external addresses get nothing")
victims = [f"victim{i}@external.example" for i in range(5)]
body = "hi " + "".join(mention(v) for v in victims) + mention("boss@example.org") \
       + mention("hidden@example.org") + mention("gone@example.org") + mention("other@example.org") \
       + mention("ala@example.org")
RC.add_comment(RC.CommentIn(table_id=10, row_id=5, body=body), ME)
check("only the colleague who can see the row is notified", NOTIFIED, ["boss@example.org"])
check("row gate asked with the real role SET (multi-role user)",
      ("boss@example.org", ["owner", "role2"]) in GATED, True)
check("a colleague the row rule hides it from: asked, not notified",
      any(g[0] == "hidden@example.org" for g in GATED) and "hidden@example.org" not in NOTIFIED, True)
check("external / inactive / other tenant / self never reach the row gate "
      "(ala = the caller's own gate on the add)",
      sorted({g[0] for g in GATED}), ["ala@example.org", "boss@example.org", "hidden@example.org"])

print("-- limits")
too_many = "".join(mention(f"p{i}@acme.pl") for i in range(RC._MAX_MENTIONS + 1))
check(f"{RC._MAX_MENTIONS + 1} mentions -> 422",
      status(RC.add_comment, RC.CommentIn(table_id=10, row_id=5, body=too_many), ME), 422)
check(f"{RC._MAX_MENTIONS} mentions pass",
      status(RC.add_comment, RC.CommentIn(table_id=10, row_id=5,
             body="".join(mention(f"p{i}@acme.pl") for i in range(RC._MAX_MENTIONS))), ME), 200)
try:
    RC.CommentIn(table_id=10, row_id=5, body="x" * (RC._MAX_BODY + 1))
    check("body over the cap refused", "accepted", "422")
except ValidationError:
    check("body over the cap refused (422)", True, True)
try:
    RC.CommentPatch(body="x" * (RC._MAX_BODY + 1))
    check("edit over the cap refused", "accepted", "422")
except ValidationError:
    check("edit over the cap refused (422)", True, True)
RC.pg_connect = lambda **k: Conn(parent_ok=False)
check("reply to a comment of another record -> 422",
      status(RC.add_comment, RC.CommentIn(table_id=10, row_id=5, body="re", parent_comment_id=99), ME), 422)
RC.pg_connect = lambda **k: Conn()

print("-- _me reads the real role set")
check("owner in roles with another scalar role is an owner",
      RC._me({"tenant_id": "acme", "session": {"login": "boss@example.org"},
              "user": {"roles": ["role2", "owner"], "role": "role2"}})[2], True)
check("role1 is not", RC._me(ME)[2], False)

print("-- notif_email: the last gate for EVERY producer")
notif_email.get_prefs = lambda t, l: {"email_enabled": True, "muted_kinds": []}
check("member gets mail", notif_email.wants_email("acme", "Boss@example.org", "mention"), True)
check("external address never", notif_email.wants_email("acme", "victim@external.example", "mention"), False)
check("inactive user never", notif_email.wants_email("acme", "gone@example.org", "due"), False)
check("user of another tenant never", notif_email.wants_email("acme", "other@example.org", "due"), False)
check("no tenant never", notif_email.wants_email(None, "boss@example.org", "due"), False)
notif_email._MEMBERS.clear()
TU.list_tenant_users = lambda tid: []            # what a failed read returns
check("member list unreadable -> no mail", notif_email.wants_email("acme", "boss@example.org", "due"), False)

print("-- notif_email: hourly cap per recipient")
import threading  # noqa: E402
started = []


class T:
    def __init__(self, **k): self.k = k
    def start(self): started.append(self.k["args"][0])


threading.Thread = T
import backend.public_demo as pd  # noqa: E402
pd.mail_blocked = lambda t: False
notif_email._panel_link = lambda t: ""
for _ in range(notif_email._RATE_PER_HOUR + 5):
    notif_email.send_mail_async("boss@example.org", "t", body="b", tenant_id="acme")
check(f"at most {notif_email._RATE_PER_HOUR} mails an hour", len(started), notif_email._RATE_PER_HOUR)
notif_email.send_mail_async("ala@example.org", "t", tenant_id="acme")
check("another recipient is not affected", started[-1], "ala@example.org")

if FAILED:
    print(f"\n{len(FAILED)} FAILED")
    sys.exit(1)
print("\nall ok")
