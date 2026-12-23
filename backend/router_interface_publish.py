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

import ctypes
import os
import shutil
import tempfile
import time
import uuid

from fastapi import APIRouter, Body, Depends, HTTPException, Request

from .admin_audit import admin_act, audited_routes   # T2443
from .deps import get_current_user
from .gone_tables import gone_tables, held_back, remove_files, unpublished_tables   # T2550
from .interface_lock import interface_swap_lock   # T2427
from .permissions import can_design
from .permissions_common import FieldMetaUnreadable, refuse_unreadable
from .tenant_paths import interface_dir, interface_publish_meta_path, NAMESPACED_SUBDIRS, NS_DRAFT, NS_LIVE
from .atomic_json import write_json_atomic
from .observability.swallow import swallow

router = APIRouter(route_class=audited_routes(
    publish_interface=admin_act("interface.publish", "title", "force"),
    remove_deleted_table_files=admin_act("interface.deleted_table_files_remove"),
))


def _copy_if_there(src: str, dst: str):
    """copy2 for a directory other people are saving into (T2494): a save turns the undo bin
    (.history, the last 20) and swaps its temporary file in while we copy, so a name listed a
    moment ago can be gone. That is not a failed publish -- it answered 500 and nothing went
    live. Any other reason, or a file that is still there, stays an error."""
    try:
        return shutil.copy2(src, dst)
    except FileNotFoundError:
        if os.path.exists(src):
            raise
        return dst


def _exchange_dirs(a: str, b: str) -> bool:
    """Swap two existing directories in ONE step (Linux renameat2, RENAME_EXCHANGE), so a
    reader always finds one of them under the name (T2498). False where the C library or
    the file system cannot do it; the caller then uses two renames."""
    try:
        renameat2 = ctypes.CDLL(None, use_errno=True).renameat2
    except (AttributeError, OSError):
        return False
    at_cwd, exchange = -100, 2
    return renameat2(at_cwd, os.fsencode(a), at_cwd, os.fsencode(b), exchange) == 0


def _swap_in_two_steps(staging: str, dst_dir: str, backup: str) -> None:
    """live -> backup, staging -> live. A save that lands between the two makes a new live
    folder with its file in it, and the second rename then refuses: that folder is moved
    aside as well and the rename repeated, because what is being published wins."""
    os.rename(dst_dir, backup)
    try:
        try:
            os.rename(staging, dst_dir)
        except OSError:
            if not os.path.isdir(dst_dir):
                raise
            late = backup + ".late"
            os.rename(dst_dir, late)
            shutil.rmtree(late, ignore_errors=True)
            os.rename(staging, dst_dir)
    except Exception:
        # Staging was not installed: the previous live goes back, whatever stands in its place.
        if os.path.isdir(dst_dir):
            shutil.rmtree(dst_dir, ignore_errors=True)
        os.rename(backup, dst_dir)
        raise


def _atomic_swap_dir(src_dir: str, dst_dir: str, preserve: tuple = (), keep_files: tuple = ()) -> None:
    """Make dst_dir an exact copy of src_dir. Copy src -> a sibling staging dir, then
    exchange the two in one step and drop the old one (T2498: with two renames a page
    opened in between answered 500 or "no such page"). Only where the disk has no
    exchange: two adjacent rename(2) calls, and on failure the previous live comes
    back, so a tenant is never left without a live dir. src/dst share the tenant root
    (same filesystem) -- no partial-copy half-state can ever be observed as live.

    `preserve` names top-level entries of dst_dir that must SURVIVE the swap
    rather than be replaced by src_dir's copy of them (T1517). Publish passes
    nothing and is unchanged; a version rollback passes ('.history',) so the
    Designer's undo bin belongs to the tree it lives in, not to whatever the
    snapshot happened to freeze.

    `keep_files` (T2550) names files that stay as dst_dir has them, absent ones absent:
    Publish passes the files of deleted tables, which it does not offer either."""
    parent = os.path.dirname(os.path.abspath(dst_dir))
    base = os.path.basename(os.path.normpath(dst_dir))
    # T2427: unique names. `{ms}.{pid}` collided for two swaps in the same
    # millisecond of one process; mkdtemp reserves the staging name atomically and
    # a uuid is enough for the backup (a rename target that must not exist).
    staging = tempfile.mkdtemp(prefix=f".{base}.publishing.", dir=parent)
    backup = os.path.join(parent, f".{base}.backup.{uuid.uuid4().hex}")

    # Build the full new live content out-of-place first.
    try:
        shutil.copytree(src_dir, staging, dirs_exist_ok=True, copy_function=_copy_if_there)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)   # T2494: a failed copy left its half beside live
        raise
    for name in preserve:
        keep = os.path.join(dst_dir, name)
        if not os.path.isdir(keep):
            continue          # nothing to carry over -- first publish, or already empty
        into = os.path.join(staging, name)
        if os.path.exists(into):
            shutil.rmtree(into, ignore_errors=True)
        shutil.copytree(keep, into)
    for name in keep_files:
        have, into = os.path.join(dst_dir, name), os.path.join(staging, name)
        if os.path.isfile(have):
            shutil.copy2(have, into)
        elif os.path.exists(into):
            os.remove(into)

    try:
        if not os.path.exists(dst_dir):
            os.rename(staging, dst_dir)              # first publish: nothing to replace
        elif not _exchange_dirs(staging, dst_dir):   # after it `staging` holds the old live
            _swap_in_two_steps(staging, dst_dir, backup)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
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
        skipped = unpublished_tables(tenant_id)
        for subdir in NAMESPACED_SUBDIRS:
            src = interface_dir(tenant_id, subdir, NS_DRAFT)   # ensures draft dir
            dst = interface_dir(tenant_id, subdir, NS_LIVE)    # ensures live dir
            _atomic_swap_dir(src, dst, keep_files=held_back(skipped, subdir))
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


@router.delete("/api/interface/deleted-tables/{table_id}")
def remove_deleted_table_files(table_id: int, current=Depends(get_current_user)):
    """T2550: drop what is left of a deleted table (record layouts, forms, cards) from draft
    and live. Refused for a table that exists: its layouts are deleted in the designer."""
    if not can_design(current):
        raise HTTPException(status_code=403, detail="Interface design requires the designer capability")
    return {"ok": True, "removed": remove_files(current.get("tenant_id"), table_id)}


def _closed_or_unknown(tid):
    """T2561: pages in this Publish with a table some of their roles cannot see. A
    warning: when it cannot be worked out, the window says so and still opens."""
    from .table_sight import closed_for_publish
    try:
        return closed_for_publish(tid)
    except (OSError, ValueError, TypeError, AttributeError, FieldMetaUnreadable):
        swallow("interface_publish.closed_tables", tenant=str(tid))
        return {"pages": [], "unknown": True}


@router.get("/api/interface/table-sight")
def interface_table_sight(pageId: str, current=Depends(get_current_user)):
    """T2561: for the widget setup -- which roles open this draft page, and which
    tables are limited to some roles. For the designer; only the owner changes it."""
    if not can_design(current):
        raise HTTPException(status_code=403, detail="Interface design requires the designer capability")
    from .table_sight import page_sight
    try:
        return page_sight(current.get("tenant_id"), pageId)
    except FieldMetaUnreadable:
        refuse_unreadable("interface_publish.table_sight", tenant=str(current.get("tenant_id")))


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
    if details:   # T2550: asked for by the open dialog, not by the badge
        out["deleted_tables"] = [{"id": k, **g} for k, g in gone_tables(tid).items()]
    if details and dirty:
        from .collation import locale_from_headers
        loc = locale_from_headers(request.headers.get("x-collation-locale"),
                                  request.headers.get("accept-language"))
        out["details"] = detail_draft_vs_live(tid, loc)
        # T2179: a warning, never a block -- the designer may still publish.
        from .interface_versions import sourceless_in_draft
        out["sourceless"] = sourceless_in_draft(tid, loc)
        out["closed_tables"] = _closed_or_unknown(tid)
    return out
