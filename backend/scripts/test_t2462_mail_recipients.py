#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2462 R2-07: failure mails never go to the platform account, a bot or an inactive account
(second Gemini audit, 2026-12-18). No database: fakes in memory.

Run: python3 backend/scripts/test_t2462_mail_recipients.py
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
os.environ.setdefault("SESSION_FILE", os.path.join(os.path.dirname(__file__), "_t2462_never_written.json"))

from fastapi import HTTPException  # noqa: E402

FAILED = []


def check(name, got, want):
    print(("  ok  " if got == want else "  FAIL ") + name + ("" if got == want else ": got %r, want %r" % (got, want)))
    if got != want:
        FAILED.append(name)


def call(fn, *a, **k):
    try:
        res = fn(*a, **k)
        return 200, res
    except HTTPException as e:
        return e.status_code, e.detail

print("R2-07 notification recipients")
from backend import automation_integration_guard as G  # noqa: E402
from backend import pg as PG  # noqa: E402

SEEN = []


class MemberCur:
    def execute(self, sql, params=()):
        SEEN.append((" ".join(sql.split()), tuple(params or ())))

    def fetchall(self):
        return [(201,)]

    def close(self):
        pass


class MemberConn:
    def cursor(self):
        return MemberCur()

    def close(self):
        pass


_real_connect = PG.pg_connect
PG.pg_connect = lambda *a, **k: MemberConn()
check("a person of the company", call(G.checked_recipients, [201], 163), (200, [201]))
sql, params = SEEN[-1]
check("inactive accounts are left out", "u.is_active" in sql, True)
check("platform staff and superusers are left out", "is_staff" in sql and "is_superuser" in sql, True)
from backend.baserow_identity import BOT_EMAIL_DOMAIN  # noqa: E402
check("bot accounts are left out", "%@" + BOT_EMAIL_DOMAIN in params, True)
check("the platform's own address is left out", "LOWER(u.email) <> %s" in sql, True)
PG.pg_connect = _real_connect

print("FAILED: %d" % len(FAILED) if FAILED else "all ok")
sys.exit(1 if FAILED else 0)
