# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/automation_deps.py
# T21 S4 (EDEP) -- read-only scan of a tenant's Baserow automations so the
# field / table delete-impact previews can WARN "used by automation X" instead
# of letting a delete silently break a trigger condition or an action mapping
# (the archived [T21] note flags this as a HARD requirement, not "optional").
#
# Single scanner (the note's "one source of truth -- do NOT duplicate the scan
# elsewhere"): every reference is parsed here, from each node's polymorphic
# `service`, and surfaced to the existing EDEP endpoints in router_rawdata_deps.
# Placed in its own module (rather than inside dependencies.py, which is
# PG + config-file focused) because the scan is a thin, cached set of Baserow
# REST GETs -- but it stays the ONLY place automations are parsed.
#
# What counts as a reference (service shapes confirmed against the live engine
# and the panel editor's editorSerde.js):
#   * table_id  -> the trigger table / an action's target table.
#   * field ids -> field_mappings[].field_id (write targets), filter/sort
#                  `field` ids on read actions, AND field_XXXX tokens inside
#                  RuntimeFormula strings ({formula} objects: row_id, mapping
#                  values, HTTP url/body/headers, router edge conditions).
# The auto-derived `schema` / `context_data` / `sample_data` blobs are SKIPPED:
# they embed EVERY field of the referenced table, so scanning them would flag
# every column as "used" (false positives). We deliberately OVER- rather than
# under-report on the config keys we do scan -- a spurious warning is harmless,
# a missed dependency (silent break) is the exact failure this guards against.
#
# Per-tenant TTL cache; fail-open everywhere (any error -> empty -> never blocks
# a legitimate delete). No worker, no writes, no state beyond the cache.

import re

from .baserow_admin import _br_j
from .tenant_context import tenant_app_id
from .observability.swallow import swallow
from .scoped_cache import ScopedTTLCache

# Mirrors router_automations' resolver: each tenant's automations live in one
# "Panel Automations" application in the tenant's own workspace.
AUTOMATION_APP_NAME = "Panel Automations"

_FIELD_TOKEN = re.compile(r"field_(\d+)")
# Auto-derived, all-fields-of-the-table blobs -> skip (see module header).
_SKIP_KEYS = {"schema", "context_data", "sample_data"}
_TTL = 30.0
_cache = ScopedTTLCache('automation_deps', _TTL, maxsize=500)   # T2448 p5: tenant_key -> index; bounded + locked


def _node_kind_label(node_type) -> str:
    """Coarse 'how is it used' label for a node type (display + grouping)."""
    t = str(node_type or "")
    if (("rows_created" in t) or ("rows_updated" in t) or ("rows_deleted" in t)
            or ("fields_updated" in t) or t in ("periodic", "http_trigger", "manual")):
        return "trigger"
    if t == "http_request":
        return "webhook"
    if t == "router":
        return "condition"
    return "action"   # update/create/delete/get/list/aggregate row


def _collect_refs(obj, fields: set, tables: set) -> None:
    """Recursively gather field ids + table ids from a node service, skipping
    the auto-derived schema/context/sample subtrees."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in _SKIP_KEYS:
                continue
            if k in ("field_id", "field") and isinstance(v, int):
                fields.add(v)
            elif k == "table_id" and isinstance(v, int):
                tables.add(v)
            elif k == "field_ids" and isinstance(v, list):   # T1057: the watched fields
                fields.update(x for x in v if isinstance(x, int))
            _collect_refs(v, fields, tables)
    elif isinstance(obj, list):
        for it in obj:
            _collect_refs(it, fields, tables)
    elif isinstance(obj, str):
        for m in _FIELD_TOKEN.findall(obj):
            try:
                fields.add(int(m))
            except (TypeError, ValueError):
                pass


def _find_automation_app(tenant_id: str):
    """The tenant's 'Panel Automations' app dict (with embedded workflows), or
    None. READ-ONLY: never creates the app (unlike router_automations._resolve)
    -- no automations app -> no dependencies."""
    prim = tenant_app_id((tenant_id or "").strip().lower())
    if not prim:
        return None
    app = _br_j("/api/applications/%s/" % prim)
    ws_id = ((app.get("workspace") or {}).get("id")) if isinstance(app, dict) else None
    if not ws_id:
        return None
    apps = _br_j("/api/applications/")
    for a in (apps if isinstance(apps, list) else []):
        if (a.get("type") == "automation"
                and (a.get("workspace") or {}).get("id") == ws_id
                and a.get("name") == AUTOMATION_APP_NAME):
            return a
    return None


def _build_index(tenant_id: str) -> dict:
    """{by_field: {fid:[usage]}, by_table: {tid:[usage]}} for the tenant. Each
    usage = {workflow_id, name, state, kinds:[trigger|condition|action|webhook]}."""
    by_field: dict = {}
    by_table: dict = {}
    app = _find_automation_app(tenant_id)
    if not app:
        return {"by_field": by_field, "by_table": by_table}
    for wf in (app.get("workflows") or []):
        wf_id = wf.get("id")
        summary = {"workflow_id": wf_id,
                   "name": wf.get("name"),
                   "state": wf.get("state")}
        try:
            nodes = _br_j("/api/automation/workflow/%s/nodes/" % wf_id)
        except Exception:
            nodes = []
        wf_fields: dict = {}   # fid -> set(kind)
        wf_tables: dict = {}   # tid -> set(kind)
        for n in (nodes if isinstance(nodes, list) else []):
            kind = _node_kind_label(n.get("type"))
            f_ids: set = set()
            t_ids: set = set()
            _collect_refs(n.get("service") or {}, f_ids, t_ids)
            for fid in f_ids:
                wf_fields.setdefault(fid, set()).add(kind)
            for tid in t_ids:
                wf_tables.setdefault(tid, set()).add(kind)
        for fid, kinds in wf_fields.items():
            by_field.setdefault(fid, []).append({**summary, "kinds": sorted(kinds)})
        for tid, kinds in wf_tables.items():
            by_table.setdefault(tid, []).append({**summary, "kinds": sorted(kinds)})
    return {"by_field": by_field, "by_table": by_table}


def _get_index(tenant_id: str) -> dict:
    key = (tenant_id or "").strip().lower()
    c = _cache.get(key)
    if c is not None:
        return c
    try:
        idx = _build_index(tenant_id)
    except Exception:
        # Policy stays fail-open (never block a delete), but T944 is exactly
        # this shape: an empty index reads as 'nothing uses this field'.
        swallow('automation_deps._get_index', tenant_id=tenant_id)
        idx = {"by_field": {}, "by_table": {}}   # fail-open -- never block a delete
        return idx              # T2448: a failed build is not remembered (an empty index reads as 'unused')
    return _cache.put(key, idx)


def automations_using_field(tenant_id: str, field_id) -> list:
    """Automations (this tenant) that reference a field. [] on any error."""
    try:
        return _get_index(tenant_id)["by_field"].get(int(field_id), [])
    except Exception:
        swallow('automation_deps.automations_using_field', field_id=field_id)
        return []


def automations_using_table(tenant_id: str, table_id) -> list:
    """Automations (this tenant) whose trigger/action targets a table. [] on error."""
    try:
        return _get_index(tenant_id)["by_table"].get(int(table_id), [])
    except Exception:
        swallow('automation_deps.automations_using_table', table_id=table_id)
        return []
