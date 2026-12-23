#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2458 -- security re-audit: our own address as a target (R2-01, R2-21).
    python3 backend/scripts/test_t2458_own_address.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.scripts.skip_policy import skip_import   # noqa: E402

for k in ("EDABLO_MODE", "EDABLO_SELF_HOSTED", "N8N_WEBHOOK_TENANTS", "N8N_WEBHOOK_HOSTS",
          "TENANT_WEBHOOK_DENY_IPS", "EDABLO_PUBLIC_URL", "BASEROW_PUBLIC_URL", "BASEROW_URL",
          "PANEL_ROOT_DOMAIN", "EDABLO_DOMAIN", "TENANT_WEBHOOK_DENY_DOMAINS"):
    os.environ.pop(k, None)
try:
    from fastapi import HTTPException
    from backend import automation_url_guard as AG, webhook_url_guard as WG
except ImportError as e:
    skip_import("test_t2458_own_address", e)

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


# ── R2-01 ────────────────────────────────────────────────────────────────────
print("R2-01 the mail step is the company's whole origin, not only its host")


def step(url, own):
    try:
        AG.check_step_url(url, own_base=own, resolve=lambda h: ["93.184.215.14"])
        return True
    except AG.StepUrlRefused:
        return False


mail = AG.EMAIL_PATH
ok("own address passes", step(f"'https://a.example.com{mail}'", "https://a.example.com"))
ok("own address with the default port written out", step(f"'https://a.example.com:443{mail}'", "https://a.example.com"))
ok("another port refused", not step(f"'https://a.example.com:5432{mail}'", "https://a.example.com"))
# the platform domain is set here: the one built in differs between the trees (T2551)
os.environ["TENANT_WEBHOOK_DENY_DOMAINS"] = "ours.test"
ok("another port, our own domain", not step(f"'http://app.ours.test:8083{mail}'", "https://app.ours.test"))
ok("http instead of https on our domain", not step(f"'http://app.ours.test{mail}'", "https://app.ours.test"))
ok("a trial on a port passes", step(f"'http://localhost:8080{mail}'", "http://localhost:8080"))
ok("a trial: the neighbouring port refused", not step(f"'http://localhost:5432{mail}'", "http://localhost:8080"))
os.environ.pop("TENANT_WEBHOOK_DENY_DOMAINS")

# ── R2-21 ────────────────────────────────────────────────────────────────────
print("R2-21 the server's own address is known without TENANT_WEBHOOK_DENY_IPS")
OWN_IP = "93.184.215.77"
dns = {"panel.example.com": [OWN_IP], "n8n.example.com": [OWN_IP], "far.example.com": ["93.184.215.14"]}


def lookup(host, port=443):
    if host not in dns:
        raise OSError("no such name")
    return dns[host]


WG._default_resolve = lookup


def hook(url):
    try:
        WG.check_tenant_webhook_url(url, resolve=lookup)
        return True
    except WG.WebhookUrlRefused:
        return False


ok("before: an unknown address is just an address", hook(f"https://{OWN_IP}/x"))
os.environ["EDABLO_PUBLIC_URL"] = "https://panel.example.com"
ok("table webhook: own address refused", not hook(f"https://{OWN_IP}/x"))
ok("table webhook: own address inside IPv6 refused", not hook(f"https://[::ffff:{OWN_IP}]/x"))
ok("automation step: own address refused", not step(f"'https://{OWN_IP}/x'", None))
ok("a name that leads to it refused", not hook("https://n8n.example.com/x"))
ok("others unaffected", hook("https://far.example.com/x") and hook("https://93.184.215.14/x"))
os.environ["EDABLO_MODE"] = "single"
ok("self-hosted: n8n on the same server stays allowed by name", hook("https://n8n.example.com/x"))
ok("self-hosted: the bare address refused", not hook(f"https://{OWN_IP}/x"))
os.environ.pop("EDABLO_MODE")
if hasattr(WG, "_own_fresh"):
    WG._own_fresh.clear()
dns.pop("panel.example.com")
ok("a failed lookup keeps the last answer", not hook(f"https://{OWN_IP}/x"))
os.environ.pop("EDABLO_PUBLIC_URL")

print("FAILED: %d -- %s" % (len(FAILS), "; ".join(FAILS)) if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
