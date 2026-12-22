# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_builder.py -- T2069 (AI Builder A): the strict check, callable.
#
#   GET  /api/builder/kinds              what the contract describes, + not covered
#   POST /api/builder/validate {kind, config}
#        -> {ok, errors, kind}            nothing is written, ever
#
# The ONE place an AI-generated config is checked before anything stores it:
# the client connector (D) and the in-panel assistant (G) call this, then make
# their own write through the route that already exists for that structure and
# already checks the caller's permission to write it. Keeping the check a
# separate, write-free call is what lets a human look at the verdict in the
# preview first, and what lets the designer's own save path stay EXACTLY as it
# was (lenient, T2069 item 2): router_pageconfig never calls this.
#
# WHO MAY CALL: owner and designer only (T2426; it was any signed-in user until
# 2026-12-17). The checks read the DRAFT interface (page_exists, stored_page,
# page_in_draft_menu), which an ordinary role must not be able to probe. The
# answer is still computed against what THIS caller can see -- tables of their
# tenant only, fields their role may read only -- so the same config can be
# accepted for the owner and refused for a designer working as a role.

import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Any

from . import builder_schema
from .deps import get_current_user
from .permissions import can_design
from .proposal import LiveContext, OpError, validate_proposal_semantic   # T2071

router = APIRouter(prefix="/api/builder", tags=["builder"])


def _require_designer(current):
    if not can_design(current):
        raise HTTPException(status_code=403, detail="Designer access required")

_MAX_CONFIG_BYTES = 512 * 1024


class ValidateReq(BaseModel):
    kind: str
    config: Any = None


@router.post("/proposal/validate")
def validate_proposal_route(body: dict, current=Depends(get_current_user)):
    """T2071 item 9: a whole Proposal, checked against THIS tenant and THIS
    caller before anyone executes it -- allowlist, then the semantic rules
    (table in tenant, field visible to the role, page exists / does not, the
    T2069 structure contract on every stored config). Writes NOTHING, like
    /validate above. One bad op refuses the whole proposal: the answer is
    422 with every reason, never a trimmed proposal. The MCP connector (D)
    calls this before it shows a proposal; the in-panel assistant (G) will.
    200 -> {ok: true, proposal: <normalised>} is what the client should apply."""
    _require_designer(current)
    if len(json.dumps(body, default=str)) > _MAX_CONFIG_BYTES:
        raise HTTPException(status_code=413, detail="Proposal larger than 512 KB")
    try:
        norm = validate_proposal_semantic(body, LiveContext(current))
    except OpError as e:
        msg = str(e)
        reasons = [r[2:] for r in msg.split("\n") if r.startswith("- ")] or [msg]
        raise HTTPException(status_code=422, detail={
            "error": "proposal_rejected", "reasons": reasons, "applied": 0})
    return {"ok": True, "proposal": norm}


@router.get("/kinds")
def kinds(current=Depends(get_current_user)):
    _require_designer(current)
    return {"widgets": builder_schema.widget_kinds(),
            "structures": builder_schema.structure_kinds(),
            "notCovered": builder_schema.not_covered()}


@router.post("/validate")
def validate(req: ValidateReq, current=Depends(get_current_user)):
    _require_designer(current)
    kind = str(req.kind or "").strip()
    if kind not in builder_schema.kinds():
        raise HTTPException(status_code=400, detail="Unknown kind %r; known: %s"
                            % (kind, ", ".join(builder_schema.kinds())))
    if len(json.dumps(req.config, default=str)) > _MAX_CONFIG_BYTES:
        raise HTTPException(status_code=413, detail="Config larger than 512 KB")
    # The tenant boundary and the role strip happen INSIDE build_catalog: a table
    # outside the tenant is simply absent, so the verdict says "does not exist in
    # this tenant" -- the same answer require_table_in_tenant's 404 gives.
    catalog = builder_schema.build_catalog(current, builder_schema.table_ids_in(kind, req.config))
    result = builder_schema.validate_strict(kind, req.config, catalog)
    result["kind"] = kind
    return result
