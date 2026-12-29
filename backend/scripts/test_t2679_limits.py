#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2679 -- the sign-in counters: what a success clears, IPv6, and the doubling lockout.

  python3 backend/scripts/test_t2679_limits.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
for k in ("EDABLO_TRUSTED_PROXIES", "EDABLO_TLS", "EDABLO_MODE"):
    os.environ.pop(k, None)

from backend import attempt_guard as ag                 # noqa: E402
from backend import router_auth, tenant_context, tenant_manager   # noqa: E402

PASS, FAIL = 0, []


def check(label, cond, extra=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(label + ('' if extra is None else f'  [{extra}]'))


class Req:
    def __init__(self, cookies=None, xff="9.9.9.9", peer="10.0.0.7", path="/api/auth/login"):
        self.headers = {"host": "acme.example.test", "x-forwarded-for": xff}
        self.client = type("C", (), {"host": peer})()
        self.cookies = cookies or {}
        self.url = type("U", (), {"path": path, "scheme": "https"})()

tenant_context.tenant_id_from_host = lambda host, include_inactive=False: "acme"
tenant_manager.record_login = lambda *a, **kw: None
router_auth.log_auth = lambda *a, **kw: None
router_auth.security_alerts.sign_in_failed = lambda *a, **kw: None
router_auth.tenant_login = lambda u, p, remember=False, tenant_id=None: (
    ("tok", "acme", False, None) if p == "right" else (None, None, False, "bad"))


def sign_in(user, password, ip):
    return router_auth.login(Req(xff=ip), username=user, password=password, remember="").status_code


# ── one good sign-in does not reset what the address did to other accounts ───
for i in range(ag.SIGN_IN_IP.max_fails - 1):
    sign_in(f"u{i}@x.pl", "wrong", "9.9.9.9")
check('a good sign-in works below the limit', sign_in("me@example.org", "right", "9.9.9.9") == 200)
sign_in("u99@example.org", "wrong", "9.9.9.9")
check('the address is still counted after it', sign_in("me@example.org", "right", "9.9.9.9") == 429)
check('another address is free', sign_in("me@example.org", "right", "9.9.9.8") == 200)

# ── IPv6 is counted per /64 ──────────────────────────────────────────────────
for i in range(ag.SIGN_IN_IP.max_fails):
    sign_in(f"v{i}@x.pl", "wrong", "2001:db8:1:2::%x" % (i + 1))
check('another address of the same /64 is counted', sign_in("me@example.org", "right", "2001:db8:1:2:ffff::1") == 429)
check('another /64 is free', sign_in("me@example.org", "right", "2001:db8:1:3::1") == 200)
check('IPv4 and odd text stay as they are',
      (ag.address_group("1.2.3.4"), ag.address_group("?")) == ("1.2.3.4", "?"))

# ── the doubling starts over after a quiet time ──────────────────────────────
clock = [1000.0]
ag.time.monotonic = lambda: clock[0]
g = ag.AttemptGuard("t", max_fails=2, window=60, lockout=60, max_lockout=900)


def trip():
    g.fail("k")
    return g.fail("k")


check('doubling while it goes on', (trip(), trip()) == (60.0, 120.0))
clock[0] += 120 + 60
check('still doubling after a short pause', trip() == 240.0)
clock[0] += 240 + g.QUIET
check('after a quiet time the first lockout is short again', trip() == 60.0)
clock[0] += 60 + g.QUIET - 10
g.fail("k")
clock[0] += 20
check('a failure ends the quiet time', g.fail("k") == 120.0)

print(f'{PASS} passed, {len(FAIL)} failed')
for f in FAIL:
    print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
