# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_recordlayout.py  (15th router)
# Record-detail layout storage (E1 epic, slice 0). Per-table designed layouts
# rendered by the record-detail engine (modal host + record_detail view type).
#
# Mirrors router_pageconfig.py: normalize on GET, owner-only PUT, tenant-pathed
# storage. Adds the tenant data-isolation guard (require_table_in_tenant) so a
# table_id from another tenant's Baserow app is 404 (no cross-tenant leak).
# Storage: record_layouts/{tableId}.json (per-tenant dir via tenant_paths).

import os
import json
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from .router_auth import require_auth
from .recordlayout_schema import malformed_widget_buckets, dropped_widgets, normalize_record_layouts, validate_record_layouts, default_record_layouts, scale_grid_vertical_records, GRID_RES, merge_record_layouts, stamp_record_layouts_rev, is_stale_write, collection_rev, CLICK_LAYOUT_KEY
from .tenant_paths import record_layouts_dir, NS_DRAFT, NS_LIVE
from .chart_field_ids import canonicalize_chart_field_ids   # T2214
from .tenant_context import require_table_in_tenant
from .table_reach import require_table_reachable   # T2426
from .admin_audit import admin_act, audited_routes, skip_audit, unchanged   # T2443
from .permissions import interface_namespace, can_design, strip_record_layouts_for_role
from .atomic_json import (write_json_atomic, read_json_or_empty,
                          guard_collection_not_emptied, CollectionEmptied)

router = APIRouter(route_class=audited_routes(
    put_record_layouts=admin_act('record_layout.save', 'allowEmpty'),   # T2426: who saved a layout, and when
))


def _table_id(raw) -> int:
    try:
        return int(raw)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail='Invalid table id')


def _path(table_id: int, tenant_id=None, namespace=NS_LIVE) -> str:
    return os.path.join(record_layouts_dir(tenant_id, namespace), f'{table_id}.json')


@router.get('/api/record-layouts/{table_id}')
def get_record_layouts(table_id: str, draft: int = 0, user=Depends(require_auth)):
    tid = _table_id(table_id)
    tenant_id = user.get('tenant_id')
    require_table_in_tenant(tid, tenant_id)            # 404 cross-tenant
    require_table_reachable(user, tid)                 # T2426: a role cut off from the table gets no layout of it (designers/owner pass)
    # T58: owner edit/preview-draft -> draft namespace; everyone else -> live
    # (interface_namespace forbids non-owner draft access regardless of ?draft).
    ns = interface_namespace(user, draft)
    path = _path(tid, tenant_id, ns)
    if not os.path.exists(path):
        # T44 S10: no saved layout -> a sections-mode default (one root section),
        # not the old flat auto-fields drawer. Record detail is sections-only now.
        return JSONResponse(default_record_layouts(tid))
    with open(path, encoding='utf-8') as f:
        cfg = json.load(f)
    cfg = normalize_record_layouts(cfg, tid)
    cfg = scale_grid_vertical_records(cfg)   # T94: grid res 2 (idempotent via _gridRes)
    # T1141 S9: the role gate runs HERE, on the way out, so a section or widget
    # the caller may not see never reaches the browser -- and therefore is never
    # rendered and never has its data fetched. Until this, the allowlist was
    # enforced only by RecordDetailBody hiding things client-side, which tidied
    # the view without keeping anything: the payload carried the lot.
    # Designers are exempt on purpose -- restricting a section must not delete it
    # from the canvas of the person doing the restricting (and View-As is a
    # designer-side preview, so it keeps working off the full payload).
    if not can_design(user):
        from .page_role_strip import trim_buttons
        cfg = trim_buttons(strip_record_layouts_for_role(cfg, user), user)   # T2693
    return JSONResponse(cfg)


@router.put('/api/record-layouts/{table_id}')
def put_record_layouts(request: Request, table_id: str, body: dict, allowEmpty: int = 0,
                             baseRev: int | None = None, user=Depends(require_auth)):
    if not can_design(user):
        raise HTTPException(status_code=403, detail='Interface design requires the designer capability')
    tid = _table_id(table_id)
    tenant_id = user.get('tenant_id')
    require_table_in_tenant(tid, tenant_id)            # 404 cross-tenant
    from .pat_inverse_guard import guard_record_layout_put
    guard_record_layout_put(user, tid, body)   # T2438: + the approved body, once; T2147 (S-20): a PAT only through a proposal that names this table
    # T58: writes always target draft (live is published-only).
    path = _path(tid, tenant_id, NS_DRAFT)
    stored = read_json_or_empty(path)
    # T1025 S1: see router_recordform -- a layout missing from a STALE list is
    # indistinguishable from one the user just deleted, so refuse rather than
    # resurrect (or delete) on a guess.
    if is_stale_write(stored, baseRev):
        raise HTTPException(status_code=409, detail={
            'error': 'stale_collection',
            'message': 'Someone saved these layouts after you loaded them.',
            'storedRev': collection_rev(stored),
            'baseRev': baseRev,
            'hint': 'Reload the layouts and apply the change again.',
        })
    # T1025: layer the payload onto the STORED layouts by layoutId first -- a key
    # the writing client does not model must not be read as deleted on every
    # OTHER layout. Order is load-bearing (normalize runs AFTER, so the T922 /
    # T930 retirements still fire); see merge_items_onto_stored.
    # T1666: judged on the RAW body, BEFORE normalisation. The validator below
    # runs AFTER it, and normalisation REPLACES a malformed `widgets` with {} --
    # which then validates perfectly clean, so the write answers {"ok": true} with
    # the widgets gone. Measured: a `widgets` sent as a LIST is lost in silence,
    # while an unknown TYPE survives normalisation and is refused loudly (422).
    # Shape, not type, is what goes quiet.
    # Scoped to `body`, not to the merge: what is already on disk is not this
    # caller's doing, and refusing a write over it would lock someone out.
    malformed = malformed_widget_buckets(body)
    if malformed:
        raise HTTPException(status_code=422, detail={
            'error': 'malformed_widgets',
            'message': "'widgets' must be an object keyed by widget id; saving this "
                       'would have discarded %d bucket(s) without saying so.' % len(malformed),
            'buckets': [{'where': w, 'got': t} for (w, t) in malformed],
            'hint': 'Geometry lives in `grid` as a list; `widgets` maps id -> {type, config}.',
        })
    before = merge_record_layouts(body, stored)
    cfg = normalize_record_layouts(before, tid)
    canonicalize_chart_field_ids(cfg)        # T2214: bare "8704" -> "field_8704" (chart views on the card)
    cfg['_gridRes'] = GRID_RES               # T94: stamp on write (no re-scale; client emits res-2)
    errs = validate_record_layouts(cfg)
    # T2263: a section id / widget key shared between two places is refused when
    # THIS write introduces it; twins already on disk are not the caller's doing.
    from .recordlayout_ids import new_duplicate_inner_id_errors
    errs += new_duplicate_inner_id_errors(cfg, 'layouts', 'layoutId', stored)
    if errs:
        raise HTTPException(status_code=422, detail={'errors': errs})
    # T897: an emptying envelope write needs explicit consent. Without it a client
    # that computed [] from a failed read looks exactly like a designer deleting
    # the last layout -- and the write is unrecoverable from the panel.
    try:
        guard_collection_not_emptied(path, 'layouts', cfg, allow_empty=bool(allowEmpty))
    except CollectionEmptied as exc:
        raise HTTPException(status_code=409, detail={
            'error': 'would_empty_collection',
            'message': str(exc),
            'storedCount': exc.stored_count,
            'hint': 'Resend with ?allowEmpty=1 if deleting them all is intended.',
        })
    from . import button_notes               # T2700, as in router_pageconfig
    gives = button_notes.told_or_none(button_notes.news(cfg, stored, tid), tenant_id)
    if unchanged(stored, cfg, '_rev'):
        skip_audit(request)       # T2448 p4: the same layouts saved again are not an act
    # T1025 S1: stamp LAST -- see router_recordform.
    cfg = stamp_record_layouts_rev(cfg, stored)
    write_json_atomic(path, cfg, ensure_ascii=False, indent=2)
    # T1009 S1: echo the row-click pin back. The client sends it only when it
    # CHANGES it (absent == inherit, see merge_record_layouts), so the response
    # is the only place it can read the value storage actually kept.
    # T1666 (c): normalisation may still legitimately remove something, and until
    # now it said nothing at all -- a caller reading {"ok": true} had no way to
    # learn its layout came back smaller. Names WHAT and its type, because
    # "removed 1 item" is the message nobody can act on.
    dropped = dropped_widgets(before, cfg)
    return JSONResponse({'ok': True, 'rev': cfg.get('_rev'), 'layouts': cfg.get('layouts', []),
                         **({'dropped': dropped} if dropped else {}), **({'rights': gives} if gives else {}),
                         CLICK_LAYOUT_KEY: cfg.get(CLICK_LAYOUT_KEY)})
