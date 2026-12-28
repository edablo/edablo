#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2671 -- one reader for webhook addresses: the gate, the secret and the sender agree.
    python3 backend/scripts/test_webhook_address.py
"""
import os
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.scripts.skip_policy import skip_import   # noqa: E402

for k in ("EDABLO_MODE", "EDABLO_SELF_HOSTED"):
    os.environ.pop(k, None)
os.environ["N8N_WEBHOOK_SECRET"] = "marker"
os.environ["N8N_WEBHOOK_HOSTS"] = "n8n.example.com"
os.environ["N8N_WEBHOOK_TENANTS"] = "t1"
try:
    import requests
    from fastapi import HTTPException
    from urllib3.util import parse_url
    from backend import action_webhook_guard, automation_url_guard as AG, mailer
    from backend import outbound_http as OH, public_demo, router_actions as RA, webhook_url_guard as WG
except ImportError as e:
    skip_import("test_webhook_address", e)

FAILS = []


def ok(name, cond, detail=""):
    print(("  ok   " if cond else "  FAIL ") + name + ("" if cond else "  " + repr(detail)[:200]))
    if not cond:
        FAILS.append(name)


H = "https://n8n.example.com"
CTX = {"tenant_id": "t1", "session": {}}
REFUSED = [
    "https://other.example\\@n8n.example.com/webhook-test/a",
    "https://other.example\\.n8n.example.com/webhook-test/a",
    H + "\\webhook-test/a",
    H + "/webhook-test/a\\b",
    "https://user@n8n.example.com/webhook-test/a",
    "https://user:pw@n8n.example.com/webhook-test/a",
    "https://other.example@n8n.example.com/webhook-test/a",
    "https://n8n.example.com:8443/webhook-test/a",
    "https://n8n.example.com:x/webhook-test/a",
    "https://n8n.exa\tmple.com/webhook-test/a",
    H + "/webhook-test/a b",
    H + "/webhook-test/a\nb",
    H + "/webhook-test/a\x00",
    H + "/webhook-test/a\u200b",
    H + "/webhook-test/a?b=\r\nX: y",
    H + "/webhook-test/../webhook/a",
    H + "/webhook-test/%2e%2e/webhook/a",
    "https://n8n%2eexample.com/webhook-test/a",
    "https://[::1]/webhook-test/a",
    "http://n8n.example.com/webhook-test/a",
    "//n8n.example.com/webhook-test/a",
    "https:///webhook-test/a",
    "",
]
# address as typed -> address that is sent
SENT = {
    H + "/webhook-test/a": H + "/webhook-test/a",
    "  " + H + "/webhook-test/a  ": H + "/webhook-test/a",
    "HTTPS://N8N.Example.com:443/webhook-test/a-b_c.d/e": H + "/webhook-test/a-b_c.d/e",
    H + "/webhook-test/a?tableId=12&name=Jan%20K&x=a@example.org#top": H + "/webhook-test/a?tableId=12&name=Jan%20K&x=a@example.org",
    H + "/webhook-test/a?name=\u0141ukasz": H + "/webhook-test/a?name=\u0141ukasz",
}

sent = []
answer = types.SimpleNamespace(status_code=200, text="{}", json=lambda: {})


def record(url, **kw):
    sent.append((url, kw.get("headers") or {}))
    return answer


requests.get = requests.post = record
RA._build_webhook_payload = lambda *a, **k: {}
RA.can_design = lambda ctx: True
RA.interface_namespace = lambda *a: "live"
RA._role_allowed = lambda *a: True
RA.require_table_in_tenant = lambda *a: None
public_demo.refuse_outbound = lambda ctx: None
import backend.permissions as P   # noqa: E402
import backend.widget_context as WC   # noqa: E402
for n in ("is_record_widget_accessible", "is_widget_accessible"):
    if hasattr(P, n):
        setattr(P, n, lambda *a, **k: True)
WC.require_record_block_open = lambda *a, **k: None


def attempt(fn, *a, **kw):
    sent.clear()
    try:
        fn(*a, **kw)
        return 200
    except HTTPException as e:
        return e.status_code


def test_call(url):
    return attempt(RA.test_webhook, {"testUrl": url}, CTX)


def button(url):
    RA._load_record_layout_button = lambda *a, **k: {"buttonId": "b", "action": {"kind": "n8n", "url": url}}
    return attempt(RA.run_action, {"buttonId": "b", "recordLayout": {"tableId": 1, "layoutId": "l", "widgetId": "w"}}, CTX)


def cell(url):
    action_webhook_guard.resolve_silent_button_url = lambda body, ctx: url
    return attempt(RA.fire_url, {}, CTX)


SENDERS = (("test", test_call), ("button", button), ("background button", cell))

print("1. every sender refuses what the reader refuses, and sends nothing")
for u in REFUSED:
    for name, send in SENDERS:
        r = send(u)
        ok("%s: %r" % (name, u), r == 400 and not sent, (r, sent))
    ok("no secret for %r" % u, not OH.secret_headers(u, tenant="t1"))
    ok("not callable: %r" % u, not OH.tenant_may_call("t1", u))

print("2. ordinary addresses are sent as checked, with the secret")
for u, want in SENT.items():
    for name, send in SENDERS:
        r = send(u)
        ok("%s: %r" % (name, u), r == 200 and [x[0] for x in sent] == [want]
           and "marker" in sent[0][1].values(), (r, sent))
        if sent:
            real = requests.Request("GET", sent[0][0]).prepare().url
            ok("  the library connects to the checked host", parse_url(real).host == "n8n.example.com", real)

print("3. the mail webhook from the installation's own settings")
for u, good in (("http://n8n:5678/webhook/mail", True), ("https://n8n.example.com/webhook/mail", True),
                ("https://user:pw@n8n.example.com/webhook/mail", True),
                ("https://other.example\\@n8n.example.com/webhook/mail", False)):
    os.environ["EDABLO_MAIL_WEBHOOK_URL"] = u
    os.environ["EDABLO_SELF_HOSTED"] = "1"
    sent.clear()
    mailer.deliver("a@example.com", "s", text="t")
    ok("%r %s" % (u, "is used" if good else "is not"), [x[0] for x in sent] == ([u] if good else []), sent)
os.environ.pop("EDABLO_MAIL_WEBHOOK_URL")
os.environ.pop("EDABLO_SELF_HOSTED")

print("4. table webhooks and the HTTP step of an automation refuse the same text")


def table_hook(url):
    try:
        return WG.check_tenant_webhook_url(url, resolve=lambda h, p: ["93.184.215.14"]) and None
    except WG.WebhookUrlRefused as exc:
        return str(exc)


def step(url):
    try:
        return AG.check_step_url({"formula": url, "mode": "raw"}, resolve=lambda h: ["93.184.215.14"])
    except AG.StepUrlRefused as exc:
        return str(exc)


for name, guard in (("table webhook", table_hook), ("automation step", step)):
    for u in ("https://other.example\\@example.org/x", "https://example.org/a\\b", "https://example.org/a b",
              "https://example.org/a\nb", "https://exa\tmple.org/a", "https://example.org/a\x00",
              "https://exa%2dmple.org/x", "https://exam;ple.org/x"):
        ok("%s refuses %r" % (name, u), guard(u))
    for u in ("https://example.org/hook", "https://hooks.example.org/a?b=c%20d&e=f@example.org", "https://my_host.example.org/x",
              "https://\u017c\u00f3\u0142w.example.org/x", "https://93.184.215.14/hook", " https://example.org/hook "):
        ok("%s takes %r" % (name, u), guard(u) is None, guard(u))

print("FAILED: %d" % len(FAILS) if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
