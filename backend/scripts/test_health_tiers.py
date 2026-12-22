#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_health_tiers.py -- T1798 (audit P-14).

/api/health answered an ANONYMOUS caller with the running commit, the build
epoch, the connection-pool counters and the process memory. None of that grants
access; the short SHA says which VERSION is running -- i.e. whether a security
fix has landed -- and the pool/memory counters help somebody plan against
availability rather than against data.

What is pinned here is the POLICY and the DOOR, because both fail quietly:

  * a field added to the answer and not to a tier must be INVISIBLE, not public.
    The route builds the whole dict and filters it through `_visible_keys`, so
    the safe direction is the default one -- and this test is what keeps that
    true when somebody adds the next field.
  * the inside door reads the PRESENCE of X-Forwarded-For, never its content.
    A caller can ADD that header and lose access; it cannot REMOVE the one Caddy
    appends. So the header can only make the answer more restrictive. A test
    that only checked the happy path would not notice the day that inverted.

No database, no app, no session: the two decisions are pure, and that is the
whole reason they were lifted out of the route.

Run: python3 backend/scripts/test_health_tiers.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

_STRICT = os.environ.get("EDABLO_STRICT_IMPORTS") == "1"
try:
    from backend import router_health as rh
except Exception as e:                                   # noqa: BLE001
    print(f"{'FAIL' if _STRICT else 'SKIP'} test_health_tiers: import unavailable ({e})")
    sys.exit(1 if _STRICT else 0)

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else "  => " + str(detail)[:300]))
    if not cond:
        FAILS.append(name)


SECRET = {"commit", "pool", "mem", "host", "host_tenant"}
SESSION = {"build", "channel", "force", "iface_epoch", "iface_force"}

# ---- the policy ------------------------------------------------------------
anon = rh._visible_keys(inside=False, signed_in=False, operator=False)
check("an anonymous caller sees ONLY ok + db", anon == {"ok", "db"}, sorted(anon))
check("...so nothing the audit named reaches them", not (anon & SECRET), sorted(anon & SECRET))

user = rh._visible_keys(inside=False, signed_in=True, operator=False)
check("a signed-in user gets the reload/channel fields", SESSION <= user, sorted(SESSION - user))
check("...and STILL none of the diagnostics", not (user & SECRET), sorted(user & SECRET))
check("...because an ordinary user needs build+channel to pick up a publish at all",
      "build" in user and "channel" in user, sorted(user))
check("T1993: a signed-in user gets the maintenance/baserow banner fields",
      {"maintenance", "baserow"} <= user, sorted(user))
check("T1993: ...an anonymous caller does not", not ({"maintenance", "baserow"} & anon), sorted(anon))

op = rh._visible_keys(inside=False, signed_in=True, operator=True)
check("an owner/developer gets the diagnostics too", SECRET <= op, sorted(SECRET - op))

ins = rh._visible_keys(inside=True, signed_in=False, operator=False)
check("a request from INSIDE gets everything without a session",
      SECRET <= ins and SESSION <= ins, sorted((SECRET | SESSION) - ins))

check("CONTROL: the tiers really differ -- anon < user < operator",
      anon < user < op, (sorted(anon), sorted(user), sorted(op)))
check("CONTROL: the reconnect overlay's two fields are in EVERY tier",
      all({"ok", "db"} <= t for t in (anon, user, op, ins)), "")


# ---- the door --------------------------------------------------------------
class Req:
    def __init__(self, headers=None, peer="1.2.3.4"):
        self.headers = headers or {}
        self.client = type("C", (), {"host": peer})()


# ⚠ The peer is asked against THIS MACHINE'S OWN ADDRESSES, not against the bind
# address, and that distinction is the reason this block exists. The first
# version allowed loopback and the bridge, reasoning that a host-originated call
# to 172.18.0.1:8083 would arrive from 172.18.0.1. Measured on production it
# arrives from the machine's PUBLIC address -- so the door was shut on the two
# callers it was written for. The positive control caught it; this pins it.
own = sorted(a for a in rh._LOCAL_ADDRS if ":" not in a and not a.startswith("127."))
check("the machine's own addresses were discovered at all", len(own) >= 1, sorted(rh._LOCAL_ADDRS))
check("a direct hit arriving from one of THIS machine's addresses is inside",
      all(rh._from_inside(Req(peer=a)) is True for a in own), own)
check("...and from loopback", rh._from_inside(Req(peer="127.0.0.1")) is True)
check("...and over IPv6 loopback", rh._from_inside(Req(peer="::1")) is True)
# ⚠ Asserted only where the bridge EXISTS. A CI runner has no 172.18.0.1, and
# hardcoding it here failed the branch on the very commit whose comment three
# lines up warns against hardcoding an address. The check is worth keeping --
# the bridge is the address the door was first (wrongly) written around -- so it
# is made conditional on the discovered set rather than deleted.
if "172.18.0.1" in rh._LOCAL_ADDRS:
    check("...and from the docker bridge, which is one of them",
          rh._from_inside(Req(peer="172.18.0.1")) is True)
else:
    print("SKIP  no docker bridge on this machine -- nothing to assert about it")
check("a proxied request is NOT inside, whatever its peer",
      rh._from_inside(Req({"x-forwarded-for": "9.9.9.9, 172.18.0.5"},
                          peer="172.18.0.1")) is False)
# Loopback, not the bridge: it is the one address every machine has, so this
# control means the same thing on a runner as it does on the server.
check("CONTROL: the header can only RESTRICT -- adding one to an inside request "
      "loses access, it never grants it",
      rh._from_inside(Req(peer="127.0.0.1")) is True
      and rh._from_inside(Req({"x-forwarded-for": "127.0.0.1"}, peer="127.0.0.1")) is False)
check("an outside peer with no header is still not inside",
      rh._from_inside(Req(peer="203.0.113.7")) is False)
check("a request with no client at all is not inside",
      rh._from_inside(type("R", (), {"headers": {}, "client": None})()) is False)
check("an empty peer string is not inside either",
      rh._from_inside(Req(peer="")) is False)
# Fails CLOSED: if the address list could not be read, only loopback remains.
check("CONTROL: loopback is in the set even when nothing else could be read",
      {"127.0.0.1", "::1"} <= set(rh._LOCAL_ADDRS), sorted(rh._LOCAL_ADDRS)[:5])

# ---- every field of the answer belongs to exactly one tier -----------------
# The regression this guards: a field added to the route and to no tier would be
# silently dropped (safe), but a field added to _ALWAYS by reflex would be
# public. Both halves are checked against the route's own dict.
src = open(os.path.join(ROOT, "backend", "router_health.py"), encoding="utf-8").read()
body = src[src.index('full = {"ok": True'):src.index("return {k: v for k")]
fields = set(__import__("re").findall(r'"([a-z_]+)":', body))
tiered = set(rh._ALWAYS) | set(rh._SIGNED_IN) | set(rh._OPERATOR)
check("every field the route builds is placed in a tier",
      fields <= tiered, sorted(fields - tiered))
check("and the public tier is still just the two the overlay needs",
      set(rh._ALWAYS) == {"ok", "db"}, sorted(rh._ALWAYS))

print()
if FAILS:
    print("FAILED %d:" % len(FAILS))
    for f in FAILS:
        print("  - " + f)
    sys.exit(1)
print("health tiers OK")
