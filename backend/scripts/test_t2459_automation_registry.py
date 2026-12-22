#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_t2459_automation_registry.py -- T2459 (R2-34).

A native Baserow automation writes as the workspace bot, past validate_write and
refuse_registry_row_change. On the management tenant a designer could therefore
point an "update row" step at `tenants` (or `Tenant usage`) and edit the customer
registry. Pinned here, with Baserow stubbed and the real platform_tables:

  A. a step that writes is refused on both tables, nothing reaches Baserow;
  B. the step's REAL type counts, not only the one the client declares, and a
     PATCH without table_id is judged on the table the step already has;
  C. reading steps and triggers on the registry, and writes elsewhere, pass;
  D. a workflow that already holds such a step cannot be published, test-run or
     switched back on -- pausing it still works;
  E. a client tenant with the same table id is untouched (no extra request).

Run: python3 backend/scripts/test_t2459_automation_registry.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402

from backend import automation_table_guard as atg  # noqa: E402
from backend import platform_tables as pt  # noqa: E402
from backend import router_automations as ra  # noqa: E402
from backend import tenant_manager as tm  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  {detail}"))
    if not cond:
        FAILS.append(name)


REG, HIST, OTHER = 935, 1283, 2000
tm.is_management_tenant = lambda t: t == "edablo"
pt._CACHE["edablo"] = (time.monotonic() + 3600, {"tenants": REG, "Tenant usage": HIST})
ra._require_workspace = lambda current: None
ra._resolve = lambda t: {"app_id": 500, "integration_id": 77, "workspace_id": 163}
ra._wf_bot_integration = lambda *a: 999
ra._assert_wf_in_tenant = lambda wf_id, app_id: {"id": wf_id, "name": "WF"}
ra.audit.log_change = lambda *a, **k: None

SENT, NODES = [], []


def br(path, method="GET", body=None, **k):
    SENT.append((method, path))
    if method == "GET" and path.endswith("/nodes/"):
        return [dict(n) for n in NODES]
    return {"id": 11}


ra._br_j = atg._br_j = br
atg.require_table_in_tenant = lambda tid, t: None


def node(ntype, stype, table=None, nid=11):
    return {"id": nid, "type": ntype, "service": {"type": stype, "table_id": table}}


def code(fn):
    SENT.clear()
    try:
        fn()
        return 200
    except HTTPException as e:
        return e.status_code


def writes():
    return [s for s in SENT if s[0] != "GET"]


def patch(service, tenant="edablo"):
    return code(lambda: ra.update_node(7, 11, ra.UpdateNodeReq(service=service),
                                       current={"tenant_id": tenant}))


# ── A ──
UPS, DEL = "local_baserow_upsert_row", "local_baserow_delete_row"
for ntype, stype in (("local_baserow_update_row", UPS), ("local_baserow_create_row", UPS),
                     ("local_baserow_delete_row", DEL),
                     ("local_baserow_create_rows", "local_baserow_create_rows"),
                     ("local_baserow_update_rows", "local_baserow_update_rows")):
    NODES[:] = [node(ntype, stype)]
    for tid in (REG, HIST, str(REG)):
        c = patch({"type": stype, "table_id": tid})
        check(f"A. {ntype} -> {tid!r} refused, nothing sent", c == 403 and not writes(), (c, SENT))

# ── B ──
NODES[:] = [node("local_baserow_update_row", UPS)]
c = patch({"type": "local_baserow_list_rows", "table_id": REG})
check("B. a writing step declared as a reading one is refused", c == 403 and not writes(), c)
NODES[:] = [node("local_baserow_update_row", UPS, REG)]
c = patch({"type": UPS, "row_id": "1"})
check("B. PATCH without table_id on a step already aimed at the registry", c == 403, c)
NODES[:] = [node("some_future_row_writer", "some_future_row_writer")]
c = patch({"type": "some_future_row_writer", "table_id": REG})
check("B. an unknown step type is treated as writing", c == 403, c)

# ── C ──
for t in ("local_baserow_list_rows", "local_baserow_get_row", "local_baserow_aggregate_rows",
          "local_baserow_rows_created", "local_baserow_rows_updated", "local_baserow_rows_deleted",
          "local_baserow_fields_updated"):
    NODES[:] = [node(t, t)]
    check(f"C. {t} on the registry passes", patch({"type": t, "table_id": REG}) == 200)
NODES[:] = [node("local_baserow_update_row", UPS)]
check("C. a write to another table passes", patch({"type": UPS, "table_id": OTHER}) == 200)
NODES[:] = [node("local_baserow_update_row", UPS, REG)]
check("C. a step aimed at the registry can be re-pointed away",
      patch({"type": UPS, "table_id": OTHER}) == 200)

# ── D ──
CUR = {"tenant_id": "edablo"}
U = ra.UpdateWorkflowReq
RUNS = (("publish", lambda: ra.publish_automation(7, current=CUR)),
        ("test run", lambda: ra.test_automation(7, current=CUR)),
        ("resume", lambda: ra.update_automation(7, U(state="live"), current=CUR)),
        ("allow_test_run", lambda: ra.update_automation(7, U(allow_test_run=True), current=CUR)))
NODES[:] = [node("local_baserow_rows_created", "local_baserow_rows_created", OTHER, 10),
            node("local_baserow_update_row", UPS, REG)]
for name, fn in RUNS:
    c = code(fn)
    check(f"D. {name} of a workflow holding such a step refused", c == 403 and not writes(), c)
check("D. pausing it still works",
      code(lambda: ra.update_automation(7, U(state="paused"), current=CUR)) == 200)
NODES[:] = [node("local_baserow_rows_created", "local_baserow_rows_created", REG, 10),
            node("local_baserow_update_row", UPS, OTHER)]
for name, fn in RUNS:
    check(f"D. {name} of an ordinary workflow passes", code(fn) == 200)

# ── E ──
NODES[:] = [node("local_baserow_update_row", UPS)]
check("E. the same table id on a client tenant passes",
      patch({"type": UPS, "table_id": REG}, "acme") == 200)
check("E. and publishing there asks Baserow nothing extra",
      code(lambda: ra.publish_automation(7, current={"tenant_id": "acme"})) == 200
      and not [s for s in SENT if s[0] == "GET"], SENT)

print(f"\n{'OK' if not FAILS else 'FAILED'}: {len(FAILS)} failure(s)")
sys.exit(1 if FAILS else 0)
