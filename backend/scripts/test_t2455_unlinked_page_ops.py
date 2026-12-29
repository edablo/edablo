#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_t2455_unlinked_page_ops.py -- T2455, R2-09.

A page that hangs off no menu entry is readable only by owner and designer
(T2426 p.1) -- its page config answers 403. Its WIDGETS went on answering for
everybody: a role named a widget of such a page and was judged by that widget's
switches and column rules instead of the ones on the page it can open.

    DELETE /api/baserow/tables/{T}/rows/5?pageId=pg_off&widgetId=W_off

Real files (sidebar, pages) in a temp data dir, real permission code; only the
database-backed reach is stubbed.
    python3 backend/scripts/test_t2455_unlinked_page_ops.py
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.environ["PANEL_DATA_DIR"] = tempfile.mkdtemp(prefix="t2455b-")

from backend.scripts.skip_policy import skip_import   # noqa: E402

try:
    from fastapi import HTTPException
    from backend import baserow_rows_common as C
    from backend import permissions as P
    from backend import table_reach as TR
    from backend import tenant_paths as TP
    from backend import widget_context as WC
except ImportError as e:
    skip_import("test_t2455_unlinked_page_ops", e)

T, FAILS = "tst", []
TASKS = 10


def check(name, got, want):
    print(("  ok   " if got == want else "  FAIL ") + name + ("" if got == want else " -- got %r, want %r" % (got, want)))
    if got != want:
        FAILS.append(name)


def who(*roles, **kw):
    return {"tenant_id": T, "session": {"login": "x@x"}, "user": dict({"roles": list(roles)}, **kw)}


TECH, OFFICE, OWNER = who("role1"), who("role2"), who("owner")
DESIGNER = dict(who("role1", designer=True), read_draft=True)
NOBODY = {"visibleTo": ["role9"], "ownerOnly": False}


def grid(wid, tc=None, **shared):
    return {"id": wid, "type": "data", "shared": dict({"tableId": str(TASKS)}, **shared),
            "viewAccess": {"defaultViewId": "v"},
            "views": [{"viewId": "v", "type": "table", "typeConfig": tc or {}}]}


def page(*widgets, **top):
    return dict({"_v": 3, "views": [dict({"id": "tab", "label": "V", "sections": [
        {"id": "s_" + widgets[0]["id"], "header": {"title": "S"}, "body": {"layout": list(widgets)}}]},
        **top.pop("view", {}))]}, **top)


def put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps(data))


def put_page(pid, cfg):
    put(os.path.join(TP.page_configs_dir(T, TP.NS_LIVE), pid + ".json"), cfg)


put(os.path.join(TP.sidebar_config_dir(T, TP.NS_LIVE), "full_config.json"),
    {"sections": [{"id": "a", "label": "A", "subs": [{"id": "pg_menu", "label": "Tasks", "url": "/panel/pg_menu"}]}]})
# the page the role really has: Delete and Export shut, one column hidden
put_page("pg_menu", page(grid("W_menu", {"allowDelete": True, "allowDeletePerms": NOBODY, "allowExportPerms": NOBODY},
                              columnPerms={"field_5": {"visibleTo": ["role9"]}})))
# left behind in live/page_configs, linked from nowhere, nothing narrowed
put_page("pg_off", page(grid("W_off", {"allowDelete": True})))
# an unlinked page that names its own readers (T2426 p.1): it speaks for them
put_page("pg_own", page(grid("W_own", {"allowDelete": True}), view={"visibleTo": ["role1"]}))

TR.hidden_for = lambda cur: set()
TR.reachable_tables = lambda cur: None if TR.unrestricted(cur) else {TASKS}


def code(fn, *a, **kw):
    try:
        r = fn(*a, **kw)
        return 200 if r is None else r
    except HTTPException as e:
        return e.status_code


DEL = [("allowDelete", None)]


def op(cur, pid, wid, ops=DEL):
    return code(C._require_widget_op, cur, pid, wid, ops, table_id=TASKS)


print("[R2-09] a widget of an unlinked page speaks for nobody but owner and designer")
check("CONTROL the menu page shuts Delete for the role", op(TECH, "pg_menu", "W_menu"), 403)
check("CONTROL the menu page's widget is accessible", P.is_widget_accessible(TECH, "pg_menu", "W_menu"), True)
check("AUDIT PAYLOAD the unlinked page's widget is not accessible", P.is_widget_accessible(TECH, "pg_off", "W_off"), False)
check("AUDIT PAYLOAD Delete through the unlinked page's widget -> 403", op(TECH, "pg_off", "W_off"), 403)
check("...it resolves to no widget at all", P.resolve_op_context(TECH, "pg_off", "W_off"), (None, None))
check("...and does not turn into 'some rows' either: an export stays without context",
      P.resolve_op_context(TECH, "pg_off", "W_off", scoped=True)[0], "scoped")
check("AUDIT PAYLOAD the same widget named with the MENU page's id is found nowhere",
      P.is_widget_accessible(TECH, "pg_menu", "W_off"), False)
check("...locate does not index it for the role", WC.locate(TECH, "pg_menu", "W_off"), [])
check("hidden columns: asking through the unlinked page is refused, not answered 'none'",
      code(P.hidden_cols_for_request, TECH, "pg_off", "W_off"), 403)
check("the owner still works on an unlinked page", op(OWNER, "pg_off", "W_off"), 200)
check("...and so does a designer", op(DESIGNER, "pg_off", "W_off"), 200)
check("an unlinked page with its own role list speaks for that role", op(TECH, "pg_own", "W_own"), 200)
check("...and is accessible to it", P.is_widget_accessible(TECH, "pg_own", "W_own"), True)
check("...but not for a role it does not name", op(OFFICE, "pg_own", "W_own"), 403)
check("a page id that exists nowhere keeps meaning 'no page' (placeholder widget)",
      P.is_widget_accessible(TECH, "no_such_page", str(TASKS)), True)
check("the Raw Data sentinel is untouched for a non-owner (no widget claimed)",
      P.is_widget_accessible(TECH, "__raw", "raw_10"), True)

print()
if FAILS:
    print("FAILED (%d): %s" % (len(FAILS), ", ".join(FAILS)))
    sys.exit(1)
print("test_t2455_unlinked_page_ops: all checks passed")
