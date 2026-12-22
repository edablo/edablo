#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The public address of an automation's HTTP trigger on a self-hosted installation (T2504).

The real app route and the real body limit, against a small HTTP server that answers like
Baserow's trigger. No database.   python3 backend/scripts/test_incoming_webhook.py
"""
import http.server
import json
import os
import sys
import threading

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
KNOWN, PAGE, REDIRECT = ("%08d-0000-4000-8000-000000000000" % n for n in (1, 2, 3))
seen, failed = [], 0


class Engine(http.server.BaseHTTPRequestHandler):
    def _any(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        seen.append((self.command, self.path, dict(self.headers.items()), body))
        code, ctype, out = 404, "application/json", b'{"error":"ERROR_CORE_HTTP_TRIGGER"}'
        if KNOWN in self.path:
            code, out = 204, b""
        elif PAGE in self.path:
            code, ctype, out = 200, "text/html", b"<script>alert(1)</script>"
        elif REDIRECT in self.path:
            code, out = 302, b""
        self.send_response(code)
        if code == 302:
            self.send_header("Location", "http://127.0.0.1:1/elsewhere")
        if out:
            self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)
    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = _any

    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Engine)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ.update(BASEROW_URL="http://baserow", BASEROW_INTERNAL_URL="http://127.0.0.1:%d" % srv.server_port)

from fastapi import FastAPI                         # noqa: E402
from fastapi.testclient import TestClient           # noqa: E402
from backend import router_incoming_webhook as W    # noqa: E402
from backend.body_limit import BodyLimitMiddleware  # noqa: E402

app = FastAPI()
app.include_router(W.router)
app.add_middleware(BodyLimitMiddleware)
c = TestClient(app)


def check(what, cond, info=""):
    global failed
    failed += not cond
    print("%s  %s %s" % ("PASS" if cond else "FAIL", what, "" if cond else info))


r = c.post("/api/webhooks/%s/?test=true" % KNOWN, json={"order": 7},
           headers={"Cookie": "edablo_session=secret", "X-Shop": "north", "X-Forwarded-For": "10.0.0.1"})
check("a POST to the address starts the automation", r.status_code == 204 and len(seen) == 1, r.text)
method, path, headers, body = seen[-1]
low = {k.lower(): v for k, v in headers.items()}
check("body, query and the sender's own headers arrive", json.loads(body) == {"order": 7} and path.endswith("?test=true")
      and low.get("x-shop") == "north" and low.get("content-type") == "application/json", (path, low))
check("Baserow is asked under its own name", low.get("host") == "baserow", low.get("host"))
check("the panel's cookie and proxy headers stay here", "cookie" not in low and "x-forwarded-for" not in low, low)
check("without the last slash too", c.post("/api/webhooks/" + KNOWN, json={}).status_code == 204)
n = len(seen)
check("a wrong secret is refused", c.post("/api/webhooks/%s/" % KNOWN.replace("1", "9"), json={}).status_code == 404)
for bad in ("x", "..%2f..%2fapi%2fsettings", KNOWN + "0", KNOWN[:-1] + "%0a"):
    before = len(seen)
    check("never handed on: " + bad, c.post("/api/webhooks/%s/" % bad, json={}).status_code == 404 and len(seen) == before)
check("nothing without a secret", c.post("/api/webhooks/", json={}).status_code in (404, 405))
r = c.post("/api/webhooks/%s/" % PAGE)
check("a page from an automation is not a page here", r.headers["content-type"].startswith("text/plain"), r.headers)
r = c.post("/api/webhooks/%s/" % REDIRECT, follow_redirects=False)
check("a redirect is not followed", r.status_code == 302 and "location" not in r.headers, r.headers)
before = len(seen)
check("more than 2 MB is refused", c.post("/api/webhooks/%s/" % KNOWN, content=b"x" * (2 * 1024 * 1024 + 1)).status_code == 413
      and len(seen) == before)
W._PER_CALLER.clear()
W._PER_TRIGGER.clear()
codes = [c.post("/api/webhooks/%s/" % KNOWN).status_code for _ in range(121)]
check("120 calls a minute, then 429", codes[:120] == [204] * 120 and codes[120] == 429, codes[118:])
srv.shutdown()
srv.server_close()
W._PER_TRIGGER.clear()
check("a stopped engine is a 502, not a crash", c.post("/api/webhooks/%s/" % KNOWN).status_code == 502)
W.is_self_hosted, W.panel_base_url = (lambda: False), (lambda t: "https://panel.example.com")
check("our servers: the editor shows Baserow's address, as before", W.trigger_address("northwind") == {"baserowPublicUrl": "http://baserow"})
W.is_self_hosted = lambda: True
check("self-hosted: the editor shows the panel's address",
      W.trigger_address("acme") == {"baserowPublicUrl": "https://panel.example.com", "onPanel": True})
with open(os.path.join(ROOT, "backend", "main.py"), encoding="utf-8") as f:
    line = next(x for x in f if "include_router(incoming_webhook_router" in x)
check("the route exists on self-hosted installations only", "_SINGLE_ONLY" in line)
print("\n%d failed" % failed)
sys.exit(1 if failed else 0)
