#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2458 -- security re-audit: thumbnails and files from Baserow (R2-20, R2-22).
    python3 backend/scripts/test_t2458_media.py
"""
import base64
import http.server
import os
import sys
import tempfile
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
    from backend import router_files as RF, router_thumbnail as TH
except ImportError as e:
    skip_import("test_t2458_media", e)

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


# ── R2-22 ────────────────────────────────────────────────────────────────────
print("R2-22 requests to Baserow do not follow a redirect")
served = {"paths": []}


class Baserow(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        served["paths"].append(self.path)
        self.send_response(200 if self.path == "/elsewhere" else 302)
        self.send_header("Location", "/elsewhere")
        self.end_headers()

    def log_message(self, *a):
        pass


srv = http.server.HTTPServer(("127.0.0.1", 0), Baserow)
threading.Thread(target=srv.serve_forever, daemon=True).start()
PORT = srv.server_address[1]
TH.BASEROW_MEDIA = "http://127.0.0.1:%d" % PORT
served["paths"].clear()
r = attempt(TH._fetch_media, "moved_file_0123456789", 1000)
ok("thumbnail source", r == "HTTPError" and "/elsewhere" not in served["paths"], (r, served["paths"]))
RF._br_internal_url = lambda: "http://127.0.0.1:%d" % PORT
RF.br_host_headers = lambda **k: {}
RF._check_file_token = lambda *a, **k: None
served["paths"].clear()
r = attempt(RF.proxy_file, name="moved_file_0123456789.png", current={"tenant_id": "a"})
ok("file proxy", r == 502 and "/elsewhere" not in served["paths"], (r, served["paths"]))
srv.shutdown()

# ── R2-20 ────────────────────────────────────────────────────────────────────
print("R2-20 a captured thumbnail belongs to the workspace that captured it")
TH._CACHE = tempfile.mkdtemp()
TH._check_thumb_token = lambda *a, **k: None
TH._cad.thumb_path = lambda name: os.path.join(TH._CACHE, "none")
JPG = b"\xff\xd8\xff" + b"0" * 20
IMG = "data:image/jpeg;base64," + base64.b64encode(JPG).decode()


def capture(name, tenant):
    return attempt(TH.capture_thumbnail, TH._ThumbCapture(name=name, image=IMG), {"tenant_id": tenant})


def view(name, tenant):
    r = attempt(TH.get_thumbnail, name=name, mime_type="application/step", sig="", exp="", current={"tenant_id": tenant})
    return r if isinstance(r, int) else open(r.path, "rb").read()


ok("a name without an extension refused", capture("abcdefghijkl_0123456789", "a") == 400)
N = "abcdefghijkl_0123456789.step"
r = capture(N, "a")
ok("a STEP capture is stored", isinstance(r, dict) and r.get("ok"), r)
ok("its workspace sees it", view(N, "a") == JPG)
ok("another workspace with the same file does not", view(N, "b") == 404, view(N, "b"))
ok("the shared cache stays empty, so prewarm renders the real one", not os.path.exists(TH.thumbnail_cache_path(N, "jpg")))
with open(TH.thumbnail_cache_path(N, "jpg"), "wb") as fh:
    fh.write(b"rendered")
ok("the rendered picture wins over the capture", view(N, "a") == b"rendered")

print("FAILED: %d -- %s" % (len(FAILS), "; ".join(FAILS)) if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
