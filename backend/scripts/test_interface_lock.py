#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2427 point 1 / T2430 point 7: Publish and rollback hold one lock per tenant,
and a swap's staging directory name cannot collide.

Run: python3 backend/scripts/test_interface_lock.py
"""
import os
import sys
import tempfile
import threading
import time

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, _ROOT)

from fastapi import HTTPException  # noqa: E402
from backend import interface_lock as IL  # noqa: E402
from backend import router_interface_publish as RIP  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(f"  {'ok  ' if cond else 'FAIL'} {name} {'' if cond else detail}")
    if not cond:
        FAILS.append(name)


box = tempfile.mkdtemp(prefix="t2427-")
IL.tenant_data_root = lambda t: os.path.join(box, str(t))

print("test_interface_lock")
# 1. a second holder waits, then gets a 409 with a sentence
got = {}
with IL.interface_swap_lock("a"):
    def second():
        try:
            with IL.interface_swap_lock("a", wait=0.3):
                got["r"] = "entered"
        except HTTPException as e:
            got["r"] = e.status_code
    t = threading.Thread(target=second)
    t.start()
    t.join()
check("a second Publish on the same tenant gets 409 while the first runs", got.get("r") == 409, got)

# 2. another tenant is not blocked
with IL.interface_swap_lock("a"):
    try:
        with IL.interface_swap_lock("b", wait=0.3):
            ok = True
    except HTTPException:
        ok = False
check("another tenant is not blocked", ok)

# 3. released after the block (also after an exception)
try:
    with IL.interface_swap_lock("a"):
        raise RuntimeError("boom")
except RuntimeError:
    pass
try:
    with IL.interface_swap_lock("a", wait=0.3):
        free = True
except HTTPException:
    free = False
check("the lock is released after an exception", free)

# 4. a waiting caller gets in as soon as the holder leaves
order = []
def holder():
    with IL.interface_swap_lock("c"):
        order.append("h-in")
        time.sleep(0.4)
        order.append("h-out")
def waiter():
    time.sleep(0.1)
    with IL.interface_swap_lock("c", wait=5):
        order.append("w-in")
th, tw = threading.Thread(target=holder), threading.Thread(target=waiter)
th.start(); tw.start(); th.join(); tw.join()
check("a waiter enters only after the holder left", order == ["h-in", "h-out", "w-in"], order)

# 5. many concurrent swaps never interleave and never collide on a name
src = os.path.join(box, "draft", "page_configs")
dst = os.path.join(box, "live", "page_configs")
os.makedirs(src)
os.makedirs(dst)
for i in range(30):
    open(os.path.join(src, f"p{i}.json"), "w").write("{}")
errs = []
def swap():
    try:
        with IL.interface_swap_lock("d", wait=30):
            RIP._atomic_swap_dir(src, dst)
    except Exception as e:  # noqa: BLE001
        errs.append(repr(e))
ts = [threading.Thread(target=swap) for _ in range(12)]
[x.start() for x in ts]; [x.join() for x in ts]
check("12 parallel Publishes: no error", not errs, errs)
check("live holds the full copy afterwards", len(os.listdir(dst)) == 30, os.listdir(dst)[:3])
left = [n for n in os.listdir(os.path.dirname(dst)) if n.startswith(".page_configs.")]
check("no staging / backup directory is left behind", not left, left)

# 6. staging names are unique even without the lock (same millisecond, same pid)
import tempfile as _t
names = {_t.mkdtemp(prefix=".page_configs.publishing.", dir=box) for _ in range(200)}
check("200 staging dirs, 200 distinct names", len(names) == 200)

print("FAILED: %s" % FAILS if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
