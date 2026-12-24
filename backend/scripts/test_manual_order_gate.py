#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_manual_order_gate.py
"""T2517: a named manual order may be written without Bulk edit -- that write, and nothing more.

Real page files, real permission code and the real route up to the write itself; the
database, the field rules and Baserow are stubbed.
    python3 backend/scripts/test_manual_order_gate.py
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.environ["PANEL_DATA_DIR"] = tempfile.mkdtemp(prefix="t2517-")

from backend.scripts.skip_policy import skip_import   # noqa: E402

try:
    from fastapi import HTTPException
    from backend import baserow_rows_common as C
    from backend import manual_order_gate as G
    from backend import router_baserow_write as W
    from backend import table_reach as TR
    from backend import tenant_paths as TP
except ImportError as e:
    skip_import("test_manual_order_gate", e)

T, FAILS = "tst", []
JOBS, OTHER, CLOSED = 10, 20, 30
FIELDS = [(1, "Name", "textfield"), (2, "Price", "numberfield"), (3, "Total", "formulafield"),
          (5, "Plan", "numberfield"), (6, "Other plan", "numberfield")]


def check(name, got, want):
    print(("  ok   " if got == want else "  FAIL ") + name + ("" if got == want else " -- got %r, want %r" % (got, want)))
    if got != want:
        FAILS.append(name)


def who(*roles, **kw):
    return {"tenant_id": T, "session": dict({"login": "x@x"}, **kw), "user": {"roles": list(roles)}}


def grid(wid, tid, *tcs):
    return {"id": wid, "type": "data", "shared": {"tableId": str(tid)}, "viewAccess": {"defaultViewId": "v0"},
            "views": [{"viewId": "v%d" % i, "type": "table", "typeConfig": tc} for i, tc in enumerate(tcs)]}


# Bulk edit is closed for everybody but role9, so only the new rule can let role1 through
NO_BULK = {"allowBulkEditPerms": {"visibleTo": ["role9"]}}
ORDER = {**NO_BULK, "manualOrderEnabled": True, "manualOrderKind": "field", "manualOrderFieldId": "field_5"}
path = os.path.join(TP.page_configs_dir(T, TP.NS_LIVE), "pg.json")
os.makedirs(os.path.dirname(path), exist_ok=True)
with open(path, "w", encoding="utf-8") as f:
    json.dump({"_v": 3, "views": [{"id": "t", "label": "V", "sections": [{"id": "s", "header": {}, "body": {"layout": [
        grid("W_on", JOBS, ORDER),
        grid("W_off", JOBS, {**ORDER, "manualOrderEnabled": False}),
        grid("W_never", JOBS, NO_BULK),
        grid("W_role2", JOBS, {**ORDER, "manualOrderPerms": {"visibleTo": ["role2"]}}),
        grid("W_native", JOBS, {**NO_BULK, "manualOrderEnabled": True, "manualOrderKind": "native"}),
        grid("W_native2", JOBS, {"manualOrderEnabled": True, "manualOrderKind": "native", "manualOrderPerms": {"visibleTo": ["role2"]}}),
        grid("W_second", JOBS, NO_BULK, ORDER),
        grid("W_far", OTHER, ORDER),
        grid("W_closed", CLOSED, ORDER),
    ]}}]}]}, f)

blocked, no_edit, hidden = set(), {}, set()     # what field_meta and the widget say in one test
TR.nav_page_blocked = lambda cur, pid: False
TR.require_table_reachable = lambda cur, tid: (_ for _ in ()).throw(HTTPException(403, "no")) if tid == CLOSED else None
G._fields = lambda tid: [("field_%d" % i, n, m) for i, n, m in FIELDS]
G.blocked_cols_for_request = C._perm_field_blocked = lambda cur, tid: set(blocked)
G.edit_blocked_cols_for_request = C._perm_edit_blocked = \
    lambda cur, tid: set().union(*[no_edit.get(r, set()) for r in cur["user"]["roles"]])
C._perm_hidden_cols = lambda cur, p, w: set(hidden)


class _Conn:
    def cursor(self):
        return None

    def close(self):
        pass


C._pg = _Conn
C.field_name_map = lambda cur, tid: {n: "field_%d" % i for i, n, _m in FIELDS}
W._field_title_to_col = lambda tid: {n: "field_%d" % i for i, n, _m in FIELDS}
W.require_table_in_tenant = lambda tid, tenant: None
W._require_widget_access = lambda cur, p, w: None
W._refuse_unknown_keys = lambda *a, **k: None
W.validate_write = lambda *a, **k: None
W._pg_rows_raw = lambda tid, ids: {}
W._bulk_patch_after_hooks = lambda *a, **k: None
W._strip_blocked_row = lambda cur, tid, r, p, w: r


def _scope(cur, tid, ids):
    if 99 in ids:
        raise HTTPException(404, "no such row")


W._require_rows_in_scope = _scope
written = []


def _write(tid, norm, olds, t2c, cur, **kw):
    written.append(norm)
    return [], [], len(norm), False


W._run_bulk_patch = _write
PLAN = [{"id": 1, "Plan": 2}, {"id": 2, "Plan": 1}]


def send(cur, wid, items=PLAN, tid=JOBS, rec=None):
    written.clear()
    try:
        W.bulk_patch_table_rows(str(tid), {"items": items}, pageId="pg", widgetId=wid, recordTableId=rec, current=cur)
    except HTTPException as e:
        return e.status_code if not written else "WRITTEN AND REFUSED"
    return 200 if written else "nothing written"


R1, R2, R9, OWNER = who("role1"), who("role2"), who("role9"), who("owner")

print("[1] who may")
check("Manual order on, no Bulk edit: the list is written", send(R1, "W_on"), 200)
check("...also when the order belongs to a second view", send(R1, "W_second"), 200)
check("the role named under Manual order", send(R2, "W_role2"), 200)
check("the owner", send(OWNER, "W_on"), 200)
check("Bulk edit still opens every field", send(R9, "W_on", [{"id": 1, "Price": 5}]), 200)

print("[2] nothing more than the position")
check("another field alone", send(R1, "W_on", [{"id": 1, "Price": 5}]), 403)
check("another field beside the position", send(R1, "W_on", [{"id": 1, "Plan": 5, "Price": 5}]), 403)
check("another field in ONE of the rows", send(R1, "W_on", PLAN + [{"id": 3, "Price": 5}]), 403)
check("the position field of another order", send(R1, "W_on", [{"id": 1, "Other plan": 5}]), 403)
check("a row without a field", send(R1, "W_on", PLAN + [{"id": 3}]), 403)

print("[3] nowhere else")
check("switched off", send(R1, "W_off"), 403)
check("never set", send(R1, "W_never"), 403)
check("a role not named under Manual order", send(R1, "W_role2"), 403)
check("a widget with the order of the whole table", send(R1, "W_native"), 403)
check("a widget of another table", send(R1, "W_far"), 403)
check("no such widget", send(R1, "W_nope"), 403)
check("through a record card", send(R1, "W_on", rec=str(JOBS)) != 200, True)
check("an API token", send(who("role1", pat="t1"), "W_on"), 403)

print("[4] closed stays closed")
check("a closed table", send(R1, "W_closed", tid=CLOSED), 403)
check("a closed row", send(R1, "W_on", [{"id": 99, "Plan": 1}]), 404)
blocked.add("field_5")
check("a position field closed for the role", send(R1, "W_on"), 403)
blocked.clear()
hidden.add("field_5")
check("...or hidden in the widget", send(R1, "W_on"), 403)
hidden.clear()
no_edit["role1"] = {"field_5"}
check("...or read-only", send(R1, "W_on"), 403)
no_edit["role1"] = {"field_1", "field_2", "field_6"}
check("a role that may edit nothing in the table", send(R1, "W_on"), 403)
no_edit["role1"] = {"field_1"}
check("a role that may edit something", send(R1, "W_on"), 200)

print("[5] the order of the whole table moves by the same rule")
W._make_room = lambda *a: 0   # T2584: its own test is test_row_order
W._br_as_user = lambda *a, **k: {"order": "1.0"}


def move(cur, wid):
    try:
        W.move_table_row(str(JOBS), 1, {"beforeId": 2}, pageId="pg", widgetId=wid, recordTableId=None, current=cur)
    except HTTPException as e:
        return e.status_code
    return 200


check("switched on", move(R1, "W_native"), 200)
check("a role not named under Manual order", move(R1, "W_native2"), 403)
check("the role that is", move(R2, "W_native2"), 200)
check("never set", move(R1, "W_never"), 403)
check("the owner", move(OWNER, "W_never"), 200)
no_edit["role1"] = {"field_1", "field_2", "field_5", "field_6"}
check("a role that may edit nothing in the table", move(R1, "W_native"), 403)

print("\n%d failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
