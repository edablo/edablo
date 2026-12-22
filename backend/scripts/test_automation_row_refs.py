#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_automation_row_refs.py -- T2489.

A value of the trigger row needs the row number (get('previous_node.5.0.field_9')).
Checks the repair on save, the AI prompts and the AI answers. The editor's half runs
over the same cases in frontend/scripts/test_condition_tree.cjs. No DB, no network.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
from backend import automation_row_refs as rr  # noqa: E402
from backend import router_ai as rai, router_automations as ra  # noqa: E402

fails = []


def check(name, got, want):
    if got != want:
        fails.append(f"{name}\n    got  {got!r}\n    want {want!r}")


with open(os.path.join(HERE, "automation_row_refs_cases.json"), encoding="utf-8") as fh:
    CASES = json.load(fh)
for name, before, after in CASES:
    check(name, rr.first_row_refs(before, 5), after)
    check(name + " (twice)", rr.first_row_refs(rr.first_row_refs(before, 5), 5), after)

OLD, NEW = "get('previous_node.5.field_9')", "get('previous_node.5.0.field_9')"
WF = {"graph": {"0": 5}}
ASKED = []


def nodes(kind):
    def load():
        ASKED.append(kind)
        return [{"id": 5, "type": kind}, {"id": 6, "type": "local_baserow_create_row"}]
    return load


svc = {"type": "local_baserow_upsert_row", "field_mappings": [{"field_id": 1, "value": {"formula": OLD, "mode": "simple"}}]}
for kind in ("local_baserow_rows_created", "local_baserow_rows_updated", "local_baserow_rows_deleted", "local_baserow_fields_updated"):
    out = rr.upgrade_service(svc, WF, nodes(kind))
    check(kind, out["field_mappings"][0]["value"]["formula"], NEW)
check("the request itself is not changed", svc["field_mappings"][0]["value"]["formula"], OLD)
for kind in ("http_trigger", "periodic", "manual"):
    check(kind + " stays", rr.upgrade_service(svc, WF, nodes(kind)), svc)
ASKED.clear()
fine = {"row_id": {"formula": "get('previous_node.6.field_9')", "mode": "simple"}}
check("a one-row step stays", rr.upgrade_service(fine, WF, nodes("local_baserow_rows_created")), fine)
check("nothing to repair -> no extra question to Baserow", ASKED, [])
check("no trigger yet", rr.upgrade_service(svc, {"graph": {}}, nodes("x")), svc)
router = {"edges": [{"condition": {"formula": f"equal(concat({OLD}, ''), 'x')", "mode": "simple"}}]}
check("router", rr.upgrade_service(router, WF, nodes("local_baserow_rows_updated"))["edges"][0]["condition"]["formula"],
      f"equal(concat({NEW}, ''), 'x')")
flt = {"filters": [{"value": OLD, "value_is_formula": False}, {"value": OLD, "value_is_formula": True}],
       "body": {"formula": OLD, "mode": "raw"}, "schema": {"formula": OLD}}
got = rr.upgrade_service(flt, WF, nodes("local_baserow_rows_updated"))
check("plain text and echoed schema stay", [got["filters"][0]["value"], got["filters"][1]["value"], got["body"]["formula"], got["schema"]["formula"]],
      [OLD, NEW, OLD, OLD])

# AI: what the model is told
FIELDS = [{"fid": 9, "title": "Status", "uidt": "SingleSelect", "options": []}]
trig = rai._automation_formula_prompt("Orders", 5, FIELDS, "value")
check("prompt, trigger row", ("previous_node.5.0.field_9" in trig, "previous_node.5.0.id" in trig, "previous_node.5.field_9" in trig),
      (True, True, False))
one = rai._automation_formula_prompt("Orders", 5, FIELDS, "value", is_list=False)
check("prompt, one-row step", ("previous_node.5.field_9" in one, "previous_node.5.0." in one), (True, False))
nl = ra._nl_stable_prompt("")
check("generator prompt has no short form", re.findall(r"previous_node\.\{\{trigger\}\}\.(?!0\.)", nl), [])

# AI: a model that drops the number anyway
T = "get('previous_node.{{trigger}}.%sid')"
cat = {7: {"name": "Orders", "fields": {}}}
raw = {"trigger": {"type": "local_baserow_rows_updated", "tableId": 7},
       "actions": [{"type": "local_baserow_delete_row", "tableId": 7, "rowId": {"text": T % "", "formula": True}}],
       "branches": [{"label": "b", "formula": f"{T % ''} = 1", "actions": []}]}
spec, _ = ra._nl_normalize(raw, cat)
check("generated row id", spec["actions"][0]["rowId"]["text"], T % "0.")
check("generated condition", spec["branches"][0]["formula"], f"{T % '0.'} = 1")

if fails:
    print("FAIL automation row references")
    for f in fails:
        print("  " + f)
    sys.exit(1)
print(f"PASS automation row references -- {len(CASES)} shared cases, triggers, router, AI prompts")
