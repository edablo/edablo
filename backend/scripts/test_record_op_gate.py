# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_record_op_gate.py -- T1243, extended by T1267.
#
# Per-operation role gates on the RECORD-LAYOUT surface. Until this ticket they
# were UI-only: an embedded linked grid sends the HOST PAGE's pageId with the
# RECORD widget's id, resolve_op_context looked that id up in a page config, did
# not find it, and _require_widget_op returned early -- so a role the designer
# had excluded from Delete could still delete over the wire (measured in the
# ticket, HTTP 200 and the row gone).
#
# Every case below fails SILENTLY in the permissive direction if it regresses: a
# gate that stops denying is indistinguishable from a gate that was never called,
# which is exactly how this hole survived.
#
# ROLES ARE OPAQUE SLOTS (T65): allowlists key on role1..role20 and coerce_roles
# CLAMPS to the pool, so a test written with 'technician' resolves to the EMPTY
# role set -- and an empty set is disjoint from every allowlist, so half of these
# would pass for the wrong reason (denying because the caller has no roles at all).
#
# Run: python3 backend/scripts/test_record_op_gate.py   (from the repo root)
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from fastapi import HTTPException            # noqa: E402
from backend import permissions as P         # noqa: E402
from backend.baserow_rows_common import _require_widget_op   # noqa: E402

import backend.table_reach as TR            # noqa: E402
TR.reachable_tables = lambda current: {1, 2}   # T2444: the card of table 1 is open to the roles below
TECH = "role1"
OFFICE = "role2"
DELETE = [("allowDelete", None)]

FAILS = []


def check(name, got, want):
    if got == want:
        print("  ok   %s" % name)
    else:
        print("  FAIL %s -- got %r, want %r" % (name, got, want))
        FAILS.append(name)


def user(*roles, owner=False):
    return {"tenant_id": "t_test", "user": {"roles": (["owner"] if owner else []) + list(roles)}}


def layout(cfg, layout_id="rl_a", wid="w1"):
    return {"layoutId": layout_id, "name": layout_id,
            "sections": [{"id": "sec_1", "header": {"title": "S"},
                          "body": {"widgets": {wid: {"type": "linked", "config": dict(cfg, tableId=2)}}}}]}


def with_layouts(layouts, fn):
    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(tmp, "live"), exist_ok=True)
        with open(os.path.join(tmp, "live", "1.json"), "w", encoding="utf-8") as f:
            json.dump({"tableId": 1, "layouts": layouts}, f)
        import backend.tenant_paths as TP
        orig = TP.record_layouts_dir
        TP.record_layouts_dir = lambda tenant_id=None, namespace=None: os.path.join(tmp, "live")
        try:
            return fn()
        finally:
            TP.record_layouts_dir = orig


def denied(u, layouts, ops=DELETE, rec_table=1, widget="w1", page="x_host", table=2):
    """True when the gate refuses. The page id is a REAL page id on purpose --
    that is what this surface actually sends, and the whole bug was that it
    resolves to nothing."""
    def run():
        try:
            _require_widget_op(u, page, widget, ops, recordTableId=rec_table, table_id=table)
            return False
        except HTTPException as e:
            return e.status_code == 403
    return with_layouts(layouts, run)


RESTRICTED = layout({"allowDelete": True, "allowDeletePerms": {"visibleTo": [OFFICE]}})
OPEN = layout({"allowDelete": True})

print("T1243 -- per-operation gates on the record-layout surface")

# --- the hole itself ------------------------------------------------------
check("excluded role is refused", denied(user(TECH), [RESTRICTED]), True)
check("listed role passes", denied(user(OFFICE), [RESTRICTED]), False)
check("owner passes", denied(user(owner=True), [RESTRICTED]), False)
check("no <op>Perms is not a restriction", denied(user(TECH), [OPEN]), False)

# --- T2444 p1: the switch of a list is good for THAT list's table only ------
check("T2444: the linked list's Delete does not reach another table", denied(user(OFFICE), [RESTRICTED], table=3), True)
check("T2444: ...nor the card's own table", denied(user(TECH), [OPEN], table=1), True)
check("T2444: a caller that does not say which table is refused", denied(user(TECH), [OPEN], table=None), True)
check("T2444: the owner is not bound", denied(user(owner=True), [OPEN], table=3), False)
check("T2444: link edits live on the card's own table", denied(user(TECH), [OPEN], ops=[("allowLink", None)], table=1), False)
TR.reachable_tables = lambda current: {2}
check("T2444: a card the role cannot reach lends nothing", denied(user(TECH), [OPEN]), True)
TR.reachable_tables = lambda current: {1, 2}

# --- context resolution ---------------------------------------------------
def kind_of(rec_table, widget="w1"):
    return with_layouts([RESTRICTED], lambda: P.resolve_op_context(
        user(TECH), "x_host", widget, record_table_id=rec_table)[0])

check("record context resolves", kind_of(1), "record")
check("unknown widget id resolves to nothing", kind_of(1, "w_nope"), None)
check("unknown table resolves to nothing", kind_of(9), None)
check("non-numeric table id is not an error", kind_of("nope"), None)

# T1269 (the maintainer, 2026-08-30) REVERSED this case, and the rationale it used to
# carry was measurably wrong, so it is corrected here rather than deleted:
# record forms and public forms do NOT "reach these routes with no widget" --
# they call create_row_core directly, in Python, and never touch this gate at
# all; Raw Data does not either -- it identifies itself as '__raw'. What the
# old branch actually protected was nothing, while making every per-widget
# permission optional: the same role, row and widget got 403 with the context
# parameters and 200 without them. Since the permission is PER WIDGET, a
# request that will not name its widget cannot be judged, so it is refused.
def _anonymous_is_refused():
    try:
        with_layouts([RESTRICTED], lambda: _require_widget_op(
            user(TECH), "x_host", "w1", DELETE))
        return False
    except HTTPException as e:
        return e.status_code == 403
check("no context at all -> REFUSED, not waved through", _anonymous_is_refused(), True)

# --- several layouts carrying one widget id -------------------------------
# The client may NOT name a layout (record_layout_widgets), so every layout that
# carries the id answers and ANY denial denies. The permissive twin must not be
# able to speak for the restrictive one, in either order.
check("any denial denies (restrictive first)",
      denied(user(TECH), [RESTRICTED, layout({"allowDelete": True}, layout_id="rl_b")]), True)
check("any denial denies (permissive first)",
      denied(user(TECH), [layout({"allowDelete": True}, layout_id="rl_b"), RESTRICTED]), True)
check("all-permissive still passes",
      denied(user(TECH), [OPEN, layout({"allowDelete": True}, layout_id="rl_b")]), False)

# --- ops are OR'd within one widget, as on a page -------------------------
ADD = [("allowAddRow", "allowAdd"), ("allowCreateRecord", "allowAdd")]
either = layout({"allowAddRow": True, "allowAddRowPerms": {"visibleTo": [OFFICE]},
                 "allowCreateRecord": True})
check("a second op the role DOES hold lets the write through",
      denied(user(TECH), [either], ops=ADD), False)

# --- T1267: link / unlink / bulk edit, gated by the same predicate ------------
# These three had a role list in the panel and nothing behind it on ANY surface,
# pages included -- unlike the T1243 hole, which was record-layouts only. The
# assertions are the same shape because the gate is deliberately the same one.
LINK_R = layout({"allowLinkPerms": {"visibleTo": [OFFICE]}})
UNLINK_R = layout({"allowUnlinkPerms": {"visibleTo": [OFFICE]}})
BULK_R = layout({"allowBulkEditPerms": {"visibleTo": [OFFICE]}})

check("link: excluded role refused", denied(user(TECH), [LINK_R], ops=[("allowLink", None)]), True)
check("link: listed role passes", denied(user(OFFICE), [LINK_R], ops=[("allowLink", None)]), False)
check("unlink is a SEPARATE list from link",
      denied(user(TECH), [UNLINK_R], ops=[("allowLink", None)]), False)
check("unlink: excluded role refused", denied(user(TECH), [UNLINK_R], ops=[("allowUnlink", None)]), True)
check("bulk edit: excluded role refused", denied(user(TECH), [BULK_R], ops=[("allowBulkEdit", None)]), True)
check("bulk edit: owner passes", denied(user(owner=True), [BULK_R], ops=[("allowBulkEdit", None)]), False)
# The default the maintainer chose for the flags (T1242, absent = allowed) has to hold on
# the SERVER too: a widget that never narrowed the operation must not start
# refusing it.
check("no perms key at all -> allowed (link)",
      denied(user(TECH), [layout({"allowLink": True})], ops=[("allowLink", None)]), False)
check("no perms key at all -> allowed (bulk edit)",
      denied(user(TECH), [layout({})], ops=[("allowBulkEdit", None)]), False)

# --- the shape the PANEL actually writes ------------------------------------
# A linked widget in a record layout keeps its envelope under config.envelope and
# its panel writes every op key into the ACTIVE VIEW's typeConfig there. Perms
# placed in `config` (as every case above does) are the FLAT shape -- if the
# lookup only understood that one, the gate would pass every test here and still
# ignore the only shape a designer can produce. Measured 2026-08-29: it did.
def enveloped(perms_key, roles, view_id="v_a", default_view=None):
    cfg = {"fieldId": "field_1",
           "envelope": {"_v": 2, "shared": {"tableId": 2},
                        "views": [{"viewId": view_id, "type": "table",
                                   "typeConfig": {perms_key: {"visibleTo": roles}}}],
                        "viewAccess": {"defaultViewId": default_view or view_id}}}
    return {"layoutId": "rl_a", "name": "rl_a",
            "sections": [{"id": "sec_1", "header": {"title": "S"},
                          "body": {"widgets": {"w1": {"type": "linked", "config": cfg}}}}]}

check("enveloped link perms: excluded role refused",
      denied(user(TECH), [enveloped("allowLinkPerms", [OFFICE])], ops=[("allowLink", None)]), True)
check("enveloped link perms: listed role passes",
      denied(user(OFFICE), [enveloped("allowLinkPerms", [OFFICE])], ops=[("allowLink", None)]), False)
check("enveloped delete perms are seen too (T1243 on the real shape)",
      denied(user(TECH), [enveloped("allowDeletePerms", [OFFICE])], ops=DELETE), True)
check("enveloped bulk-edit perms are seen too",
      denied(user(TECH), [enveloped("allowBulkEditPerms", [OFFICE])], ops=[("allowBulkEdit", None)]), True)
# With several views the DEFAULT one answers, as it does on a page.
two = enveloped("allowLinkPerms", [OFFICE], view_id="v_a", default_view="v_b")
two["sections"][0]["body"]["widgets"]["w1"]["config"]["envelope"]["views"].append(
    {"viewId": "v_b", "type": "table", "typeConfig": {}})
check("the default view answers, not merely the first",
      denied(user(TECH), [two], ops=[("allowLink", None)]), False)

# --- T1958: a SECTION HEADER is a widget of the record surface too ---------
# An action button on a section header writes with the SECTION id as widget id
# (the id /api/actions/run resolves it by). Before this ticket the op gate only
# walked section bodies, resolved nothing and refused -- "Delete record" on an
# order card's task section, 403 on LIVE. The section must RESOLVE; nothing
# about the anonymous case may change.
print("T1958 -- section-header buttons on the record surface")
check("section id resolves as record context", kind_of(1, "sec_1"), "record")

# T2147 (audit 2026-11-04, S-15). Until now the two checks here read "section
# header write passes (no <op>Perms on a header)" -- and that sentence WAS the
# hole: a header has no operation of its own, so judging it like a widget whose
# designer never narrowed anything let a section id buy every per-widget op.
# A header now grants exactly what one of its own buttons does, to a caller who
# may press that button, on the record's own table.
def hdr_layout(buttons, visible_to=None):
    lay = layout({"allowDelete": True, "allowDeletePerms": {"visibleTo": [OFFICE]}})
    lay["sections"][0]["header"] = {"title": "S", "buttons": buttons}
    if visible_to is not None:
        lay["sections"][0]["header"]["visibleTo"] = visible_to
    return lay


def hdr_denied(u, lay, ops=DELETE, table_id=1, rec_table=1, page="x_host"):
    def run():
        try:
            _require_widget_op(u, page, "sec_1", ops, recordTableId=rec_table, table_id=table_id)
            return False
        except HTTPException as e:
            return e.status_code == 403
    return with_layouts([lay], run)


DEL_BTN = {"buttonId": "b_del", "label": "Delete", "action": {"kind": "delete"}}
FORM_BTN = {"buttonId": "b_add", "label": "Add", "action": {"kind": "form", "tableId": "7", "formId": "f1"}}
ADD = [("allowAddRow", "allowAdd"), ("allowCreateRecord", "allowAdd")]

check("header WITH a delete button: delete of the record's own table passes",
      hdr_denied(user(TECH), hdr_layout([DEL_BTN])), False)
check("...and without a host page too (T1958 kept)",
      hdr_denied(user(TECH), hdr_layout([DEL_BTN]), page=None), False)
check("S-15: header with NO button grants nothing (was: passes)",
      hdr_denied(user(TECH), hdr_layout([])), True)
check("S-15: a header's delete button does not buy ANOTHER operation (add)",
      hdr_denied(user(TECH), hdr_layout([DEL_BTN]), ops=ADD), True)
check("S-15: nor a delete in ANOTHER table",
      hdr_denied(user(TECH), hdr_layout([DEL_BTN]), table_id=2), True)
check("S-15: a caller that names no table is granted nothing",
      hdr_denied(user(TECH), hdr_layout([DEL_BTN]), table_id=None), True)
check("S-15: a button the role may not press grants nothing",
      hdr_denied(user(TECH), hdr_layout([dict(DEL_BTN, roles=[OFFICE])])), True)
check("...while the listed role passes (control)",
      hdr_denied(user(OFFICE), hdr_layout([dict(DEL_BTN, roles=[OFFICE])])), False)
check("S-15: a hidden button grants nothing",
      hdr_denied(user(TECH), hdr_layout([dict(DEL_BTN, hidden=True)])), True)
check("S-15: a header the role may not see grants nothing",
      hdr_denied(user(TECH), hdr_layout([DEL_BTN], visible_to=[OFFICE])), True)
check("header form button: create in the BUTTON's table passes",
      hdr_denied(user(TECH), hdr_layout([FORM_BTN]), ops=ADD, table_id=7), False)
check("S-15: ...in any other table it does not",
      hdr_denied(user(TECH), hdr_layout([FORM_BTN]), ops=ADD, table_id=8), True)
check("owner passes a header with no button? NO -- there is no operation to grant",
      hdr_denied(user(owner=True), hdr_layout([])), True)
check("a section id of ANOTHER table still resolves to nothing", kind_of(9, "sec_1"), None)
check("a body widget still wins over the header fallback",
      denied(user(TECH), [RESTRICTED], widget="w1"), True)

from backend.recordlayout_perms import record_layout_widgets as _rlw   # noqa: E402
check("PDF/scope lookup does NOT get a section header (section_headers off by default)",
      with_layouts([RESTRICTED], lambda: _rlw("t_test", 1, "sec_1")), [])

def _section_without_table_is_refused():
    try:
        with_layouts([RESTRICTED], lambda: _require_widget_op(user(TECH), "x_host", "sec_1", DELETE))
        return False
    except HTTPException as e:
        return e.status_code == 403
check("section id with no recordTableId -> still REFUSED (T1269 intact)",
      _section_without_table_is_refused(), True)

print("%s -- %d failed" % ("FAIL" if FAILS else "PASS", len(FAILS)))
sys.exit(1 if FAILS else 0)
