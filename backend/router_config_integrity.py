# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_config_integrity.py -- T68 S1: config referential integrity API
# Prefix: /api/config
#
# POST /api/config/integrity -- validate a widget's filter condition trees
# against the live schema + per-field domain (C1-C4, see config_integrity.py).
# Owner-only (designer == owner until T63 splits them), tenant-guarded, enforced
# on the REAL role (View-As ignored). Read-only: never mutates config or data.
#
# POST /api/config/integrity/impact -- T68 S6: PROACTIVE impact of a pending
# schema change (delete / retype / removed select options / lowered rating max)
# BEFORE it is applied. Scans the stored configs that reference the field (the
# dependencies.py reverse index prefilters the files), validates each found
# condition tree twice -- against the live schema and against the simulated
# post-change schema -- and reports only the NEW breaks (sim minus live), so
# already-broken references never inflate the warning. Read-only.
#
# Body : {tableId, trees:[{source, tree}, ...]}  OR  {tableId, filters:<tree>}
#        plus optional {refs:[{source, refId, field, role, lastKnownLabel}, ...]}
#        for sort / group-by / aggregation field references (T68 S3 / S3b).
#        Multi-table widgets (multi-source StatTile) instead send
#        {groups:[{tableId, trees?, refs?}, ...]} -- each group validated against
#        its own table, every table tenant-guarded (T68 S3b).
# Resp : {ok, count, issues:[{source, conditionId|refId, field, status,
#          lastKnownLabel, lastKnownValue, operator, role, detail}]}

import os

from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import JSONResponse

from .deps import get_current_user
from .pg import pg_connect
from .tenant_context import require_table_in_tenant
from .tenant_ids import require_field_in_table   # T2443
from .permissions import can_build   # T2416
from .config_integrity import (
    validate_trees, validate_filter_tree, validate_field_refs,
    simulate_change, find_condition_trees, issue_key,
    _live_fields, _model_for_type, _UNGROUPABLE_MODELS,
)
from .dependencies import scan_configs, _safe_load_json
from .tenant_paths import interface_dir, raw_views_dir, NS_DRAFT, NS_LIVE

router = APIRouter()

# T2427: caps from the measured LIVE maximum (2026-12-17, every page config of every
# tenant, draft and live): 33 filter trees in one widget, 11 conditions in a tree,
# nesting depth 2. Set 15x / 90x / 10x above it; a refusal names the limit.
MAX_GROUPS = 100          # tables one request may check (multi-source StatTile)
MAX_TREES = 500           # filter trees in one request, all groups together
MAX_REFS = 500            # sort / group / aggregation references, all groups together
MAX_TREE_DEPTH = 20       # nesting of one tree: a recursion bomb would be a 500


def _tree_depth(tree, cap=MAX_TREE_DEPTH + 1):
    """Nesting depth of a condition tree, iteratively, stopping above `cap`."""
    depth, stack = 0, [(tree, 1)]
    while stack:
        node, d = stack.pop()
        if not isinstance(node, dict):
            continue
        depth = max(depth, d)
        if depth >= cap:
            return depth
        for c in node.get("conditions") or []:
            if isinstance(c, dict) and isinstance(c.get("conditions"), list):
                stack.append((c, d + 1))
    return depth


def check_caps(plan):
    """plan = [(tableId, trees, single_filter_tree, refs)] -> 413 naming the limit
    that was crossed. Nothing is cut silently."""
    if len(plan) > MAX_GROUPS:
        raise HTTPException(status_code=413, detail=f"Too many tables in one check (limit {MAX_GROUPS}).")
    n_trees = n_refs = 0
    for _tid, trees, single, refs in plan:
        items = [e.get("tree") if isinstance(e, dict) else None for e in trees] if isinstance(trees, list) else []
        if isinstance(single, dict):
            items.append(single)
        n_trees += len(items)
        n_refs += len(refs) if isinstance(refs, list) else 0
        if any(_tree_depth(t) > MAX_TREE_DEPTH for t in items if isinstance(t, dict)):
            raise HTTPException(status_code=413, detail=f"A filter is nested too deeply (limit {MAX_TREE_DEPTH} levels).")
    if n_trees > MAX_TREES:
        raise HTTPException(status_code=413, detail=f"Too many filters in one check (limit {MAX_TREES}).")
    if n_refs > MAX_REFS:
        raise HTTPException(status_code=413, detail=f"Too many field references in one check (limit {MAX_REFS}).")


@router.post("/api/config/integrity")
def config_integrity(body: dict = Body(...), current=Depends(get_current_user)):
    # Designer tooling (T2416): whoever may build, real identity.
    if not can_build(current):
        raise HTTPException(status_code=403, detail="Owner or designer access required")

    tenant = current["tenant_id"]
    groups = body.get("groups")
    top_tid = body.get("tableId")
    has_single = top_tid is not None
    has_groups = isinstance(groups, list)
    if not has_single and not has_groups:
        raise HTTPException(status_code=400, detail="tableId or groups required")

    # Resolve + tenant-guard every referenced table up front. A group may target
    # a different table than the widget itself (multi-source StatTile, T68 S3b),
    # so each table is guarded on its own before any reads.
    plan = []  # list of (tableId, trees, single_filter_tree, refs)
    if has_single:
        try:
            tid = int(top_tid)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="tableId must be an integer")
        require_table_in_tenant(tid, tenant)
        plan.append((tid, body.get("trees"), body.get("filters"), body.get("refs")))
    if has_groups:
        for g in groups:
            if not isinstance(g, dict):
                continue
            try:
                gtid = int(g.get("tableId"))
            except (TypeError, ValueError):
                continue
            require_table_in_tenant(gtid, tenant)
            plan.append((gtid, g.get("trees"), None, g.get("refs")))

    check_caps(plan)

    conn = pg_connect()
    try:
        cur = conn.cursor()
        issues = []
        for tid, trees, single, refs in plan:
            if isinstance(trees, list):
                issues += validate_trees(cur, tid, trees)
            elif isinstance(single, dict):
                issues += validate_filter_tree(cur, tid, single)
            if isinstance(refs, list):
                issues += validate_field_refs(cur, tid, refs)
    finally:
        conn.close()

    return JSONResponse({"ok": len(issues) == 0, "count": len(issues), "issues": issues})


# --- T68 S6: proactive impact of a PENDING field change ----------------------
# POST /api/config/integrity/impact
# Body : {tableId:int, fieldId:int, change:{kind:"delete"|"retype"|
#         "options_removed"|"rating_max", newType?, removed?:[label], newMax?}}
# Resp : {ok, count, places:[{source, label, page_id?, table_id?, section?,
#         issues:[resolver issue]}], coarse:[{source,label,page_id?,breaks:[..]}],
#         summary:{conditions, places}}
#
# Answers "what would BREAK if this change were applied" BEFORE it is applied:
# the EDEP reverse index (scan_configs) prefilters to the config files that
# mention field_XXXX at all, find_condition_trees harvests their stored filter
# trees (nearest-ancestor table context), and each tree is validated twice --
# against the live schema and against simulate_change's hypothetical one (same
# resolver, seeded domain caches). Only NEW issues (sim minus live, issue_key)
# are reported, so config that is already broken never inflates the warning.
# For a type change, ref-style usages (group-by / kanban stackBy) are flagged
# COARSELY from the index kinds -- the precise per-ref check stays with the
# reactive S3/S4 tombstones. Read-only; the write endpoints stay untouched
# (the field editor gates on this client-side with an explicit "Change anyway").
_IMPACT_KINDS = {"delete", "retype", "options_removed", "rating_max"}
_SOURCE_DIRS = {
    "record_layout": "record_layouts",
    "record_form": "record_forms",
    "record_miniature": "record_miniatures",
}
_SOURCE_PRETTY = {
    "record_layout": "Record layouts",
    "record_form": "Record forms",
    "record_miniature": "Record miniatures",
    "raw_view": "Raw data views",
}


@router.post("/api/config/integrity/impact")
def config_integrity_impact(body: dict = Body(...), current=Depends(get_current_user)):
    if not can_build(current):   # T2416
        raise HTTPException(status_code=403, detail="Owner or designer access required")
    tenant = current["tenant_id"]
    try:
        tid = int(body.get("tableId"))
        fid = int(body.get("fieldId"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="tableId and fieldId must be integers")
    require_table_in_tenant(tid, tenant)
    fid = require_field_in_table(fid, tid)   # T2427: a field id of another table / workspace is a 404, not a scan
    change = body.get("change")
    if not isinstance(change, dict) or change.get("kind") not in _IMPACT_KINDS:
        raise HTTPException(status_code=400, detail="change.kind must be one of " + ", ".join(sorted(_IMPACT_KINDS)))
    change = {**change, "fieldId": fid}

    usages = scan_configs(tenant, "field_%d" % fid)

    # Group candidate files by logical place (one entry per page / per table
    # file) so several record layouts in one {tableId}.json are scanned once.
    def _paths_for(entry):
        src = entry.get("source")
        if src == "page":
            pid = entry.get("page_id")
            return ([os.path.join(interface_dir(tenant, "page_configs", ns), "%s.json" % pid)
                     for ns in (NS_DRAFT, NS_LIVE)], None)
        if src in _SOURCE_DIRS:
            t = entry.get("table_id")
            return ([os.path.join(interface_dir(tenant, _SOURCE_DIRS[src], ns), "%s.json" % t)
                     for ns in (NS_DRAFT, NS_LIVE)], t)
        if src == "raw_view":
            t = entry.get("table_id")
            return ([os.path.join(raw_views_dir(tenant), "%s.json" % t)], t)
        return ([], None)

    groups = {}
    for e in usages:
        src = e.get("source")
        key = (src, e.get("page_id") if src == "page" else e.get("table_id"))
        if key in groups:
            continue
        paths, dflt = _paths_for(e)
        if not paths:
            continue
        label = e.get("label")
        if src != "page":
            pretty = _SOURCE_PRETTY.get(src, src)
            label = "%s: %s" % (pretty, e.get("table_name") or e.get("table_id"))
        groups[key] = {
            "source": src, "label": label,
            "page_id": e.get("page_id"), "table_id": e.get("table_id"),
            "section": e.get("section"),
            "paths": list(dict.fromkeys(paths)),   # ordered dedup (flat Northwind collapses)
            "default_table": dflt,
        }

    conn = pg_connect()
    try:
        cur = conn.cursor()
        fields_live = _live_fields(cur, tid)
        fields_sim, sim_sel, sim_rat = simulate_change(cur, tid, change, fields_live)
        live_sel, live_rat = {}, {}
        places, total = [], 0
        for g in groups.values():
            issues, seen = [], set()
            for path in g["paths"]:
                blob = _safe_load_json(path)
                if blob is None:
                    continue
                for ctx, tree in find_condition_trees(blob, g["default_table"]):
                    if ctx != tid:
                        continue   # the change only affects trees on its own table
                    live_keys = {issue_key(i) for i in
                                 validate_filter_tree(cur, tid, tree, fields_live, live_sel, live_rat)}
                    for i in validate_filter_tree(cur, tid, tree, fields_sim, sim_sel, sim_rat):
                        k = issue_key(i)
                        if k in live_keys or k in seen:
                            continue   # pre-existing break / draft+live duplicate
                        seen.add(k)
                        issues.append(i)
            if issues:
                total += len(issues)
                places.append({
                    "source": g["source"], "label": g["label"],
                    "page_id": g["page_id"], "table_id": g["table_id"],
                    "section": g["section"], "issues": issues,
                })
    finally:
        conn.close()

    coarse = []
    if change.get("kind") == "retype":
        model = _model_for_type(change.get("newType"))
        breaks_group = model in _UNGROUPABLE_MODELS
        breaks_kanban = model != "singleselectfield"
        for e in usages:
            kinds = set(e.get("kinds") or [])
            hits = []
            if breaks_group and "Group" in kinds:
                hits.append("grouping")
            if breaks_kanban and "Kanban stack" in kinds:
                hits.append("kanban stacking")
            if hits:
                coarse.append({"source": e.get("source"), "label": e.get("label"),
                               "page_id": e.get("page_id"), "breaks": hits})

    return JSONResponse({
        "ok": total == 0 and not coarse,
        "count": total,
        "places": places,
        "coarse": coarse,
        "summary": {"conditions": total, "places": len(places)},
    })
