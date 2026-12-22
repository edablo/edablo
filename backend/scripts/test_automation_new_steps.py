#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_automation_new_steps.py -- T1057.

  A. start_workflow: only the company's own automations, never itself;
  B. csv_file_reader: only a File field of the company's own table -- no address,
     no text field, nothing built by a function;
  C. through the route: a refused step never reaches Baserow;
  D. Test run: a trigger waiting for an event is armed, an on-demand one starts at
     once, and an armed one is disarmed first (the engine's /test/ is a toggle);
  E. the delete warning knows the watched fields.

No database, no network.  Run: python3 backend/scripts/test_automation_new_steps.py
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402

from backend import automation_deps as deps  # noqa: E402
from backend import automation_step_guard as sg  # noqa: E402
from backend import automation_test_run as tr  # noqa: E402
from backend import router_automations as ra  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  {detail}"))
    if not cond:
        FAILS.append(name)


def code(fn, *a):
    try:
        fn(*a)
    except HTTPException as e:
        return e.status_code
    return None


OWN_WF = {10, 11}
FILE_FIELDS = {3: 100, 9: 900}          # field -> table; 900 is another company's


def assert_wf(wf_id, app_id):
    if wf_id not in OWN_WF:
        raise HTTPException(status_code=404, detail="Automation not found")
    return {"id": wf_id, "name": "WF"}


def in_tenant(table_id, tenant_id):
    if table_id != 100:
        raise HTTPException(status_code=404, detail="Table not found")


sg._file_field_table = FILE_FIELDS.get
sg.require_table_in_tenant = in_tenant


def g(service):
    return code(sg.guard_step, service, "t", 10, 500, assert_wf)


# A
check("own automation passes", g({"workflow_id": 11}) is None)
check("another company's automation is 404", g({"workflow_id": 77}) == 404)
check("itself is refused", g({"workflow_id": 10}) == 422)
check("not chosen yet passes", g({"workflow_id": None}) is None)
check("a non-number is 422", g({"workflow_id": "x"}) == 422)


# B
def f(formula):
    return g({"file": {"formula": formula, "mode": "simple", "version": "0.1"}})


check("file of a single row passes", f("get('previous_node.7.field_3.0')") is None)
check("file of a trigger row passes", f("get('previous_node.7.0.field_3.0')") is None)
check("not chosen yet passes", f("''") is None and f("") is None)
check("another company's field is 404", f("get('previous_node.7.field_9.0')") == 404)
for bad in ("'https://example.com/a.csv'", "'https://x/user_files/abc.csv'",
            "get('previous_node.7.field_4.0')", "get('previous_node.7')",
            "concat('https://x/', get('previous_node.7.field_3.0'))",
            "get('current_iteration.7.item.Link')",
            "get('previous_node.7.field_3.0') 'x'"):
    check("refused: " + bad, f(bad) == 422)
check("a bare string is refused too", g({"file": "'https://x/a.csv'"}) == 422)

# C
SENT = []


def br(path, method="GET", body=None, **k):
    SENT.append((method, path, body))
    return {"id": 20} if method != "GET" else [{"id": 20}]


ra._br_j = br
ra._require_workspace = lambda current: None
ra._resolve = lambda t: {"app_id": 500, "integration_id": 77, "workspace_id": 163}
ra._wf_bot_integration = lambda *a: 999
ra._assert_wf_in_tenant = assert_wf
ra._atg.refuse_machine_target = lambda *a: None
ra._atg.refuse_machine_workflow = lambda *a: None
ra.audit.log_change = lambda *a, **k: None
CUR = {"tenant_id": "t"}


def patch(service):
    SENT.clear()
    return code(ra.update_node, 10, 20, ra.UpdateNodeReq(service=service), CUR)


check("route refuses a foreign automation", patch({"type": "start_workflow", "workflow_id": 77}) == 404)
check("... and nothing was written", all(m == "GET" for m, _, _ in SENT), SENT)
check("route saves an own one", patch({"type": "start_workflow", "workflow_id": 11}) is None
      and any(m == "PATCH" for m, _, _ in SENT), SENT)


# D
def run(wf):
    SENT.clear()
    out = tr.start(br, 10, wf)
    return out["started"], [(m, p.rsplit("/10/", 1)[1], b) for m, p, b in SENT]


ARM, DISARM = ("PATCH", "", {"allow_test_run": True}), ("PATCH", "", {"allow_test_run": False})
check("event trigger is armed", run({"immediate_dispatch": False}) == (False, [ARM]))
check("older engine without the flag is armed", run({}) == (False, [ARM]))


def br_dict(path, method="GET", body=None, **k):
    br(path, method, body)
    return {"id": 10}


SENT.clear()
out = tr.start(br_dict, 10, {"immediate_dispatch": True})
check("on-demand trigger starts now", out == {"id": 10, "started": True}
      and [(m, p.rsplit("/10/", 1)[1]) for m, p, _ in SENT] == [("POST", "test/"), ("GET", "")], SENT)
SENT.clear()
tr.start(br_dict, 10, {"immediate_dispatch": True, "allow_test_run_until": "2026-12-21T10:00:00Z"})
check("an armed one is disarmed first", (SENT[0][0], SENT[0][2]) == ("PATCH", DISARM[2])
      and SENT[1][:2] == ("POST", "/api/automation/workflows/10/test/"), SENT)

# E
fields, tables = set(), set()
deps._collect_refs({"table_id": 5, "field_ids": [3, 4], "schema": {"field_id": 99}}, fields, tables)
check("watched fields count as used", fields == {3, 4} and tables == {5}, (fields, tables))
check("new triggers are triggers", deps._node_kind_label("manual") == "trigger"
      and deps._node_kind_label("local_baserow_fields_updated") == "trigger"
      and deps._node_kind_label("local_baserow_create_rows") == "action")

print("FAILED: " + ", ".join(FAILS) if FAILS else "ALL PASS")
sys.exit(1 if FAILS else 0)
