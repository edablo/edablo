# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_snapshot.py
# Owner-only, on-demand read-only data snapshots for the current tenant's app.
#   GET    /api/snapshots/         -> list snapshots (newest first)
#   POST   /api/snapshots/create   -> create a snapshot now {label?}
#   DELETE /api/snapshots/{id}     -> drop a snapshot (schema + registry row);
#          409 snapshot_undo_needed when an open Undo needs it, until the owner
#          repeats it with ?confirm_undo_loss=true
# The owner gate uses the REAL role (permissions.effective_role) so View-As
# never grants snapshot management. Browsing a snapshot is done client-side by
# sending the X-EDABLO-Snapshot header (handled by the middleware in main.py).
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .admin_audit import admin_act, audited_routes   # T2443
from .deps import get_current_user
from .permissions import can_admin_workspace
from . import snapshot_manager as sm
from . import auto_snapshot as autosnap
from .recovery_common import restore_lock
from .undo_progress import AnchorNeeded, refuse_anchor_delete

router = APIRouter(prefix="/api/snapshots", tags=["snapshots"], route_class=audited_routes(
    set_auto_config=admin_act("snapshot.schedule", "interval"),
    create_snapshot=admin_act("snapshot.create", "label"),
    delete_snapshot=admin_act("snapshot.delete"),
))


def _require_workspace(current):
    """T1151: Snapshots is a Workspace surface the DESIGNER capability may
    reach, not owner-only. One predicate for all of them
    (permissions.can_admin_workspace) -- see it for what is deliberately
    NOT on this gate (Users / Roles / API access / Recovery)."""
    if not can_admin_workspace(current):
        raise HTTPException(status_code=403, detail="Workspace access required")


def _actor(current):
    u = current.get("user") or {}
    return u.get("username") or u.get("email") or u.get("name") or ""


class CreateSnapshotRequest(BaseModel):
    label: str = ""


class AutoConfigRequest(BaseModel):
    # T31.2: scheduler cadence for THIS tenant. interval: off|hourly|daily|weekly;
    # retention: how many AUTO snapshots to keep (manual ones are never pruned).
    interval: str = "off"
    retention: int = 10


@router.get("/auto-config")
def get_auto_config(current=Depends(get_current_user)):
    _require_workspace(current)
    return autosnap.get_schedule(current["tenant_id"])


@router.put("/auto-config")
def set_auto_config(req: AutoConfigRequest, current=Depends(get_current_user)):
    _require_workspace(current)
    try:
        return autosnap.set_schedule(current["tenant_id"], req.interval,
                                     req.retention, _actor(current))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("")
@router.get("/")
def list_snapshots(current=Depends(get_current_user)):
    _require_workspace(current)
    return {"list": sm.list_snapshots(current["tenant_id"])}


@router.post("/create")
def create_snapshot(req: CreateSnapshotRequest, current=Depends(get_current_user)):
    """Returns as soon as the row exists (status='creating'); the copy runs in
    a thread and the client watches the list (T1046 S2). Validation that the
    tenant has a base still happens here, so a real mistake is still a 400 and
    not a job that fails out of sight."""
    _require_workspace(current)
    try:
        snap = sm.start_snapshot(current["tenant_id"], req.label, _actor(current))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return snap


@router.delete("/{snap_id}")
def delete_snapshot(snap_id: int, confirm_undo_loss: bool = False, current=Depends(get_current_user)):
    _require_workspace(current)
    try:
        # T2459: not under a running restore or Undo (RestoreBusy is a ValueError),
        # and the snapshot an Undo depends on only by the owner, who first has to
        # say that this Undo may go (T2466).
        with restore_lock(current["tenant_id"]):
            refuse_anchor_delete(current["tenant_id"], snap_id, current, confirmed=confirm_undo_loss)
            ok = sm.delete_snapshot(current["tenant_id"], snap_id)
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except AnchorNeeded as e:
        raise HTTPException(status_code=409, detail={
            "code": "snapshot_undo_needed",
            "params": {"restore_id": e.restore_id, "at": e.at, "message": str(e)}})
    except ValueError as e:
        # copy still running — 409, not 400: nothing about the request is wrong
        raise HTTPException(status_code=409, detail=str(e))
    if not ok:
        raise HTTPException(status_code=404, detail="Snapshot not found")
    return {"ok": True}
