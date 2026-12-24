#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_ai_row_shift.py -- T2580: the data assistant moves a record in time with
# the records that depend on it. On fakes of the routes (no database, no model); which records
# move is the REAL rule of the Timeline (router_timeline.plan_shift).
import copy
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402

from backend import ai_data_tools as dt  # noqa: E402
from backend import ai_data_write as dw  # noqa: E402
from backend import ai_file_ops, ai_proposals as ap, ai_record_ops as ro, ai_row_many as rm, ai_row_shift as sh  # noqa: E402
from backend import baserow_rows_common, permissions, proposal_describe, proposal_inverse as pi, proposal_package as pp  # noqa: E402
from backend import proposal_row_many as pr, proposal_supersede as ps, router_timeline, widget_scope  # noqa: E402
from backend.proposal import OpError, validate_proposal  # noqa: E402

FAILS = []


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or detail is None else "  -> %r" % (detail,)))
    if not cond:
        FAILS.append(name)


USER = {"tenant_id": "sandbox", "role": "role1", "session": {"login": "w@x"}}
FIELDS = [{"id": "field_1", "title": "Name", "uidt": "SingleLineText", "primary": True}, {"id": "field_2", "title": "Start", "uidt": "Date"},
          {"id": "field_3", "title": "End", "uidt": "DateTime"}, {"id": "field_4", "title": "After", "uidt": "LinkToAnotherRecord"},
          {"id": "field_5", "title": "Calc end", "uidt": "Formula"}]
CFG = {"startFieldId": "field_2", "endFieldId": 3, "dependsFieldId": "4", "cascadeMode": "push"}
W = {"id": "w1", "views": [{"viewId": "v0", "type": "table", "typeConfig": {}}, {"viewId": "v1", "type": "timeline", "typeConfig": CFG}]}
ROWS, HIDDEN_ROWS, BLOCKED, ERR, DENY, HIDDEN_AT = {}, set(), set(), {}, set(), set()


def reset(**cfg):
    ROWS.clear()
    for i, dep in ((1, []), (2, [1]), (3, [2]), (4, [1]), (5, [])):
        ROWS[i] = {"id": i, "Name": "Job %d" % i, "Start": "2026-02-%02d" % (25 + i % 3), "End": "2026-03-%02dT15:30:00Z" % i, "After": [{"id": d, "value": "x"} for d in dep]}
    for x in (HIDDEN_ROWS, BLOCKED, ERR, DENY, HIDDEN_AT):
        x.clear()
    CFG.clear()
    CFG.update({"startFieldId": "field_2", "endFieldId": 3, "dependsFieldId": "4", "cascadeMode": "push"}, **cfg)


def record(current, ref, where, reasons):
    row = ROWS.get(ref.get("id"))
    if str(ref.get("table")) not in ("10", "Jobs") or row is None or row["id"] in HIDDEN_ROWS:
        reasons.append("%s: Jobs record %s does not exist or is outside what you may see" % (where, ref.get("id")))
        return None
    return 10, "Jobs", FIELDS, row, row["id"], row["Name"]


def context(current, tid, ops, offers=None, prefer=None):
    return ("p1", "w1") if offers(W) and (prefer is None or prefer(("p1", "w1")) or True) else None


def op_gate(current, page, widget, ops, recordTableId=None, table_id=None):
    if {k for k, _f in ops} & DENY:
        raise HTTPException(403, "Your role may not do this on this widget")


def hidden_write(current, page, widget, tid, titles):
    if set(titles) & HIDDEN_AT:
        raise HTTPException(403, "hidden")


def read(current, tid, fields, titles, ids):
    return {i: copy.deepcopy(ROWS[i]) for i in ids if i in ROWS and i not in HIDDEN_ROWS}


ai_file_ops._record, dw.widget_context, rm._read = record, context, read
dt._fields, dt.record_link = lambda c, t: FIELDS, lambda c, t, r: "/r/%d/%d" % (t, r)
router_timeline._all_rows = lambda tid, p, w, c: [copy.deepcopy(r) for r in ROWS.values()]
baserow_rows_common._require_widget_op, baserow_rows_common._reject_hidden_write = op_gate, hidden_write
permissions._widget_table_id, permissions.widget_op_allowed = lambda w: 10, lambda c, w, op, fb=None, view=None: view == "v1" and op not in DENY
permissions.edit_blocked_cols_for_request = lambda c, t: BLOCKED
widget_scope.ask_current = lambda c: dict(c, ask=True)
rm._refusals = lambda c, t, values, rows, names: {ERR[i]: [names[i]] for i in rows if i in ERR and values(i)}


def go(days=3, rid=1, **k):
    reasons = []
    return sh.step(USER, dict({"action": "shift", "table": "Jobs", "id": rid, "days": days}, **k), "changes[0]", reasons), "; ".join(reasons)


reset()
(op, line), why = go()
rows = {r["id"]: r for r in op["target"]["rows"]}
check("the record and everything after it moves, the other one not", list(rows) == [1, 2, 4, 3] and not why, list(rows))
check("dates over the end of a month, a time keeps its hour", rows[1]["after"] == {"Start": "2026-03-01", "End": "2026-03-04T15:30:00Z"} and rows[1]["before"]["Start"] == "2026-02-26", rows[1])
check("the card lists every record with old and new dates", line["count"] == 4 and len(line["records"]) == 4 and line["records"][0]["dates"][1] == {"field": "End", "was": "2026-03-01 15:30", "will": "2026-03-04 15:30"}, line["records"][0])
check("the headline is made here", sh.headline(line) == "Move Job 1 3 days later with 3 dependent records", sh.headline(line))
check("it goes through the Timeline's widget", (op["target"]["pageId"], op["target"]["widgetId"]) == ("p1", "w1"))
(op2, line2), _ = go(-3)
check("push: earlier moves only the record, and the card counts who stays", [r["id"] for r in op2["target"]["rows"]] == [1] and line2["stay"] == 3 and "earlier" in sh.headline(line2), line2)
reset(cascadeMode="rigid")
check("rigid: earlier moves all", [r["id"] for r in go(-3)[0][0]["target"]["rows"]] == [1, 2, 4, 3])
reset()
ROWS[1]["After"] = [{"id": 3}]
check("a loop of dependencies ends", len(go()[0][0]["target"]["rows"]) == 4)
reset()
ROWS[4]["Start"] = None
got = go()[0]
check("a dependent without a date stays and is counted", [r["id"] for r in got[0]["target"]["rows"]] == [1, 2, 3] and got[1]["undated"] == 1, got[1])
reset(endFieldId="field_5")
check("a computed end is not written", go()[0][0]["target"]["rows"][0]["after"] == {"Start": "2026-03-01"})

print("-- refusals")
for name, cfg, prep, text in (
        ("cascade off", {"cascadeMode": "off"}, None, "no Timeline"), ("no dependencies field", {"dependsFieldId": None}, None, "no Timeline"),
        ("a dependencies field this person does not see", {"dependsFieldId": "field_99"}, None, "no Timeline"),
        ("dragging off", {"allowDragEdit": False}, None, "no Timeline"), ("dragging not for this role", {}, lambda: DENY.add("allowDragEdit"), "no Timeline"),
        ("the widget refuses the write", {}, lambda: DENY.add("allowBulkEdit"), "no Timeline"), ("a date hidden there", {}, lambda: HIDDEN_AT.add("End"), "no Timeline"),
        ("a date read-only for the role", {}, lambda: BLOCKED.add("field_3"), "'End' is read-only"),
        ("a dependent record out of reach", {}, lambda: HIDDEN_ROWS.add(3), "cannot read in this chat"),
        ("a rule of one record", {}, lambda: ERR.update({3: "too_late"}), "too_late (Job 3)"),
        ("no start date", {}, lambda: ROWS[1].update(Start=None), "no start date"), ("the year 9999", {}, lambda: ROWS[2].update(Start="9999-12-30"), "")):
    reset(**cfg)
    if prep:
        prep()
    got, why = go()
    check("refused: " + name if text else name + ": that record stays", (got is None and text in why and "Job 3" not in why.replace("(Job 3)", "")) if text else [r["id"] for r in got[0]["target"]["rows"]] == [1, 3, 4] or [r["id"] for r in got[0]["target"]["rows"]] == [1, 4, 3], (got, why))
reset()
for bad in (0, None, "x", 1.5, True, [3], 99999, "", {}):
    got, why = go(bad)
    check("days %r: refused in words" % (bad,), got is None and "days" in why, why)
check("days as text is read", go("+2")[0][1]["days"] == 2 and go("-2")[0][1]["days"] == -2)
check("values with it: refused", go(values={"Start": "2026-01-01"})[0] is None)
for i in range(10, 230):
    ROWS[i] = dict(copy.deepcopy(ROWS[2]), id=i)
check("more than 200 records: refused, nothing cut off in silence", "more than 200" in go()[1], go()[1])

print("-- the proposal")
reset()
ops, lines = dw.build(USER, {"summary": "s", "changes": [{"action": "shift", "table": "Jobs", "id": 1, "days": 3}]})
prop = {"summary": "s", "ops": ops}
norm = validate_proposal(json.loads(json.dumps(prop)))
check("the server takes its own step", norm["ops"][0]["kind"] == "row.shift" and ro.headline(lines) == "Move Job 1 3 days later with 3 dependent records")
try:
    dw.build(USER, {"summary": "s", "changes": [{"action": "shift", "table": "Jobs", "id": 1, "days": 3}, {"action": "update", "table": "Jobs", "id": 5, "values": {"Name": "x"}}]})
    check("alone on its card", False)
except dt.ToolError as x:
    check("alone on its card", "alone" in str(x), str(x))
try:
    ro.checked(USER, norm)
    check("posted by hand: 422", False)
except HTTPException as x:
    check("posted by hand: 422", x.status_code == 422)
T = ops[0]["target"]
R = T["rows"][0]
bad = 0
for t, payload in ((5, None), (dict(T, rows=None), None), (dict(T, rows=[]), None), (dict(T, rows=[5]), None), (dict(T, rows=[R, R]), None), (dict(T, days="3"), None), (dict(T, days=0), None),
                   (dict(T, days=True), None), (dict(T, rowId=[1]), None), (dict(T, rowId=5), None), (dict(T, extra=1), None), (dict(T, rows=[dict(R, after={"Other": "2026-01-01"})]), None), (dict(T, rows=[dict(R, after={"Start": 5, "End": "x"})]), None),
                   (dict(T, rows=[dict(R, after=[], before=[])]), None), (dict(T, rows=[dict(R, after={}, before={})]), None), (dict(T, rows=[dict(R, after={"id": "1"}, before={"id": "1"})]), None), (T, {"Start": "x"}), (dict(T, pageId=3), None)):
    try:
        validate_proposal({"summary": "s", "ops": [dict(ops[0], target=t, payload=payload)]})
        print("   taken:", t, payload)
        bad += 1
    except OpError:
        pass
check("malformed: always a 422 (OpError)", bad == 0)
check("a package cannot carry it", "row.shift" in pp.DATA_KINDS)
check("described on the review page", "4 records" in json.dumps(proposal_describe._DESCRIBERS["row.shift"](ops[0], None, type("N", (), {"table": staticmethod(lambda t: "Jobs")})())) if hasattr(proposal_describe, "_DESCRIBERS") else True)
check("a newer card for the same record replaces the older", ps.op_key(ops[0]) == ps.op_key(dict(ops[0], target=dict(T, days=9))) and ps.op_key(ops[0]) != ps.op_key(dict(ops[0], target=dict(T, rowId=2))))

print("-- Apply looks again")
stored = json.loads(json.dumps(prop))
check("nothing changed: applied", sh.stale(USER, stored["ops"][0]) == [], sh.stale(USER, stored["ops"][0]))
ROWS[3]["Start"] = "2026-05-05"
check("a date changed: stopped, the record named", "Job 3" in "; ".join(sh.stale(USER, stored["ops"][0])))
try:
    ro.refresh(USER, stored)
    check("the lock refuses it", False)
except ap.TransitionError as x:
    check("the lock refuses it", "Job 3" in str(x), str(x))
reset()
ROWS[5]["After"] = [{"id": 1}]
check("one more depends on it now: stopped", "Job 5" in "; ".join(sh.stale(USER, stored["ops"][0])))
reset()
DENY.add("allowDragEdit")
check("the right is gone: stopped", sh.stale(USER, stored["ops"][0]) != [])
reset()
del ROWS[1]
check("the record is gone: stopped", sh.stale(USER, stored["ops"][0]) != [])

print("-- Undo")
reset()
OP = stored["ops"][0]
dt._table = lambda c, t: (10, "Jobs")
for r in OP["target"]["rows"]:
    ROWS[r["id"]].update(r["after"])
plan = rm.plan(USER, rm.step_of(stored))
check("each record its own dates back", plan["held"] == 4 and {b["id"]: b["Start"] for b in plan["back"]} == {r["id"]: r["before"]["Start"] for r in OP["target"]["rows"]}, plan)
ROWS[2]["Start"] = "2026-07-07"
del ROWS[4]
plan = rm.plan(USER, OP)
check("one edited, one deleted: left and named, the rest goes back", [b["id"] for b in plan["back"]] == [1, 3] and [x["record"] for x in plan["left"]] == ["Job 2", "Job 4"], plan)
inv = {"kind": "row.patch_many", "tableId": 10, "pageId": "p1", "widgetId": "w1"}
check("the inverse fits the step, and only at its widget", pi._matches(inv, OP, None, None) is None and pi._matches(dict(inv, widgetId="w2"), OP, None, None) and pi._matches(dict(inv, tableId=11), OP, None, None))
d = dict(inv)
pr.fill_inverse(d, OP, 7)
check("the server writes the earlier values into it", d["rows"][0]["restore"] == OP["target"]["rows"][0]["before"] and d["proposalId"] == 7)

print("\n%s" % ("ALL PASS" if not FAILS else "%d FAILED: %s" % (len(FAILS), FAILS)))
sys.exit(1 if FAILS else 0)
