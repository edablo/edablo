#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pg_headroom.py -- T1008.

  * the server-wide connection count alarms once when it gets close to
    max_connections, does not repeat every reading, and re-arms after recovery;
  * a refused connection ("too many clients") alarms although no reading is possible;
  * the 503 of /api/health names the channel to a signed-in caller only;
  * the Baserow socket follows new tables without reconnecting, and at once when a page shows one (T2494).

No database, no network.   python3 backend/scripts/test_pg_headroom.py
"""
import asyncio
import json
import logging
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend import baserow_ws, pg_headroom as ph, router_health as rh
except Exception as e:                                  # noqa: BLE001
    skip_import("test_pg_headroom", e)

FAILS = []


def check(label, cond, extra=""):
    print(("PASS  " if cond else "FAIL  ") + label + ("" if cond else f"  => {extra}"))
    if not cond:
        FAILS.append(label)


class _Log(logging.Handler):
    def __init__(self):
        super().__init__(logging.ERROR)
        self.got = []

    def emit(self, r):
        self.got.append(r.getMessage())


alarms = _Log()
ph.log.addHandler(alarms)
ph.log.propagate = False

# -- the alarm --------------------------------------------------------------
ph.record(10, 5, 100, now=1000)
check("10 of 100 is quiet", ph.state()["level"] == "ok" and not alarms.got, alarms.got)
ph.record(65, 60, 100, now=1030)
check("65 of 100 is a warning in the widget, not an alarm", ph.state()["level"] == "warn" and not alarms.got)
ph.record(85, 80, 100, now=1060)
check("85 of 100 raises one alarm that says how many are idle",
      len(alarms.got) == 1 and "85 of 100" in alarms.got[0] and "80 idle" in alarms.got[0], alarms.got)
ph.record(90, 85, 100, now=1090)
check("...and the next reading does not repeat it", len(alarms.got) == 1, alarms.got)
ph.record(91, 85, 100, now=1060 + ph.ALARM_EVERY_S + 1)
check("...but an hour later it does", len(alarms.got) == 2, alarms.got)
ph.record(10, 5, 100, now=9000)
ph.record(88, 80, 100, now=9030)
check("after a recovery the next climb is a new alarm", len(alarms.got) == 3, alarms.got)
check("the peak is remembered", ph.state()["high_water"] == 91, ph.state())

ph.record(10, 5, 100, now=9060)
ph.note_failure(Exception("connection refused"))
check("a database that is merely down is not a headroom alarm", len(alarms.got) == 3 and ph.state()["refused"] == 0)
ph.note_failure(Exception("FATAL:  sorry, too many clients already"))
check("a refused connection alarms without a reading", len(alarms.got) == 4 and ph.state()["refused"] == 1, alarms.got)


# -- sampling ---------------------------------------------------------------
class _Conn:
    def __init__(self, row):
        self.row, self.n = row, 0

    def cursor(self):
        return self

    def execute(self, _q):
        self.n += 1
        if self.row is None:
            raise RuntimeError("no permission")

    def fetchone(self):
        return self.row


ph._state["at"] = 0.0
c = _Conn((7, 3, 100))
ph.sample(c)
ph.sample(c)
check("sampling is throttled", c.n == 1 and ph.state()["used"] == 7, (c.n, ph.state()))
ph._state["at"] = 0.0
ph.sample(_Conn(None))
check("a failed reading never raises into the health probe", True)


# -- the 503 ----------------------------------------------------------------
class _Req:
    def __init__(self):
        self.headers = {"x-forwarded-for": "9.9.9.9"}
        self.client = type("C", (), {"host": "203.0.113.7"})()


real_user, real_probe, real_rl = rh._optional_user, rh._db_probe_cached, rh._rate_limited
rh._db_probe_cached = lambda: False
rh._rate_limited = lambda *a: False
try:
    rh._optional_user = lambda r: {"user": {}}
    r = rh.health_check(_Req())
    check("503 names the channel to a signed-in user",
          r.status_code == 503 and json.loads(r.body) == {"detail": "db_unavailable", "channel": rh._CHANNEL}, r.body)
    rh._optional_user = lambda r: None
    r = rh.health_check(_Req())
    check("...and nothing to an anonymous one",
          r.status_code == 503 and json.loads(r.body) == {"detail": "db_unavailable"}, r.body)
finally:
    rh._optional_user, rh._db_probe_cached, rh._rate_limited = real_user, real_probe, real_rl


# -- the socket -------------------------------------------------------------
class _Ws:
    def __init__(self):
        self.sent = []

    async def send(self, m):
        self.sent.append(json.loads(m)["table_id"])


async def _follow():
    answers = [[1, 2], [], [1, 2, 3], [1, 2, 3]]
    baserow_ws._resolve_watched_tables = lambda: answers.pop(0) if answers else [1, 2, 3]
    baserow_ws._RESYNC_S = 0.01
    ws = _Ws()
    t = asyncio.create_task(baserow_ws._follow_new_tables(ws, {1, 2}))
    await asyncio.sleep(0.3)
    t.cancel()
    return ws.sent


sent = asyncio.run(_follow())
check("a new table is subscribed once on the open socket", sent == [3], sent)



async def _asked_for():
    # T2494: the nine-minute round is far away; a page that shows table 3 brings it at once, once
    rounds = []
    def resolve():
        rounds.append(1)
        return [1, 2, 3]
    baserow_ws._resolve_watched_tables = resolve
    baserow_ws._RESYNC_S = 60
    told = []
    async def broadcast(t, **kw):
        told.append(t)
    keep, baserow_ws.sse_manager.broadcast = baserow_ws.sse_manager.broadcast, broadcast
    ws = _Ws()
    t = asyncio.create_task(baserow_ws._follow_new_tables(ws, {1, 2}))
    await asyncio.sleep(0.05)
    baserow_ws.want_tables(["1", "2"])
    await asyncio.sleep(0.1)
    idle = len(rounds)
    for _ in range(3):
        baserow_ws.want_tables(["3", "2", "__raw"])
    await asyncio.sleep(0.2)
    baserow_ws.want_tables(["99"])       # a table nobody may follow: one round, no loop
    await asyncio.sleep(0.1)
    baserow_ws.want_tables(["99"])
    await asyncio.sleep(0.1)
    t.cancel()
    baserow_ws.sse_manager.broadcast = keep
    return idle, ws.sent, told, len(rounds)

idle, sent, told, rounds = asyncio.run(_asked_for())
check("known tables ask for no extra round", idle == 0, idle)
check("a page with a new table gets it followed at once, and is told", sent == [3] and told == ["3"], (sent, told))
check("an unknown table costs one round, not one per tab", rounds == 2, rounds)

print()
if FAILS:
    print("FAILED: " + ", ".join(FAILS))
    sys.exit(1)
print("pg headroom OK")
