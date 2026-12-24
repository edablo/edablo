#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_ai_row_many.py -- T2579: the data assistant writes the same values
# into up to 200 records. On fakes of the routes (no database, no model):
#   1. what is stored, what the card says; 2. rights and refusals; 3. alone, malformed = 422;
#   4. Apply looks again; 5. Undo: all, or the list of what is left and why; 6. holds().
import copy
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402

from backend import ai_data_tools as dt  # noqa: E402
from backend import ai_data_write as dw  # noqa: E402
from backend import ai_proposals as ap  # noqa: E402
from backend import ai_record_ops as ro  # noqa: E402
from backend import ai_row_many as rm  # noqa: E402
from backend import proposal_inverse as pi  # noqa: E402
from backend import proposal_row_many as pr  # noqa: E402
from backend import (baserow_rows_common, import_match, row_exact, permissions, proposal_describe, proposal_package as pp,  # noqa: E402
                     proposal_supersede as ps, router_baserow, table_reach, validate, widget_scope)
from backend.proposal import OpError, validate_proposal  # noqa: E402

FAILS = []


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or detail is None else "  -> %r" % (detail,)))
    if not cond:
        FAILS.append(name)


USER = {"tenant_id": "sandbox", "role": "role1", "session": {"login": "w@x"}}
FIELDS = [{"id": "field_1", "title": "Name", "uidt": "SingleLineText", "primary": True},
          {"id": "field_2", "title": "Status", "uidt": "SingleSelect"},
          {"id": "field_3", "title": "Price", "uidt": "Decimal"},
          {"id": "field_4", "title": "Sum", "uidt": "Formula"},
          {"id": "field_5", "title": "Code", "uidt": "SingleLineText"},
          {"id": "field_6", "title": "Owner", "uidt": "LinkToAnotherRecord"}]
OPEN, DONE = {"id": 7, "value": "Open"}, {"id": 8, "value": "Done"}
ROWS, GATE, BLOCKED, ERR, META, ASKED, HIDDEN_AT = {}, set(), set(), {}, {}, [], set()


def reset():
    ROWS.clear()
    ROWS.update({i: {"id": i, "Name": "Saw %d" % i, "Status": dict(OPEN), "Price": "1.50", "Code": "c%d" % i, "Owner": []}
                 for i in range(1, 260)})
    ROWS[2]["Status"], ROWS[3]["Status"] = dict(DONE), None
    for x in (BLOCKED, ERR, META, ASKED, HIDDEN_AT, GATE):
        x.clear()
    GATE.add("allowBulkEdit")


def shown(k, v):
    """A cell as the REAL route answers it: a select is its text, a decimal a float."""
    if k == "Status":
        return v["value"] if v else None
    return float(v) if k == "Price" and v is not None else v


def held(tid, ids, titles, current):
    return {i: {t: (ROWS[i][t] or {}).get("id") if t == "Status" else ROWS[i][t] for t in titles} for i in ids}


def data(table_id, limit, fields, filters, row_id, row_ids, pageId, widgetId, offset, count, sort, current):
    ASKED.append(widget_scope.is_ask(current))
    assert pageId is None and widgetId is None
    ids = [int(x) for x in row_ids.split(",")]
    names = {f["id"]: f["title"] for f in FIELDS}
    keep = {names[c] for c in fields.split(",")} | {"id"}
    return {"list": [{k: shown(k, v) for k, v in copy.deepcopy(ROWS[i]).items() if k in keep}
                     for i in ids if i in ROWS and not (widget_scope.is_ask(current) and i == 250)][:limit]}


def table(current, t):
    if str(t) not in ("10", "Parts"):
        raise dt.ToolError("No such table '%s'" % t)
    return 10, "Parts"


def gate(current, pid, wid, ops, recordTableId=None, table_id=None):
    if pid == "__raw" and current.get("role") == "owner":
        return
    if pid == "__raw" or not GATE & {o for o, _ in ops}:
        raise HTTPException(403, "no")


def hidden_write(current, pid, wid, tid, keys):
    if HIDDEN_AT & set(keys):
        raise HTTPException(403, "hidden")


dt._table, dt._fields = table, lambda current, tid: FIELDS
dt.record_link = lambda current, tid, rid: "/r/%d/%d" % (tid, rid)
dt.menu_pages_for_table = lambda current, tid: iter([("parts", [{"id": "w1"}])])
permissions.edit_blocked_cols_for_request = lambda current, tid: set(BLOCKED)
router_baserow.get_table_data = data
import_match.snapshot = held
row_exact._names = lambda fids: {f: {7: "Open", 8: "Done", 9: "Lost"} for f in fids}
validate.validate_write = lambda tid, payload, tenant, rid, **k: ERR.get(rid) or {}
validate._field_meta_fields = lambda tid, tenant=None: META
baserow_rows_common._require_widget_access = lambda *a: None
baserow_rows_common._require_widget_op = gate
baserow_rows_common._reject_hidden_write = hidden_write
table_reach.unrestricted = lambda current: current.get("role") == "owner"
from backend import op_reach  # noqa: E402
op_reach.widget_offers = lambda current, w, tid, ops, host=None: bool(GATE & {o for o, _ in ops})


def many(ids, values=None, **k):
    return dict({"action": "update_many", "table": "Parts", "ids": list(ids), "values": values or {"Status": "Done"}}, **k)


def build(*changes, user=USER):
    try:
        return dw.build(user, {"changes": list(changes)}), ""
    except dt.ToolError as e:
        return (None, None), str(e)


def core(ops, **k):
    """validate_proposal's answer: the proposal, or the refusal. Only OpError is a 422."""
    try:
        return validate_proposal(dict({"summary": "s", "ops": ops}, **k))
    except OpError as e:
        return str(e)


reset()
print("[1] what is stored, what the card says")
(ops, lines), why = build(many([1, 2, 3, 3]))
t = ops[0]["target"] if ops else {}
check("one op on the bulk route, one set of values", ops and len(ops) == 1 and ops[0]["kind"] == "row.update_many" and ops[0]["payload"] == {"Status": "Done"}
      and ops[0]["endpoint"].endswith("/rows/bulk-patch") and (t["pageId"], t["widgetId"]) == ("parts", "w1"), why or ops)
check("a record that holds the value already is left out and counted", [r["id"] for r in t["rows"]] == [1, 3] and lines[0]["same"] == 1 and lines[0]["count"] == 2, lines)
check("the earlier values are the server's, in the shape a write takes", [r["before"] for r in t["rows"]] == [{"Status": 7}, {"Status": None}], t)
check("the card: the names, what they hold now, what they will hold", [r["name"] for r in lines[0]["records"]] == ["Saw 1", "Saw 3"]
      and lines[0]["fields"] == [{"field": "Status", "will": "Done", "was": [{"value": "Open", "count": 1}, {"value": "", "count": 1}], "was_more": 0}], lines)
check("the headline is the server's", ro.headline(lines) == "Change 2 records of Parts", ro.headline(lines))
check("the contract takes it", isinstance(core(ops), dict), core(ops))
check("read with the assistant's boundary, in one request", ASKED == [True], ASKED)
(ops, lines), why = build(many(range(1, 201)))
check("200 records: yes, eight names on the card", ops and len(ops[0]["target"]["rows"]) == 199 and len(lines[0]["records"]) == 8, why)
text = proposal_describe.DESCRIBERS["row.update_many"](ops[0], {}, type("N", (), {"table": lambda s, x: "Parts", "field_name": lambda s, a, b: b})())
check("the review page: how many, and every name", "199 records" in text["text"] and len(text["details"]) == 199, text["text"])

print("[2] rights and refusals")
check("201 records: refused, says what to do", "201 records is more than 200" in build(many(range(1, 202)))[1])
one, two = build(many([1, 250]))[1], build(many([1, 999]))[1]
check("a record outside what you see reads like one that does not exist", one and one.replace("250", "999") == two, (one, two))
check("a computed field: refused", "computed" in build(many([1], {"Sum": 3}))[1])
BLOCKED.add("field_2")
check("a field this role may only read: refused", "read-only for your role" in build(many([1]))[1])
reset()
GATE.clear()
check("no widget with Bulk edit: refused, and what works instead", "Bulk edit" in build(many([1, 3]))[1] and "'update'" in build(many([1, 3]))[1])
got = build(many([1, 3]), user=dict(USER, role="owner"))
check("CONTROL the owner without one: the Raw Data context", got[0][0] and got[0][0][0]["target"]["pageId"] == "__raw", got)
check("and it names its widget too: without one the client sends no context and the route answers 403",
      got[0][0][0]["target"]["widgetId"] == "__raw", got)
reset()
HIDDEN_AT.add("Status")
check("the field is not shown in that widget: refused", "is not shown to you" in build(many([1]))[1])
reset()
META["field_5"] = {"unique": True}
check("a field that must be unique: one value in many is refused", "must be different in every record" in build(many([1, 3], {"Code": "x"}))[1])
check("CONTROL in one record, or emptied: fine", build(many([1], {"Code": "x"}))[0][0] and build(many([1, 3], {"Code": ""}))[0][0])
reset()
ERR[3] = {"Status": {"code": "transition", "params": {}}}
check("a rule refuses one record: nothing is stored, the record is named", "transition (Saw 3)" in build(many([1, 3]))[1], build(many([1, 3]))[1])
reset()
check("all hold it already: refused", "nothing to change" in build(many([2]))[1])
check("ids that are no list of numbers: a reason, never an exception",
      all("ids must be" in build(dict(many([1]), ids=x))[1] for x in (None, [], "1", ["a"], [True], [{}], 5, [1.5])))
check("no values: refused", "values must name" in build(dict(many([1]), values=[]))[1] and "values must name" in build(dict(many([1]), values=None))[1])

print("[3] alone, only the assistant, and nothing malformed gets through")
check("with another change: refused", "propose it alone" in build(many([1]), {"action": "duplicate", "table": "Parts", "id": 1})[1])
OP = build(many([1, 3]))[0][0][0]
check("contract: two steps refused", isinstance(core([OP, OP]), str))


def bad(**k):
    o = copy.deepcopy(OP)
    o["target"].update(k.pop("t", {}))
    o.update(k)
    return o


R = OP["target"]["rows"][0]
wrong = [bad(payload=p) for p in (None, {}, [], {"id": 1}, {"Order": 1}, {" ": 1}, "x")]
wrong += [bad(t=x) for x in ({"rows": None}, {"rows": []}, {"rows": {}}, {"rows": [1]}, {"rows": [R, R]}, {"rows": [R, dict(R, id="1")]}, {"rows": [dict(R, id=True)]},
                             {"rows": [dict(R, id=[1])]}, {"rows": [dict(R, record="")]}, {"rows": [dict(R, record={})]}, {"rows": [dict(R, before={})]},
                             {"rows": [dict(R, before=None)]}, {"rows": [dict(R, extra=1)]}, {"rows": [{"id": 1}]}, {"tableId": None}, {"tableId": [1]},
                             {"pageId": [1]}, {"widgetId": {}}, {"extra": 1}, {"rows": [dict(R, id=i) for i in range(1, 202)]})]
wrong += [bad(target=None), bad(target=[]), bad(method="PATCH")]
out = [core([w]) for w in wrong]
check("malformed: refused with a reason, never an exception", all(isinstance(o, str) for o in out), out)
try:
    ro.checked(USER, core([OP]))
    got = None
except HTTPException as e:
    got = (e.status_code, e.detail["reasons"][0])
check("in a POSTed proposal: 422", got and got[0] == 422 and "only by the data assistant" in got[1], got)
odd = bad(t={"rows": [dict(R, record="$row:x", before={"Status": "$table:y"})]})
check("a name or an old value that looks like a reference is data", not pp.refs_in(odd))
key = ps.op_key(OP)
check("a newer card for the same records and field replaces the open one", key and key == ps.op_key(bad(payload={"Status": "Open"}))
      and key != ps.op_key(bad(t={"rows": [R]})) and key != ps.op_key(bad(payload={"Price": 1})))

print("[4] Apply looks again")


def refresh():
    try:
        ro.refresh(USER, {"ops": [copy.deepcopy(OP)]})
        return ""
    except ap.TransitionError as e:
        return str(e)


reset()
check("CONTROL as it was: goes through", refresh() == "", refresh())
ROWS[3]["Price"] = "9"
check("CONTROL another field changed: goes through", refresh() == "")
ROWS[3]["Status"] = dict(DONE)
check("the value to be overwritten changed: refused, the record and the value are named", "Status is \"Done\" now: Saw 3" in refresh() and "nothing was changed" in refresh(), refresh())
reset()
del ROWS[1]
ROWS[3]["Name"] = "Drill"
got = refresh()
check("gone and renamed: both named", "no longer there for you: Saw 1" in got and "called Drill now: Saw 3" in got, got)
reset()

print("[5] Undo")


def apply_it():
    for r in OP["target"]["rows"]:
        ROWS[r["id"]]["Status"] = dict(DONE)


apply_it()
p = rm.plan(USER, OP)
check("all as the step left them: all go back, with their own values", p["back"] == [{"Status": 7, "id": 1}, {"Status": None, "id": 3}] and not p["left"] and p["held"] == 2, p)
check("read without the widget boundary (the change may have moved it off the page)", ASKED[-1] is False)
ROWS[1]["Status"] = {"id": 9, "value": "Lost"}
del ROWS[3]
p = rm.plan(USER, OP)
check("edited and gone: left, each with why", not p["back"] and [(x["record"], x["why"]) for x in p["left"]] == [("Saw 1", 'changed since: Status is "Lost" now'), ("Saw 3", "no longer there for you")]
      or [x["record"] for x in p["left"]] == ["Saw 3", "Saw 1"], p)
reset()
apply_it()
ROWS[1]["Status"] = dict(OPEN)
p = rm.plan(USER, OP)
check("one put back already: counted, not written again", p["already"] == 1 and [b["id"] for b in p["back"]] == [3] and not p["left"], p)
apply_it()
ERR[3] = {"Status": {"code": "required", "params": {}}}
p = rm.plan(USER, OP)
check("a rule refuses the old value: that one is left with the reason, the other goes back", [b["id"] for b in p["back"]] == [1] and p["left"][0]["record"] == "Saw 3" and "required" in p["left"][0]["why"], p)
reset()
apply_it()
real, dt._table = dt._table, lambda c, t: (_ for _ in ()).throw(dt.ToolError("no"))
p = rm.plan(USER, OP)
check("the table is no longer yours: nothing goes back, every record named", not p["back"] and len(p["left"]) == 2, p)
dt._table = real
prop = {"id": "prp_1", "ops": [OP]}
sent = [{"kind": "row.patch_many", "tableId": 10, "pageId": "parts", "widgetId": "w1", "rows": [{"id": 99, "restore": {"Code": "x"}}], "applied": {}, "proposalId": "prp_2"}]
got = pi.check_against(sent, prop, None, {}, proposal_id="prp_1")
check("a client's own records and values in the Undo are thrown away", [r["id"] for r in got[0]["rows"]] == [1, 3] and got[0]["applied"] == {"Status": "Done"}
      and got[0]["proposalId"] == "prp_1", got)
for k, v in (("tableId", 11), ("widgetId", "w9")):
    try:
        pi.check_against([dict(sent[0], **{k: v})], prop, None, {}, proposal_id="prp_1")
        got = None
    except ValueError as e:
        got = str(e)
    check("an Undo with another %s is refused" % k, got, got)
d = {"kind": "row.patch_many", "rows": "client's"}
pr.fill_inverse(d, OP, "prp_1")
check("the stored Undo carries the server's records and values", d["rows"] == [{"id": 1, "record": "Saw 1", "restore": {"Status": 7}}, {"id": 3, "record": "Saw 3", "restore": {"Status": None}}]
      and d["applied"] == {"Status": "Done"} and d["proposalId"] == "prp_1", d)
check("a stored inverse for another widget is refused", pr.inverse_reason(dict(sent[0], widgetId="w9"), OP) and not pr.inverse_reason(sent[0], OP))

reset()
ROWS[1]["Price"], ROWS[3]["Price"] = 3.0, 2.5
(ops, lines), why = build(many([1, 3], {"Price": 5}))
rows = ops[0]["target"]["rows"]
check("a whole number read as 3.0 goes back as 3 (a field without decimals refuses 3.0) and reads as 3", [repr(r["before"]["Price"]) for r in rows] == ["3", "2.5"]
      and [w["value"] for w in lines[0]["fields"][0]["was"]] == ["3", "2.5"], (rows, lines))
ROWS[1]["Price"] = ROWS[3]["Price"] = 5.0
check("and Undo takes both", [repr(b["Price"]) for b in rm.plan(USER, ops[0])["back"]] == ["3", "2.5"], rm.plan(USER, ops[0]))

print("[6] does a record hold what was sent?")
yes = [("Done", DONE), (8, DONE), (None, ""), ("", None), ([], None), (12.5, "12.50"), ("12.5", 12.5), (True, True), (1, True), (False, None is not None),
       ([3, 4], [{"id": 4, "value": "b"}, {"id": 3, "value": "a"}]), (["a"], [{"id": 3, "value": "a"}]), ([{"id": 5}], [{"id": 5, "name": "x"}]),
       ("2026-12-24T10:00:00Z", "2026-12-24T10:00:00+00:00"), ("2026-12-24", "2026-12-24")]
no = [("Done", OPEN), ("x", None), (None, "x"), (0, None), ([3], [{"id": 3}, {"id": 4}]), ([3, 3], [{"id": 3}, {"id": 4}]), ("2026-12-24", "2026-12-25"), (True, False)]
check("the same", all(pr.holds(a, b) for a, b in yes), [(a, b) for a, b in yes if not pr.holds(a, b)])
check("not the same", not any(pr.holds(a, b) for a, b in no), [(a, b) for a, b in no if pr.holds(a, b)])
check("text is compared to the letter", pr.holds("007", "7") and not pr.holds("007", "7", text=True))
check("a duration", rm._same("Duration", "1:30", 5400) and rm._same("Duration", "1:30", 90) and not rm._same("Duration", "1:30", 91))

json.dumps(lines)
print("\nFAILED %d: %s" % (len(FAILS), FAILS) if FAILS else "\nALL PASS")
sys.exit(1 if FAILS else 0)
