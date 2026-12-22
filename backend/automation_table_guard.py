# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/automation_table_guard.py -- T2459 (Gemini re-audit, R2-34): which
# tables an automation step may name.
#
#   * guard_service_table: the table must belong to the tenant (404);
#   * refuse_machine_target / refuse_machine_workflow: no step may WRITE the
#     customer registry (`tenants`) or `Tenant usage`. The panel refuses those
#     writes itself (platform_tables), but an automation runs inside Baserow as
#     the workspace bot and never asks the panel -- so a designer of the
#     management tenant could edit which databases a company owns.
#
# A step passes only when every type known for it READS; an unknown type counts
# as writing. The declared type alone is not trusted (the node's own type is
# read too), and neither is a missing table_id (the step may already have one).
# A workflow is checked again when it starts to run, because a step could have
# been saved before this guard, or in Baserow directly.
# Only the management tenant has such tables: for everybody else this returns
# before any request is made.
from fastapi import HTTPException

from .baserow_admin import _br_j
from .platform_tables import has_machine_tables, is_machine_rows
from .tenant_context import require_table_in_tenant

_READING = {"local_baserow_rows_created", "local_baserow_rows_updated",
            "local_baserow_rows_deleted", "local_baserow_fields_updated",
            "local_baserow_list_rows",
            "local_baserow_get_row", "local_baserow_aggregate_rows"}
_MSG = ("An automation cannot write to this table: edablo itself keeps the customer "
        "registry and the usage history. A step that reads it is fine.")


def guard_service_table(service, tenant_id: str):
    """A table_id named by a node service must be inside the tenant's apps (404)."""
    if isinstance(service, dict) and service.get("table_id") is not None:
        require_table_in_tenant(service["table_id"], tenant_id)


def _nodes(wf_id) -> list:
    nodes = _br_j(f"/api/automation/workflow/{wf_id}/nodes/")
    if not isinstance(nodes, list):
        raise HTTPException(status_code=503, detail="Could not read this automation's steps; "
                                                    "nothing was changed. Try again in a moment.")
    return nodes


def _refuse(node, service, tenant_id):
    """403 when the step NODE, once SERVICE is saved on it, writes a machine table."""
    own = node.get("service") or {}
    table = service["table_id"] if "table_id" in service else own.get("table_id")
    if table is None or not is_machine_rows(table, tenant_id):
        return
    types = {node.get("type"), own.get("type"), service.get("type")} - {None}
    if not types or types - _READING:
        raise HTTPException(status_code=403, detail=_MSG)


def refuse_machine_target(service, tenant_id, wf_id, node_id):
    """Saving a step."""
    if not has_machine_tables(tenant_id):
        return
    node = next((n for n in _nodes(wf_id) if n.get("id") == node_id), {})
    _refuse(node, service or {}, tenant_id)


def refuse_machine_workflow(tenant_id, wf_id):
    """Publish, test run, switching on."""
    if not has_machine_tables(tenant_id):
        return
    for node in _nodes(wf_id):
        _refuse(node, {}, tenant_id)
