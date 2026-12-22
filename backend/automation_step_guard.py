# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/automation_step_guard.py -- T1057: what the newer step types may point at,
# checked when a step is SAVED (Baserow alone is not strict enough for two of them):
#
#   * start_workflow.workflow_id -- the panel saves with the platform's account,
#     which is a member of EVERY company's workspace, and Baserow checks the
#     workspace only when the step runs. So the target must be one of this
#     company's own automations (404), and not the automation itself (it would
#     start itself for ever).
#   * csv_file_reader.file -- Baserow accepts any text as an address: it downloads
#     it, and an address whose PATH matches a file in its own storage is read from
#     that storage, whoever owns the file (core/formula/service_file.py, 2.4.1).
#     So the panel allows one form only: the first file of a File field read by an
#     earlier step, get('previous_node.12.field_34.0') or, for a trigger (a list
#     of rows), get('previous_node.12.0.field_34.0'). A text field could carry an
#     address, so the field's TYPE is checked too.
import re

from fastapi import HTTPException

from .tenant_context import require_table_in_tenant

_FILE_REF = re.compile(r"\s*get\('previous_node\.\d+(?:\.0)?\.field_(\d+)\.0'\)\s*")
_FILE_MSG = "The CSV step can read only a File field of an earlier step. Pick it in the list."


def _formula(value) -> str:
    return str((value.get("formula") if isinstance(value, dict) else value) or "")


def _file_field_table(field_id: int):
    """Table id of a File field, None for any other (or missing) field."""
    from .pg import pg_connect
    from .schema_lookup import field_type
    conn = pg_connect()
    try:
        cur = conn.cursor()
        found = field_type(cur, field_id)
        return found[0] if found and found[1] == "filefield" else None
    finally:
        conn.close()


def _guard_file(value, tenant_id):
    text = _formula(value).strip()
    if text in ("", "''"):
        return                                    # step not filled in yet
    m = _FILE_REF.fullmatch(text)
    table = _file_field_table(int(m.group(1))) if m else None
    if table is None:
        raise HTTPException(status_code=422, detail=_FILE_MSG)
    require_table_in_tenant(table, tenant_id)


def guard_step(service, tenant_id, wf_id, app_id, assert_wf):
    """assert_wf(workflow_id, app_id) raises 404 for a workflow outside the app."""
    if not isinstance(service, dict):
        return
    if service.get("file") is not None:
        _guard_file(service["file"], tenant_id)
    target = service.get("workflow_id")
    if target is None:
        return
    try:
        target = int(target)
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="workflow_id must be a number")
    if target == int(wf_id):
        raise HTTPException(status_code=422, detail="An automation cannot start itself.")
    assert_wf(target, app_id)
