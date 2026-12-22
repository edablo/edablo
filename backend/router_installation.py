# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_installation.py -- T2358 (epic T719): one company or many.
#
#   GET  /api/installation                  mode, domain, and what a switch would change
#   POST /api/installation/switch-to-many   one company -> many (Settings > About)
#   GET  /api/installation/switch-job/{id}  how far that switch is (T2361)
#
# Self-hosted only (main.py mounts it behind require_single: 404 on our servers), and
# only for the installation's admin (installation.require_admin). The step itself and
# everything it promises is described at the top of backend/installation.py.
#
# THE SWITCH RUNS IN THE BACKGROUND (T2361): it first copies the whole database, which
# can take longer than a browser or a proxy waits for one answer. POST starts it and
# returns a job id; the screen asks for the progress. That question needs no session
# on purpose: the moment the switch is done, the address the admin is on belongs to the
# operator's panel and their session there does not exist yet. The id is 256 random
# bits, given only to the admin who started (or reopened) the job.
import contextvars
import ipaddress
import os
import secrets
import threading
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from . import edablo_mode, installation
from .audit import log_auth
from .attempt_guard import client_ip
from .deps import get_current_user
from .limits import RateLimiter
from .observability.swallow import swallow
from .pg import _direct_connect

router = APIRouter(prefix="/api/installation", tags=["installation"])

# In memory: one uvicorn process serves a self-hosted panel (entrypoint.sh). A restart
# forgets the job; the switch itself is safe to repeat.
_JOBS: dict[str, dict] = {}
_JOBS_LOCK = threading.Lock()


_JOB_KEEP_S = 15 * 60   # a finished job (and the paths and address in its result) is forgotten after this


def _expire_jobs() -> None:
    """Drop finished jobs older than _JOB_KEEP_S. Call with _JOBS_LOCK held."""
    now = time.time()
    for k in [k for k, j in _JOBS.items()
              if j["state"] != "running" and now - j.get("finished", j["started"]) > _JOB_KEEP_S]:
        del _JOBS[k]


def _running() -> str:
    with _JOBS_LOCK:
        _expire_jobs()
        return next((k for k, j in list(_JOBS.items()) if j["state"] == "running"), "")


_ASK = RateLimiter("known-host", 120, 60.0)   # a certificate is asked for once per new address


def _from_inside(request: Request) -> bool:
    """True for a direct call from the internal network (the proxy's `ask`), false for a
    request relayed from outside."""
    h = request.headers
    if any(h.get(x) for x in ("x-forwarded-for", "forwarded", "x-real-ip")):
        return False
    try:
        ip = ipaddress.ip_address((request.client.host if request.client else "") or "")
    except ValueError:
        return False
    return ip.is_private or ip.is_loopback


@router.get("")
def installation_status(current=Depends(get_current_user)):
    installation.require_admin(current)
    out = installation.describe(current["tenant_id"])
    out["switch_job"] = _running()      # a reloaded screen picks the progress up again
    return out


@router.get("/known-host")
def known_host(request: Request, domain: str = ""):
    """What the included Caddy asks before it obtains a certificate for an address
    (on_demand_tls): 200 when `domain` is a company of THIS installation, 404
    otherwise. No session -- the caller is the proxy -- and nothing is revealed that
    the sign-in page of that address would not show.

    T2409: only the proxy itself may ask. Its question goes straight to the panel on the
    internal network (no X-Forwarded-* header, a private or loopback peer); a request that
    came through the proxy from the internet carries those headers and gets the same 404
    as an unknown name. Without this anyone could list every company subdomain, suspended
    ones too. A short per-peer limit sits on top."""
    if edablo_mode.is_single() or not _from_inside(request):
        raise HTTPException(status_code=404, detail="Not found")
    _ASK.require(request.client.host if request.client else "?")
    from .tenant_context import root_domain, tenant_id_from_host
    h = (domain or "").strip().lower()
    if not h.endswith("." + root_domain()) or not tenant_id_from_host(h, include_inactive=True):
        raise HTTPException(status_code=404, detail="Not found")
    return {"ok": True}


@router.get("/switch-job/{job_id}")
def switch_job(job_id: str):
    with _JOBS_LOCK:
        _expire_jobs()
        job = _JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Not found")
    return {k: job[k] for k in ("state", "phase", "tables_done", "tables_total", "bytes",
                                "error", "result")}


class SwitchRequest(BaseModel):
    confirm: bool = False
    subdomain: str = ""      # the company's address label afterwards; empty = keep


def _switch(job: dict, login: str, tenant_id: str, ip, subdomain: str) -> None:
    def progress(phase, done, total, size):
        job.update(phase=phase)
        if phase == "copy":
            job.update(tables_done=done, tables_total=total, bytes=size)

    try:
        # A dedicated connection, like the bootstrap's: the advisory lock must not ride
        # on a pooled one that the next request would inherit. Closing releases it.
        conn = _direct_connect(_apply_snapshot=False, connect_timeout=5)   # conn-ok: closed below
        try:
            conn.autocommit = True
            cur = conn.cursor()
            # The lock the first-run bootstrap holds: a switch during a start takes
            # turns with it -- and the second one finds the work done.
            from .bootstrap import LOCK_KEY
            cur.execute("SELECT pg_advisory_lock(%s)", (LOCK_KEY,))
            out = installation.switch_to_multi(
                cur, actor_email=login, subdomain=subdomain, progress=progress,
                log=lambda m: print(f"[installation] {m}", flush=True))
        finally:
            conn.close()
        log_auth("installation.switch_to_many", login, tenant_id, ip=ip,
                 operator_tenant=out["operator_tenant"])
        after = installation.describe(out["operator_tenant"])
        from . import mailer
        job["result"] = {"switched": out["switched"],
                         "company_address": mailer.panel_base_url(out["company"]),
                         "operator_address": after.get("operator_address") or "",
                         # T2409: this answer needs no session, so no server path in it: the file's name only
                         "database_copy": os.path.basename(out["database_copy"] or "")}   # T2448: no e-mail either -- the screen shows the signed-in address
        job.update(state="done", finished=time.time())
    except installation.InstallationError as e:
        print(f"[installation] switch refused: {e}", flush=True)
        job.update(state="failed", error=str(e), finished=time.time())
    except Exception as e:   # noqa: BLE001 -- a thread: without this the screen would wait for ever
        swallow("router_installation.switch", error=repr(e))
        job.update(state="failed", finished=time.time(),
                   error="The switch stopped with an unexpected error. The panel's log says what happened.")


@router.post("/switch-to-many")
def switch_to_many(req: SwitchRequest, request: Request, current=Depends(get_current_user)):
    installation.require_admin(current)
    if not edablo_mode.is_single():
        raise HTTPException(status_code=409, detail="This installation already serves many companies.")
    if not req.confirm:
        raise HTTPException(status_code=400, detail="Confirm the switch.")
    login = (current.get("session") or {}).get("login") or ""
    job = {"state": "running", "phase": "copy", "tables_done": 0, "tables_total": 0,
           "bytes": 0, "error": "", "result": None, "started": time.time()}
    with _JOBS_LOCK:
        _expire_jobs()
        if any(j["state"] == "running" for j in _JOBS.values()):
            raise HTTPException(status_code=409, detail="The switch is already running.")
        job_id = secrets.token_urlsafe(32)
        _JOBS[job_id] = job
    ip = client_ip(request)   # T2409: the caller, not the proxy
    ctx = contextvars.copy_context()      # the request's tenant, as a plain route has it
    threading.Thread(target=ctx.run, daemon=True, name="switch-to-many",
                     args=(_switch, job, login, current["tenant_id"], ip, req.subdomain)).start()
    return {"ok": True, "job": job_id}
