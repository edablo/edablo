# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2139 -- owner-only HTTP surface over the table-level role visibility.

GET  /api/table-access              every table's role list + the role vocabulary
                                    (one call feeds both the per-table dialog and
                                    the "who sees what" overview)
PUT  /api/table-access/{table_id}   {"roles": ["role8", ...]} -- [] = everyone

Owner-only on the REAL role (require_owner): the list IS the access rule, and a
role that could read it could read which tables exist behind it.
"""
from fastapi import APIRouter, Body, Depends, HTTPException

from .admin_audit import audited_routes   # T2443
from .audit import _actor
from .deps import get_current_user
from .permissions_common import require_owner
from .roles_pool import ROLE_POOL, active_slots
from .table_access import TableAccessUnreadable, load, set_table_roles
from .tenant_context import require_table_in_tenant
from .tenant_settings import load_tenant_roles

router = APIRouter(route_class=audited_routes(
    put_table_access=None,   # T2256: set_table_roles writes before -> after itself
))


def _payload(tenant_id) -> dict:
    cfg = load_tenant_roles(tenant_id)
    return {
        "tables": {str(tid): roles for tid, roles in sorted(load(tenant_id).items())},
        "roles": [r for r in active_slots(cfg) if r != "owner"],
        "roleLabels": {slot: (cfg.get(slot) or {}).get("label") or slot for slot in ROLE_POOL},
    }


@router.get("/api/table-access")
def get_table_access(current=Depends(get_current_user)):
    require_owner(current)
    try:
        return _payload(current.get("tenant_id"))
    except TableAccessUnreadable as exc:
        raise HTTPException(503, "table_access.json exists but could not be read: %s"
                            % type(exc.__cause__ or exc).__name__)


@router.put("/api/table-access/{table_id}")
def put_table_access(table_id: str, body: dict = Body(...), current=Depends(get_current_user)):
    require_owner(current)
    try:
        tid = int(table_id)
    except (TypeError, ValueError):
        raise HTTPException(404, "Table not found")
    tenant_id = current.get("tenant_id")
    require_table_in_tenant(tid, tenant_id)
    roles = body.get("roles")
    if not isinstance(roles, list):
        raise HTTPException(422, "roles must be a list of role slots ([] = everyone)")
    unknown = [r for r in roles if not (isinstance(r, str) and r.strip().lower() in ROLE_POOL)]
    if unknown:
        raise HTTPException(422, "unknown role slot(s): %s" % ", ".join(map(str, unknown)))
    from .pat_inverse_guard import guard_table_access   # T2562: a token only through its proposal
    guard_table_access(current, tid, roles)
    try:
        set_table_roles(tenant_id, tid, roles, _actor(current))
    except TableAccessUnreadable as exc:
        # Refuse to overwrite a file we cannot read: the write would drop every
        # other table's restriction along with it.
        raise HTTPException(503, "table_access.json exists but could not be read: %s"
                            % type(exc.__cause__ or exc).__name__)
    return _payload(tenant_id)
