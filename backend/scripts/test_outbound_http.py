#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2443 -- a typed address cannot lead inside; the secret goes to our hosts only.
    python3 backend/scripts/test_outbound_http.py
"""
import http.server
import os
import sys
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.scripts.skip_policy import skip_import   # noqa: E402

try:
    import requests
    from backend import image_proxy as IP
    from backend import outbound_http as OH
    from backend import ssrf_guard as SG
except ImportError as e:
    skip_import("test_outbound_http", e)

FAILS = []


def check(name, got, want=True):
    print(("  ok   " if got == want else "  FAIL ") + name + ("" if got == want else " -- got %r, want %r" % (got, want)))
    if got != want:
        FAILS.append(name)


hits = []


class Inside(http.server.BaseHTTPRequestHandler):
    """Stands for a service on the internal network."""
    def do_GET(self):
        hits.append((self.path, self.headers.get("Host")))
        self.send_response(200)
        self.send_header("Content-Type", "image/png")
        self.end_headers()
        self.wfile.write(b"internal")

    def log_message(self, *a):
        pass


srv = http.server.HTTPServer(("127.0.0.1", 0), Inside)
threading.Thread(target=srv.serve_forever, daemon=True).start()
port = srv.server_address[1]
SG._ALLOWED_PORTS = {None, 80, 443, port}
url = "http://rebind.example:%d/x" % port


def ask(answers, fn):
    """fn() while the DNS gives these answers, one list per question."""
    left = list(answers)
    SG._resolve = lambda host: left.pop(0) if len(left) > 1 else left[0]
    hits.clear()
    try:
        return fn()
    except requests.RequestException as exc:
        return type(exc).__name__
    except IP.HTTPException as exc:
        return exc.status_code


print("1. the name is public when checked, internal when connected (DNS rebinding)")
check("refused", ask([["93.184.215.14"], ["127.0.0.1"]], lambda: OH.public_get(url, timeout=2)), "NotPublic")
check("nothing arrived inside", hits, [])
check("one internal address among public ones", ask([["93.184.215.14"], ["93.184.215.14", "10.0.0.5"]],
                                                    lambda: OH.public_get(url, timeout=2)), "NotPublic")
check("internal from the start", ask([["169.254.169.254"]], lambda: OH.public_get(url, timeout=2)), "NotPublic")
check("the image proxy uses it", ask([["93.184.215.14"], ["93.184.215.14"], ["127.0.0.1"]],
                                     lambda: IP.fetch_allowed_image(url, ["rebind.example"])), 502)
check("nothing arrived inside", hits, [])

print("2. a good address works, and the connection goes to the checked address")
real = SG._ip_is_public
SG._ip_is_public = lambda ip: ip == "127.0.0.1"        # pretend the test server is public
os.environ["http_proxy"] = "http://127.0.0.1:9"        # must be ignored
r = ask([["127.0.0.1"]], lambda: OH.public_get(url, timeout=2))
check("answer", getattr(r, "content", r), b"internal")
check("the site still sees its own name", hits, [("/x", "rebind.example:%d" % port)])
del os.environ["http_proxy"]
SG._ip_is_public = real

print("3. the shared secret")
os.environ["N8N_WEBHOOK_SECRET"] = "marker"
os.environ["N8N_WEBHOOK_HOSTS"] = "n8n.example.com, Other.example.com"
os.environ["N8N_WEBHOOK_TENANTS"] = "t1"                # T2458


def has(u, **kw):
    return OH.secret_headers(u, tenant="t1", **kw).get("X-EDABLO-Secret")

check("our host", has("https://n8n.example.com/webhook/a"), "marker")
check("capitals", has("https://OTHER.example.com/webhook/a"), "marker")
check("no workspace named", OH.secret_headers("https://n8n.example.com/webhook/a"), {})
check("another host", has("https://evil.example/webhook/a"), None)
check("our name in front of another", has("https://n8n.example.com.evil.example/"), None)
check("our name as the user part", has("https://n8n.example.com@evil.example/"), None)
check("no address", has(None), None)
check("the operator's own address", has("https://hook.mine.example/", own_url=True), "marker")
check("other headers stay", OH.secret_headers("https://evil.example/", base={"A": "b"}), {"A": "b"})
del os.environ["N8N_WEBHOOK_SECRET"]
check("no secret set", has("https://n8n.example.com/webhook/a"), None)

print("FAILED: %d" % len(FAILS) if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
