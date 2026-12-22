# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_interface_publish.py
# T58 S1 -- interface-publish: promote a tenant's DRAFT interface config to LIVE,
# in-production, per tenant, atomically.
#
# Copies <tenant-root>/draft/* -> <tenant-root>/live/*. Interface config only: a new
# version of the code arrives as a new image, never through this endpoint.
#
# T63-S2: gated on the `designer` capability (via permissions.can_design, which
# is View-As-independent so preview can never bypass it). Any designer of the
# tenant may publish -- publish makes the draft live for ALL of the tenant's
# users. The tenant is the session-resolved one (host-authority for owners; the
# switched tenant for an operator's _op session) -- exactly like provision_tenant.
# Since T58-S3 EVERY tenant (Northwind included) is draft/live-
# namespaced, so publish promotes the same way for everyone -- there is no
# flat/no-op special case any more.

import os
import shutil
import tempfile
import time
import uuid

from fastapi import APIRouter, Body, Depends, HTTPException, Request

from .admin_audit import admin_act, audited_routes   # T2443
from .deps import get_current_user
from .interface_lock import interface_swap_lock   # T2427
from .permissions import can_design
from .tenant_paths import interface_dir, interface_publish_meta_path, NAMESPACED_SUBDIRS, NS_DRAFT, NS_LIVE
from .atomic_json import write_json_atomic
from .observability.swallow import swallow

router = APIRouter(route_class=audited_routes(
    publish_interface=admin_act("interface.publish", "title", "force"),
))


def _atomic_swap_dir(src_dir: str, dst_dir: str, preserve: tuple = ()) -> None:
    """Make dst_dir an exact copy of src_dir, as atomically as a POSIX
    same-filesystem rename allows. Copy src -> a sibling staging dir, then swap:
    move the old live aside, move staging into place, drop the old. The only
    non-atomic window is two adjacent rename(2) calls; on failure we roll the
    previous live back so a tenant is never left without a live dir. src/dst
    share the tenant root (same filesystem), so the renames are atomic and O(1)
    -- no partial-copy half-state can ever be observed as live.

    `preserve` names top-level entries of dst_dir that must SURVIVE the swap
    rather than be replaced by src_dir's copy of them (T1517). Publish passes
    nothing and is unchanged; a version rollback passes ('.history',) so the
    Designer's undo bin belongs to the tree it lives in, not to whatever the
    snapshot happened to freeze."""
    parent = os.path.dirname(os.path.abspath(dst_dir))
    base = os.path.basename(os.path.normpath(dst_dir))
    # T2427: unique names. `{ms}.{pid}` collided for two swaps in the same
    # millisecond of one process; mkdtemp reserves the staging name atomically and
    # a uuid is enough for the backup (a rename target that must not exist).
    staging = tempfile.mkdtemp(prefix=f".{base}.publishing.", dir=parent)
    backup = os.path.join(parent, f".{base}.backup.{uuid.uuid4().hex}")

    # Build the full new live content out-of-place first.
    shutil.copytree(src_dir, staging, dirs_exist_ok=True)
    for name in preserve:
        keep = os.path.join(dst_dir, name)
        if not os.path.isdir(keep):
            continue          # nothing to carry over -- first publish, or already empty
        into = os.path.join(staging, name)
        if os.path.exists(into):
            shutil.rmtree(into, ignore_errors=True)
        shutil.copytree(keep, into)

    had_live = os.path.exists(dst_dir)
    try:
        if had_live:
            os.rename(dst_dir, backup)   # live -> backup   (atomic)
        os.rename(staging, dst_dir)      # staging -> live  (atomic)
    except Exception:
        # If live was moved aside but staging failed to install, restore the
        # original so the tenant keeps a valid live dir.
        if had_live and not os.path.exists(dst_dir) and os.path.exists(backup):
            os.rename(backup, dst_dir)
        shutil.rmtree(staging, ignore_errors=True)
        raise
    finally:
        shutil.rmtree(backup, ignore_errors=True)
    # T2432: a page/menu/layout directory was replaced wholesale (Publish, a
    # version rollback) -- not through write_json_atomic -- so the cached "which
    # tables does this role reach" answers are dropped here, not after 30 s.
    from .table_reach import invalidate_access_caches   # noqa: PLC0415
    invalidate_access_caches()


@router.post("/api/interface/publish")
def publish_interface(force: bool = Body(default=False, embed=True),
                      title: str = Body(default="", embed=True),
                      comment: str = Body(default="", embed=True),
                      current=Depends(get_current_user)):
    """Promote the resolved tenant's draft interface config to live -- atomically,
    on one production machine, with no git involved. Gated on the `designer`
    capability (View-As ignored). `force` (default False) stamps the per-tenant
    publish marker so this tenant's live clients reload immediately behind a blur
    (a forced refresh) instead of picking the change up on their next navigation.
    Returns the subdirs that were promoted."""
    if not can_design(current):
        raise HTTPException(status_code=403, detail="Interface design requires the designer capability")

    tenant_id = current.get("tenant_id")

    published = []
    # T2427: one swap at a time per tenant (a second click waits, then gets a 409).
    with interface_swap_lock(tenant_id):
        for subdir in NAMESPACED_SUBDIRS:
            src = interface_dir(tenant_id, subdir, NS_DRAFT)   # ensures draft dir
            dst = interface_dir(tenant_id, subdir, NS_LIVE)    # ensures live dir
            _atomic_swap_dir(src, dst)
            published.append(subdir)

    # T1859 S2: pages whose section was deleted in the nav editor go NOW -- after
    # the swap (live no longer lists them, so the delete guard passes) and BEFORE
    # the version snapshot (a snapshot taken first would freeze the page without
    # its menu entry, and rolling back to it would resurrect an orphan). Never
    # fails the publish: the configs are already live, and a page that could not
    # be deleted stays an unlinked page, which is where it was before.
    page_deletes = None
    try:
        from .unlinked_pages import apply_pending_page_deletes
        page_deletes = apply_pending_page_deletes(tenant_id)
    except Exception:
        swallow("router_interface_publish.page_deletes", tenant_id=tenant_id)

    # T59-S0: freeze an immutable version snapshot of the just-promoted LIVE
    # namespace + metadata (author from the session, server timestamp). Best-effort:
    # the configs are already live, so a snapshot failure must NEVER fail the
    # publish (history simply misses this entry). The store is append-only --
    # version history (S2) + one-click rollback (S3) build on it.
    version_entry = None
    try:
        from .interface_versions import record_publish_version
        sess = current.get("session") or {}
        usr = current.get("user") or {}
        version_entry = record_publish_version(
            tenant_id,
            author_email=sess.get("login", ""),
            author_name=usr.get("name", ""),
            title=(title or "").strip(),
            comment=(comment or "").strip(),
        )
    except Exception:
        version_entry = None

    # Stamp the per-tenant publish marker AFTER the swap so /api/health can tell
    # this tenant's live clients a republish landed (epoch bump) and whether it was
    # forced. Best-effort: the configs are already live, so a marker write failure
    # must never fail the publish (clients then pick the change up on next nav).
    try:
        meta = {"epoch": int(time.time() * 1000), "forced": bool(force)}
        write_json_atomic(interface_publish_meta_path(tenant_id), meta)
    except Exception:
        pass

    return {"ok": True, "tenant": tenant_id, "namespaced": True,
            "published": published, "forced": bool(force), "version": version_entry,
            "page_deletes": page_deletes}


@router.get("/api/interface/status")
def interface_status(request: Request, details: bool = False, current=Depends(get_current_user)):
    """Lightweight state for the Publish button: whether the resolved tenant has
    unpublished draft changes, and which pages/sections are affected. Gated on the
    `designer` capability (View-As ignored); non-designers get a flat, no-op
    answer. `changes` mirrors the format returned by list_versions_with_changes so
    the frontend can render the same "Changed: ..." line in the pre-publish card.

    T2165: `?details=1` adds `details` -- WHAT changed inside each item (widgets,
    sections, navigation entries, pages showing a changed table). Opt-in because
    it parses the changed documents: the badge polls this endpoint on every draft
    edit and must stay a hash compare; only the open dialog asks for the list."""
    if not can_design(current):
        return {"namespaced": False, "draft_dirty": False, "changes": None}
    from .interface_versions import (diff_draft_vs_live, table_names_for,
                                     detail_draft_vs_live)
    tid = current.get("tenant_id")
    changes = diff_draft_vs_live(tid)
    dirty = bool(
        changes.get("pages") or changes.get("sidebar")
        or changes.get("layouts") or changes.get("forms") or changes.get("cards")
    )
    # T2041: layouts/forms/cards are table ids -- give the dialog their names.
    out = {"namespaced": True, "draft_dirty": dirty, "changes": changes,
           "table_names": table_names_for(tid, [changes])}
    if details and dirty:
        from .collation import locale_from_headers
        loc = locale_from_headers(request.headers.get("x-collation-locale"),
                                  request.headers.get("accept-language"))
        out["details"] = detail_draft_vs_live(tid, loc)
        # T2179: a warning, never a block -- the designer may still publish.
        from .interface_versions import sourceless_in_draft
        out["sourceless"] = sourceless_in_draft(tid, loc)
    return out
