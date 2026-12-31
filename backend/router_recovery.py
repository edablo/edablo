# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_recovery.py  (T71-S1)
# Owner-only self-service restore for the current tenant.
#   GET  /api/recovery/points          -> recovery points available locally
#   GET  /api/recovery/jobs            -> recovery sandboxes / job status
#   POST /api/recovery/open            -> build a sandbox from a point {source, point_id}
#   POST /api/recovery/discard         -> drop a sandbox {snap_schema}
#   GET  /api/recovery/tables          -> tenant tables in a sandbox ?schema=
#   GET  /api/recovery/rows            -> rows for cherry-pick ?schema=&table_id=&limit=&offset=&only=lost|changed
#   GET  /api/recovery/diff            -> sandbox vs live counts ?schema=&table_id= (T71-S2)
#   POST /api/recovery/restore-table   -> replace live table with sandbox version {snap_schema, table_id} (T71-S2)
#   POST /api/recovery/restore-rows    -> bring rows back to live {snap_schema, table_id, row_ids}
#   GET  /api/recovery/schema-diff     -> field-level structure drift ?schema= (T1069-S2)
#   GET  /api/recovery/restore-preview -> what a snapshot restore will do ?schema=&with_data= (T2417)
#   POST /api/recovery/restore-schema  -> structural restore {snap_schema, ack_deletes,
#                                         with_data, confirm_name} (T1069-S3, T2417)
#   GET  /api/recovery/restores        -> recent bring-back ops (for undo)
#   POST /api/recovery/undo            -> undo a bring-back {restore_id}
#   GET  /api/recovery/snapshot-restores -> snapshot restores only, both modes (T2417)
#   POST /api/recovery/snapshot-undo   -> undo one of them, both modes (T2417)
#   GET  /api/recovery/undo-preview    -> what an Undo writes and keeps ?restore_id= (T2417)
#
# The owner gate uses the REAL role (View-As never grants recovery). Every path
# is tenant-scoped; require_table_in_tenant enforces table isolation server-side.
# These endpoints always run against LIVE (main.py middleware bypasses
# /api/recovery), and address the sandbox schema explicitly by name.
import logging
from contextlib import contextmanager

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from .deps import get_current_user
from .pg import PgError
from .permissions_common import require_owner as _require_owner   # T1347: shared owner gate
from . import recovery_manager as rm
from . import recovery_selfhosted as rs
from . import schema_restore as sr
from . import restore_preview as rp
from .recovery_common import RestoreBusy, restore_lock

router = APIRouter(prefix="/api/recovery", tags=["recovery"])
# T2356: what the SNAPSHOTS screen calls (SchemaDiffModal). Same address, no backup
# machinery behind it, so it stays in a self-hosted installation; `router` does not.
snapshot_structure_router = APIRouter(prefix="/api/recovery", tags=["recovery"])
# T2642: how main.py mounts `router`. Recovery is ours on our servers and an OPTION of a
# self-hosted installation (EDABLO_RECOVERY, off when unset): 404 there unless it is on.
GATE = [Depends(rs.require_recovery)]


class OpenRequest(BaseModel):
    source: str = "nightly"
    point_id: str = ""
    # T71-S3: point-in-time source — the exact second to restore to
    # ('YYYY-MM-DDTHH:MM[:SS]', server-local, or full ISO with offset).
    target_time: str | None = None


class DiscardRequest(BaseModel):
    snap_schema: str


class RestoreRowsRequest(BaseModel):
    snap_schema: str
    table_id: int
    row_ids: list[int]


class RestoreTableRequest(BaseModel):
    snap_schema: str
    table_id: int


# T71-S5: full workspace rewind — the SERVER enforces type-to-confirm
# (confirm must equal the tenant id; the UI gate alone is never trusted).
class RestoreTenantRequest(BaseModel):
    snap_schema: str
    confirm: str = ""


class UndoRequest(BaseModel):
    restore_id: int


# T1069-S3: ack_deletes is the list of field ids the confirm dialog named as
# "will be deleted". The server recomputes the diff and refuses a mismatch, so a
# field added between reading the diff and pressing the button can never be
# deleted unannounced.
class RestoreSchemaRequest(BaseModel):
    snap_schema: str
    ack_deletes: list[int] = []
    # T2417: also rewind every row to the point. Owner outside View-As only,
    # with the company name typed; both judged on the server.
    with_data: bool = False
    confirm_name: str = ""


# T2659 (GlitchTip 479): a copy can be closed WHILE it is read -- by its owner in another
# window, or by the clean-up of old copies. The ownership check passes, then the schema is
# gone under the query: undefined table, missing schema, or a relation dropped mid-read.
_GONE_CODES = ("42P01", "3F000", "XX000")


@contextmanager
def _open_copy(tenant_id, snap_schema):
    """404 when the copy vanished under the call. Any other database error stays what it
    is: a missing table in a copy that is still open is OUR defect and must be reported."""
    try:
        yield
    except PgError as e:
        if getattr(e, "pgcode", None) in _GONE_CODES and not rm.copy_is_open(tenant_id, snap_schema):
            raise HTTPException(status_code=404, detail=rm.COPY_GONE) from e
        raise


def _busy(e):
    return HTTPException(status_code=409, detail=str(e))


# T71-S4: what-if edits inside the sandbox (direct SQL into the sandbox
# schema; live untouched — diff/cherry-pick is how an edit travels to live).
class SandboxEditRequest(BaseModel):
    snap_schema: str
    table_id: int
    row_id: int
    values: dict


class SandboxAddRequest(BaseModel):
    snap_schema: str
    table_id: int
    values: dict = {}


class SandboxDeleteRequest(BaseModel):
    snap_schema: str
    table_id: int
    row_ids: list[int]


@router.get("/points")
def points(current=Depends(get_current_user)):
    _require_owner(current)
    # T71-S3: nightly list + the any-second PITR window (the UI shows the
    # date-time picker only when the pgBackRest stack reports available).
    # T1888: points older than this tenant are flagged, and `born` lets the
    # PITR picker start at the later of the window and the tenant's birth.
    born = rm.tenant_born_at(current["tenant_id"])
    out = {"list": rm.list_points(born), "pitr": rm.pitr_window(),
           "born": born.isoformat() if born else None}
    if rs.active():   # T2642: level, disk and warnings of a self-hosted installation
        out["installation"] = rs.status(rs.is_installation_admin(current))
    return out if rs.is_installation_admin(current) else rs.points_for_company(out)      # T2734


@router.get("/pitr-plan")
def pitr_plan(target_time: str = Query(...), current=Depends(get_current_user)):
    # T1973: what opening THIS moment will do before anyone clicks Open -
    # from the server's disk or from the offsite copy, from which backup,
    # how much WAL to replay, how long. Read-only; nothing is restored here.
    _require_owner(current)
    if rs.active() and not rs.keeps_history():
        raise HTTPException(status_code=400, detail="Point-in-time recovery is not switched on in this installation")
    try:
        if rs.active():   # T2642: the worker's own window; no pgBackRest to ask
            return rs.plan(rm._parse_target_time(target_time))
        return rm.pitr_plan(target_time)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/jobs")
def jobs(current=Depends(get_current_user)):
    _require_owner(current)
    found = rm.list_jobs(current["tenant_id"])
    if not rs.is_installation_admin(current):      # T2734
        found = [{**j, "error": rs.without_sizes(j.get("error"))} for j in found]
    return {"list": found}


@router.post("/open")
def open_point(req: OpenRequest, current=Depends(get_current_user)):
    _require_owner(current)
    try:
        return rm.open_point(current["tenant_id"], req.source, req.point_id,
                             current, target_time=req.target_time)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e) if rs.is_installation_admin(current) else rs.without_sizes(str(e)))


@router.post("/discard")
def discard(req: DiscardRequest, current=Depends(get_current_user)):
    _require_owner(current)
    try:
        ok = rm.discard(current["tenant_id"], req.snap_schema)
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))
    if not ok:
        raise HTTPException(status_code=404, detail=rm.COPY_GONE)
    return {"ok": True}


@router.get("/tables")
def tables(schema: str = Query(...), current=Depends(get_current_user)):
    _require_owner(current)
    try:
        with _open_copy(current["tenant_id"], schema):
            return {"list": rm.recovery_tables(current["tenant_id"], schema)}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/rows")
def rows(schema: str = Query(...), table_id: int = Query(...),
         limit: int = Query(200), offset: int = Query(0),
         only: str = Query(""),
         current=Depends(get_current_user)):
    _require_owner(current)
    try:
        with _open_copy(current["tenant_id"], schema):
            return rm.recovery_rows(current["tenant_id"], schema, table_id, limit, offset,
                                    only=only or None)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/diff")
def diff(schema: str = Query(...), table_id: int = Query(...),
         current=Depends(get_current_user)):
    _require_owner(current)
    try:
        with _open_copy(current["tenant_id"], schema):
            return rm.diff_table(current["tenant_id"], schema, table_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/restore-rows")
def restore_rows(req: RestoreRowsRequest, current=Depends(get_current_user)):
    _require_owner(current)
    try:
        with restore_lock(current["tenant_id"]), _open_copy(current["tenant_id"], req.snap_schema):
            return rm.restore_rows(current["tenant_id"], req.snap_schema, req.table_id,
                                   req.row_ids, current)
    except RestoreBusy as e:
        raise _busy(e)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/restore-table")
def restore_table(req: RestoreTableRequest, current=Depends(get_current_user)):
    _require_owner(current)
    try:
        with restore_lock(current["tenant_id"]), _open_copy(current["tenant_id"], req.snap_schema):
            return rm.restore_table(current["tenant_id"], req.snap_schema, req.table_id, current)
    except RestoreBusy as e:
        raise _busy(e)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/restore-tenant")
def restore_tenant(req: RestoreTenantRequest, current=Depends(get_current_user)):
    _require_owner(current)
    # T2417: rewinding every row is the owner's, and not while viewing as a role.
    ok, why = rp.may_rewind_data(current)
    if not ok:
        raise HTTPException(status_code=403, detail=(
            "Not while viewing as another role" if why == "view_as" else "Owner only"))
    try:
        with restore_lock(current["tenant_id"]), _open_copy(current["tenant_id"], req.snap_schema):
            return rm.restore_tenant(current["tenant_id"], req.snap_schema, req.confirm, current)
    except RestoreBusy as e:
        raise _busy(e)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@snapshot_structure_router.get("/schema-diff")
def schema_diff(schema: str = Query(...), current=Depends(get_current_user)):
    _require_owner(current)
    try:
        return sr.schema_diff(current["tenant_id"], schema)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@snapshot_structure_router.get("/restore-preview")
def restore_preview(schema: str = Query(...), with_data: bool = Query(False),
                    current=Depends(get_current_user)):
    """T2417: what "Restore to this point" will change, lose and keep. Read-only."""
    _require_owner(current)
    try:
        return rp.preview(current["tenant_id"], schema, with_data, current)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@snapshot_structure_router.post("/restore-schema")
def restore_schema(req: RestoreSchemaRequest, current=Depends(get_current_user)):
    _require_owner(current)
    try:
        with restore_lock(current["tenant_id"]):
            return sr.restore_schema(current["tenant_id"], req.snap_schema,
                                     req.ack_deletes, current, with_data=req.with_data,
                                     confirm_name=req.confirm_name)
    except RestoreBusy as e:
        raise _busy(e)
    except sr.DataRewindDenied as e:
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except HTTPException:
        raise
    except Exception as e:
        # T2417: a step that breaks halfway (Baserow down, disk full) used to reach
        # the owner as a bare 500. The row step is one transaction and rolled back;
        # field changes made before it are already in the Undo entry.
        logging.getLogger(__name__).exception("restore-schema stopped halfway")
        raise HTTPException(status_code=500, detail=(
            "The restore stopped halfway (%s). Rows were not changed. If fields were "
            "already changed, Undo under Recent restores puts them back." % type(e).__name__)) from e


@router.get("/restores")
def restores(current=Depends(get_current_user)):
    _require_owner(current)
    return {"list": rm.list_restores(current["tenant_id"])}


def _require_rewind(current):
    """T2417: an Undo rewrites live data again, so it is the owner's and not
    while viewing as another role -- the same rule as the rewind itself."""
    _require_owner(current)
    ok, why = rp.may_rewind_data(current)
    if not ok:
        raise HTTPException(status_code=403, detail=(
            "Not while viewing as another role" if why == "view_as" else "Owner only"))


def _undo(current, restore_id):
    try:
        with restore_lock(current["tenant_id"]):
            return rm.undo_restore(current["tenant_id"], restore_id, current)
    except RestoreBusy as e:
        raise _busy(e)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/undo")
def undo(req: UndoRequest, current=Depends(get_current_user)):
    _require_rewind(current)
    return _undo(current, req.restore_id)


# T2417: the Undo of a SNAPSHOT restore, where snapshots are -- in a self-hosted
# installation `router` (Recovery) is not mounted, so a restore promised as
# undoable had no Undo there at all. Same function, limited to the two modes a
# snapshot restore writes.
_SNAPSHOT_MODES = ("schema", "schema+rows")


@snapshot_structure_router.get("/snapshot-restores")
def snapshot_restores(current=Depends(get_current_user)):
    _require_owner(current)
    return {"list": [r for r in rm.list_restores(current["tenant_id"])
                     if r.get("mode") in _SNAPSHOT_MODES]}


@snapshot_structure_router.get("/undo-preview")
def undo_preview(restore_id: int = Query(...), current=Depends(get_current_user)):
    """T2417 follow-up: what an Undo will write and keep, BEFORE the click.
    Read-only. Cells per field for a structure Undo, rows per table for a data
    Undo; every Undo first keeps the current state in a snapshot."""
    _require_owner(current)
    from . import restore_undo
    try:
        return restore_undo.plan(current["tenant_id"], restore_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@snapshot_structure_router.post("/snapshot-undo")
def snapshot_undo(req: UndoRequest, current=Depends(get_current_user)):
    _require_rewind(current)
    mine = {r["id"]: r for r in rm.list_restores(current["tenant_id"])}
    r = mine.get(int(req.restore_id))
    if not r or r.get("mode") not in _SNAPSHOT_MODES:
        raise HTTPException(status_code=404, detail="Restore not found")
    return _undo(current, req.restore_id)


# T71-S4: sandbox what-if writes (owner-only, sandbox schema only)
@router.post("/sandbox/edit")
def sandbox_edit(req: SandboxEditRequest, current=Depends(get_current_user)):
    _require_owner(current)
    try:
        return rm.edit_sandbox_row(current["tenant_id"], req.snap_schema,
                                   req.table_id, req.row_id, req.values, current)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/sandbox/add-row")
def sandbox_add_row(req: SandboxAddRequest, current=Depends(get_current_user)):
    _require_owner(current)
    try:
        return rm.add_sandbox_row(current["tenant_id"], req.snap_schema,
                                  req.table_id, req.values, current)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/sandbox/delete-rows")
def sandbox_delete_rows(req: SandboxDeleteRequest, current=Depends(get_current_user)):
    _require_owner(current)
    try:
        return rm.delete_sandbox_rows(current["tenant_id"], req.snap_schema,
                                      req.table_id, req.row_ids, current)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
