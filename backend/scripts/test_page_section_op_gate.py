# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_page_section_op_gate.py -- T1960.
#
# A button on a PAGE section header (v3 canvas) writes with the SECTION id as its
# widget id. The per-operation write gate (_require_widget_op, T1269) looked that
# id up among section BODIES only, resolved nothing and refused the write as
# anonymous: "Dodaj fakturę" on pg_102545 -> POST /api/record-forms/861/submit
# ?pageId=pg_102545&widgetId=sec_msr8qhu88kt -> 403 "This request does not say
# which widget it comes from" (beta, 2026-10-21). The record-layout twin of this
# was T1958.
#
# Two directions, both measured below:
#   - the section header must RESOLVE for the write gate;
#   - it must NOT resolve in resolve_op_context, which also answers export/pivot,
#     where a widget without a table or filters would mean "the whole table".
#
# Roles are opaque slots (T65): use role1/role2, never names.
#
# Run: python3 backend/scripts/test_page_section_op_gate.py   (from the repo root)
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from fastapi import HTTPException            # noqa: E402
from backend import permissions as P         # noqa: E402
from backend.baserow_rows_common import _require_widget_op   # noqa: E402

ADD = [("allowAddRow", "allowAdd"), ("allowCreateRecord", "allowAdd")]
FAILS = []


def check(name, got, want):
    if got == want:
        print("  ok   %s" % name)
    else:
        print("  FAIL %s -- got %r, want %r" % (name, got, want))
        FAILS.append(name)


def user(*roles, designer=False):
    return {"tenant_id": "t_test", "_designer": designer, "user": {"roles": list(roles)}}


def page(section_id="sec_a", body_cfg=None, buttons=None, header=None, view=None):
    hdr = {"title": "Faktury", "buttons": [{"buttonId": "b1", "label": "Add",
           "action": {"kind": "form", "tableId": "861", "formId": "fm_1"}}] if buttons is None else buttons}
    hdr.update(header or {})
    v = {"id": "v1", "sections": [{
        "id": section_id,
        "header": hdr,
        "body": {"kind": "composer", "layout": [
            {"id": "w_t", "type": "table", "config": dict(body_cfg or {"tableId": "861"})}]},
    }]}
    v.update(view or {})
    return {"pageId": "pg_1", "_v": 3, "views": [v]}


LIVE = {"pg_1": page()}
DRAFT = {"pg_1": page()}


def fake_load(page_id, tenant_id=None, namespace=None):
    src = DRAFT if namespace and "draft" in str(namespace) else LIVE
    return src.get(page_id)


P._load_page_config = fake_load
P.can_design = lambda current: bool((current or {}).get("_designer"))
P.interface_namespace = lambda current, draft=False: "draft" if draft else "live"


NAV_SHUT = set()   # page ids the sidebar shuts for a non-owner (stands in for full_config.json)


def fake_nav_blocked(current, page_id):
    return str(page_id) in NAV_SHUT and "owner" not in P.gate_roles(current)


import backend.table_reach as TR   # noqa: E402
TR.nav_page_blocked = fake_nav_blocked


def refused(u, page_id, widget_id, ops=ADD, table_id="861"):
    try:
        _require_widget_op(u, page_id, widget_id, ops, table_id=table_id)
        return None
    except HTTPException as e:
        return e.status_code


DELETE = [("allowDelete", None)]

print("T1960 -- page section-header buttons and the write gate")
check("section header form button: create in the button's table passes",
      refused(user("role1"), "pg_1", "sec_a"), None)
check("section id on ANOTHER page is still refused", refused(user("role1"), "pg_2", "sec_a"), 403)
check("unknown id on the right page is still refused", refused(user("role1"), "pg_1", "sec_zzz"), 403)
check("section id with no page is still refused (T1269 intact)", refused(user("role1"), None, "sec_a"), 403)

LIVE["pg_1"] = page(body_cfg={"tableId": "861", "allowAddPerms": {"visibleTo": ["role2"]}})
check("a body widget's own restriction still wins over the header",
      refused(user("role1"), "pg_1", "w_t"), 403)
LIVE["pg_1"] = page()

check("resolve_op_context does NOT resolve a section id (export/pivot not widened)",
      P.resolve_op_context(user("role1"), "pg_1", "sec_a"), (None, None))

# ── T2147 (audit 2026-11-04, S-15): the header is not a blank cheque ─────────
# The first check of this file used to read "section header write passes (no
# <op>Perms on a header)". A header has no operation of its own, so judged as a
# widget it allowed EVERY op: a role with Add removed from every widget of a
# page sent the section id instead. Each case below was a pass before the fix.
print("T2147 S-15 -- a section id does not buy an operation")
LIVE["pg_1"] = page(buttons=[])
check("S-15: a header with NO button grants nothing", refused(user("role1"), "pg_1", "sec_a"), 403)
LIVE["pg_1"] = page()
check("S-15: the form button does not buy a DELETE", refused(user("role1"), "pg_1", "sec_a", ops=DELETE), 403)
check("S-15: nor a create in ANOTHER table", refused(user("role1"), "pg_1", "sec_a", table_id="999"), 403)
check("S-15: a caller that names no table is granted nothing",
      refused(user("role1"), "pg_1", "sec_a", table_id=None), 403)
LIVE["pg_1"] = page(buttons=[{"buttonId": "b1", "roles": ["role2"],
                              "action": {"kind": "form", "tableId": "861"}}])
check("S-15: a button the role may not press grants nothing", refused(user("role1"), "pg_1", "sec_a"), 403)
check("...the listed role passes (control)", refused(user("role2"), "pg_1", "sec_a"), None)
LIVE["pg_1"] = page(buttons=[{"buttonId": "b1", "hidden": True,
                              "action": {"kind": "form", "tableId": "861"}}])
check("S-15: a hidden button grants nothing", refused(user("role1"), "pg_1", "sec_a"), 403)
LIVE["pg_1"] = page(buttons=[{"buttonId": "b1", "action": {"kind": "url", "url": "https://x"}}])
check("S-15: a url button grants no write", refused(user("role1"), "pg_1", "sec_a"), 403)

print("T2147 S-15 -- the visibility gates a body widget already passes")
LIVE["pg_1"] = page(header={"visibleTo": ["role2"]})
check("S-15: section header not visible to the role -> refused", refused(user("role1"), "pg_1", "sec_a"), 403)
check("...visible to the listed role (control)", refused(user("role2"), "pg_1", "sec_a"), None)
check("S-15: is_widget_accessible understands a section id (was: unknown -> allow)",
      P.is_widget_accessible(user("role1"), "pg_1", "sec_a"), False)
check("...and allows the listed role", P.is_widget_accessible(user("role2"), "pg_1", "sec_a"), True)
LIVE["pg_1"] = page(header={"ownerOnly": True})
check("S-15: ownerOnly header -> refused", refused(user("role1"), "pg_1", "sec_a"), 403)
LIVE["pg_1"] = page(view={"visibleTo": ["role2"]})
check("S-15: page VIEW not visible to the role -> refused", refused(user("role1"), "pg_1", "sec_a"), 403)
check("S-15: ...is_widget_accessible agrees", P.is_widget_accessible(user("role1"), "pg_1", "sec_a"), False)
LIVE["pg_1"] = page(view={"roles": ["role2"]})
check("S-15: pre-T861 `roles` spelling of the view allowlist bites too",
      refused(user("role1"), "pg_1", "sec_a"), 403)
LIVE["pg_1"] = page()
NAV_SHUT.add("pg_1")
check("S-15: page shut by the sidebar -> refused", refused(user("role1"), "pg_1", "sec_a"), 403)
NAV_SHUT.clear()
check("...sidebar open again (control)", refused(user("role1"), "pg_1", "sec_a"), None)

print("draft")
LIVE.pop("pg_1")
check("draft-only section resolves for a designer", refused(user("role1", designer=True), "pg_1", "sec_a"), None)
check("draft-only section is refused for a non-designer", refused(user("role1"), "pg_1", "sec_a"), 403)
LIVE["pg_1"] = page(buttons=[])
check("a button added in DRAFT to a published section works for a designer",
      refused(user("role1", designer=True), "pg_1", "sec_a"), None)
check("...and not for a non-designer (live has no such button)",
      refused(user("role1"), "pg_1", "sec_a"), 403)

print("%s -- %d failed" % ("FAIL" if FAILS else "PASS", len(FAILS)))
sys.exit(1 if FAILS else 0)
