#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_ai_fill_step.py -- T2580: the data assistant runs the AI fill of a table
# and puts the result on an ordinary change card. The rules (what may be filled, from what) are
# the REAL guard (ai_fill_guard); the model run and the routes are fakes.
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402

from backend import ai_common, ai_data_tools as dt, ai_data_write as dw, ai_file_ops, ai_fill_guard as guard  # noqa: E402
from backend import baserow_rows_common, link_targets, permissions, row_access, row_exact, router_ai_fill as eng, validate  # noqa: E402
from backend.proposal import validate_proposal  # noqa: E402

FAILS = []


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or detail is None else "  -> %r" % (detail,)))
    if not cond:
        FAILS.append(name)


USER = {"tenant_id": "sandbox", "role": "role1", "session": {"login": "w@x"}}
FIELDS = [{"id": "field_%d" % i, "title": t, "uidt": u, "primary": i == 1} for i, t, u in (
    (1, "Name", "SingleLineText"), (2, "Number", "SingleLineText"), (3, "Kind", "SingleSelect"), (4, "File", "Attachment"),
    (5, "Sum", "Decimal"), (6, "Client", "LinkToAnotherRecord"), (7, "Notes", "LongText"))]
ROW = {"id": 9, "Name": "Invoice", "Number": "", "Kind": "Cost", "File": [{"name": "a.pdf"}], "Sum": None, "Client": [], "Notes": ""}
FILE = {"kind": "attachment", "field_id": "field_4"}
META, WIDGETS, HIDDEN, RO, RUNS, ACCESS, RESULT, VERR = {}, [], set(), set(), [], [], {}, {}
AX = {"sourceKind": "attachment", "sourceFieldId": "field_4", "model": "haiku",
      "mapping": [{"fieldId": "field_5", "label": "gross total SECRET-LABEL"}, {"fieldId": "field_6", "label": "the client"}, {"fieldId": "field_7", "label": ""}]}


def reset():
    for x in (META, HIDDEN, RO, RESULT, VERR):
        x.clear()
    del WIDGETS[:], RUNS[:], ACCESS[:]
    META.update({"field_2": {"ai_fill": {"enabled": True, "source": FILE, "prompt": "the number"}},
                 "field_3": {"ai_fill": {"enabled": True, "source": FILE, "prompt": "kind"}}, "field_7": {"ai_fill": {"enabled": False, "source": FILE}}})
    WIDGETS.append(("p1", [{"id": "w1", "shared": {"tableId": 10}, "views": [{"viewId": "v", "type": "table", "typeConfig": {"aiExtract": AX}}]}]))
    RESULT.update({"field_2": ("FV/1", "FV/1"), "field_3": (31, "Sale"), "field_5": ("12.50", "12.50"), "field_6": ([4], "Acme")})


def run(req, current):
    RUNS.append(req)
    if isinstance(RESULT.get("raise"), Exception):
        raise RESULT["raise"]
    got = {k: RESULT[k] for k in req.fieldIds if k in RESULT}
    return {"values": {k: v for k, (v, _l) in got.items()}, "labels": {k: x for k, (_v, x) in got.items()}, "errors": {}, "nulls": []}


def record(current, ref, where, reasons):
    if ref.get("id") != 9:
        reasons.append("%s: record %s does not exist or is outside what you may see" % (where, ref.get("id")))
        return None
    return 10, "Invoices", FIELDS, dict(ROW), 9, "Invoice"


eng.run_fill, ai_file_ops._record = run, record
dt._table, dt._fields = lambda c, t: (10, "Invoices"), lambda c, t: FIELDS
dt.record_link, dt.menu_pages_for_table = lambda c, t, r: "/r", lambda c, t: iter(WIDGETS)
dw._read_row = lambda *a: dict(ROW)
permissions._field_meta_fields = lambda t, ten: META
permissions.blocked_cols_for_request = row_access.blocked_cols_for_request = lambda c, t: set(HIDDEN)
permissions.edit_blocked_cols_for_request = lambda c, t: set(RO)
permissions.effective_role, permissions.can_design = lambda c: c["role"], lambda c: False
permissions.resolve_op_context = lambda c, p, w, record_table_id=None: ("widget", WIDGETS[0][1][0])
baserow_rows_common._require_widget_access = lambda c, p, w: ACCESS.append((p, w))
row_access.require_row_access = lambda c, t, rows: ACCESS.append(("row", rows))
ai_common._fetch_schema = lambda t: ("Invoices", FIELDS)
row_exact.exact = lambda c, t, fields, rows: None
validate.validate_write = lambda tid, payload, *a, **k: {x: {"code": VERR[x]} for x in payload if x in VERR}
link_targets.LinkCheck.errors = lambda *a, **k: {}   # T2673: its own test is test_link_check.py
guard.rate_limit = lambda c: ACCESS.append("rate")


def go(who=USER, **k):
    try:
        return dw.build(who, {"summary": "s", "changes": [dict({"action": "ai_fill", "table": "Invoices", "id": 9}, **k)]}), ""
    except dt.ToolError as e:
        return None, str(e)


reset()
(ops, lines), _ = go()
check("an ordinary update with the values of the fill", len(ops) == 1 and ops[0]["kind"] == "row.update"
      and ops[0]["payload"] == {"Number": "FV/1", "Kind": 31, "Sum": "12.50", "Client": [4]}, ops)
check("the server takes it", validate_proposal(json.loads(json.dumps({"summary": "s", "ops": ops})))["ops"][0]["target"]["rowId"] == 9)
card = {f["field"]: (f["was"], f["will"]) for f in lines[0]["fields"]}
check("the card shows names, not ids, and says where they come from", card["Kind"] == ("Cost", "Sale") and card["Client"][1] == "Acme" and lines[0]["ai_filled"] is True, lines)
check("one run per source setup", len(RUNS) == 2 and RUNS[0].source is None and sorted(RUNS[0].fieldIds) == ["field_2", "field_3"], RUNS)
check("the extract runs with the widget's own setup", RUNS[1].source.field_id == "field_4" and RUNS[1].model == "haiku" and set(RUNS[1].instructions) == {"field_5", "field_6"} and ("p1", "w1") in ACCESS)
check("the row gate and the rate limit were asked for each run", ACCESS.count(("row", [9])) == 2 and ACCESS.count("rate") == 2, ACCESS)
check("no instruction of the setup leaves the server", "SECRET-LABEL" not in json.dumps([ops, lines]))
reset()
go(who=dict(USER, role="owner"), fields=["Sum"])
check("an owner: only what was asked, still from the setup", len(RUNS) == 1 and RUNS[0].fieldIds == ["field_5"] and "SECRET-LABEL" in RUNS[0].instructions["field_5"], RUNS)
reset()
del RESULT["field_3"]
RESULT["field_2"] = ("", "")
got, _ = go(fields=["Number", "Kind", "Sum"])
check("no value and the same value: not written, the first is named", got[0][0]["payload"] == {"Sum": "12.50"} and got[1][0]["no_value"] == ["Kind"], got)

print("-- refusals")


def refused(name, text, prep=None, runs=0, hide=(), **k):
    reset()
    if prep:
        prep()
    got, why = go(**k)
    check("refused: " + name, got is None and text in why and len(RUNS) == runs and not any(h in why for h in hide), (got, why, len(RUNS)))


refused("a field without a setup", "not set up for field 'Notes'", fields=["Notes"])
refused("a field that does not exist", "not set up for field 'Nope'", fields=["Nope"])
refused("a malformed list", "not set up", fields=[{"a": 1}])
refused("read-only for the role", "may not use it", lambda: RO.add("field_5"), fields=["Sum"])
refused("hidden: as if not there", "not set up for field 'Sum'", lambda: HIDDEN.add("field_5"), fields=["Sum"])
refused("read from a file field this person may not see", "no field of this table", lambda: HIDDEN.add("field_4"), hide=("File",))
refused("nothing set up: the tool that reads a file is called by its real name", "read it with edablo_file and use", lambda: (META.clear(), WIDGETS.clear()))
refused("values with it", "takes no values", values={"Sum": 1})
refused("a record out of reach", "outside what you may see", id=5)
refused("the panel's own refusal is passed on", "attachment field is empty", lambda: RESULT.update({"raise": HTTPException(422, "AI fill: attachment field is empty on this row")}), runs=1)
refused("a failure of the model is not quoted", "AI fill failed", lambda: RESULT.update({"raise": HTTPException(502, "raw SECRET text")}), runs=1, hide=("SECRET",))
refused("the budget", "limit", lambda: RESULT.update({"raise": HTTPException(429, "Daily limit reached")}), runs=1)
refused("nothing found", "found nothing to change", RESULT.clear, runs=2)
refused("a rule of the table", "too_long", lambda: VERR.update({"Sum": "too_long"}), runs=1, fields=["Sum"])


def many():
    META.update({"field_%d" % i: {"ai_fill": {"enabled": True, "source": {"kind": k, "field_id": f}}} for i, k, f in ((1, "fields", ""), (7, "attachment", "field_44"))})


refused("too many sources: names them, runs nothing", "name fewer", many)
reset()
try:
    dw.build(USER, {"summary": "s", "changes": [{"action": "ai_fill", "table": "Invoices", "id": 9}] * 4})
    check("at most 3 records", False)
except dt.ToolError as e:
    check("at most 3 records", "at most 3" in str(e) and not RUNS, str(e))

print("\n%s" % ("ALL PASS" if not FAILS else "%d FAILED: %s" % (len(FAILS), FAILS)))
sys.exit(1 if FAILS else 0)
