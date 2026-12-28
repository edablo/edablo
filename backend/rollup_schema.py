# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/rollup_schema.py
"""What the conditional-rollup endpoints (router_rawdata_fields.py) ask of the live
schema: names, types and raw fields of every table a sidecar refers to; and for a
sorted "join text" rollup (T709) whether this Baserow can sort, and whether the user
may use the sort fields. The formulas themselves are built in conditional_rollup.py."""

from contextlib import closing

from fastapi import HTTPException

from . import conditional_rollup as _cr
from .baserow_admin import _br_j
from .observability.swallow import swallow
from .permissions import blocked_cols_for_request
from .pg import pg_connect
from .rollup_join import SORT_PROBE_FORMULA
from .scoped_cache import ScopedTTLCache

NOT_SUPPORTED = ("This Baserow cannot keep a joined text sorted: it runs without the EDABLO sort patch. "
                 "The administrator of the server can switch it on.")
NOT_CHECKED = "Baserow did not answer whether it can keep a joined text sorted. Try again in a moment."
HIDDEN_KEY = "You cannot sort by a field you have no access to"


def field_maps(table_id: int):
    """({field_id_str -> name}, {field_id_str -> type}, {field_id_str -> raw})
    for one table from the LIVE Baserow schema (admin JWT). field ids are global
    across tables, so the caller merges several tables' maps for cross-table
    (link -> target) resolution."""
    fields = _br_j(f"/api/database/fields/table/{table_id}/?limit=1000") or []
    names, types, by_id = {}, {}, {}
    for f in fields:
        fid = f.get("id")
        if fid is None:
            continue
        key = f"field_{fid}"
        names[key] = f.get("name")
        types[key] = f.get("type")
        by_id[key] = f
    return names, types, by_id


def resolve_schema(cfg, table_id):
    """Merged id->name / id->type / id->raw maps covering the host table plus every
    target table referenced by a rollup's link field. One fetch per distinct table; a
    target table that cannot be read just leaves its fields missing (-> broken)."""
    names, types, by_id = field_maps(table_id)
    seen = {int(table_id)}
    for r in cfg.get("rollups", []):
        link = by_id.get(r.get("linkFieldId"))
        if not link or link.get("type") != "link_row" or link.get("table_id") not in (None, int(table_id)):
            continue
        tt = link.get("link_row_table_id")
        if tt and int(tt) not in seen:
            seen.add(int(tt))
            try:
                tn, ty, raw = field_maps(int(tt))
            except HTTPException:
                swallow("rollup_schema.resolve_schema", table_id=int(tt))
                continue
            names.update(tn)
            types.update(ty)
            by_id.update(raw)
    return names, types, by_id


# ── where a target field lives ──────────────────────────────────────

def _homes(cur, field_ids):
    """{field id: (table id, database id)} for the ids that exist, fields in the trash too."""
    ids = sorted({int(f) for f in field_ids})
    if not ids:
        return {}
    cur.execute("SELECT f.id, f.table_id, t.database_id FROM database_field f "
                "JOIN database_table t ON t.id = f.table_id WHERE f.id = ANY(%s)", (ids,))
    return {int(r[0]): (int(r[1]), int(r[2])) for r in cur.fetchall()}


def _in_workspace(home, tenant_id):
    from .platform_tables import hidden_table_ids
    from .tenant_manager import tenant_app_ids
    return home[1] in tenant_app_ids(tenant_id) and home[0] not in hidden_table_ids(tenant_id)


def workspace_targets(cur, targets, tenant_id):
    """T2675: `targets` = {lookup key: target field id}, with only the targets whose table
    belongs to this workspace. A field in the trash of the workspace stays: it still
    describes the lookup that shows it."""
    homes = _homes(cur, targets.values())
    return {k: f for k, f in targets.items() if f in homes and _in_workspace(homes[f], tenant_id)}


NOT_IN_LINKED = "The field to show is not a field of the linked table. Pick it again."


def _number(key):
    return int(key.split("_", 1)[1]) if key else None


def settle_targets(rollups, stored_of, fields, tenant_id):
    """T2675: {index: what to store instead} for the entries whose target field is not a
    field of the linked table. The stored entry stays when its own target is sound; an
    entry whose field or link was deleted keeps being stored as it was (it is shown as
    broken), as long as nothing in it points outside the workspace.
    A count has no target, so an unsound one is taken off it."""
    olds = [stored_of(r) or {} for r in rollups]
    pairs = [(r, o) for r, o in zip(rollups, olds)]
    ids = {_number(_cr._norm_field_id(e.get("targetFieldId"))) for pair in pairs for e in pair} - {None}
    if not ids:
        return {}
    with closing(pg_connect()) as conn:
        homes = _homes(conn.cursor(), ids)

    def linked(entry):
        return (fields.get(entry.get("linkFieldId")) or {}).get("link_row_table_id")

    def in_linked(entry):
        home = homes.get(_number(_cr._norm_field_id(entry.get("targetFieldId"))))
        return bool(home and linked(entry) and home[0] == int(linked(entry)))

    def may_stay(entry):
        home = homes.get(_number(_cr._norm_field_id(entry.get("targetFieldId"))))
        return in_linked(entry) or home is None or _in_workspace(home, tenant_id)

    out = {}
    for i, (r, old) in enumerate(pairs):
        if not r.get("targetFieldId") or in_linked(r):
            continue
        same = all(old.get(k) == r.get(k) for k in ("linkFieldId", "targetFieldId"))
        if same and may_stay(r):
            continue
        if r.get("kind") == "count":
            r["targetFieldId"] = None
            continue
        out[i] = old if old and may_stay(old) else None
    return out


def evaluate(cfg, names, types, fields):
    """build_formula for every entry -> per-entry verdict list (read-only)."""
    out = []
    for r in cfg.get("rollups", []):
        res = _cr.build_formula(r, names, types, fields)
        out.append({
            "rollupId": r.get("rollupId"), "fieldId": r.get("fieldId"),
            "name": r.get("name"), "kind": r.get("kind"),
            "formula": res["formula"], "broken": res["broken"],
            "missingFields": res["missingFields"],
            "unsupportedOps": res["unsupportedOps"], "error": res["error"],
        })
    return out


# ── can this Baserow sort? ──────────────────────────────────────────
#
# The patch registers a formula function of its own, and Baserow is asked for the TYPE
# of a formula that calls it: an endpoint that saves nothing. A version number would
# say nothing: the patched and the official image are the same version. Short-lived
# cache, because the answer changes with an image switch the panel does not see.
_SUPPORT = ScopedTTLCache("rollup sort support", 60.0)


def sort_supported(table_id):
    """True / False, or None when Baserow gave no answer (never cached)."""
    hit = _SUPPORT.get("sort")
    if hit is not None:
        return hit
    try:
        res = _br_j(f"/api/database/formula/{int(table_id)}/type/", method="POST",
                    body={"name": "edablo sort probe", "formula": SORT_PROBE_FORMULA},
                    raise_400_as_422=True, timeout=15)
    except HTTPException as e:
        # "Error with formula: edablo_sort_version is not a valid function." Any other
        # refusal says nothing about sorting.
        if e.status_code == 422 and SORT_PROBE_FORMULA[:-2] in str(e.detail):
            return _SUPPORT.put("sort", False)
        swallow("rollup_schema.sort_supported", status=e.status_code)
        return None
    return _SUPPORT.put("sort", isinstance(res, dict) and res.get("formula_type") == "text")


def sort_support(table_id):
    ok = sort_supported(table_id)
    return {"supported": ok, "reason": None if ok else NOT_CHECKED if ok is None else NOT_SUPPORTED}


# ── who may use a sort field ────────────────────────────────────────
#
# Reading: nothing to do here. The key is a dependency of the generated formula, so
# permissions_fields.field_role_blocked_cols blocks the rollup for a role that may not
# read the key, like any formula. What is left is the designer who sets the rollup up.

def _hidden_keys(rollup, fields, user):
    keys = [k["fieldId"] for k in (rollup or {}).get("sort") or []]
    tables = {(fields.get(k) or {}).get("table_id") for k in keys} - {None}
    blocked = set()
    for t in tables:
        blocked |= blocked_cols_for_request(user, t)
    return [k for k in keys if k in blocked]


def sort_refusal(rollup, old, fields, table_id, user):
    """Why the sort of this entry may not be saved, or None. An order that was already
    there is kept as it is: a designer who may not see its field, or a Baserow that
    lost the patch, must not make the rest of the rollup uneditable."""
    old = old if old and old.get("linkFieldId") == rollup.get("linkFieldId") else {}
    new, was = rollup.get("sort") or [], old.get("sort") or []
    if not new or new == was:
        return None
    known = {k["fieldId"] for k in was if isinstance(k, dict)}
    if any(k not in known for k in _hidden_keys(rollup, fields, user)):
        return HIDDEN_KEY
    return sort_support(table_id)["reason"]


def mask_sort_keys(cfg, status, fields, user):
    """Mark the sort fields the user may not see and take away the formula that names
    them. The id stays, so saving the rollup again does not lose the order."""
    by_id = {s.get("rollupId"): s for s in status}
    for r in cfg.get("rollups", []):
        hidden = _hidden_keys(r, fields, user)
        if not hidden:
            continue
        r["sort"] = [{**k, "hidden": True} if k["fieldId"] in hidden else k for k in r["sort"]]
        if r.get("rollupId") in by_id:
            by_id[r["rollupId"]]["formula"] = None
