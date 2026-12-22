#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1936: the link-field context of a record-form submit.

The "+ new" of a link picker inside a RECORD FORM has no widget to name, so the
T1639 gate refused it for everyone ("This request does not say which widget it
comes from", the maintainer 2026-10-20, northwind). add_linked_gate lets the submit name the
LINK FIELD instead, and this suite pins the decision table: every condition
must hold, each is read from the server's copy, and a cross-tenant host is a
404 before anything else. It also pins that the route still falls back to the
widget gate when the field context does not hold -- naming neither a valid
field nor a widget is still refused.

No database: field_meta, roles and the schema lookups are replaced in-process.

  python3 backend/scripts/test_add_linked_gate.py
"""
import os, sys, inspect

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

PASS, FAIL = 0, []


def ok(label, cond, extra=""):
    global PASS
    if cond:
        PASS += 1
        print("PASS  " + label)
    else:
        FAIL.append(label)
        print("FAIL  " + label + ("  => " + str(extra) if extra else ""))


from fastapi import HTTPException          # noqa: E402
from backend import add_linked_gate as g   # noqa: E402

HOST, TARGET, FID = 875, 854, 9004
COL = f"field_{FID}"
state = {}


def reset(**kw):
    state.clear()
    state.update(meta={COL: {"allowAddLinked": True, "addLinkedFormId": "fm_ko854"}},
                 tenants={HOST: "northwind", TARGET: "northwind"},
                 add_ok=True, edit_blocked=set(),
                 ftype=(HOST, "link_row"), link=(TARGET, 1, 2, False))
    state.update(kw)


def fake_tenant(tid, tenant_id):
    if state["tenants"].get(int(tid)) != tenant_id:
        raise HTTPException(status_code=404)


class _Conn:
    def cursor(self):
        return None

    def close(self):
        state["closed"] = True


g.require_table_in_tenant = fake_tenant
g._field_meta_fields = lambda tid, tenant_id=None: state["meta"] if int(tid) == HOST else {}
g.gate_roles = lambda u: {"role1"}
g.can_add_on_field = lambda u, tid, col: state["add_ok"]
g.field_edit_blocked_cols = lambda tid, roles, tenant_id=None: state["edit_blocked"]
g.field_type = lambda cur, fid: state["ftype"]
g.link_meta = lambda cur, fid: state["link"]
import backend.pg as _pg                     # noqa: E402
_pg.pg_connect = lambda *a, **k: _Conn()

USER = {"tenant_id": "northwind"}
VIA = {"tableId": HOST, "fieldId": COL}


def allowed(via=VIA, form="fm_ko854", table=TARGET):
    return g.add_linked_allowed(USER, table, "northwind", via, form)


print("== the reported case ==")
reset()
ok("allowAddLinked field, its own form, permitted role -> allowed", allowed() is True)
ok("numeric field id is accepted as well", allowed(via={"tableId": str(HOST), "fieldId": FID}) is True)
ok("the DB connection is returned", state.get("closed") is True)

print("\n== every condition is required ==")
reset(meta={COL: {"allowAddLinked": False}})
ok("field without allowAddLinked -> refused", allowed() is False)
reset(meta={})
ok("field with no field_meta entry -> refused", allowed() is False)
reset()
ok("a different form than addLinkedFormId -> refused", allowed(form="fm_other") is False)
reset(meta={COL: {"allowAddLinked": True}})
ok("no addLinkedFormId -> any form of the target may be used", allowed(form="fm_other") is True)
reset(add_ok=False)
ok("role outside addRoles -> refused", allowed() is False)
reset(edit_blocked={COL})
ok("role blocked from editing the link field -> refused", allowed() is False)
reset(link=(999, 1, 2, False))
ok("link points at another table than the one written -> refused", allowed() is False)
reset(ftype=(111, "link_row"))
ok("field id that is not on the named host table -> refused", allowed() is False)
reset(link=None)
ok("field that is not a link -> refused", allowed() is False)
reset(ftype=None)
ok("field that does not exist -> refused", allowed() is False)

print("\n== malformed or missing context ==")
reset()
ok("no viaLink -> refused (widget gate decides)", allowed(via=None) is False)
ok("viaLink not a dict -> refused", allowed(via="875:9004") is False)
ok("non-numeric ids -> refused", allowed(via={"tableId": "x", "fieldId": "y"}) is False)

print("\n== T2332: the placement override narrows the field, never widens it ==")
state_pl = {}
g._placement_configs = lambda user, **kw: (state_pl.get("kw", {}).update(kw) or
                                           (state_pl["surface"], state_pl["cfgs"]))


def placed(surface, cfgs, roles=("role1",), **reset_kw):
    reset(**reset_kw)
    state_pl.update(surface=surface, cfgs=cfgs, kw={})
    g.gate_roles = lambda u: set(roles)
    via = dict(VIA, placement={"pageId": "p1", "widgetId": "w1"})
    try:
        return allowed(via=via)
    except HTTPException as e:
        return e.status_code
    finally:
        g.gate_roles = lambda u: {"role1"}


OFF, ONLY1, ONLY2 = {"addLinked": {"mode": "off"}}, {"addLinked": {"mode": "roles", "roles": ["role1"]}}, \
    {"addLinked": {"mode": "roles", "roles": ["role2"]}}
ok("no override on the placement -> inherit -> allowed", placed("canvas", [{}]) is True)
ok("placement not found -> inherit -> allowed", placed(None, []) is True)
ok("override off -> 403 (not a fall-through to the widget gate)", placed("canvas", [OFF]) == 403)
ok("override off refuses the owner too", placed("layout", [OFF], roles=("owner",)) == 403)
ok("only role1, caller role1 -> allowed", placed("layout", [ONLY1]) is True)
ok("only role2, caller role1 -> 403", placed("layout", [ONLY2]) == 403)
ok("only role2, owner -> allowed", placed("form", [ONLY2], roles=("owner",)) is True)
ok("T2334 P3: roles mode with an empty list -> all roles (panel convention)", placed("form", [{"addLinked": {"mode": "roles", "roles": []}}]) is True)
ok("T2334 P3: ['owner'] -> owner only", placed("form", [{"addLinked": {"mode": "roles", "roles": ["owner"]}}]) == 403
   and placed("form", [{"addLinked": {"mode": "roles", "roles": ["owner"]}}], roles=("owner",)) is True)
ok("T2334 P3: malformed roles list reads as inherit", placed("form", [{"addLinked": {"mode": "roles", "roles": "role2"}}]) is True)
ok("malformed override reads as inherit", placed("canvas", [{"addLinked": "off"}]) is True)
ok("layout twins combine the narrowing way (one off -> 403)", placed("layout", [{}, OFF]) == 403)
# T2334: no viewId -> the most restrictive answer across the widget's views.
ok("table views, no viewId: one view off -> 403 (most restrictive)", placed("canvas", [OFF, {}]) == 403)
ok("table views, no viewId: every view inherits -> allowed", placed("canvas", [{}, {}]) is True)
ok("table views: every view off -> 403", placed("canvas", [OFF, OFF]) == 403)
ok("override cannot switch on a field that is off", placed("canvas", [ONLY1], meta={COL: {"allowAddLinked": False}}) is False)
ok("override cannot add a role the field refuses", placed("canvas", [ONLY1], add_ok=False) is False)
reset(); state_pl.update(surface="form", cfgs=[{}], kw={})
allowed(via=dict(VIA, placement={"formId": "fm_host", "recordWidgetId": "fw9", "layoutId": "L1", "draft": 1}))
k = state_pl["kw"]
ok("a form placement resolves through the form branch (form_widget_id, no layout ids)",
   (k.get("form_id"), k.get("form_widget_id"), k.get("record_widget_id"), k.get("layout_id"), k.get("draft"), k.get("field_col"), k.get("table_id"))
   == ("fm_host", "fw9", None, None, 1, COL, HOST), k)
reset()
ok("viaLink without a placement is judged by the field alone (documented limit)", allowed() is True)
reset(); state_pl.update(surface="canvas", cfgs=[{}], kw={})
allowed(via=dict(VIA, placement={"pageId": "p1", "widgetId": "w1", "viewId": "v_b"}))
ok("T2334: placement.viewId reaches the resolver as view_id", state_pl["kw"].get("view_id") == "v_b", state_pl["kw"])
reset(); state_pl.update(surface="canvas", cfgs=[{}], kw={})
allowed(via=dict(VIA, placement={"pageId": "p1", "widgetId": "w1"}))
ok("T2334: no viewId -> view_id None", state_pl["kw"].get("view_id") is None, state_pl["kw"])

print("\n== T2334: per-view verdict through the REAL canvas resolver ==")
from backend import permissions_linkfilter as plf   # noqa: E402
_real_load, _real_find = plf._load_page_config, plf._find_widget
W2 = {"id": "w1", "config": {}, "views": [
    {"viewId": "v_a", "type": "table", "typeConfig": {"columns": {COL: dict(ONLY1)}}},
    {"viewId": "v_b", "type": "table", "typeConfig": {"columns": {}}},
]}
plf._load_page_config = lambda pid, tid, ns=None: {"views": []}
plf._find_widget = lambda cfg, wid: W2 if wid == "w1" else None
g._placement_configs = plf._placement_configs


def on_view(view_id, roles):
    reset()
    g.gate_roles = lambda u: set(roles)
    pl = {"pageId": "p1", "widgetId": "w1"}
    if view_id is not None:
        pl["viewId"] = view_id
    try:
        return allowed(via=dict(VIA, placement=pl))
    except HTTPException as e:
        return e.status_code
    finally:
        g.gate_roles = lambda u: {"role1"}


ok("view A (Only role1): role1 -> allowed", on_view("v_a", ("role1",)) is True)
ok("view A (Only role1): role2 -> 403", on_view("v_a", ("role2",)) == 403)
ok("view B (inherit): role2 -> allowed", on_view("v_b", ("role2",)) is True)
ok("view B (inherit): role1 -> allowed", on_view("v_b", ("role1",)) is True)
ok("no viewId: role2 -> 403 (view A narrows, most restrictive)", on_view(None, ("role2",)) == 403)
ok("no viewId: role1 -> allowed (every view lets role1 in)", on_view(None, ("role1",)) is True)
ok("unknown viewId: role2 -> 403 (treated as no viewId, cannot shop)", on_view("v_zzz", ("role2",)) == 403)
ok("view A: owner -> allowed (roles mode lets the owner in)", on_view("v_a", ("owner",)) is True)
_s, _c = plf._placement_configs(None, page_id="p1", widget_id="w1", table_id=HOST, field_col=COL)
ok("link-filter callers (no view_id) still see every view's map", _s == "canvas" and len(_c) == 2, (_s, _c))
plf._load_page_config, plf._find_widget = _real_load, _real_find

print("\n== tenancy ==")
reset(tenants={HOST: "other", TARGET: "northwind"})
try:
    allowed()
    ok("cross-tenant host table -> 404", False, "no exception")
except HTTPException as e:
    ok("cross-tenant host table -> 404", e.status_code == 404, e.status_code)

print("\n== the route keeps the widget gate as the fallback ==")
from backend import router_recordform as rf   # noqa: E402
src = inspect.getsource(rf.submit_record_form)
# T2147 (S-15) reshaped these lines: the answer is kept in `via_link`, because the
# table gate below it needs to know the link itself named the target (bound=).
i_via = src.find("via_link = add_linked_allowed(user, tid, tenant_id, body.get('viaLink'), body.get('formId'))")
i_if = src.find("if not via_link:", i_via)
i_gate = src.find("_require_widget_op(user, pageId, widgetId", i_if)
i_table = src.find("_require_write_table(user, tid, pageId, widgetId, recordTableId, bound=bool(via_link))", i_gate)
ok("submit asks the link-field context first", i_via > 0)
ok("...and runs the widget gate whenever it does not hold",
   i_via < i_if < i_gate and src[i_via:i_if].count("\n") == 1
   and "_require_widget_access(user, pageId, widgetId)" in src[i_if:i_gate])
ok("...and the table gate runs on BOTH paths, after them (T2147)",
   i_table > i_gate and not src[src.rfind("\n", 0, i_table) + 1:i_table].strip()
   and src[src.rfind("\n", 0, i_table) + 1:i_table] == "    ")
ok("tenant check of the written table still comes before both", 0 < src.find("require_table_in_tenant(tid, tenant_id)") < i_via)

print(f"\n{PASS} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
