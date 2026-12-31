# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2735 -- how often an owner may copy a whole database and send invitation mails.
Counted in memory, per process, like the other limits (limits.py)."""
from fastapi import HTTPException

from .limits import RateLimiter

CLONES = RateLimiter("database copies", 10, 86400)
_INVITES_TO_ONE = RateLimiter("invitations to one address", 10, 3600)
_INVITES = RateLimiter("invitations of one workspace", 300, 3600)   # far above inviting a whole company at once


def require_invite(tenant_id, email):
    """429 when this address, or this workspace, was sent too many invitations in an hour."""
    _INVITES_TO_ONE.require((str(tenant_id), str(email or "").strip().lower()),
                            "Too many invitations to this address. Try again in an hour.")
    _INVITES.require(str(tenant_id), "Too many invitations in one hour. Try again later.")


def refuse_control_base(tenant_id, app_id):
    """403 for a copy of the base that holds the registry."""
    from .tenant_manager import get_tenant, is_management_tenant
    if is_management_tenant(tenant_id) and str((get_tenant(tenant_id) or {}).get("baserow_app_id")) == str(app_id):
        raise HTTPException(403, "This database is managed by edablo and cannot be duplicated.")
