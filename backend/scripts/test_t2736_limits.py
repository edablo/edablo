#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2736 -- lengths, counts and turns of the assistant, previews, setup page and streams.
    python3 backend/scripts/test_t2736_limits.py
"""
import asyncio
import os
import socket
import sys
import tempfile
import threading
import time
from types import SimpleNamespace as NS

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from fastapi import HTTPException  # noqa: E402

from backend import (ai_file_read as FR, ai_profile as PF, attempt_guard as AG, live_recheck as LR, pat_inverse_guard as PG,  # noqa: E402
                     personal_tokens as PT, proposal_expand as PE, public_demo, router_ai_article as AA,
                     builder_partial as BP, router_ai_operator as OP,
                     router_webhook as RW, setup_room as SR, tenant_auth, turn_gates as TG)

FAILS = []


def check(name, got, want=True):
    ok = got == want
    print(("  ok   " if ok else "  FAIL ") + name + ("" if ok else " -- got %r, want %r" % (got, want)))
    if not ok:
        FAILS.append(name)


def refused(fn):
    try:
        fn()
    except HTTPException as e:
        return e.status_code
    return None


# the assistant's language and the sort of the view
check("a language code stays", [PF.language(x) for x in ("pl", "pt-BR", "de")], ["pl", "pt-BR", "de"])
check("anything else is English", [PF.language(x) for x in (None, "", "x" * 5000, "pl\nmore")], ["en"] * 4)
req = OP.OperatorReq(tableId=1, currentSort=[{"fieldId": "field_1", "desc": True}, {"fieldId": "y" * 9000}, {"fieldId": "field_2"}])
check("only the caller's fields reach the sort line", OP._current_view_block(req, {"field_1": {}}), "Currently sorted by: field_1 desc\n")

# article suggestions: the same answer as sorting everything
parsed = AA.parse_query("M6x40 ocynk")
rows = [(i, "M6x%d %s" % (i, "ocynk" if i % 3 else "")) for i in range(1, 300)]
exact, cands, n = AA._match_rows(iter(rows), parsed)
full = []
for i, r in enumerate(rows):
    is_exact, s = AA.score_row(AA._norm(r[1]), parsed)
    if not is_exact and s > 0:
        full.append((s, i, r[0], r[1]))
full.sort(key=lambda t: (-t[0], t[1]))
check("the best candidates, in order", cands, [(r[2], r[3]) for r in full[:AA._MAX_CANDIDATES]])
check("every row was looked at", n, 299)
check("the exact row is found", [e["id"] for e in exact], [40])

# proposals
marks = {"payload": {"views": [{"$preserved": "abc"}]}, "kind": "page.create"}
check("a marker with nothing stored is refused", refused(lambda: BP.no_markers(marks)), 422)
check("a page without markers passes", refused(lambda: BP.no_markers({"payload": {"views": []}, "kind": "page.create"})), None)
sent = {"ops": [{"kind": "page.save", "target": {"pageId": "p", "partial": {"path": "$.x"}}, "payload": {}}]}
check("the changed element is not taken from the issuer",
      asyncio.run(PE.expand_partial(sent, {}))["ops"][0]["target"], {"pageId": "p"})
check("option names are compared without ids and order",
      PG._option_names([{"id": 5, "value": "B", "color": "red"}, "A"]), ["A", "B"])

# the path a token is judged by
check("the whole path is judged",
      PT._route_path(NS(scope={"path": "/api/page-config/ab?/duplicate"}, url=NS(path="/api/page-config/ab"))),
      "/api/page-config/ab?/duplicate")

# avatars, demo sessions
os.environ["PANEL_ENV"] = "live"
TG._AVATAR = TG.RateLimiter("x", 10 ** 6, 600)
who = {"tenant_id": "t", "session": {"login": "a@example.com"}}
check("a day of pictures has an end", [refused(lambda: TG.avatar_turn(who)) for _ in range(301)][-2:], [None, 429])
TG._AVATAR, TG._AVATAR_DAY = TG.RateLimiter("x", 2, 600), TG.RateLimiter("y", 5, 86400)
check("what the short limit refuses is not counted for the day",
      ([refused(lambda: TG.avatar_turn(who)) for _ in range(9)].count(429), TG._AVATAR_DAY.count(TG.caller_key(who))), (7, 2))


def said(limiter_short, limiter_day):
    """T2741: what the person reads at each of the two limits."""
    TG._AVATAR, TG._AVATAR_DAY = TG.RateLimiter("x", limiter_short, 600), TG.RateLimiter("y", limiter_day, 86400)
    TG.avatar_turn(who)
    try:
        TG.avatar_turn(who)
    except TG.HTTPException as e:
        return "tomorrow" in e.detail, "minutes" in e.detail, int(e.headers["Retry-After"])


check("the short limit speaks of minutes", said(1, 9), (False, True, 600))
check("the daily one of tomorrow", said(9, 1), (True, False, 3600))
kept = []
real = tenant_auth._auth
tenant_auth._auth = NS(generate_token=lambda: "tok", _MEM_LOCK=threading.Lock(), SESSIONS={}, store_key=lambda t: t,
                       _save=lambda: None, prune_login_sessions=lambda login, tid, keep=None: kept.append(keep),
                       SESSION_TTL_DEFAULT=1, SESSION_TTL_REMEMBER=1)
public_demo.is_demo_login = lambda tid, login: login == "demo"
for name in ("demo", "anna"):
    tenant_auth.mint_session(name, {"role": "viewer"}, "t")
tenant_auth._auth = real
check("visitors of the demo do not end each other's sessions", kept, [public_demo.SESSIONS_KEPT, None])

# names of proxies: answer now, look up beside
calls = []


def slow_lookup(name, port):
    calls.append(name)
    time.sleep(0.5)
    return [(0, 0, 0, "", ("10.0.0.2", 0))]


real_lookup, AG.socket.getaddrinfo = AG.socket.getaddrinfo, slow_lookup
AG._names["t2736"] = (time.monotonic() - 1, frozenset({AG._address("10.0.0.1")}))
at = time.monotonic()
got = AG._resolve("t2736")
check("a known proxy is answered at once", (str(list(got)[0]), time.monotonic() - at < 0.3), ("10.0.0.1", True))
time.sleep(0.8)
check("and looked up again beside the request", str(list(AG._resolve("t2736"))[0]), "10.0.0.2")
AG.socket.getaddrinfo = real_lookup

# documents: one at a time per company, a wait that ends
FR._WAIT_S = 0.2
FR._asker.tenant = "one"
seen = {}


def other(tenant):
    FR._asker.tenant = tenant
    try:
        with FR._turn():
            seen[tenant] = "read"
    except FR.ToolError:
        seen[tenant] = "busy"


with FR._turn():
    for tenant in ("one", "two"):
        t = threading.Thread(target=other, args=(tenant,))
        t.start()
        t.join()
check("the same company waits, another one does not", seen, {"one": "busy", "two": "read"})
opened = []
FR._attached = lambda current, a: ({"name": "f", "visible_name": "f"}, {})
FR._fetch = lambda name: b""


def broken(*a):
    opened.append(1)
    raise FR.ToolError("damaged")


FR._content = broken
read = FR.reader(who)
for _ in range(20):
    try:
        read({"file": "f"})
    except FR.ToolError:
        pass
check("files that cannot be read are counted too", len(opened), FR.MAX_TRIES)


# streams
async def ticks():
    for i in range(6):
        await asyncio.sleep(0.02)
        yield i


async def collect(answers, may=None):
    LR.EVERY_S, began = 0.0, {"tenant_id": "t", "role": "owner", "user": {"roles": ["owner"]}, "session": {"login": "a"}}
    left = list(answers)

    def now(request):
        a = left.pop(0) if left else began
        if isinstance(a, int):
            raise HTTPException(a)
        return dict(began, **a)
    LR.get_current_user = now
    return [i async for i in LR.while_allowed(ticks(), None, began, may)]

check("a stream of somebody whose rights stand goes on", asyncio.run(collect([])), [0, 1, 2, 3, 4, 5])
check("signed out: it ends", asyncio.run(collect([{}, 401])), [0])
check("another role: it ends", asyncio.run(collect([{}, {"role": "viewer"}])), [0])
check("rules that cannot be read now do not end it", asyncio.run(collect([503, 503])), [0, 1, 2, 3, 4, 5])
check("a table closed meanwhile: it ends", asyncio.run(collect([], may=lambda c: False)), [])

beat = []


async def loop_is_free():
    RW.filter_table_ids_in_tenant = lambda ids, tid: time.sleep(0.4) or []

    async def refuse(current):
        raise HTTPException(429)
    RW.open_stream = refuse
    RW._visible_table_ids = lambda current, ids: ids

    async def pulse():
        for _ in range(5):
            beat.append(time.monotonic())
            await asyncio.sleep(0.05)
    try:
        await asyncio.gather(pulse(), RW.sse_stream(request=None, page_id="p", tables="1", current=who))
    except HTTPException:
        pass

asyncio.run(loop_is_free())
check("opening a stream leaves the loop free", len(beat) >= 4)

# the setup page: a request has an end, and so has their number
SR.REQUEST_SECONDS, SR.MAX_REQUESTS = 0.5, 2
room = SR.Room(tempfile.mkdtemp(), validate=lambda f: {}, log=lambda *a: None)
port = room.serve("127.0.0.1", 0)
socks = [socket.create_connection(("127.0.0.1", port), timeout=5) for _ in range(3)]
at = time.monotonic()
for s in socks[:2]:
    s.sendall(b"GET / HTTP/1.0\r\n")
check("one more than allowed is closed at once", (socks[2].recv(10), time.monotonic() - at < 0.4), (b"", True))
check("a request that never ends is cut", (socks[0].recv(10), time.monotonic() - at < 3), (b"", True))
time.sleep(0.3)
s = socket.create_connection(("127.0.0.1", port), timeout=5)
s.sendall(b"GET /api/setup/state HTTP/1.0\r\n\r\n")
check("the next one is answered", s.recv(12), b"HTTP/1.0 200")
room.close()

print("FAILED: %s" % FAILS if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
