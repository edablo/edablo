#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_attempt_guard.py -- T1424: the brake on the sign-in path.

`POST /api/auth/login` used to accept unlimited tries from one address and for
one account, each costing a full bcrypt check (~0.1-0.3 s of CPU). That is two
problems in one place -- guessing, and a CPU-DoS available to someone with no
account at all -- and the second one is why the check must run BEFORE the
password is verified.

What is nailed down here, beyond "it counts":
  * a correct password FORGETS the count, so an honest user never meets the limit;
  * the lockout GROWS for a key that keeps tripping, and is capped;
  * a locked key survives the map's memory bound -- otherwise flooding the map
    with fresh keys would be a way to clear your own lockout;
  * BOTH sign-in steps share one pair of counters, so the TOTP step is not an
    unmetered floor below the password step;
  * the refusal names no account.

No network, no database: the guard is a plain object.
    python3 backend/scripts/test_attempt_guard.py
"""
import os
import sys
import threading
import time

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402

try:
    from backend.attempt_guard import AttemptGuard, SIGN_IN_ACCOUNT, SIGN_IN_IP, TOO_MANY, client_ip
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_attempt_guard", e)

passed = failed = 0


def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond)
    failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))


def guard(**kw):
    kw.setdefault("max_fails", 3)
    kw.setdefault("window", 60)
    kw.setdefault("lockout", 1.0)
    kw.setdefault("max_lockout", 2.5)
    return AttemptGuard("test", **kw)


# ── counting, and the moment it trips ───────────────────────────────────────
g = guard()
ok("a fresh key may try", g.retry_after("a") == 0)
waits = [g.fail("a") for _ in range(3)]
ok("failures under the limit cost nothing", waits[:2] == [0, 0], waits)
ok("the limit trips on the Nth failure, not later", waits[2] == 1.0, waits)
ok("a tripped key must wait", g.retry_after("a") == 1, g.retry_after("a"))
ok("...and the wait is whole seconds, for the Retry-After header",
   isinstance(g.retry_after("a"), int))

# CONTROL: the neighbour is untouched. A limiter that locks the wrong key is
# worse than no limiter -- it is an outage with a security story attached.
ok("a DIFFERENT key is unaffected", g.retry_after("b") == 0)
ok("...and may still fail its own way to its own limit",
   [g.fail("b") for _ in range(3)][-1] == 1.0)


# ── a correct password forgets the count ────────────────────────────────────
g2 = guard()
g2.fail("u"); g2.fail("u")
ok("two misses leave the key warm but free", g2.retry_after("u") == 0)
g2.passed("u")
ok("a success forgets the key entirely", g2.snapshot()[0] == 0, g2.snapshot())
ok("...so the NEXT miss starts from zero again", g2.fail("u") == 0)


# ── the growing delay, and its cap ──────────────────────────────────────────
g3 = guard(max_fails=1, lockout=1.0, max_lockout=2.5)
steps = [g3.fail("x") for _ in range(4)]
ok("each further lockout of the same key is twice the last, then capped",
   steps == [1.0, 2.0, 2.5, 2.5], steps)
g3.passed("x")
ok("a success also clears the escalation, not just the count",
   g3.fail("x") == 1.0)


# ── the window really slides ────────────────────────────────────────────────
g4 = guard(max_fails=3, window=0.25, lockout=5.0)
g4.fail("w"); g4.fail("w")
time.sleep(0.3)
ok("failures older than the window do not count towards the limit",
   g4.fail("w") == 0 and g4.retry_after("w") == 0)


# ── the memory bound must not become a way to clear your own lockout ────────
# Hard bound = HARD_FACTOR x max_keys = 100 keys here.
g5 = guard(max_fails=1, lockout=30.0, max_keys=10)
g5.fail("victim")
ok("the key under attack is locked", g5.retry_after("victim") > 0)
for i in range(90):           # past max_keys, inside the hard bound
    g5.fail("flood%d" % i)
ok("...and the LOCKED key survives a flood past the soft bound -- a few fresh keys "
   "cannot buy back your own attempt", g5.retry_after("victim") > 0, g5.retry_after("victim"))
for i in range(90, 400):      # well past the hard bound
    g5.fail("flood%d" % i)
ok("the map stays bounded under a flood of new LOCKED keys",
   g5.snapshot()[0] <= 111, g5.snapshot())

# T2403 review: a key attacked AFTER the map filled up must still lock, even when
# every attempt on it is interleaved with fresh flood keys.
g7 = guard(max_fails=5, window=60, lockout=30.0, max_keys=10)
for i in range(300):
    for _ in range(5):
        g7.fail("f%d" % i)    # 300 locked keys, far past the hard bound of 100
for i in range(5):
    g7.fail("target")
    g7.fail("late%d" % i)     # interleaved fresh key
ok("a key attacked after a full flood still reaches its lockout",
   g7.retry_after("target") > 0, g7.retry_after("target"))
ok("...and the map is still bounded", g7.snapshot()[0] <= 111, g7.snapshot())

g6 = guard(max_fails=5, window=60, lockout=30.0, max_keys=10)
for i in range(200):
    g6.fail("warm%d" % i)     # every key warm, none locked
ok("warm keys ARE dropped when the map is over its bound (that is the trade)",
   g6.snapshot()[0] <= 20, g6.snapshot())


# ── both sign-in steps share ONE pair of counters ───────────────────────────
try:
    from backend import router_auth, router_twofa
    shared = (router_auth.SIGN_IN_IP is SIGN_IN_IP
              and router_twofa.SIGN_IN_IP is SIGN_IN_IP
              and router_auth.SIGN_IN_ACCOUNT is SIGN_IN_ACCOUNT
              and router_twofa.SIGN_IN_ACCOUNT is SIGN_IN_ACCOUNT)
    ok("the password step and the code step count on the SAME guards", shared)
    src = open(os.path.join(_ROOT, 'backend', 'router_twofa.py')).read()
    ok("the code step both reads and writes those counters",
       'SIGN_IN_IP.retry_after' in src and 'SIGN_IN_IP.fail' in src
       and 'SIGN_IN_ACCOUNT.fail' in src)
    asrc = open(os.path.join(_ROOT, 'backend', 'router_auth.py')).read()
    ok("the address check runs BEFORE tenant_login (bcrypt), not after",
       asrc.index('SIGN_IN_IP.retry_after') < asrc.index('token, tenant_id, must_reset, error = tenant_login'))
    ok("the account check runs before it too",
       asrc.index('SIGN_IN_ACCOUNT.retry_after') < asrc.index('token, tenant_id, must_reset, error = tenant_login'))
except Exception as e:   # noqa: BLE001
    ok("routers import for the shared-counter check", False, e)


# ── the refusal says nothing about the account ──────────────────────────────
msg = TOO_MANY % 60
ok("the refusal names no account and no reason beyond the limit",
   '@' not in msg and 'user' not in msg.lower() and 'account' not in msg.lower()
   and 'password' not in msg.lower(), msg)
ok("...and it does tell the caller when to come back", '60' in msg, msg)


# ── the shipped policy ──────────────────────────────────────────────────────
ok("the account limit is the tighter of the two (it is the one that stops guessing)",
   SIGN_IN_ACCOUNT.max_fails < SIGN_IN_IP.max_fails,
   (SIGN_IN_ACCOUNT.max_fails, SIGN_IN_IP.max_fails))
ok("both start at a minute and cap at fifteen",
   SIGN_IN_IP.lockout == 60 and SIGN_IN_IP.max_lockout == 900
   and SIGN_IN_ACCOUNT.lockout == 60 and SIGN_IN_ACCOUNT.max_lockout == 900)


# ── concurrency: the counters must not disagree with themselves ─────────────
g7 = guard(max_fails=50, window=60, lockout=5.0)
def hammer():
    for _ in range(50):
        g7.fail("race")
ts = [threading.Thread(target=hammer) for _ in range(4)]
[t.start() for t in ts]; [t.join() for t in ts]
ok("200 concurrent failures leave the key locked, and the map coherent",
   g7.retry_after("race") > 0 and g7.snapshot()[0] == 1, g7.snapshot())


# ── client_ip ───────────────────────────────────────────────────────────────
class _Req:
    def __init__(self, xff=None, host=None):
        self.headers = {"x-forwarded-for": xff} if xff else {}
        self.client = type("C", (), {"host": host})() if host else None


# The header reads `<what the caller claimed>, <the peer Caddy saw>`, because the
# panel's Caddy blocks APPEND rather than overwrite (one `header_up
# X-Forwarded-For` in the whole Caddyfile, and it belongs to n8n). Reading the
# first entry would read the claim -- and a limiter keyed on a value the caller
# chooses is not a limiter, it is a decoration.
ok("the LAST hop wins -- the one Caddy appended, not the one the caller sent",
   client_ip(_Req(xff="203.0.113.9, 198.51.100.7", host="127.0.0.1")) == "198.51.100.7",
   client_ip(_Req(xff="203.0.113.9, 198.51.100.7", host="127.0.0.1")))
ok("a forged header cannot mint a second identity",
   client_ip(_Req(xff="1.1.1.1, 198.51.100.7")) == client_ip(_Req(xff="2.2.2.2, 198.51.100.7")))
ok("an honest request (Caddy's entry alone) is unchanged",
   client_ip(_Req(xff="198.51.100.7")) == "198.51.100.7")
ok("spacing and empty entries do not shift the hop",
   client_ip(_Req(xff=" 1.1.1.1 ,, 198.51.100.7 ")) == "198.51.100.7")
ok("without the header the socket address is used", client_ip(_Req(host="10.1.2.3")) == "10.1.2.3")
ok("no address at all is a key, not a crash", client_ip(_Req()) == "?")


# ── whose header is believed (T2356) ────────────────────────────────────────
import os                                      # noqa: E402
import backend.attempt_guard as AG             # noqa: E402

DNS = {"caddy": ["172.30.0.9"], "proxy6": ["fd00::9"], "mcp": ["172.30.0.7"]}


def _dns(name, _port):
    if name not in DNS:
        raise OSError("no such host")
    return [(0, 0, 0, "", (a, 0)) for a in DNS[name]]


AG.socket = type("S", (), {"getaddrinfo": staticmethod(_dns)})
AG._default_gateway = lambda: {AG.ipaddress.ip_address("172.30.0.1")}
SAVED = {k: os.environ.get(k) for k in ("EDABLO_MODE", "EDABLO_TRUSTED_PROXIES")}


def who(peer, xff, mode="single", trusted=None):
    AG._names.clear()
    for k, v in (("EDABLO_MODE", mode), ("EDABLO_TRUSTED_PROXIES", trusted)):
        os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
    return client_ip(_Req(xff=xff, host=peer))


ok("multi, nothing set: any peer, as before T2356",
   who("172.18.0.5", "1.1.1.1, 198.51.100.7", mode=None) == "198.51.100.7")
ok("single: the included Caddy is believed", who("172.30.0.9", "1.1.1.1, 198.51.100.7") == "198.51.100.7")
ok("single: an IPv4-mapped peer is the same Caddy", who("::ffff:172.30.0.9", "198.51.100.7") == "198.51.100.7")
ok("single: anyone else writes the header in vain",
   who("203.0.113.5", "1.1.1.1") == who("203.0.113.5", "2.2.2.2") == "203.0.113.5")
ok("single: another container or the Docker host is not trusted by default",
   who("172.30.0.1", "1.1.1.1") == "172.30.0.1")
ok("an empty value means the default, not `nobody`", who("172.30.0.9", "198.51.100.7", trusted=" ") == "198.51.100.7")
ok("`gateway`: a proxy on the Docker host", who("172.30.0.1", "198.51.100.7", trusted="gateway") == "198.51.100.7")
ok("a list replaces the default", who("172.30.0.9", "198.51.100.7", trusted="gateway") == "172.30.0.9")
ok("an address and a network", who("10.1.2.3", "198.51.100.7", trusted="192.0.2.1, 10.0.0.0/8") == "198.51.100.7")
ok("a name that resolves to IPv6", who("fd00::9", "198.51.100.7", trusted="proxy6") == "198.51.100.7")
ok("a name that does not resolve trusts nobody", who("172.30.0.9", "1.1.1.1", trusted="typo") == "172.30.0.9")
ok("`none` trusts nobody", who("172.30.0.9", "1.1.1.1", trusted="none") == "172.30.0.9")
ok("a chain of trusted proxies is skipped from the right",
   who("172.30.0.9", "1.1.1.1, 198.51.100.7, 10.0.0.4", trusted="caddy,10.0.0.0/8") == "198.51.100.7")
ok("the list also applies in multi", who("203.0.113.5", "1.1.1.1", mode=None, trusted="172.18.0.5") == "203.0.113.5")
# T2392: the MCP server (service `mcp`) passes its caller's address on like a proxy.
ok("single: through Caddy and the MCP server, the caller is the hop Caddy wrote",
   who("172.30.0.7", "198.51.100.7, 172.30.0.9") == "198.51.100.7")
ok("single: two MCP callers are two addresses, not the MCP server's one",
   who("172.30.0.7", "198.51.100.7, 172.30.0.9") != who("172.30.0.7", "198.51.100.8, 172.30.0.9"))
ok("single: an address forged in front of the MCP server stays a claim",
   who("172.30.0.7", "1.1.1.1, 203.0.113.5") == who("172.30.0.7", "2.2.2.2, 203.0.113.5") == "203.0.113.5")
ok("single: a forged hop sent THROUGH Caddy and the MCP server moves nothing",
   who("172.30.0.7", "1.1.1.1, 198.51.100.7, 172.30.0.9") == "198.51.100.7")
ok("single: the MCP server's name is trusted on top of the operator's own list",
   who("172.30.0.7", "198.51.100.7, 172.30.0.1", trusted="gateway") == "198.51.100.7")
ok("single: `none` trusts the MCP server neither", who("172.30.0.7", "198.51.100.7", trusted="none") == "172.30.0.7")
ok("single: anyone else writing the header is still not believed, MCP or not",
   who("203.0.113.5", "1.1.1.1, 172.30.0.7") == "203.0.113.5")
ok("multi on our servers: an explicit list gets no `mcp` added",
   who("172.30.0.7", "198.51.100.7", mode=None, trusted="10.0.0.0/8") == "172.30.0.7")
DNS.pop("mcp")
ok("single: with the profile off the name resolves to nothing and nobody is trusted in its place",
   who("172.30.0.7", "198.51.100.7") == "172.30.0.7")
for k, v in SAVED.items():
    os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
