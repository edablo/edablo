#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2659 -- a race is an answer, not a server error: a second delete of a record, a recovery
copy closed while it is read, a publish while others run, a delete during a publish.
  python3 backend/scripts/test_t2659_races.py"""
import os
import sys
from contextlib import nullcontext

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from fastapi import HTTPException                       # noqa: E402
from backend import automation_publish_race as APR      # noqa: E402
from backend import router_automations as RA            # noqa: E402
from backend import router_baserow_write as RW          # noqa: E402
from backend import router_recovery as RR               # noqa: E402
from backend.pg import PgError                          # noqa: E402

FAILS = []


def check(name, ok, detail=""):
    print(("  ok   " if ok else "  FAIL ") + name + ("" if ok else "  %r" % (detail,)))
    if not ok:
        FAILS.append(name)


def answer(fn, *a, **k):
    try:
        return 200, fn(*a, **k)
    except HTTPException as e:
        return e.status_code, e.detail
    except Exception as e:  # noqa: BLE001
        return "crash", e


CUR = {"tenant_id": "t", "user": {}, "session": {}}

# B. the second delete: 404, and no second history entry
logged = []
for n in ("require_table_for_row_delete", "_require_table_reach", "_require_widget_access", "_require_widget_op",
          "_require_rows_in_scope"):
    setattr(RW, n, lambda *a, **k: None)
RW._pg_rows_raw = lambda *a: {}
RW.log_change = lambda *a, **k: logged.append(a)
from backend.baserow_client import _raise_br_error_body  # noqa: E402
RW._br_as_user = lambda *a, **k: _raise_br_error_body(400, '{"error":"ERROR_CANNOT_DELETE_ALREADY_DELETED_ITEM","detail":"x"}')
got = answer(RW.delete_table_row, "5", 7, None, None, None, CUR)
check("second delete -> 404 with a sentence", got == (404, "This record is already deleted."), got)
check("second delete writes no history", logged == [], logged)


# C. a recovery copy closed under the read
class Gone(PgError):
    pgcode = "42P01"


class Other(PgError):
    pgcode = "22P02"


RR._require_owner = lambda c: None
RR.restore_lock = lambda t: nullcontext()
RR.rp.may_rewind_data = lambda c: (True, "")
CALLS = {
    "tables": ("recovery_tables", lambda: RR.tables("snap_a", CUR)),
    "rows": ("recovery_rows", lambda: RR.rows("snap_a", 5, 200, 0, "", CUR)),
    "diff": ("diff_table", lambda: RR.diff("snap_a", 5, CUR)),
    "restore-rows": ("restore_rows", lambda: RR.restore_rows(RR.RestoreRowsRequest(snap_schema="snap_a", table_id=5, row_ids=[1]), CUR)),
    "restore-table": ("restore_table", lambda: RR.restore_table(RR.RestoreTableRequest(snap_schema="snap_a", table_id=5), CUR)),
    "restore-tenant": ("restore_tenant", lambda: RR.restore_tenant(RR.RestoreTenantRequest(snap_schema="snap_a", confirm="t"), CUR)),
}


def raising(exc):
    def f(*a, **k):
        raise exc
    return f


for label, (fn, call) in CALLS.items():
    setattr(RR.rm, fn, raising(Gone()))
    RR.rm.copy_is_open = lambda t, s: False
    got = answer(call)
    check(f"{label}: the copy is gone -> 404", got == (404, "This copy is closed or not ready. Open the recovery point again."), got)
    RR.rm.copy_is_open = lambda t, s: True
    check(f"{label}: a missing table in an OPEN copy is still reported", isinstance(answer(call)[1], Gone))
    RR.rm.copy_is_open = lambda t, s: False
    setattr(RR.rm, fn, raising(Other()))
    check(f"{label}: another database error is still reported", isinstance(answer(call)[1], Other))


# D. publish and delete of an automation
def br(*script):
    left = list(script)

    def f(path, method="GET", *a, **k):
        x = left.pop(0)
        if isinstance(x, str):
            raise HTTPException(502, x)
        return x
    f.left = left
    return f


BUSY, B500 = 'Baserow 400: {"error":"ERROR_MAX_JOB_COUNT_EXCEEDED"}', "Baserow 500: internal server error"
GONE = 'Baserow 404: {"error":"ERROR_AUTOMATION_WORKFLOW_DOES_NOT_EXIST"}'
got = answer(APR.publish, br(BUSY), 5)
check("publish while others run -> 409 with a sentence", got[0] == 409 and "still running" in got[1], got)
check("another publish error stays 502", answer(APR.publish, br("Baserow 400: x"), 5)[0] == 502)
waits = []
for label, script, want, tries in (
        ("a 500, then deleted", [B500, {}], 200, 1), ("a 500, then it is gone", [B500, GONE], 200, 1),
        ("500 every time", [B500] * 4, 502, 3), ("never there", [GONE], 502, 0),
        ("another error is not repeated", ["Baserow 400: x"], 502, 0)):
    waits.clear()
    f = br(*script)
    got = answer(APR.delete_workflow, f, 5, waits.append)
    check(f"delete: {label} -> {want} after {tries} wait(s)", got[0] == want and len(waits) == tries and not f.left, (got, waits))
src = {"type": "router", "edges": [{"label": "a"}, {"uid": "keep", "label": "b"}, {"uid": None}]}
out = APR.with_edge_uids(src)
check("an edge without uid gets one, others are untouched",
      len(out["edges"][0]["uid"]) == 36 and out["edges"][1:] == src["edges"][1:] and "uid" not in src["edges"][0], out)
check("a step without edges is a plain copy", APR.with_edge_uids({"a": 1}) == {"a": 1})
RA._arr.repair_service = lambda s, *a: s
RA._guard_service_table = RA._atg.refuse_machine_target = RA._afc.refuse_unknown_functions = lambda *a, **k: None
RA._aug.require_step_url = RA._asg.guard_step = RA._aim.fill_model = lambda *a, **k: None
RA._aig.pin_step = lambda *a, **k: 1
out = RA.checked_service({"app_id": 1}, "t", {}, 5, 6, {"type": "router", "edges": [{"label": "a"}]})
check("the save of a step uses it", bool(out["edges"][0].get("uid")), out)

print("FAILED: " + ", ".join(FAILS) if FAILS else "all passed")
sys.exit(1 if FAILS else 0)
