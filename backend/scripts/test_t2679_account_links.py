#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2679 -- which personal tokens end with an account, and the chats' SQL (run on SQLite).

  python3 backend/scripts/test_t2679_account_links.py
"""
import datetime
import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend import account_links, ai_chat, personal_tokens as pt   # noqa: E402

PASS, FAIL = 0, []


def check(label, cond, extra=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(label + ('' if extra is None else f'  [{extra}]'))


now = datetime.datetime.now(datetime.timezone.utc)
day = datetime.timedelta(days=1)
ROWS = [{"id": "live", "revoked_at": None, "expires_at": None},
        {"id": "later", "revoked_at": None, "expires_at": now + day},
        {"id": "expired", "revoked_at": None, "expires_at": now - day},
        {"id": "revoked", "revoked_at": now, "expires_at": None}]
GONE = []
pt.list_tokens = lambda tenant, login=None: ROWS
pt.revoke = lambda tenant, tid, by, source="cli": GONE.append((tid, source)) or True
check('only tokens that still work are counted', pt.active_count("acme", "a@example.org") == 2)
check('...and revoked', pt.revoke_all("acme", "a@example.org", "boss") == 2 and [g[0] for g in GONE] == ["live", "later"], GONE)


def broken(*a, **k):
    raise RuntimeError("no database")


pt.list_tokens = broken
check('a count that cannot be read is 0', pt.active_count("acme", "a@example.org") == 0)

pt.active_count = lambda tenant, login: 2 if login == "a@example.org" else 0
check('an answer names the tokens that stay, only when there are some',
      (account_links.tokens_left("acme", "A@example.org"), account_links.tokens_left("acme", "b@example.org")) == ({"api_tokens": 2}, {}))

# ── T2703: the tick box ─────────────────────────────────────────────────────
ME0 = {"session": {"login": "a@example.org"}}
ASKED = []
pt.revoke_all = lambda t, login, by: ASKED.append((t, login, by)) or 3
check('not ticked: nothing is revoked, the tokens that stay are named',
      (account_links.after_sign_out(ME0, "acme", "a@example.org", False), ASKED) == ({"api_tokens": 2}, []))
check('ticked: all of this account are revoked and counted',
      (account_links.after_sign_out(ME0, "acme", "A@example.org", True), ASKED)
      == ({"api_tokens_revoked": 3}, [("acme", "a@example.org", "a@example.org")]), ASKED)
pt.revoke_all = broken
check('a revocation that fails is told',
      account_links.after_sign_out(ME0, "acme", "a@example.org", True) == {"api_tokens_revoke_failed": True})

# ── turning on two-factor sign-in asks for the password ──────────────────────
from fastapi import HTTPException                                     # noqa: E402
from backend import public_demo, router_twofa, tenant_manager, twofa   # noqa: E402

public_demo.refuse_for_demo_account = lambda *a: None
router_twofa._self_identity = lambda current: ("acme", 3)
router_twofa.get_tenant = lambda t: {"name": "Acme"}
tenant_manager.get_tenant_user = lambda login, t: {"id": 3, "password_hash": "h"}
tenant_manager.verify_password = lambda pw, h: pw == "right"
twofa.totp_enabled = lambda t, row: False
ISSUED = []
twofa.begin_setup = lambda *a: ISSUED.append(a) or ("SECRET", "otpauth://totp/x?secret=SECRET")
ME = {"tenant_id": "acme", "session": {"login": "a@example.org"}}


def setup(body):
    try:
        router_twofa.twofa_setup(body, current=ME)
        return 200
    except HTTPException as e:
        return e.status_code


check('no password, no secret', (setup(None), setup(router_twofa.SetupRequest()), ISSUED) == (403, 403, []))
check('a wrong password, no secret', (setup(router_twofa.SetupRequest(password="no")), ISSUED) == (403, []))
check('the right password issues one', (setup(router_twofa.SetupRequest(password="right")), len(ISSUED)) == (200, 1))

DB = sqlite3.connect(":memory:")
DB.execute("ATTACH ':memory:' AS panel")
DB.execute(f"CREATE TABLE {ai_chat.THREADS} (tenant_id text, actor text)")


class Cur:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, args=()):
        DB.execute(sql.replace("%s", "?"), args)


class Conn(Cur):
    def cursor(self):
        return Cur()

    def close(self):
        pass


ai_chat._conn = Conn
ai_chat._DDL_DONE = True


def threads():
    return sorted(DB.execute(f"SELECT tenant_id, actor FROM {ai_chat.THREADS}").fetchall())


DB.executemany(f"INSERT INTO {ai_chat.THREADS} VALUES (?, ?)",
               [("acme", "Anna@example.org"), ("acme", "old@example.org"), ("zeta", "anna@example.org")])
account_links.renamed({}, "acme", "anna@example.org", "old@example.org")   # a broken token store does not stop the chats
check('chats move; what an earlier holder left goes; another company is untouched',
      threads() == [("acme", "old@example.org"), ("zeta", "anna@example.org")], threads())
account_links.ended({}, "acme", "OLD@example.org")
check('an ended account keeps no chats', threads() == [("zeta", "anna@example.org")], threads())

print(f'{PASS} passed, {len(FAIL)} failed')
for f in FAIL:
    print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
