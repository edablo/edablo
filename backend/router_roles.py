# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_roles.py — T65 per-tenant role config (opaque slots).
#
# GET  /api/roles   any authenticated user: the tenant's role config (the full
#                   owner+role1..role20 map of {label,active,order} + the ordered
#                   active slot ids). Drives every role picker + the badge labels.
# PUT  /api/roles   owner-only: rename / (de)activate / reorder slots.
#                   Body is a partial { "roles": { "role1": {"label": "...",
#                   "active": true, "order": 3}, ... } } patch —
#                   `order` (T879) is the owner-set display position, cosmetic and
#                   app-wide; owner is pinned first and ignores it. Merged field-by-field
#                   onto the current config, then re-clamped (owner stays
#                   active+locked, the full pool re-filled). View-As is ignored:
#                   editing the role config is an owner concern, gated on the REAL
#                   role (permissions.effective_role). T1107: roles have no colour;
#                   a `color` key in the body is ignored like any unknown key.
#
# Storage lives in tenant_settings.py (settings.json `roles` key); this router is
# a thin owner-gated HTTP surface over load/save_tenant_roles.

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .admin_audit import admin_act, audited_routes   # T2443
from .deps import get_current_user
from .permissions import effective_role
from .tenant_settings import roles_payload, save_tenant_roles

router = APIRouter(route_class=audited_routes(
    put_roles=admin_act("roles.set", "roles"),
))


class RolesUpdate(BaseModel):
    roles: dict   # {slot: {label?, active?, order?}}


@router.get("/roles")
def get_roles(current=Depends(get_current_user)):
    """The caller's own tenant role config. Any authenticated user (the labels
    are needed to render data they can see); editing is owner-only (PUT)."""
    return roles_payload(current.get("tenant_id"))


@router.put("/roles")
def put_roles(req: RolesUpdate, current=Depends(get_current_user)):
    """Owner-only edit of the tenant's role config (REAL role; View-As ignored)."""
    if effective_role(current) != "owner":
        raise HTTPException(403, "Owner only")
    try:
        cfg = save_tenant_roles(current.get("tenant_id"), req.roles)
    except ValueError as e:
        raise HTTPException(422, str(e))
    from .roles_pool import active_slots
    return {"config": cfg, "active": active_slots(cfg)}
