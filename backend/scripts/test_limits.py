#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2443 -- how often, how many at once, how big.
    python3 backend/scripts/test_limits.py
"""
import gc
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.scripts.skip_policy import skip_import   # noqa: E402

try:
    from fastapi import Body, Depends, FastAPI, HTTPException, Request
    from fastapi.testclient import TestClient
    from backend import body_limit as BL
    from backend import limits as L
except ImportError as e:
    skip_import("test_limits", e)

FAILS = []


def check(name, got, want=True):
    print(("  ok   " if got == want else "  FAIL ") + name + ("" if got == want else " -- got %r, want %r" % (got, want)))
    if got != want:
        FAILS.append(name)


clock = [1000.0]
L.time = type("T", (), {"monotonic": staticmethod(lambda: clock[0])})

print("1. how often")
r = L.RateLimiter("t", 3, 60)
check("what is left, then -1", [r.take("a") for _ in range(5)], [2, 1, 0, -1, -1])
check("another key is not affected", r.take("b"), 2)
clock[0] += 61
check("the window drains, refused calls were not counted", r.take("a"), 2)
try:
    [r.require("c", "slow down") for _ in range(4)]
    got = None
except HTTPException as exc:
    got = (exc.status_code, exc.detail)
check("require answers 429 with the caller's words", got, (429, "slow down"))
f = L.RateLimiter("fails", 2, 60)
check("looking does not count", [f.count("ip") for _ in range(5)], [0] * 5)
f.add("ip"), f.add("ip")
check("failures count", f.count("ip"), 2)
small = L.RateLimiter("small", 1, 60, max_keys=10)
small.take("victim")
for i in range(5):
    clock[0] += 1
    small.take("k%d" % i)
check("a blocked key stays blocked while others arrive", small.take("victim"), -1)
for i in range(500):
    small.take("flood%d" % i)
check("the map stays bounded", len(small._hits) <= 10)
two = {"tenant_id": "t", "session": {"login": "x@y"}, "user": {"roles": ["role1", "role2"]}}
check("one account = one key, whatever its roles", L.caller_key(two), ("t", "x@y"))

print("2. how many at once")
s = L.StreamSlots("s", 2)
a, b = s.open("u"), s.open("u")
try:
    s.open("u")
    got = 200
except HTTPException as exc:
    got = exc.status_code
check("the third stream", got, 429)
a.release(), a.release()
check("released once, however often it is called", s.count("u"), 1)


async def never_started(slot):
    try:
        yield 1
    finally:
        slot.release()

g = never_started(b)
del b, g
gc.collect()
check("a response that never started gives its slot back", s.count("u"), 0)

print("3. how big")
app = FastAPI()
app.add_middleware(BL.BodyLimitMiddleware)
reached = []


def login_required():
    raise HTTPException(401, "Not signed in")


@app.post("/api/private", dependencies=[Depends(login_required)])
def private(body: dict = Body(...)):
    reached.append("private")


@app.post("/api/public-form/{token}")
def form(token: str, body: dict = Body(...)):
    return {"n": len(str(body))}


@app.post("/api/auth/login")
@app.post("/api/auth/avatar")
@app.post("/api/upload-file")
async def raw(request: Request):
    return {"n": len(await request.body())}

c = TestClient(app)


def post(path, n, chunked=False, **h):
    data = b'{"a":"' + b"x" * (n - 8) + b'"}'
    body = (data[i:i + 65536] for i in range(0, len(data), 65536)) if chunked else data
    resp = c.post(path, content=body, headers={"content-type": "application/json", **h})
    return resp.status_code

K, M = 1024, 1024 * 1024
# T2462 (R2-30): the larger limit needs a LIVE session or token, not a header's name.
import auth as _auth  # noqa: E402
SIGNED = {"cookie": "edablo_session=live1"}
for chunked in (False, True):
    how = " (chunked)" if chunked else ""
    # again in each round: an unknown id below re-reads the session file, which does not hold this one
    _auth.SESSIONS[_auth.session_key("live1")] = {"login": "a@example.com", "tenant_id": "t", "created": time.time()}
    check("a stranger's 3 MB, before the 401" + how, post("/api/private", 3 * M, chunked), 413)
    check("public form 3 MB" + how, post("/api/public-form/x", 3 * M, chunked), 413)
    check("public form 1 MB" + how, post("/api/public-form/x", M, chunked), 200)
    check("sign-in 100 KB" + how, post("/api/auth/login", 100 * K, chunked), 413)
    check("sign-in 1 KB" + how, post("/api/auth/login", K, chunked), 200)
    check("signed in, 20 MB" + how, post("/api/public-form/x", 20 * M, chunked, **SIGNED), 200)
    check("signed in, 65 MB" + how, post("/api/public-form/x", 65 * M, chunked, **SIGNED), 413)
    check("own picture is not a password" + how, post("/api/auth/avatar", M, chunked, **SIGNED), 200)
    check("file upload keeps its own limit" + how, post("/api/upload-file", 3 * M, chunked), 200)
    check("an invented cookie keeps 2 MB" + how, post("/api/public-form/x", 3 * M, chunked, cookie="s=1"), 413)
    check("a session id nobody issued keeps 2 MB" + how,
          post("/api/public-form/x", 3 * M, chunked, cookie="edablo_session=nope"), 413)
    check("an invented Authorization keeps 2 MB" + how,
          post("/api/public-form/x", 3 * M, chunked, authorization="Bearer x"), 413)
# large bodies take turns per company, not per session
turns, real = [], BL.LARGE_BODIES


class Seen:
    def hold(self, key):
        turns.append(key)
        return real.hold(key)


BL.LARGE_BODIES = Seen()
for sid, company in (("live1", "t"), ("live2", "t"), ("live3", "u")):
    _auth.SESSIONS[_auth.session_key(sid)] = {"login": sid + "@example.com", "tenant_id": company, "created": time.time()}
    post("/api/public-form/x", 3 * M, cookie="edablo_session=" + sid)
BL.LARGE_BODIES = real
check("two sessions of one company share its turns", turns, ["t", "t", "u"])
check("one company cannot hold every place", real.per_key < real.total)
check("a small body still meets the login", post("/api/private", 100), 401)
check("no route ran behind the limit", reached, [])

print("FAILED: %d" % len(FAILS) if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
