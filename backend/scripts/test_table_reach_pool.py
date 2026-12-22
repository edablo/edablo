#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2269: the pool burst of 2026-11-22 (GlitchTip #334 #335 #337 #338).

1. table_reach._link_hop holds at most ONE pool connection at a time, even when
   field_role_blocked_cols opens connections of its own (it did, nested).
2. _hop_tables is single-flight: 25 parallel cold requests run the walk ONCE.
3. baserow_admin._br_j: Baserow 409 ERROR_FAILED_TO_LOCK_TABLE -> HTTP 409 with a
   readable message; a write that times out says it may still be applied.
4. create_raw_field gives Baserow 120 s, not the default 30.

No database, no network: every edge is replaced.

  python3 backend/scripts/test_table_reach_pool.py
"""
import io, os, socket, sys, threading, time, urllib.error

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
PASS, FAIL = 0, []


def ok(label, cond, extra=""):
    global PASS
    if cond:
        PASS += 1; print("PASS  " + label)
    else:
        FAIL.append(label); print("FAIL  " + label + ("  => " + str(extra) if extra else ""))


from backend import pg, permissions_fields, schema_lookup, table_reach as tr

# ── a pool that counts what is held at once ─────────────────────────────────
held = {'now': 0, 'max': 0}
held_lock = threading.Lock()


class _Cur:
    def execute(self, *a, **k): pass
    def fetchall(self): return []


class _Conn:
    def __init__(self):
        with held_lock:
            held['now'] += 1
            held['max'] = max(held['max'], held['now'])
        self._open = True
    def cursor(self): return _Cur()
    def close(self):
        if self._open:
            self._open = False
            with held_lock:
                held['now'] -= 1


pg.pg_connect = lambda *a, **k: _Conn()


def blocked_cols(tid, roles, tenant_id=None):
    # what the real one does on a cold cache: a connection of its own
    c = _Conn(); time.sleep(0.001); c.close()
    return set()


permissions_fields.field_role_blocked_cols = blocked_cols
LINKS = {10: [(101, 'L', 'linkrowfield')], 11: [(111, 'L', 'linkrowfield')], 12: [(121, 'T', 'textfield')]}
schema_lookup.field_catalog = lambda cur, tid: LINKS.get(tid, [])
schema_lookup.link_meta_many = lambda cur, fids: {f: (f // 10 + 100,) for f in fids}

# 1 ── one connection at a time inside the walk
held.update(now=0, max=0)
out = tr._link_hop({10, 11, 12}, {'role1'}, 't')
ok("_link_hop: link targets found", out == {110, 111}, out)
ok("_link_hop: at most one pool connection held at once", held['max'] == 1, held)
ok("_link_hop: every connection returned", held['now'] == 0, held)

# 2 ── single flight
calls = {'n': 0}
real_hop = tr._link_hop


def slow_hop(base, roles, tenant):
    calls['n'] += 1
    time.sleep(0.2)
    return real_hop(base, roles, tenant)


tr._link_hop = slow_hop
tr._cache.clear()
current = {'tenant_id': 't', 'role': 'role1'}
results, errs = [], []


def worker():
    try:
        results.append(tr._hop_tables(current, {10, 11, 12}))
    except Exception as e:   # noqa: BLE001 -- the test reports it
        errs.append(repr(e))


held.update(now=0, max=0)
ts = [threading.Thread(target=worker) for _ in range(25)]
[t.start() for t in ts]; [t.join() for t in ts]
ok("single-flight: no errors", not errs, errs[:2])
ok("single-flight: 25 cold requests ran the walk once", calls['n'] == 1, calls)
ok("single-flight: every request got the same answer", len(results) == 25 and all(r == {110, 111} for r in results))
ok("single-flight: pool high-water stays at 1", held['max'] == 1, held)
tr._link_hop = real_hop

# 3 ── _br_j error mapping
from fastapi import HTTPException
from backend import baserow_admin as ba, maintenance
maintenance.guard_write = lambda method: None
ba._admin_jwt = lambda: 'jwt'


def call_with(exc, method="POST"):
    def fake_urlopen(req, timeout=None):
        raise exc
    orig = ba.urllib.request.urlopen
    ba.urllib.request.urlopen = fake_urlopen
    try:
        ba._br_j("/api/database/fields/table/857/", method=method, body={'name': 'x'})
    except HTTPException as e:
        return e
    finally:
        ba.urllib.request.urlopen = orig
    return None


lock_body = b'{"error":"ERROR_FAILED_TO_LOCK_TABLE_DUE_TO_CONFLICT","detail":"..."}'
e = call_with(urllib.error.HTTPError("u", 409, "Conflict", {}, io.BytesIO(lock_body)))
ok("409 lock -> HTTP 409", e is not None and e.status_code == 409, e and (e.status_code, e.detail))
ok("409 lock -> readable detail", e is not None and "still applying" in str(e.detail), e and e.detail)
e = call_with(urllib.error.HTTPError("u", 409, "Conflict", {}, io.BytesIO(b'{"error":"OTHER"}')))
ok("other 409 stays 502", e is not None and e.status_code == 502, e and e.status_code)
e = call_with(socket.timeout("timed out"))
ok("write timeout -> 502 that says it may still be applied",
   e is not None and e.status_code == 502 and "may still be applied" in str(e.detail), e and e.detail)
e = call_with(socket.timeout("timed out"), method="GET")
ok("read timeout keeps the plain message", e is not None and "Baserow error (timed out)" in str(e.detail), e and e.detail)

# 4 ── create_raw_field timeout
src = open(os.path.join(ROOT, 'backend', 'router_rawdata_fields.py'), encoding='utf-8').read()
i = src.index('def create_raw_field')
body = src[i:src.index('\ndef ', i + 10)]
ok("create_raw_field: Baserow POST gets timeout=120",
   'body=payload, raise_400_as_422=True, timeout=120)' in body)

print(f"\n{PASS} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
