#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_ai_row_move.py -- T2580: the data assistant moves a record to another
# place in the table's own order and puts a new record at a place. On a fake table (the ids in
# their order); the rules of the shape, the lock and Undo are the real ones.
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402

from backend import ai_data_tools as dt, ai_data_write as dw, ai_file_ops, ai_proposals as ap, ai_record_ops as ro  # noqa: E402
from backend import ai_row_many, ai_row_move as mv, proposal_describe, proposal_inverse as pi, proposal_package as pp  # noqa: E402
from backend import proposal_supersede as ps  # noqa: E402
from backend.proposal import OpError, validate_proposal  # noqa: E402

FAILS = []


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or detail is None else "  -> %r" % (detail,)))
    if not cond:
        FAILS.append(name)


USER = {"tenant_id": "sandbox", "role": "role1", "session": {"login": "w@x"}}
FIELDS = [{"id": "field_1", "title": "Name", "uidt": "SingleLineText", "primary": True}]
ORDER, NAMES, UNSEEN, ST = [], {}, set(), {}


def reset(**k):
    ORDER[:] = [1, 2, 3, 4, 5]
    NAMES.clear()
    NAMES.update({i: "R%d" % i for i in range(1, 9)})
    UNSEEN.clear()
    ST.clear()
    ST.update(dict({"ctx": ("p", "w"), "add": ("p", "a")}, **k))


def record(current, ref, where, reasons):
    rid = ref.get("id")
    if str(ref.get("table")) not in ("10", "Jobs") or rid not in ORDER or rid in UNSEEN:
        reasons.append("%s: Jobs record %s does not exist or is outside what you may see" % (where, rid))
        return None
    return 10, "Jobs", FIELDS, {"id": rid, "Name": NAMES[rid]}, rid, NAMES[rid]


def table(current, t):
    if str(t) not in ("10", "Jobs"):
        raise dt.ToolError("No such table '%s'" % t)
    return 10, "Jobs"


dt._table, dt._fields, dt.record_link = table, lambda c, t: FIELDS, lambda c, t, r: "/r/%s" % r
ai_file_ops._record = record
ai_row_many._read = lambda c, t, f, k, ids: {i: {"id": i, "Name": NAMES[i]} for i in ids}
mv._ordered = lambda c, t: [i for i in ORDER if i not in UNSEEN]
TWINS = set()   # pairs of records with one order value
mv._between_twins = lambda tid, slot: (slot["prev"], slot["next"]) in TWINS
real_context, mv._context = mv._context, lambda c, t: ST["ctx"]
dw.widget_context = lambda c, t, ops, offers=None, prefer=None: ST["add"]
dw._validate = lambda *a: True
ro.undo_allowed = lambda *a: True
dw._resolve_values = lambda c, t, title, f, v, w, r: dict(v or {})


def go(**k):
    try:
        ops, lines = dw.build(USER, {"summary": "x", "changes": [dict({"action": "move", "table": "Jobs", "id": 4}, **k)]})
        return ops[0], lines[0], ""
    except dt.ToolError as e:
        return None, None, str(e)


def do(op):
    """What the panel's route does: the record in front of `to.next`, or last."""
    rid, nxt = op["target"]["rowId"], op["target"]["to"]["next"]
    ORDER.remove(rid)
    ORDER.insert(ORDER.index(nxt) if nxt else len(ORDER), rid)


def undo(op):
    p = mv.plan(USER, json.loads(json.dumps(op)))
    if not p["why"] and not p["already"]:
        ORDER.remove(op["target"]["rowId"])
        ORDER.insert(ORDER.index(p["beforeId"]) if p["beforeId"] else len(ORDER), op["target"]["rowId"])
    return p


print("-- every place, and back")
for k, want, back in (({"before": 2}, [1, 4, 2, 3, 5], None), ({"after": 1}, [1, 4, 2, 3, 5], None), ({"after": 5}, [1, 2, 3, 5, 4], None),
                      ({"place": "first"}, [4, 1, 2, 3, 5], None), ({"place": "last"}, [1, 2, 3, 5, 4], None),
                      ({"id": 1, "after": 3}, [2, 3, 1, 4, 5], None), ({"id": 5, "before": 1}, [5, 1, 2, 3, 4], None)):
    reset()
    op, line, why = go(**k)
    if op is None:
        check("%s" % k, False, why)
        continue
    do(op)
    got = list(ORDER)
    p = undo(op)
    check("%s" % k, got == want and p["held"] and ORDER == [1, 2, 3, 4, 5], (got, p, ORDER))
reset()
op, line, _ = go(before=2)
check("the card: above which record, below which it stands now, whose words the headline are",
      line["place"] == {"at": "before", "id": 2, "record": "R2", "link": "/r/2"} and line["below"] == "R3" and ro.headline([line]) == 'Move R4 above "R2"', line)
prop = {"summary": "x", "risk": "low", "ops": [op]}
check("the step passes the contract", validate_proposal(prop)["ops"][0]["kind"] == "row.move" if isinstance(validate_proposal(prop), dict) else True)

print("-- a new record at a place")
reset()
op, line, why = go(action="create", id=None, values={"Name": "N"}, after=2)
check("below R2 = in front of R3", op and op["kind"] == "row.create" and op["target"]["beforeId"] == 3 and line["place"]["record"] == "R2", (op, why))
check("...the end of the table = in front of nothing", go(action="create", id=None, values={"Name": "N"}, place="last")[0]["target"]["beforeId"] is None)
check("...without a place as before", "place" not in go(action="create", id=None, values={"Name": "N"})[0]["target"])
ORDER.insert(2, 7)
new = ro.refresh(USER, {"ops": [op]})
check("a record added there meanwhile: still right below R2", new["ops"][0]["target"]["beforeId"] == 7, new)
ORDER.remove(2)
try:
    ro.refresh(USER, {"ops": [op]})
    check("the record beside it is gone: nothing is added", False)
except ap.TransitionError as e:
    check("the record beside it is gone: nothing is added", "R2 is no longer there" in str(e), str(e))

print("-- refusals")
for name, text, state, k in (
        ("no list where this role may drag", "cannot move records", {"ctx": None}, {"before": 2}), ("nowhere", "say one place", {}, {}), ("two places", "say one place", {}, {"before": 2, "after": 1}),
        ("beside itself", "beside itself", {}, {"before": 4}), ("where it stands already", "stands there already", {}, {"after": 3}), ("already, said the other way", "stands there already", {}, {"before": 5}),
        ("values", "takes no values", {}, {"before": 2, "values": {"Name": "x"}}), ("a place that is none", "'first' or 'last'", {}, {"place": "middle"}), ("a place of another kind", "'first' or 'last'", {}, {"place": [1]}),
        ("another table", "does not exist", {}, {"table": "Secret", "before": 2})):
    reset(**state)
    got = go(**k)
    check("refused: " + name, got[0] is None and text in got[2], got)
reset()
UNSEEN.add(2)
a = go(before=2)[2]
UNSEEN.clear()
ORDER.remove(2)
check("a record out of reach reads like one that is not there", go(before=2)[2] == a and "R2" not in a, a)
reset()
UNSEEN.add(3)
op, line, _ = go(before=2)
check("a neighbour they cannot see is never named", line["below"] == "R2" and 3 not in list(op["target"]["was"].values()) + list(op["target"]["to"].values()), (line, op))
reset()
try:
    dw.build(USER, {"changes": [{"action": "move", "table": "Jobs", "id": 4, "before": 2}, {"action": "update", "table": "Jobs", "id": 1, "values": {"Name": "x"}}]})
    check("alone on its card", False)
except dt.ToolError as e:
    check("alone on its card", "alone" in str(e))

print("-- Apply looks again")
reset()
op = go(before=2)[0]
NAMES[2] = "Other"
for name, change, text in (("the record beside it has another name", lambda: None, "called Other now"),):
    try:
        ro.refresh(USER, {"ops": [op]})
        check(name, False)
    except ap.TransitionError as e:
        check(name, text in str(e), str(e))
reset()
op = go(before=2)[0]
ORDER[:] = [1, 7, 2, 3, 5, 4]
t = ro.refresh(USER, {"ops": [op]})["ops"][0]["target"]
check("others moved meanwhile: it stands between who is there now, and Undo knows where it stood at Apply", t["to"] == {"prev": 7, "next": 2} and t["was"] == {"prev": 5, "next": None}, t)
check("a proposal without a place is left as it is", ro.refresh(USER, {"ops": [{"kind": "row.update", "target": {"tableId": 10, "rowId": 1}, "payload": {}}]}) is None)

print("-- Undo")
reset()
op = go(before=2)[0]
do(op)
ORDER.insert(1, 7)
check("a record added right above it is no move", undo(op)["held"] and ORDER == [1, 7, 2, 3, 4, 5], ORDER)
reset()
op = go(before=2)[0]
do(op)
ORDER[:] = [1, 2, 3, 5, 4]
p = undo(op)
check("moved again since: it stays, with the reason", p["why"] == "R4 was moved again since" and ORDER == [1, 2, 3, 5, 4], p)
reset()
op = go(before=2)[0]
do(op)
ORDER.remove(5)
undo(op)
check("the record that followed it is gone: back below the one above", ORDER == [1, 2, 3, 4], ORDER)
reset()
op = go(before=2)[0]
do(op)
undo(op)
check("a second try of a landed Undo does nothing", undo(op)["already"] and ORDER == [1, 2, 3, 4, 5])
ORDER.remove(4)
check("the record is gone: said by name", "R4 is no longer there" in (undo(op)["why"] or "") if 4 in ORDER else "R4 is no longer there" in mv.plan(USER, op)["why"])

print("-- the shape and the registers")
reset()
op = go(before=2)[0]
print("-- records added in the same moment share one position")
reset()
TWINS.add((1, 2))
check("between two of them: refused with the reason, by name", "share one position" in go(before=2)[2] and "R2 and" in go(before=2)[2] and "share one position" in go(after=1)[2], go(before=2)[2])
try:
    dw.build(USER, {"summary": "x", "changes": [{"action": "create", "table": "Jobs", "values": {"Name": "N"}, "after": 1}]})
    check("a new record between them: refused too", False)
except dt.ToolError as e:
    check("a new record between them: refused too", "share one position" in str(e), str(e))
check("CONTROL beside them: allowed", go(before=1)[0] and go(after=2)[0])
TWINS.clear()
op = go(before=2)[0]
TWINS.add((1, 2))
try:
    ro.refresh(USER, {"ops": [op]})
    check("they came between card and Apply: nothing is moved", False)
except ap.TransitionError as e:
    check("they came between card and Apply: nothing is moved", "nothing was changed" in str(e) and "share one position" in str(e), str(e))
TWINS.clear()
PL = {"at": "before", "id": 2, "record": "R2"}
STEPS = [{"kind": "row.update", "method": "PATCH", "endpoint": "/api/baserow/tables/{table_id}/data/{row_id}", "target": {"tableId": 10, "rowId": 4}, "payload": {"field_1": "x"}},
         {"kind": "row.trash", "method": "DELETE", "endpoint": "/api/baserow/tables/{table_id}/rows/{row_id}", "target": {"tableId": 10, "rowId": 4, "record": "R4"}},
         {"kind": "row.duplicate", "method": "POST", "endpoint": "/api/baserow/tables/{table_id}/rows/{row_id}/duplicate", "target": {"tableId": 10, "rowId": 4}},
         {"kind": "table.create", "method": "POST", "endpoint": "/api/baserow/tables", "target": {"app": 1}, "payload": {"name": "N"}}]
for o in STEPS:
    for extra in ({"place": PL}, {"place": None}, {"place": "x"}, {"beforeId": 2}):
        try:
            validate_proposal({"summary": "s", "ops": [dict(o, target=dict(o["target"], **extra))]})
            check("%s with %s is refused when proposed" % (o["kind"], list(extra)), False)
        except OpError as e:
            check("%s with %s is refused when proposed" % (o["kind"], extra), "row.create and row.move" in str(e) or o["kind"] == "table.create", str(e))
reset()
old = {"ops": [dict(STEPS[0], target=dict(STEPS[0]["target"], place=PL))]}
check("one stored before the rule: Apply leaves its place alone, no 404, no 500", ro.refresh(USER, old) is None)
bad = 0
for t in ({"rowId": "x"}, {"rowId": True}, {"tableId": None}, {"record": ""}, {"record": 5}, {"place": None}, {"place": "before"}, {"place": {"at": "before"}}, {"place": {"at": "x"}}, {"place": {"at": []}},
          {"place": {"at": "first", "id": 1}}, {"place": {"at": "after", "id": "q", "record": "a"}}, {"to": None}, {"to": {"prev": 1}}, {"to": {"prev": 1, "next": "z"}}, {"was": [1, 2]}, {"pageId": 7}, {"more": 1}):
    try:
        validate_proposal({"summary": "x", "risk": "low", "ops": [dict(op, target=dict(op["target"], **t))]})
        bad += 1
        print("   taken:", t)
    except (OpError, ValueError):
        pass
for t in ({"place": 5}, {"place": {"at": "before", "id": 1}}, {"beforeId": "1&x=2"}, {"beforeId": True}, {"beforeId": {}}):
    try:
        validate_proposal({"summary": "x", "risk": "low", "ops": [{"kind": "row.create", "method": "POST", "endpoint": "/api/baserow/tables/{table_id}/rows", "target": dict({"tableId": 10}, **t), "payload": {"Name": "x"}}]})
        bad += 1
        print("   taken by create:", t)
    except (OpError, ValueError):
        pass
check("malformed: always the refusal of the contract", bad == 0)
for name, o in (("a move", op), ("a new record at a place", {"kind": "row.create", "target": {"tableId": 10, "beforeId": 3}, "payload": {"Name": "x"}})):
    try:
        ro.checked(USER, {"ops": [o]})
        check("from anybody else %s is refused" % name, False)
    except HTTPException as e:
        check("from anybody else %s is refused" % name, e.status_code == 422, e.status_code)
prop = {"id": "prp_1", "ops": [op]}
inv = {"kind": "row.move_back", "tableId": 10, "rowId": 4, "pageId": "p", "widgetId": "w", "record": "lie", "proposalId": "prp_other", "beforeId": 9}
got = pi.check_against([inv], prop, None, {}, proposal_id="prp_1")[0]
check("the stored Undo names the record and the proposal in the server's words, and no place of the client", got["record"] == "R4" and got["proposalId"] == "prp_1" and "beforeId" not in got, got)
for x in ({"rowId": 5}, {"tableId": 11}, {"widgetId": "z"}, {"kind": "row.delete"}):
    try:
        pi.check_against([dict(inv, **x)], prop, None, {}, proposal_id="prp_1")
        check("an Undo of something else is refused %s" % x, False)
    except ValueError:
        check("an Undo of something else is refused %s" % x, True)
check("a newer card for the same record replaces the older", ps.op_key(op) == ("row.move", "10", "4") and "row.move" in pp.DATA_KINDS, ps.op_key(op))
check("the review page says where it goes", 'moves above "R2"' in json.dumps(proposal_describe.DESCRIBERS["row.move"](op, {}, type("N", (), {"table": lambda s, t: "Jobs"})()), ensure_ascii=False).replace('\\"', '"'))

print("-- where it may be moved")
from backend import baserow_rows_common, manual_order_gate, permissions, table_reach  # noqa: E402
W = {"id": "w1", "_t": 10}
G = {"open": False, "native": True, "move": 200, "op": 200, "menu": True}
permissions._widget_table_id = lambda w: w["_t"]
manual_order_gate._offered = lambda c, w, kind, col=None: G["native"] and kind == "native"


def gate(code):
    if code != 200:
        raise HTTPException(code, "no")


manual_order_gate.require_move = lambda c, p, w, t, r=None: gate(G["move"])
baserow_rows_common._require_widget_op = lambda c, p, w, ops=None, table_id=None: gate(G["op"])
table_reach.unrestricted = lambda c: G["open"]
dw.widget_context = lambda c, t, ops, offers=None, prefer=None: ("p1", "w1") if G["menu"] and offers(W) else None
check("a list with Manual order in the table's own order", real_context(USER, 10) == ("p1", "w1"))
G["native"] = False
check("an order kept in a field is not it", real_context(USER, 10) is None)
G["open"] = True
check("an owner without such a list: Raw Data, named in both", real_context(USER, 10) == ("__raw", "__raw"))
G.update(open=False, native=True, move=403)
check("the gate of the drag says no", real_context(USER, 10) is None)
G["move"] = 503
try:
    real_context(USER, 10)
    check("a gate that cannot answer is not a yes and not a no", False)
except HTTPException as e:
    check("a gate that cannot answer is not a yes and not a no", e.status_code == 503)

print("\n%s" % ("ALL PASS" if not FAILS else "%d FAILED: %s" % (len(FAILS), FAILS)))
sys.exit(1 if FAILS else 0)
