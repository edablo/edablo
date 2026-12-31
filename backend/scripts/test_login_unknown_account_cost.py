#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1564: the clock must not say whether an account exists. Measured before the
fix: a wrong password took 0.57 s for a real account and 0.03-0.12 s for a
missing one. Both paths are timed here with the REAL bcrypt and stubbed lookups:

  sign-in        unknown / no password yet / deactivated cost what a wrong
                 password on a real account costs
  password reset the answer does not wait for the lookup or the mail

Run: python3 backend/scripts/test_login_unknown_account_cost.py"""
import os, statistics, sys, threading, time
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402

try:
    from backend import tenant_auth as a, router_auth, router_provision
    from backend import edablo_mode, invite_tokens, mailer, public_demo
    from backend import tenant_context, tenant_manager
except Exception as exc:                       # noqa: BLE001 -- routed to the policy
    skip_import("test_login_unknown_account_cost", exc)

fails = []


def ok(name, cond, detail=""):
    print(("  ok  " if cond else "FAIL  ") + name + ("" if cond else "  -- %s" % detail))
    if not cond:
        fails.append(name)


# ── sign-in ──────────────────────────────────────────────────────────────────
REAL = a.hash_password("the-right-password")
USERS = {
    "known@x.test": {"password_hash": REAL, "active": True},
    "invited@x.test": {"password_hash": "", "active": True},
    "off@x.test": {"password_hash": REAL, "active": False},
}
a.get_tenant_user = lambda uname, tenant: USERS.get(uname)
a.get_tenant = lambda t: {"id": t}
checks = []
verify = a.verify_password
a.verify_password = lambda pw, h: (checks.append(h), verify(pw, h))[1]

CASES = ["known@x.test", "ghost@x.test", "invited@x.test", "off@x.test"]
times = {c: [] for c in CASES}
results = {}
for _ in range(9):                       # interleaved: machine load hits all alike
    for c in CASES:
        before = len(checks)
        t0 = time.perf_counter()
        results[c] = a.tenant_login(c, "a-wrong-password", tenant_id="sandbox")
        times[c].append(time.perf_counter() - t0)
        assert len(checks) == before + 1, "%s: %d bcrypt checks" % (c, len(checks) - before)

# The FASTEST of nine, not the middle one: other tests run beside this one in CI, and
# waiting for a processor only ever adds time. What a path costs is its undisturbed run.
best = {c: min(v) for c, v in times.items()}
if "--samples" in sys.argv:
    print({c: (round(statistics.median(v), 3), round(min(v), 3)) for c, v in times.items()})
for c in CASES:
    ok("%s -> invalid" % c, results[c] == (None, "", False, "invalid"), results[c])
ok("the real check is not free (the test can see a difference)", best["known@x.test"] > 0.02, best)
for c in CASES[1:]:
    ratio = best[c] / best["known@x.test"]
    ok("%s takes as long as a wrong password (+-25%%)" % c, 0.75 <= ratio <= 1.25,
       "%.3f s vs %.3f s" % (best[c], best["known@x.test"]))


# ── password reset ───────────────────────────────────────────────────────────
SLOW = 0.3
sent = []
done = threading.Semaphore(0)


def _send(tenant, email, token, workspace_name="", lang=None):
    time.sleep(SLOW)                     # the mail webhook, slower than any lookup
    sent.append(email)
    done.release()
    return True


public_demo.mail_blocked = lambda t: False
edablo_mode.is_self_hosted = lambda: False
tenant_context.request_host = lambda r: "sandbox.example.test"
tenant_context.tenant_id_from_host = lambda h, include_inactive=False: "sandbox"
tenant_manager.get_tenant_user = lambda e, t: USERS.get(e)
tenant_manager.tenant_users_table = lambda t: (1, {"email": "f"})
tenant_manager.get_tenant = lambda t: {"name": "Sandbox"}
router_provision._find_user_row_id = lambda *x: 7
invite_tokens.create_for_row = lambda *x, **k: "tok"
mailer.send_reset_email = _send
router_auth._forgot_throttled = lambda key: False


class Req:
    headers = {}
    client = type("C", (), {"host": "10.0.0.7"})()


reset = {"known@x.test": [], "ghost@x.test": []}
for _ in range(5):
    for email in reset:
        t0 = time.perf_counter()
        res = router_auth.forgot_password(router_auth.ForgotPasswordRequest(email=email), Req())
        reset[email].append(time.perf_counter() - t0)
        assert res == {"ok": True}, res
for email, v in reset.items():
    ok("reset for %s does not wait for the mail" % email, max(v) < SLOW / 3, v)
arrived = all(done.acquire(timeout=5) for _ in range(5))
ok("the known address still gets its mail", arrived and sent == ["known@x.test"] * 5, sent)

print("test_login_unknown_account_cost: " +
      ("%d FAILED" % len(fails) if fails else "all assertions passed"))
sys.exit(1 if fails else 0)
