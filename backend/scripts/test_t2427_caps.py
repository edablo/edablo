#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2427: caps on /api/jobs/acknowledge, /api/jobs/recent and /api/config/integrity.
Caps come from the measured LIVE maximum; a refusal names the limit.

Run: python3 backend/scripts/test_t2427_caps.py
"""
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, _ROOT)

from fastapi import HTTPException  # noqa: E402
from backend import router_jobs as RJ  # noqa: E402
from backend import router_config_integrity as RCI  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(f"  {'ok  ' if cond else 'FAIL'} {name} {'' if cond else detail}")
    if not cond:
        FAILS.append(name)


def status(fn, *a, **k):
    try:
        fn(*a, **k)
        return None
    except HTTPException as e:
        return e.status_code


CUR = {"tenant_id": "t", "session": {"login": "a@b.c"}}
print("test_t2427_caps")
check("acknowledge: 501 ids -> 413", status(RJ.acknowledge_jobs, {"job_ids": list(range(501))}, CUR) == 413)
check("acknowledge: not a list -> 422", status(RJ.acknowledge_jobs, {"job_ids": "1"}, CUR) == 422)
# 500 ids passes the cap and goes on to the database (no DB here: any other outcome than 413/422 is the cap letting it through)
try:
    RJ.acknowledge_jobs({"job_ids": list(range(500))}, CUR)
    passed = True
except HTTPException as e:
    passed = e.status_code not in (413, 422)
except Exception:  # noqa: BLE001 -- the missing database, which is after the cap
    passed = True
check("acknowledge: exactly 500 is not refused by the cap", passed)
check("recent: limit bound is the same as write_jobs' own clamp", RJ.write_jobs._RECENT_MAX == 100)

tree = lambda n: {"conditions": [{"field": "a"}] * n}
nest = {"conditions": []}
cur = nest
for _ in range(25):
    nxt = {"conditions": []}
    cur["conditions"].append(nxt)
    cur = nxt
check("a normal plan passes", status(RCI.check_caps, [(1, [{"tree": tree(11)}] * 33, None, [{"field": "x"}] * 2)]) is None)
check("101 tables -> 413", status(RCI.check_caps, [(i, None, None, None) for i in range(101)]) == 413)
check("501 trees -> 413", status(RCI.check_caps, [(1, [{"tree": tree(1)}] * 501, None, None)]) == 413)
check("trees counted across groups", status(RCI.check_caps, [(1, [{"tree": tree(1)}] * 300, None, None), (2, [{"tree": tree(1)}] * 300, None, None)]) == 413)
check("501 refs -> 413", status(RCI.check_caps, [(1, None, None, [{"field": "x"}] * 501)]) == 413)
check("a 26-deep tree -> 413 (not a RecursionError)", status(RCI.check_caps, [(1, [{"tree": nest}], None, None)]) == 413)
check("a deep single filter -> 413", status(RCI.check_caps, [(1, None, nest, None)]) == 413)
check("junk entries do not crash the counter", status(RCI.check_caps, [(1, [None, 3, {"tree": None}], None, "x")]) is None)

print("FAILED: %s" % FAILS if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
