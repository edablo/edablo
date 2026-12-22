# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_rawdata_deps.py -- T81-S1 split: field/table dependency
# (where-used) lookups extracted verbatim from router_rawdata.py. Mounted by
# router_rawdata; read-only, not audited -- except the T259 S2 cleanup
# endpoint at the bottom (designer-gated strip of cosmetic orphan refs).


import logging

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from .deps import get_current_user
from .tenant_context import require_table_in_tenant, hidden_table_ids   # T2408
from .permissions import can_build, blocked_cols_for_request, can_design
from .dependencies import (
    cleanup_orphan_refs, cross_table_dependants, data_dependencies, field_meta,
    field_row, reachable_config_usages, scan_configs, table_asset_usages,
    table_dependencies, tenant_table_names,
)
# T21 S4 (EDEP): automations that reference a field / table, so delete-impact
# warns instead of silently breaking a trigger condition or action mapping.
from .automation_deps import automations_using_field, automations_using_table

from .rawdata_common import (   # noqa: F401 -- shared guards/cache/audit (T81-S1)
    _num, _require_raw_browse, _require_schema_edit,
    _require_field_in_table, invalidate_schema_cache, _schema_audit,
)


_log = logging.getLogger(__name__)
router = APIRouter()



# ════════════════════════════════════════════════════════════════
# E12-display D3 + EDEP: field / table dependencies
# The engine (Baserow data graph + mtime-cached config reverse-index) lives
# in dependencies.py — extracted for EDEP so the per-field "Show
# dependencies" modal, the table-level Dependencies overview and the
# delete-impact previews share ONE implementation and ONE cache.
# Both endpoints below are READ-ONLY: browse-gated, tenant-guarded,
# not audited.
# ════════════════════════════════════════════════════════════════


def _fail(what, exc):
    """T2408: the raw error (SQL, paths) goes to the log; the browser gets a sentence."""
    if isinstance(exc, HTTPException):
        raise exc
    _log.warning("[raw deps] failed to %s: %s", what, exc)
    raise HTTPException(502, "Failed to %s. Try again; if it keeps failing, tell your administrator." % what)


def _visible_rows(user, rows):
    """Rows shaped by field_row, without those on a hidden table or a blocked column."""
    hidden = hidden_table_ids(user.get("tenant_id"))
    blocked = {}
    out = []
    for r in rows or []:
        tid = r.get("table_id") if isinstance(r, dict) else None
        if tid is not None:
            if int(tid) in hidden:
                continue
            if tid not in blocked:
                blocked[tid] = blocked_cols_for_request(user, tid)
            if r.get("field_key") in blocked[tid]:
                continue
        out.append(r)
    return out


@router.get("/api/raw/tables/{table_id}/fields/{field_id}/dependencies")
def get_field_dependencies(table_id: int, field_id: int, _user=Depends(get_current_user)):
    """Where a field is used — data graph (Baserow) + panel config index.
    Browse-gated (owner or designer), tenant-guarded, field-in-table
    guarded. Read-only; nothing is mutated or audited."""
    _require_raw_browse(_user)
    require_table_in_tenant(table_id, _user["tenant_id"])
    _require_field_in_table(field_id, table_id)
    # E18-S3: blocked field -> 404 for non-owner grants (name must not leak)
    if f"field_{field_id}" in blocked_cols_for_request(_user, table_id):
        raise HTTPException(404, "Field not found")
    meta = field_meta(field_id)
    if not meta:
        raise HTTPException(404, "Field not found")
    name, model, tbl_id, tbl_name, is_primary = meta
    try:
        data = data_dependencies(field_id)
    except Exception as exc:
        _fail("read the dependency graph", exc)
    # T1084: the index is raw; this surface answers "where will I SEE it", so
    # usages on a page that hangs off no sidebar entry are dropped (same rule
    # asset where-used has applied since T944).
    config = reachable_config_usages(scan_configs(_user["tenant_id"], f"field_{field_id}"))
    # T21 S4: automations touching this field. OWNER-ONLY -- automation
    # management is owner-gated (router_automations); don't leak workflow
    # names to a non-owner raw-browse grant. Fail-open inside the scanner.
    automations = (automations_using_field(_user["tenant_id"], field_id)
                   if can_build(_user) else [])   # T2416: Automations are a builder surface
    # T89 follow-up: the transitive CROSS-TABLE dependant closure -- the exact
    # set the relational-conversion guard (T89 S5/S6) blocks on. Surfacing it
    # here makes "type conversion is blocked / these chains would break"
    # visible while browsing dependencies, not only on Save in the field
    # editor. Shaped through field_row (same contract as used_by rows, no via/
    # broken) so the modal reuses FieldRow verbatim. Fail-open: this extra must
    # never 502 the modal.
    try:
        _rf = ((data.get("link") or {}).get("related_field") or {}).get("field_id")
        deep = [field_row(d["id"], d["name"], d["type"], d["table_id"], d["table"],
                          None, None)
                for d in cross_table_dependants(field_id, tbl_id, (_rf,))]
    except Exception:
        deep = []
    # T2408: a column (or a whole table) the caller may not see is left out of
    # the graph -- its name is what would leak. Owner and unrestricted: no-op.
    data = dict(data or {})
    for key in ("used_by", "references"):
        if isinstance(data.get(key), list):
            data[key] = _visible_rows(_user, data[key])
    deep = _visible_rows(_user, deep)
    return JSONResponse({
        "field": {
            "id":         field_id,
            "field_key":  f"field_{field_id}",
            "name":       name,
            "type":       model,
            "table_id":   tbl_id,
            "table_name": tbl_name,
            "primary":    bool(is_primary),
        },
        "data":        data,
        "deep":        deep,
        "config":      config,
        "automations": automations,
    })


@router.get("/api/raw/tables/{table_id}/dependencies")
def get_table_dependencies(table_id: int, _user=Depends(get_current_user)):
    """EDEP: table-level dependency overview — per-field usage summary (one
    grouped SQL + reverse-index lookups, never N per-field queries), link_row
    fields elsewhere pointing at this table, and panel-config usages of the
    table itself. Powers the Dependencies modal on RawDataPage and the
    table-delete impact preview. Browse-gated, tenant-guarded, read-only
    (not audited); field DETAIL stays on the per-field endpoint above."""
    _require_raw_browse(_user)
    require_table_in_tenant(table_id, _user["tenant_id"])
    name = tenant_table_names(_user["tenant_id"]).get(table_id)
    try:
        data = table_dependencies(table_id, _user["tenant_id"])
    except Exception as exc:
        _fail("read dependencies", exc)
    # E18-S3: hide role-blocked fields from the per-field summary -- their
    # NAMES would leak to non-owner browse grants. Owner: no-op.
    _blocked = blocked_cols_for_request(_user, table_id)
    if _blocked and isinstance(data.get("fields"), list):
        data["fields"] = [f for f in data["fields"]
                          if f.get("field_key") not in _blocked]
    # T21 S4: automations whose trigger/action targets this table (owner-only).
    automations = (automations_using_table(_user["tenant_id"], table_id)
                   if can_build(_user) else [])   # T2416: Automations are a builder surface
    return JSONResponse({
        "table": {"id": table_id, "name": name},
        "automations": automations,
        **data,
    })


@router.get("/api/raw/tables/{table_id}/assets/usages")
def get_table_asset_usages(table_id: int, _user=Depends(get_current_user)):
    """T944: where-used for the table's record layouts and forms -- powers the
    "used in N" badges and the naming-the-places delete confirm in the Forms /
    Layouts manager. Design-gated, NOT raw-browse-gated: the manager is a
    designer surface (its writes already require can_design via the record
    layout/form PUTs), and the payload -- page / section / widget names -- is
    exactly what a designer sees in the Designer anyway; a raw-browse grant
    without design capability has no surface that calls this. Tenant-guarded,
    read-only, not audited."""
    require_table_in_tenant(table_id, _user["tenant_id"])
    if not can_design(_user):
        raise HTTPException(403, "Interface design capability required")
    try:
        return JSONResponse(table_asset_usages(table_id, _user["tenant_id"]))
    except Exception as exc:
        _fail("read asset usages", exc)


@router.post("/api/raw/tables/{table_id}/dependencies/cleanup")
def cleanup_table_dependencies(table_id: int, body: dict,
                               _user=Depends(get_current_user)):
    """T259 S2: strip purely-cosmetic config leftovers (column order / width /
    visibility / lock / label / format entries) referencing ONE deleted field
    across this table's own configs (layouts / forms / miniatures draft+live
    + raw views). Semantic references (filters, sorts, grouping, ...) are left
    for manual resolution and keep the field listed under "Broken config
    references". Designer-gated like every interface-config write (mirrors
    router_recordlayout PUT); browse + tenant guards as the reads above.
    The engine refuses when the field is still live (400)."""
    _require_raw_browse(_user)
    require_table_in_tenant(table_id, _user["tenant_id"])
    if not can_design(_user):
        raise HTTPException(403, "Interface design capability required")
    field_key = str((body or {}).get("field_key") or "")
    try:
        res = cleanup_orphan_refs(table_id, _user["tenant_id"], field_key)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except Exception as exc:
        _fail("clean up", exc)
    return JSONResponse({"ok": True, **res})
