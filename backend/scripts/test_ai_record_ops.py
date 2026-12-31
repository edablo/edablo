#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_ai_record_ops.py -- T2577: the data assistant duplicates and deletes
# records. On fakes of the routes (no database, no model):
#   1. what is stored and what the card says; 2. rights; 3. a deletion stands alone;
#   4. nobody else may propose these kinds, a malformed one is a 422; 5. Apply looks again.
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402

from backend import ai_data_tools as dt  # noqa: E402
from backend import ai_data_write as dw  # noqa: E402
from backend import ai_proposals as ap  # noqa: E402
from backend import ai_record_ops as ro  # noqa: E402
from backend import proposal_package as pp  # noqa: E402
from backend import (baserow_rows_common, op_reach, permissions, proposal_describe, router_ai_builder as rb,  # noqa: E402
                     router_baserow, row_copy, table_reach, tenant_context, validate, widget_scope)
from backend.proposal import OpError, validate_proposal  # noqa: E402

FAILS = []


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or detail is None else "  -> %r" % (detail,)))
    if not cond:
        FAILS.append(name)


USER = {"tenant_id": "sandbox", "role": "role1", "session": {"login": "w@x"}}
FIELDS = [{"id": "field_1", "title": "Name", "uidt": "SingleLineText", "primary": True}]
ROWS, ON, GATE, EMPTY, ERR, REGISTRY, ASKED = {}, set(), set(), [], {}, set(), []


def reset():
    ROWS.clear()
    ROWS.update({i: {"id": i, "Name": "Saw %d" % i} for i in range(1, 40)})
    ON.clear()
    ON.update({"allowCopy", "allowDelete"})
    GATE.clear()
    GATE.update(ON)
    for x in (EMPTY, ERR, REGISTRY, ASKED):
        x.clear()


def record(table_id, row_id, pageId=None, widgetId=None, current=None):
    if int(row_id) not in ROWS or (widget_scope.is_ask(current) and int(row_id) == 39):
        raise HTTPException(404, "Row not found")
    return dict(ROWS[int(row_id)])


def table(current, t):
    if str(t) not in ("10", "Parts"):
        raise dt.ToolError("No such table '%s'" % t)
    return 10, "Parts"


def gate(current, pid, wid, ops, recordTableId=None, table_id=None, own_new=None):
    ASKED.append((pid, wid, tuple(ops), table_id))
    if pid == "__raw":
        if wid != "__raw" or current.get("role") != "owner":
            raise HTTPException(403, "no")
        return
    if not GATE & {o for o, _ in ops}:
        raise HTTPException(403, "no")


def registry(tid, tenant):
    if tid in REGISTRY:
        raise HTTPException(403, "Customers are removed in the workspace settings")


dt._table, dt._fields = table, lambda current, tid: FIELDS
dt.record_link = lambda current, tid, rid: "/r/%d/%d" % (tid, rid)
PAGES = [("parts", [{"id": "w1"}])]
dt.menu_pages_for_table = lambda current, tid: iter(list(PAGES))
permissions.edit_blocked_cols_for_request = lambda current, tid: set()
router_baserow.get_table_record = record
validate.validate_write = lambda *a, **k: {}
baserow_rows_common._require_widget_access = lambda *a: None
baserow_rows_common._require_widget_op = gate
op_reach.widget_offers = lambda current, w, tid, ops, host=None: bool(ON & {o for o, _ in ops})
table_reach.unrestricted = lambda current: current.get("role") == "owner"
tenant_context.require_table_for_row_delete = registry
row_copy.copy_check = lambda current, tid, rid, p, w: (list(EMPTY), dict(ERR))


def build(*changes, user=USER):
    try:
        return dw.build(user, {"changes": list(changes)}), ""
    except dt.ToolError as e:
        return (None, None), str(e)


def ch(action, id_=1, **k):
    return dict({"action": action, "table": "Parts", "id": id_}, **k)


def gone(*ids):
    return [ch("delete", i) for i in ids]


def core(ops, **k):
    """validate_proposal's answer: the proposal, or the refusal. Only OpError is a 422."""
    try:
        return validate_proposal(dict({"summary": "s", "ops": ops}, **k))
    except OpError as e:
        return str(e)


reset()
print("[1] what is stored, what the card says")
(ops, lines), why = build(ch("duplicate"))
check("duplicate: one op on the panel's own route, no payload", ops == [{
    "kind": "row.duplicate", "method": "POST", "endpoint": "/api/baserow/tables/{table_id}/rows/{row_id}/duplicate",
    "target": {"tableId": 10, "rowId": 1, "pageId": "parts", "widgetId": "w1"}}], why or ops)
check("duplicate: the card names the record", lines and lines[0]["record"] == "Saw 1" and lines[0]["action"] == "duplicate" and "empty" not in lines[0])
check("the gate asked is the route's own, for this table", ASKED[0] == ("parts", "w1", (("allowCopy", None),), 10), ASKED)
EMPTY.append("Status")
check("duplicate: the card names the fields that stay empty", build(ch("duplicate"))[0][1][0]["empty"] == ["Status"])
ERR["Name"] = {"code": "unique", "params": {}}
check("duplicate: a copy the table would refuse is not proposed", "field 'Name'" in build(ch("duplicate"))[1])
reset()
(ops, lines), why = build(*gone(1, 2))
check("delete: every record by name, on the op and on the card", ops and [o["target"]["record"] for o in ops] == ["Saw 1", "Saw 2"]
      and [ln["record"] for ln in lines] == ["Saw 1", "Saw 2"] and all(o["kind"] == "row.trash" for o in ops), why)
check("delete: the headline is the server's", ro.headline(lines) == "Delete 2 records from Parts" and ro.headline(lines[:1]) == "Delete 1 record from Parts")
got = core(ops, risk="low")
check("delete: risk high whatever was said", isinstance(got, dict) and got["risk"] == "high", got)
check("both kinds have a description", {"row.duplicate", "row.trash"} <= set(proposal_describe.DESCRIBERS))
SENT = []


async def fake_core(body, current, preview_url, data_only=False, row_labels=None):
    SENT.append((body, data_only))
    return {"id": "prp_t", "status": "proposed", "risk": "high", "summary": body["summary"]}

real, rb.propose_core = rb.propose_core, fake_core
res = dw.propose(USER, {"proposal": {"summary": "a small tidy-up", "changes": gone(1)}})
rb.propose_core = real
check("a deletion cannot be named something else by the model", SENT[0][0]["summary"] == "Delete 1 record from Parts" and SENT[0][1] is True, SENT)
check("the card gets the lines", res["kind"] == "data" and res["changes"][0]["action"] == "delete", res)

print("[2] rights")
for sw, act in (("allowCopy", "duplicate"), ("allowDelete", "delete")):
    reset()
    ON.discard(sw)
    check("%s: the switch is off in every widget: refused" % act, "you cannot %s records" % act in build(ch(act))[1])
    check("%s: CONTROL the owner is not held to the switch" % act, build(ch(act), user=dict(USER, role="owner"))[0][0])
    reset()
    PAGES.clear()
    got, why = build(ch(act), user=dict(USER, role="owner"))
    check("%s: the owner needs no page of the table, Raw Data names itself in both ids" % act,
          got[0] and (got[0][0]["target"]["pageId"], got[0][0]["target"]["widgetId"]) == ("__raw", "__raw"), why)
    check("%s: a role without a page: refused, Raw Data is not even asked" % act,
          not ASKED.clear() and "you cannot %s records" % act in build(ch(act))[1] and not ASKED, ASKED)
    PAGES.append(("parts", [{"id": "w1"}]))
    reset()
    GATE.discard(sw)
    check("%s: the route's gate says no: refused" % act, "you cannot %s records" % act in build(ch(act))[1])
    reset()
    one, two = build(ch(act, 39))[1], build(ch(act, 99))[1]
    check("%s: a record outside what you see reads like one that does not exist" % act, one and one.replace("39", "99") == two, (one, two))
GATE.discard("allowDelete")
got = build(ch("duplicate"))[0][1]
check("a copy this role may not delete: proposed, and the card says there is no Undo (T2578)", got and got[0].get("no_undo") is True, got)
reset()
check("CONTROL may delete: nothing said", "no_undo" not in build(ch("duplicate"))[0][1][0])
real_menu, dt.menu_pages_for_table = dt.menu_pages_for_table, lambda current, tid: iter([("p1", [{"id": "w1"}]), ("p2", [{"id": "w2"}])])
real_gate = baserow_rows_common._require_widget_op


def only_w2_deletes(current, pid, wid, ops, recordTableId=None, table_id=None, own_new=None):
    if ops == ro.DELETE_OPS and wid == "w1":
        raise HTTPException(403, "no")


baserow_rows_common._require_widget_op = only_w2_deletes
(ops, lines), _w = build(ch("duplicate"))
check("of two widgets the one where Undo works is taken", ops[0]["target"]["widgetId"] == "w2" and "no_undo" not in lines[0], ops)
(ops, lines), _w = build({"action": "create", "table": "Parts", "values": {"Name": "x"}})
check("the same for a new record", ops[0]["target"]["widgetId"] == "w2" and "no_undo" not in lines[0], ops)
dt.menu_pages_for_table = lambda current, tid: iter([("p1", [{"id": "w1"}])])
(ops, lines), _w = build({"action": "create", "table": "Parts", "values": {"Name": "x"}})
check("a new record this role may not delete: the card says so", ops[0]["target"]["widgetId"] == "w1" and lines[0].get("no_undo") is True, lines)
dt.menu_pages_for_table, baserow_rows_common._require_widget_op = real_menu, real_gate
REGISTRY.add(10)
check("a table whose records are not deleted by hand: refused", "workspace settings" in build(ch("delete"))[1])
reset()

print("[3] a deletion stands alone")
check("with another change: refused", "propose the deletion alone" in build(ch("delete"), ch("duplicate", 2))[1])
check("20 records: yes", len(build(*gone(*range(1, 21)))[0][0] or []) == 20)
check("21 records: refused", "more than 20" in build(*gone(*range(1, 22)))[1])
check("one record twice: refused", "named twice" in build(*gone(1, 1))[1])
check("values with a delete / a copy: refused", all("takes no values" in build(ch(a, values={"Name": "x"}))[1] for a in ro.ACTIONS))
T = {"tableId": 10, "rowId": 1, "pageId": "parts", "widgetId": "w1"}


def trash(rid=1, **t):
    return {"kind": "row.trash", "method": "DELETE", "endpoint": "/api/baserow/tables/{table_id}/rows/{row_id}",
            "target": dict(T, rowId=rid, record="Saw", **t)}


copy_op = {"kind": "row.duplicate", "method": "POST", "endpoint": "/api/baserow/tables/{table_id}/rows/{row_id}/duplicate", "target": dict(T)}
check("contract: with another op / 21 / twice (also '1' and 1) refused",
      all(isinstance(core(o), str) for o in ([trash(), copy_op], [trash(i) for i in range(1, 22)], [trash(1), trash("1")])))

print("[4] only the assistant, and nothing malformed gets through")
bad = [dict(trash(), payload={"a": 1}), dict(trash(), payload=[1])]
bad += [dict(trash(), target=t) for t in (None, [], "x", {}, {"tableId": 10}, {"tableId": 10, "rowId": [1], "record": "a"},
                                          {"tableId": {}, "rowId": 1, "record": "a"}, {"tableId": 10, "rowId": True, "record": "a"}, dict(T), dict(T, record=""),
                                          dict(T, record={"a": 1}), dict(T, record="a", extra=1), dict(T, record="a", pageId=[1]))]
bad += [dict(copy_op, target=dict(T, record="a")), dict(copy_op, target={"tableId": 10, "rowId": -1}), dict(copy_op, payload={"Name": "x"})]
out = [core([b]) for b in bad]
check("malformed: refused with a reason, never an exception", all(isinstance(o, str) for o in out), out)


def posted(ops):
    try:
        ro.checked(USER, core(ops))
        return None
    except HTTPException as e:
        return e.status_code, e.detail["reasons"][0]


for o in (trash(), copy_op):
    got = posted([o])
    check("%s in a POSTed proposal: 422" % o["kind"], got and got[0] == 422 and "only by the data assistant" in got[1], got)
import inspect  # noqa: E402
from backend import proposal_rest  # noqa: E402
with open(rb.__file__, encoding="utf-8") as f:
    src = f.read()
check("the routes call this module, not the file check alone", "ai_record_ops.checked" in src and "proposal_rest.refresh" in src
      and "ai_file_ops." not in src and "return ai_record_ops.refresh(current, proposal)" in inspect.getsource(proposal_rest))

print("[4b] a name is data, never a reference (T2578)")
for name in ("$table:x", "$row:x", "$field:x"):
    ROWS[1]["Name"] = name
    (ops, lines), why = build(ch("delete"))
    check("%s can be deleted" % name, ops and lines[0]["record"] == name and not pp.refs_in(ops[0]) and isinstance(core(ops), dict), why)
    up = {"kind": "row.update", "target": {"tableId": 10, "rowId": 1, "before": {"Name": name}, "files": [{"field": "F", "remove": [name]}]},
          "payload": {"F": [{"name": "a", "visible_name": name}]}}
    check("%s in old values and file names is no reference" % name, not pp.refs_in(up) and pp.resolve_ops([up], {}, None) == ([up], []))
check("CONTROL a reference in a payload still is one", pp.refs_in({"kind": "row.create", "target": {"tableId": "$table:x"}, "payload": {"A": "$row:y"}}) == ["$table:x", "$row:y"])
reset()

print("[5] Apply looks again")


def stopped(ops):
    try:
        ro.refresh(USER, {"ops": ops})
        return ""
    except ap.TransitionError as e:
        return str(e)


ops = build(*gone(1, 2))[0][0]
check("CONTROL nothing changed: goes on", stopped(ops) == "")
ROWS[2]["Name"] = "Drill"
why = stopped(ops)
check("a record renamed since: stops, says so", why.startswith("Not applied, nothing was changed") and "Saw 2 is called Drill now" in why, why)
del ROWS[2]
check("a record gone since: stops", "Saw 2 is no longer there" in stopped(ops))

print()
if FAILS:
    print("%d FAILED" % len(FAILS))
    sys.exit(1)
print("all passed")
