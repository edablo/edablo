# SPDX-License-Identifier: AGPL-3.0-or-later
"""T694/T1149: /api/issues -- "what is broken in this tenant, and where".

Thin gate over health_scan.py.

  GET /api/issues -> every issue in the tenant, with names, optionally narrowed
                     to one table or one domain.

ONE endpoint, ONE bar: `can_design(current) or can_browse_raw(current)` --
literally the audience the maintainer named on 2026-08-24, "owner + designer, nobody
else", and byte-for-byte what the client gate in useFieldIssues admits.

T694/S1 shipped two endpoints with two bars -- a counts-only `/summary` behind
raw-browse and a named-detail `/api/issues` behind owner -- to serve a reader
below owner without leaking field names. T1149 retired the split once the
audience excluded that reader entirely.

WHY THE GATE IS AN EXPLICIT OR, AND WHY IT STAYS ONE (updated T1568).
When this was written, can_browse_raw was `owner OR a role listed in the tenant's
raw_data_roles` -- the pre-capability model -- while the client gated the same
Raw Data surface on `canDesign`. Gating this endpoint on raw-browse alone would
then have been a no-op on a tenant with empty raw_data_roles and a LEAK on one
listing a business role. T1151 closed that divergence by moving can_browse_raw
onto `owner OR designer`, keeping the role list additively; T1568 removed the
list too, so can_browse_raw is now exactly `owner OR designer` and the second
half of the OR below fully implies the first.

The OR is kept anyway, deliberately, and the redundancy is now total rather than
partial -- which changes nothing about why it is here. It spells out the audience
the maintainer named -- owner AND designer -- at the call site, so the day someone narrows
can_browse_raw again this endpoint keeps admitting the designer instead of quietly
following. A gate that states its own audience cannot be changed by accident from
another file. Do not "simplify" it away because the two sides agree today: they
agree by decision, not by construction.

Route prefix is /api/issues rather than /api/health/* on purpose: /api/health is
the liveness probe DbHealthContext polls every few seconds, and overloading that
path with config diagnostics would confuse both readers and log filters. It also
avoids the analytics-shaped segments (stat/track/telemetry/collect) that content
blockers answer with a silent 204 -- see the Key learnings note in INSTRUKCJA.md.
"""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse

from .deps import get_current_user
from .permissions import can_design
from .tenant_settings import can_browse_raw
from .tenant_context import require_table_in_tenant
from . import health_scan

router = APIRouter()


@router.get("/api/issues")
def issues_list(table_id: Optional[int] = None,
                domain: Optional[str] = None,
                refresh: int = 0,
                current=Depends(get_current_user)):
    """Issue detail, optionally narrowed to one table or one domain. The scan is
    already scoped to the tenant's own bases, so the filters can only ever
    narrow -- require_table_in_tenant stays as the usual explicit 404 for a
    table id from another tenant.

    `refresh=1` bypasses the short in-process memo. Every client-side consumer
    passes it after a schema mutation, because the 30 s memo would otherwise
    answer with the pre-repair truth while the user stares at the field."""
    if not (can_design(current) or can_browse_raw(current)):
        raise HTTPException(403, "Designer access required")
    if table_id is not None:
        require_table_in_tenant(table_id, current["tenant_id"])

    issues = health_scan.scan_tenant(current["tenant_id"], force=bool(refresh))
    if table_id is not None:
        issues = [i for i in issues if i["table_id"] == table_id]
    if domain:
        issues = [i for i in issues if i.get("domain") == domain]

    return JSONResponse({"issues": issues, "total": len(issues)})
