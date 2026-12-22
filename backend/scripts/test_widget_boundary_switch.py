#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_widget_boundary_switch.py -- T2161 pt 1: the per-tenant
switch for the widget boundary on panel reads.

the maintainer's decision of 2026-11-06, after the role x table matrix on northwind: the rule
T2147 switched on for everybody is held back until it is fixed. So enforcement
is OFF unless a tenant's owner turns it on, and a Release changes nothing for a
tenant that never touched the switch.

What this pins, each failing in a way that would look like working software:
  1. the DEFAULT is off -- no file, for any tenant;
  2. only a literal `true` switches it on (a string, 1, a missing key do not);
  3. FAIL CLOSED: a file that exists and will not read is NOT "off" -- it may be
     the file that says "on". No earlier good read -> WidgetBoundaryUnreadable
     (the gate answers 503); after a good read the last value is reused;
  4. set_panel refuses to overwrite a file it cannot read;
  5. the owner route: owner-only, a boolean or 422, audited only on a change,
     503 instead of a guess when the file is unreadable.
Real files in a temp directory; no database.

    python3 backend/scripts/test_widget_boundary_switch.py
"""
import json
import os
import sys
import tempfile

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402

try:
    from fastapi import HTTPException
    from backend import audit as AUDIT
    from backend import router_row_scope as RR
    from backend import widget_boundary as WB
    from backend import widget_scope as WS
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_widget_boundary_switch", e)

FAILS = []


def check(name, got, want=True):
    ok = got == want
    print(("  ok   " if ok else "  FAIL ") + name + ("" if ok else " -- got %r, want %r" % (got, want)))
    if not ok:
        FAILS.append(name)


TMP = tempfile.mkdtemp(prefix="wbswitch_")
WB.tenant_settings_dir = lambda tenant: os.path.join(TMP, str(tenant), "tenant_settings")


def write(tenant, text, mtime):
    path = WB.path_for(tenant)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    os.utime(path, (mtime, mtime))     # a NEW mtime, so the cache cannot answer for it


def state(tenant):
    try:
        return WB.panel_enforced(tenant)
    except WB.WidgetBoundaryUnreadable:
        return "UNREADABLE"


print("[1] the default")
check("no file -> OFF", state("t_new"), False)
check("...for any tenant, northwind included", [state(t) for t in ("northwind", "sandbox", "wingtip")], [False, False, False])
check("the default constant is False", WB.DEFAULT_PANEL, False)

print("[2] what switches it on")
for i, (text, want) in enumerate((('{"version": 1, "panel": true}', True), ('{"version": 1, "panel": false}', False),
                                  ('{"version": 1}', False), ('{"panel": "true"}', False), ('{"panel": 1}', False),
                                  ('{"panel": null}', False))):
    write("t_lit", text, 1000 + i)
    check("%s -> %s" % (text, want), state("t_lit"), want)

print("[3] fail closed")
write("t_bad", '{"version": 1, "panel": tr', 2000)                 # truncated mid-write
check("NEG unreadable, no earlier good read -> UNREADABLE, never 'off'", state("t_bad"), "UNREADABLE")
write("t_bad", '[true]', 2001)
check("NEG a file that parses but is not an object -> UNREADABLE", state("t_bad"), "UNREADABLE")
write("t_stale", '{"version": 1, "panel": true}', 3000)
check("a good read: ON", state("t_stale"), True)
write("t_stale", '{"version": 1, "pan', 3001)
check("stale beats open: the file breaks AFTER a good read -> still ON", state("t_stale"), True)
write("t_stale", '{"version": 1, "panel": false}', 3002)
check("CONTROL a readable file is believed again", state("t_stale"), False)
os.remove(WB.path_for("t_stale"))
check("the file removed -> the default (OFF)", state("t_stale"), False)

print("[4] set_panel")
check("turn ON", WB.set_panel("t_set", True), True)
check("...stored as a literal true, with a version",
      json.load(open(WB.path_for("t_set"), encoding="utf-8")), {"version": 1, "panel": True})
check("...and read back", state("t_set"), True)
check("turn OFF", (WB.set_panel("t_set", False), state("t_set")), (False, False))
check("a truthy non-bool does not switch it on", (WB.set_panel("t_set", "yes"), state("t_set")), (False, False))
try:
    WB.set_panel("t_bad", True)
    refused = False
except WB.WidgetBoundaryUnreadable:
    refused = True
check("NEG set_panel refuses to overwrite a file it cannot read", refused)

print("[5] the gate: an unreadable switch refuses a restricted caller")
ROLE = {"tenant_id": "t_bad", "user": {"roles": ["role1"]}, "session": {}}
OWNER = {"tenant_id": "t_bad", "user": {"roles": ["owner"]}, "session": {}}


def code(fn):
    try:
        return fn()
    except HTTPException as exc:
        return exc.status_code


check("NEG panel_boundary for a role on that tenant -> 503", code(lambda: WS.panel_boundary(ROLE, 10)), 503)
check("the owner is unrestricted before the switch is read", code(lambda: WS.panel_boundary(OWNER, 10)), ("open", []))
check("OFF tenant: a role gets ('open', []) without the menu being read at all",
      code(lambda: WS.panel_boundary(dict(ROLE, tenant_id="t_new"), 10)), ("open", []))

print("[6] the owner route")
LOGGED = []
AUDIT.log_change = lambda *a, **k: LOGGED.append(a)
OWN = {"tenant_id": "t_route", "user": {"roles": ["owner"]}, "session": {"login": "o@x"}}
NOT_OWN = {"tenant_id": "t_route", "user": {"roles": ["role1"]}, "session": {"login": "r@x"}}


def put(body, who=OWN):
    try:
        return RR.put_widget_boundary(body, current=who)
    except HTTPException as exc:
        return exc.status_code


check("NEG a non-owner may not switch it", put({"panel": True}, NOT_OWN), 403)
check("...and nothing was written", state("t_route"), False)
for bad in ({"panel": "true"}, {"panel": 1}, {}, {"panel": None}):
    check("NEG %r -> 422" % (bad,), put(bad), 422)
check("owner turns it ON", put({"panel": True}), {"panelEnforced": True})
check("...audited once, with both sides", [a[0] for a in LOGGED] == ["widget_boundary.panel"]
      and LOGGED[0][3] == {"panel": {"from": False, "to": True}}, True)
check("the same value again is not journalled", (put({"panel": True}), len(LOGGED)), ({"panelEnforced": True}, 1))
check("owner turns it OFF", (put({"panel": False}), len(LOGGED)), ({"panelEnforced": False}, 2))
check("NEG an unreadable file: the route answers 503 and does not overwrite it",
      (put({"panel": True}, dict(OWN, tenant_id="t_bad")), open(WB.path_for("t_bad")).read()), (503, "[true]"))

print("%s -- %d failed" % ("FAIL" if FAILS else "PASS", len(FAILS)))
sys.exit(1 if FAILS else 0)
