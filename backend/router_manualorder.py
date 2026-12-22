# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_manualorder.py
# T195: manual-row-order registry. Per-table managed objects (mirror
# router_recordlayout.py). Each entry names a manual order and binds to a
# VISIBLE decimal Baserow field (field_XXXX) that holds per-row positions.
# The field is provisioned on create and deleted on explicit removal
# (reconcile-on-PUT). Deletion is LIVE-guarded: a field the PUBLISHED config
# still references is never dropped (would break LIVE before republish); such a
# field is removable after publish or directly in Baserow. Drag persistence
# PATCHes the field per-row (router_baserow); n8n reads the field like any
# other. field-ID keying is STRING. Owner/designer-gated PUT, tenant-isolated.

import os
import json
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse

from .router_auth import require_auth
from .manualorder_schema import (
    normalize_manual_orders, validate_manual_orders, default_manual_orders,
)
from .tenant_paths import manual_orders_dir, NS_DRAFT, NS_LIVE
from .tenant_context import require_table_in_tenant
from .table_reach import require_table_reachable
from .permissions import interface_namespace, can_design
from .baserow_admin import _br_j
from .atomic_json import write_json_atomic
from .pg import pg_connect
from .rawdata_common import invalidate_schema_cache

router = APIRouter()

# Fractional-index headroom before renormalization (T195 S5). Baserow number
# fields cap at 10 decimal places.
MANUAL_ORDER_DECIMALS = 10


def _table_id(raw) -> int:
    try:
        return int(raw)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail='Invalid table id')


def _path(table_id: int, tenant_id=None, namespace=NS_LIVE) -> str:
    return os.path.join(manual_orders_dir(tenant_id, namespace), f'{table_id}.json')


def _read(path):
    if not os.path.exists(path):
        return None
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def _field_ids(cfg):
    out = set()
    for o in (cfg or {}).get('orders', []) or []:
        fid = o.get('fieldId')
        if isinstance(fid, str) and fid.startswith('field_'):
            out.add(fid)
    return out


def _create_order_field(tid: int, name: str, kind: str = "field") -> str:
    """Provision a visible Baserow field to carry manual order. kind="field":
    decimal position column on the table itself (plain widgets, T195 v1).
    kind="list": long-text column holding comma-separated child row ids for one
    of this table's link fields (linked-records widgets, T195 v2 -- lives on the
    PARENT row so every parent record keeps its own child order)."""
    if kind == "list":
        body = {"type": "long_text", "name": (name or "Manual order")[:255]}
    else:
        body = {"type": "number", "name": (name or "Manual order")[:255],
                "number_decimal_places": MANUAL_ORDER_DECIMALS,
                "number_negative": False}
    created = _br_j(
        f"/api/database/fields/table/{tid}/", method="POST",
        body=body,
        raise_400_as_422=True, timeout=60,
    )
    fid = created.get("id")
    if not fid:
        raise HTTPException(502, "Baserow field create returned no id")
    return f"field_{fid}"


def _fid_num(fid):
    try:
        return int(str(fid).split("_", 1)[1])
    except (IndexError, ValueError):
        return None


# The Baserow model of the carrier field each kind provisions (see
# _create_order_field). A delete only ever removes a field of that type.
_CARRIER_MODEL = {"field": "numberfield", "list": "longtextfield"}


def _field_owners(fids) -> dict:
    """{field_<n>: (table_id, model)} for every id that exists in
    database_field and is not trashed. An id missing from the result does not
    exist (or is in the trash) -- the caller decides what that means."""
    nums = sorted({n for n in (_fid_num(f) for f in fids) if n is not None})
    if not nums:
        return {}
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute("SELECT f.id, f.table_id, ct.model FROM database_field f "
                    "JOIN django_content_type ct ON ct.id = f.content_type_id "
                    "WHERE f.id = ANY(%s) AND f.trashed = false", (nums,))
        return {f"field_{r[0]}": (int(r[1]), r[2]) for r in cur.fetchall()}
    finally:
        conn.close()


def _foreign_field_errors(cfg, tid: int, known_ids) -> list:
    """T2429: the PUT used to store any field_<n> the client sent, and the next
    PUT without it DELETED that field with the admin JWT -- any field of any
    tenant. Rules now:
    - fieldId: only an id this table's draft/live config ALREADY holds (a field
      this endpoint created). A new order sends null and gets its field from
      the server; the UI never sends anything else. Claiming an existing field
      -- even one of this table, e.g. Price -- is refused: the claim is what
      made it deletable (release review of ef010c64f).
    - linkFieldId (never deleted): must be a live field of this table."""
    errs = []
    orders = cfg.get('orders') or []
    links = [(i, o.get('linkFieldId')) for i, o in enumerate(orders)
             if isinstance(o.get('linkFieldId'), str) and o.get('linkFieldId')]
    fids = [o.get('fieldId') for o in orders if isinstance(o.get('fieldId'), str) and o.get('fieldId')]
    owners = _field_owners([v for _, v in links] + fids) if (links or fids) else {}
    for i, o in enumerate(orders):
        v = o.get('fieldId')
        if not (isinstance(v, str) and v):
            continue
        # Known, but in the config only because a pre-T2429 PUT stored it: a
        # field that still exists must be a carrier of this table. A known id
        # that is gone (deleted by hand) stays acceptable.
        want = (tid, _CARRIER_MODEL.get(o.get('kind') or 'field', 'numberfield'))
        if v not in known_ids or (v in owners and owners[v] != want):
            errs.append(f"orders[{i}] fieldId {v} is not a manual order field of this table "
                        f"(a new order gets its field from the server: send fieldId null)")
    for i, v in links:
        if (owners.get(v) or (None,))[0] != tid:
            errs.append(f"orders[{i}] linkFieldId {v} is not a field of this table")
    return errs


def _delete_order_field(fid: str, tid: int, kind: str = "field") -> bool:
    """Delete the order field -- only a live field of THIS table whose type is
    the carrier type of its kind. Checked again here, at the moment of the
    delete, because a draft written before T2429 may carry a foreign id or a
    claimed ordinary field."""
    num = _fid_num(fid)
    if num is None:
        return False
    owner = _field_owners([fid]).get(fid)
    if owner != (tid, _CARRIER_MODEL.get(kind or "field", "numberfield")):
        return False
    _br_j(f"/api/database/fields/{num}/", method="DELETE", timeout=60)
    return True


@router.get('/api/manual-orders/{table_id}')
def get_manual_orders(table_id: str, draft: int = 0, user=Depends(require_auth)):
    tid = _table_id(table_id)
    tenant_id = user.get('tenant_id')
    require_table_in_tenant(tid, tenant_id)            # 404 cross-tenant
    require_table_reachable(user, tid)                 # T2462: names of a table the role cannot open
    ns = interface_namespace(user, draft)
    cfg = _read(_path(tid, tenant_id, ns))
    if cfg is None:
        return JSONResponse(default_manual_orders(tid))
    return JSONResponse(normalize_manual_orders(cfg, tid))


@router.put('/api/manual-orders/{table_id}')
def put_manual_orders(table_id: str, body: dict, user=Depends(require_auth)):
    if not can_design(user):
        raise HTTPException(status_code=403, detail='Managing manual orders requires the designer capability')
    tid = _table_id(table_id)
    tenant_id = user.get('tenant_id')
    require_table_in_tenant(tid, tenant_id)            # 404 cross-tenant

    new_cfg = normalize_manual_orders(body, tid)

    old_draft = _read(_path(tid, tenant_id, NS_DRAFT)) or {}
    live = _read(_path(tid, tenant_id, NS_LIVE)) or {}
    old_ids = _field_ids(old_draft)
    live_ids = _field_ids(live)

    # 0) T2429: validate EVERYTHING before the first Baserow mutation -- shape,
    #    then ownership of every field id. A refused PUT creates and deletes
    #    nothing.
    errs = validate_manual_orders(new_cfg)
    if not errs:
        errs = _foreign_field_errors(new_cfg, tid, old_ids | live_ids)
    if errs:
        raise HTTPException(status_code=422, detail={'errors': errs})

    changed = False
    # 1) provision a decimal Baserow field for every new entry without one
    for o in new_cfg['orders']:
        if not o.get('fieldId'):
            o['fieldId'] = _create_order_field(tid, o.get('name'), o.get('kind') or 'field')
            changed = True

    new_ids = _field_ids(new_cfg)

    # 2) explicit removal -> delete the Baserow field, but NEVER one the
    #    published (LIVE) config still references, and never one that is not
    #    a field of this table (_delete_order_field re-checks).
    old_kind = {o.get('fieldId'): (o.get('kind') or 'field')
                for o in (old_draft.get('orders') or []) if isinstance(o, dict)}
    for fid in (old_ids - new_ids - live_ids):
        if _delete_order_field(fid, tid, old_kind.get(fid, 'field')):
            changed = True

    if changed:
        invalidate_schema_cache(tid)

    # Writes always target draft (live is published-only), mirroring record layouts.
    path = _path(tid, tenant_id, NS_DRAFT)
    write_json_atomic(path, new_cfg, ensure_ascii=False, indent=2)
    return JSONResponse({'ok': True, 'orders': new_cfg.get('orders', [])})
