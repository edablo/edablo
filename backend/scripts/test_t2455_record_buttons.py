#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_t2455_record_buttons.py -- T2455: R2-18 and R2-40.

R2-18  POST /api/actions/run with a `recordLayout` body resolved a record-card
       button and asked only the button's own roles (default: everybody). The
       section or widget it sits on could be owner-only, the card's table could
       be one no page shows the role -- the button ran.
R2-40  GET /api/actions/buttons listed a widget's buttons without asking whether
       the role can open that widget; GET /api/import-presets/tables/{t} left a
       preset's key column in the answer when the role may not see that field.

Real files in a temp data dir, real permission code; the action itself is stubbed.
    python3 backend/scripts/test_t2455_record_buttons.py
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.environ["PANEL_DATA_DIR"] = tempfile.mkdtemp(prefix="t2455d-")

from backend.scripts.skip_policy import skip_import   # noqa: E402

try:
    from fastapi import HTTPException
    from backend import permissions as P
    from backend import router_actions as RA
    from backend import router_import_presets as IP
    from backend import table_reach as TR
    from backend import tenant_paths as TP
except ImportError as e:
    skip_import("test_t2455_record_buttons", e)

T, FAILS = "tst", []
ORDERS, SECRET = 30, 40


def check(name, got, want):
    print(("  ok   " if got == want else "  FAIL ") + name + ("" if got == want else " -- got %r, want %r" % (got, want)))
    if got != want:
        FAILS.append(name)


def who(*roles, **kw):
    return {"tenant_id": T, "session": {"login": "x@x"}, "user": dict({"roles": list(roles)}, **kw)}


TECH, OFFICE, OWNER = who("role1"), who("role2"), who("owner")


def put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps(data))


def btn(bid, **kw):
    return dict({"buttonId": bid, "label": bid, "action": {"kind": "unknown-kind"}}, **kw)


def card(tid):
    put(os.path.join(TP.record_layouts_dir(T, TP.NS_LIVE), "%d.json" % tid),
        {"_v": 2, "tableId": tid, "defaultLayoutId": "l", "layouts": [{"layoutId": "l", "name": "Card", "sections": [
            {"id": "sec_open", "header": {"title": "o", "buttons": [btn("b_hdr")]}, "body": {"grid": [], "widgets": {
                "w_open": {"type": "buttons", "config": {"buttons": [btn("b_open"), btn("b_office", roles=["role2"])]}},
                "w_office": {"type": "buttons", "config": {"visibleTo": ["role2"], "buttons": [btn("b_w_office")]}}}}},
            {"id": "sec_owner", "header": {"title": "x", "ownerOnly": True, "buttons": [btn("b_hdr_owner")]},
             "body": {"grid": [], "widgets": {"w_in_owner": {"type": "buttons", "config": {"buttons": [btn("b_in_owner")]}}}}}]}]})


card(ORDERS)
card(SECRET)

TR.hidden_for = lambda cur: set()
TR.reachable_tables = lambda cur: None if TR.unrestricted(cur) else {ORDERS}
TR.require_table_reachable = lambda cur, tid: None if (TR.unrestricted(cur) or int(tid) == ORDERS) else (_ for _ in ()).throw(
    HTTPException(status_code=403, detail="This table is not available for your role"))
RA.require_table_in_tenant = lambda tid, tenant: None


def run(cur, wid, bid, table=ORDERS):
    """200 = every gate passed and the dispatcher was reached (it knows no such kind: 501)."""
    try:
        RA.run_action({"buttonId": bid, "recordLayout": {"tableId": table, "layoutId": "l", "widgetId": wid},
                       "context": {"rowId": 1}}, cur)
    except HTTPException as e:
        return 200 if e.status_code == 501 else e.status_code
    return 200


print("[R2-18] a record-card button runs only where the role can open its block")
check("CONTROL a button in an open widget", run(TECH, "w_open", "b_open"), 200)
check("CONTROL a button on an open section header", run(TECH, "sec_open", "b_hdr"), 200)
check("CONTROL the button's own roles still decide", run(TECH, "w_open", "b_office"), 403)
check("AUDIT PAYLOAD a button on an owner-only section header -> 403", run(TECH, "sec_owner", "b_hdr_owner"), 403)
check("AUDIT PAYLOAD a button in a widget inside that section -> 403", run(TECH, "w_in_owner", "b_in_owner"), 403)
check("AUDIT PAYLOAD a button in a widget shut to the role -> 403", run(TECH, "w_office", "b_w_office"), 403)
check("...which the role it names runs", run(OFFICE, "w_office", "b_w_office"), 200)
check("AUDIT PAYLOAD the card of a table the role has no way to -> 403", run(TECH, "w_open", "b_open", table=SECRET), 403)
check("the owner runs all of them", [run(OWNER, "sec_owner", "b_hdr_owner"), run(OWNER, "w_open", "b_open", table=SECRET)], [200, 200])
check("a button that does not exist is still 404", run(TECH, "w_open", "nope"), 404)

print("[R2-40] metadata of what the role cannot open")
PAGE = {"_v": 3, "views": [{"id": "v", "sections": [{"id": "s", "header": {}, "body": {"layout": [
    {"id": "w_rec", "type": "data", "shared": {"tableId": str(ORDERS)}, "viewAccess": {"defaultViewId": "v1"},
     "views": [{"viewId": "v1", "type": "table", "typeConfig": {}}],
     "config": {"recordButtons": [btn("rb1", confirm="Really send to the bank?")]}}]}}]}]}
RA._load_page = lambda pid, tid=None, namespace=None: PAGE
RA._collect_record_buttons = lambda cfg, wid: [btn("rb1", confirm="Really send to the bank?")]
GATE = {"ok": True}
P.is_widget_accessible = lambda ctx, pid, wid: GATE["ok"]


def listed(cur):
    return [b.get("buttonId") or b.get("id") for b in json.loads(RA.list_record_buttons("pg", "w_rec", False, cur).body)["buttons"]]


check("CONTROL the buttons of a widget the role can open", listed(TECH), ["rb1"])
GATE["ok"] = False
check("AUDIT PAYLOAD a widget the role cannot open lists nothing", listed(TECH), [])

IP.require_table_in_tenant = lambda tid, tenant: None
IP.require_table_reachable = lambda cur, tid: None
IP._load_presets = lambda tenant, tid: [{"id": "p1", "name": "P", "key_field": "field_9", "match_mode": "upsert",
                                         "columns": [{"field_key": "field_9"}, {"field_key": "field_1"}],
                                         "defaults": {"field_9": "x"}}]
BLOCKED = set()
IP.blocked_cols_for_request = lambda cur, tid: set(BLOCKED)


def preset(cur):
    return json.loads(IP.list_presets(ORDERS, cur).body)["presets"][0]


check("CONTROL the key column of a preset goes out", preset(TECH)["key_field"], "field_9")
BLOCKED.add("field_9")
p = preset(TECH)
check("AUDIT PAYLOAD a key column the role may not see does not", p["key_field"], "")
check("...like its mapping and default (T2426)", [p["columns"], p["defaults"]], [[{"field_key": "field_1"}], {}])

print()
if FAILS:
    print("FAILED (%d): %s" % (len(FAILS), ", ".join(FAILS)))
    sys.exit(1)
print("test_t2455_record_buttons: all checks passed")
