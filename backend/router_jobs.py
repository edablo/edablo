# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_jobs.py
# T1116 S3: the client's window onto a background write.
#
# Polling, not SSE push, and that is a deliberate choice rather than laziness:
# sse.py's global channel has no USER scoping (and had no tenant scoping either
# until T2149's push_tenant_event), so pushing job ids, table ids and row counts
# through it would hand every connected client somebody else's activity. Scoping
# that channel properly is a bigger change than this slice needs. A 1s poll for the 10-20s a batch write actually takes (T1104) is
# negligible load, is tenant-safe by construction, survives a page refresh, works
# in a second tab, and degrades to "the pill stops updating" rather than to a
# leak if anything goes wrong.
from fastapi import APIRouter, Body, Depends, HTTPException, Query

from .deps import get_current_user
from .audit import _actor as _audit_actor
from . import write_jobs

router = APIRouter()

# T2427: the most one person had in a day on LIVE (2026-12-17) was 15 jobs, 1 failed.
# The pill sends the ids of the jobs it shows, so 500 is 30x that; a refusal says so.
MAX_ACK = 500


@router.get("/api/jobs/active")
def list_active_jobs(current=Depends(get_current_user)):
    """Everything this user should currently be told about: jobs still running,
    plus failures from the last day that were never acknowledged.

    The second half is what makes "a write failed and nobody noticed" impossible.
    The pill lives in a tab; tabs get closed, suspended and disconnected. The job
    row does not, so a failure that happened while the user was away is still
    waiting here on the next load.
    """
    # Sweep first: a job whose worker died is still 'running' in the table until
    # something notices, and reporting it as running would be the silent failure
    # this endpoint exists to prevent -- the pill would simply spin forever.
    try:
        write_jobs.sweep_stale()
        write_jobs.purge_old()      # rate-limited internally to once an hour
    except Exception as e:
        print(f"[JOB] stale sweep skipped: {e}")
    return {"jobs": write_jobs.list_for_actor(current["tenant_id"], _audit_actor(current))}


@router.get("/api/jobs/recent")
def list_recent_jobs(limit: int = Query(50, ge=1, le=100), current=Depends(get_current_user)):
    """T1116 S7: what this user ran lately and how it ended.

    The backstop channel, and it exists because the other two are moments: the
    pill lives in one tab and the toast lives for seconds. When a write was
    started before lunch, "did that import actually finish?" has had no answer
    anywhere in the panel -- the rows were written for the pill and read by
    nothing else.

    Declared BEFORE /api/jobs/{job_id} on purpose: FastAPI matches in
    declaration order, and `recent` would otherwise be parsed as a job id and
    answer 422 for a path that exists.
    """
    return {"jobs": write_jobs.list_recent(current["tenant_id"], _audit_actor(current), limit=limit)}


@router.get("/api/jobs/{job_id}")
def get_job(job_id: int, current=Depends(get_current_user)):
    """Progress for one job. Tenant-scoped in the query, then owner-checked: a job
    id is a bare integer, so without both a caller could walk the sequence and
    read other people's work."""
    job = write_jobs.get_job(job_id, current["tenant_id"])
    if not job or job.get("created_by") != _audit_actor(current):
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@router.post("/api/jobs/{job_id}/cancel")
def cancel_job(job_id: int, current=Depends(get_current_user)):
    """Ask a running job to stop at its next chunk boundary (T1116 S5).

    Returns {"stopping": bool}. False means the job had already finished, and the
    caller must treat it as such: undo then has to restore everything the job
    deleted, not just the part before an imagined stop.

    Cancelling is NOT undoing. Rows already deleted stay deleted until something
    puts them back -- this only stops more of them going.
    """
    job = write_jobs.get_job(job_id, current["tenant_id"])
    if not job or job.get("created_by") != _audit_actor(current):
        raise HTTPException(status_code=404, detail="Job not found")
    stopping = write_jobs.request_cancel(job_id, current["tenant_id"], _audit_actor(current))
    return {"stopping": stopping, "status": job.get("status")}


@router.post("/api/jobs/acknowledge")
def acknowledge_jobs(body: dict = Body(...), current=Depends(get_current_user)):
    """Mark failures as seen. Reporting a failure once is informing; reporting it
    on every page load forever is nagging, and nagging is how people learn to
    dismiss the thing without reading it."""
    ids = body.get("job_ids") or []
    if not isinstance(ids, list):
        raise HTTPException(status_code=422, detail="job_ids must be a list")
    if len(ids) > MAX_ACK:
        raise HTTPException(status_code=413, detail=f"Too many jobs at once (limit {MAX_ACK}).")
    try:
        n = write_jobs.acknowledge(ids, current["tenant_id"], _audit_actor(current))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="job_ids must be integers")
    return {"acknowledged": n}
