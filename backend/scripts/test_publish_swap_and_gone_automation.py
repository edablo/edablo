#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2498: three answers that were 5xx and should not be.

A. A page read during a Publish: the live folder was moved away and a new one moved in,
   and a reader in between got FileExistsError (500), or no page at all. The swap is now
   one step; where the disk cannot do that, the old two-step way must not lose live.
B. An automation that was deleted meanwhile: Baserow 404 -> our 404, not 502.
C. An automation of another workspace: Baserow 401 PERMISSION_DENIED -> the same 404,
   for this ownership check only. An expired platform login (also 401) stays loud.

No database, no network.  Run: python3 backend/scripts/test_publish_swap_and_gone_automation.py
"""
import io
import json
import os
import sys
import tempfile
import threading
import urllib.error

BOX = tempfile.mkdtemp(prefix="t2498_")
os.environ["PANEL_DATA_DIR"] = BOX
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from backend.scripts.skip_policy import skip_import  # noqa: E402

try:
    from fastapi import HTTPException
    from backend import (automation_step_guard as asg, baserow_admin, maintenance,
                         router_automations as ra, router_interface_publish as rip, tenant_paths as tp)
except Exception as e:                       # pragma: no cover - env-dependent
    skip_import("test_publish_swap_and_gone_automation", e)

FAILS = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else "  -> %s" % (detail,)))
    if not cond:
        FAILS.append(name)


# ---- A. readers during a swap ---------------------------------------------------
T = "acme"
for sub in ("page_configs", "sidebar_config", "record_layouts"):
    for ns in ("draft", "live"):
        d = os.path.join(BOX, T, ns, sub)
        os.makedirs(d)
        with open(os.path.join(d, "p.json"), "w") as f:
            f.write("{}")


def hammer(sub, resolver, swaps=150):
    """Swap `sub` again and again while four readers ask for its folder and its file."""
    stop, errors, missing, reads = threading.Event(), [], [], [0]

    def reader():
        while not stop.is_set():
            try:
                if not os.path.exists(os.path.join(resolver(T), "p.json")):
                    missing.append(1)
            except Exception as exc:  # noqa: BLE001 -- the assertion IS that nothing escapes
                errors.append(repr(exc))
            reads[0] += 1
    threads = [threading.Thread(target=reader) for _ in range(4)]
    [t.start() for t in threads]
    src, dst = os.path.join(BOX, T, "draft", sub), os.path.join(BOX, T, "live", sub)
    try:
        for _ in range(swaps):
            rip._atomic_swap_dir(src, dst)
    except Exception as exc:  # noqa: BLE001
        errors.append("swap: %r" % exc)
    finally:
        stop.set()
        [t.join() for t in threads]
    return errors, len(missing), reads[0]


for sub, resolver in (("page_configs", tp.page_configs_dir), ("sidebar_config", tp.sidebar_config_dir),
                      ("record_layouts", tp.record_layouts_dir)):
    errors, missing, reads = hammer(sub, resolver)
    check("%s: no reader and no swap fails (%d reads)" % (sub, reads), not errors, errors[:2])
    check("%s: the page is there at every moment" % sub, missing == 0, "%d of %d reads" % (missing, reads))

# the exact race of the report: mkdir says "exists", the check right after says "no folder"
real_makedirs, state = os.makedirs, {"n": 0}


def racing(path, mode=0o777, exist_ok=False):
    state["n"] += 1
    if state["n"] == 1:
        raise FileExistsError(17, "File exists", path)
    return real_makedirs(path, mode, exist_ok=exist_ok)


os.makedirs = racing
try:
    got = tp.page_configs_dir(T)
    check("mkdir losing the race is not an error", got.endswith(os.path.join("live", "page_configs")))
except FileExistsError as exc:
    check("mkdir losing the race is not an error", False, repr(exc))
finally:
    os.makedirs = real_makedirs
blocked = os.path.join(BOX, T, "live", "record_forms")
with open(blocked, "w") as f:
    f.write("x")
try:
    tp.record_forms_dir(T)
    check("a FILE where the folder belongs is still an error", False, "no exception")
except FileExistsError:
    check("a FILE where the folder belongs is still an error", True)
os.remove(blocked)

# the two-step way (a disk without an atomic exchange): a reader or a write lands in the gap
if hasattr(rip, "_exchange_dirs"):
    rip._exchange_dirs = lambda a, b: False
src, dst = os.path.join(BOX, T, "draft", "page_configs"), os.path.join(BOX, T, "live", "page_configs")
real_rename = os.rename
for label, content in (("an empty folder", None), ("a file written", "late.json")):
    done = []

    def rename(a, b):
        real_rename(a, b)
        if os.path.abspath(a) == os.path.abspath(dst) and not done:
            done.append(1)
            real_makedirs(dst)
            if content:
                with open(os.path.join(dst, content), "w") as fh:
                    fh.write("{}")
    os.rename = rename
    try:
        rip._atomic_swap_dir(src, dst)
        err = ""
    except Exception as exc:  # noqa: BLE001
        err = repr(exc)
    finally:
        os.rename = real_rename
    check("two steps, %s in the gap: Publish succeeds" % label, done and not err, err)
    check("two steps, %s in the gap: live holds the published pages" % label,
          os.path.isfile(os.path.join(dst, "p.json")), os.listdir(dst))
left = [n for n in os.listdir(os.path.dirname(dst)) if n.startswith(".")]
check("nothing is left beside live", not left, left)

# ---- B + C. ownership of an automation --------------------------------------------
maintenance.guard_write = lambda method: None
baserow_admin._admin_jwt = lambda: "jwt"


def answers(code, body):
    def opener(req, timeout=None):
        if code == 200:
            return io.BytesIO(json.dumps(body).encode())
        raise urllib.error.HTTPError(req.full_url, code, "x", {}, io.BytesIO(json.dumps(body).encode()))
    baserow_admin.urllib.request.urlopen = opener


def outcome(fn, *a):
    try:
        fn(*a)
        return 200, ""
    except HTTPException as exc:
        return exc.status_code, exc.detail


def step(target):
    return outcome(asg.guard_step, {"type": "start_workflow", "workflow_id": target}, T, 10, 500,
                   ra._assert_wf_in_tenant)


GONE = (404, "Automation not found")
answers(404, {"error": "ERROR_AUTOMATION_WORKFLOW_DOES_NOT_EXIST", "detail": "x"})
deleted = outcome(ra._assert_wf_in_tenant, 383, 500)
check("deleted automation -> 404", deleted == GONE, deleted)
check("step pointing at a deleted automation -> 404", step(383) == GONE, step(383))
answers(401, {"error": "PERMISSION_DENIED", "detail": "You don't have the required permission."})
foreign = outcome(ra._assert_wf_in_tenant, 1, 500)
check("automation of another workspace -> the same 404", foreign == GONE, foreign)
check("step pointing at another workspace -> the same 404", step(1) == GONE, step(1))
got = outcome(baserow_admin._br_j, "/api/automation/workflow/1/nodes/")
check("PERMISSION_DENIED anywhere else stays 502", got[0] == 502, got)
got = outcome(lambda: baserow_admin._br_j("/api/database/tables/1/", not_found="Table not found"))
check("... also for a caller that only maps 404", got[0] == 502, got)
answers(401, {"error": "ERROR_INVALID_ACCESS_TOKEN", "detail": "expired"})
got = outcome(ra._assert_wf_in_tenant, 10, 500)
check("an expired platform login stays 502", got[0] == 502, got)
answers(200, {"id": 10, "automation_id": 499})
check("an automation of another app -> 404", outcome(ra._assert_wf_in_tenant, 10, 500) == GONE)
answers(200, {"id": 10, "automation_id": 500})
check("our own automation passes", outcome(ra._assert_wf_in_tenant, 10, 500)[0] == 200)

import shutil  # noqa: E402
shutil.rmtree(BOX, ignore_errors=True)
print("FAILED: %s" % FAILS if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
