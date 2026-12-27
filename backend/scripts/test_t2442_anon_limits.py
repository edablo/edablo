#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_t2442_anon_limits.py -- T2442: two anonymous surfaces, bounded.

Run: python3 backend/scripts/test_t2442_anon_limits.py   (plain python, no DB, no network)

 1. GET /api/health: the DB probe is cached + single-flight (a burst opens ONE
    connection, not one per request), a failure is reported within ~1 s, callers
    from inside the machine are never rate-limited, an outsider is.
 2. POST /api/public-form/{token}/upload and POST /api/health/miss: a CHUNKED body
    (no Content-Length) is cut at the cap instead of being written to disk.
"""
import sys, pathlib, threading, time

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from fastapi import FastAPI                                    # noqa: E402
from fastapi.testclient import TestClient                      # noqa: E402
import backend.router_health as rh                             # noqa: E402
import backend.router_public_upload as pu                      # noqa: E402

passed, failed = 0, []


def ok(name, cond, detail=None):
    global passed
    if cond:
        passed += 1
        print('  OK   ' + name)
    else:
        failed.append(name)
        print('  FAIL ' + name + ('  -- ' + repr(detail) if detail is not None else ''))


# ── 1. health probe ──────────────────────────────────────────────
print('=== /api/health: cached, single-flight probe ===')
calls = {"n": 0, "fail": False, "delay": 0.0}


class _Conn:
    def cursor(self):
        return self
    def execute(self, *_):
        pass
    def close(self):
        pass


def fake_connect(**_kw):
    calls["n"] += 1
    time.sleep(calls["delay"])
    if calls["fail"]:
        raise RuntimeError("down")
    return _Conn()


rh.pg_connect = fake_connect
calls["delay"] = 0.3
res = []
ts = [threading.Thread(target=lambda: res.append(rh._db_probe_cached())) for _ in range(30)]
[t.start() for t in ts]; [t.join() for t in ts]
ok('30 parallel probes open exactly ONE connection', calls["n"] == 1, calls["n"])
ok('...and all 30 get the answer', res.count(True) == 30, res)
n = calls["n"]
rh._db_probe_cached()
ok('a call inside the TTL opens none', calls["n"] == n, calls["n"])

calls["fail"], calls["delay"] = True, 0.0
time.sleep(rh._OK_TTL_S + 0.1)
t0 = time.monotonic()
ok('a down database is reported', rh._db_probe_cached() is False)
ok('...within a second of the TTL', time.monotonic() - t0 < 1.0)
calls["fail"] = False
time.sleep(rh._FAIL_TTL_S + 0.1)
ok('...and recovery is seen after the (short) failure TTL', rh._db_probe_cached() is True)

print('=== /api/health: rate limit ===')
app = FastAPI(); app.include_router(rh.router)
c = TestClient(app, headers={"x-forwarded-for": "198.51.100.7"})   # via the edge: an outsider
rh._HEALTH_RL_MAX = 5
codes = [c.get('/api/health').status_code for _ in range(8)]
ok('an outsider is limited after the window fills', codes[:5] == [200] * 5 and 429 in codes[5:], codes)
c2 = TestClient(app, headers={"x-forwarded-for": "198.51.100.8"})
ok('...another address is not affected', c2.get('/api/health').status_code == 200)
rh._LOCAL_ADDRS = frozenset({"testclient"})                          # TestClient peer name
c3 = TestClient(app)                                                 # no XFF = inside
codes = [c3.get('/api/health').status_code for _ in range(20)]
ok('a caller from inside (monitor, edablo-info) is never limited', set(codes) == {200}, codes)
rh._rl.clear()
calls["fail"] = True; time.sleep(rh._OK_TTL_S + 0.1)
ok('a down DB answers 503', c2.get('/api/health').status_code == 503)
calls["fail"] = False

print('=== chunked bodies are cut at the cap ===')
def chunks(total, size=64 * 1024):
    sent = 0
    while sent < total:
        n = min(size, total - sent)
        sent += n
        yield b'x' * n

# /api/health/miss: 4 KB cap, generator body = Transfer-Encoding: chunked
rh._rl.clear(); rh._MISS_RL_MAX = 100
r = c3.post('/api/health/miss', content=chunks(10 * 1024 * 1024))
ok('health/miss survives an oversized chunked body (log-only, no error)', r.status_code == 200, r.status_code)

# upload: patch the link layer so the request reaches the body read
upapp = FastAPI(); upapp.include_router(pu.router)
seen = {"read": 0}
pu._rate_limit = lambda request: None
pu._load_link = lambda token: {"tenant_id": "t", "table_id": 1, "form_id": 1}
pu._guard_public = lambda link, request: None
pu._guard.allow_file = lambda link, request: None   # T2638: judged in test_public_form_guard
pu._login_gate = lambda link, request: None
pu._attachment_fields = lambda link: {"File"}
LIMIT = pu._MAX_PUBLIC_UPLOAD_BYTES
uc = TestClient(upapp)

def counting(total):
    for ch in chunks(total):
        seen["read"] += len(ch)
        yield ch

r = uc.post('/api/public-form/tok/upload', content=counting(LIMIT * 5),
            headers={"content-type": "multipart/form-data; boundary=BND"})
ok('a chunked upload far over the cap is refused with 413', r.status_code == 413, (r.status_code, r.text[:80]))
# TestClient hands the app the whole body at once, so measure the consumption
# with a raw ASGI call that feeds 64 KB chunks and counts how many were PULLED.
import asyncio
pulled = {"n": 0}
async def raw():
    total = LIMIT * 5
    async def receive():
        first = pulled["n"] == 0
        pulled["n"] += 64 * 1024
        body = b"x" * 65536
        if first:
            head = (b'--BND\r\nContent-Disposition: form-data; name="file"; filename="a.bin"\r\n'
                    b'Content-Type: application/octet-stream\r\n\r\n')
            body = head + body[len(head):]
        return {"type": "http.request", "body": body, "more_body": pulled["n"] < total}
    out = {}
    async def send(m):
        if m["type"] == "http.response.start":
            out["status"] = m["status"]
    scope = {"type": "http", "method": "POST", "path": "/api/public-form/tok/upload",
             "raw_path": b"/api/public-form/tok/upload", "query_string": b"", "root_path": "",
             "headers": [(b"content-type", b"multipart/form-data; boundary=BND"),
                         (b"transfer-encoding", b"chunked")],
             "client": ("203.0.113.9", 1), "server": ("x", 80), "scheme": "http", "http_version": "1.1"}
    await upapp(scope, receive, send)
    return out.get("status")
st = asyncio.run(raw())
ok('raw chunked request (no Content-Length) -> 413', st == 413, st)
ok('...the server pulled about the cap from the wire, not the 5x it was offered',
   pulled["n"] <= LIMIT + 4 * 1024 * 1024, pulled["n"])

lim_calls = []
pu._rate_limit = lambda request: lim_calls.append(1)
uc.post('/api/public-form/tok/upload', content=b'', headers={"content-type": "multipart/form-data; boundary=BND"})
ok('the per-IP limit runs on the upload door', lim_calls == [1], lim_calls)

print('=== deleted form: no orphan uploads ===')
pu._project_form = lambda *a, **k: None
orig_fields = pu._fields_for
pu._fields_for = lambda tid: [{"name": "File", "type": "file"}]
import importlib
pu2 = importlib.reload(pu)       # restore the real _attachment_fields
pu2._project_form = lambda *a, **k: None
pu2._fields_for = lambda tid: [{"name": "File", "type": "file"}]
ok('a link whose form is gone offers no attachment field',
   pu2._attachment_fields({"tenant_id": "t", "table_id": 1, "form_id": 9, "editable_fields": ["File"]}) == set())
ok('a legacy link (no form_id) still uses its stored whitelist',
   pu2._attachment_fields({"tenant_id": "t", "table_id": 1, "form_id": None, "editable_fields": ["File"]}) == {"File"})

print()
print(f'{passed} passed, {len(failed)} failed' + (': ' + ', '.join(failed) if failed else ''))
sys.exit(1 if failed else 0)
