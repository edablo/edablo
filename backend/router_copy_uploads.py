# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2436 stage 3 -- /api/copy-uploads: put a copy back. Owner only, never with a token.

The copy arrives in parts (PART bytes, raw body) already opened by the browser: the private
key does not come here. Nothing in the company changes before POST /{id}/start.
"""
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from . import copy_import_job as job
from .admin_audit import admin_act, audited_routes
from .copy_package import CopyError
from .copy_restore_text import detail
from .copy_store import CopyBusy
from .deps import get_current_user
from .router_copies import _not_demo, _owner

router = APIRouter(prefix="/api/copy-uploads", tags=["copies"], route_class=audited_routes(
    begin=None, part=None, check=None, recheck=None, cancel=None,       # nothing changes in the company yet
    start=admin_act("copy.upload", "backup"),
    undo=admin_act("copy.upload_undo"),
))


class BeginRequest(BaseModel):
    size: int


class StartRequest(BaseModel):
    backup: bool = True
    confirmed: bool = False


def _do(fn, *args):
    try:
        return fn(*args)
    except LookupError as e:
        raise HTTPException(404, detail(str(e)))
    except CopyBusy as e:
        raise HTTPException(409, detail(str(e)))
    except PermissionError as e:
        raise HTTPException(428, str(e))
    except (CopyError, ValueError) as e:
        raise HTTPException(400, str(e))


@router.get("")
def latest(current=Depends(get_current_user)):
    tenant_id, _ = _owner(current)
    return {"upload": job.latest(tenant_id), "part": job.PART}


@router.post("")
def begin(req: BeginRequest, current=Depends(get_current_user)):
    tenant_id, login = _owner(current)
    _not_demo(current)
    from .tenant_paths import tenant_data_root
    return {"id": _do(job.begin, tenant_id, login, tenant_data_root(tenant_id), req.size), "part": job.PART}


@router.put("/{upload_id}/part")
async def part(upload_id: int, request: Request, offset: int = 0, name: str | None = None,
               current=Depends(get_current_user)):
    from .router_files import capped_body
    tenant_id, _ = _owner(current)
    _not_demo(current)
    data = await capped_body(request, job.PART)
    await run_in_threadpool(_do, job.put_part, tenant_id, upload_id, offset, data, name)
    return {"ok": True}


@router.post("/{upload_id}/check")
def check(upload_id: int, req: BeginRequest, current=Depends(get_current_user)):
    tenant_id, _ = _owner(current)
    _not_demo(current)
    _do(job.check, tenant_id, upload_id, req.size)
    return {"ok": True}


@router.post("/{upload_id}/recheck")
def recheck(upload_id: int, current=Depends(get_current_user)):
    """Which attachments are still missing, after some were sent apart."""
    tenant_id, _ = _owner(current)
    _not_demo(current)
    return {"missing": _do(job.still_missing, tenant_id, upload_id)}


@router.post("/{upload_id}/start")
def start(upload_id: int, req: StartRequest, current=Depends(get_current_user)):
    tenant_id, _ = _owner(current)
    _not_demo(current)
    _do(job.start, tenant_id, upload_id, req.backup, req.confirmed)
    return {"ok": True}


@router.post("/{upload_id}/undo")
def undo(upload_id: int, current=Depends(get_current_user)):
    tenant_id, _ = _owner(current)
    _not_demo(current)
    _do(job.undo, tenant_id, upload_id)
    return {"ok": True}


@router.delete("/{upload_id}")
def cancel(upload_id: int, current=Depends(get_current_user)):
    tenant_id, _ = _owner(current)
    _not_demo(current)
    _do(job.cancel, tenant_id, upload_id)
    return {"ok": True}
