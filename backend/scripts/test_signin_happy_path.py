#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_signin_happy_path.py -- what happens when sign-in SUCCEEDS (T1586).

WHY THIS EXISTS. T1424 put a brake on the sign-in path and tested it thoroughly:
lockout, growth, cap, survival of the memory bound, one pair of counters shared
by both steps. The audit's action said "happy path AND lockout"; the second half
was delivered. So today the only thing proven about a CORRECT password is that it
forgets the counter -- and nothing at all about the session it mints: the cookie,
its flags, its lifetime, or the fact that a 2FA account must NOT get one at the
password step.

That last one is the reason this guard is worth its length. If `login` ever
minted a session before the second factor, every test in the suite would still
pass: the brake would still brake, the counters would still share, the response
would still say ok. The failure is invisible to everything except a test that
looks at the cookie on the 2FA branch.

No network and no database: `tenant_login`, `mint_session` and the tenant lookups
are stubbed. The stubs are attached to the module that READS the name, not the
module that defines it (KL-732) -- `router_auth.tenant_login` is a module-level
import, while `tenant_id_from_host` and `record_login` are imported INSIDE the
handler and so are read from their own module at call time.

    python3 backend/scripts/test_signin_happy_path.py
"""
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402

try:
    from backend import router_auth, router_twofa, session_cookie, twofa
    from backend import tenant_context, tenant_manager
    from backend.attempt_guard import SIGN_IN_IP, SIGN_IN_ACCOUNT
except Exception as exc:                       # noqa: BLE001 -- routed to the policy
    skip_import("test_signin_happy_path", exc)

# The test's own workspace: neither our tenant id nor the public default (T2551).
TENANT = "acme"
HOST = TENANT + ".example.test"
ACCOUNT = "%s:someone@example.com" % TENANT

failures = []


def check(name, cond, detail=''):
    print('  %s   %s%s' % ('ok ' if cond else 'FAIL', name,
                           '' if cond else '   -- ' + str(detail)))
    if not cond:
        failures.append(name)


class FakeRequest:
    """Only what the sign-in path reads: headers and the peer address."""
    def __init__(self, host=HOST, xff="9.9.9.9, 10.0.0.7"):
        self.headers = {"host": host, "x-forwarded-for": xff}
        self.client = type("C", (), {"host": "10.0.0.7"})()


def cookies_of(response):
    """The Set-Cookie headers a JSONResponse carries, as a list of strings."""
    return [v.decode() if isinstance(v, bytes) else v
            for k, v in response.raw_headers
            for k in [k.decode() if isinstance(k, bytes) else k]
            if k.lower() == "set-cookie"]


def body_of(response):
    import json
    return json.loads(response.body.decode())


class Stubs:
    """Swap names back on exit, so one failing case cannot poison the next.

    Takes MODULE OBJECTS, not dotted strings, and the difference is not style:
    a string-keyed version looked the modules up through sys.modules, which made
    `import tenant_context` read as a dead import to check_dead_imports -- and it
    was right to say so, because nothing in the file referenced the name. The
    dependency was real and invisible. Naming the module makes it both.

    Which module to name is the other half (KL-732): `router_auth.tenant_login`
    is a module-level import, so the stub goes on router_auth -- the module that
    READS the name. `tenant_id_from_host` and `record_login` are imported INSIDE
    the handler, so the attribute is read from their OWN module at call time, and
    the stub belongs there instead.
    """
    def __init__(self, *targets):
        self.targets = targets      # (module, attr, replacement)
        self.saved = []

    def __enter__(self):
        for mod, attr, value in self.targets:
            self.saved.append((mod, attr, getattr(mod, attr, None)))
            setattr(mod, attr, value)
        return self

    def __exit__(self, *exc):
        for mod, attr, old in self.saved:
            setattr(mod, attr, old)
        return False


def fresh_guards():
    SIGN_IN_IP.passed("10.0.0.7")
    SIGN_IN_ACCOUNT.passed(ACCOUNT)


# --------------------------------------------------------------------------
print("\npassword sign-in, no second factor")
fresh_guards()
seen = {}
with Stubs(
    (router_auth, "tenant_login",
     lambda u, p, remember=False, tenant_id=None: (
         seen.update(remember=remember, tenant_id=tenant_id) or
         ("TOKEN-123", TENANT, False, None))),
    (tenant_context, "tenant_id_from_host", lambda host, include_inactive=False: TENANT),
    (tenant_manager, "record_login", lambda login, ip, tenant_id=None: seen.update(ip=ip)),
):
    r = router_auth.login(FakeRequest(), username="someone@example.com",
                          password="right", remember="on")

check('it answers 200', r.status_code == 200, r.status_code)
check('and says which tenant the session belongs to',
      body_of(r).get("ok") is True and body_of(r).get("tenant_id") == TENANT, body_of(r))
ck = cookies_of(r)
written = [c for c in ck if "max-age=0" not in c.lower() and not c.startswith("edablo_device_")]
check('the browser gets its note for the account (T2691)',
      any(c.startswith("edablo_device_") and "HttpOnly" in c for c in ck), ck)
check('one session, written once, under the current name (T2572)',
      [c.split("=", 1)[0] for c in written] == [session_cookie.COOKIE], ck)
gone = [c.split("=", 1)[0] for c in ck if c not in written and not c.startswith("edablo_device_")]
check('a left-over cookie of the earlier name is deleted, and nothing else',
      gone == [n for n in (session_cookie.OLD_COOKIE,) if n != session_cookie.COOKIE], ck)
one = written[0] if written else ""
check('it carries the token the auth layer minted', "TOKEN-123" in one, one)
check('HttpOnly -- script cannot read it', "httponly" in one.lower(), one)
check('Secure -- never sent in the clear', "secure" in one.lower(), one)
check('SameSite=Lax', "samesite=lax" in one.lower(), one)
check('Path=/ so one cookie covers the app', "path=/" in one.lower(), one)
check('"Remember me" asks for the 30-day lifetime',
      "max-age=%d" % session_cookie.REMEMBER_MAX_AGE in one.lower(), one)
check('the tenant came from the HOST, not from the form',
      seen.get("tenant_id") == TENANT, seen)
check('remember reached the auth layer as a bool, not the string "on"',
      seen.get("remember") is True, seen)
check('the last-login stamp used the hop Caddy wrote, not the claimed one',
      seen.get("ip") == "10.0.0.7", seen)

# --------------------------------------------------------------------------
print("\nwithout \"Remember me\"")
fresh_guards()
with Stubs(
    (router_auth, "tenant_login", lambda u, p, remember=False, tenant_id=None: ("T2", TENANT, False, None)),
    (tenant_context, "tenant_id_from_host", lambda host, include_inactive=False: TENANT),
    (tenant_manager, "record_login", lambda *a, **k: None),
):
    r = router_auth.login(FakeRequest(), username="someone@example.com", password="right")
one = (cookies_of(r) or [""])[0]
check('the session lifetime is the short one',
      "max-age=%d" % session_cookie.SESSION_MAX_AGE in one.lower(), one)

# --------------------------------------------------------------------------
print("\nan account WITH a second factor -- the case a passing suite would hide")
fresh_guards()
with Stubs(
    (router_auth, "tenant_login",
     lambda u, p, remember=False, tenant_id=None: (None, TENANT, False, "totp_required")),
    (tenant_context, "tenant_id_from_host", lambda host, include_inactive=False: TENANT),
):
    r = router_auth.login(FakeRequest(), username="someone@example.com",
                          password="right", remember="on")
body = body_of(r)
check('the password step says a second factor is required',
      body.get("requires_2fa") is True, body)
check('and hands back a challenge', bool(body.get("challenge")), body)
check('NO session cookie is written before the second factor',
      cookies_of(r) == [], cookies_of(r))
challenge = body.get("challenge")
ch = twofa.peek_challenge(challenge)
check('the challenge remembers WHICH account it is for',
      (ch or {}).get("login") == "someone@example.com", ch)
check('and carries the "remember me" the password step was given',
      (ch or {}).get("remember") is True, ch)

# --------------------------------------------------------------------------
print("\nthe second factor, answered correctly")
fresh_guards()
with Stubs(
    # the second step compares the host's workspace with the challenge's (T2457)
    (tenant_context, "tenant_id_from_host", lambda host, include_inactive=False: TENANT),
    (router_twofa, "get_tenant_user",
     lambda login, tenant_id: {"id": 7, "active": True, "must_reset": False}),
    (twofa, "verify_code", lambda tenant_id, uid, code: code == "123456"),
    (twofa, "claim_code_try", lambda tenant_id, uid, password_hash: 0),   # T2691
    (twofa, "clear_code_tries", lambda tenant_id, uid: None),
    (router_twofa, "mint_session",
     lambda login, pu, tenant_id, remember=False: "TOKEN-2FA"),
    (tenant_manager, "record_login", lambda *a, **k: None),
):
    req = router_twofa.Login2FARequest(challenge=challenge, code="123456")
    r2 = router_twofa.login_2fa(req, FakeRequest())

check('it answers 200', r2.status_code == 200, r2.status_code)
two = (cookies_of(r2) or [""])[0]
check('NOW the session cookie is written',
      any(c.startswith(session_cookie.COOKIE + "=") for c in cookies_of(r2)), cookies_of(r2))
check('with the token minted for the completed sign-in', "TOKEN-2FA" in two, two)
check('and the lifetime comes from the CHALLENGE, not from the 2FA request',
      "max-age=%d" % session_cookie.REMEMBER_MAX_AGE in two.lower(), two)
check('the challenge is consumed -- it cannot be replayed',
      twofa.peek_challenge(challenge) is None, 'challenge still alive')

fresh_guards()
print('')
if failures:
    print('test_signin_happy_path: %d FAILURE(S)' % len(failures))
    sys.exit(1)
print('test_signin_happy_path: a correct password mints a session, and a second factor withholds it')
