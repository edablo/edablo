# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_rawwebhooks.py -- T28 S0: classic Baserow table webhooks proxy
# Prefix: /api/raw/tables/{table_id}/webhooks* + /api/raw/webhooks/{webhook_id}
#
# Thin passthrough over Baserow's native table-webhook API (admin JWT -- the
# static database Token has NO webhook perms). Endpoints confirmed on the live
# /api/schema.json (2026-07-04):
#   GET/POST  /api/database/webhooks/table/{table_id}/            list / create
#   POST      /api/database/webhooks/table/{table_id}/test-call/  test-call
#   GET/PATCH/DELETE /api/database/webhooks/{webhook_id}/         detail+calls / update / delete
# Payload shapes (TableWebhookCreateRequest / Patched...UpdateRequest):
#   url (req on create), name (req on create), request_method (GET/POST/...),
#   include_all_events bool, events: [EventsEnum], headers: {k:v},
#   use_user_field_names bool, active bool (update only), and
#   event_config: [{event_type, fields:[field_id], views:[view_id]}]
#   -- event_config.fields = the per-field condition ("trigger only when these
#   fields changed"), CORE for the T28 transition use-case (checkbox 0->1:
#   rows.updated payload carries items + old_items; the receiver compares).
# Call log = TableWebhook.calls embedded in the GET detail response (Baserow
# keeps a bounded window server-side) -> ZERO own storage, per PROMPT_T28.
#
# Security model (PROMPT_T28 arch):
#   * Workspace-gated by REAL role/capability (permissions.can_admin_workspace --
#     owner or the `designer` capability since T1151;
#     View-As ignored). T1151 note: this used to read "stricter than raw browse",
#     which is no longer true -- both are the same gate now. The reason webhooks
#     can sit there is that a designer already reads every row through Raw Data,
#     so posting them to a URL adds reach, not access. What still guards the
#     difference is the host allowlist, not the role.
#   * table-scoped routes -> require_table_in_tenant (404 outside tenant apps).
#   * webhook-id routes -> the webhook's table_id is resolved from live PG
#     (database_tablewebhook) FIRST, then the same tenant guard runs. A webhook
#     of another tenant is treated as non-existent (404, no existence leak).
#   * body keys are whitelisted before passthrough (no smuggling unknown keys
#     into the admin-JWT call); Baserow 400 -> 422 via _humanize_br_error.

from fastapi import APIRouter, Depends, HTTPException
from .admin_audit import admin_act, audited_routes   # T2448 p4

from .deps import get_current_user
from .pg import pg_connect
from .tenant_context import require_table_in_tenant
from .baserow_admin import _br_j
from .permissions import can_admin_workspace
from .webhook_url_guard import require_tenant_webhook_url   # T2324 (SSRF)


def _require_workspace(current):
    """T1151: Webhooks is a Workspace surface the DESIGNER capability may
    reach, not owner-only. One predicate for all of them
    (permissions.can_admin_workspace) -- see it for what is deliberately
    NOT on this gate (Users / Roles / API access / Recovery)."""
    if not can_admin_workspace(current):
        raise HTTPException(403, "Workspace access required")
from .tenant_manager import tenant_app_ids

router = APIRouter(route_class=audited_routes(
    create_webhook=admin_act("webhook.create", "name", "request_method"),   # never the url or the headers
    test_call=None,                       # fires a sample payload, changes nothing stored
    update_webhook=admin_act("webhook.update", "name", "active"),
    delete_webhook=admin_act("webhook.delete"),
    reactivate_webhook=admin_act("webhook.reactivate"),
))   # T2448 p4

# TableWebhookCreateRequest / PatchedTableWebhookUpdateRequest keys (live schema).
_CREATE_KEYS = {"url", "name", "request_method", "include_all_events",
                "events", "event_config", "headers", "use_user_field_names"}
_UPDATE_KEYS = _CREATE_KEYS | {"active"}
_TEST_KEYS   = {"url", "event_type", "request_method", "headers",
                "use_user_field_names"}


def _pick(body: dict, allowed: set) -> dict:
    """Whitelist passthrough body keys; None-safe."""
    if not isinstance(body, dict):
        return {}
    return {k: v for k, v in body.items() if k in allowed}


def _webhook_table_id(webhook_id: int) -> int:
    """Resolve a webhook's owning table from live PG. 404 when the webhook does
    not exist -- indistinguishable from cross-tenant (no existence leak)."""
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute("SELECT table_id FROM database_tablewebhook WHERE id = %s",
                    (int(webhook_id),))
        row = cur.fetchone()
        if not row:
            raise HTTPException(404, "Webhook not found")
        return int(row[0])
    finally:
        conn.close()


def _stored_url(webhook_id: int):
    """T2324: the URL a saved webhook will deliver to -- re-checked whenever the
    panel is asked to (re)enable it, because DNS may have moved since it was
    saved."""
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute("SELECT url FROM database_tablewebhook WHERE id = %s", (int(webhook_id),))
        row = cur.fetchone()
        return row[0] if row else None
    finally:
        conn.close()


def _guard_table(current, table_id) -> int:
    """Owner (real role) + table inside the caller's tenant apps."""
    _require_workspace(current)
    require_table_in_tenant(table_id, current["tenant_id"])
    return int(table_id)


def _guard_webhook(current, webhook_id) -> int:
    """Owner + the webhook's table inside the caller's tenant. Returns the
    webhook id (int) after both gates pass."""
    _require_workspace(current)
    try:
        wid = int(webhook_id)
    except (TypeError, ValueError):
        raise HTTPException(404, "Webhook not found")
    tid = _webhook_table_id(wid)
    require_table_in_tenant(tid, current["tenant_id"])
    return wid


# -- Table-scoped: list / create / test-call ---------------------------------

@router.get("/api/raw/tables/{table_id}/webhooks")
def list_webhooks(table_id: int, current=Depends(get_current_user)):
    tid = _guard_table(current, table_id)
    out = _br_j(f"/api/database/webhooks/table/{tid}/")
    return out if isinstance(out, list) else []


@router.post("/api/raw/tables/{table_id}/webhooks")
def create_webhook(table_id: int, body: dict, current=Depends(get_current_user)):
    tid = _guard_table(current, table_id)
    payload = _pick(body, _CREATE_KEYS)
    if not payload.get("url") or not payload.get("name"):
        raise HTTPException(422, {"code": "backend_generic",
                                  "params": {"message": "url and name are required"}})
    require_tenant_webhook_url(payload["url"])          # T2324
    return _br_j(f"/api/database/webhooks/table/{tid}/", method="POST",
                 body=payload, raise_400_as_422=True)


@router.post("/api/raw/tables/{table_id}/webhooks/test-call")
def test_call(table_id: int, body: dict, current=Depends(get_current_user)):
    """Fire Baserow's test-call (sample payload for event_type) at the given URL;
    returns {request, response, status_code, is_unreachable} verbatim."""
    tid = _guard_table(current, table_id)
    payload = _pick(body, _TEST_KEYS)
    if not payload.get("url") or not payload.get("event_type"):
        raise HTTPException(422, {"code": "backend_generic",
                                  "params": {"message": "url and event_type are required"}})
    require_tenant_webhook_url(payload["url"])          # T2324: a test call is a send
    return _br_j(f"/api/database/webhooks/table/{tid}/test-call/", method="POST",
                 body=payload, raise_400_as_422=True)


# -- Cross-table overview (Workspace > Webhooks page) ------------------------

@router.get("/api/raw/webhooks")
def list_all_webhooks(current=Depends(get_current_user)):
    """Owner-only cross-table overview: every webhook across the tenant's bases,
    read straight from PG in one query and tagged with its table name + event
    summary. Powers the Workspace > Webhooks page -- no Baserow REST fan-out.
    Hidden tables (identity, control plane) are filtered out for parity with Raw Data."""
    _require_workspace(current)
    app_ids = tenant_app_ids(current["tenant_id"])
    if not app_ids:
        return {"webhooks": []}
    # T2434: every table the panel treats as non-existent -- the identity table
    # and, on the management tenant, the control-plane tables (platform_tables).
    from .platform_tables import hidden_table_ids
    hidden = hidden_table_ids(current["tenant_id"])
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT w.id, w.name, w.url, w.request_method, w.active,
                   w.include_all_events, w.table_id, t.name,
                   COALESCE(array_agg(e.event_type ORDER BY e.event_type)
                            FILTER (WHERE e.event_type IS NOT NULL), '{}'),
                   COALESCE(w.failed_triggers, 0)
            FROM database_tablewebhook w
            JOIN database_table t ON t.id = w.table_id
            LEFT JOIN database_tablewebhookevent e ON e.webhook_id = w.id
            WHERE t.database_id = ANY(%s) AND t.trashed = false
            GROUP BY w.id, t.name
            ORDER BY t.name ASC, w.id ASC
        """, (app_ids,))
        rows = [r for r in cur.fetchall() if int(r[6]) not in hidden]
        # T1978: the per-field condition, with field NAMES, so the overview can
        # say "rows.updated (only: Status serwis)" without a REST call per hook.
        conds = {}
        if rows:
            cur.execute("""
                SELECT e.webhook_id, e.event_type, f.id, f.name
                FROM database_tablewebhookevent e
                JOIN database_tablewebhookevent_fields ef ON ef.tablewebhookevent_id = e.id
                JOIN database_field f ON f.id = ef.field_id
                WHERE e.webhook_id = ANY(%s) AND f.trashed = false
                ORDER BY e.webhook_id, e.event_type, f."order", f.id
            """, ([r[0] for r in rows],))
            for wid, ev, fid, fname in cur.fetchall():
                c = conds.setdefault(wid, {}).setdefault(
                    ev, {"event_type": ev, "fields": [], "field_names": []})
                c["fields"].append(fid)
                c["field_names"].append(fname)
        out = []
        for r in rows:
            out.append({
                "id": r[0], "name": r[1], "url": r[2],
                "request_method": r[3], "active": r[4],
                "include_all_events": r[5],
                "table_id": r[6], "table_name": r[7],
                "events": list(r[8] or []),
                # T2152 S-33: Baserow switches a webhook off by itself after a run
                # of failed deliveries (KL-1134); the count is what tells that
                # apart from a webhook somebody paused on purpose.
                "failed_triggers": int(r[9] or 0),
                "event_config": list(conds.get(r[0], {}).values()),
            })
        return {"webhooks": out}
    finally:
        conn.close()


# -- Webhook-scoped: detail (incl. call log) / update / delete ---------------

@router.get("/api/raw/webhooks/{webhook_id}")
def get_webhook(webhook_id: int, current=Depends(get_current_user)):
    """Full webhook object; `calls` = Baserow's bounded call log (request/
    response/status per invocation) -- the S2 Call log tab reads this."""
    wid = _guard_webhook(current, webhook_id)
    return _br_j(f"/api/database/webhooks/{wid}/")


@router.patch("/api/raw/webhooks/{webhook_id}")
def update_webhook(webhook_id: int, body: dict, current=Depends(get_current_user)):
    wid = _guard_webhook(current, webhook_id)
    payload = _pick(body, _UPDATE_KEYS)
    if not payload:
        raise HTTPException(422, {"code": "backend_generic",
                                  "params": {"message": "No updatable fields in body"}})
    # T2324: a new URL is checked; so is the stored one when the webhook is being
    # switched on (send-time re-check -- the host may resolve elsewhere by now).
    if "url" in payload:
        require_tenant_webhook_url(payload["url"])
    elif payload.get("active") is True:
        require_tenant_webhook_url(_stored_url(wid))
    return _br_j(f"/api/database/webhooks/{wid}/", method="PATCH",
                 body=payload, raise_400_as_422=True)


@router.delete("/api/raw/webhooks/{webhook_id}")
def delete_webhook(webhook_id: int, current=Depends(get_current_user)):
    wid = _guard_webhook(current, webhook_id)
    _br_j(f"/api/database/webhooks/{wid}/", method="DELETE")
    return {"ok": True}


@router.post("/api/raw/webhooks/{webhook_id}/reactivate")
def reactivate_webhook(webhook_id: int, current=Depends(get_current_user)):
    """T2152 S-33 (KL-1134): turn a webhook Baserow auto-deactivated back on AND
    make sure its failure counter is back at 0. Without the reset a webhook that
    sits at the limit is switched off again by its very next failed delivery.
    Goes through Baserow's PATCH first; the counter is then read back from PG and
    only zeroed (one column, this webhook id) when PATCH left it standing."""
    wid = _guard_webhook(current, webhook_id)
    require_tenant_webhook_url(_stored_url(wid))          # T2324: send-time re-check
    _br_j(f"/api/database/webhooks/{wid}/", method="PATCH",
          body={"active": True}, raise_400_as_422=True)
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute("SELECT active, COALESCE(failed_triggers, 0) "
                    "FROM database_tablewebhook WHERE id = %s", (wid,))
        row = cur.fetchone()
        active, fails = (bool(row[0]), int(row[1])) if row else (True, 0)
        if fails:
            cur.execute("UPDATE database_tablewebhook SET failed_triggers = 0 "
                        "WHERE id = %s", (wid,))
            conn.commit()
            fails = 0
    finally:
        conn.close()
    return {"ok": True, "active": active, "failed_triggers": fails}
