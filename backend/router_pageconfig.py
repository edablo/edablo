# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_pageconfig.py
# Endpoints for loading and saving per-page interface config JSON.
# Only owner role can save. All authenticated users can read.

import os
import json
import hashlib
import shutil
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from .router_auth import require_auth
from .chart_field_ids import canonicalize_chart_field_ids   # T2214
from .pageconfig_schema import normalize_page_config, normalize_page_id, normalize_legacy_full_bleed, normalize_legacy_section_filters, validate_page_config, default_v3_page, scale_grid_vertical, GRID_RES
from .pageconfig_schema import (          # T1767: envelope revision guard
    REV_KEY, envelope_rev, is_stale_page_write, normalize_page_rev, stamp_page_rev,
)
from .permissions import strip_hidden_columns_for_role as _perm_strip_cols, gate_roles as _perm_gate_roles, interface_namespace, can_design
from .tenant_paths import page_configs_dir, NS_DRAFT, NS_LIVE, BUILTIN_PAGE_LABELS
from .atomic_json import write_json_atomic, read_json_or_empty   # T1767: the stale-write guard reads the stored config
from . import button_notes
from .observability.swallow import swallow
from .pg import PgError

from .admin_audit import admin_act, audited_routes, skip_audit, unchanged   # T2448 p4

router = APIRouter(route_class=audited_routes(
    save_page_config=admin_act("page_config.save"),
    duplicate_page_config=admin_act("page_config.duplicate"),
))   # T2448 p4: who saved a page, and when

# Page-config dir is resolved per-tenant (E5 Slice 2) via page_configs_dir().


def _path(page_id: str, tenant_id=None, namespace=NS_LIVE) -> str:
    return os.path.join(page_configs_dir(tenant_id, namespace), f'{_safe_page_id(page_id)}.json')


def _safe_page_id(page_id) -> str:
    # Sanitise: allow only alphanum, dash, underscore
    safe = ''.join(c for c in str(page_id or '') if c.isalnum() or c in '-_')
    if not safe:
        raise HTTPException(status_code=400, detail='Invalid page_id')
    return safe


def _nav_page_blocked(page_id: str, user) -> bool:
    """Deep-link RBAC on the page-config read path. T2426: ONE rule, table_reach's
    (this was a second copy that ignored ownerOnly and answered "allowed" when the
    sidebar file would not read). Section and entry visibleTo / ownerOnly, any
    entry reachable = reachable, gate_roles (View-As aware), owner bypasses; an
    unreadable sidebar refuses (503). A page with no menu entry: owner and
    designer only, unless the page has its own role list (the maintainer 2026-12-17)."""
    from .table_reach import nav_page_blocked
    return nav_page_blocked(user, page_id, unlinked_blocks=True)   # T2426 p.1 decision

def _config_response(cfg, request):
    """Serialise ONCE and answer 304 when the caller already has this body.

    T1580: the biggest northwind configs are ~105 kB and were re-sent in full on every
    change of pageId. The validator is a hash of the BODY, not of the file, and
    that is the whole correctness argument: this endpoint does not serve the file.
    It normalises four legacy shapes, STRIPS the columns the caller's role may not
    see (_perm_strip_cols) and stamps per-tenant image tokens -- so one file is
    several different bodies depending on who asks. A file-based validator (mtime,
    size, content hash) would hand a designer the reader's stripped config, or the
    other way round, and it would do it silently. Hashing what we are about to
    send cannot be wrong about what we sent.

    It buys BANDWIDTH, not server work: the file is still read and normalised to
    compute the hash. The read is local and small; the 105 kB was the cost.
    """
    body = json.dumps(cfg, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    etag = '"' + hashlib.sha1(body).hexdigest() + '"'
    # A conditional request may carry several validators, or `*`.
    inm = (request.headers.get('if-none-match') or '') if request is not None else ''
    if inm and (inm.strip() == '*' or etag in [t.strip() for t in inm.split(',')]):
        # 304 carries no body and must repeat the validator, or the browser has
        # nothing to store the freshness against for the NEXT request.
        return Response(status_code=304, headers={'ETag': etag, 'Cache-Control': 'no-cache'})
    return Response(content=body, media_type='application/json',
                    headers={'ETag': etag, 'Cache-Control': 'no-cache'})


def page_missing(page_id, tenant_id):
    """T1809: True when NEITHER namespace holds a config for this page.

    Same definition as unlinked_pages.dangling_nav_entries (a page present in
    ANY namespace is not missing), so the designer's "Menu entries with no page"
    panel and what a reader is told can never disagree. A page with a draft but
    no live file is being built, not gone -- that stays "still empty". Built-in
    pages (home, default) are synthesised and never missing."""
    if page_id in BUILTIN_PAGE_LABELS:
        return False
    return not any(os.path.exists(_path(page_id, tenant_id, ns)) for ns in (NS_DRAFT, NS_LIVE))


def _unsaved_page(page_id, tenant_id):
    """The page served when THIS namespace has no file. `_missing` tells the
    client the page exists nowhere (the maintainer 2026-09-25: a menu entry whose page is
    gone says "This page no longer exists" instead of "still empty").
    save_page_config pops the key, so a designer's first save never persists it."""
    cfg = default_v3_page(page_id)
    if page_missing(page_id, tenant_id):
        cfg['_missing'] = True
    return cfg


@router.get('/api/page-config/{page_id}')
def get_page_config(page_id: str, request: Request, draft: int = 0, user=Depends(require_auth)):
    if _nav_page_blocked(page_id, user):
        raise HTTPException(status_code=403, detail='This page is not available for your role')
    # T58: owner in edit/preview-draft mode (draft=1) reads the draft namespace;
    # everyone else -- and owner viewing live -- reads live. interface_namespace
    # enforces that a non-owner can never reach draft, regardless of ?draft.
    ns = interface_namespace(user, draft)
    path = _path(page_id, user.get('tenant_id'), ns)
    if not os.path.exists(path):
        # T44 S8: no saved config -> a fresh page is born as v3 (root section
        # always present). The old {'views': []} v2 seed is gone; the panel is
        # sections-only now (zero-migration cutover).
        return _config_response(_unsaved_page(page_id, user.get('tenant_id')), request)
    with open(path, encoding='utf-8') as f:
        cfg = json.load(f)
    # T1147: serve the file under its OWN id. A config that claims another page
    # is unsaveable (the 409 identity guard below refuses every write), and the
    # designer sees the work vanish on reload with nothing pointing at the cause.
    # Loud, not quiet -- swallow() names both ids in the journal and GlitchTip.
    cfg = normalize_page_id(cfg, page_id)
    # Multi-view: legacy -> v2 envelope on read (permanent backstop; idempotent via _v)
    cfg = normalize_page_config(cfg)
    # T1136 S5: legacy full_bleed sections serve as composer + fillPage, so the
    # client (and StatJumpTarget's direct GETs) never sees the retired shape.
    cfg = normalize_legacy_full_bleed(cfg)
    # T1142 S6: a legacy header.sectionFilters list serves as the shared curated
    # shape (userDropdowns + filterTableId), so the runtime has ONE reader.
    cfg = normalize_legacy_section_filters(cfg)
    # T94: normalize grid to resolution 2 (double stored y/h once, idempotent via
    # _gridRes). MUST follow normalize so any res-1 defaults it injects are scaled.
    cfg = scale_grid_vertical(cfg)
    # T1767 S2: a config written before this feature reads as rev 0, so a client
    # that loaded a legacy page still sends a base the guard can compare. Without
    # it the field is simply absent and the protection never engages on exactly
    # the pages that have been sitting there longest.
    cfg = normalize_page_rev(cfg)
    # E4 1b-2 + E18-S3: strip columns the caller's REAL role may not see
    # (per-column visibleTo AND table-global field_meta roleAccess), so
    # hidden columns never reach the client (config GET path).
    # T1743: the ROLE SET, the same predicate /data judges by -- a representative
    # single role made config and data disagree for a multi-role user.
    cfg = _perm_strip_cols(cfg, _perm_gate_roles(user), user.get('tenant_id'))
    # T2426: views / sections / widgets the role may not see do not travel either.
    from .table_reach import unrestricted
    if not unrestricted(user):
        from .page_role_strip import strip_blocked_pieces
        cfg = strip_blocked_pieces(cfg, _perm_gate_roles(user))
    if not can_design(user):   # T2693
        from .page_role_strip import trim_buttons
        cfg = trim_buttons(cfg, user)
    # T137 S3: stamp per-tenant file tokens onto config-stored images
    # (Image widget fileName). Never persisted -- save strips them.
    try:
        from .file_tokens import enrich_config_images
        enrich_config_images(cfg, user.get('tenant_id'))
    except Exception:
        pass
    return _config_response(cfg, request)


def _stored_file_names(page_id, tenant_id):
    """fileName values of this page as stored (draft and live), for the save check."""
    from .file_tokens import config_file_names
    out = set()
    for ns in (NS_DRAFT, NS_LIVE):
        path = _path(page_id, tenant_id, ns)
        if os.path.exists(path):
            try:
                with open(path, encoding='utf-8') as f:
                    config_file_names(json.load(f), out)
            except (OSError, ValueError) as e:
                swallow("router_pageconfig._stored_file_names", e)
    return out


def draft_for_restore(page_id, tenant_id):
    """T2434: the draft of `page_id` as the review's Undo must write it back --
    what GET ?draft=1 serves the designer, read by the SERVER when a proposal
    takes the `applying` lock, so the client never supplies it. Same normalizers
    as the GET; no role strip and no file signing (the owner's undo restores the
    whole page, and save strips tokens anyway). A page with no draft file reads
    as {'_missing': True}: the undo then refuses, as it always did."""
    path = _path(page_id, tenant_id, NS_DRAFT)
    if not os.path.exists(path):
        return {'_missing': True}
    with open(path, encoding='utf-8') as f:
        cfg = json.load(f)
    cfg = normalize_page_id(cfg, page_id)
    cfg = normalize_page_config(cfg)
    cfg = normalize_legacy_full_bleed(cfg)
    cfg = normalize_legacy_section_filters(cfg)
    cfg = scale_grid_vertical(cfg)
    return normalize_page_rev(cfg)


from .history_names import reserve_snapshot  # noqa: E402  (T2446)

_HISTORY_KEEP = 20


def _backup_prev(path: str, page_id: str, actor=None) -> None:
    """Safety net: before overwriting a page-config, copy the current file into a
    rotational per-page history dir (`.history/<pageId>/<epoch_ms>.json`) so ANY
    overwrite -- a bad save, a save/nav race, a parallel session, a designer
    mistake -- is reversible in seconds. The publish `versions/` snapshots only
    fire at publish time, so draft overwrites BETWEEN publishes were previously
    unrecoverable. Best-effort: a history failure must never block the save the
    user asked for. Leading-dot dir is ignored by the exact-path config reader."""
    try:
        if not os.path.exists(path):
            return
        hist_dir = os.path.join(os.path.dirname(path), '.history', _safe_page_id(page_id))   # T2512: whoever the caller is
        os.makedirs(hist_dir, exist_ok=True)
        snap = reserve_snapshot(hist_dir)   # T2446: first free ms, never overwrites a sibling
        shutil.copy2(path, snap)
        # T2071: when the write replacing this snapshot comes from an AI
        # proposal, say so next to it (<epoch>.meta.json) -- the version list
        # labels the step "AI (connector X) at the request of Y" from this,
        # and nothing else in the file records who overwrote whom.
        from .provenance import history_sidecar
        history_sidecar(snap, actor=actor)
        snaps = sorted(
            (e for e in os.listdir(hist_dir) if e.endswith('.json')),
            reverse=True,
        )
        for stale in snaps[_HISTORY_KEEP:]:
            try:
                os.remove(os.path.join(hist_dir, stale))
            except OSError:
                pass
    except Exception:
        pass


@router.post('/api/page-config/{page_id}')
def save_page_config(request: Request, page_id: str, body: dict, user=Depends(require_auth)):
    if not can_design(user):
        raise HTTPException(status_code=403, detail='Interface design requires the designer capability')
    # T2426: View-As lives in the SESSION, so it holds for every tab. The GET above
    # serves a designer in View-As the page CUT DOWN for the previewed role (columns
    # and, since T2426, views / sections / widgets). A tab that refetched during
    # someone else's View-As and saves after it ended would write that cut-down copy
    # over the real page: the rev guard cannot see it (stripping does not change the
    # rev). While View-As is on nothing is written; the message says what to do.
    # T2463 (R2-36): ask "is this a preview" directly. Comparing gate_roles with
    # effective_roles broke at T2416 -- gate_roles adds 'owner' for every builder, so
    # a non-owner designer always differed and got 409 on every save.
    from .permissions_common import view_as_preview
    if view_as_preview(user):
        raise HTTPException(status_code=409, detail={
            'error': 'view_as_active',
            'message': 'View-As is on, so this page was shown cut down for the previewed role and cannot be saved.',
            'hint': 'Leave View-As, reload the page and apply the change again.'})
    from .pat_inverse_guard import guard_page_save
    guard_page_save(user, page_id, body)   # T2438: + the approved body, once; T2147 (S-20): a PAT writes only the pages of the proposal it drives
    # T137 S3: client state legitimately carries GET-minted fileSig/fileExp on
    # image configs; strip before validate/persist so tokens never hit disk.
    try:
        from .file_tokens import strip_config_tokens
        strip_config_tokens(body)
    except Exception:
        pass
    body.pop('_missing', None)   # T1809: a GET-only signal (_unsaved_page), never persisted
    # T2434: a config image names a media file; anything but a plain media name
    # (a path, '../', a URL) is never one the upload produced. Ownership itself is
    # judged when the config is READ (file_tokens.owned_names): a name the tenant
    # does not own is stored but never signed, so it cannot reach another
    # company's file -- refusing it here would only lose the designer's other edits.
    from .file_tokens import VALID_NAME, config_file_names, pin_cutoff
    _names = config_file_names(body)
    # A malformed name the stored page already carries (an image nobody touched)
    # does not block the save; only a NEW one is refused.
    _bad = sorted(n for n in _names if not VALID_NAME.match(n)
                  and n not in _stored_file_names(page_id, user.get('tenant_id')))
    if _names:
        try:
            pin_cutoff()
        except PgError as e:
            swallow("router_pageconfig.pin_cutoff", e)
    if _bad:
        raise HTTPException(status_code=422, detail={'errors': [
            'An image in this page refers to a file name that is not valid. '
            'Upload the image again.']})
    canonicalize_chart_field_ids(body)   # T2214: bare "8704" -> "field_8704" before validate/persist
    errs = validate_page_config(body)
    if errs:
        raise HTTPException(status_code=422, detail={'errors': errs})
    # Identity guard: the body carries its own top-level pageId (stamped on GET /
    # default). A debounced save that fires AFTER the editor navigated away used
    # to POST the OLD page's config to the NEW page's URL, silently overwriting an
    # unrelated page (a Faktury table clobbered the Przeglad dashboard this way).
    # The file is named by the URL page_id; refuse any body that declares itself a
    # different page. Fail-open only when the body omits pageId (legacy). No
    # legitimate flow writes page A's config to page B's file -- duplicating a
    # page goes through the dedicated endpoint below, which re-stamps pageId on
    # the copy, so the identity invariant holds there too.
    body_pid = body.get('pageId')
    if body_pid and body_pid != page_id:
        raise HTTPException(status_code=409, detail={
            'error': 'pageId mismatch: refusing to overwrite a different page',
            'url_page_id': page_id,
            'body_page_id': body_pid,
        })
    # T94: stamp the grid resolution on write (pure stamp -- the frontend already
    # emits res-2 coordinates, so we must NOT re-scale here; the stamp just makes
    # the read-path scaler treat this file as already-normalized).
    body['_gridRes'] = GRID_RES
    # T58: writes always target the draft namespace (live is published-only).
    path = _path(page_id, user.get('tenant_id'), NS_DRAFT)
    stored = read_json_or_empty(path)
    # T1767: this endpoint writes the WHOLE page. Two designers on one page -- or
    # a designer and the Operator's page.save -- used to overwrite each other in
    # silence, and the loser's evidence was only that their work was gone. A
    # payload built on a revision storage has moved past is refused, not merged:
    # a page config has no item identity to merge BY, so "merge" would mean
    # guessing which of two layouts the user meant.
    #
    # ⚠ Missing rev on EITHER side lets the write through, deliberately (the
    # T1025 rule). A first save, a legacy file, or a client that does not send a
    # base cannot be PROVEN stale, and refusing on a maybe would block real work
    # to guard a hypothetical -- while the rotational .history snapshot below
    # still makes an overwrite recoverable.
    if is_stale_page_write(stored, body.get(REV_KEY)):
        raise HTTPException(status_code=409, detail={
            'error': 'stale_page_config',
            'message': 'This page was changed by someone else after you opened it.',
            'storedRev': envelope_rev(stored),
            'baseRev': body.get(REV_KEY),
            'hint': 'Load the newer version, or compare the snapshots in .history.',
            # The current config travels WITH the refusal so the client can offer
            # "load the newer one" without a second round trip -- and so a client
            # that autosaves cannot answer the 409 by re-sending what it already
            # has.
            'current': stored,
        })
    gives = button_notes.told_or_none(button_notes.news(body, stored), user.get('tenant_id'))   # T2700
    if unchanged(stored, body, REV_KEY):
        skip_audit(request)       # T2448 p4: an autosave of the same page is not an act
    body = stamp_page_rev(body, stored)
    _backup_prev(path, page_id, actor=(user.get('session') or {}).get('login'))  # rotational pre-write snapshot -> reversible saves
    write_json_atomic(path, body, ensure_ascii=False, indent=2)
    return JSONResponse({'ok': True, '_rev': body.get(REV_KEY), **({'rights': gives} if gives else {})})


@router.post('/api/page-config/{page_id}/duplicate')
def duplicate_page_config(page_id: str, body: dict, user=Depends(require_auth)):
    """T878: give a DUPLICATED nav entry its own copy of the source page.

    Duplicating a sidebar section/subsection used to clone the nav row but keep
    the source `url`, so both entries resolved to the SAME pageId -- one config
    file behind two menu items. Editing either one edited "both" (they were one
    page) and the nav lit up both entries at once, because active-state matches
    on pathname. The fix is that a duplicate gets a fresh pageId; this endpoint
    carries the CONTENT across so the copy still arrives with the widgets the
    designer expected, instead of an empty canvas.

    Copies the source's DRAFT config (falling back to LIVE for a page never
    edited since publish) into the target's DRAFT file, re-stamping the
    top-level pageId. Only that stamp is rewritten -- nested pageId references
    (stat-tile jump targets pointing at OTHER pages) are deliberately preserved.
    Never overwrites an existing target (409). A source with no saved config is
    a no-op: the target is simply born as a fresh v3 page on first GET."""
    if not can_design(user):
        raise HTTPException(status_code=403, detail='Interface design requires the designer capability')
    src_id = (body or {}).get('from')
    if not src_id or not isinstance(src_id, str):
        raise HTTPException(status_code=400, detail='Missing source pageId ("from")')
    if src_id == page_id:
        raise HTTPException(status_code=400, detail='Cannot duplicate a page onto itself')
    tid = user.get('tenant_id')
    dst = _path(page_id, tid, NS_DRAFT)
    if os.path.exists(dst):
        raise HTTPException(status_code=409, detail='Target page already has a config')
    src = _path(src_id, tid, NS_DRAFT)
    if not os.path.exists(src):
        src = _path(src_id, tid, NS_LIVE)
    if not os.path.exists(src):
        return JSONResponse({'ok': True, 'copied': False})
    with open(src, encoding='utf-8') as f:
        cfg = json.load(f)
    if not isinstance(cfg, dict):
        return JSONResponse({'ok': True, 'copied': False})
    # T1147: the copy is born with its OWN id -- that was already true, since
    # this line overwrites whatever the source declared. What was missing is the
    # REPORT: duplicating a page whose file carries a foreign id silently
    # produced a healthy copy beside an original that still cannot be saved, and
    # nobody learned the original was damaged. Read the source id before it is
    # overwritten, and let normalize_page_id say so.
    normalize_page_id(cfg, src_id)
    cfg['pageId'] = page_id
    # T1136 S5: a duplicate is born migrated - legacy full_bleed in the source
    # becomes composer + fillPage in the copy. T1142 S6: same for a legacy
    # section-filter list, which becomes userDropdowns + filterTableId.
    cfg = normalize_legacy_full_bleed(cfg)
    cfg = normalize_legacy_section_filters(cfg)
    write_json_atomic(dst, cfg, ensure_ascii=False, indent=2)
    return JSONResponse({'ok': True, 'copied': True})
