# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2562: GET /api/ai-builder/access -- who sees a table, a page or a widget and why not.

The one route of access_report. Its own file because router_ai_builder is at its size cap."""
from fastapi import APIRouter, Depends, HTTPException

from .access_report import NotFound, report
from .deps import get_current_user
from .permissions_common import FieldMetaUnreadable, refuse_unreadable, require_owner
from .router_ai_builder import _require, _tenant

router = APIRouter(prefix="/api/ai-builder", tags=["ai-builder"])


@router.get("/access")
def access(table: int = None, page: str = "", widget: str = "", role: str = "",
           current=Depends(get_current_user)):
    """T2562: which roles see a table, a page or a widget, and the reason when one does
    not. Owner only: rights of roles are the owner's (T2416). Counts of people, never names."""
    _require(current)
    require_owner(current)
    if widget and not page:
        raise HTTPException(422, "widget needs page: the page the widget is on")
    try:
        return report(_tenant(current), table=table, page=page.strip(), widget=widget.strip(), role=role)
    except NotFound as exc:
        raise HTTPException(404, str(exc))
    except FieldMetaUnreadable:
        refuse_unreadable("router_ai_builder.access", tenant=str(_tenant(current)))
