#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2345: a read that FAILS gives its connection back to the pool.

Each function below is made to fail its query more times than the pool holds.
The pool is real (psycopg2 ThreadedConnectionPool behind pg.pg_connect); only
the physical connections are fakes whose every query raises. Also runs the
check_pg_conn_closed gate over the backend and over the leaking shape itself.

No database, no network.  python3 backend/scripts/test_pg_conn_return.py
"""
import os, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "backend", "scripts"))
os.environ["PG_POOL_MAX"] = "4"
os.environ["PG_POOL_WAIT_MS"] = "50"

import psycopg2

from backend import pg
import check_pg_conn_closed as gate

PASS, FAIL = 0, []


def ok(label, cond, extra=""):
    global PASS
    if cond:
        PASS += 1; print("PASS  " + label)
    else:
        FAIL.append(label); print("FAIL  " + label + ("  => " + str(extra) if extra else ""))


class _Info:
    transaction_status = 0


class _Cur:
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def close(self): pass
    def execute(self, sql, *a):
        if "search_path" not in str(sql):      # the checkout itself succeeds
            raise psycopg2.ProgrammingError("forced: relation does not exist")


class _Raw:
    closed = 0
    autocommit = False
    info = _Info()
    def cursor(self, *a, **k): return _Cur()
    def commit(self): pass
    def rollback(self): pass
    def close(self): self.closed = 1
    def __enter__(self): return self
    def __exit__(self, *a): return False


direct = []


def _fake_connect(*a, **k):
    c = _Raw(); direct.append(c); return c


psycopg2.connect = _fake_connect          # the pool and _direct_connect both use it

from backend import twofa, invite_tokens, router_tokens, baserow_ws, alert_recipients

baserow_ws.all_app_ids = lambda: [1]

def _unavailable_ok(fn):
    """T2437: twofa._row raises TwofaUnavailable (503) on a DB error now; what this
    test measures is that the connection went back to the pool either way."""
    try:
        return fn()
    except twofa.TwofaUnavailable:
        return None


CALLS = {
    "twofa._row": lambda: _unavailable_ok(lambda: twofa._row("t", 1)),
    "twofa.enabled_row_ids": lambda: twofa.enabled_row_ids("t"),
    "twofa.purge": lambda: twofa.purge("t", 1),
    "invite_tokens._scan_table_invite":
        lambda: invite_tokens._scan_table_invite("x", "e", "i", None, None, "tok", "t"),
    "router_tokens._registry_rows": lambda: router_tokens._registry_rows("t"),
    "router_tokens._token_key": lambda: router_tokens._token_key(1),
    "baserow_ws._resolve_watched_tables": lambda: baserow_ws._resolve_watched_tables(),
}

N = 3 * pg._POOL_MAX
for name, call in CALLS.items():
    pg._POOL = None
    before = pg.pg_pool_stats()["exhausted"]
    for _ in range(N):
        try:
            call()
        except psycopg2.Error:
            pass
    s = pg.pg_pool_stats()
    ok(f"{name}: {N} failed reads, pool free", s["in_use"] == 0 and s["exhausted"] == before,
       {"in_use": s["in_use"], "exhausted": s["exhausted"] - before})
    pg._STATS["in_use"] = 0               # one leaking case must not fail the rest

# dedicated (non-pooled) connections: `with conn:` used to leave them open
for name, call in {"alert_recipients.get_all": alert_recipients.get_all,
                   "alert_recipients.set_recipient":
                       lambda: alert_recipients.set_recipient("t", "")}.items():
    del direct[:]
    held = []
    try:
        call()
    except psycopg2.Error as e:
        held.append(e)                    # keeps the frame alive, so GC cannot close it for us
    ok(f"{name}: dedicated connection closed", len(direct) == 1 and direct[0].closed == 1)

# ── the gate ────────────────────────────────────────────────────────────────
LEAK = """
def f():
    try:
        conn = pg_connect()
        with conn.cursor() as cur:
            cur.execute("x")
        conn.close()
    except Exception:
        return None
"""
ok("gate: flags close() outside finally", len(gate.violations(LEAK)) == 1)
ok("gate: flags `with _conn() as conn`",
   len(gate.violations("def f():\n    with _conn() as conn:\n        pass\n")) == 1)
ok("gate: accepts closing()",
   not gate.violations("def f():\n    with closing(pg_connect()) as conn:\n        pass\n"))
ok("gate: accepts try/finally",
   not gate.violations("def f():\n    conn = _conn()\n    conn.autocommit = False\n"
                       "    try:\n        pass\n    finally:\n        conn.close()\n"))
argv, sys.argv = sys.argv, ["x", "--root", ROOT]
ok("gate: backend is clean", gate.main() == 0)
sys.argv = argv

print(f"\n{PASS} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
