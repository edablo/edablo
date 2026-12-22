#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_session_liveness_singleflight.py -- T2441/T2442: one lookup for a burst.

Run: python3 backend/scripts/test_session_liveness_singleflight.py   (no DB, no network)
30 parallel status() calls on a cold cache = ONE connection; a failed lookup is
unknown (None), never "ok", and does not make every waiter retry; invalidate()
during a lookup stops the stale answer being cached.
"""
import sys, pathlib, threading, time
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import backend.session_liveness as sl                      # noqa: E402

passed, failed = 0, []
def ok(name, cond, detail=None):
    global passed
    if cond: passed += 1; print('  OK   ' + name)
    else: failed.append(name); print('  FAIL ' + name + ('  -- ' + repr(detail) if detail is not None else ''))

calls = {"n": 0, "ans": "ok", "delay": 0.3, "hook": None}
def fake_read(login, tenant):
    calls["n"] += 1
    if calls["hook"]: calls["hook"]()
    time.sleep(calls["delay"])
    return calls["ans"]
sl._read = fake_read

def burst(n=30):
    out = []
    ts = [threading.Thread(target=lambda: out.append(sl.status("a@b.c", "northwind"))) for _ in range(n)]
    [t.start() for t in ts]; [t.join() for t in ts]
    return out

sl.invalidate()
res = burst()
ok('30 parallel calls on a cold cache = ONE connection', calls["n"] == 1, calls["n"])
ok('...and all get the answer', res.count("ok") == 30, res)
n = calls["n"]; sl.status("a@b.c", "northwind")
ok('inside the TTL: no lookup', calls["n"] == n)
ok('another login is not blocked by the first', (sl.status("x@y.z", "northwind"), calls["n"]) == ("ok", n + 1))

print('=== failure is unknown, never ok, and not retried by every waiter ===')
sl.invalidate(); calls.update(n=0, ans=None)
res = burst()
ok('failed lookup -> None for everybody', res.count(None) == 30, res)
ok('...from ONE connection', calls["n"] == 1, calls["n"])
sl.invalidate(); calls.update(ans="ok", n=0)
sl._CACHE[("northwind", "a@b.c")] = (time.time() - 60, "gone")      # expired, but inside STALE_S
calls["ans"] = None
ok('failed lookup reuses the last known answer inside STALE_S', sl.status("a@b.c", "northwind") == "gone")

print('=== invalidate during a lookup ===')
sl.invalidate(); calls.update(n=0, ans="ok", delay=0.3, hook=None)
t = threading.Thread(target=lambda: sl.status("a@b.c", "northwind")); t.start()
time.sleep(0.1); sl.invalidate(); t.join()
ok('an answer read before invalidate() is not cached', ("northwind", "a@b.c") not in sl._CACHE)

print(f'\n{passed} passed, {len(failed)} failed' + (': ' + ', '.join(failed) if failed else ''))
sys.exit(1 if failed else 0)
