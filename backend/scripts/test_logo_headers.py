#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_logo_headers.py -- T2356: an uploaded SVG logo never runs as a page.

GET /api/sidebar/logo is public and answers on the panel's own address. An SVG can carry
script, so the answer itself must say that nothing in it runs, whatever proxy is in front.

    python3 backend/scripts/test_logo_headers.py
"""
import os
import sys
import tempfile

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402

TMP = tempfile.mkdtemp(prefix="logo_")
os.environ.setdefault("PANEL_DATA_DIR", TMP)
try:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend import router_sidebar as RS
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_logo_headers", e)

fails = 0


def check(name, good, detail=""):
    global fails
    print(("  ok   " if good else "  FAIL ") + name + ("" if good else f" -- {detail}"))
    fails += not good


RS.tenant_id_from_host = lambda host: "t"
RS.sidebar_config_dir = lambda tid, ns: TMP
app = FastAPI()
app.include_router(RS.router)
client = TestClient(app)

check("no logo -> 404", client.get("/api/sidebar/logo").status_code == 404)
for ext, media, body in (("svg", "image/svg+xml", b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>"),
                         ("png", "image/png", b"\x89PNG\r\n\x1a\n")):
    path = os.path.join(TMP, f"{RS._logo_stem('light')}.{ext}")
    with open(path, "wb") as f:
        f.write(body)
    r = client.get("/api/sidebar/logo")
    csp = [p.strip() for p in r.headers.get("content-security-policy", "").split(";")]
    check(f"{ext}: served as {media}", r.status_code == 200 and r.headers["content-type"] == media, r.headers)
    check(f"{ext}: nothing is loaded or run", "default-src 'none'" in csp and "sandbox" in csp
          and not any(p.startswith("script-src") for p in csp), csp)
    check(f"{ext}: the type is not re-guessed", r.headers.get("x-content-type-options") == "nosniff")
    os.remove(path)

print("PASS" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
