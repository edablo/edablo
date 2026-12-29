#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_widget_context.py -- T2444 points 1 and 3.

1. A widget's operation switch is good for the table that widget shows. The
   payload of the audit: role1 may delete in the Tasks list (W_tasks) and sends
   DELETE /api/baserow/tables/{Invoices}/rows/5?pageId=pg&widgetId=W_tasks.
3. A page/widget id that names nothing used to open everything: "accessible",
   "no hidden columns". Now: 403 for an id the role can open nowhere, 503 for a
   page config that exists and will not read. The shapes the panel really sends
   (measured on LIVE, see widget_context.py) keep working.

Real files in a temp data dir, real permission code; only the database is stubbed.
    python3 backend/scripts/test_widget_context.py
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.environ["PANEL_DATA_DIR"] = tempfile.mkdtemp(prefix="t2444-")

from backend.scripts.skip_policy import skip_import   # noqa: E402

try:
    from fastapi import HTTPException
    from backend import baserow_rows_common as C
    from backend import permissions as P
    from backend import table_reach as TR
    from backend import tenant_paths as TP
    from backend import widget_context as WC
except ImportError as e:
    skip_import("test_widget_context", e)

T, FAILS = "tst", []
TASKS, INVOICES, ORDERS, HIDDEN_HOST = 10, 20, 30, 40


def check(name, got, want):
    print(("  ok   " if got == want else "  FAIL ") + name + ("" if got == want else " -- got %r, want %r" % (got, want)))
    if got != want:
        FAILS.append(name)


def who(*roles, **kw):
    return {"tenant_id": T, "session": {"login": "x@x"}, "user": dict({"roles": list(roles)}, **kw)}


TECH, OFFICE, OWNER = who("role1"), who("role2"), who("owner")
DESIGNER = dict(who("role1", designer=True), read_draft=True)


def grid(wid, tid, tc=None, **cfg):
    return dict({"id": wid, "type": "data", "shared": {"tableId": str(tid), **cfg.pop("shared", {})},
                 "viewAccess": {"defaultViewId": "v"},
                 "views": [{"viewId": "v", "type": "table", "typeConfig": tc or {}}]}, **cfg)


def page(*widgets, **kw):
    return {"_v": 3, "views": [{"id": kw.get("view", "tab1"), "label": "V", "sections": [
        {"id": kw.get("sec", "s1"), "header": {"title": "S"}, "body": {"layout": list(widgets)}}]}]}


def put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(data if isinstance(data, str) else json.dumps(data))


def put_page(pid, cfg, ns=TP.NS_LIVE):
    put(os.path.join(TP.page_configs_dir(T, ns), pid + ".json"), cfg)


def linked(tid, **perms):
    return {"type": "linked", "config": {"fieldId": "field_7", **perms, "envelope": {
        "_v": 2, "shared": {"tableId": str(tid)}, "views": [{"viewId": "v", "type": "table", "typeConfig": {"allowDelete": True}}],
        "viewAccess": {"defaultViewId": "v"}}}}


def put_card(tid, sections):
    put(os.path.join(TP.record_layouts_dir(T, TP.NS_LIVE), "%d.json" % tid),
        {"_v": 2, "tableId": tid, "defaultLayoutId": "l", "layouts": [{"layoutId": "l", "name": "Card", "sections": sections}]})


def sec(sid, widgets, header=None):
    return {"id": sid, "header": header or {"title": sid}, "body": {"grid": [], "widgets": widgets}}


FORM = {"buttonId": "b", "label": "Add invoice", "action": {"kind": "form", "tableId": str(INVOICES), "formId": "f"}}
put_page("pg", page(
    grid("W_tasks", TASKS, {"allowDelete": True, "allowDeletePerms": {"visibleTo": ["role1"]}, "allowExport": True},
         shared={"columnPerms": {}}),
    grid("W_form", TASKS, {"buttons": [FORM]}),
    grid("W_form2", TASKS, {"buttons": [dict(FORM, roles=["role2"])]}),
    grid("W_card", TASKS, {"cardActions": {"left": {"type": "form", "tableId": str(INVOICES), "formId": "f"},
                                           "right": {"type": "open", "recordLayoutId": "rl_x"}}}),
    grid("W_picker", TASKS, {"userDropdowns": [{"fieldId": "field_1", "linkRowTableId": INVOICES}]})))
put_page("pg_other", page(grid("W_other", ORDERS), sec="s2", view="tab2"))
put_page("pg_draftonly", page(grid("W_new", ORDERS), sec="s3"), TP.NS_DRAFT)
put_page("pg_broken", "{ not json")
put_card(ORDERS, [sec("sec_a", {"rw_tasks": linked(TASKS), "rw_owner": linked(TASKS, ownerOnly=True)}),
                  sec("sec_shut", {"rw_shut": linked(TASKS)}, {"title": "x", "visibleTo": ["role2"]})])
put_card(HIDDEN_HOST, [sec("sec_h", {"rw_far": linked(INVOICES)})])

TR.nav_page_blocked = lambda cur, pid: False
TR.hidden_for = lambda cur: set()
TR.reachable_tables = lambda cur: None if TR.unrestricted(cur) else {TASKS, INVOICES, ORDERS}


def code(fn, *a, **kw):
    try:
        r = fn(*a, **kw)
        return 200 if r is None else r
    except HTTPException as e:
        return e.status_code


DEL, ADD = [("allowDelete", None)], [("allowAddRow", "allowAdd"), ("allowCreateRecord", "allowAdd")]
COPY, BULK, LINK = [("allowCopy", None)], [("allowBulkEdit", None)], [("allowLink", None)]


def op(cur, wid, ops, table, rec=None, pid="pg"):
    return code(C._require_widget_op, cur, pid, wid, ops, recordTableId=rec, table_id=table)


print("[1] the operation switch is bound to the widget's table")
check("CONTROL delete a task through the Tasks list", op(TECH, "W_tasks", DEL, TASKS), 200)
check("AUDIT PAYLOAD delete an INVOICE through the Tasks list -> 403", op(TECH, "W_tasks", DEL, INVOICES), 403)
for name, ops in (("add", ADD), ("duplicate", COPY), ("bulk edit", BULK), ("link", LINK)):
    check("%s in another table -> 403" % name, op(TECH, "W_tasks", ops, INVOICES), 403)
check("a filter dropdown naming the table does not bind it", op(TECH, "W_picker", ADD, INVOICES), 403)
check("a form button creates in ITS table", op(TECH, "W_form", ADD, INVOICES), 200)
check("...but does not delete there", op(TECH, "W_form", DEL, INVOICES), 403)
check("...and not for a role that may not press it", op(TECH, "W_form2", ADD, INVOICES), 403)
check("a card quick action that opens a form creates in ITS table", op(TECH, "W_card", ADD, INVOICES), 200)
check("...but does not delete there", op(TECH, "W_card", DEL, INVOICES), 403)
check("a caller that does not say which table -> 403", op(TECH, "W_tasks", DEL, None), 403)
check("the owner is not bound", op(OWNER, "W_tasks", DEL, INVOICES), 200)
check("record card: delete in the linked list's table", op(TECH, "rw_tasks", DEL, TASKS, rec=ORDERS), 200)
check("record card: delete in another table -> 403", op(TECH, "rw_tasks", DEL, INVOICES, rec=ORDERS), 403)
check("record card: link edits the card's own table", op(TECH, "rw_tasks", LINK, ORDERS, rec=ORDERS), 200)
check("record card: an owner-only list lends nothing", op(TECH, "rw_owner", DEL, TASKS, rec=ORDERS), 403)
check("record card: a section shut for the role lends nothing", op(TECH, "rw_shut", DEL, TASKS, rec=ORDERS), 403)
check("record card: ...and works for the role it admits", op(OFFICE, "rw_shut", DEL, TASKS, rec=ORDERS), 200)
check("record card of a table out of reach lends nothing", op(TECH, "rw_far", DEL, INVOICES, rec=HIDDEN_HOST), 403)


def create(cur, table, wid=None, rec=None, pid="pg"):
    return code(C._require_write_table, cur, table, pid, wid, rec)


check("create: no widget named -> the reach decides", create(TECH, INVOICES), 200)
check("create: no widget, unreachable table -> 403", create(TECH, 99), 403)
check("create: a widget about another table -> 403", create(TECH, INVOICES, "W_tasks"), 403)
check("create: a made-up widget -> 403", create(TECH, INVOICES, "W_fake"), 403)
check("create: the linked list of a card", create(TECH, TASKS, "rw_tasks", ORDERS), 200)
W = P._find_widget(P._load_page_config("pg", T), "W_tasks")
check("export: own table", code(WC.require_export_table, TECH, W, TASKS), 200)
check("export: another table -> 403", code(WC.require_export_table, TECH, W, INVOICES), 403)

W = P._find_widget(P._load_page_config("pg", T), "W_card")
check("export: the table of a card's form action -> 403", code(WC.require_export_table, TECH, W, INVOICES), 403)

print("[3] a widget id that names nothing")
acc = lambda cur, pid, wid: code(P.is_widget_accessible, cur, pid, wid)   # noqa: E731
hid = lambda cur, pid, wid: code(P.hidden_cols_for_request, cur, pid, wid)   # noqa: E731
check("a made-up widget is not accessible", acc(TECH, "pg", "W_fake"), False)
check("a made-up page is not accessible", acc(TECH, "pg_fake", "W_fake"), False)
check("hidden columns of a made-up widget -> 403, not 'none'", hid(TECH, "pg", "W_fake"), 403)
check("a page config that will not read -> 503 (access)", acc(TECH, "pg_broken", "W_tasks"), 503)
check("a page config that will not read -> 503 (hidden columns)", hid(TECH, "pg_broken", "W_tasks"), 503)
check("PANEL: a widget of the page", (acc(TECH, "pg", "W_tasks"), hid(TECH, "pg", "W_tasks")), (True, set()))
check("PANEL: a record card's widget under the host page's id", (acc(TECH, "pg", "rw_tasks"), hid(TECH, "pg", "rw_tasks")), (True, set()))
check("PANEL: a widget of another page (card left open)", acc(TECH, "pg", "W_other"), True)
check("PANEL: the drill list sends the table id", (acc(TECH, "pg", "859"), hid(TECH, "pg", "859")), (True, set()))
check("PANEL: a page tab's rule sends the view id", acc(TECH, "pg", "tab1"), True)
check("PANEL: a section id", acc(TECH, "pg", "s1"), True)
check("PANEL: a section of a record card", acc(TECH, "pg", "sec_a"), True)
check("PANEL: no widget at all", acc(TECH, "pg", None), True)
check("a record widget the role may not open", (acc(TECH, "pg", "rw_owner"), acc(TECH, "pg", "rw_shut")), (False, False))
check("a card out of reach", acc(TECH, "pg", "rw_far"), False)
check("an unpublished widget: the role no, the designer yes",
      (acc(TECH, "pg_draftonly", "W_new"), acc(DESIGNER, "pg_draftonly", "W_new")), (False, True))
check("the owner is never shut out", acc(OWNER, "pg", "W_fake"), True)


def boom(cur):
    raise RuntimeError("database away")


TR.reachable_tables = boom
check("the reach cannot be computed -> 503", acc(TECH, "pg", "rw_tasks"), 503)
real, P._widget_column_maps = P._widget_column_maps, boom
check("config strip that fails -> 503, not the unstripped config",
      code(P.strip_hidden_columns_for_role, page(grid("W_x", TASKS)), TECH), 503)
P._widget_column_maps = real

print("%s -- %d failed" % ("FAIL" if FAILS else "PASS", len(FAILS)))
sys.exit(1 if FAILS else 0)
