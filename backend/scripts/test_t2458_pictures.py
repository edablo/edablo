#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2458 -- security re-audit: pictures from other websites (R2-19). A local server stands for the website.
    python3 backend/scripts/test_t2458_pictures.py
"""
import asyncio
import http.server
import io
import os
import sys
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.scripts.skip_policy import skip_import   # noqa: E402

for k in ("EDABLO_MODE", "EDABLO_SELF_HOSTED", "N8N_WEBHOOK_TENANTS", "N8N_WEBHOOK_HOSTS",
          "TENANT_WEBHOOK_DENY_IPS", "EDABLO_PUBLIC_URL", "BASEROW_PUBLIC_URL", "BASEROW_URL",
          "PANEL_ROOT_DOMAIN", "EDABLO_DOMAIN"):
    os.environ.pop(k, None)
try:
    from fastapi import HTTPException
    from PIL import Image
    from backend import image_proxy as IP, pdf_images as PI, public_demo, ssrf_guard as SG
except ImportError as e:
    skip_import("test_t2458_pictures", e)

FAILS = []


def ok(name, cond, detail=""):
    print(("  ok   " if cond else "  FAIL ") + name + ("" if cond else "  " + repr(detail)[:200]))
    if not cond:
        FAILS.append(name)


def attempt(fn, *a, **kw):
    """The result, or the status / class name of what was raised."""
    try:
        return fn(*a, **kw)
    except HTTPException as e:
        return e.status_code
    except Exception as e:   # noqa: BLE001 -- an unexpected class is the finding
        return type(e).__name__


# ── R2-19 ────────────────────────────────────────────────────────────────────
print("R2-19 a picture from another website is limited")
public_demo.is_public = lambda t: t == "demo-x"
buf = io.BytesIO()
Image.new("RGB", (40, 40), (200, 0, 0)).save(buf, "PNG")
PNG = buf.getvalue()
SVG = b'<svg xmlns="http://www.w3.org/2000/svg"/>'
MB = 1024 * 1024
served = {"bytes": 0, "paths": []}


class Site(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        served["paths"].append(self.path)
        p = self.path.split("?")[0]
        self.send_response(200)
        ct = "image/svg+xml" if p == "/svg" else "Image/JPEG" if p != "/png" else "image/png"
        self.send_header("Content-Type", ct)
        if p == "/gzip":
            self.send_header("Content-Encoding", "gzip")
        self.end_headers()
        body = {"/png": PNG, "/svg": SVG, "/junk": b"not a picture", "/gzip": b"x" * 100}.get(p)
        try:
            if body is not None:
                self.wfile.write(body)
                return
            for _ in range(500):                  # /big: 500 MB
                self.wfile.write(b"\0" * MB)
                served["bytes"] += MB
        except OSError:
            pass

    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
srv.daemon_threads = True
threading.Thread(target=srv.serve_forever, daemon=True).start()
PORT = srv.server_address[1]
SITE = "http://site.example:%d" % PORT
SG._ALLOWED_PORTS = {None, 80, 443, PORT}
SG._resolve = lambda host: ["127.0.0.1"]
SG._ip_is_public = lambda ip: True
# The real shrinker, but a huge body never reaches base64 in this test.
seen = []
_shrink = PI._shrink_image
PI._shrink_image = lambda data, mime, box=128: (seen.append(len(data)), _shrink(data, mime, box) if len(data) < MB else (b"", mime))[1]


def picture(path, tenant="northwind"):
    seen.clear()
    try:
        PI._reset_doc_images({"tenant_id": tenant})
    except TypeError:
        PI._reset_doc_images()
    return PI._inline_image(SITE + path)


ok("a normal picture is printed", str(picture("/png")).startswith("data:image/jpeg;base64,"))
picture("/big")
ok("500 MB: no more than the limit is read", served["bytes"] < 40 * MB and not seen, (served["bytes"], seen))
ok("500 MB: not printed", PI._inline_image(SITE + "/big") is None)
ok("SVG refused", picture("/svg") is None)
ok("bytes that are no picture refused", picture("/junk") is None)
ok("a compressed answer refused", picture("/gzip") is None)
served["paths"].clear()
ok("the public demo fetches nothing", picture("/png", "demo-x") is None and not served["paths"], served["paths"])
IP.load_image_domains = lambda t: ["site.example"]
served["paths"].clear()
r = attempt(asyncio.run, IP.image_proxy(url=SITE + "/png", current={"tenant_id": "demo-x"}))
ok("nor through the image proxy", r == 403 and not served["paths"], (r, served["paths"]))
served["bytes"] = 0
r = attempt(IP.fetch_allowed_image, SITE + "/big", ["site.example"])
ok("image proxy: 413 past its limit", r == 413 and served["bytes"] < 40 * MB, (r, served["bytes"]))
ok("image proxy: a compressed answer refused", attempt(IP.fetch_allowed_image, SITE + "/gzip", ["site.example"]) == 413)
srv.shutdown()

print("FAILED: %d -- %s" % (len(FAILS), "; ".join(FAILS)) if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
