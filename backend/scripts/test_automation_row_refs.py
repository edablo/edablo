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

# ---- T2495: a select is an object, a multiple select / link a list of objects
MODELS = {9: "singleselectfield", 8: "multipleselectfield", 7: "linkrowfield", 6: "textfield", 5: "lookupfield"}
NAMES = {(70, "Status"): "singleselectfield", (70, "Tags"): "multipleselectfield", (70, "Name"): "textfield"}
SEEN = []


def models(ids, tables):
    SEEN.append((sorted(ids), sorted(tables)))
    return MODELS, NAMES


NODES = [{"id": 1, "service": {"table_id": 70}}, {"id": 2, "service": {"source": {"formula": "get('previous_node.1')"}}}]
G = "get('previous_node.1.0.field_%s')"
for name, before, after in [
    ("select compared", f"equal(concat({G % 9}, ''), 'Done')", "equal(concat(get('previous_node.1.0.field_9.value'), ''), 'Done')"),
    ("multiple select", f"contains(concat({G % 8}, ''), 'A')", "contains(concat(get('previous_node.1.0.field_8.*.value'), ''), 'A')"),
    ("link is empty", f"is_empty(concat({G % 7}, ''))", "is_empty(concat(get('previous_node.1.0.field_7.*.value'), ''))"),
    ("lookup", f"concat('a', {G % 5})", "concat('a', get('previous_node.1.0.field_5.*.value'))"),
    ("text field", f"equal(concat({G % 6}, ''), 'x')", None),
    ("one-row step", "equal(get('previous_node.4.field_9'), 'x')", "equal(get('previous_node.4.field_9.value'), 'x')"),
    ("written with =", f"{G % 9} = 'Done'", "get('previous_node.1.0.field_9.value') = 'Done'"),
    ("= the other way, inside and", f"and('Done' = {G % 9}, true)", "and('Done' = get('previous_node.1.0.field_9.value'), true)"),
    ("both sides", f"equal(concat({G % 9}, ''), concat({G % 9}, ''))",
     "equal(concat(get('previous_node.1.0.field_9.value'), ''), concat(get('previous_node.1.0.field_9.value'), ''))"),
    ("already right", "equal(concat(get('previous_node.1.0.field_9.value'), ''), 'Done')", None),
    ("already right, list", "concat(get('previous_node.1.0.field_8.*.value'), '')", None),
    ("whole object asked for", f"to_json({G % 9})", None),
    ("property of the object", f"concat(get_property({G % 9}, 'value'), '')", None),
    ("a workaround on the JSON", f"contains(concat({G % 9}, ''), '\"Done\"')", None),
    ("quoted text", "concat('get(''previous_node.1.0.field_9'')', '')", None),
    ("a loop source over a link", G % 7, None),
    ("loop item", "equal(concat(get('current_iteration.2.item.Status'), ''), 'Done')", "equal(concat(get('current_iteration.2.item.Status.value'), ''), 'Done')"),
    ("loop item, list", "contains(concat(get('current_iteration.2.item.Tags'), ''), 'A')", "contains(concat(get('current_iteration.2.item.Tags.*.value'), ''), 'A')"),
    ("loop item, text", "equal(concat(get('current_iteration.2.item.Name'), ''), 'x')", None),
    ("loop item of another loop", "equal(concat(get('current_iteration.3.item.Status'), ''), 'x')", None),
]:
    svc = {"edges": [{"condition": {"formula": before, "mode": "simple"}}]}
    got = rr.with_option_text(svc, lambda: NODES, models)
    check("T2495 " + name, got["edges"][0]["condition"]["formula"], after or before)
    check("T2495 " + name + " (twice)", rr.with_option_text(got, lambda: NODES, models), got)
mapped = {"field_mappings": [{"field_id": 1, "value": {"formula": G % n, "mode": "simple"}} for n in (9, 8, 7, 6)], "row_id": {"formula": G % 9, "mode": "raw"}}
check("T2495 written into a field", [m["value"]["formula"] for m in rr.with_option_text(mapped, list, models)["field_mappings"]],
      ["get('previous_node.1.0.field_9.value')", "get('previous_node.1.0.field_8.*.value')", G % 7, G % 6])
SEEN.clear()
check("T2495 no field read", rr.with_option_text({"row_id": {"formula": "get('previous_node.1.0.id')"}}, None, models)["row_id"]["formula"], "get('previous_node.1.0.id')")
check("T2495 then no question to the database", SEEN, [])

# AI: what the model is told
FIELDS = [{"fid": 9, "title": "Status", "uidt": "SingleSelect", "options": []}]
trig = rai._automation_formula_prompt("Orders", 5, FIELDS, "value")
check("prompt, trigger row", ("previous_node.5.0.field_9" in trig, "previous_node.5.0.id" in trig, "previous_node.5.field_9" in trig),
      (True, True, False))
check("prompt, a select is read by its name", "previous_node.5.0.field_9.value'" in trig, True)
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
