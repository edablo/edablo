#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_geo_cache.py -- T1425: the two mechanisms every geo path
shares (outbound pacing, the bounded disk cache) and the route cache key.

Three regressions are nailed down here, all from the 2026-09-06 audit:

  * `_pace` slept while HOLDING the provider lock, so callers queued on the lock
    and each held a token of the shared thread pool for the length of the whole
    queue. The guard must now be FREE while a caller waits for its slot, and a
    queue longer than the caller's patience must be REFUSED, not parked.
  * the disk cache had neither TTL nor quota, and /geo/route keyed on the raw
    request body -- full float precision, chosen by any logged-in user, so the
    key space had no bottom and the directory no cap.
  * a fetch that failed was cached like an answer, pinning a transient outage to
    a key for as long as the entry lived.

No network, no Pillow, no database: everything here is a callable and a tmpdir.
    python3 backend/scripts/test_geo_cache.py
"""
import os
import sys
import tempfile
import threading
import time

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402

try:
    from backend import geo_common as gc
    from backend.router_geo import (RouteBody, _PLAN_PER_USER, _PLAN_SLOTS, _ck_pt,
                                    _plan_slot, _plan_who, _route_ck)
    from fastapi import HTTPException
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_geo_cache", e)

passed = failed = 0


def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond)
    failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))


# ── pacing ──────────────────────────────────────────────────────────────────
# A provider of our own, so the test never depends on (or disturbs) the real
# gaps. 60 ms is long enough to measure and short enough to keep the run quick.
GAP = 0.06
gc.MIN_GAP["_test"] = GAP

t0 = time.monotonic()
waits = [gc.pace("_test") for _ in range(3)]
elapsed = time.monotonic() - t0
ok("first call through does not wait", waits[0] < GAP / 2, waits)
ok("later calls are spaced by the provider's gap", elapsed >= 2 * GAP, elapsed)
ok("...and no further than the gap asks for", elapsed < 2 * GAP + 0.35, elapsed)

# The regression itself: the shared guard must not be held while a caller waits.
gc.MIN_GAP["_held"] = 0.4
gc.pace("_held")                       # takes the slot at t=0, returns at once
free = []
th = threading.Thread(target=lambda: gc.pace("_held"))   # must sleep ~0.4 s
th.start()
time.sleep(0.1)                        # ...squarely inside that sleep
got = gc._slot_guard.acquire(blocking=False)
if got:
    gc._slot_guard.release()
free.append(got)
th.join()
ok("the guard is FREE while a caller waits for its slot (no sleep under the lock)",
   free == [True], free)

# Over the caller's patience the answer is a refusal, and the refusal must not
# consume the slot -- otherwise being busy would push the queue out further.
gc.MIN_GAP["_busy"] = 0.15
gc.pace("_busy", max_wait=0.0)
try:
    gc.pace("_busy", max_wait=0.0)
    refused = None
except gc.PacingBusy as e:
    refused = e
ok("a queue longer than max_wait is refused", refused is not None)
ok("...as a 429, not a 500", getattr(refused, "status_code", None) == 429,
   getattr(refused, "status_code", None))
ok("...naming the provider it refused for", getattr(refused, "provider", None) == "_busy")
time.sleep(0.16)
ok("a refusal does NOT consume the slot (the next caller is not pushed out)",
   gc.pace("_busy", max_wait=0.0) < 0.05)


# ── the disk cache ──────────────────────────────────────────────────────────
def counting(value):
    """A fetch that records how often it actually ran."""
    box = {"n": 0}

    def fetch():
        box["n"] += 1
        return value() if callable(value) else value

    return box, fetch


d = tempfile.mkdtemp(prefix="geocache_")
box, fetch = counting({"label": "Warszawa"})
a = gc.cached(d, "s|x", fetch)
b = gc.cached(d, "s|x", fetch)
ok("a miss fetches, a hit does not", (a == b == {"label": "Warszawa"}) and box["n"] == 1, box["n"])

box2, fetch2 = counting([])
gc.cached(d, "s|empty", fetch2)
gc.cached(d, "s|empty", fetch2)
ok("an EMPTY answer is still an answer and is cached", box2["n"] == 1, box2["n"])

box3, fetch3 = counting(None)
r1 = gc.cached(d, "s|none", fetch3)
r2 = gc.cached(d, "s|none", fetch3)
ok("a fetch that declines (None) is NOT cached -- an outage does not stick",
   r1 is None and r2 is None and box3["n"] == 2, box3["n"])

# TTL is read off the file's mtime, so ageing an entry is one utime call.
box4, fetch4 = counting({"v": 1})
gc.cached(d, "t|aged", fetch4, ttl=3600)
p_aged = os.path.join(d, __import__("hashlib").sha1(b"t|aged").hexdigest() + ".json")
os.utime(p_aged, (time.time() - 7200, time.time() - 7200))
gc.cached(d, "t|aged", fetch4, ttl=3600)
ok("an entry older than its TTL is refetched", box4["n"] == 2, box4["n"])
gc.cached(d, "t|aged", fetch4, ttl=None)
ok("...and ttl=None means an entry never goes stale", box4["n"] == 2, box4["n"])

box5, fetch5 = counting({"v": 2})
p_bad = os.path.join(d, __import__("hashlib").sha1(b"s|corrupt").hexdigest() + ".json")
with open(p_bad, "w", encoding="utf-8") as f:
    f.write("{not json")
ok("a corrupt entry is refetched, not raised",
   gc.cached(d, "s|corrupt", fetch5) == {"v": 2} and box5["n"] == 1)

# The quota: oldest-written go first, and the newest survive.
q = tempfile.mkdtemp(prefix="geoquota_")
for i in range(6):
    with open(os.path.join(q, "e%d.json" % i), "w") as f:
        f.write("x" * 100)
    os.utime(os.path.join(q, "e%d.json" % i), (1000 + i, 1000 + i))
removed = gc.sweep(q, max_files=3)
left = sorted(os.listdir(q))
ok("the file cap evicts down to the cap", len(left) == 3 and removed == 3, (removed, left))
ok("...oldest first: the newest entries survive", left == ["e3.json", "e4.json", "e5.json"], left)

qb = tempfile.mkdtemp(prefix="geobytes_")
for i in range(5):
    with open(os.path.join(qb, "e%d.json" % i), "w") as f:
        f.write("x" * 1000)
    os.utime(os.path.join(qb, "e%d.json" % i), (1000 + i, 1000 + i))
gc.sweep(qb, max_bytes=2500)
ok("a byte cap evicts too (a few big entries are as bad as many small ones)",
   sum(os.path.getsize(os.path.join(qb, f)) for f in os.listdir(qb)) <= 2500,
   os.listdir(qb))

qs = tempfile.mkdtemp(prefix="geosweep_")
for i in range(4):
    with open(os.path.join(qs, "old%d.json" % i), "w") as f:
        f.write("x")
    os.utime(os.path.join(qs, "old%d.json" % i), (1000 + i, 1000 + i))
gc.cached(qs, "s|new", lambda: {"v": 1}, max_files=2)
ok("cached() sweeps on the first write into a directory (a dir over its cap at startup is trimmed)",
   len(os.listdir(qs)) <= 2, os.listdir(qs))
ok("...and the entry just written is the one kept",
   gc.cached(qs, "s|new", lambda: {"v": 2}, max_files=2) == {"v": 1})

ok("sweep() on a directory that does not exist is a no-op, not a crash",
   gc.sweep(os.path.join(d, "nope"), max_files=1) == 0)


# ── the route cache key ─────────────────────────────────────────────────────
def body(stops=((1, 52.2300, 21.0100), (2, 52.2400, 21.0200)), **kw):
    kw.setdefault("start", {"lat": 52.2287, "lng": 21.0031})
    kw["stops"] = [{"id": i, "lat": la, "lng": ln} for i, la, ln in stops]
    return RouteBody(**kw)


base = _route_ck(body(), False)
jitter = _route_ck(body(stops=((1, 52.23000004, 21.01000004), (2, 52.2400, 21.0200))), False)
ok("sub-millimetre jitter collapses to ONE key (the miss storm is the disk-fill vector)",
   base == jitter, (base, jitter))
ok("a stop that really moved is a different key",
   _route_ck(body(stops=((1, 52.2350, 21.0100), (2, 52.2400, 21.0200))), False) != base)
ok("a different strategy is a different key", _route_ck(body(strategy="distance"), False) != base)
ok("a round trip is a different key", _route_ck(body(round_trip=True), False) != base)
ok("a given order is a different key", _route_ck(body(order=[2, 1]), False) != base)
ok("the order's SEQUENCE matters", _route_ck(body(order=[2, 1]), False) != _route_ck(body(order=[1, 2]), False))
ok("insert_missing changes the answer, so it changes the key",
   _route_ck(body(order=[1], insert_missing=True), False)
   != _route_ck(body(order=[1], insert_missing=False), False))
ok("an end point only enters the key when it is used",
   _route_ck(body(end={"lat": 52.5, "lng": 21.5}), False) == base)
ok("...and does enter it when it is", _route_ck(body(end={"lat": 52.5, "lng": 21.5}), True) != base)
ok("stop ids are part of the key (the answer names them)",
   _route_ck(body(stops=((9, 52.2300, 21.0100), (2, 52.2400, 21.0200))), False) != base)
ok("no full-precision float reaches the key", "52.23000004" not in jitter and _ck_pt(
    body().stops[0]) == "52.23000,21.01000", jitter)


# ── the plan slots ──────────────────────────────────────────────────────────
def who(login, tenant="northwind"):
    return {"tenant_id": tenant, "session": {"login": login}}


held = []
try:
    for _ in range(_PLAN_PER_USER):
        cm = _plan_slot(who("a@example.org"))
        cm.__enter__()
        held.append(cm)
    try:
        _plan_slot(who("a@example.org")).__enter__()
        over_user = None
    except HTTPException as e:
        over_user = e
    ok("one user cannot hold more than _PLAN_PER_USER solves", over_user is not None)
    ok("...refused as 429", getattr(over_user, "status_code", None) == 429,
       getattr(over_user, "status_code", None))

    cm_b = _plan_slot(who("b@example.org"))
    cm_b.__enter__()
    held.append(cm_b)
    ok("a different user is not blocked by the first user's slots", True)

    try:
        _plan_slot(who("c@example.org")).__enter__()
        over_proc = None
    except HTTPException as e:
        over_proc = e
    ok("the process cap refuses beyond _PLAN_SLOTS solves at once",
       over_proc is not None and len(held) == _PLAN_SLOTS, len(held))

    ok("the same login in ANOTHER tenant is another user (identity is the pair)",
       _plan_who(who("a@example.org")) != _plan_who(who("a@example.org", tenant="sandbox")),
       (_plan_who(who("a@example.org")), _plan_who(who("a@example.org", tenant="sandbox"))))
    ok("...and a session with no login still yields a usable key, not a crash",
       _plan_who({}) == (None, None), _plan_who({}))
finally:
    for cm in held:
        cm.__exit__(None, None, None)

try:
    with _plan_slot(who("a@example.org")):
        raise RuntimeError("solver blew up")
except RuntimeError:
    pass
free_after = []
for _ in range(_PLAN_SLOTS):
    cm = _plan_slot(who("z%d@example.org" % len(free_after)))
    cm.__enter__()
    free_after.append(cm)
ok("a slot is released even when the solve raises", len(free_after) == _PLAN_SLOTS)
for cm in free_after:
    cm.__exit__(None, None, None)

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
