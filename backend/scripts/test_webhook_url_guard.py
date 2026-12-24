#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_webhook_url_guard.py -- T2324.

Tenant webhooks (Workspace > Webhooks -> router_rawwebhooks.py -> Baserow) are
delivered from the production box, i.e. from our IP. The guard keeps them off
Northwind/EDABLO hosts and off every non-global address, on save AND whenever a
saved one is (re)enabled or test-called -- DNS can move after the save. DNS is
mocked throughout: no network, deterministic.

    python3 backend/scripts/test_webhook_url_guard.py
"""

import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

os.environ["TENANT_WEBHOOK_DENY_DOMAINS"] = "own.test, second.test"
os.environ["TENANT_WEBHOOK_DENY_IPS"] = "192.0.2.10,192.0.2.20"
os.environ["EDABLO_PUBLIC_URL"] = "https://panel.public.test"
for _k in ("N8N_WEBHOOK_HOSTS", "PANEL_ROOT_DOMAIN", "BASEROW_URL", "BASEROW_PUBLIC_URL"):
    os.environ.pop(_k, None)

from backend.webhook_url_guard import (  # noqa: E402
    WebhookUrlRefused, check_tenant_webhook_url)

FAILS = []

DNS = {
    "example.com": ["93.184.215.14"],
    "docker-bridge.test": ["172.18.0.1"],
    "mixed.test": ["93.184.215.14", "10.1.2.3"],
    "mapped.test": ["::ffff:127.0.0.1"],
    "points-at-prod.test": ["192.0.2.10"],
    "v6.test": ["2606:2800:220:1:248:1893:25c8:1946"],
    "ula.test": ["fd00::1"],
}


def fake_resolve(host, port):
    if host not in DNS:
        raise OSError("NXDOMAIN")
    return list(DNS[host])


def refused(url, needle=None, resolve=fake_resolve):
    try:
        check_tenant_webhook_url(url, resolve=resolve)
    except WebhookUrlRefused as exc:
        if needle and needle.lower() not in str(exc).lower():
            FAILS.append("%s refused, but message lacks %r: %s" % (url, needle, exc))
        return
    FAILS.append("ACCEPTED but must be refused: %s" % url)


def accepted(url, resolve=fake_resolve):
    try:
        check_tenant_webhook_url(url, resolve=resolve)
    except WebhookUrlRefused as exc:
        FAILS.append("REFUSED but must pass: %s (%s)" % (url, exc))


def must_not_resolve(host, port):
    raise AssertionError("DNS must not be consulted for %s" % host)


# -- Verify 1: the ticket's list --------------------------------------------
refused("https://n8n.own.test/webhook/x", "edablo infrastructure", must_not_resolve)
refused("https://dev.own.test/x", "infrastructure", must_not_resolve)
refused("http://example.com", "https://")
refused("https://127.0.0.1/", "private or internal")
refused("https://10.0.0.1/", "private or internal")
refused("https://[::1]/", "private or internal")
refused("https://docker-bridge.test/hook", "172.18.0.1")
accepted("https://example.com/hook")
accepted("https://example.com:443/hook")   # T2434: explicit 443 is the same port

# -- our domains, every spelling --------------------------------------------
for u in ("https://own.test/", "https://Northwind.OWN.Test/x", "https://own.test./x",
          "https://baserow.own.test/api", "https://panel.public.test/",
          "https://x.second.test/",
          "https://n8n.own.test:443/webhook/x"):
    refused(u, "infrastructure", must_not_resolve)
# T2434: a non-443 port or userinfo is refused before the host is even read
refused("https://n8n.own.test:5678/webhook/x", "443", must_not_resolve)
refused("https://user:pw@n8n.own.test/webhook/x", "user name or password", must_not_resolve)
# a lookalike that merely ends in the same letters is NOT ours
DNS["notown.test"] = ["93.184.215.14"]
accepted("https://notown.test/hook")

# -- our IPs, literal and via DNS -------------------------------------------
refused("https://192.0.2.20/", "EDABLO server")
refused("https://192.0.2.10:443/", "EDABLO server")
# T2434: only the https port, and no user:password@host
refused("https://192.0.2.10:8083/", "443")
refused("https://hooks.example.com:8443/x", "443", must_not_resolve)
refused("https://hooks.example.com:22/x", "443", must_not_resolve)
refused("https://user:pw@hooks.example.com/x", "user name or password", must_not_resolve)
refused("https://hooks.example.com@10.0.0.1/x", "user name or password", must_not_resolve)
refused("https://evil@hooks.example.com/x", "user name or password", must_not_resolve)
refused("https://points-at-prod.test/", "EDABLO server")

# -- other non-global ranges --------------------------------------------------
for u in ("https://192.168.1.1/", "https://172.16.0.5/", "https://172.31.255.255/",
          "https://169.254.169.254/latest/meta-data", "https://100.64.0.1/",
          "https://0.0.0.0/", "https://[fc00::1]/", "https://[fe80::1]/",
          "https://[::ffff:10.0.0.1]/", "https://224.0.0.1/"):
    refused(u)
refused("https://mixed.test/", "10.1.2.3")          # ANY bad address refuses
refused("https://mapped.test/", "127.0.0.1")
refused("https://ula.test/", "private or internal")
accepted("https://v6.test/")
accepted("https://93.184.215.14/hook")

# -- local names, garbage, unresolvable --------------------------------------
for u in ("https://localhost/", "https://api.localhost/", "https://printer.local/",
          "https://svc.internal/"):
    refused(u, "local host name", must_not_resolve)
refused("https://nxdomain.test/", "could not be resolved")
refused("", "empty")
refused(None, "empty")
refused("ftp://example.com/", "https://")
refused("https:///nohost", "no host")
refused("https://example.com:99999/", "not a valid")
refused("https://example.com/" + "a" * 2100, "too long")

# -- send-time check (Verify 3): same URL, DNS moved after the save ----------
DNS["moving.test"] = ["93.184.215.14"]
accepted("https://moving.test/hook")                # at save time: fine
DNS["moving.test"] = ["172.17.0.2"]
refused("https://moving.test/hook", "private")      # at (re)enable / test-call: refused

# -- several entries, read from the environment on every call -----------------
os.environ["TENANT_WEBHOOK_DENY_DOMAINS"] = "own.test,client-internal.example"
os.environ["TENANT_WEBHOOK_DENY_IPS"] = "93.184.215.99"
os.environ["N8N_WEBHOOK_HOSTS"] = "n8n.other-host.example"
refused("https://a.client-internal.example/", "infrastructure", must_not_resolve)
refused("https://n8n.other-host.example/webhook/x", "infrastructure", must_not_resolve)
refused("https://dev.own.test/x", "infrastructure", must_not_resolve)
refused("https://93.184.215.99/", "EDABLO server")
for k in ("TENANT_WEBHOOK_DENY_DOMAINS", "TENANT_WEBHOOK_DENY_IPS", "N8N_WEBHOOK_HOSTS"):
    os.environ.pop(k)

# -- the router uses it on every path that saves or sends --------------------
src = open(os.path.join(_ROOT, "backend", "router_rawwebhooks.py"), encoding="utf-8").read()
for fn in ("def create_webhook", "def test_call", "def update_webhook", "def reactivate_webhook"):
    i = src.find(fn)
    body = src[i:src.find("\n@router", i)] if i >= 0 else ""
    if "require_tenant_webhook_url(" not in body:
        FAILS.append("router_rawwebhooks.%s does not call require_tenant_webhook_url" % fn[4:])

# -- Verify 4: panel secrets never ride a tenant webhook ---------------------
text = open(os.path.join(_ROOT, "backend", "router_rawwebhooks.py"), encoding="utf-8").read()
# T2434: the cross-table overview hides every hidden table (identity AND the
# control-plane tables of the management tenant), not only the users table.
_ov = text[text.index("def list_all_webhooks"):]
_ov = _ov[:_ov.index("\n@router")] if "\n@router" in _ov else _ov
if "hidden_table_ids(" not in _ov or "not in hidden" not in _ov:
    FAILS.append("list_all_webhooks must filter hidden_table_ids (control-plane tables)")
code = "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))
for secret in ("N8N_WEBHOOK_SECRET", "X-EDABLO-Secret", "_post_webhook"):
    if secret in code:
        FAILS.append("router_rawwebhooks.py uses %s -- tenant webhooks must never carry panel headers" % secret)

if FAILS:
    print("FAIL test_webhook_url_guard (%d)" % len(FAILS))
    for f in FAILS:
        print("  - " + f)
    sys.exit(1)
print("OK test_webhook_url_guard")
