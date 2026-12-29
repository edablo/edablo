#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2696 -- requests take turns, jobs are counted, stream row sets are shared."""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from fastapi import FastAPI, HTTPException                      # noqa: E402
from backend import limits, sse_row_scope                       # noqa: E402

FAIL = 0


def chk(label, cond, detail=""):
    global FAIL
    FAIL += 0 if cond else 1
    print(("PASS  " if cond else "FAIL  ") + label + ("" if cond else "  " + str(detail)))


async def turns():
    gate = limits.Turns("t", per_key=2, total=3, wait_s=5)
    now, peak, mine = [0], [0], {}
    worst = {}

    async def job(key):
        async with gate.hold(key):
            now[0] += 1
            mine[key] = mine.get(key, 0) + 1
            peak[0] = max(peak[0], now[0])
            worst[key] = max(worst.get(key, 0), mine[key])
            await asyncio.sleep(0.01)
            now[0] -= 1
            mine[key] -= 1

    await asyncio.gather(*[job(k) for k in "aaaaaabbbb"])
    chk("all of them ran, within both limits", peak[0] == 3 and max(worst.values()) == 2 and gate.running() == 0,
        (peak, worst, gate.running()))
    short = limits.Turns("s", per_key=1, total=1, wait_s=0.02)
    async with short.hold("a"):
        try:
            async with short.hold("b"):
                pass
            code = None
        except HTTPException as e:
            code = e.status_code
    chk("a wait past the limit is a 503", code == 503, code)
    async with short.hold("b"):
        pass
    chk("... and leaves nothing behind", short.running() == 0)


asyncio.run(turns())

jobs = limits.OpenJobs(per_person=2, per_company=3)
a = {"tenant_id": "t", "session": {"login": "a"}}
b = {"tenant_id": "t", "session": {"login": "b"}}
first, second = jobs.take(a), jobs.take(a)


def refused(who):
    try:
        jobs.take(who)
    except HTTPException as e:
        return e.status_code


chk("a third job of one person is refused", refused(a) == 429)
first(lambda: None)()
chk("a finished job frees its place", refused(a) is None)

x = sse_row_scope._Known(range(1000))
y = sse_row_scope._Known(range(1000))
chk("two streams share one row set", x.base is y.base)
x.forget([1])
x.add([5000])
chk("... and keep their own changes", 1 not in x and 5000 in x and 1 in y and 5000 not in y)

# every route that was meant to take turns does
from backend import main                                        # noqa: E402

gated = {r.path for r in main.app.routes for d in getattr(r, "dependencies", [])
         if getattr(d.dependency, "__module__", "") == "backend.turn_gates"}
for path in ("/api/baserow/tables/{table_id}/aggregate", "/api/baserow/tables/{table_id}/tab-counts",
             "/api/baserow/tables/{table_id}/pivot-aggregate", "/api/baserow/tables/{table_id}/data",
             "/api/baserow/tables/{table_id}/rows/bulk-patch", "/api/thumbnail", "/api/preview",
             "/api/widget-aggregate/batch", "/api/ai/text-assist"):
    chk("takes turns: " + path, path in gated, sorted(gated))

# over HTTP: the turn is held while the handler runs and freed after it
from fastapi.testclient import TestClient                       # noqa: E402
from backend import turn_gates as TG                            # noqa: E402
from backend.deps import get_current_user                       # noqa: E402

app, held = FastAPI(), []


@app.get("/data", dependencies=[TG.full_load_turn])
def data(limit: int = 200, row_id: int = None, row_ids: str = ""):
    held.append(TG.FULL_LOAD.running())
    return {}


@app.get("/job", dependencies=[TG.turn(TG.HEAVY_READ)])
def job():
    held.append(TG.HEAVY_READ.running())
    raise HTTPException(400, "no")


app.dependency_overrides[get_current_user] = lambda: {"tenant_id": "t", "session": {"login": "a"}}
with TestClient(app) as client:
    codes = [client.get(p).status_code for p in ("/data?limit=0", "/data", "/job", "/data?limit=x")]
chk("over HTTP: a whole-table read takes a turn, a page does not, a refusal frees it",
    codes == [200, 200, 400, 422] and held == [1, 0, 1] and TG.FULL_LOAD.running() == TG.HEAVY_READ.running() == 0,
    (codes, held))

sys.exit(1 if FAIL else 0)
