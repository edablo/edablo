#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2443 -- one answer to "which address was asked for".
    python3 backend/scripts/test_request_host.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.scripts.skip_policy import skip_import   # noqa: E402

try:
    from starlette.requests import Request
    from backend import tenant_context as TC
except ImportError as e:
    skip_import("test_request_host", e)

FAILS = []


def check(name, got, want=True):
    print(("  ok   " if got == want else "  FAIL ") + name + ("" if got == want else " -- got %r, want %r" % (got, want)))
    if got != want:
        FAILS.append(name)


TC._ROOT_DOMAIN = "example.com"
TC.is_single = TC.is_self_hosted = lambda: False
TC.any_tenants = lambda: True
TC.tenant_for_subdomain = lambda label, include_inactive=False: {"acme": "acme", "dev": "sandbox"}.get(label)


def scope(**h):
    return {"type": "http", "headers": [(k.replace("_", "-").encode(), v.encode()) for k, v in h.items()]}


print("1. the name")
for raw, want in [("ACME.example.com:443", "acme.example.com"), ("acme.example.com.", "acme.example.com"),
                  ("[::1]:8083", "::1"), ("::1", "::1"), ("10.0.0.5:8083", "10.0.0.5"), ("[::1", "[::1"), ("", ""), (None, "")]:
    check(repr(raw), TC.host_name(raw), want)

print("2. Host only, the same for a middleware and for a route")
s = scope(x_forwarded_host="other.example.com", host="acme.example.com")
check("scope", TC.request_host(s), "acme.example.com")
check("request", TC.request_host(Request(s)), "acme.example.com")
check("a forwarded host alone is no host", TC.request_host(scope(x_forwarded_host="acme.example.com")), "")

print("3. which workspace")
for host, tid, known in [("acme.example.com", "acme", True), ("acme.example.com:443", "acme", True),
                         ("www.example.com", None, True), ("dev.example.com", "sandbox", True),
                         ("example.com", None, True), ("nobody.example.com", None, False),
                         ("acme.anything.example.com", None, False), ("www.acme.example.com", None, False),
                         (".example.com", None, False), ("[::1]:8083", None, True), ("localhost:8083", None, True)]:
    check(host, (TC.tenant_id_from_host(host), TC.is_known_host(host)), (tid, known))

print("4. live updates: the user table and the control plane are closed there too")


class Conn:
    def cursor(self):
        return self

    def execute(self, sql, params):
        self.rows = [(i,) for i in params[0]]

    def fetchall(self):
        return self.rows

    def close(self):
        pass

TC.pg_connect = lambda *a, **k: Conn()
TC.tenant_app_ids = lambda t: [1]
TC.tenant_identity_table_id = lambda t: 50
TC.private_table_ids = lambda t: {60, 61}
check("only ordinary tables", TC.filter_table_ids_in_tenant(["10", "50", "60", "x", "11"], "acme"), ["10", "11"])

print("FAILED: %d" % len(FAILS) if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
