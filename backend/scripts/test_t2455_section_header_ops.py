#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_t2455_section_header_ops.py -- T2455: R2-03, R2-11, R2-35.

One root cause, three routes: Import and Export are switches of a WIDGET, and a
request could name something that is not that widget and still be let through.

  R2-03  bulk-create  -- the id of a record-card section header whose button adds
         ONE record. A header has no allowImportPerms, so "nothing narrows it".
  R2-11  export / pivot-export -- the same header id; the placeholder '__linked__'
         with a row list and no host widget; a card widget of ANOTHER table.
  R2-35  import match -- no widget at all; and a hidden key column was looked up
         in the database before anybody asked whether the caller may name it.

Real files in a temp data dir, real permission code; only the database is stubbed.
    python3 backend/scripts/test_t2455_section_header_ops.py
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.environ["PANEL_DATA_DIR"] = tempfile.mkdtemp(prefix="t2455-")
os.environ.pop("EXPORT_LEGACY_SCOPED", None)

from backend.scripts.skip_policy import skip_import   # noqa: E402

try:
    from fastapi import HTTPException
    from backend import baserow_rows_common as C
    from backend import import_match as IM
    from backend import router_baserow_write as W
    from backend import router_export as E
    from backend import router_import_presets as IP
    from backend import router_pivot as PV
    from backend import table_reach as TR
    from backend import tenant_paths as TP
except ImportError as e:
    skip_import("test_t2455_section_header_ops", e)

T, FAILS = "tst", []
TASKS, INVOICES, ORDERS = 10, 20, 30


def check(name, got, want):
    print(("  ok   " if got == want else "  FAIL ") + name + ("" if got == want else " -- got %r, want %r" % (got, want)))
    if got != want:
        FAILS.append(name)


def who(*roles, **kw):
    return {"tenant_id": T, "session": {"login": "x@x"}, "user": dict({"roles": list(roles)}, **kw)}


TECH, OFFICE, OWNER = who("role1"), who("role2"), who("owner")
ONLY_OFFICE = {"visibleTo": ["role2"], "ownerOnly": False}


def grid(wid, tid, tc=None):
    return {"id": wid, "type": "data", "shared": {"tableId": str(tid)}, "viewAccess": {"defaultViewId": "v"},
            "views": [{"viewId": "v", "type": "table", "typeConfig": tc or {}}]}


def put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps(data))


def linked(tid, **tc):
    return {"type": "linked", "config": {"fieldId": "field_7", "envelope": {
        "_v": 2, "shared": {"tableId": str(tid)}, "views": [{"viewId": "v", "type": "table", "typeConfig": tc}],
        "viewAccess": {"defaultViewId": "v"}}}}


FORM = {"buttonId": "b", "label": "Add task", "action": {"kind": "form", "tableId": str(TASKS), "formId": "f"}}
put(os.path.join(TP.page_configs_dir(T, TP.NS_LIVE), "pg.json"), {"_v": 3, "views": [{"id": "tab1", "label": "V", "sections": [
    {"id": "s1", "header": {"title": "S"}, "body": {"layout": [
        grid("W_shut", TASKS, {"allowImportPerms": ONLY_OFFICE, "allowExportPerms": ONLY_OFFICE}),
        grid("W_open", TASKS, {"allowExcelImport": True})]}}]}]})
put(os.path.join(TP.record_layouts_dir(T, TP.NS_LIVE), "%d.json" % ORDERS),
    {"_v": 2, "tableId": ORDERS, "defaultLayoutId": "l", "layouts": [{"layoutId": "l", "name": "Card", "sections": [
        {"id": "sec_a", "header": {"title": "a", "buttons": [FORM]}, "body": {"grid": [], "widgets": {
            "rw_tasks": linked(TASKS, allowExcelImport=True),
            "rw_shut": linked(TASKS, allowImportPerms=ONLY_OFFICE, allowExportPerms=ONLY_OFFICE)}}}]}]})

TR.nav_page_blocked = lambda cur, pid, unlinked_blocks=False: False
TR.hidden_for = lambda cur: set()
TR.reachable_tables = lambda cur: None if TR.unrestricted(cur) else {TASKS, INVOICES, ORDERS}
TR._link_hop = lambda base, roles, tenant: set()      # no link field leads anywhere (the database is not here)


class Passed(Exception):
    """Every gate let the request through: the stub behind them was reached."""


def stop(*a, **k):
    raise Passed()


def run(fn, *a, **kw):
    try:
        fn(*a, **kw)
    except Passed:
        return "passed"
    except HTTPException as e:
        return e.status_code
    return "returned"


for mod in (W, IP):
    mod.require_table_in_tenant = lambda tid, tenant: None
E.require_table_in_tenant = lambda tid, tenant: None
W._bulk_guard = stop                     # the first thing bulk-create does once its gates passed
E._field_map = stop                      # ...and the export
PV._pivot_aggregate = stop               # ...and the pivot export


def imp(cur, wid, table=TASKS, rec=None, pid="pg"):
    return run(W.bulk_create_table_rows, str(table), {"rows": [{"Name": "x"}]}, pid, wid,
               None if rec is None else str(rec), cur)


print("[R2-03] bulk-create: Import is a widget's switch, a section header has none")
check("CONTROL import through a list that allows it", imp(TECH, "W_open"), "passed")
check("CONTROL a list that shuts Import for this role -> 403", imp(TECH, "W_shut"), 403)
check("CONTROL the card list that allows it", imp(TECH, "rw_tasks", rec=ORDERS), "passed")
check("CONTROL the card list that shuts it -> 403", imp(TECH, "rw_shut", rec=ORDERS), 403)
check("AUDIT PAYLOAD the section header with an Add button -> 403", imp(TECH, "sec_a", rec=ORDERS), 403)
check("...for the role that may import elsewhere too", imp(OFFICE, "sec_a", rec=ORDERS), 403)
check("the owner is not bound by a widget switch", imp(OWNER, "sec_a", rec=ORDERS), "passed")
check("single add through that header still works (its own button)",
      run(C._require_widget_op, TECH, "pg", "sec_a",
          [("allowAddRow", "allowAdd"), ("allowCreateRecord", "allowAdd")], recordTableId=str(ORDERS), table_id=TASKS),
      "returned")


def exp(cur, wid, table=TASKS, **body):
    return run(E._build_export, table, dict({"pageId": "pg", "widgetId": wid, "format": "csv"}, **body), cur)


def piv(cur, wid, table=TASKS, **body):
    class Req:
        headers = {}
    return run(PV.pivot_export, str(table), Req(), dict({"pageId": "pg", "widgetId": wid, "format": "csv"}, **body), cur)


for label, call in (("export", exp), ("pivot-export", piv)):
    print("[R2-11] %s: the switch of the widget that shows the table, nothing else" % label)
    check("CONTROL a list that allows Export", call(TECH, "W_open"), "passed")
    check("CONTROL a list that shuts it -> 403", call(TECH, "W_shut"), 403)
    check("CONTROL the card list that allows it", call(TECH, "rw_tasks", recordTableId=str(ORDERS)), "passed")
    check("the card list that shuts it -> 403", call(TECH, "rw_shut", recordTableId=str(ORDERS)), 403)
    check("AUDIT PAYLOAD a section header id -> 403", call(TECH, "sec_a", recordTableId=str(ORDERS)), 403)
    check("AUDIT PAYLOAD a card list of TASKS exporting INVOICES -> 403",
          call(TECH, "rw_tasks", table=INVOICES, recordTableId=str(ORDERS)), 403)
    check("AUDIT PAYLOAD '__linked__' + a row list, no host widget -> 403",
          call(TECH, "__linked__", scopeRowIds=[1, 2]), 403)
    check("AUDIT PAYLOAD the table id as the widget + a row list -> 403",
          call(TECH, str(TASKS), scopeRowIds=[1, 2]), 403)
    check("a drill list names its host; the host allows -> passes",
          call(TECH, "__linked__", scopeRowIds=[1], hostWidgetId="W_open"), "passed")
    check("...the host shuts Export -> 403", call(TECH, "__linked__", scopeRowIds=[1], hostWidgetId="W_shut"), 403)
    check("...a host that does not show that table -> 403",
          call(TECH, "__linked__", table=INVOICES, scopeRowIds=[1], hostWidgetId="W_open"), 403)
    check("a drill list opened from a CARD widget names it as host -> passes",
          call(TECH, "__linked__", scopeRowIds=[1], hostWidgetId="rw_tasks"), "passed")
    check("...a card widget that shuts Export -> 403",
          call(TECH, "__linked__", scopeRowIds=[1], hostWidgetId="rw_shut"), 403)
    check("...a section header is not a host -> 403",
          call(TECH, "__linked__", scopeRowIds=[1], hostWidgetId="sec_a"), 403)
    check("the owner exports a row list without a widget", call(OWNER, "__linked__", scopeRowIds=[1]), "passed")
os.environ["EXPORT_LEGACY_SCOPED"] = "1"
check("EXPORT_LEGACY_SCOPED=1 still lets the old shape through (the switch for old tabs)",
      exp(TECH, "__linked__", scopeRowIds=[1]), "passed")
os.environ.pop("EXPORT_LEGACY_SCOPED")

print("[R2-35] import match: bulk-create's gates, and no lookup before the field gate")
CALLS = []
FLD = {"fid": 7, "id": 7, "model": "textfield", "title": "Nr"}


def preflight(tid, key_fid, user, **kw):
    CALLS.append(key_fid)
    raise Passed()


IM.preflight = preflight
BLOCKED = set()
IP.blocked_key_cols = lambda cur, pid, wid, tid: set(BLOCKED)
C._reject_hidden_write = IP._reject_hidden_write = lambda *a, **k: None


def match(cur, wid, pid="pg", rec=None, **body):
    return run(IP.match_rows, TASKS, dict({"keyFieldId": "field_7", "keys": ["A"]}, **body), pid, wid,
               None if rec is None else str(rec), cur)


check("CONTROL through a list that allows Import", match(TECH, "W_open"), "passed")
check("CONTROL a list that shuts it -> 403", match(TECH, "W_shut"), 403)
check("AUDIT PAYLOAD no widget named -> 403", match(TECH, None, pid=None), 403)
check("AUDIT PAYLOAD a section header id -> 403", match(TECH, "sec_a", rec=ORDERS), 403)
check("the owner needs no widget", match(OWNER, None, pid=None), "passed")
check("more keys than an import may carry -> 422", match(TECH, "W_open", keys=["k"] * 200001), 422)
del CALLS[:]
BLOCKED.add("field_7")
check("AUDIT PAYLOAD a key column the role may not see -> 403", match(TECH, "W_open"), 403)
check("...and the database was not asked about it", CALLS, [])
BLOCKED.clear()

print()
if FAILS:
    print("FAILED (%d): %s" % (len(FAILS), ", ".join(FAILS)))
    sys.exit(1)
print("test_t2455_section_header_ops: all checks passed")
