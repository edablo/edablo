# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_usage.py -- T723 S8: the customer's own Usage page.
#   GET /api/usage -> this tenant's plan, its effective limits and the latest
#                     measurement, as "used of allotted" meters.
#
# Same numbers the operator's Monitoring page and the 80/100% alerts read
# (tenant_manager._load_tenants: plan_limits overlay + usage_* of registry 935),
# so the customer and the operator can never see two different answers. Only
# the CURRENT tenant's own counters -- no other tenant crosses this endpoint,
# and nothing here is business data (T83 line).
#
# Owner gate on the REAL role: plan and limits are the commercial side of the
# workspace, the same side as Users and API access.
from fastapi import APIRouter, Depends

from .deps import get_current_user
from .permissions_common import require_owner
from .tenant_manager import get_tenant
from . import usage_alerts

router = APIRouter(tags=["usage"])


@router.get("/api/usage")
def my_usage(current=Depends(get_current_user)):
    require_owner(current)
    t = get_tenant(current["tenant_id"]) or {}
    usage = t.get("usage") or {}
    limits = t.get("limits") or {}
    return {
        "plan": t.get("plan"),
        "measured_at": usage.get("measured_at"),
        "included_users": limits.get("included_users"),
        "meters": usage_alerts.meters(usage, limits),
    }
