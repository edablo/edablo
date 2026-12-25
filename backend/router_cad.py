# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_cad.py
# 3D derivative of a large STEP attachment -- the panel-facing half. [T2321]
#
#   GET /api/cad/derivative/status?name=&label=&size=&sig=&exp=
#       -> {"status": ready|queued|running|failed|too_large|unavailable|not_needed|..., ...}
#       Asking IS the request to prepare one: a file with no derivative is queued here
#       (idempotent), so the viewer needs a single call it can repeat while it waits.
#   GET /api/cad/derivative?name=&sig=&exp=
#       -> the GLB (meshopt-compressed), 404 until it is ready.
#
# NOTHING IS CONVERTED IN THIS PROCESS. The status call writes one small marker file and
# returns; the conversion itself runs in a separate systemd unit under its own memory
# ceiling (cad_convert_worker.py). See cad_derivative.py for the cache and the queue.
#
# ACCESS: the same tenant-bound signed file token as /api/file and /api/thumbnail. The
# derivative cache is global and keyed by content, exactly like the thumbnail cache, so
# the token for `name` is what stands between a tenant and another tenant's model.
import os
import re

from fastapi import APIRouter, Query, HTTPException, Depends
from fastapi.responses import FileResponse

from .deps import get_current_user
from .file_tokens import cache_control
from .pg import pg_connect, PgError
from .router_thumbnail import _check_thumb_token
from . import cad_derivative as cd

router = APIRouter()


def _stored_file(name: str):
    """(size, original_extension, original_name) of a live Baserow upload, or None.

    Baserow names a stored file `{unique}_{sha256}.{ext}`, so the pair (unique, hash)
    identifies the core_userfile row. Raises 503 when the database does not answer:
    a lookup that failed must not read as "no such file" (and must not fall back to
    the client's numbers, which is the hole this closes)."""
    m = re.match(r"^([A-Za-z0-9]+)_([0-9a-f]{64})\.", name or "")
    if not m:
        return None
    try:
        conn = pg_connect()
        try:
            cur = conn.cursor()
            cur.execute('SELECT size, original_extension, original_name FROM public.core_userfile '
                        'WHERE "unique" = %s AND sha256_hash = %s AND deleted_at IS NULL '
                        'ORDER BY id DESC LIMIT 1', (m.group(1), m.group(2)))
            row = cur.fetchone()
        finally:
            conn.close()
    except PgError:
        raise HTTPException(503, "File registry unavailable, try again")
    if not row:
        return None
    return int(row[0] or 0), str(row[1] or ""), str(row[2] or "")


def _gate(name: str, sig: str, exp, current, endpoint: str):
    if not cd.valid_name(name):
        raise HTTPException(400, "Invalid file name")
    _check_thumb_token(name, sig, exp, current, endpoint)


@router.get("/cad/derivative/status")
def derivative_status(
    name: str = Query(...),        # Baserow internal file name
    label: str = Query(""),        # visible_name -- only consulted when Baserow kept no extension
    size: int = Query(0),          # IGNORED since T2431 -- kept so old tabs still get an answer
    sig: str = Query(""),
    exp: str = Query(""),
    current=Depends(get_current_user),
):
    _gate(name, sig, exp, current, "GET /api/cad/derivative/status")
    # T2431: name, type and size come from Baserow's own record of the upload, never
    # from the query. With the client's `size` and `label` a token for a small .jpg plus
    # ?label=x.step&size=25000000 queued a heavy OpenCascade job, and ?size=9999999999
    # on a real STEP wrote `too_large` into the GLOBAL derivative cache for everyone.
    meta = _stored_file(name)
    if meta is None:
        raise HTTPException(404, "File not found")
    src_size, ext, orig = meta
    if ext:
        # Baserow recorded an extension: that is the type, whatever the label says.
        is_step = ("." + ext.lower()) in cd.STEP_EXTS
    else:
        # No extension on record (old imports): the cell's visible name is the only
        # signal there is -- the same one the frontend and prewarm use. The SIZE still
        # comes from the record, so a wrong label can only queue a real large file,
        # which the worker rejects on its STEP header.
        is_step = cd.is_step_label(orig, label)
    if not is_step:
        raise HTTPException(400, "Derivatives exist for STEP files only")
    out = cd.ensure(name, src_size, label=(orig or label)[:200], source="view")
    out["min_mb"] = cd.MIN_BYTES // cd.MB
    out["max_mb"] = cd.MAX_BYTES // cd.MB
    return out


@router.get("/cad/derivative")
def derivative_file(
    name: str = Query(...),
    sig: str = Query(""),
    exp: str = Query(""),
    current=Depends(get_current_user),
):
    _gate(name, sig, exp, current, "GET /api/cad/derivative")
    path = cd.glb_path(name)
    try:
        return FileResponse(
            path, media_type="model/gltf-binary",
            headers={
                # private: the URL carries a tenant-bound token, the bytes are a client's
                # model. Kept as long as the link lives (T2615).
                "Cache-Control": cache_control(exp),
                "X-Content-Type-Options": "nosniff",
            },
            stat_result=os.stat(path),
        )
    except FileNotFoundError:
        raise HTTPException(404, "Derivative not ready")
