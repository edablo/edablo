#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# T218 S0: pool saturation telemetry counters in backend/pg.py -- pure-logic
# regression, no DB touched. Self-skips when backend.pg cannot be imported
# (psycopg2 is an import-time dependency of pg.py and CI runs with no secrets
# and possibly no psycopg2) -- same self-skip idiom as the PG-integration
# tests. Runs in a fresh process, so module-level counters start at zero.
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend import pg
except Exception as e:  # psycopg2 (or another dep) unavailable -> skip, not fail
    skip_import("test_pg_pool_stats", e)

fails = 0


def check(name, cond):
    global fails
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        fails += 1


s0 = pg.pg_pool_stats()
check("stats shape", all(k in s0 for k in (
    "in_use", "high_water", "checkouts", "exhausted", "last_exhausted", "max")))
check("baseline zero", s0["in_use"] == 0 and s0["checkouts"] == 0
      and s0["exhausted"] == 0 and s0["last_exhausted"] is None)
check("max mirrors PG_POOL_MAX", s0["max"] == pg._POOL_MAX)

pg._stats_checkout_ok()
pg._stats_checkout_ok()
s = pg.pg_pool_stats()
check("checkout counts", s["in_use"] == 2 and s["checkouts"] == 2
      and s["high_water"] == 2)

pg._stats_release()
s = pg.pg_pool_stats()
check("release decrements, high-water sticks", s["in_use"] == 1
      and s["high_water"] == 2)

pg._stats_release()
pg._stats_release()   # extra release (defensive) must never go negative
s = pg.pg_pool_stats()
check("in_use never negative", s["in_use"] == 0)

pg._stats_exhausted()   # prints one throttled stderr line -- expected
s = pg.pg_pool_stats()
check("exhausted counted + stamped", s["exhausted"] == 1
      and bool(s["last_exhausted"]))
check("checkouts untouched by failure", s["checkouts"] == 2)

print(("OK" if fails == 0 else f"{fails} FAILED"))
sys.exit(1 if fails else 0)
