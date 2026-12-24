#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_ai_downloads.py -- T2580: the data assistant offers a file; the person
# presses. The filters, the switches and the role gates are the real ones; records are fakes.
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402

from backend import ai_buttons, ai_data_write, ai_file_ops, permissions, router_export, router_pdf, table_reach, widget_scope  # noqa: E402
from backend import ai_data_tools as dt  # noqa: E402
from backend import ai_downloads as ad  # noqa: E402

FAILS = []


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or detail is None else "  -> %r" % (detail,)))
    if not cond:
        FAILS.append(name)


FIELDS = [{"id": "field_1", "title": "Name", "uidt": "SingleLineText", "primary": True},
          {"id": "field_2", "title": "Amount", "uidt": "Decimal"}, {"id": "field_3", "title": "Notes", "uidt": "LongText"}]
USER = {"tenant_id": "t", "role": "role1", "roles": ["role1"]}
OWNER = {"tenant_id": "t", "role": "owner", "roles": ["owner"]}
TOTAL, SEARCHED = {"n": 3}, []


def table(current, t):
    if str(t) not in ("10", "Orders"):
        raise dt.ToolError("No such table '%s'" % t)
    return 10, "Orders"


def search(current, tid, query="", filters=None, fields=None, limit=25, offset=0, sort=""):
    SEARCHED.append((query, filters, limit))
    for c in filters or []:
        dt.compile_condition(FIELDS, c)
    dt._sort_order(FIELDS, sort)
    return {"total": TOTAL["n"]}


def record(current, ref, where, reasons):
    if ref["id"] != 1:
        reasons.append("record: Orders record %s does not exist or is outside what you may see" % ref["id"])
        return None
    return 10, "Orders", [], {"id": 1}, 1, "O-1"


dt._table, dt._widget_gate, dt._fields, dt.search = table, lambda *a: None, lambda c, t: FIELDS, search
dt.record_link = lambda c, t, r: "/r/%d/%d" % (t, r)
ai_file_ops._record = record
permissions.gate_roles = lambda c: {c["role"]}
import backend.permissions_common as pc  # noqa: E402
pc.gate_roles = permissions.gate_roles
table_reach.unrestricted = lambda c: c["role"] == "owner"
WIDGETS, HIDDEN = [], set()
permissions.hidden_cols_for_request = lambda c, p, w: set(HIDDEN)


def widget_context(current, tid, ops, offers=None, prefer=None):
    return next((("p1", w["id"]) for w in WIDGETS if offers(w)), None)


ai_data_write.widget_context = widget_context
RAW_ASKED = []


def export_context(current, body, tid):
    RAW_ASKED.append(body)
    if current["role"] != "owner":
        raise HTTPException(403, "no")


router_export._require_export_context = export_context


def grid(wid="w1", **cfg):
    return {"id": wid, "type": "data", "config": {"tableId": 10}, "tableId": 10, "views": [
        {"viewId": "v1", "type": "table", "typeConfig": dict({"tableId": 10}, **cfg)}]}


def why(fn):
    try:
        fn()
        return ""
    except dt.ToolError as e:
        return str(e)


def status(fn):
    try:
        fn()
        return 200
    except HTTPException as e:
        return e.status_code


print("[1] a table")
WIDGETS[:] = [grid()]
ask = {"table": "Orders", "filters": [{"field": "Name", "op": "contains", "value": "x"}], "sort": "-Amount,id"}
got = ad.read(USER, ask)
check("a button for an Excel file, with the number of records", (got["format"], got["count"], got["columns"]) == ("xlsx", 3, 3) and "NOT made" in got["next"], got)
_h, (route, body), _o = ad.plan(USER, ask)
check("the same filter as the search, compiled by the same code", route == "table" and json.loads(body["filters"])["conditions"] == [dt.compile_condition(FIELDS, ask["filters"][0])], body)
check("sorted as asked; id is no column to sort a file by", body["sort"] == [{"fieldId": "field_2", "desc": True}], body["sort"])
check("made from the view that has the switch", (body["pageId"], body["widgetId"]) == ("p1", "w1"))
check("columns in the order asked for", [c["header"] for c in ad.plan(USER, {"table": 10, "fields": ["Amount", "Name"]})[1][1]["columns"]] == ["Amount", "Name"])
check("the count is asked with one row, never the rows themselves", all(x[2] == 1 for x in SEARCHED), SEARCHED)
check("a field that is hidden or does not exist: refused", why(lambda: ad.read(USER, {"table": 10, "fields": ["Secret"]})) and why(
    lambda: ad.read(USER, {"table": 10, "filters": [{"field": "Secret", "op": "eq", "value": 1}]})))
HIDDEN.add("field_2")
check("a column hidden in that list stays out of the file", [c["header"] for c in ad.plan(USER, {"table": 10})[1][1]["columns"]] == ["Name", "Notes"])
check("asked for by name: said so", "Amount" in why(lambda: ad.read(USER, {"table": 10, "fields": ["Amount"]})))
HIDDEN.clear()
TOTAL["n"] = 0
check("nothing found: no button", "no record" in why(lambda: ad.read(USER, {"table": 10})))
TOTAL["n"] = 3

print("[2] who may export")
for label, w in (("switched off", grid(allowExport=False)), ("for another role", grid(allowExportPerms={"visibleTo": ["role2"]})),
                 ("another table", dict(grid(), tableId=11, config={"tableId": 11}, views=[{"viewId": "v", "type": "table", "typeConfig": {"tableId": 11}}])),
                 ("only a kanban", dict(grid(), views=[{"viewId": "v", "type": "kanban", "typeConfig": {"tableId": 10}}]))):
    WIDGETS[:] = [w]
    check("Export %s: refused, and nothing falls back to Raw Data" % label, "lets them export" in why(lambda: ad.read(USER, {"table": 10})) and not RAW_ASKED, RAW_ASKED)
WIDGETS[:] = [grid(allowExport=False), grid("w2")]
check("CONTROL a second list that has it is used", ad.plan(USER, {"table": 10})[1][1]["widgetId"] == "w2")
WIDGETS[:] = []
check("an owner without such a list exports from Raw Data", (lambda b: (b["pageId"], b["widgetId"]))(ad.plan(OWNER, {"table": 10})[1][1]) == ad.RAW and len(RAW_ASKED) == 1)
WIDGETS[:] = [grid()]
check("PDF needs the list's own PDF button", "PDF button" in why(lambda: ad.read(USER, {"table": 10, "format": "pdf"})))
WIDGETS[:] = [grid(pdf={"enabled": True, "orientation": "landscape", "visibleTo": ["role2"]})]
check("the PDF button for another role: refused", "PDF button" in why(lambda: ad.read(USER, {"table": 10, "format": "pdf"})))
WIDGETS[:] = [grid(pdf={"enabled": True, "orientation": "landscape"})]
_h, (route, body), _o = ad.plan(USER, {"table": 10, "format": "pdf"})
check("CONTROL switched on: that view is printed, with its settings", route == "widget" and body["orientation"] == "landscape"
      and body["widgetStates"]["w1"]["viewId"] == "v1" and body["widgetStates"]["w1"]["tableId"] == 10, body)
WIDGETS[:] = [dict(grid(pdf={"enabled": True}), shared={"print": False})]
check("a widget excluded from print: refused", "PDF button" in why(lambda: ad.read(USER, {"table": 10, "format": "pdf"})))

print("[3] a record")
LAYOUTS = [{"layoutId": "l0", "name": "Plain", "sections": []},
           {"layoutId": "l2", "name": "Second", "sections": [], "toolbarConfig": {"showPdf": True}},
           {"layoutId": "l1", "name": "Card", "default": True, "sections": [], "toolbarConfig": {"pdf": {"enabled": True, "colors": False}}},
           {"layoutId": "l3", "name": "Boss", "sections": [], "toolbarConfig": {"pdf": {"enabled": True, "ownerOnly": True}}}]
ai_buttons._layouts = lambda tenant, tid: json.loads(json.dumps(LAYOUTS))
got = ad.read(USER, {"table": 10, "id": 1})
check("the default layout; the others that this person may print are named", (got["format"], got["record"], got["layout"], got["other_layouts"]) == ("pdf", "O-1", "Card", ["Second"]), got)
check("printed with the card's settings", ad.plan(USER, {"table": 10, "id": 1})[1][1]["colors"] is False)
check("another layout by name", ad.plan(USER, {"table": 10, "id": 1, "layout": "second"})[1][1]["layoutId"] == "l2")
check("a layout without the button, or for the owner, reads like one that is not there", all(
    "no layout called" in why(lambda n=n: ad.read(USER, {"table": 10, "id": 1, "layout": n})) and "Boss, " not in why(lambda n=n: ad.read(USER, {"table": 10, "id": 1, "layout": n}))
    for n in ("Plain", "Boss", "Nope")))
check("CONTROL the owner prints it", ad.plan(OWNER, {"table": 10, "id": 1, "layout": "Boss"})[1][1]["layoutId"] == "l3")
check("a record outside what you see: refused", "outside what you may see" in why(lambda: ad.read(USER, {"table": 10, "id": 2})))
check("a record as Excel: said what to do", "PDF only" in why(lambda: ad.read(USER, {"table": 10, "id": 1, "format": "xlsx"})))

print("[4] the button is pressed")
CALLS = []
router_export.export_table = lambda request, body, current: CALLS.append(("table", body, current)) or "file"
router_pdf.pdf_record = lambda request, body, current: CALLS.append(("record", body, current)) or "file"
router_pdf.pdf_widget = lambda request, body, current: CALLS.append(("widget", body, current)) or "file"
WIDGETS[:] = [grid(pdf={"enabled": True})]
refs = [ad.events(ad.read(USER, a))[0]["ref"] for a in (ask, {"table": 10, "format": "pdf"}, {"table": 10, "id": 1})]
check("what the browser holds is only the question", all(set(r) <= set(ad._KEYS) for r in refs) and "w1" not in json.dumps(refs), refs)
check("each goes to the panel's own route", [ad.make(None, USER, r) for r in refs] == ["file"] * 3 and [c[0] for c in CALLS] == ["table", "widget", "record"])
check("rows of a table are read inside the assistant's own limits", [widget_scope.is_ask(c[2]) for c in CALLS] == [True, True, False])
check("the slot of the PDF service is given back", ad.make(None, USER, refs[1]) == "file" and ad.make(None, USER, refs[2]) == "file")
WIDGETS[:] = [grid(allowExport=False)]
check("the right taken away meanwhile: 409, nothing made", status(lambda: ad.make(None, USER, refs[0])) == 409 and len(CALLS) == 5, len(CALLS))
bad = [{}, {"table": None}, {"table": True}, {"table": 10, "id": "x"}, {"table": 10, "id": True}, {"table": 10, "id": -1}, {"table": 10, "format": "exe"}, {"table": 10, "format": ["pdf"]},
       {"table": 10, "filters": "x"}, {"table": 10, "filters": [1]}, {"table": 10, "fields": [{}]}, {"table": 10, "sort": 5}, {"table": 10, "pageId": "p1"}, {"table": 10, "query": "x" * 30000}, 5, None, []]
check("malformed: 422, never 500", [status(lambda b=b: ad.make(None, USER, b)) for b in bad] == [422] * len(bad), [status(lambda b=b: ad.make(None, USER, b)) for b in bad])
check("a broken filter: refused in words", status(lambda: ad.make(None, USER, {"table": 10, "filters": [{}]})) == 409)

print("[5] a conversation opened again")
WIDGETS[:] = [grid()]
ev = ad.events(ad.read(USER, ask))
check("the same button", ad.again(USER, [ev[0]["ref"]], {}) == ev)
n = len(SEARCHED)
seen = {}
check("asked once per request", ad.again(USER, [ev[0]["ref"]] * 3, seen) == ev * 3 and len(SEARCHED) == n + 1)
check("gone or rubbish: no button, and it opens", ad.again(USER, [{"table": 99}, 5, {"table": 10, "id": 2}], {}) == [] and ad.again(USER, None, {}) == [])
check("no file in an answer without one", ad.events({"error": "x"}) == [] and ad.events("x") == [])

print("\n%s" % ("ALL PASS" if not FAILS else "%d FAILED: %s" % (len(FAILS), FAILS)))
sys.exit(1 if FAILS else 0)
