#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_security_alerts.py -- T2286: security events reach Telegram.

What is nailed down:
  * 10 failed sign-ins in the window raise EXACTLY ONE alert, although the same
    burst trips both the per-account and the per-address counter;
  * an 11th and a 12th attempt within the hour raise nothing (hourly throttle);
  * a REFUSED attempt (429) counts -- attempt_guard locks an account after five
    failures, so without this a real run would never reach ten;
  * the throttle survives a process restart (state file), and a different
    account alerts on its own, also from the same address, at most 3 an hour (T2713);
  * the sandbox tenant is prefixed [TEST], a customer tenant is not;
  * a role alert names only what the write ADDED;
  * SECURITY_ALERTS=0 silences everything;
  * a failing sender never raises into the caller, and never prints the token.

No network, no database.
    python3 backend/scripts/test_security_alerts.py
"""
import contextlib
import io
import os
import sys
import tempfile

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

_tmp = tempfile.mkdtemp(prefix="secalert_")
os.environ["SECURITY_ALERT_STATE_FILE"] = os.path.join(_tmp, "state.json")
os.environ.pop("SECURITY_ALERTS", None)
os.environ.pop("SECURITY_ALERT_TEST_TENANTS", None)

from backend import security_alerts as sa  # noqa: E402

passed = failed = 0
sent = []
sa._sender = lambda text: sent.append(text) or True
sa._sync = True


def ok(label, cond, extra=""):
    global passed, failed
    passed += bool(cond)
    failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))


def reset():
    sent.clear()
    sa._fails.clear()
    sa._mem_throttle.clear()
    with contextlib.suppress(OSError):
        os.remove(os.environ["SECURITY_ALERT_STATE_FILE"])


# ── burst: exactly one alert, refused attempts count ─────────────────────────
reset()
for i in range(9):
    sa.sign_in_failed("sandbox", "Claude@Example.com", "1.2.3.4", refused=(i >= 5))
ok("9 failures: no alert yet", sent == [], sent)
sa.sign_in_failed("sandbox", "claude@example.com", "1.2.3.4", refused=True)
ok("10th failure: exactly one alert", len(sent) == 1, sent)
msg = sent[0] if sent else ""
ok("alert is [TEST]-prefixed on sandbox", msg.startswith("[TEST] "), msg)
ok("alert names account, address and tenant",
   "claude@example.com" in msg and "1.2.3.4" in msg and "Tenant: sandbox" in msg, msg)
ok("alert carries a time and a hint", "Czas: " in msg and "Sprawdz: " in msg, msg)
sa.sign_in_failed("sandbox", "claude@example.com", "1.2.3.4", refused=True)
sa.sign_in_failed("sandbox", "claude@example.com", "1.2.3.4", refused=True)
ok("11th and 12th within the hour: still one alert", len(sent) == 1, len(sent))

# ── throttle survives a restart; expires after an hour ───────────────────────
sa._fails.clear()
sa._mem_throttle.clear()
for _ in range(12):
    sa.sign_in_failed("sandbox", "claude@example.com", "1.2.3.4")
ok("after a 'restart' the hourly throttle still holds (state file)", len(sent) == 1, len(sent))
ok("an expired stamp lets the key alert again",
   sa._claim(["login_burst|acct:sandbox:claude@example.com"], now=__import__("time").time() + 3601))

# ── a different account, same address already throttled ──────────────────────
reset()
for _ in range(10):
    sa.sign_in_failed("acme", "a@example.org", "9.9.9.9")
ok("customer tenant: alert without [TEST]", len(sent) == 1 and not sent[0].startswith("[TEST]"), sent)
for _ in range(10):
    sa.sign_in_failed("acme", "b@example.org", "9.9.9.9")
ok("T2713: a second account attacked from the same address has its own message",
   len(sent) == 2 and "b@example.org" in sent[1], sent)
for _ in range(5):
    sa.sign_in_failed("acme", "b@example.org", "9.9.9.9")
ok("...once an hour", len(sent) == 2, len(sent))
for _ in range(10):
    sa.sign_in_failed("acme", "c@example.org", "8.8.8.8")
ok("another account from another address alerts on its own", len(sent) == 3, len(sent))
for who in ("d@example.org", "e@example.org", "f@example.org"):
    for _ in range(10):
        sa.sign_in_failed("acme", who, "9.9.9.9")
ok("one address causes at most 3 account messages an hour", len(sent) == 4 and "d@example.org" in sent[3], sent)
for _ in range(10):
    sa.sign_in_failed("other", "a@example.org", "9.9.9.9")
ok("...counted per company", "a@example.org" in sent[-1] and len(sent) == 6, sent[4:])   # the address, then the account

# ── address-only (refused before the account is known) ───────────────────────
reset()
for _ in range(10):
    sa.sign_in_failed(None, "", "7.7.7.7", refused=True)
ok("address-only burst alerts once", len(sent) == 1 and "7.7.7.7" in sent[0], sent)

# ── role grants ──────────────────────────────────────────────────────────────
reset()
P = sa.privileged
ok("privileged(): owner + flags", P(["role1", "owner"], True, False) == {"owner", "designer"})
ok("no privilege added -> no alert",
   sa.role_granted("sandbox", "u@example.org", P((), True) - P((), True), by="o@example.org") is False and not sent)
sa.role_granted("sandbox", "u@example.org", P((), True, False) - P((), False, False), by="o@example.org")
ok("designer granted -> one alert naming user and actor",
   len(sent) == 1 and "designer" in sent[0] and "u@example.org" in sent[0] and "o@example.org" in sent[0], sent)
sa.role_granted("sandbox", "u@example.org", {"designer"}, by="o@example.org")
ok("same grant again within the hour -> throttled", len(sent) == 1)
sa.role_granted("sandbox", "u@example.org", {"owner"}, by="o@example.org", new_user=True)
ok("a different privilege for the same user alerts", len(sent) == 2 and "NOWE konto" in sent[1], sent)

# ── log out everywhere / new tenant ──────────────────────────────────────────
reset()
sa.logout_everywhere("acme", "a@example.org", ip="1.1.1.1", revoked=3)
sa.logout_everywhere("acme", "a@example.org", ip="1.1.1.1", revoked=0)
ok("log out everywhere: one alert per account per hour",
   len(sent) == 1 and "Zakonczone sesje: 3" in sent[0], sent)
sa.tenant_created("newco", "boss@example.org", by="jan@example.org", subdomain="newco")
ok("new tenant alert", len(sent) == 2 and "newco" in sent[1] and "boss@example.org" in sent[1], sent)

real_mode = sa.is_self_hosted
for self_hosted, mine, other in ((False, ("utworzono nowy tenant", "Wlasciciel: b@example.org", "Utworzyl: o@example.org"), "Owner:"),
                                 (True, ("a new tenant was created", "Owner: b@example.org", "Created by: o@example.org"), "Wlasciciel:")):
    reset()
    sa.is_self_hosted = lambda v=self_hosted: v
    sa.tenant_created("newco", "b@example.org", by="o@example.org", subdomain="newco")
    ok("new tenant alert speaks one language (%s)" % ("English" if self_hosted else "Polish"),
       len(sent) == 1 and all(m in sent[0] for m in mine) and other not in sent[0], sent)
sa.is_self_hosted = real_mode

# ── kill switch ──────────────────────────────────────────────────────────────
reset()
os.environ["SECURITY_ALERTS"] = "0"
sa.tenant_created("x", "y@example.org")
ok("SECURITY_ALERTS=0 silences", sent == [])
os.environ.pop("SECURITY_ALERTS")

# ── a broken sender never raises, and the token never reaches the log ────────
reset()


def boom(text):
    raise RuntimeError("https://api.telegram.org/botSECRET-TOKEN/sendMessage")


sa._sender = boom
buf = io.StringIO()
try:
    with contextlib.redirect_stdout(buf):
        r = sa.tenant_created("x2", "y@example.org")
    ok("a raising sender does not raise into the caller", r is False)
except Exception as e:   # noqa: BLE001
    ok("a raising sender does not raise into the caller", False, e)
ok("the exception text (which carries the token) is not printed", "SECRET-TOKEN" not in buf.getvalue(), buf.getvalue())

# ── T2437 p4: a spray of random logins must not silence a real account ────────
sa._sender = lambda text: sent.append(text) or True
reset()
for i in range(sa._MAX_KEYS + 50):          # one miss each on non-existing logins, many addresses
    sa.sign_in_failed("acme", "nobody%d@spray.example" % i, "10.%d.%d.%d" % (i >> 16 & 255, i >> 8 & 255, i & 255))
ok("map stays bounded under a spray", len(sa._fails) <= sa._MAX_KEYS, len(sa._fails))
sent.clear()
for _ in range(10):
    sa.sign_in_failed("acme", "boss@example.org", "")   # the real guessing run (address unknown)
ok("after the spray a real account still alerts at 10", len(sent) == 1, sent)
ok("...naming that account", bool(sent) and "boss@example.org" in sent[0], sent)
reset()
for _ in range(9):
    sa.sign_in_failed("acme", "victim@example.org", "")
for i in range(sa._MAX_KEYS + 50):
    sa.sign_in_failed("acme", "nobody%d@spray.example" % i, "")
sa.sign_in_failed("acme", "victim@example.org", "")
ok("a counter already at 9 survives the spray that follows it", len(sent) == 1, sent)

# ── T2437 p4: the throttle state is replaced atomically, never truncated in place
reset()
_state = os.environ["SECURITY_ALERT_STATE_FILE"]
ok("claim writes the state", sa._claim(["k|1"]) and os.path.exists(_state))
_ino = os.stat(_state).st_ino
sa._claim(["k|2"])
ok("a second claim REPLACES the file (new inode), no in-place truncate",
   os.stat(_state).st_ino != _ino, (_ino, os.stat(_state).st_ino))
with open(_state, "w") as _f:
    _f.write("[1, 2")                          # a broken / foreign file
ok("an unreadable state does not raise", sa._claim(["k|3"]) is True)
import json as _json  # noqa: E402
with open(_state) as _f:
    ok("...and is replaced by a valid one", "k|3" in _json.load(_f))
ok("the claim lock lives on a side file", os.path.exists(_state + ".lock"))

# the real sender, unconfigured: says so once, returns False, no network
sa._sender = None
os.environ.pop("TELEGRAM_BOT_TOKEN", None)
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    r1 = sa._telegram("x")
    r2 = sa._telegram("x")
ok("unconfigured sender returns False and says so exactly once",
   r1 is False and r2 is False and buf.getvalue().count("not configured") == 1, buf.getvalue())

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
