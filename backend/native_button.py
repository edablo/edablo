# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2733 -- the Button field of Baserow (2.4 and newer): its actions live and run in Baserow.

edablo draws the button and passes the press on. The request names a CELL
{tableId, rowId, fieldId}; who may press is decided here, as for a formula button
(action_webhook_guard): the person sees the record and the field, and the field's
"Who can edit" does not lock it. From there the button decides, as for every button of
edablo (button_press): what its actions change is not judged by the person's own rights.

Baserow runs the actions as the person's own account, so its history names the person.
Its answers stay on the server; the browser gets addresses to open and nothing else."""
import time

from fastapi import APIRouter, Body, Depends, HTTPException

from . import button_address as addr
from .deps import get_current_user

router = APIRouter()
WAIT_S = 50        # below the 60 s the browser waits
_ADDRESS = "This button opens an address that edablo cannot work out. Ask the person who set it up."


def button_info(cur, field_ids):
    """{field id: {label, hasActions, opensNewTab}} of Button fields. The tables exist
    only from Baserow 2.4 on: call it when there is such a field."""
    ids = [int(f) for f in field_ids]
    if not ids:
        return {}
    cur.execute(
        "SELECT b.field_ptr_id, b.label, "
        " EXISTS (SELECT 1 FROM database_databaseworkflowaction a WHERE a.field_id = b.field_ptr_id AND NOT a.trashed), "
        " EXISTS (SELECT 1 FROM database_databaseworkflowaction a JOIN database_openurlworkflowaction o "
        "         ON o.databaseworkflowaction_ptr_id = a.id "
        "         WHERE a.field_id = b.field_ptr_id AND NOT a.trashed AND o.target = 'blank') "
        "FROM database_buttonfield b WHERE b.field_ptr_id = ANY(%s)", (ids,))
    return {int(r[0]): {"label": r[1] or "", "hasActions": bool(r[2]), "opensNewTab": bool(r[3])}
            for r in cur.fetchall()}


def add_button_info(cur, fields):
    """`button` on every Button field of a schema answer (router_baserow_schema)."""
    mine = {int(f["id"][6:]): f for f in fields if f.get("base_uidt") == "Button"}
    info = button_info(cur, mine)
    for fid, f in mine.items():
        f["button"] = info.get(fid)


def _may_press(ctx, table_id, field_id):
    """The catalogue of the table, once it is sure that this person may press this button."""
    from .pg import pg_connect
    from .permissions_fields import blocked_cols_for_request, edit_blocked_cols_for_request
    from .schema_lookup import NO_DATA_MODELS, field_catalog
    col = "field_%d" % field_id
    conn = pg_connect()
    try:
        catalog = field_catalog(conn.cursor(), table_id, every=True)
    finally:
        conn.close()
    model = next((m for f, _n, m in catalog if int(f) == field_id), None)
    if model not in NO_DATA_MODELS or col in (blocked_cols_for_request(ctx, table_id) or ()):
        raise HTTPException(status_code=404, detail="Button not found")
    if col in edit_blocked_cols_for_request(ctx, table_id):
        raise HTTPException(status_code=403, detail="Your role may not run this button")
    return catalog


def _plan(field_id):
    """{action id: tree of its address}. Refuses what could not be finished."""
    from .baserow_admin import _br_j
    actions = _br_j(f"/api/database/field/{field_id}/workflow_actions/", not_found="Button not found")
    if not actions:
        raise HTTPException(status_code=409, detail="This button has no actions yet.")
    try:
        return {a["id"]: addr.parse(a.get("url")) for a in actions if a.get("type") == "open_url"}
    except addr.Unsupported:
        raise HTTPException(status_code=422, detail=_ADDRESS)


def _said(body, otherwise):
    detail = body.get("detail") if isinstance(body, dict) else None
    return detail[:300] if isinstance(detail, str) and detail.strip() else otherwise


def _refused(code, body):
    error = body.get("error") if isinstance(body, dict) else None
    if error == "ERROR_WORKFLOW_ACTION_DISPATCH_FAILED":        # written for the person who pressed
        raise HTTPException(status_code=422, detail=_said(body, "The button could not finish."))
    if code == 409:
        raise HTTPException(status_code=409, detail="This button is already running for this record.")
    if code == 429 or error == "ERROR_MAX_JOB_COUNT_EXCEEDED":
        raise HTTPException(status_code=429, detail="Too many presses at once. Wait a moment and try again.")
    if code == 404:
        raise HTTPException(status_code=404, detail="Button or record not found")
    if code in (401, 403) or error == "ERROR_USER_NOT_IN_GROUP":
        raise HTTPException(status_code=403, detail="Baserow does not let your account run this button.")
    raise HTTPException(status_code=502, detail="Baserow could not run this button.")


def _run(ctx, field_id, row_id):
    """What Baserow answered, or None when it still works after WAIT_S."""
    from .baserow_person import as_person
    until = time.monotonic() + WAIT_S
    code, out = as_person(ctx, "POST", f"/api/database/field/{field_id}/workflow_actions/dispatch/",
                          {"row_id": row_id}, timeout=WAIT_S)
    if code == 200:
        return out
    if code != 202 or not out.get("id"):
        _refused(code, out)
    pause, job = 0.3, int(out["id"])
    while time.monotonic() < until:          # an action outside Baserow runs behind the request
        time.sleep(pause)
        pause = min(pause * 1.5, 2)
        code, out = as_person(ctx, "GET", f"/api/jobs/{job}/", timeout=10)
        if code != 200:
            continue
        if out.get("state") == "finished":
            return out
        if out.get("state") in ("failed", "cancelled"):
            said = out.get("human_readable_error")
            raise HTTPException(status_code=422, detail=str(said)[:300] if said else "The button could not finish.")
    return None


def _record(ctx, table_id, row_id, catalog):
    from .button_press import whole_row
    row = whole_row(table_id, row_id, ctx)
    return {"id": row_id, **{"field_%d" % int(f): row.get(n) for f, n, _m in catalog if n in row}}


def _addresses(ctx, plan, answer, before, table_id, row_id, catalog):
    todo = [a for a in answer.get("client_actions") or [] if a.get("type") == "open_url"]
    if not todo:
        return []
    try:
        record = _record(ctx, table_id, row_id, catalog)      # with what the actions just wrote
    except HTTPException:
        record = before                                        # the button deleted its record
    results = {str(r.get("workflow_action_id")): r for r in answer.get("results") or []}
    out = []
    for a in todo:
        try:
            tree = plan[a["id"]] if a.get("id") in plan else addr.parse(a.get("url"))
            out.append({"url": addr.address(tree, record, results),
                        "newTab": a.get("target") == "blank"})
        except (addr.NoValue, addr.Unsupported):
            raise HTTPException(status_code=422, detail="The button ran, but this record gives no valid address to open.")
    return out


@router.post("/api/actions/press-field")
def press_field(body: dict = Body(...), ctx=Depends(get_current_user)):
    from . import public_demo
    from .action_webhook_guard import _int_or_400, read_row
    from .tenant_context import require_table_in_tenant
    public_demo.refuse_outbound(ctx)
    table_id = _int_or_400(body.get("tableId"), "tableId")
    row_id = _int_or_400(body.get("rowId"), "rowId")
    field_id = _int_or_400(body.get("fieldId"), "fieldId")
    require_table_in_tenant(table_id, ctx["tenant_id"])
    catalog = _may_press(ctx, table_id, field_id)
    read_row(table_id, row_id, ctx, body.get("pageId"), body.get("widgetId"))     # 404: not theirs to see
    plan = _plan(field_id)
    before = _record(ctx, table_id, row_id, catalog) if plan else None
    answer = _run(ctx, field_id, row_id)
    if answer is None:
        return {"ok": True, "running": True, "open": []}
    return {"ok": True, "open": _addresses(ctx, plan, answer, before, table_id, row_id, catalog)}
