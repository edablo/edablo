# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_system.py
# GET /panel/build-status  - is a frontend build in progress (building page)
# GET /panel/set-view-as   - the owner's View-As preview of their own tenant

from fastapi import APIRouter, Request, Depends, HTTPException
from fastapi.responses import JSONResponse
from .deps import get_current_user
from .build_flag import is_building

router = APIRouter()


@router.get("/panel/build-status")
def build_status():
    """Is a frontend build in progress? Unauthenticated: the building page polls it.
    An expired flag (build_flag.is_building) counts as "not building", so the page
    reloads into the working panel instead of polling forever."""
    return JSONResponse({"building": is_building()})


def _view_as_from_get(roles: str = "", role: str = "", request: Request = None, current = Depends(get_current_user)):
    """T2410: the GET form changed the session, so a link or an <img> on any other
    site could switch the owner into another role's view (SameSite=Lax sends the
    cookie on a top-level GET). It stays for tabs opened before this release, but
    only for a request the browser itself marks as coming from our own page."""
    site = (request.headers.get("sec-fetch-site") or "").lower() if request is not None else ""
    if site and site != "same-origin":
        raise HTTPException(status_code=403, detail="Use the panel to switch the preview.")
    return _apply_view_as(roles, role, current)


router.add_api_route("/panel/set-view-as", _view_as_from_get, methods=["GET"])


@router.post("/panel/set-view-as")
def set_view_as(body: dict = None, current = Depends(get_current_user)):
    """T2410: the same switch as a POST -- SameSite=Lax keeps the cookie off a
    cross-site POST, so only our own page can make it. Body {roles: [slot, ...]}."""
    roles = (body or {}).get("roles") or []
    roles = [roles] if isinstance(roles, str) else roles
    if not isinstance(roles, list) or len(roles) > 40:
        raise HTTPException(status_code=422, detail="roles must be a list")
    return _apply_view_as(",".join(str(r) for r in roles), "", current)


def _apply_view_as(roles: str, role: str, current):
    """View-As preview, owner or designer (T2416). `roles` = CSV of role slot ids; empty clears
    the preview (owner mode). `role` = legacy single-role fallback.

    T65 fix: validate against the structural opaque pool (roles_pool.is_pool_role
    = owner|role1..role20), NOT config.ALL_ROLES, which is the stale pre-T65 name
    set (technik/biuro/...). The frontend now sends slot ids, so auth.set_view_as
    -- still filtering by ALL_ROLES inside the frozen auth.py -- would reject
    EVERY slot and silently fall back to owner. So we validate + write the session
    here and bypass auth.set_view_as. Since T1857 the data gates enforce the
    preview (permissions_common.gate_roles: honored solely for a real owner or
    designer, view_as_preview); this endpoint and every admin gate still read the REAL role, so
    the owner can always leave the preview. Owner is the exclusive "everything"
    option (narrows to [])."""
    from .roles_pool import is_pool_role
    import auth
    from .permissions_common import can_build   # T2416: REAL identity; a preview never widens
    if not can_build(current):
        return {"ok": False}
    raw = roles if roles != "" else role
    seen, clean = set(), []
    for r in raw.split(","):
        rr = r.strip().lower()
        if rr and rr != "owner" and is_pool_role(rr) and rr not in seen:
            seen.add(rr)
            clean.append(rr)
    # deps.get_current_user returns the LIVE auth.SESSIONS object by reference;
    # mutate + persist so /me reads the slot set straight back.
    session = current.get("session")
    if session is not None:
        auth.patch_session(session, {"view_as": clean or None})   # T2441 lock; T2457 no stale _pu written back
    return {"ok": True}


@router.get("/api/view-as/users")
def view_as_users(current = Depends(get_current_user)):
    """T2506: whom "Preview as user" can show, for everybody who may build. The list of
    accounts (/api/provision/users) stays the owner's: here only the name and the roles,
    without the address, the last sign-in or 2FA. The preview is then a role set like any
    other, judged by _apply_view_as and gate_roles.

    `roles` is empty for a person without a role: they see nothing of the data, and an
    empty set would mean "everything" to the preview, so the menu does not offer them."""
    from .permissions_common import can_build
    from .roles_pool import is_pool_role
    from .tenant_manager import list_tenant_users
    if not can_build(current):
        raise HTTPException(status_code=403, detail="Owner or designer only")
    out = []
    for u in list_tenant_users(current.get("tenant_id")):
        roles = u.get("roles") or [u.get("role")]
        out.append({"name": u.get("name") or str(u.get("email") or "").split("@")[0],
                    "roles": [x for x in roles if x and is_pool_role(x)]})
    return {"users": out}
