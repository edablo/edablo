# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_interface_versions.py
# T59-S0 -- read API over the interface-publish version store
# (interface_versions.py). The WRITE side is the publish endpoint itself
# (router_interface_publish stamps a version after the atomic draft->live swap);
# here we only expose history + a single version for the read-only View (S2).
# One-click rollback (S3) lands here later as a POST.
#
# Tenant = the session-resolved one (host-authority for owners; the switched
# tenant for an operator's _op session) -- exactly like /api/interface/publish.
# Gated on the `designer` capability (View-As ignored, via permissions.can_design)
# so an end-user can never read another tenant's -- or even their own -- version
# history.

import time

from fastapi import APIRouter, Body, Depends, HTTPException, Request

from .collation import locale_from_headers
from .deps import get_current_user
from .interface_lock import interface_swap_lock   # T2427 / T2430
from .permissions import can_design
from .interface_versions import (list_versions_with_changes, get_version, rollback_to_version,
                                 table_names_for, detail_version_changes, table_ids_in_details)
from .tenant_paths import interface_publish_meta_path
from .atomic_json import write_json_atomic

router = APIRouter()


def _authors(versions, current):
    """T2617: a designer who is not the owner gets no address, only the name."""
    from .person_keys import People
    people = People(current)
    return [dict(v, author_email=people.address(v.get("author_email")),
                 author_name=people.label(v.get("author_name")) or people.name(v.get("author_email")) or "")
            if isinstance(v, dict) else v for v in versions]


@router.get("/api/interface/versions")
def interface_versions(current=Depends(get_current_user)):
    """History of interface-publish versions, newest-first (metadata only).
    Non-designers get a flat, no-op answer (mirrors /api/interface/status)."""
    if not can_design(current):
        return {"namespaced": False, "versions": []}
    tid = current.get("tenant_id")
    versions = list_versions_with_changes(tid)
    # T2041: layouts/forms/cards in each `changes` are table ids -- name them.
    names = table_names_for(tid, [v.get("changes") for v in versions if isinstance(v, dict)])
    versions = _authors(versions, current)
    return {"namespaced": True, "versions": versions, "table_names": names}


@router.get("/api/interface/versions/{version_id}")
def interface_version_detail(version_id: str, current=Depends(get_current_user)):
    """A single version: metadata + its frozen interface-config payload, for the
    read-only View of that version (S2). 404 if the id is unknown."""
    if not can_design(current):
        raise HTTPException(status_code=403, detail="Interface design requires the designer capability")
    v = get_version(current.get("tenant_id"), version_id)
    if v is None:
        raise HTTPException(status_code=404, detail="Version not found")
    return _authors([v], current)[0]


@router.get("/api/interface/versions/{version_id}/changes")
def interface_version_changes(version_id: str, request: Request, current=Depends(get_current_user)):
    """T2165: WHAT changed in this publish against the version before it (widgets,
    sections, navigation, pages showing a changed table) -- fetched per row when
    the designer opens "Details", so the history list itself stays a hash compare.
    404 if the id is unknown; an empty list for the oldest retained version."""
    if not can_design(current):
        raise HTTPException(status_code=403, detail="Interface design requires the designer capability")
    tid = current.get("tenant_id")
    loc = locale_from_headers(request.headers.get("x-collation-locale"),
                              request.headers.get("accept-language"))
    details = detail_version_changes(tid, version_id, loc)
    if details is None:
        raise HTTPException(status_code=404, detail="Version not found")
    return {"details": details,
            "table_names": table_names_for(tid, [table_ids_in_details(details)])}


@router.post("/api/interface/versions/{version_id}/rollback")
def interface_version_rollback(version_id: str,
                               reset_draft: bool = Body(default=False, embed=True),
                               force: bool = Body(default=False, embed=True),
                               current=Depends(get_current_user)):
    """T59-S3 -- append-only rollback. Make this version's frozen config the new
    LIVE (and, if reset_draft, the new DRAFT too), then stamp a NEW version
    capturing it: newer versions are never destroyed and you can always roll
    forward again. 404 if the id is unknown. Designer-gated (View-As ignored)."""
    if not can_design(current):
        raise HTTPException(status_code=403, detail="Interface design requires the designer capability")
    tenant_id = current.get("tenant_id")
    sess = current.get("session") or {}
    usr = current.get("user") or {}
    with interface_swap_lock(tenant_id):   # same lock as Publish: never interleave on live/ and draft/
        entry = rollback_to_version(
            tenant_id, version_id,
            author_email=sess.get("login", ""),
            author_name=usr.get("name", ""),
            reset_draft=bool(reset_draft),
        )
    if entry is None:
        raise HTTPException(status_code=404, detail="Version not found")

    # Rollback changed LIVE -> notify the tenant's live clients exactly like a
    # publish (epoch bump in the per-tenant marker; force = reload now behind a
    # blur). Best-effort: the rollback already landed, so a marker write failure
    # must not fail the request.
    try:
        meta = {"epoch": int(time.time() * 1000), "forced": bool(force)}
        write_json_atomic(interface_publish_meta_path(tenant_id), meta)
    except Exception:
        pass

    return {"ok": True, "version": entry, "reset_draft": bool(reset_draft), "forced": bool(force)}
