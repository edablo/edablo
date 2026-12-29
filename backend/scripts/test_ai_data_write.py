#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2135 (AI Builder H3, "Ask" mode): the data assistant PROPOSES record changes, with
no model and no database.

backend/ai_data_write.py turns the model's {action, table, id, values} into the
Proposal contract's row.update / row.create ops, asking the panel's own gates first.
This test replaces the routes and gates with fakes that RECORD what they were asked,
and pins:
  1. refusals BEFORE anything is stored, every reason named: delete, structure,
     a hidden field, a computed field, a file field, a field read-only for the role
     (editRoles), a row outside the boundary (404), a validate_write error, a create
     with no widget that lets the role add, the builder's `ops` shape, too many changes;
  2. an update stores row.update with target.before read AS THE USER (the card's "was"
     and the undo's restore), the payload keyed by field TITLE, the card lines;
  3. a create carries the page/widget the role may add through (the POST /rows gate);
  4. propose_core is called with data_only=True and source=assistant, origin feature
     data; its 422 reasons come back to the model as a ToolError;
  5. router_ai_builder: data_only refuses a structure op; a non-designer may read and
     move ONLY their own data-only assistant proposal; a token never;
  6. proposal_inverse: the row.delete inverse must name the create's page/widget.
Negative controls are marked NEG.
"""
import asyncio
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

from fastapi import HTTPException  # noqa: E402

from backend import ai_file_ops  # noqa: E402
from backend import ai_data_tools as dt  # noqa: E402
from backend import import_match, row_exact  # noqa: E402
from backend import ai_data_write as dw  # noqa: E402
from backend import baserow_rows_common, permissions, router_ai_builder as rb, router_baserow, validate  # noqa: E402
from backend import proposal_inverse  # noqa: E402
from backend import table_reach, tenant_context, widget_scope  # noqa: E402

FAILS = []


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (("  => " + str(extra)) if (extra and not cond) else ""))
    if not cond:
        FAILS.append(name)


def refusal(fn, *a, **kw):
    try:
        fn(*a, **kw)
        return None
    except dt.ToolError as e:
        return str(e)


USER = {"tenant_id": "sandbox", "role": "technik", "session": {"login": "tech@x"}}
FIELDS = {10: [{"id": "field_1", "title": "Numer", "uidt": "SingleLineText", "primary": True},
               {"id": "field_2", "title": "Status", "uidt": "SingleSelect"},
               {"id": "field_3", "title": "Uwagi", "uidt": "LongText"},
               {"id": "field_4", "title": "Suma", "uidt": "FormulaNumber"},
               {"id": "field_5", "title": "Pliki", "uidt": "Attachment"},
               {"id": "field_6", "title": "Cena", "uidt": "Number"}]}
ROWS = {(10, 7): {"id": 7, "Numer": "Z. 1379", "Status": "Nowe",
                  "Uwagi": "", "Cena": 100},
        (10, 8): {"id": 8, "Numer": "Z. TAJNE", "Status": "Nowe",
                  "Uwagi": "poufne-uwagi-8", "Cena": 999}}
EDIT_BLOCKED = {10: {"field_6"}}
VERR = {}
READS, VALIDATED, PROPOSED, GATES = [], [], [], []
WIDGETS = {10: [("orders", [{"id": "w_ro"}, {"id": "w_add"}])]}
ADD_OK = {("orders", "w_add")}

dt._table = lambda current, t: ((10, "Zamowienia") if str(t) in ("10", "Zamowienia")
                                else (_ for _ in ()).throw(dt.ToolError("No such table '%s'" % t)))
dt._fields = lambda current, tid: FIELDS[tid]
dt.record_link = lambda current, tid, rid: "/orders/r/%d/%d/lay" % (tid, rid)
dt.menu_pages_for_table = lambda current, tid: iter(WIDGETS.get(tid, []))
permissions.edit_blocked_cols_for_request = lambda current, tid: EDIT_BLOCKED.get(tid, set())


# T2147 (S-2): rows that EXIST and pass every gate except the widget boundary -- no
# widget of the role's menu shows them. The fake answers the way get_table_record does:
# with the Ask marker on `current` the boundary applies (404), without it the row comes
# back. So a read that forgets the marker is told apart from one that carries it.
OUTSIDE_WIDGETS = {(10, 8)}


def fake_record(table_id, row_id, pageId=None, widgetId=None, current=None):
    READS.append((table_id, row_id, pageId, widgetId, current))
    row = ROWS.get((int(table_id), int(row_id)))
    if row is None:
        raise HTTPException(404, "Row not found")
    if widget_scope.is_ask(current) and (int(table_id), int(row_id)) in OUTSIDE_WIDGETS:
        raise HTTPException(404, "Row not found")
    return dict(row)


router_baserow.get_table_record = fake_record
# T2579: the record route gives a select as its text (the real shape); its option id is read apart.
import_match.snapshot = lambda tid, ids, titles, current: {i: {t: {"Status": 1}[t] for t in titles} for i in ids}
row_exact._names = lambda fids: {f: {1: "Nowe"} for f in fids}


def fake_validate(tid, payload, tenant_id=None, row_id=None, roles=None, is_automation=False, current=None):
    VALIDATED.append((tid, dict(payload), tenant_id, row_id))
    return {k: v for k, v in VERR.items() if k in payload}


validate.validate_write = fake_validate


def fake_access(current, pid, wid):
    GATES.append(("access", pid, wid))


def fake_op(current, pid, wid, ops, recordTableId=None, table_id=None, own_new=None):
    assert table_id, 'T2444: the assistant must say which table it writes'
    GATES.append(("op", pid, wid, tuple(ops)))
    if (pid, wid) not in ADD_OK:
        raise HTTPException(403, "Your role may not do this on this widget")


baserow_rows_common._require_widget_access = fake_access
baserow_rows_common._require_widget_op = fake_op


LABELS = []


async def fake_core(body, current, preview_url, data_only=False, row_labels=None):
    PROPOSED.append((body, current, data_only))
    LABELS.append(row_labels)   # T2248: record names travel with the proposal
    return {"id": "prp_t", "status": "proposed", "risk": "low", "summary": body["summary"]}


_real_core = rb.propose_core
rb.propose_core = fake_core


def upd(values, id_=7, table="Zamowienia"):
    return {"proposal": {"summary": "s", "changes": [{"action": "update", "table": table, "id": id_,
                                                       "values": values}]}}


# ════════════════════════════════════════════════════════════════
print("[1] refusals before anything is stored")
for label, args, want in (
    ("delete with another change", {"proposal": {"changes": [{"action": "delete", "table": "Zamowienia", "id": 7}, {"action": "create", "table": "Zamowienia"}]}}, "propose the deletion alone"),
    ("structure", {"proposal": {"changes": [{"action": "add_field", "table": "Zamowienia"}]}}, "Designer mode"),
    ("hidden field", upd({"Stawka": 5}), "hidden for your role"),
    ("computed field", upd({"Suma": 5}), "computed"),
    ("file field", upd({"Pliki": []}), " / ".join("'%s'" % a for a in ai_file_ops.ACTIONS)),
    ("read-only for the role (editRoles)", upd({"Cena": 5}), "read-only for your role"),
    ("row outside the boundary", upd({"Uwagi": "x"}, id_=99), "outside what you may see"),
    ("unknown table", upd({"Uwagi": "x"}, table="Tajne"), "No such table"),
    ("no values", upd({}), "at least one field"),
    ("builder ops with a delete", {"proposal": {"ops": [{"kind": "table.delete"}]}}, "not deleted here"),
    ("builder ops with structure", {"proposal": {"ops": [{"kind": "field.create"}]}}, "Designer mode"),
    ("builder ops shape", {"proposal": {"ops": [{"kind": "row.update"}]}}, "proposal.changes"),
    ("too many changes", {"proposal": {"changes": [{"action": "update"}] * (dw.MAX_CHANGES + 1)}}, "more than"),
):
    PROPOSED.clear()
    msg = refusal(dw.propose, USER, args)
    check("refused: %s" % label, msg is not None and want in msg, msg)
    check("  ...and nothing stored", not PROPOSED)

VERR.update({"Status": {"code": "invalid_option", "params": {"value": "Zle"}}})
msg = refusal(dw.propose, USER, upd({"Status": "Zle"}))
check("refused: validate_write error, named with field and code",
      msg and "field 'Status': invalid_option (value=Zle)" in msg, msg)
VERR.clear()
msg = refusal(dw.propose, USER, {"proposal": {"changes": [
    {"action": "update", "table": "Zamowienia", "id": 7, "values": {"Suma": 1}},
    {"action": "add_field", "table": "Zamowienia", "id": 7}]}})
check("EVERY reason is listed, not only the first", msg and "changes[0]" in msg and "changes[1]" in msg, msg)

# ════════════════════════════════════════════════════════════════
print("[2] an update")
READS.clear()
PROPOSED.clear()
VALIDATED.clear()
r = dw.propose(USER, dict(upd({"status": "Wyslane", "Uwagi": "dostarczone"}), user_request="zmien status"))
body, cur, data_only = PROPOSED[0]
op = body["ops"][0]
check("row.update, PATCH on the allowlisted route",
      op["kind"] == "row.update" and op["method"] == "PATCH"
      and op["endpoint"] == "/api/baserow/tables/{table_id}/data/{row_id}")
check("payload keyed by the field TITLE (case-insensitive name resolved)",
      op["payload"] == {"Status": "Wyslane", "Uwagi": "dostarczone"}, op["payload"])
check("target.before read now, as the user, for exactly the written fields, in WRITE shape (option id)",
      op["target"] == {"tableId": 10, "rowId": 7, "before": {"Status": 1, "Uwagi": ""}}
      and READS[0][2] is None, op["target"])
check("S-2: the 'was' read carries the Ask marker (widget boundary), on a COPY of current",
      widget_scope.is_ask(READS[0][4]) and READS[0][4] is not USER
      and not widget_scope.is_ask(USER)
      and {k: v for k, v in READS[0][4].items() if k != widget_scope.ASK_KEY} == USER,
      READS[0][4])

# S-2, fail-closed: a row outside every widget of the role's menu. It exists, the role
# gates pass, only the widget boundary says no -- the proposal is refused and the
# model never sees the row's current values.
PROPOSED.clear()
READS.clear()
msg = refusal(dw.propose, USER, upd({"Uwagi": "x"}, id_=8))
check("S-2: a row no widget shows -> refused as 'outside what you may see'",
      msg is not None and "outside what you may see" in msg, msg)
check("S-2:   ...nothing stored, and the row's content is not in the refusal",
      not PROPOSED and "poufne-uwagi-8" not in (msg or "") and "Z. TAJNE" not in (msg or ""), msg)
check("S-2: CONTROL -- the same row read WITHOUT the marker comes back (the fake tells them apart)",
      fake_record("10", 8, current=USER)["Uwagi"] == "poufne-uwagi-8")
PROPOSED.clear()
check("write_shape: select dict -> id, links/multi -> id list, people -> [{id}], text as is",
      dw.write_shape("SingleSelect", {"id": 3, "value": "x"}) == 3
      and dw.write_shape("LinkToAnotherRecord", [{"id": 4, "value": "A"}, 5]) == [4, 5]
      and dw.write_shape("MultiSelect", None) == []
      and dw.write_shape("MultipleCollaborators", [{"id": 2, "name": "n"}]) == [{"id": 2}]
      and dw.write_shape("LongText", "t") == "t" and dw.write_shape("SingleSelect", None) is None)
check("validate_write asked with the row id (unique excludes the row)",
      VALIDATED and VALIDATED[0][0] == 10 and VALIDATED[0][3] == 7 and VALIDATED[0][2] == "sandbox")
check("card line: record name from the primary field, link, was -> will be",
      r["changes"][0]["record"] == "Z. 1379" and r["changes"][0]["link"] == "/orders/r/10/7/lay"
      and r["changes"][0]["fields"][0] == {"field": "Status", "was": "Nowe", "will": "Wyslane"}, r["changes"])
check("propose_core: data_only, source assistant, origin feature data with a prompt HASH",
      data_only is True and body["source"] == "assistant" and body["origin"]["feature"] == "data"
      and len(body["origin"]["promptHash"]) == 64 and "zmien" not in str(body["origin"]))
check("the result says kind=data and that nothing changed yet",
      r["kind"] == "data" and r["proposal_id"] == "prp_t" and "Nothing was changed" in r["next"])

# ════════════════════════════════════════════════════════════════
print("[3] a create")
PROPOSED.clear()
GATES.clear()
r = dw.propose(USER, {"proposal": {"summary": "nowy", "changes": [
    {"action": "create", "table": "Zamowienia", "values": {"Numer": "Z. 2000"}}]}})
op = PROPOSED[0][0]["ops"][0]
check("row.create carries the page/widget the role may ADD through",
      op["kind"] == "row.create" and op["target"] == {"tableId": 10, "pageId": "orders", "widgetId": "w_add"},
      op["target"])
check("the add gate was the POST /rows route's own (allowAddRow/allowCreateRecord)",
      ("op", "orders", "w_ro", tuple(dw._ADD_OPS)) in GATES)
check("validate_write asked as a create (no row id)", VALIDATED[-1][3] is None)
ADD_OK.clear()
PROPOSED.clear()
msg = refusal(dw.propose, USER, {"proposal": {"changes": [
    {"action": "create", "table": "Zamowienia", "values": {"Numer": "Z. 2000"}}]}})
check("NEG: no widget lets the role add -> refused, nothing stored",
      msg and "cannot add records" in msg and not PROPOSED, msg)
check("NEG: the Raw Data context was not asked for the role", not [g for g in GATES if g[1] == "__raw"], GATES)
_free = table_reach.unrestricted
table_reach.unrestricted = lambda current: current is OWNER
OWNER = dict(USER, role="owner")
NEW = {"proposal": {"summary": "n", "changes": [{"action": "create", "table": "Zamowienia", "values": {"Numer": "Z. 2000"}}]}}
msg = refusal(dw.propose, OWNER, NEW)
check("NEG: the gate of Raw Data refuses the owner -> refused, nothing stored", msg and "cannot add records" in msg and not PROPOSED, msg)
ADD_OK.add(("__raw", "__raw"))
_del, ASKED_DEL = tenant_context.require_table_for_row_delete, []
tenant_context.require_table_for_row_delete = lambda tid, tenant: ASKED_DEL.append((tid, tenant))   # the real one reads the database
r = dw.propose(OWNER, NEW)
check("the owner adds to a table that is on no page: Raw Data names itself in both ids",
      PROPOSED[0][0]["ops"][0]["target"] == {"tableId": 10, "pageId": "__raw", "widgetId": "__raw"}, PROPOSED[0][0]["ops"])
check("its Undo is allowed there, so the card does not say otherwise", "no_undo" not in r["changes"][0] and ASKED_DEL == [(10, OWNER["tenant_id"])], r["changes"])
PROPOSED.clear()
check("CONTROL the same gate open, an ordinary role: still refused",
      "cannot add records" in (refusal(dw.propose, USER, NEW) or "") and not PROPOSED)
ADD_OK.clear()
table_reach.unrestricted, tenant_context.require_table_for_row_delete = _free, _del

# ════════════════════════════════════════════════════════════════
print("[4] propose_core's refusal reaches the model")


async def core_422(body, current, preview_url, data_only=False, row_labels=None):
    raise HTTPException(422, {"error": "proposal_rejected", "reasons": ["ops[0] row.update: nope"]})


rb.propose_core = core_422
msg = refusal(dw.propose, USER, upd({"Uwagi": "x"}))
check("422 reasons -> ToolError with the reasons", msg and "nope" in msg, msg)
rb.propose_core = _real_core

# ════════════════════════════════════════════════════════════════
print("[5] router_ai_builder: data_only and the author rule")
try:
    asyncio.run(rb.propose_core({"ops": [{"kind": "field.create"}]}, USER, lambda p: p, data_only=True))
    check("NEG: data_only refuses a structure op", False)
except HTTPException as e:
    check("NEG: data_only refuses a structure op", e.status_code == 422)
try:
    asyncio.run(rb.propose_core({"ops": [{"kind": "row.update"}]}, USER, lambda p: p))
    check("without data_only a non-designer is refused as before", False)
except HTTPException as e:
    check("without data_only a non-designer is refused as before", e.status_code == 403)

STORE = {"prp_own": {"id": "prp_own", "source": "assistant", "created_by": "tech@x",
                     "proposal": {"ops": [{"kind": "row.update"}]}},
         "prp_other": {"id": "prp_other", "source": "assistant", "created_by": "boss@x",
                       "proposal": {"ops": [{"kind": "row.update"}]}},
         "prp_build": {"id": "prp_build", "source": "assistant", "created_by": "tech@x",
                       "proposal": {"ops": [{"kind": "row.update"}, {"kind": "field.create"}]}},
         "prp_mcp": {"id": "prp_mcp", "source": "mcp", "created_by": "tech@x",
                     "proposal": {"ops": [{"kind": "row.update"}]}}}
rb.ai_proposals.get = lambda tenant, pid: STORE.get(pid)
designer = {"v": False}
rb.can_edit_schema = lambda current: designer["v"]


def may(pid, current=USER):
    try:
        return rb._require_row(current, pid)["id"] == pid
    except HTTPException as e:
        return e.status_code


check("a non-designer reads their OWN data-only assistant proposal", may("prp_own") is True)
check("NEG: somebody else's -> 403 (the designer refusal)", may("prp_other") == 403)
check("NEG: one with a structure op -> 403", may("prp_build") == 403)
check("NEG: a connector (mcp) one -> 403", may("prp_mcp") == 403)
check("NEG: an unknown id -> 403, the same answer (no probing)", may("prp_none") == 403)
check("NEG: a token, even for its own -> 403",
      may("prp_own", dict(USER, session={"login": "tech@x", "pat": "abc"})) == 403)
designer["v"] = True
check("a designer reads any (as before)", may("prp_other") is True)
check("a designer: unknown id -> 404 (as before)", may("prp_none") == 404)

# ════════════════════════════════════════════════════════════════
print("[6] proposal_inverse: the row.delete inverse names the create's widget")
op = {"kind": "row.create", "target": {"tableId": 10, "pageId": "orders", "widgetId": "w_add"}}


class Probe:
    def row_exists(self, tid, rid):
        return True


floor = {"rows": {"10": 5}}
good = {"kind": "row.delete", "tableId": 10, "rowId": 6, "pageId": "orders", "widgetId": "w_add"}
check("matching page/widget -> accepted", proposal_inverse._matches(good, op, Probe(), floor) is None)
check("NEG: another widget -> refused",
      proposal_inverse._matches(dict(good, widgetId="w_x"), op, Probe(), floor) is not None)
check("the keys survive storage", set(proposal_inverse._KEYS["row.delete"]) >= {"pageId", "widgetId"})
op_old = {"kind": "row.create", "target": {"tableId": 10}}
check("a create without a widget (connector) still matches an inverse without one",
      proposal_inverse._matches({"kind": "row.delete", "tableId": 10, "rowId": 6}, op_old, Probe(), floor) is None)

print()
if FAILS:
    print("%d FAILED" % len(FAILS))
    sys.exit(1)
print("all passed")
