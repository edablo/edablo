#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2453 -- two Baserow refusals that used to surface as 5xx error events.
 1. clone-status for a job Baserow already expired -> clean 404, a foreign job stays 404.
 2. bulk-patch naming one row twice -> 422 before Baserow is called (was 502).
Pure stubs, no server needed:  python3 backend/scripts/test_t2453_baserow_refusals.py"""
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from fastapi import HTTPException
from backend import router_provision as rp
from backend import router_baserow_write as rw

fails = []


def check(label, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + label + (("  -- " + str(detail)) if detail and not cond else ""))
    if not cond:
        fails.append(label)


# -- 1: clone-status
rp.require_owner = lambda c: None
rp.tenant_app_ids = lambda t: [10]
cur = {"tenant_id": 1}

def gone(*a, **k):
    raise HTTPException(502, 'Baserow 404: {"error":"ERROR_JOB_DOES_NOT_EXIST"}')
import backend.baserow_admin as ba
ba._br_j = gone
rp._br_job = ba._br_job
try:
    rp.clone_status(50, cur); check("vanished job answers 404", False, "no raise")
except HTTPException as e:
    check("vanished job answers 404", e.status_code == 404, e.status_code)

def boom(*a, **k):
    raise HTTPException(502, "Baserow 500: internal")
ba._br_j = boom
try:
    rp.clone_status(50, cur); check("other Baserow failure stays 502", False)
except HTTPException as e:
    check("other Baserow failure stays 502", e.status_code == 502, e.status_code)

ba._br_j = lambda *a, **k: {"type": "duplicate_application", "original_application": {"id": 99}, "state": "pending"}
try:
    rp.clone_status(51, cur); check("foreign job still 404", False)
except HTTPException as e:
    check("foreign job still 404", e.status_code == 404, e.status_code)

ba._br_j = lambda *a, **k: {"type": "duplicate_application", "original_application": {"id": 10}, "state": "pending", "progress_percentage": 5}
check("own pending job still answers state", rp.clone_status(52, cur).get("state") == "pending")

# -- 2: bulk-patch duplicate ids
called = []
for n in ("require_table_in_tenant", "_require_table_reach", "_require_widget_access", "_bulk_guard",
          "_require_widget_op", "_require_rows_in_scope"):
    setattr(rw, n, lambda *a, **k: None)
rw._field_title_to_col = lambda t: {}
rw._refuse_unknown_keys = lambda *a, **k: None
rw._reject_hidden_write = lambda *a, **k: None
rw.validate_write = lambda *a, **k: None
rw._run_bulk_patch = lambda *a, **k: called.append(1) or ([], [], 0, False)
rw._pg_rows_raw = lambda *a, **k: {}
cur2 = {"tenant_id": 1}
try:
    rw.bulk_patch_table_rows("1909", {"items": [{"id": 5, "A": 1}, {"id": 6, "A": 1}, {"id": 5, "A": 2}]}, None, None, None, cur2)
    check("duplicate ids -> 422", False, "no raise")
except HTTPException as e:
    check("duplicate ids -> 422", e.status_code == 422 and "5" in str(e.detail), (e.status_code, e.detail))
check("Baserow not called on duplicates", not called)
r = rw.bulk_patch_table_rows("1909", {"items": [{"id": 5, "A": 1}, {"id": 6, "A": 1}]}, None, None, None, cur2)
check("distinct ids pass the gate", bool(called))

print("FAILED: " + ", ".join(fails) if fails else "test_t2453: all checks passed")
sys.exit(1 if fails else 0)
