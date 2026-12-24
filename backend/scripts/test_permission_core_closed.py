#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_permission_core_closed.py -- T2444 points 4 to 7 + the gate.

4. A chart / level over a LINK counts only linked rows the role may see, and a
   link into another workspace's table is a 404.
5. A table reached only through an owner-only list on a card, or through a button
   the role may not press, is not reachable.
6. A condition a designer is still trying out in the draft is not one an ordinary
   role may ask; nor is a condition of a widget about another table.
7. A link picker does not take the client's word for a field the role may not see
   or fill in.
8. Rules that exist and cannot be read refuse: 503 with a sentence, never a 500.
9. check_gate_fail_open sees each shape it is for.

Real files in a temp data dir, real permission code; only the database is stubbed.
    python3 backend/scripts/test_permission_core_closed.py
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.environ["PANEL_DATA_DIR"] = tempfile.mkdtemp(prefix="t2444b-")

from backend.scripts.skip_policy import skip_import   # noqa: E402

try:
    from fastapi import HTTPException
    from backend import (filter_field_gate as FG, link_dim_filter as LD, link_scope as LS,
                         permissions_common as PC, permissions_fields as PF, row_scope_store as RSS,
                         stat_filter_gate as SG, table_access as TA, table_reach as TR, tenant_paths as TP,
                         widget_boundary as WB)
    from backend.scripts import check_gate_fail_open as GATE
except ImportError as e:
    skip_import("test_permission_core_closed", e)

T, FAILS = "tst", []
TASKS, INVOICES, SECRET, BTN = 10, 20, 30, 40


def check(name, got, want):
    print(("  ok   " if got == want else "  FAIL ") + name + ("" if got == want else " -- got %r, want %r" % (got, want)))
    if got != want:
        FAILS.append(name)


def who(*roles, **kw):
    return {"tenant_id": T, "session": {"login": "x@x"}, "user": dict({"roles": list(roles)}, **kw)}


def code(fn, *a, **kw):
    try:
        fn(*a, **kw)
        return 200
    except HTTPException as e:
        return e.status_code


TECH, OFFICE, OWNER = who("role1"), who("role2"), who("owner")
DESIGNER = dict(who("role1", designer=True), read_draft=True)


def put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(data if isinstance(data, str) else json.dumps(data))


def tree(field, value):
    return {"logicalOperator": "and", "conditions": [
        {"type": "condition", "field": field, "operator": "equal", "value": value}]}


def page(*widgets):
    return {"_v": 3, "views": [{"id": "t", "label": "V", "sections": [
        {"id": "s", "header": {"title": "S"}, "body": {"layout": list(widgets)}}]}]}


def grid(wid, tid, flt=None, tc=None):
    return {"id": wid, "type": "data", "shared": {"tableId": str(tid), **({"developerFilter": flt} if flt else {})},
            "viewAccess": {"defaultViewId": "v"}, "views": [{"viewId": "v", "type": "table", "typeConfig": tc or {}}]}


def put_page(ns, *widgets):
    put(os.path.join(TP.page_configs_dir(T, ns), "pg.json"), page(*widgets))


def linked(tid, **perms):
    return {"type": "linked", "config": {"fieldId": "field_7", **perms, "envelope": {
        "_v": 2, "shared": {"tableId": str(tid)}, "views": [{"viewId": "v", "type": "table", "typeConfig": {}}],
        "viewAccess": {"defaultViewId": "v"}}}}


put(os.path.join(TP.sidebar_config_dir(T, TP.NS_LIVE), "full_config.json"),
    {"sections": [{"id": "m", "subs": [{"id": "pg", "url": "/pg"}]}]})
BUTTON = {"buttonId": "b", "label": "Add", "roles": ["role2"], "action": {"kind": "form", "tableId": str(BTN), "formId": "f"}}
put_page(TP.NS_LIVE, grid("w", TASKS, tree("field_1", "live"), {"buttons": [BUTTON]}))
put_page(TP.NS_DRAFT, grid("w", TASKS, tree("field_1", "draft")))
put(os.path.join(TP.record_layouts_dir(T, TP.NS_LIVE), "%d.json" % TASKS),
    {"_v": 2, "tableId": TASKS, "defaultLayoutId": "l", "layouts": [{"layoutId": "l", "name": "C", "sections": [
        {"id": "a", "header": {"title": "a"}, "body": {"grid": [], "widgets": {
            "ok": linked(INVOICES), "own": linked(SECRET, ownerOnly=True), "r2": linked(50, visibleTo=["role2"])}}}]}]})

print("5. reach")
TECH_REACH = TR._base_tables(TECH)
check("the list on the page and the open list on its card", {TASKS, INVOICES} <= TECH_REACH, True)
check("an owner-only list on the card opens nothing", SECRET in TECH_REACH, False)
check("a list on the card for another role opens nothing", 50 in TECH_REACH, False)
check("...and opens its table for that role", 50 in TR._base_tables(OFFICE), True)
check("a button for another role opens nothing", BTN in TECH_REACH, False)
check("...and its form table is reachable for who may press it", BTN in TR._base_tables(OFFICE), True)

print("6. stored filters")
TR.hidden_for = lambda cur: set()
TR.reachable_tables = lambda cur: None if TR.unrestricted(cur) else TR._base_tables(cur)
key = lambda v: ("field_1", "equal", v)
norm = lambda ks: {v for (_f, _o, v) in ks}
check("a role gets the LIVE condition only", norm(FG.widget_config_filter_keys(TECH, "pg", "w", TASKS)), {"live"})
check("the same through the tile gate", norm(SG.stored_keys(TECH, "pg", "w", None, TASKS)), {"live"})
check("a designer reading the draft gets the draft's", "draft" in norm(FG.widget_config_filter_keys(DESIGNER, "pg", "w", TASKS)), True)
check("a question about another table borrows nothing", FG.widget_config_filter_keys(TECH, "pg", "w", INVOICES), set())
DRAFT_Q = json.dumps({"filter_type": "AND", "filters": [{"field": "field_1", "type": "equal", "value": "draft"}]})
ROWS = [(1, "Salary", "textfield")]
check("payload: a role asks the draft's condition on a hidden field -> 403",
      code(FG.reject_blocked_filter_fields, DRAFT_Q, ROWS, {"field_1"},
           exempt=FG.widget_config_filter_keys(TECH, "pg", "w", TASKS)), 403)

TAB = lambda name, **kw: dict({"id": name, "label": name, "filters": tree("field_1", name)}, **kw)
put_page(TP.NS_LIVE, grid("w2", TASKS, None, {
    "userTabs": [TAB("open"), TAB("boss", ownerOnly=True), TAB("office", visibleTo=["role2"])],
    "colorRules": [{"background": "red", "conditions": tree("field_1", "painted")["conditions"]},
                   {"background": tree("field_1", "painted2")}],
    "buttons": [{"label": "x", "roles": ["role2"], "visibleWhen": tree("field_1", "button")}]}))
check("only the tabs the role is shown; no colour rule, no foreign button",
      norm(FG.widget_config_filter_keys(TECH, "pg", "w2", TASKS)), {"open"})
check("...another role gets its own tab and button", norm(FG.widget_config_filter_keys(OFFICE, "pg", "w2", TASKS)), {"open", "office", "button"})

print("4. link dimensions")
LD.field_catalog = lambda cur, tid: ROWS
LD._blocked_cols = lambda cur, tid: set()
LD.row_scope_where = lambda cur, tid, current, rows=None: ("", []) if current is OWNER else (' AND t."field_1" = %s', ["mine"])


def in_tenant(tid, tenant):
    if int(tid) == 999:
        raise HTTPException(404, "Table not found")


LD.require_table_in_tenant = in_tenant
check("no filter: the linked table's row rule is in the query",
      LD.link_dim_filter_sql(None, TECH, INVOICES, "", "lt", T),
      (' AND lt.id IN (SELECT t.id FROM "database_table_20" t WHERE NOT t.trashed AND t."field_1" = %s)', ["mine"]))
check("no filter, unrestricted: nothing added", LD.link_dim_filter_sql(None, OWNER, INVOICES, "", "lt", T), ("", []))
check("a table of another workspace -> 404", code(LD.link_target_filter_sql, None, TECH, 999, "", "j.x", T), 404)
LD.link_meta = lambda cur, fid: (999, 1, None)
check("a link into another workspace as a dimension -> 404",
      code(LD.resolve_link_dim, None, dict(TECH), TASKS, 7, "j", "lt"), 404)

print("7. picker context")
LS._perm_field_blocked = lambda cur, tid: set() if cur is OWNER else {"field_5"}
LS._perm_edit_blocked = lambda cur, tid: set() if cur is OWNER else {"field_6"}
check("a value for a hidden field -> 403", code(LS._refuse_foreign_ctx, TECH, TASKS, {"field_5": "[{\"id\":1}]"}), 403)
check("a value for a read-only field -> 403", code(LS._refuse_foreign_ctx, TECH, TASKS, {"field_6": "x"}), 403)
check("a bare id for a hidden field -> 403", code(LS._refuse_foreign_ctx, TECH, TASKS, {5: "1"}), 403)
check("an empty value is not a claim", code(LS._refuse_foreign_ctx, TECH, TASKS, {"field_5": "", "field_6": "[]"}), 200)
check("a field the role fills in passes", code(LS._refuse_foreign_ctx, TECH, TASKS, {"field_1": "x"}), 200)
check("the owner passes", code(LS._refuse_foreign_ctx, OWNER, TASKS, {"field_5": "1"}), 200)

print("8. unreadable rules")
real_mtime = os.path.getmtime


def no_stat(path):
    raise PermissionError(13, "Permission denied", path)


def raised(fn, *a):
    try:
        fn(*a)
        return None
    except Exception as e:
        return type(e).__name__


import builtins   # noqa: E402
real_open = builtins.open


def no_open(path, *a, **kw):
    if isinstance(path, str) and path.startswith(os.environ["PANEL_DATA_DIR"]):
        raise PermissionError(13, "Permission denied", path)
    return real_open(path, *a, **kw)


os.path.getmtime, builtins.open = no_stat, no_open
try:
    for label, fn, want in (
            ("field rules", lambda: PC._field_meta_fields(77, T), "FieldMetaUnreadable"),
            ("row rules", lambda: RSS.load("other"), "RowScopeUnreadable"),
            ("table access", lambda: TA.load("other"), "TableAccessUnreadable"),
            ("menu", lambda: TR.sidebar_config("other"), "TableReachUnreadable"),
            ("widget boundary switch", lambda: WB.panel_enforced("other"), "WidgetBoundaryUnreadable")):
        check("%s: there but not readable -> refused" % label, raised(fn), want)
finally:
    os.path.getmtime, builtins.open = real_mtime, real_open
check("absent files still mean nothing is configured",
      (PC._field_meta_fields(77, T), RSS.load("other"), TA.load("other"), TR.sidebar_config("other")), ({}, {}, {}, None))
check("no field_meta folder and no graph: nothing is restricted, so no refusal", PF._tenant_restricts_fields("other"), False)
import asyncio  # noqa: E402
from types import SimpleNamespace  # noqa: E402
from backend import error_answers  # noqa: E402
with open(os.path.join(ROOT, "backend", "main.py"), encoding="utf-8") as f:
    MAIN = f.read()
got = {}
error_answers.install(SimpleNamespace(add_exception_handler=lambda c, h: got.update({c.__name__: h})))   # T2585: moved out of main.py
ask = SimpleNamespace(url=SimpleNamespace(path="/x"))
check("the app answers 503 for both unreadable classes",
      ["error_answers.install(app)" in MAIN] + [asyncio.run(got[c](ask, RuntimeError())).status_code for c in ("FieldMetaUnreadable", "RowScopeUnreadable")], [True, 503, 503])

print("9. the gate")
BAD = {
    "returns True": "try:\n        x()\n    except Exception:\n        return True",
    "returns set()": "try:\n        x()\n    except OSError:\n        return set()",
    "returns two empties": "try:\n        x()\n    except Exception:\n        return None, []",
    "swallowed({})": "try:\n        x()\n    except Exception:\n        return swallowed('a', {})",
    "assigns []": "try:\n        x()\n    except Exception:\n        rows = []",
    "bare except": "try:\n        x()\n    except:\n        return None",
    "True for a bad number": "try:\n        t = int(a)\n    except ValueError:\n        return True",
    "inside an if": "try:\n        x()\n    except Exception:\n        if a:\n            return {}\n        raise",
}
GOOD = {
    "refuses": "try:\n        x()\n    except Exception:\n        refuse_unreadable('a')",
    "returns False": "try:\n        x()\n    except Exception:\n        return False",
    "absent file": "try:\n        x()\n    except FileNotFoundError:\n        return {}",
    "one number parsed": "try:\n        t = int(a)\n    except (TypeError, ValueError):\n        return None",
    "marked": "try:\n        x()\n    except Exception:\n        return set()   # deny-ok: an empty reach refuses",
}
for k, body in BAD.items():
    check("caught: " + k, len(GATE.scan("def f(a):\n    " + body + "\n", "x.py")), 1)
for k, body in GOOD.items():
    check("passes: " + k, GATE.scan("def f(a):\n    " + body + "\n", "x.py"), [])
check("caught: a widget op without its table", len(GATE.scan("_require_widget_op(c, p, w, 'allowDelete')\n", "x.py", False)), 1)
check("passes: a widget op with its table", GATE.scan("_require_widget_op(c, p, w, 'allowDelete', table_id=t)\n", "x.py", False), [])

print("\ntest_permission_core_closed: %d failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
