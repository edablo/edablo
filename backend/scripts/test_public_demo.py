#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_public_demo.py -- T2386: the public demo tenant's switch
(PUBLIC_DEMO.json) and the guards that read it.

    python3 backend/scripts/test_public_demo.py
"""
import json
import os
import sys
import tempfile

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

_TMP = tempfile.mkdtemp(prefix="t2386_")
os.environ["PANEL_DATA_DIR"] = _TMP          # before tenant_paths is imported

from backend.scripts.skip_policy import skip_import  # noqa: E402

try:
    from fastapi import HTTPException
    from backend import public_demo as pd
except Exception as exc:                                  # pragma: no cover
    skip_import("test_public_demo", exc)

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS  " if cond else "FAIL  ") + name + ("" if cond else "  " + str(detail)))


def put(tenant, body):
    d = os.path.join(_TMP, tenant)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, pd.FILE), "w", encoding="utf-8") as fh:
        fh.write(body if isinstance(body, str) else json.dumps(body))


def raises_403(fn):
    try:
        fn()
    except HTTPException as e:
        return e.status_code == 403
    return False


put("demo-public", {"login": "Demo@Demo.Edablo.Example", "password": "pw-shown"})
put("northwind", {"login": "x@y.z", "password": "p"})          # a client tenant with the file
put("demo-broken", "{not json")
put("demo-nologin", {"password": "p"})

cfg = pd.config("demo-public")
check("config read, login lower-cased", cfg == {"login": "demo@demo.edablo.example", "password": "pw-shown"}, cfg)
check("a non-demo- tenant id is never public, file or not", pd.config("northwind") is None)
check("unreadable file = not public (no raise)", pd.config("demo-broken") is None)
check("file without login = not public", pd.config("demo-nologin") is None)
check("no file = not public", pd.config("demo-ux") is None)
check("empty tenant = not public", pd.config(None) is None and pd.config("") is None)

demo_ctx = {"tenant_id": "demo-public", "session": {"login": "demo@demo.edablo.example"}}
owner_ctx = {"tenant_id": "demo-public", "session": {"login": "owner@demo.edablo.example"}}
edablo_ctx = {"tenant_id": "northwind", "session": {"login": "x@y.z"}}

check("demo login recognised", pd.is_demo_account(demo_ctx))
check("other login on the demo tenant is not the shared account", not pd.is_demo_account(owner_ctx))
check("refuse_for_demo_account -> 403 for the shared login",
      raises_403(lambda: pd.refuse_for_demo_account(demo_ctx, "x")))
check("refuse_for_demo_account passes for anyone else",
      not raises_403(lambda: pd.refuse_for_demo_account(owner_ctx, "x"))
      and not raises_403(lambda: pd.refuse_for_demo_account(edablo_ctx, "x")))
check("refuse_outbound -> 403 for anyone on the demo tenant", raises_403(lambda: pd.refuse_outbound(owner_ctx)))
check("refuse_outbound passes elsewhere", not raises_403(lambda: pd.refuse_outbound(edablo_ctx)))
check("mail blocked on the demo, not elsewhere", pd.mail_blocked("demo-public") and not pd.mail_blocked("northwind"))
big = 600 * 1024 * 1024
check("upload cap shrinks on the demo", pd.upload_cap("demo-public", big) == pd.UPLOAD_MAX_BYTES)
check("upload cap never grows", pd.upload_cap("demo-public", 1024) == 1024)
check("upload cap untouched elsewhere", pd.upload_cap("northwind", big) == big)

# Every guard the module header promises must be wired where it says.
WIRED = {
    "router_auth.py": ["public_demo.is_demo_login", "public_demo.mail_blocked",
                       "sign out other sessions", "change its picture", "/demo-login",
                       '"public_demo":'],
    "router_provision.py": ["change its password"],
    "router_twofa.py": ["turn on two-factor sign-in"],
    "notif_email.py": ["public_demo.mail_blocked"],
    "router_automation_email.py": ["public_demo.mail_blocked"],
    "ai_gate.py": ["public_demo.is_public"],
    "router_files.py": ["public_demo.upload_cap"],
    "router_public_upload.py": ["public_demo.upload_cap"],
    "router_actions.py": ["public_demo.refuse_outbound"],
}
for fname, needles in WIRED.items():
    with open(os.path.join(_ROOT, "backend", fname), encoding="utf-8") as fh:
        src = fh.read()
    for n in needles:
        check(f"{fname} carries {n!r}", n in src)
with open(os.path.join(_ROOT, "backend", "router_actions.py"), encoding="utf-8") as fh:
    check("router_actions guards all three outbound routes",      # T2458: test-webhook too
          fh.read().count("public_demo.refuse_outbound(ctx)") == 3)

# The landing page's "Try the demo" opens the final demo host directly (the maintainer 13:42).
with open(os.path.join(_ROOT, "site", "index.html"), encoding="utf-8") as fh:
    check("index.html: Try the demo -> https://demo.edablo.com/",
          '<a class="btn" href="https://demo.edablo.com/">Try the demo</a>' in fh.read())

print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
