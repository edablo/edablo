# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_public_upload.py
# T1533: the ONE upload path a person with no account may use.
#
#   POST /api/public-form/{token}/upload   multipart: file, field
#
# WHY THIS IS NOT /api/upload-file. That endpoint is for an AUTHENTICATED user
# with a ROLE, and T1556 is adding a permission gate to it. Someone filling in a
# public form has neither, so the only way to send them through there is to
# LOOSEN the gate somebody is currently tightening -- "one endpoint, two trust
# levels", where every later hardening has to remember both and one day will not.
# A separate endpoint gets limits tied to the FORM TOKEN, which is a gain rather
# than a cost. (Decision recorded on T1533, 2026-09-10.)
#
# THE TOKEN IS THE AUTHORISATION -- this is not an unauthenticated endpoint.
# An upload is accepted only for a live, unrevoked link AND only for a field that
# link actually offers as an attachment. Without both halves this would be an
# anonymous file store under somebody's domain.
#
# ⚠ SERVING IS WHERE THIS MEETS T1418/T1556, and it is handled by REUSE rather
# than by repetition: the bytes go through router_files._stored_mime, so the type
# a file is remembered by is decided from its MAGIC BYTES, never from what the
# client claimed, and an executable claim (text/html, image/svg+xml, ...) is
# stored as application/octet-stream. A second implementation here would be a
# second place for that rule to drift, and the drift would be invisible until it
# served something it should not.
#
# WHAT THE RESPONSE DELIBERATELY OMITS: the Baserow file URL and its thumbnails.
# The caller does not need them to submit -- the submit carries `name` -- and a
# URL is structure. The cost is that the public form shows a filename rather than
# a preview, which is the right trade for a channel a stranger uses.
import os

from fastapi import APIRouter, HTTPException, Request
from starlette.requests import Request as _StarletteRequest
from fastapi.responses import JSONResponse
from fastapi.concurrency import run_in_threadpool

from .baserow_client import br_host_headers                       # T1347
from .router_baserow import BASEROW_TOKEN
from .limits import RateLimiter, ip_key   # T2443
from . import public_form_guard as _guard   # T2638
from . import public_form_uses as _uses   # T2691
from .router_files import (_stored_mime, stored_name, _read_capped, _br_internal_url, _MULTIPART_SLACK,
                           _capped_receive)
from .router_public_form import (_load_link, _guard_public, _login_gate, _project_form,
                                 _fields_for, _rate_limit)

router = APIRouter()

# Smaller than the panel's ceiling (MAX_UPLOAD_MB, 600 by default since T2322) on purpose: a
# service photo is not a CAD drawing, and the cap someone anonymous can reach
# should be the smallest one that still does the job.
_MAX_PUBLIC_UPLOAD_BYTES = int(os.environ.get("PUBLIC_UPLOAD_MB", "10")) * 1024 * 1024

# Per-token pacing. An anonymous channel with no rate at all is an invitation --
# router_geo (T1425) already showed what an unbounded cache costs. In-process and
# deliberately so: one uvicorn process serves a tenant, the window is short, and a
# shared store would be a new dependency for a guard whose job is to blunt a
# burst, not to be exact. Stated rather than hidden -- if the panel is ever run
# multi-process, this becomes per-process and needs revisiting.
_RATE_WINDOW_S = 60
_RATE_MAX = int(os.environ.get("PUBLIC_UPLOAD_PER_MIN", "6"))
# T2718: _RATE_MAX for one visitor of a link, several times that for all of them together
_mine = RateLimiter("public upload of one address", _RATE_MAX, _RATE_WINDOW_S)
_rate = RateLimiter("public upload", _RATE_MAX * 5, _RATE_WINDOW_S)   # T2443: limits.py; key = token


def _rate_ok(token: str, request=None) -> bool:
    who = "" if request is None else ip_key(request)
    return _mine.take((token, who)) >= 0 and _rate.take(token) >= 0


def _attachment_fields(link: dict) -> set:
    """Names this link offers as ATTACHMENT fields, from the LIVE projection.

    Read live rather than from the stored whitelist for the same reason the
    submit path re-projects: the designed form is the authority and a form edit
    must take effect without a re-mint. A field that is editable but not of type
    'file' is not an upload target -- that check is the difference between an
    upload endpoint and a file store.
    """
    names = set()
    form_id = link.get("form_id")
    if form_id:
        proj = _project_form(link["tenant_id"], link["table_id"], form_id)
        # T2442: a link bound to a form whose projection is gone (form deleted)
        # offers NOTHING -- falling back to the stale stored whitelist accepted
        # files for a form that no longer exists, i.e. orphans in shared storage.
        if proj and proj.get("editable"):
            names = set(proj["editable"])
    else:
        names = {str(x) for x in (link.get("editable_fields") or [])}
    out = set()
    for f in _fields_for(link["table_id"]):
        if f.get("name") in names and f.get("type") == "file" and not f.get("read_only"):
            out.add(f.get("name"))
    return out


@router.post("/api/public-form/{token}/upload")
async def upload_for_public_form(token: str, request: Request):
    """Accept ONE file for ONE attachment field of ONE live public form."""
    # T2442: per-IP pacing FIRST, before any lookup or body work -- the per-token
    # window below only starts counting once a token resolved to a live link.
    _rate_limit(request)
    link = await run_in_threadpool(_load_link, token)
    _guard_public(link, request)        # generic 404 for every dead/unknown state
    # T2371: a require-login link asks for a session on the form and on the
    # submit (T851) -- the upload beside them did not, so a stranger holding
    # the URL could still push files into the tenant's storage.
    await run_in_threadpool(_login_gate, link, request)

    # T2638: an upload is an anonymous write too. Before the window below, so that a script
    # without a challenge cannot use up the places of the people on the form.
    await run_in_threadpool(_guard.allow_file, link, request)
    if not _rate_ok(token, request):
        # 429 with no detail about the limit: pacing is not a puzzle to solve.
        raise HTTPException(429, "Too many uploads. Please wait a moment.")

    from . import public_demo   # T2386: a smaller ceiling on the public demo
    limit = public_demo.upload_cap(link.get("tenant_id"), _MAX_PUBLIC_UPLOAD_BYTES)
    _cl = request.headers.get("content-length")
    if _cl and _cl.isdigit() and int(_cl) > limit + _MULTIPART_SLACK:
        raise HTTPException(413, f"File too large (limit {limit // (1024 * 1024)} MB)")

    # T2442: the multipart parser reads the WHOLE body before returning, so under
    # chunked encoding (no Content-Length) a cap on the parsed file comes after
    # the disk is full. Count the raw body as it arrives -- same guard as the panel's upload door.
    capped = _StarletteRequest(request.scope,
                               _capped_receive(request.receive, limit + _MULTIPART_SLACK))
    form = await capped.form(max_files=1, max_fields=10)
    try:
        upload = form.get("file")
        field = str(form.get("field") or "").strip()
        if not upload:
            raise HTTPException(400, "No file provided")
        if not field:
            raise HTTPException(400, "No field named")

        allowed = await run_in_threadpool(_attachment_fields, link)
        if field not in allowed:
            # Same wall as everything else on this surface: never say whether the
            # field exists, is of the wrong type, or is simply not on this form.
            raise HTTPException(404, "This link is not active.")

        file_bytes = await _read_capped(upload, limit)
        filename = (upload.filename or "upload")[:200]
        mime_type = _stored_mime(file_bytes, upload.content_type or "")   # T1418, by reuse

        day = await run_in_threadpool(_uses.take_upload, link, len(file_bytes))   # T2691: per day
        try:
            import requests as _requests
            internal = _br_internal_url()
            try:
                resp = await run_in_threadpool(
                    lambda: _requests.post(
                        f"{internal}/api/user-files/upload-file/",
                        headers=br_host_headers(Authorization=f"Token {BASEROW_TOKEN}"),
                        files={"file": (stored_name(filename), file_bytes, mime_type)},
                        timeout=60,
                    )
                )
            except Exception as e:
                # T2402 p5: the text of e can carry the internal Baserow URL.
                print(f"[T2402] public upload failed: {e!r}")
                raise HTTPException(502, "Upload failed.")
            if not resp.ok:
                raise HTTPException(502, "Upload failed.")

            data = resp.json() if resp.content else {}
            # T2604: the submit accepts in a file field only names uploaded through this
            # link. If that cannot be recorded the upload is of no use: say so now.
            from . import file_cell_guard as _fcg
            try:
                await run_in_threadpool(_fcg.register_public_upload, link["id"], data.get("name"))
            except Exception as e:   # noqa: BLE001 -- psycopg2/OS errors
                print(f"[T2604] public upload not recorded: {e!r}")
                raise HTTPException(502, "Upload failed.")
        except BaseException:   # T2697: nothing stored, so the file does not count
            await run_in_threadpool(_uses.give_back_upload, link, len(file_bytes), day)
            raise
        # QUARANTINE (T1533 condition 3): a Baserow user-file is not attached to any
        # row until a submit references it by `name`, so an upload without a submit
        # reaches no data and appears in no table. What we do NOT control here is how
        # long such an orphan lives in Baserow's own storage -- that is Baserow
        # housekeeping, and saying so is better than implying we expire it.
        return JSONResponse({
            "name": data.get("name"),                 # the unguessable internal name
            "visible_name": filename,
            "size": data.get("size"),
            "mime_type": mime_type,                   # OURS, not the client's claim
            "is_image": bool(data.get("is_image")),
        })
    finally:
        # The wrapper request does not own the parsed form, so the original
        # request's close() never reaches its spooled temp files: close them now.
        await form.close()
