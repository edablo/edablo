#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2458 -- security re-audit: whose buttons carry the webhook secret (R2-17).
    python3 backend/scripts/test_t2458_webhook_secret.py
"""
import os
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.scripts.skip_policy import skip_import   # noqa: E402

for k in ("EDABLO_MODE", "EDABLO_SELF_HOSTED", "N8N_WEBHOOK_TENANTS", "N8N_WEBHOOK_HOSTS",
          "TENANT_WEBHOOK_DENY_IPS", "EDABLO_PUBLIC_URL", "BASEROW_PUBLIC_URL", "BASEROW_URL",
          "PANEL_ROOT_DOMAIN", "EDABLO_DOMAIN"):
    os.environ.pop(k, None)
try:
    import requests
    from fastapi import HTTPException
    from backend import action_webhook_guard, outbound_http as OH, public_demo, router_actions as RA
except ImportError as e:
    skip_import("test_t2458_webhook_secret", e)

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


# ── R2-17 ────────────────────────────────────────────────────────────────────
print("R2-17 the shared webhook secret stays with the workspaces it is for")
sent = []
RA._post_webhook = lambda url, method, payload, headers, timeout: (
    sent.append((url, headers)), types.SimpleNamespace(status_code=200, text="{}", json=lambda: {}))[1]
RA._build_webhook_payload = lambda *a, **k: {}
RA.can_design = lambda ctx: True
os.environ["N8N_WEBHOOK_SECRET"] = "marker"
# Host and list are set here, not read from the defaults in outbound_http.py: the public
# tree ships both defaults empty, and this test must pass there too (T2454).
os.environ["N8N_WEBHOOK_HOSTS"] = "n8n.example.com"
os.environ["N8N_WEBHOOK_TENANTS"] = "northwind"
H = "https://n8n.example.com"
if OH.DEFAULT_WEBHOOK_TENANTS.strip():
    ok("the shipped default list names the operator's workspace",
       "northwind" in [e.partition(":")[0].strip() for e in OH.DEFAULT_WEBHOOK_TENANTS.split(",")],
       OH.DEFAULT_WEBHOOK_TENANTS)


def play(tenant, url):
    sent.clear()
    return attempt(RA.test_webhook, {"testUrl": url}, {"tenant_id": tenant, "session": {}})


def press(tenant, url):
    """A saved n8n button, pressed."""
    sent.clear()
    b = {"buttonId": "b", "action": {"kind": "n8n", "url": url}}
    RA._load_record_layout_button = lambda *a, **k: b
    RA.interface_namespace = lambda *a: "live"
    RA._role_allowed = lambda *a: True
    RA.require_table_in_tenant = lambda *a: None
    import backend.permissions as P
    for n in ("is_record_widget_accessible", "is_widget_accessible"):
        if hasattr(P, n):
            setattr(P, n, lambda *a, **k: True)
    import backend.widget_context as WC   # T2455 (R2-18): the card gate is not what this test is about
    WC.require_record_block_open = lambda *a, **k: None
    return attempt(RA.run_action, {"buttonId": "b", "recordLayout": {"tableId": 1, "layoutId": "l", "widgetId": "w"}},
                   {"tenant_id": tenant, "session": {}})


r = play("other", H + "/webhook-test/edablo-mail")
ok("another workspace: test refused, nothing sent", r == 403 and not sent, (r, sent))
r = press("other", H + "/webhook/edablo-mail")
ok("another workspace: button refused, nothing sent", r == 403 and not sent, (r, sent))
r = play("northwind", H + "/webhook/edablo-mail")
ok("a test may not call a production address", r == 400 and not sent, (r, sent))
r = play("northwind", H + "/webhook-test/edablo-mail")
ok("the operator's workspace still works, with the secret",
   len(sent) == 1 and "marker" in sent[0][1].values(), (r, sent))
os.environ["N8N_WEBHOOK_TENANTS"] = "northwind, client:cl-"
r = press("client", H + "/webhook/cl-labels")
ok("a limited workspace calls its own address", len(sent) == 1 and "marker" in sent[0][1].values(), (r, sent))
for path in ("edablo-mail", "cl-x/../edablo-mail", "cl-x/..%2fedablo-mail", "%63l-x", "/cl-x", "cl"):
    r = press("client", H + "/webhook/" + path)
    ok("  ... and not %r" % path, r in (400, 403) and not sent, (r, sent))
r = press("client", H + "/api/v1/workflows")
ok("  ... nor a path that is no webhook", r == 403 and not sent, (r, sent))

action_webhook_guard.resolve_silent_button_url = lambda body, ctx: H + "/webhook/edablo-mail"
_get, requests.get = requests.get, lambda *a, **k: (sent.append(a), types.SimpleNamespace(status_code=200))[1]
sent.clear()
r = attempt(RA.fire_url, {}, {"tenant_id": "other"})
requests.get = _get
ok("a background button of another workspace is refused", r == 403 and not sent, (r, sent))

_pub, public_demo.is_public = public_demo.is_public, lambda t: t == "demo-x"
os.environ["N8N_WEBHOOK_TENANTS"] = "demo-x"
r = play("demo-x", H + "/webhook-test/a")
ok("the public demo tests nothing", r == 403 and not sent, (r, sent))
os.environ.pop("N8N_WEBHOOK_TENANTS")
os.environ["EDABLO_MODE"] = "single"
r = play("main", H + "/webhook-test/a")
ok("self-hosted, one company: works without a list", len(sent) == 1, r)
os.environ["EDABLO_MODE"] = "multi"
os.environ["EDABLO_SELF_HOSTED"] = "1"
import backend.tenant_manager as TM   # noqa: E402
TM.is_management_tenant = lambda t: t == "operator"
r = play("acme", H + "/webhook-test/a")
ok("self-hosted, many companies: a company is refused", r == 403 and not sent, (r, sent))
r = play("operator", H + "/webhook-test/a")
ok("self-hosted, many companies: the operator is not", len(sent) == 1, r)
os.environ.pop("EDABLO_MODE")
os.environ.pop("EDABLO_SELF_HOSTED")

print("FAILED: %d -- %s" % (len(FAILS), "; ".join(FAILS)) if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
