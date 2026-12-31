#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2736 -- the routes use the shared limits, rights and stream checks.
    python3 backend/scripts/test_t2736_routes.py
"""
import asyncio
import contextlib
import os
import sys
import time
from types import SimpleNamespace as NS

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from fastapi import HTTPException  # noqa: E402

from backend import (builder_checks as BC, live_recheck as LR, proposal_supersede as PS, public_demo,  # noqa: E402
                     router_ai_builder as RB, router_ai_chat as RC, router_comment_send as CS,
                     router_comments as C, router_notifications as N)

FAILS = []
WHO = {"tenant_id": "t", "role": "owner", "user": {"roles": ["owner"]}, "session": {"login": "a@example.com"}}


def check(name, got, want=True):
    ok = got == want
    print(("  ok   " if ok else "  FAIL ") + name + ("" if ok else " -- got %r, want %r" % (got, want)))
    if not ok:
        FAILS.append(name)


def status(fn):
    try:
        fn()
    except HTTPException as e:
        return e.status_code
    return None


# repeated keys: found, and a long list takes no longer than reading it
many = [{"key": "k%d" % i, "label": "x"} for i in range(12000)]
for name, run in (("calculator", lambda out: BC._calculator_errors({"inputs": many + many[:1], "outputs": []}, "$", out)),
                  ("choices", lambda out: BC._choice_dropdown_errors(
                      {"choices": [{"id": m["key"], "label": "x"} for m in many + many[:1]]}, "$", out))):
    out, at = [], time.process_time()
    run(out)
    check("%s: a repeated key is named" % name, any("k0 repeats" in x for x in out))
    check("%s: a long list is quick" % name, time.process_time() - at < 1.0)

# a marker in a new page is refused where proposals are prepared
page = {"ops": [{"kind": "page.create", "target": {}, "payload": {"views": [{"$preserved": "abc"}]}}]}
check("a marker in a new page is refused", status(lambda: asyncio.run(RB._graft_reads(page, WHO))), 422)

# overlaps: what the reader may see
ROWS = [("prp_a", "s", "proposed", None, "a@example.com", None, {"mark": "a"}),
        ("prp_b", "s", "proposed", None, "b@example.com", None, {"mark": "b"})]


class Cur:
    def execute(self, sql, args=None):
        self.one = "AND tenant_id=%s" in sql and "created_at >=" not in sql

    def fetchone(self):
        return ({"mark": "mine"}, None, "proposed")

    def fetchall(self):
        return ROWS


PS.ap = NS(_conn=lambda: NS(cursor=lambda: contextlib.nullcontext(Cur()), close=lambda: None), _ensure=lambda c: None,
           TABLE="t", _row=lambda names, vals: dict(zip(names, vals)))
PS.keys_of, PS._keyset, PS.covering = lambda p: ["k"], lambda p: {"k"}, lambda keys, pool: None
RB._require_row = lambda current, pid: None
RB._data_only = lambda proposal: True
RB._login = lambda current: "a@example.com"
RB.People = lambda current: NS(proposal=lambda p: p["id"])
for schema, want in ((True, ["prp_a", "prp_b"]), (False, ["prp_a"])):
    RB.can_edit_schema = lambda current, s=schema: s
    got = RB.proposal_overlaps("prp_x", current=WHO)
    check("overlaps, %s" % ("a designer" if schema else "another person"), got["overlaps"], want)

# the assistant in the public demo
RC.ai_allowed = lambda current, feature: True
RC.previewing = lambda current: False


class Refused(Exception):
    pass


def refuse(code, *a):
    raise Refused("%s: %s" % (code, a[0] if a else ""))


RC._refuse = refuse
public_demo.is_public = lambda tid: tid == "demo"
try:
    RC._gate(dict(WHO, tenant_id="demo"))
    code = None
except Refused as e:
    code = str(e)
check("the assistant is off in the public demo", code, "disabled: AI features are switched off in the public demo.")

# comment previews have a pace
CS._require_comment_row = lambda *a: None
CS._prepare = lambda req, current: {}
got = [status(lambda: CS.preview_comment(NS(table_id=1, row_id=1), current=WHO)) for _ in range(61)]
check("sixty previews pass, the next one waits", (set(got[:60]), got[60]), ({None}, 429))

# comments and notifications: the open stream asks again
LR.EVERY_S = 0.0


def signed_out(request):
    raise HTTPException(401)


async def frames(q):
    for i in range(3):
        yield i


async def slot(current):
    return NS(release=lambda: None)


async def read(response):
    return [x async for x in response.body_iterator]


async def both():
    return [await read(await C.stream(request=None, table_id=1, row_id=1, current=WHO)),
            await read(await N.stream(request=None, current=WHO))]

for m, s in ((C, "comments_stream"), (N, "notif_stream")):
    m.open_stream = slot
    setattr(m, s, NS(register=lambda *a: None, unregister=lambda *a: None, event_stream=frames))
C._require_comment_row = C.require_table_in_tenant = lambda *a: None
LR.get_current_user = lambda request: WHO
check("both streams go on for a signed-in person", asyncio.run(both()), [[0, 1, 2], [0, 1, 2]])
LR.get_current_user = signed_out
check("both streams end after signing out", asyncio.run(both()), [[], []])

print("FAILED: %s" % FAILS if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
