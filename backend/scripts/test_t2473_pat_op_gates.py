#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2473 R2-42 (second Gemini audit, 2026-12-18): a personal token of a REGULAR role
adds, deletes, bulk-edits and imports rows only where some widget or button that
role can open offers it -- switched on, and granted to the role.

Real page, card and menu files in a temp tenant; no database.
Run: python3 backend/scripts/test_t2473_pat_op_gates.py
"""
import atexit
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
os.environ.setdefault("SESSION_FILE", os.path.join(os.path.dirname(__file__), "_t2473_never_written.json"))

from fastapi import HTTPException  # noqa: E402
from backend import tenant_paths as TP, table_reach as TR, permissions as P, permissions_common as PC  # noqa: E402
from backend import bulk_guard as BG  # noqa: E402
from backend.baserow_rows_common import _require_widget_op  # noqa: E402

ROOT = tempfile.mkdtemp(prefix="t2473_")
atexit.register(shutil.rmtree, ROOT, ignore_errors=True)
PAGES, MENU, CARDS = (os.path.join(ROOT, d) for d in ("pages", "menu", "cards"))
for _d in (PAGES, MENU, CARDS):
    os.makedirs(_d)
TP.page_configs_dir = TR.page_configs_dir = lambda tenant, ns=None: PAGES
TP.sidebar_config_dir = TR.sidebar_config_dir = lambda tenant, ns=None: MENU
TP.record_layouts_dir = TR.record_layouts_dir = lambda tenant, ns=None: CARDS


def load_page(page_id, tenant_id=None, namespace=None):
    try:
        with open(os.path.join(PAGES, "%s.json" % page_id), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return None


P._load_page_config = PC._load_page_config = load_page
TR._link_hop = lambda base, roles, tenant: set()

FAILS = []


def check(name, got, want):
    print(("  ok   " if got == want else "  FAIL ") + name + ("" if got == want else " -- got %r, want %r" % (got, want)))
    if got != want:
        FAILS.append(name)


DELETE = [("allowDelete", None)]
ADD = [("allowAddRow", "allowAdd"), ("allowCreateRecord", "allowAdd")]
BULK = [("allowBulkEdit", None)]
LINK = [("allowLink", None)]


def who(*roles, pat="abc", designer=False):
    sess = {"login": "x@example.com", "tenant_id": "t_test", "view_as": None}
    if pat:
        sess["pat"] = pat
    return {"tenant_id": "t_test", "session": sess,
            "user": {"role": roles[0], "roles": list(roles), "designer": designer}}


def code(current, ops, table, page=None, widget=None):
    try:
        _require_widget_op(current, page, widget, ops, table_id=table)
        return 200
    except HTTPException as e:
        return e.status_code


def data(wid, table, *type_configs, **extra):
    views = [{"viewId": "v%d" % i, "type": "table", "typeConfig": tc} for i, tc in enumerate(type_configs)]
    return dict({"id": wid, "type": "data", "shared": {"tableId": table},
                 "viewAccess": {"defaultViewId": "v0"}, "views": views}, **extra)


def page(pid, *widgets, header=None):
    cfg = {"_v": 3, "views": [{"id": "main", "label": "V",
                               "sections": [{"id": "s_" + pid, "header": header or {}, "body": {"layout": list(widgets)}}]}]}
    with open(os.path.join(PAGES, pid + ".json"), "w", encoding="utf-8") as f:
        json.dump(cfg, f)


ONLY9 = {"visibleTo": ["role9"], "ownerOnly": False}
page("readonly", data("w_ro", 100, {"allowDelete": False, "allowAddRow": False, "allowCreateRecord": False}))
page("silent", data("w_si", 101, {}))
page("perms", data("w_pe", 102, {"allowDelete": True, "allowDeletePerms": ONLY9, "allowBulkEdit": True,
                                 "allowBulkEditPerms": ONLY9, "allowAddRow": True, "allowAddRowPerms": ONLY9,
                                 "allowExcelImport": True, "allowImportPerms": ONLY9}))
page("open", data("w_op", 103, {"allowDelete": True, "allowBulkEdit": True, "allowAddRow": True, "allowExcelImport": True}))
page("second", data("w_2v", 104, {"allowDelete": False}, {"allowDelete": True}))
page("ownerpage", data("w_ow", 100, {"allowDelete": True, "allowAddRow": True, "allowBulkEdit": True, "allowExcelImport": True}))
page("addonly", data("w_ad", 105, {"allowAdd": True}))
page("buttons", header={"buttons": [{"id": "b1", "label": "New", "action": {"kind": "form", "tableId": 106, "formId": "f"}},
                                    {"id": "b2", "label": "X", "roles": ["role9"],
                                     "action": {"kind": "form", "tableId": 107, "formId": "f"}}]})
page("timer", {"id": "w_ti", "type": "timer", "config": {"tableId": 108}})
page("scan", {"id": "w_sc", "type": "scanner", "config": {"tableId": 109}},
     {"id": "w_sx", "type": "scanner", "config": {"tableId": 110, "allowAppend": False}})
page("cardhost", data("w_ch", 111, {}))
with open(os.path.join(CARDS, "111.json"), "w", encoding="utf-8") as f:
    json.dump({"_v": 2, "tableId": 111, "layouts": [{"layoutId": "l1", "name": "L", "sections": [
        {"id": "cs1", "type": "section",
         "header": {"buttons": [{"id": "bd", "label": "Delete", "action": {"kind": "delete"}}]},
         "body": {"layout": [], "widgets": {}}}]}]}, f)
with open(os.path.join(MENU, "full_config.json"), "w", encoding="utf-8") as f:
    json.dump({"sections": [{"id": "s", "subs": [dict({"id": p[:-5], "url": "/" + p[:-5]},
                                                      **({"ownerOnly": True} if p == "ownerpage.json" else {}))
                                                 for p in sorted(os.listdir(PAGES))]}]}, f)

W = who("role1")
print("R2-42: a token with no widget")
for name, t in (("every switch off", 100), ("no switch ever set", 101), ("switched on for another role only", 102)):
    check(name + ": delete -> 403", code(W, DELETE, t), 403)
    check(name + ": add -> 403", code(W, ADD, t), 403)
    check(name + ": bulk edit -> 403", code(W, BULK, t), 403)
    check(name + ": import -> refused", BG.bulk_create_open(W, t, upsert=True), False)
    check(name + ": batch create -> refused", BG.bulk_create_open(W, t), False)
check("a table on no page -> 403", code(W, DELETE, 999), 403)
for name, ops in (("delete", DELETE), ("add", ADD), ("bulk edit", BULK)):
    check("the panel offers it: %s -> 200" % name, code(W, ops, 103), 200)
check("the panel offers it: import", BG.bulk_create_open(W, 103, upsert=True), True)
check("switched on in the second view of a widget -> 200", code(W, DELETE, 104), 200)
check("role9 holds the narrowed switch -> 200", code(who("role9"), DELETE, 102), 200)
check("legacy allowAdd -> add 200", code(W, ADD, 105), 200)
check("...and a batch of plain creates is the same right", BG.bulk_create_open(W, 105), True)
check("...but an upsert import is not", BG.bulk_create_open(W, 105, upsert=True), False)
check("a form button on a section header -> add 200", code(W, ADD, 106), 200)
check("...a button of another role -> 403", code(W, ADD, 107), 403)
check("...a form button is no Delete", code(W, DELETE, 106), 403)
check("a timer adds and removes its entries", (code(W, ADD, 108), code(W, DELETE, 108)), (200, 200))
check("a scanner adds the missing row; switched off it does not", (code(W, ADD, 109), code(W, ADD, 110)), (200, 403))
check("a Delete button on the record card -> 200", code(W, DELETE, 111), 200)
check("linking is judged as before", code(W, LINK, 100), 200)

print("a token that names a widget")
check("the widget's switch is off -> 403", code(W, DELETE, 100, "readonly", "w_ro"), 403)
check("...on -> 200", code(W, DELETE, 103, "open", "w_op"), 200)

print("unchanged")
check("owner token -> 200", (code(who("owner"), DELETE, 100), code(who("owner"), ADD, 999)), (200, 200))
check("owner token imports", BG.bulk_create_open(who("owner"), 100, upsert=True), True)
check("designer token -> 200", code(who("role1", designer=True), DELETE, 100), 200)
check("a session with no widget is still refused", code(who("role1", pat=None), DELETE, 103), 403)
check("a session without a widget never bulk-creates", BG.bulk_create_open(who("role1", pat=None), 103), False)
check("a session on its widget: as before", code(who("role1", pat=None), DELETE, 103, "open", "w_op"), 200)

print("FAILED: %d -- %s" % (len(FAILS), "; ".join(FAILS)) if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
