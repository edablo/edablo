# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_sidebar.py — sidebar nav config (designer capability, not owner)
# GET  /api/sidebar/config       → {labels, panel_roles, color, order, hidden, extra, full, logoUrl}
# POST /api/sidebar/config/full  → zapisz skonsolidowany config sidebara
# The six per-field POST routes (labels/panel-roles/color/order/hidden/extra)
# were removed once the editor moved to /config/full: neither end had a caller.
# GET /config still READS those files -- legacy tenants and demo_seed_kit write
# them directly on disk, so the constants below stay.

import json, os, shutil
from fastapi import APIRouter, Body, Depends, HTTPException, Request, UploadFile, File
from fastapi.responses import FileResponse
from .deps import get_current_user
from .tenant_paths import sidebar_config_dir, NS_DRAFT, NS_LIVE
from .tenant_context import request_host, tenant_id_from_host
from .permissions import interface_namespace, can_design, gate_roles, can_access_widget
from .atomic_json import write_json_atomic
from .admin_audit import admin_act, audited_routes, skip_audit, unchanged   # T2448 p4
from .unlinked_pages import (unlinked_pages, delete_unlinked_page,  # T1084 S2a/S2d
                             dangling_nav_entries,                # T1809
                             sync_pending_page_deletes)           # T1859 S2
# T1782: the SAME revision rule as page configs (T1767). Re-exported from
# pageconfig_schema, which forwards to recordlayout_schema with the import
# deferred inside each function -- a third copy of this rule would be debt,
# and a module-level import of the real home is the cycle that took the
# branch down on 2026-09-19.
from .pageconfig_schema import envelope_rev, is_stale_page_write, stamp_page_rev
from .recordlayout_schema import REV_KEY

router = APIRouter(route_class=audited_routes(
    delete_unlinked_page_route=admin_act("sidebar.unlinked_page_delete"),
    save_full_config=admin_act("sidebar.save"),
    upload_logo=admin_act("sidebar.logo_set", "variant=light"),     # query parameter (T2417 follow-up)
    delete_logo=admin_act("sidebar.logo_delete", "variant=light"),
))   # T2448 p4: who changed the menu, and when

# Sidebar config files are basenames; resolved per-tenant at request time
# via _sdir()/_sf(). EVERY tenant (Northwind included) resolves to
# <data-root>/<tenant_id>/<draft|live>/sidebar_config -- never to a directory
# inside the repo: T58-S3 dropped the Northwind flat exception and T914 deleted the
# in-repo relic dir. See tenant_paths._interface_dir().
_LABELS      = "labels.json"
_PANEL_ROLES = "panel_roles.json"
_COLOR       = "color.json"
_ORDER       = "order.json"
_HIDDEN      = "hidden.json"
_EXTRA       = "extra.json"
_FULL        = "full_config.json"


def _sdir(current=None, namespace=NS_LIVE):
    """Per-tenant sidebar_config dir under the tenant data root. T58:
    draft/live-namespaced for every tenant, Northwind included (default live)."""
    return sidebar_config_dir((current or {}).get("tenant_id"), namespace)


def _sf(current, name, namespace=NS_LIVE):
    return os.path.join(_sdir(current, namespace), name)

_LOGO_EXT_BY_CT = {"image/png":"png","image/svg+xml":"svg","image/webp":"webp","image/jpeg":"jpg","image/jpg":"jpg"}
# T2356: an uploaded SVG can carry script. In an <img> it never runs; opened by its own
# address it would run as a page of this site. Sent by the backend, so it holds behind
# any reverse proxy (our Caddy adds its own policy; the browser applies both).
_LOGO_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:; sandbox",
    "X-Content-Type-Options": "nosniff",
}
_LOGO_MEDIA = {"png":"image/png","svg":"image/svg+xml","webp":"image/webp","jpg":"image/jpeg","jpeg":"image/jpeg"}
_MAX_LOGO_BYTES = 2 * 1024 * 1024

# T2186: the dark-theme logo is a second, OPTIONAL file next to the light one
# (`logo_dark.<ext>`); a tenant without it shows the light logo in dark too.
def _logo_stem(variant):
    return "logo_dark" if variant == "dark" else "logo"

def _logo_url(variant):
    return "/api/sidebar/logo?variant=dark" if variant == "dark" else "/api/sidebar/logo"

def _logo_file(_dir, variant="light"):
    for _e in ("png", "svg", "webp", "jpg", "jpeg"):
        _p = os.path.join(_dir, f"{_logo_stem(variant)}.{_e}")
        if os.path.exists(_p):
            return _p, _e
    return None, None



def _read(path, default):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return default


# T793: the only sidebar writer. Atomic, so a reader mid-save never sees a
# half-written nav config (the old _atomic_write twin is gone).
def _write(path, data):
    write_json_atomic(path, data, ensure_ascii=False, indent=2)


# T1782: how many pre-write copies of full_config.json to keep. Same number as
# page-config's history, for the same reason -- enough to walk back through an
# afternoon's edits, small enough that one tenant's nav cannot fill a disk.
from .history_names import reserve_snapshot  # noqa: E402  (T2446)

_HISTORY_KEEP = 20


def _backup_prev(path: str, actor=None) -> None:
    """Safety net: copy the current full_config.json into a rotational history
    dir before it is overwritten.

    Page-config has had this since T1025 (`_backup_prev` ->
    `page_configs/.history/<id>/<epoch>.json`); the sidebar had NOTHING. Measured
    on production while this ticket was written: the tenant's sidebar_config dir
    held `full_config.json` and a single hand-made `.bak` from an old cleanup.
    So an overwrite of page config was silent but reversible, while an overwrite
    of the WHOLE TENANT'S NAVIGATION -- one file, every section and subsection --
    was silent and final.

    Worth having even with the revision guard next to it, because the guard only
    catches the case it can PROVE: two sessions editing at once, both sending a
    base. It cannot catch a write with no revision, an import, or somebody
    restoring an old state on purpose and regretting it.

    Best-effort by design: a history failure must never block the save the user
    asked for. The leading-dot dir is ignored by the exact-path config readers.
    """
    try:
        if not os.path.exists(path):
            return
        hist_dir = os.path.join(os.path.dirname(path), ".history")
        os.makedirs(hist_dir, exist_ok=True)
        snap = reserve_snapshot(hist_dir)   # T2446: first free ms, never overwrites a sibling
        shutil.copy2(path, snap)
        # T2071: same sidecar as page_configs/.history -- names the AI
        # proposal (and the approving user) whose write replaced this state.
        from .provenance import history_sidecar
        history_sidecar(snap, actor=actor)
        snaps = sorted((e for e in os.listdir(hist_dir) if e.endswith(".json")), reverse=True)
        for stale in snaps[_HISTORY_KEEP:]:
            try:
                os.remove(os.path.join(hist_dir, stale))
            except OSError:
                pass
    except Exception:   # silent-ok: the snapshot is a safety net, never a gate on the user's save
        pass


def _require_designer(current):
    # T63-S2: sidebar nav config is interface design -> gated on the designer
    # capability (owner=>designer), not owner alone. Named for what it checks:
    # the old `_require_owner` spelling outlived its semantics and read as an
    # owner gate to everyone who grepped it.
    if not can_design(current):
        raise HTTPException(403, "Interface design requires the designer capability")


@router.get("/api/sidebar/config")
def get_sidebar_config(draft: int = 0, current=Depends(get_current_user)):
    """Zwraca aktualne etykiety i panel_roles. T58: owner edit/preview-draft ->
    draft namespace; everyone else -> live (interface_namespace forbids
    non-owner draft access regardless of ?draft)."""
    ns = interface_namespace(current, draft)
    lp, _ = _logo_file(_sdir(current, ns))
    lpd, _ = _logo_file(_sdir(current, ns), "dark")
    out = {
        "labels":      _read(_sf(current, _LABELS, ns),      {}),
        "panel_roles": _read(_sf(current, _PANEL_ROLES, ns), {}),
        "color":       _read(_sf(current, _COLOR, ns),        None),
        "order":       _read(_sf(current, _ORDER, ns),        None),
        "hidden":      _read(_sf(current, _HIDDEN, ns),       []),
        "extra":       _read(_sf(current, _EXTRA, ns),        []),
        "full":        _read(_sf(current, _FULL, ns),         None),
        "logoUrl":     "/api/sidebar/logo" if lp else None,
        "logoDarkUrl": _logo_url("dark") if lpd else None,
        "hideLogo":    bool((_read(_sf(current, _FULL, ns), None) or {}).get("hideLogo")),
    }
    return out if can_design(current) else _own_menu_only(out, current)


def _own_menu_only(out, current):
    """For a caller who cannot design: the look, and the entries of their own menu
    (the rule of GET /api/config/menu). The editor's other lists stay empty."""
    roles = gate_roles(current)

    def _mine(it):
        return isinstance(it, dict) and not it.get("hidden") and can_access_widget(
            roles, {"visibleTo": it.get("visibleTo"), "ownerOnly": bool(it.get("ownerOnly"))})
    full = out.get("full")
    if isinstance(full, dict):
        full = {k: v for k, v in full.items() if k != "panel_roles"}
        full["sections"] = [dict(sec, subs=[s for s in sec.get("subs") or [] if _mine(s)])
                            for sec in full.get("sections") or [] if _mine(sec)]
    return dict(out, labels={}, panel_roles={}, order=None, hidden=[], extra=[], full=full)


@router.get("/api/sidebar/unlinked-pages")
def get_unlinked_pages(current=Depends(get_current_user)):
    """T1084 S2a: page configs that hang off no sidebar entry.

    Designer-gated like the rest of this router: it describes the shape of the
    interface, and the rows expose page ids plus table names. Read-only -- the
    point is to make invisible files visible, so a person decides what to do
    with each one; a sweeper cannot tell a stranded draft from junk."""
    _require_designer(current)
    return {"pages": unlinked_pages((current or {}).get("tenant_id"))}


@router.get("/api/sidebar/dangling-entries")
def get_dangling_entries(current=Depends(get_current_user)):
    """T1809: sidebar entries whose page config does not exist.

    The mirror of unlinked-pages, and the more urgent half: an unlinked page is
    invisible, while a dangling entry sits in the menu and its click lands on
    "This page is still empty" -- the same screen a page published empty shows.
    Nobody reports it, because nothing looks broken.

    Designer-gated and read-only, like its twin. There is no delete route: the
    repair is to remove the entry in the nav editor, which already writes
    full_config; a second writer for one row would be a second way to get the
    menu wrong."""
    _require_designer(current)
    return {"entries": dangling_nav_entries((current or {}).get("tenant_id"))}


@router.delete("/api/sidebar/unlinked-pages/{page_id}")
def delete_unlinked_page_route(page_id: str, current=Depends(get_current_user)):
    """T1084 S2d: delete one page config that hangs off no sidebar entry.

    The guard lives in delete_unlinked_page: it refuses any page_id that
    sidebar_page_map knows, so a real nav page or a built-in cannot be removed
    through this route no matter what is posted. Every deleted file is copied
    into page_configs/.history first, because panel config has no trash."""
    _require_designer(current)
    # T2095: this route deletes the page config from BOTH namespaces (draft AND
    # live). A designer PAT may reach it only as the inverse of a page.create in
    # one of its own proposals (page_id must be in that proposal's page_ids).
    # Cookie sessions (designer in the panel) are untouched.
    from .pat_inverse_guard import guard_unlinked_page_delete
    guard_unlinked_page_delete(current, page_id)
    try:
        result = delete_unlinked_page((current or {}).get("tenant_id"), page_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if not result.get("removed"):
        raise HTTPException(404, "No such unlinked page")
    return result


# T1350: the only top-level keys full_config.json may carry. Both writers
# (state/sidebarEditStore.js persist(), components/SidebarSetupModal.jsx) send
# exactly these six, and GET /api/sidebar/config reads only `hideLogo` off the file
# plus whatever the client makes of `full` -- so anything else is, by construction,
# something no reader will ever consume.
# Why a whitelist and not a one-off cleanup: this endpoint used to persist the body
# verbatim, so a key an OLD client once sent survived every later save AND every
# publish. Measured 2026-09-02 on sandbox: a top-level key literally named "null"
# (a section id that stringified) holding a section for the page `x_t676cal`, which
# does not exist -- present in draft, in live, and in 20 of the versions/ snapshots,
# i.e. copied forward 22 times by a pipeline that had no opinion about it.
# T1923: `radius` (corner roundness 0..100) and `font` (registry id) moved here
# from each user's browser -- they are the tenant's look, set by the designer.
_FULL_KEYS = ("sections", "globalColor", "accentColor", "sidebarTone", "panel_roles", "hideLogo",
              "radius", "font")


@router.post("/api/sidebar/config/full")
def save_full_config(request: Request, body: dict = Body(...), current=Depends(get_current_user)):   # T2426: sync disk + PG work, so a threadpool def, not async
    """Zapisuje skonsolidowany config sidebara (full_config.json). Designer only.

    T1782: refuses a write whose base revision storage has already moved past,
    so two designers editing the nav cannot overwrite each other in silence.
    Same helpers and same rule as page configs (T1767), including the part that
    matters most for compatibility: a missing revision on EITHER side lets the
    write THROUGH. A first save, a file from before this feature, or a client
    that sends no base cannot be PROVEN stale, and refusing on a maybe would
    block real work to guard a hypothetical -- while the rotational .history
    snapshot still makes the overwrite recoverable.
    """
    _require_designer(current)
    from .pat_inverse_guard import guard_sidebar_save
    # Read the caller's base BEFORE the whitelist below strips it. _rev is NOT
    # in _FULL_KEYS and must not be: the stamp is written by the server, after
    # the filter, so a client can only state which revision it is basing its
    # payload on -- it can never put a revision of its choosing into the file.
    base_rev = body.get(REV_KEY) if isinstance(body, dict) else None
    # T1859 S2: page ids the designer chose to delete WITH the next Publish
    # (removing a section that still had pages). Like _rev it travels in the body
    # and is read before the whitelist strips it -- it is an instruction, never
    # part of the menu file.
    queue = body.get("deletePagesOnPublish") if isinstance(body, dict) else None
    queue = [p for p in queue if isinstance(p, str)] if isinstance(queue, list) else []
    # T2147 (S-20): a PAT saves the menu only through a proposal that changes it;
    # T2228: and queues only the pages that proposal's page.delete names.
    guard_sidebar_save(current, queue, body,   # T2438: + the approved menu, once
                       stored=lambda: _read(_sf(current, _FULL, NS_DRAFT), None))
    # System sections (product chrome: the Workspace group) are shipped in code and
    # merged onto the menu client-side — they must NEVER be persisted into a tenant's
    # full_config.json. Strip them so the client file stays client-only, regardless
    # of what the editor sends back.
    if isinstance(body, dict) and isinstance(body.get("sections"), list):
        body["sections"] = [
            s for s in body["sections"]
            if not (isinstance(s, dict) and s.get("system"))
        ]
    # Drop unknown top-level keys. A key that is merely ABSENT from the body is left
    # absent (this endpoint replaces the file, and both writers always send all of them),
    # so this only ever removes; it never invents a default.
    if isinstance(body, dict):
        body = {k: v for k, v in body.items() if k in _FULL_KEYS}
    path = _sf(current, _FULL, NS_DRAFT)
    stored = _read(path, None)
    if is_stale_page_write(stored, base_rev):
        raise HTTPException(status_code=409, detail={
            "error": "stale_sidebar_config",
            "message": "The menu was changed by someone else after you opened it.",
            "storedRev": envelope_rev(stored),
            "baseRev": base_rev,
            "hint": "Reload the newer menu, or compare the snapshots in .history.",
            # The current config travels WITH the refusal so the client can offer
            # "load the newer one" without a second round trip -- and so a client
            # that autosaves cannot answer the 409 by re-sending what it has.
            "current": stored,
        })
    if unchanged(stored, body, REV_KEY):
        skip_audit(request)       # T2448 p4: the same menu saved again is not an act
    body = stamp_page_rev(body, stored)
    _backup_prev(path, actor=(current.get("session") or {}).get("login"))   # T1782: rotational pre-write snapshot -> reversible saves
    _write(path, body)
    # T1859 S2: AFTER the write, so "is it in the draft menu" reads the menu just
    # saved -- a page put back (undo, re-add) leaves the queue here, before the
    # list can promise a delete that the Publish guard would then refuse.
    pending = sync_pending_page_deletes(current.get("tenant_id"), add=queue)
    # The new revision goes BACK. Without this the client keeps the rev it read,
    # so its SECOND save is stale against its own first and every later one gets
    # a 409 -- a guard refusing the only person it is defending.
    return {"ok": True, REV_KEY: body.get(REV_KEY), "pendingPageDeletes": pending}


def _require_real_image(data: bytes, ext: str):
    """T2426: the bytes must be what the Content-Type claims. Raster types are
    opened by Pillow (verify); SVG must at least be an <svg> document."""
    if ext == "svg":
        head = data[:2048].lstrip().lower()
        if b"<svg" not in head and not head.startswith(b"<?xml"):
            raise HTTPException(400, "Logo is not a valid SVG")
        return
    import io
    from PIL import Image
    from .image_limits import decode_formats
    try:
        with Image.open(io.BytesIO(data), formats=decode_formats(data)) as im:
            im.verify()
    except Exception:
        raise HTTPException(400, "Logo is not a valid image")


@router.post("/api/sidebar/logo")
async def upload_logo(logo: UploadFile = File(...), variant: str = "light", current=Depends(get_current_user)):
    """Upload logo (png/svg/webp/jpg, max 2 MB). Designer only. ?variant=dark
    stores the optional dark-theme logo (T2186)."""
    _require_designer(current)
    ct = (logo.content_type or "").lower()
    ext = _LOGO_EXT_BY_CT.get(ct)
    if not ext:
        raise HTTPException(400, f"Unsupported logo type: {ct}")
    # T2426: read at most one byte over the cap -- the size check used to run AFTER
    # the whole upload sat in memory -- and do not trust the declared type.
    data = await logo.read(_MAX_LOGO_BYTES + 1)
    if len(data) > _MAX_LOGO_BYTES:
        raise HTTPException(400, "Logo too large (max 2 MB)")
    _require_real_image(data, ext)
    _dir = _sdir(current, NS_DRAFT)
    _stem = _logo_stem(variant)
    for _e in ("png", "svg", "webp", "jpg", "jpeg"):
        _p = os.path.join(_dir, f"{_stem}.{_e}")
        if os.path.exists(_p):
            os.remove(_p)
    with open(os.path.join(_dir, f"{_stem}.{ext}"), "wb") as f:
        f.write(data)
    return {"logoUrl": _logo_url(variant)}


@router.get("/api/sidebar/logo")
def get_logo(request: Request, variant: str = "light"):
    """Serve the tenant logo. PUBLIC (sidebar loads before auth resolves), so the
    tenant comes from the Host header (host-authority), not the session. Falls back
    to the draft logo so the owner's Setup-modal preview shows a freshly uploaded
    (not-yet-published) logo; end users never reach here for a draft-only logo
    because the menu/config presence-gate reads live for them. ?variant=dark
    serves the dark-theme logo (T2186)."""
    tid = tenant_id_from_host(request_host(request))  # None -> northwind default
    lp, ext = _logo_file(sidebar_config_dir(tid, NS_LIVE), variant)       # published wins
    if not lp:
        lp, ext = _logo_file(sidebar_config_dir(tid, NS_DRAFT), variant)  # else draft (owner preview)
    if not lp:
        raise HTTPException(404, "No custom logo")
    return FileResponse(lp, media_type=_LOGO_MEDIA.get(ext, "application/octet-stream"),
                        headers=_LOGO_HEADERS)


@router.delete("/api/sidebar/logo")
def delete_logo(variant: str = "light", current=Depends(get_current_user)):
    """Usuwa logo, powrot do domyslnego. Designer only. ?variant=dark removes only
    the dark-theme logo (T2186)."""
    _require_designer(current)
    _dir = _sdir(current, NS_DRAFT)
    _stem = _logo_stem(variant)
    for _e in ("png", "svg", "webp", "jpg", "jpeg"):
        _p = os.path.join(_dir, f"{_stem}.{_e}")
        if os.path.exists(_p):
            os.remove(_p)
    return {"logoUrl": None}
