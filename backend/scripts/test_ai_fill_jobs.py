#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
backend/scripts/test_ai_fill_jobs.py -- T1963: the AI fill in-flight registry and
the named SSE event it rides on.

What is pinned:
  * begin/end/snapshot: a running job is visible (that is what a page reloaded
    mid-job reads), a finished one is gone, a failed one keeps its reason, and
    one tenant never sees another's rows.
  * end() is tolerant: closing keys that never started pushes nothing.
  * sse.push_table_event delivers from a WORKER THREAD into the loop that owns
    the queue, and event_stream names the frame `aifill` -- a frame named
    `refresh` would make every widget on the page refetch for a cosmetic cue.
  * _recompute_job keeps its new keywords (force, settle) -- fill_row calls them.

Run: python3 backend/scripts/test_ai_fill_jobs.py   (plain python, no framework)
"""
import asyncio
import os
import sys
import threading

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from backend import ai_fill_jobs as jobs   # noqa: E402
from backend import sse                     # noqa: E402

passed = failed = 0


def ok(what, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print("PASS ", what)
    else:
        failed += 1
        print("FAIL ", what, "--", detail)


pushed = []
sse.push_table_event = lambda tid, typ, data: pushed.append((str(tid), typ, data)) or True

# ── registry ────────────────────────────────────────────────────────────────
jobs.begin("northwind", 861, 7, ["field_1", "field_2"])
snap = jobs.snapshot("northwind", 861)
ok("running job is in the snapshot", snap.get("7", {}).get("running") and set(snap["7"]["running"]) == {"field_1", "field_2"}, snap)
ok("another tenant does not see it", jobs.snapshot("other", 861) == {}, jobs.snapshot("other", 861))
ok("begin pushed a running event", pushed and pushed[-1][1] == "aifill" and pushed[-1][2]["state"] == "running", pushed[-1:])

jobs.end("northwind", 861, 7, ["field_1"], written=["field_1"])
snap = jobs.snapshot("northwind", 861)
ok("a closed key leaves the snapshot", snap.get("7", {}).get("running") == ["field_2"], snap)
ok("done event carries what was written", pushed[-1][2]["state"] == "done" and pushed[-1][2]["written"] == ["field_1"], pushed[-1])

jobs.end("northwind", 861, 7, ["field_2"], error="attachment field is empty")
snap = jobs.snapshot("northwind", 861)
ok("a failure is kept with its reason", snap.get("7", {}).get("failed", {}).get("error") == "attachment field is empty", snap)
ok("and nothing is running any more", "running" not in snap.get("7", {}), snap)

n = len(pushed)
jobs.end("northwind", 861, 99, ["field_9"])
ok("end() of a key that never ran pushes nothing", len(pushed) == n, pushed[n:])

jobs.begin("northwind", 861, 7, ["field_2"])
ok("a new start clears the old failure", "failed" not in jobs.snapshot("northwind", 861).get("7", {}), jobs.snapshot("northwind", 861))
jobs.end("northwind", 861, 7, ["field_2"])

jobs._failed[("northwind", 861, 8)] = {"fields": ["f"], "error": "old", "at": 0}
ok("an expired failure is dropped", "8" not in jobs.snapshot("northwind", 861), jobs.snapshot("northwind", 861))

# ── the SSE hand-over from a thread ─────────────────────────────────────────
import importlib                            # noqa: E402
sse = importlib.reload(sse)


async def _sse_roundtrip():
    q = sse.register("pg_x", ["861"])
    gen = sse.event_stream("pg_x", ["861"], q)
    first = await gen.__anext__()
    t = threading.Thread(target=lambda: sse.push_table_event(861, "aifill", {"row": 7, "state": "running", "fields": ["field_1"]}))
    t.start()
    t.join()
    frame = await asyncio.wait_for(gen.__anext__(), timeout=2)
    sse.unregister("pg_x", ["861"], q)
    return first, frame

first, frame = asyncio.run(_sse_roundtrip())
ok("stream opens with connected", first.startswith("event: connected"), first)
ok("a thread-pushed event arrives as `event: aifill`", frame.startswith("event: aifill\n") and '"row": 7' in frame, frame)

# ── the engine keeps the keywords fill_row passes ───────────────────────────
src = open(os.path.join(os.path.dirname(__file__), "..", "router_ai_fill.py"), encoding="utf-8").read()
ok("_recompute_job takes force= and settle=",
   "def _recompute_job(current, tid, row_id, groups, written_keys, force=False, settle=1.5):" in src, "")
ok("_recompute_job reports begin and end", "_jobs.begin(tenant, tid, row_id, targets)" in src and "_jobs.end(tenant, tid, row_id, _run_keys" in src, "")

job = src[src.index("def _recompute_job("):src.index("def spawn_recompute(")]
ok("the AI mark is stored BEFORE the values are written (other screens re-read marks on that write's refresh)",
   job.index("_fill_prov_set(") < job.index("_br_as_user(current,"), "")

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
