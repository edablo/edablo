#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1002 regression: the admission rule of the heavy-write fair-share guard.

Guards the property that makes the guard FAIR rather than merely bounded: a
tenant with nothing running never waits behind another tenant's SECOND slot.
A flat per-tenant cap satisfies "nobody is permanently blocked" while still
letting whoever starts first take 2 of the 3 slots -- these tests are what
tells the two designs apart, so a future simplification back to plain
semaphores fails here instead of silently regressing multi-tenant fairness.

Stdlib-only; no server, no DB. Run directly (CI picks up backend/scripts/test_*.py).
"""
import os
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from backend.write_fairshare import (  # noqa: E402
    heavy_write_slot, stats, HEAVY_GLOBAL, HEAVY_PER_TENANT,
)

# Slots are held long enough that a check at +0.2 s cannot race the release.
# (An earlier draft of this test held for 0.2 s and reported a phantom failure:
# the tenant HAD been admitted immediately and already finished.)
HOLD_S = 0.6
SETTLE_S = 0.2

failures = []
_waits = {}
_mu = threading.Lock()


def check(cond, msg):
    print(("PASS  " if cond else "FAIL  ") + msg)
    if not cond:
        failures.append(msg)


def hold(tenant, tag, hold_s=HOLD_S):
    t0 = time.monotonic()
    with heavy_write_slot(tenant, tag):
        with _mu:
            _waits[tag] = (time.monotonic() - t0) * 1000
        time.sleep(hold_s)


def run(*specs):
    ths = [threading.Thread(target=hold, args=s) for s in specs]
    for t in ths:
        t.start()
    return ths


print("T1002: heavy-write fair-share admission")

# 1. A lone tenant may use its full per-tenant allowance.
ths = run(("northwind", "a1"), ("northwind", "a2"))
time.sleep(SETTLE_S)
check(stats()["in_use_by_tenant"].get("northwind") == HEAVY_PER_TENANT,
      "a lone tenant gets its full per-tenant allowance")
[t.join() for t in ths]
check(stats()["global_in_use"] == 0, "pool drains after a lone tenant finishes")

# 2. THE POINT: another tenant's FIRST slot is never blocked by an extra one.
_waits.clear()
busy = run(("northwind", "b1"), ("northwind", "b2"))
time.sleep(SETTLE_S)
newcomer = run(("sandbox", "sandbox-first"))
time.sleep(SETTLE_S)
check(stats()["in_use_by_tenant"].get("sandbox") == 1,
      "a tenant with nothing running is admitted while another holds two")
[t.join() for t in newcomer + busy]
check(_waits.get("sandbox-first", 9e9) < 250,
      "that admission is immediate, not merely eventual")

# 3. The cushion holds: an extra slot never consumes the last free one.
_waits.clear()
spread = run(("northwind", "c1"), ("sandbox", "c2"), ("edablo", "c3"))
time.sleep(SETTLE_S)
extra = run(("northwind", "edablo-extra"))
time.sleep(SETTLE_S)
s = stats()
check(s["global_in_use"] == HEAVY_GLOBAL, "pool is saturated by one slot each")
check(s["in_use_by_tenant"].get("northwind") == 1,
      "no second slot is granted while the cushion would be spent")
[t.join() for t in extra + spread]
check(stats()["global_in_use"] == 0 and not stats()["in_use_by_tenant"],
      "pool drains completely, no slot leaked")

if failures:
    print("\n%d FAILED" % len(failures))
    for f in failures:
        print("  - " + f)
    sys.exit(1)
print("\nALL PASS")
