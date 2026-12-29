#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2691 -- sign-in: who is counted against what, and whose address is counted.

  python3 backend/scripts/test_t2691_signin.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
for k in ("EDABLO_TRUSTED_PROXIES", "EDABLO_TLS", "EDABLO_MODE"):
    os.environ.pop(k, None)

from fastapi import HTTPException                       # noqa: E402
from backend import attempt_guard as ag                 # noqa: E402
from backend import router_auth, router_twofa, tenant_context, tenant_manager, twofa   # noqa: E402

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


def device_cookies(response):
    out = {}
    for k, v in response.raw_headers:
        if k.lower() == b"set-cookie" and v.startswith(b"edablo_device_"):
            name, value = v.decode().split(";")[0].split("=", 1)
            out[name] = value
    return out


tenant_context.tenant_id_from_host = lambda host, include_inactive=False: "acme"
tenant_manager.record_login = lambda *a, **kw: None
router_auth.log_auth = router_twofa.log_auth = lambda *a, **kw: None
router_auth.security_alerts.sign_in_failed = lambda *a, **kw: None
router_auth.tenant_login = lambda u, p, remember=False, tenant_id=None: (
    ("tok", "acme", False, None) if p == "right" else (None, None, False, "bad"))


def sign_in(password, cookies=None, ip="9.9.9.9"):
    ag.SIGN_IN_IP._keys.clear()
    return router_auth.login(Req(cookies, xff=ip), username="Boss@example.org", password=password, remember="")


# ── a browser that signed in before is counted on its own ───────────────────
mine = device_cookies(sign_in("right"))
check('a completed sign-in leaves a note', len(mine) == 1, mine)
for _ in range(ag.SIGN_IN_ACCOUNT.max_fails):
    sign_in("wrong", ip="1.1.1.1")
check('others are locked out of the account', sign_in("right").status_code == 429)
check('the browser that signed in before gets in', sign_in("right", mine).status_code == 200)
name = next(iter(mine))
forged = {name: mine[name][:-4] + "0000"}
check('a changed note counts for nothing', sign_in("right", forged).status_code == 429)
check('a note is for one account and one company',
      ag.known_device(Req(mine), "acme", "other@example.org") == "" and ag.known_device(Req(mine), "zeta", "boss@example.org") == "")
for _ in range(ag.SIGN_IN_ACCOUNT.max_fails):
    sign_in("wrong", mine)
check('the noted browser has the same limit of its own', sign_in("right", mine).status_code == 429)
ag.SIGN_IN_ACCOUNT._keys.clear()

# ── a signed-in password check is not locked by the sign-in form ────────────
for _ in range(ag.SIGN_IN_ACCOUNT.max_fails):
    sign_in("wrong")
try:
    check('confirming a password while signed in still works', ag.password_ok_guarded("acme:boss@example.org", lambda: True))
except HTTPException as e:
    check('confirming a password while signed in still works', False, e.status_code)
ag.SIGN_IN_ACCOUNT._keys.clear()

# ── wrong codes are counted over time ───────────────────────────────────────
WAIT, CLAIMS, CLEARED = [0], [], []
twofa.peek_challenge = lambda ch: {"login": "boss@example.org", "tenant_id": "acme"}
twofa.claim_try = lambda ch: 1
twofa.bump_challenge = lambda ch: True
twofa.consume_challenge = lambda ch: None
twofa.verify_code = lambda t, r, c: c == "123456"
twofa.claim_code_try = lambda t, r, pw: CLAIMS.append(pw) or WAIT[0]
twofa.clear_code_tries = lambda t, r: CLEARED.append(r)
BEGAN, TOLD = [False], []
twofa.code_wait_began = lambda t, r: BEGAN[0]
router_twofa._tell_code_wait = lambda t, email, lang: TOLD.append(email)
router_twofa.get_tenant_user = lambda login, t: {"id": 4, "active": True, "password_hash": "h1"}
router_twofa.mint_session = lambda *a, **kw: "tok"


def code(value, cookies=None):
    ag.SIGN_IN_IP._keys.clear()
    ag.SIGN_IN_ACCOUNT._keys.clear()
    try:
        return router_twofa.login_2fa(router_twofa.Login2FARequest(challenge="c", code=value), Req(cookies))
    except HTTPException as e:
        return e


check('a wrong code is counted, with the password it followed', code("000000").status_code == 400 and CLAIMS == ["h1"], CLAIMS)
check('no mail while no waiting period starts', TOLD == [], TOLD)
BEGAN[0] = True
code("000000")
check('a mail when the code step starts to wait', TOLD == ["boss@example.org"], TOLD)
BEGAN[0] = False
WAIT[0] = 900
r = code("123456")
check('while waiting no code is checked', r.status_code == 429 and r.headers.get("Retry-After") == "900"
      and "Forgot password" in r.detail, r.status_code)
ok_ = code("123456", mine)
check('a browser that signed in before is not held', ok_.status_code == 200)
check('a completed sign-in starts the count again', CLEARED == [4], CLEARED)
check('...and leaves a note', len(device_cookies(ok_)) == 1)

# ── behind another proxy, the visitor's address is the one counted ──────────
os.environ["EDABLO_MODE"] = "single"
os.environ["EDABLO_TRUSTED_PROXIES"] = "10.0.0.7"
chain = Req(xff="6.6.6.6, 203.0.113.5, 172.20.0.1")
check('by default the last hop is the caller', ag.client_ip(chain) == "172.20.0.1", ag.client_ip(chain))
os.environ["EDABLO_TLS"] = "external"
check('external: the address the proxy in front wrote', ag.client_ip(chain) == "203.0.113.5", ag.client_ip(chain))
check('external: one hop only is added by ours', ag.client_ip(Req(xff="6.6.6.6, 192.168.1.9, 172.20.0.1")) == "192.168.1.9")
check('external: a public last hop stays', ag.client_ip(Req(xff="6.6.6.6, 8.8.8.8")) == "8.8.8.8")
check('external: a single hop stays', ag.client_ip(Req(xff="172.20.0.1")) == "172.20.0.1")
from backend import setup_room                          # noqa: E402
check('the setup page counts the same way',
      setup_room._caller({"x-forwarded-for": "203.0.113.5, 172.20.0.1"}, "10.0.0.7") == "203.0.113.5")

print(f'{PASS} passed, {len(FAIL)} failed')
for f in FAIL:
    print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
