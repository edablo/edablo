# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_rawdata_views.py -- T81-S1 split: per-tenant Raw Data saved
# views (E12 D2) extracted verbatim from router_rawdata.py. Mounted by
# router_rawdata; scripts/test_raw_views.py keeps importing the helpers via
# the compat re-exports in router_rawdata.

import json
import logging
import os
import threading

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from .atomic_json import write_json_atomic   # T2443
from .deps import get_current_user
from .tenant_context import require_table_in_tenant
from .tenant_paths import raw_views_dir

from .rawdata_common import (   # noqa: F401 -- shared guards/cache/audit (T81-S1)
    _num, _require_raw_browse, _require_schema_edit,
    _require_field_in_table, invalidate_schema_cache, _schema_audit,
)


_log = logging.getLogger(__name__)
_VIEWS_LOCK = threading.Lock()   # T2408: read-rev + write as one step
router = APIRouter()



# ════════════════════════════════════════════════════════════════
# Raw Data access (Option A): browse + schema edit are derived from the
# `designer` capability (tenant_settings.can_browse_raw / can_edit_schema via
# permissions.can_design). There is no per-tenant role-grant config or
# /api/raw/settings endpoint any more — a user either has the builder
# capability or does not. The endpoint went first and the vestigial role lists
# followed in T1568, so this comment is finally true of the code as well.
# Destructive deletes are NOT owner-only: T1151 moved them onto the same bar.
# ════════════════════════════════════════════════════════════════


# ════════════════════════════════════════════════════════════════
# D2: per-tenant Raw Data saved views
# Storage: raw_views/{tableId}.json via tenant_paths.raw_views_dir — one file
# per table holding {views, viewAccess} in the same shape as a page-widget v2
# envelope (ViewTabsBar / useWidgetViews consume it as-is on the client). The
# client SANITIZES on load (intersect saved columns with the live schema, force
# type 'table', re-apply the raw flag set), so the server only normalizes
# structure, never field-level content. Same class as page_configs: developer
# UI config, NOT audited. Reads = raw browse; writes = owner-only (REAL role).
# Publish copies DEV -> LIVE via cp -r (router_system), backup.sh archives it.
# ════════════════════════════════════════════════════════════════

_RAW_VIEWS_MAX_VIEWS = 50          # sanity cap — UI never gets near this
_RAW_VIEWS_MAX_BYTES = 2_000_000   # ~2 MB serialized cap per table file


def _raw_views_path(tenant_id, table_id):
    return os.path.join(raw_views_dir(tenant_id), f"{int(table_id)}.json")


def _default_raw_views():
    """Fail-safe empty config: client falls back to its synthetic default
    'All records' view when the views list is empty."""
    return {"views": [], "viewAccess": {"defaultViewId": None, "allowUserSwitch": True}}


def _normalize_raw_views(body):
    """Structural validation/normalization of a PUT body. Raises ValueError on
    malformed input (-> 422). Keeps unknown typeConfig keys verbatim (the
    client owns that vocabulary); enforces only the envelope skeleton:
    views: list of dicts, each with a unique non-empty viewId; name/type
    coerced to safe strings; userFilter/typeConfig dicts; sort/group/
    visibleFields lists; optional hidden (bool) and roles (list of str).
    viewAccess.defaultViewId must reference an existing view (else first);
    allowUserSwitch defaults True (only explicit False disables)."""
    if not isinstance(body, dict):
        raise ValueError("Body must be an object")
    raw_views = body.get("views", [])
    if not isinstance(raw_views, list):
        raise ValueError("'views' must be a list")
    if len(raw_views) > _RAW_VIEWS_MAX_VIEWS:
        raise ValueError(f"Too many views (max {_RAW_VIEWS_MAX_VIEWS})")

    views, seen = [], set()
    for i, v in enumerate(raw_views):
        if not isinstance(v, dict):
            raise ValueError(f"views[{i}] must be an object")
        vid = v.get("viewId")
        if not isinstance(vid, str) or not vid.strip():
            raise ValueError(f"views[{i}].viewId must be a non-empty string")
        vid = vid.strip()
        if vid in seen:
            raise ValueError(f"Duplicate viewId '{vid}'")
        seen.add(vid)

        name = v.get("name")
        typ  = v.get("type")
        out = {
            "viewId":        vid,
            "name":          name.strip() if isinstance(name, str) and name.strip() else "View",
            "type":          typ if isinstance(typ, str) and typ else "table",
            "userFilter":    v.get("userFilter") if isinstance(v.get("userFilter"), dict) else {},
            "visibleFields": v.get("visibleFields") if isinstance(v.get("visibleFields"), list) else [],
            "sort":          v.get("sort") if isinstance(v.get("sort"), list) else [],
            "group":         v.get("group") if isinstance(v.get("group"), list) else [],
            "typeConfig":    v.get("typeConfig") if isinstance(v.get("typeConfig"), dict) else {},
        }
        if isinstance(v.get("hidden"), bool):
            out["hidden"] = v["hidden"]
        roles = v.get("roles")
        if isinstance(roles, list):
            out["roles"] = [r for r in roles if isinstance(r, str)]
        views.append(out)

    va_in = body.get("viewAccess")
    va_in = va_in if isinstance(va_in, dict) else {}
    default_id = va_in.get("defaultViewId")
    if default_id not in seen:
        default_id = views[0]["viewId"] if views else None
    return {
        "views": views,
        "viewAccess": {
            "defaultViewId":   default_id,
            "allowUserSwitch": va_in.get("allowUserSwitch") is not False,
        },
    }


def _stored_rev(tenant_id, table_id):
    """T2408: the revision written with the views (0 = none yet / unreadable)."""
    try:
        with open(_raw_views_path(tenant_id, table_id), "r", encoding="utf-8") as fh:
            rev = json.load(fh).get("_rev")
        return int(rev) if isinstance(rev, int) and not isinstance(rev, bool) else 0
    except (FileNotFoundError, ValueError, json.JSONDecodeError, OSError, AttributeError):
        return 0


def _load_raw_views(tenant_id, table_id):
    """Read raw_views/{tableId}.json; missing or corrupt file -> empty default
    (fail-safe: the Raw browser always has its synthetic fallback view)."""
    try:
        with open(_raw_views_path(tenant_id, table_id), "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return _normalize_raw_views(data)
    except (FileNotFoundError, ValueError, json.JSONDecodeError, OSError):
        return _default_raw_views()


def canonical_field_order(tenant_id, table_id):
    """Field KEYS ("field_<id>") in the table's CANONICAL order = the DEFAULT saved Raw Data
    view's colOrder. Empty list when the table has no saved view (callers then
    keep the PG order they already have).

    T1290. Raw Data's drag-to-reorder writes typeConfig.colOrder and nothing
    else -- PG never hears about it -- so every field picker in the app listed
    the same table in a different order than the browser the owner had arranged
    by hand. This is the read side of making that one arrangement the table's
    order everywhere. Visibility is a SEPARATE map (columns[key].visible), so a
    field hidden in Raw Data keeps its position here: hiding a field must not
    move it in the pickers, where it is still offered.

    The default view is the one the owner actually looks at (viewAccess.
    defaultViewId, first view as fallback) -- a second saved view stays local to
    itself, otherwise "which view wins" would be a coin toss.
    """
    cfg   = _load_raw_views(tenant_id, table_id)
    views = cfg.get("views") or []
    if not views:
        return []
    default_id = (cfg.get("viewAccess") or {}).get("defaultViewId")
    view  = next((v for v in views if v.get("viewId") == default_id), views[0])
    order = ((view.get("typeConfig") or {}).get("colOrder")) or []
    out, seen = [], set()
    for key in order:
        # Field KEYS ("field_9255"), not bare ints: that is the vocabulary of
        # both colOrder and the /fields payload, and converting between the two
        # is how this shipped broken the first time -- ints matched nothing, the
        # reorder silently no-opped and the endpoint still answered 200 with the
        # old order. The numeric part is still parsed, purely to reject junk.
        if not isinstance(key, str) or not key.startswith("field_"):
            continue
        try:
            int(key[6:])
        except ValueError:
            continue
        if key not in seen:
            seen.add(key)
            out.append(key)
    return out


@router.get("/api/raw/tables/{table_id}/saved-views")
def get_raw_views(table_id: int, _user=Depends(get_current_user)):
    """Saved views for one Raw Data table. Readable by anyone who may browse
    Raw Data (the views ARE the browsing surface); per-view role lists are
    display config enforced client-side, same class as page_configs widget
    visibleTo — Raw browse already grants full table access. Not audited."""
    _require_raw_browse(_user)
    require_table_in_tenant(table_id, _user["tenant_id"])
    out = _load_raw_views(_user["tenant_id"], table_id)
    out["rev"] = _stored_rev(_user["tenant_id"], table_id)
    return JSONResponse(out)


@router.put("/api/raw/tables/{table_id}/saved-views")
def put_raw_views(table_id: int, body: dict, _user=Depends(get_current_user)):
    """Replace the saved-views envelope for one table (owner-only, REAL role).
    Structural validation -> 422; write is atomic (tmp + os.replace) so a
    crash mid-write never corrupts the previous file. Developer UI config —
    NOT audited (page_configs class), unlike schema mutations."""
    _require_schema_edit(_user)
    require_table_in_tenant(table_id, _user["tenant_id"])
    try:
        norm = _normalize_raw_views(body or {})
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    payload = json.dumps(norm, indent=2, ensure_ascii=False)
    if len(payload) > _RAW_VIEWS_MAX_BYTES:
        raise HTTPException(422, {"code": 'views_config_too_large', "params": {"message": 'Views config too large'}})
    # T2408: optimistic lock. A client that sends `baseRev` (the `rev` its GET
    # answered) is refused with 409 when somebody saved in between; a client that
    # sends none (tabs opened before this change) is let through as before --
    # staleness that cannot be proven is not refused (same rule as is_stale_write).
    with _VIEWS_LOCK:
        stored = _stored_rev(_user["tenant_id"], table_id)
        base = (body or {}).get("baseRev")
        if isinstance(base, int) and not isinstance(base, bool) and stored and base != stored:
            raise HTTPException(409, {"code": "stale_views", "params": {
                "message": "Someone saved these views after you loaded them. Reload the table and apply the change again."}})
        path = _raw_views_path(_user["tenant_id"], table_id)
        try:
            write_json_atomic(path, dict(norm, _rev=stored + 1), indent=2, ensure_ascii=False)
        except OSError as exc:
            _log.warning("[raw views] save failed for table %s: %s", table_id, exc)
            raise HTTPException(502, "Failed to save views. Try again.")
    return JSONResponse(dict(norm, rev=stored + 1))
