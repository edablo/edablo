#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_t2416_designer_builds.py -- a designer builds like the owner (T2416).

the maintainer 2026-12-16: a designer SEES ALL DATA and builds everything; the owner alone
keeps users and roles, billing and plan, issuing tokens, security settings and
deleting the company. This pins both halves on the real principal shape
deps.get_current_user hands the routers ({'user': {...}, 'session': {...},
'tenant_id': ...}), with no DB:

  1. permissions_common.can_build / require_build -- the ONE builder gate.
  2. gate_roles: a designer is judged as the owner by the data gates; in View-As
     both owner and designer are judged as the preview; flag taken -> narrowed
     at once (the session's view_as is ignored too).
  3. The owner-only gates did not open: require_owner refuses a designer.
  4. field_meta: a designer writes every key except roleAccess/editRoles/addRoles.
  5. The "is this a preview" readers (AI chat, stat filter) still answer False for
     a designer working as himself -- gate_roles != effective_roles is no longer
     the preview test.
  6. /me mirrors the same sets (roles carry 'owner' for a designer, view_as only
     for a builder).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from fastapi import HTTPException  # noqa: E402

from backend import permissions_common as PC  # noqa: E402

PASS = FAIL = 0


def chk(label, got, want):
    global PASS, FAIL
    if got == want:
        PASS += 1
        print("PASS  " + label)
    else:
        FAIL += 1
        print(f"FAIL  {label}  got {got!r} want {want!r}")


def cur(roles, view_as=None, **caps):
    return {"tenant_id": "sandbox",
            "user": {"roles": list(roles), "role": roles[-1] if roles else None, **caps},
            "session": {"login": "x@y.z", "view_as": view_as}}


def refused(fn, *a):
    try:
        fn(*a)
    except HTTPException as e:
        return e.status_code
    return None


OWNER = cur(["owner"])
DESIGNER = cur(["role1"], designer=True)
DESIGNER_MULTI = cur(["role1", "role3"], designer=True)
DEVELOPER = cur(["role2"], developer=True)
PLAIN = cur(["role1"])
DESIGNER_AS_R2 = cur(["role1"], view_as=["role2"], designer=True)
OWNER_AS_R2 = cur(["owner"], view_as=["role2"])
FLAG_TAKEN = cur(["role1"], view_as=["role2"])         # was a designer, flag removed, stale view_as

print("\n[1] can_build / require_build")
chk("owner builds", PC.can_build(OWNER), True)
chk("designer builds", PC.can_build(DESIGNER), True)
chk("developer (implies designer) builds", PC.can_build(DEVELOPER), True)
chk("plain role does not build", PC.can_build(PLAIN), False)
chk("flag taken -> does not build", PC.can_build(FLAG_TAKEN), False)
chk("require_build refuses a plain role with 403", refused(PC.require_build, PLAIN), 403)
chk("require_build lets a designer through", refused(PC.require_build, DESIGNER), None)

print("\n[2] gate_roles: designer sees all data; View-As narrows; flag taken narrows")
chk("owner -> {owner}", PC.gate_roles(OWNER), {"owner"})
chk("designer -> his roles + owner", PC.gate_roles(DESIGNER), {"role1", "owner"})
chk("designer with several roles -> all + owner", PC.gate_roles(DESIGNER_MULTI), {"role1", "role3", "owner"})
chk("designer in View-As role2 -> {role2}", PC.gate_roles(DESIGNER_AS_R2), {"role2"})
chk("owner in View-As role2 -> {role2} (unchanged)", PC.gate_roles(OWNER_AS_R2), {"role2"})
chk("plain role -> its roles only", PC.gate_roles(PLAIN), {"role1"})
chk("flag taken, stale view_as ignored -> {role1}", PC.gate_roles(FLAG_TAKEN), {"role1"})
chk("designer previewing 'owner' -> not a preview", PC.gate_roles(cur(["role1"], ["owner"], designer=True)), {"role1", "owner"})
chk("effective_roles never widened (admin gates)", PC.effective_roles(DESIGNER), {"role1"})
chk("data gate can_access_widget: ownerOnly widget open to designer",
    PC.can_access_widget(PC.gate_roles(DESIGNER), {"ownerOnly": True}), True)
chk("...closed to designer in View-As role2",
    PC.can_access_widget(PC.gate_roles(DESIGNER_AS_R2), {"ownerOnly": True}), False)

print("\n[3] owner-only stays owner-only")
chk("require_owner refuses a designer", refused(PC.require_owner, DESIGNER), 403)
chk("require_owner refuses a developer", refused(PC.require_owner, DEVELOPER), 403)
chk("require_owner lets the owner through", refused(PC.require_owner, OWNER), None)

print("\n[4] view_as_preview: the one preview reading")
chk("owner not previewing -> empty", PC.view_as_preview(OWNER), set())
chk("designer not previewing -> empty", PC.view_as_preview(DESIGNER), set())
chk("designer previewing -> the slots", PC.view_as_preview(DESIGNER_AS_R2), {"role2"})
chk("plain role cannot preview", PC.view_as_preview(cur(["role1"], ["role2"])), set())

print("\n[5] preview readers answer as before for a designer working as himself")
from backend import router_ai_chat as AIC  # noqa: E402
chk("AI chat: designer not previewing", AIC.previewing(DESIGNER), False)
chk("AI chat: designer previewing", AIC.previewing(DESIGNER_AS_R2), True)
chk("AI chat: owner previewing", AIC.previewing(OWNER_AS_R2), True)
from backend import stat_filter_gate as SFG  # noqa: E402
chk("stat filter: designer at work in draft",
    SFG._designing(dict(DESIGNER, **{PC.READ_DRAFT_KEY: True})), True)
chk("stat filter: designer in View-As is not 'designing'",
    SFG._designing(dict(DESIGNER_AS_R2, **{PC.READ_DRAFT_KEY: True})), False)

print("\n[6] field_meta: the role keys stay with the owner")
from backend import router_recordform as RF  # noqa: E402
OLD = {"field_1": {"displayLabel": "A", "roleAccess": ["role1"]}}
for label, new, want in [
    ("label + required + default", {"field_1": {"displayLabel": "B", "required": True, "defaultValue": "x",
                                                "roleAccess": ["role1"]}}, []),
    ("roleAccess widened", {"field_1": {"displayLabel": "A", "roleAccess": ["role1", "role2"]}}, ["roleAccess"]),
    ("editRoles set", {"field_1": {"displayLabel": "A", "roleAccess": ["role1"], "editRoles": ["role2"]}}, ["editRoles"]),
    ("addRoles set on a new field", {**OLD, "field_2": {"addRoles": ["role1"]}}, ["addRoles"]),
    ("roleAccess removed", {"field_1": {"displayLabel": "A"}}, ["roleAccess"]),
]:
    touched = RF._designer_fm_diff(new, OLD)
    chk("designer field_meta: " + label, sorted(touched & (RF._OWNER_ONLY_FM_KEYS | {"*"})), want)

print("\n[7] /me derivation mirrors gate_roles")
import inspect  # noqa: E402
from backend import router_auth as RA  # noqa: E402
src = inspect.getsource(RA.me)
chk("/me reads view_as through view_as_preview", "_vap(ctx)" in src, True)
chk("/me adds 'owner' to roles from gate_roles", '"owner" not in _gate_roles(ctx)' in src, True)
from backend import router_system as RS  # noqa: E402
chk("View-As endpoint gated on can_build", "can_build(current)" in inspect.getsource(RS._apply_view_as), True)

print(f"\n{PASS} passed, {FAIL} failed")
sys.exit(1 if FAIL else 0)
