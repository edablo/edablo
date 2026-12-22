#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2404: pool under load -- waiting without polling, and pg_invalidate under load.

Fake physical connections, real psycopg2 ThreadedConnectionPool. No database.
  python3 backend/scripts/test_pg_pool_t2404.py
"""
import os, sys, threading, time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
os.environ["PG_POOL_MAX"] = "3"
os.environ["PG_POOL_WAIT_MS"] = "2000"

import psycopg2
from backend import pg

FAIL = []


def ok(label, cond, extra=""):
    print(("PASS  " if cond else "FAIL  ") + label + ("" if cond else "  => " + str(extra)))
    if not cond:
        FAIL.append(label)


class _Info:
    transaction_status = 0


class _Cur:
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def close(self): pass
    def execute(self, *a): pass


class _Raw:
    autocommit = False
    info = _Info()
    def __init__(self): self.closed = 0
    def cursor(self, *a, **k): return _Cur()
    def commit(self): pass
    def rollback(self): pass
    def close(self): self.closed = 1


made = []
def _fake(*a, **k):
    c = _Raw(); made.append(c); return c
psycopg2.connect = _fake
pg.docker_host_invalidate = lambda *a, **k: None

# 1. 12 threads, 3 connections, each holds 50 ms: everybody gets served by waiting
errors, done = [], []
def worker():
    try:
        c = pg.pg_connect(); time.sleep(0.05); c.close(); done.append(1)
    except Exception as e:
        errors.append(repr(e))
ts = [threading.Thread(target=worker) for _ in range(12)]
t0 = time.monotonic()
[t.start() for t in ts]; [t.join() for t in ts]
ok("12 callers on 3 connections all served", len(done) == 12 and not errors, errors[:2])
ok("wait is bounded by the work, not by the 2 s limit", time.monotonic() - t0 < 1.5, time.monotonic() - t0)
ok("pool counters back to zero", pg.pg_pool_stats()["in_use"] == 0, pg.pg_pool_stats())

# 2. pg_invalidate while a request holds a connection: it stays open until returned
held = pg.pg_connect()
raw = held._conn
pg.pg_invalidate()
ok("in-flight connection NOT closed by pg_invalidate", raw.closed == 0)
held.close()
ok("returned to a retired pool -> really closed", raw.closed == 1)
c2 = pg.pg_connect()
ok("next checkout builds a fresh pool", c2._pool is pg._POOL and c2._conn is not raw)
c2.close()

# 3. invalidate storm during load: no 'connection already closed' and no leak
errors.clear(); stop = threading.Event()
def churn():
    while not stop.is_set():
        try:
            c = pg.pg_connect()
            if c._conn.closed: errors.append("closed under us")
            time.sleep(0.002); c.close()
        except Exception as e:
            errors.append(repr(e))
def inval():
    for _ in range(30):
        pg.pg_invalidate(); time.sleep(0.005)
ws = [threading.Thread(target=churn) for _ in range(6)]; iv = threading.Thread(target=inval)
[w.start() for w in ws]; iv.start(); iv.join(); stop.set(); [w.join() for w in ws]
ok("30 invalidations under 6 busy threads: no closed-under-us, no errors", not errors, errors[:3])
ok("nothing left in use", pg.pg_pool_stats()["in_use"] == 0, pg.pg_pool_stats())

print(f"\n{'FAIL' if FAIL else 'OK'}: {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
