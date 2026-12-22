# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_automations.py
# T21 Slice 0 -- owner-only, tenant-guarded passthrough over Baserow's NATIVE
# automation engine ("SCIEZKA B": the panel is ONLY a UI; execution, retries,
# scheduling and loops all stay in Baserow -- single source of truth, read on
# demand, no SSE). This router owns NO worker, NO file copies and NO state: every
# endpoint is a thin, audited passthrough to the Baserow REST API (via the admin
# JWT helper baserow_admin._br_j), wrapped by two invariants:
#
#   1. OWNER-ONLY by REAL role (permissions.effective_role) -- View-As never
#      grants automation management (same gate as snapshots / raw data).
#   2. TENANT-ISOLATED -- every table a node touches is checked with
#      tenant_context.require_table_in_tenant(table_id, tenant_id) (404 for a
#      table outside the tenant's apps), and every workflow id is verified to
#      belong to THIS tenant's automation app before it is read or mutated
#      (no cross-tenant id-guessing).
#
# Resolver: each tenant gets ONE automation application ("Panel Automations") in
# its OWN Baserow workspace (T53 reorg gave every tenant a dedicated workspace),
# carrying ONE local_baserow integration (which auto-discovers the tenant's
# database). Both are created on first use and cached per tenant. Workflows live
# inside that app; the panel never hardcodes ids.
#
# Baserow automation API quirks discovered during S0 recon (kept here so S2's
# visual editor does not have to re-learn them):
#   * A node's SERVICE is polymorphic and carries its OWN `type`. PATCHing
#     service.table_id REQUIRES that service `type` inside the service object,
#     and it must MATCH the node's real service type -- which can differ from the
#     node type: a `local_baserow_create_row` node has service type
#     `local_baserow_upsert_row`. Sending the wrong service type -> Baserow 500.
#     Callers must read the node's service.type (returned on create) and echo it.
#   * The FIRST node of a workflow must be a trigger (else 400). New workflows
#     start empty (graph == {}); the first node added auto-becomes the root.
#   * integration_id on a node's service is auto-set to the workspace's
#     local_baserow integration -- callers need not pass it.
#
# Endpoints (all under /api/automations, owner-only):
#   GET    ''                              -> list workflows (+ derived summary)
#   POST   ''                              -> create an (empty) workflow {name}
#   GET    /{wf_id}                        -> workflow detail + nodes
#   PATCH  /{wf_id}                        -> update workflow (name/state/...)
#   DELETE /{wf_id}                        -> delete workflow
#   POST   /{wf_id}/nodes                  -> add a node {type, reference_node_id?, position?}
#   PATCH  /{wf_id}/nodes/{node_id}        -> update a node {label?, service?}  (table-guarded)
#   DELETE /{wf_id}/nodes/{node_id}        -> delete a node
#   POST   /{wf_id}/publish                -> publish (async) the workflow
#   POST   /{wf_id}/test                   -> trigger a test run
#   GET    /{wf_id}/history                -> run history
import datetime as _dt
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .deps import get_current_user
from .permissions import can_admin_workspace
from .baserow_admin import _br_j
from .automation_email_keys import collect_email_keys as _collect_email_keys, revoke_collected as _revoke_collected   # T1746/T2407/T2448
from . import baserow_identity as _bid
from .tenant_context import tenant_app_id, hidden_table_ids   # T723 S0
from . import audit, automation_formula_check as _afc, automation_integration_guard as _aig   # _afc: T2205; _aig: T2438
from . import automation_url_guard as _aug, automation_table_guard as _atg   # T2407; T2459
from . import automation_step_guard as _asg, automation_test_run as _atr, automation_row_refs as _arr, automation_history as _ahi   # T1057; _arr: T2489; _ahi: T2497
from .automation_table_guard import guard_service_table as _guard_service_table
from .scoped_cache import ScopedTTLCache   # T2407

router = APIRouter(prefix="/api/automations", tags=["automations"])

AUTOMATION_APP_NAME = "Panel Automations"
_INTEGRATION_NAME = "Panel DB"

# tenant_id -> {"app_id", "integration_id", "workspace_id"} (process lifetime).
_RESOLVE_CACHE: dict = {}
# T2407: one lock per tenant around find-or-create, so two first visits cannot
# both create a "Panel Automations" app. _RESOLVE_LOCKS_GUARD guards the dict.
_RESOLVE_LOCKS: dict = {}
_RESOLVE_LOCKS_GUARD = threading.Lock()
# table_id -> name for the list summary's trigger.tableName (T2407: bounded, locked).
_TABLE_NAME_TTL = 300.0
_TABLE_NAME_CACHE = ScopedTTLCache("automation_table_name", _TABLE_NAME_TTL, maxsize=2000)


def _require_workspace(current):
    """T1151: Automations is a Workspace surface the DESIGNER capability may
    reach, not owner-only. One predicate for all of them
    (permissions.can_admin_workspace) -- see it for what is deliberately
    NOT on this gate (Users / Roles / API access / Recovery)."""
    if not can_admin_workspace(current):
        raise HTTPException(status_code=403, detail="Workspace access required")


def _resolve(tenant_id: str) -> dict:
    """Ensure (and cache) the tenant's automation app + local_baserow integration.
    Creates them on first use in the tenant's OWN workspace. Raises 404 for an
    unknown tenant, 502 if the workspace can't be resolved."""
    key = (tenant_id or "").strip().lower()
    cached = _RESOLVE_CACHE.get(key)
    if cached:
        return cached
    with _RESOLVE_LOCKS_GUARD:
        lock = _RESOLVE_LOCKS.setdefault(key, threading.Lock())
    with lock:
        cached = _RESOLVE_CACHE.get(key)       # the first caller may have just created it
        if cached:
            return cached
        return _resolve_locked(key)


def _resolve_locked(key: str) -> dict:
    prim = tenant_app_id(key)
    if not prim:
        raise HTTPException(status_code=404, detail="Unknown tenant")
    app = _br_j(f"/api/applications/{prim}/")
    ws_id = ((app.get("workspace") or {}).get("id")) if isinstance(app, dict) else None
    if not ws_id:
        raise HTTPException(status_code=502, detail="Could not resolve tenant workspace")
    # find an existing automation app in this workspace by name
    apps = _br_j("/api/applications/")
    auto = None
    for a in (apps if isinstance(apps, list) else []):
        if (a.get("type") == "automation"
                and (a.get("workspace") or {}).get("id") == ws_id
                and a.get("name") == AUTOMATION_APP_NAME):
            auto = a
            break
    if auto is None:
        auto = _br_j(f"/api/applications/workspace/{ws_id}/", "POST",
                     {"name": AUTOMATION_APP_NAME, "type": "automation",
                      "init_with_data": False})
    auto_id = int(auto.get("id"))
    # ensure a local_baserow integration exists (it auto-discovers the tenant DB)
    integs = _br_j(f"/api/application/{auto_id}/integrations/")
    integ = None
    for i in (integs if isinstance(integs, list) else []):
        if i.get("type") == "local_baserow":
            integ = i
            break
    if integ is None:
        integ = _br_j(f"/api/application/{auto_id}/integrations/", "POST",
                      {"type": "local_baserow", "name": _INTEGRATION_NAME})
    res = {"app_id": auto_id,
           "integration_id": integ.get("id"),
           "workspace_id": int(ws_id)}
    _RESOLVE_CACHE[key] = res
    return res


def _wf_bot_integration(res, tenant_id, wf_id, wf_name):
    """T206: per-workflow local_baserow integration whose authorized_user is the
    workflow's BOT account -- the native runner then stamps created_by /
    last_modified_by with the automation's own name instead of the panel admin.
    Find-or-create by the id-based integration name 'wf:<id>' (renames never
    touch it). The authorized_user flip goes straight to PG: the REST
    integration endpoints RESET authorized_user to the calling user on every
    create/update (Baserow integration_types.py), so the admin-JWT path would
    silently undo it."""
    uid = _bid.ensure_automation_bot(tenant_id, res["workspace_id"], wf_id, wf_name)
    integ_name = f"wf:{int(wf_id)}"
    iid = None
    integs = _br_j(f"/api/application/{res['app_id']}/integrations/")
    for i in (integs if isinstance(integs, list) else []):
        if i.get("type") == "local_baserow" and i.get("name") == integ_name:
            iid = i.get("id")
            break
    if iid is None:
        integ = _br_j(f"/api/application/{res['app_id']}/integrations/", "POST",
                      {"type": "local_baserow", "name": integ_name})
        iid = integ.get("id")
    from .pg import pg_connect
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute("UPDATE integrations_localbaserowintegration "
                    "SET authorized_user_id=%s WHERE integration_ptr_id=%s "
                    "AND authorized_user_id IS DISTINCT FROM %s",
                    (uid, int(iid), uid))
        conn.commit()
        cur.close()
    finally:
        conn.close()
    return int(iid)


def _table_name(table_id) -> Optional[str]:
    """Best-effort display name for a table id (cached 5 min). None on miss."""
    if table_id is None:
        return None
    try:
        tid = int(table_id)
    except (TypeError, ValueError):
        return None
    return _TABLE_NAME_CACHE.get_or_load(tid, lambda: _load_table_name(tid))


def _load_table_name(tid: int) -> Optional[str]:
    try:
        t = _br_j(f"/api/database/tables/{tid}/")
    except Exception as exc:
        print(f"[T2407] table name of {tid} unavailable: {exc}")
        return None
    return t.get("name") if isinstance(t, dict) else None


def _assert_wf_in_tenant(wf_id: int, app_id: int) -> dict:
    """Fetch a workflow and verify it belongs to THIS tenant's automation app.
    Returns the workflow dict, or raises 404 (no cross-tenant id-guessing)."""
    # T2498: deleted meanwhile, or in another workspace -- the same answer as below, not a 502.
    wf = _br_j(f"/api/automation/workflows/{wf_id}/", not_found="Automation not found", denied_is_not_found=True)
    if not isinstance(wf, dict) or int(wf.get("automation_id") or 0) != int(app_id):
        raise HTTPException(status_code=404, detail="Automation not found")
    return wf


def _wf_node_ids(wf_id: int) -> set:
    """Set of node ids in a workflow (membership check for node ops)."""
    nodes = _br_j(f"/api/automation/workflow/{wf_id}/nodes/")
    return {n.get("id") for n in (nodes if isinstance(nodes, list) else [])}


def _summary(wf: dict, nodes: list) -> dict:
    """Derive a list-row summary from a workflow + its nodes. The trigger is the
    graph root (key '0'); every other node counts as an action."""
    graph = wf.get("graph") or {}
    root_id = graph.get("0")
    trigger = None
    action_count = 0
    for n in (nodes if isinstance(nodes, list) else []):
        svc = n.get("service") or {}
        if root_id is not None and n.get("id") == root_id:
            trigger = {"type": n.get("type"),
                       "tableId": svc.get("table_id"),
                       "tableName": _table_name(svc.get("table_id"))}
        else:
            action_count += 1
    return {
        "id": wf.get("id"),
        "name": wf.get("name"),
        "state": wf.get("state"),
        # A workflow only becomes controllable (pause/resume) once it has been
        # published at least once (published_on set) -- see the state-machine
        # note above CreateNodeReq / the S1 addendum in PROMPT_T21. "enabled"
        # reflects whether it is CURRENTLY dispatching (state=='live'), not
        # merely "has been published" -- published_on stays set while paused.
        "enabled": wf.get("state") == "live",
        "published": bool(wf.get("published_on")),
        "trigger": trigger,
        "actionCount": action_count,
    }


# -- request bodies -----------------------------------------------
class CreateWorkflowReq(BaseModel):
    name: str = "Automation"


class UpdateWorkflowReq(BaseModel):
    name: Optional[str] = None
    # LIVE-PROBE 2026-07-05 (throwaway wf 39 on northwind, resolved -- don't re-probe):
    # `state` PATCH is a NO-OP while the workflow has never been published (Baserow
    # silently keeps it 'draft' -- publishing is what flips draft->live, only via
    # POST .../publish, not a bare field write). Once published_on is set, though,
    # PATCH {state:'paused'}/{state:'live'} IS a real, working toggle (verified
    # both directions) -- that's the pause/resume affordance in AutomationRow.
    state: Optional[str] = None
    allow_test_run: Optional[bool] = None
    notification_recipient_ids: Optional[list] = None


class CreateNodeReq(BaseModel):
    type: str
    reference_node_id: Optional[int] = None
    # T144 S7: the engine's NodePosition is a STRING choice — 'south' (after
    # the reference node, the default) or 'child' (INSIDE it, when the
    # reference is a container such as an iterator).
    position: Optional[str] = None
    # T21 S5: when adding an action onto a router branch, `output` selects which
    # branch edge it hangs on. Live-probe (2026-06-20): the value is the edge's
    # `uid` -> the engine writes graph[router].next[<uid>] = [newNode]; omitting it
    # (or "") puts the node on the default/else path (next[""]). Baserow's node
    # CREATE endpoint accepts it directly (no separate move needed).
    output: Optional[str] = None


class UpdateNodeReq(BaseModel):
    label: Optional[str] = None
    service: Optional[dict] = None


# -- workflow CRUD ------------------------------------------------
@router.get("/meta")
def automations_meta(current=Depends(get_current_user)):
    """T144 S8 — deployment facts the editor needs at runtime. The HTTP
    trigger's webhook lives on the BASEROW host, not the panel host, and the
    frontend build has no reliable way to know it — the backend does
    (BASEROW_URL is how it talks to the engine)."""
    _require_workspace(current)
    return {"baserowPublicUrl": (os.environ.get("BASEROW_URL") or "").rstrip("/")}


_LIST_WORKERS = 8


def _nodes_or_empty(wf) -> list:
    try:
        nodes = _br_j(f"/api/automation/workflow/{wf.get('id')}/nodes/")
    except Exception as exc:
        print(f"[T2407] nodes of wf {wf.get('id')} unavailable: {exc}")
        return []
    return nodes if isinstance(nodes, list) else []


@router.get("")
@router.get("/")
def list_automations(current=Depends(get_current_user)):
    _require_workspace(current)
    res = _resolve(current["tenant_id"])
    app = _br_j(f"/api/applications/{res['app_id']}/")
    wfs = app.get("workflows") if isinstance(app, dict) else None
    wfs = wfs if isinstance(wfs, list) else []
    # T2407: one nodes GET per workflow was made one after another (N+1); they
    # now run side by side, at most _LIST_WORKERS at once, in the same order.
    with ThreadPoolExecutor(max_workers=max(1, min(_LIST_WORKERS, len(wfs)))) as ex:
        node_lists = list(ex.map(_nodes_or_empty, wfs))
    out = [_summary(wf, nodes) for wf, nodes in zip(wfs, node_lists)]
    return {"automations": out,
            "appId": res["app_id"],
            "integrationId": res["integration_id"]}


@router.post("")
@router.post("/")
def create_automation(req: CreateWorkflowReq, current=Depends(get_current_user)):
    _require_workspace(current)
    res = _resolve(current["tenant_id"])
    name = (req.name or "Automation").strip() or "Automation"
    wf = _br_j(f"/api/automation/{res['app_id']}/workflows/", "POST", {"name": name}, raise_400_as_422=True)
    wf = _aig.owner_gets_failures(_br_j, current["tenant_id"], res, wf)   # T2469
    try:
        # T206: provision the workflow's bot identity + integration up front.
        _wf_bot_integration(res, current["tenant_id"], wf.get("id"), wf.get("name"))
    except Exception as e:
        print(f"[T206] bot provisioning failed for new wf {wf.get('id')}: {e}")
    audit.log_change("automation.create", None, None,
                     {"workflowId": wf.get("id"), "name": wf.get("name")},
                     current=current, source="automation-config")
    return wf


@router.get("/{wf_id}")
def get_automation(wf_id: int, current=Depends(get_current_user)):
    _require_workspace(current)
    res = _resolve(current["tenant_id"])
    wf = _assert_wf_in_tenant(wf_id, res["app_id"])
    nodes = _br_j(f"/api/automation/workflow/{wf_id}/nodes/")
    integ_id = res["integration_id"]
    try:
        # T206: opening the editor lazily migrates the workflow to its own
        # bot-backed integration (backfill vector for pre-T206 automations).
        integ_id = _wf_bot_integration(res, current["tenant_id"], wf_id, wf.get("name"))
    except Exception as e:
        print(f"[T206] bot integration resolve failed wf={wf_id}: {e}")
    return {"workflow": wf,
            "nodes": _arr.with_option_text(nodes, lambda: nodes) if isinstance(nodes, list) else [],   # T2495
            "integrationId": integ_id,
            # T1760: whether the "AI prompt" step has anything behind it. Rides
            # on the editor's own GET rather than a second endpoint -- the editor
            # is the only consumer and it already asks for this workflow.
            "aiAvailable": ai_models_enabled(res)}


@router.patch("/{wf_id}")
def update_automation(wf_id: int, req: UpdateWorkflowReq,
                      current=Depends(get_current_user)):
    _require_workspace(current)
    res = _resolve(current["tenant_id"])
    _assert_wf_in_tenant(wf_id, res["app_id"])
    body: dict = {}
    if req.name is not None:
        body["name"] = req.name
    if req.state is not None:
        body["state"] = req.state
    if req.allow_test_run is not None:
        body["allow_test_run"] = req.allow_test_run
    if req.notification_recipient_ids is not None:   # T2438: workspace members only
        body["notification_recipient_ids"] = _aig.checked_recipients(req.notification_recipient_ids, res["workspace_id"])
    if not body:
        raise HTTPException(status_code=400, detail="No fields to update")
    if req.allow_test_run or req.state not in (None, "draft", "paused", "disabled"):
        _atg.refuse_machine_workflow(current["tenant_id"], wf_id)   # T2459: it starts to run
    wf = _br_j(f"/api/automation/workflows/{wf_id}/", "PATCH", body,
               raise_400_as_422=True)
    if req.name is not None:
        try:
            # T206: keep the bot's display name (= the created-by label) in sync.
            _bid.ensure_automation_bot(current["tenant_id"], res["workspace_id"],
                                       wf_id, req.name)
        except Exception as e:
            print(f"[T206] bot rename sync failed wf={wf_id}: {e}")
    audit.log_change("automation.update", None, None,
                     {"workflowId": wf_id, "changes": list(body.keys())},
                     current=current, source="automation-config")
    return wf


@router.delete("/{wf_id}")
def delete_automation(wf_id: int, current=Depends(get_current_user)):
    _require_workspace(current)
    res = _resolve(current["tenant_id"])
    _assert_wf_in_tenant(wf_id, res["app_id"])
    # T2407: every mail step takes its key with it, as delete_node does -- BEFORE
    # the delete, because afterwards the node config (the only copy) is gone.
    keys = _collect_email_keys(wf_id)     # read first: after the delete the config is gone
    _br_j(f"/api/automation/workflows/{wf_id}/", "DELETE")
    revoked, key_failed = _revoke_collected(keys, current["tenant_id"])   # T2448: only after the delete worked
    try:
        # T206: kill-switch -- the bot account is kept (created_by keeps
        # rendering on historical rows) but can no longer act.
        _bid.deactivate_automation_bot(current["tenant_id"], wf_id)
    except Exception as e:
        print(f"[T206] bot deactivation failed wf={wf_id}: {e}")
    unread = keys is None   # T2450: the mail keys could not be read -- they may still be live
    audit.log_change("automation.delete", None, None, {"workflowId": wf_id, "keysRevoked": revoked, "keysNotRevoked": key_failed, "keysUnread": unread},
                     current=current, source="automation-config")
    return {"ok": True, **({"keysNotRevoked": key_failed} if key_failed else {}), **({"keysUnread": True} if unread else {})}


# -- node ops (nested under the workflow for tenant-scoping) ------
# T1746: the pure half of the mail action (the type name, the body composer and
# its parser) lives in router_automation_email next to the route it feeds -- the
# module that owns the surface owns its wire format. Only the materialiser stays
# here, because it needs _br_j and _wf_bot_integration and moving it would make
# the two modules import each other.
from .router_automation_email import (EDABLO_EMAIL_TYPE, compose_email_body, _f)   # noqa: E402


def ai_models_enabled(res) -> bool:
    """Does this Baserow have ANY generative-AI provider configured? (T1760)

    The "AI prompt" step was offered unconditionally with nothing behind it --
    the shape smtp_email had before T1746. Measured in the container with nothing
    set: every provider reports an empty model list.

    Read from the WORKSPACE record (`generative_ai_models_enabled`), so the answer
    is DYNAMIC: the day a key reaches the production .env and the container
    restarts, the step un-greys itself with no panel deploy.

    Fail-OPEN: a false "not configured" hides a step that works, which is worse
    than offering one that might not.
    """
    try:
        ws_id = int(res.get("workspace_id") or 0)
        if not ws_id:
            return True
        for w in (_br_j("/api/workspaces/") or []):
            if int(w.get("id") or 0) != ws_id:
                continue
            per_type = w.get("generative_ai_models_enabled") or {}
            return any(bool(v) for v in per_type.values())
        return True
    except Exception as exc:
        print(f"[T1760] ai availability unknown, offering the step: {exc}")
        return True


def _materialize_email_node(res, tenant_id, wf_id, node, current, wf_name=None):
    """Fill a freshly created http_request node so it POSTs to our mail route.

    The key is minted HERE, server-side, and never makes a separate trip to the
    browser: it arrives only as part of the node config, which whoever opened
    this automation can already read. Scope 'email' is what makes that
    acceptable -- the credential sitting in the config can send mail through a
    validated, rate-limited, audited route and can do nothing else (T1743).

    Failing to mint must not leave a half-built node pretending to be a mail
    step, so the URL is only written together with the key.
    """
    from .router_automation_keys import mint_key
    from .router_public_form import _base_url_for
    node_id = node.get("id")
    login = ((current.get("session") or {}).get("login") or "").strip().lower()
    key, _kid, _created = mint_key(tenant_id, login, scope="email",
                                   label=f"automation wf{wf_id} node{node_id}")
    base = _base_url_for(tenant_id) or ""
    service = {
        # Baserow's service serializer is POLYMORPHIC: without `type` it answers
        # 500 "Unable to determine the `type` of the polymorphic data", not 400.
        # Every other path gets this for free from the editor's draftToService
        # (`type: stype`), so this is the one place that has to say it out loud.
        "type": "http_request",
        "http_method": "POST",
        "url": _f(f"'{base}/api/automations/email'"),
        "headers": [{"key": "X-Automation-Key", "value": _f(f"'{key}'")},
                    {"key": "Content-Type", "value": _f("'application/json'")}],
        "body_type": "json",
        "body_content": _f(compose_email_body("''", "''", "''", False)),
    }
    try:   # the workflow's OWN name (a blank renames its bot); T2438: 503 + key back on failure
        service["integration_id"] = _aig.pin(_wf_bot_integration, res, tenant_id, wf_id, wf_name)
    except HTTPException:
        _aig.give_back_key(key, tenant_id)
        raise
    try:
        patched = _br_j(f"/api/automation/node/{node_id}/", "PATCH",
                        {"label": "Send email (edablo)", "service": service},
                        raise_400_as_422=True)
    except Exception:
        # ⚠ The key is minted BEFORE the node can carry it, so a PATCH that fails
        # leaves a live credential attached to nothing. Observed for real: the
        # polymorphic-type 500 (fixed in this ticket) left exactly such an orphan
        # behind, and it was still active until a human noticed it in the list.
        # Give it back before re-raising.
        from .router_automation_keys import revoke_key_by_value
        try:
            revoke_key_by_value(key, tenant_id)
        except Exception as exc:
            print(f"[T1746] orphan key not revoked wf={wf_id} node={node_id}: {exc}")
        raise
    return patched if isinstance(patched, dict) and patched.get("id") else node


@router.post("/{wf_id}/nodes")
def create_node(wf_id: int, req: CreateNodeReq,
                current=Depends(get_current_user)):
    _require_workspace(current)
    res = _resolve(current["tenant_id"])
    wf = _assert_wf_in_tenant(wf_id, res["app_id"])
    # T1746: the panel type materialises as the node Baserow actually has.
    wants_email = (req.type == EDABLO_EMAIL_TYPE)
    payload: dict = {"type": "http_request" if wants_email else req.type}
    if req.reference_node_id is not None:
        payload["reference_node_id"] = req.reference_node_id
    if req.position is not None:
        payload["position"] = req.position
    if req.output is not None:
        payload["output"] = req.output     # router branch edge uid ('' = else)
    node = _br_j(f"/api/automation/workflow/{wf_id}/nodes/", "POST", payload,
                 raise_400_as_422=True)
    if wants_email:
        node = _materialize_email_node(res, tenant_id=current["tenant_id"], wf_id=wf_id,
                                       node=node, current=current,
                                       wf_name=(wf or {}).get("name"))
    audit.log_change("automation.node.create", None, None,
                     {"workflowId": wf_id, "nodeId": node.get("id"),
                      "type": req.type},
                     current=current, source="automation-config")
    return node


@router.patch("/{wf_id}/nodes/{node_id}")
def update_node(wf_id: int, node_id: int, req: UpdateNodeReq,
                current=Depends(get_current_user)):
    _require_workspace(current)
    tenant = current["tenant_id"]
    res = _resolve(tenant)
    wf = _assert_wf_in_tenant(wf_id, res["app_id"])
    if node_id not in _wf_node_ids(wf_id):
        raise HTTPException(status_code=404, detail="Node not found")
    body: dict = {}
    if req.label is not None:
        body["label"] = req.label
    if req.service is not None:
        req.service = _arr.repair_service(req.service, wf, lambda: _br_j(f"/api/automation/workflow/{wf_id}/nodes/"))   # T2489, T2495
        _guard_service_table(req.service, tenant)   # isolation: table must be ours
        _atg.refuse_machine_target(req.service, tenant, wf_id, node_id)   # T2459: no writes to the registry
        _afc.refuse_unknown_functions(req.service)  # T2205: else a bare Baserow 500
        _aug.require_step_url(req.service, tenant)   # T2407: no internal/own hosts, ports, user:pass@
        _asg.guard_step(req.service, tenant, wf_id, res["app_id"], _assert_wf_in_tenant)   # T1057
        body["service"] = dict(req.service)
        # T206: every service write runs under THIS workflow's bot integration; T2438: a
        # failure refuses the write (503), the client's integration_id never reaches Baserow.
        body["service"]["integration_id"] = _aig.pin(_wf_bot_integration, res, tenant, wf_id, wf.get("name"))
    if not body:
        raise HTTPException(status_code=400, detail="No fields to update")
    node = _br_j(f"/api/automation/node/{node_id}/", "PATCH", body,
                 raise_400_as_422=True)
    audit.log_change("automation.node.update", None, None,
                     {"workflowId": wf_id, "nodeId": node_id,
                      "fields": list(body.keys())},
                     current=current, source="automation-config")
    return node


@router.delete("/{wf_id}/nodes/{node_id}")
def delete_node(wf_id: int, node_id: int, current=Depends(get_current_user)):
    _require_workspace(current)
    res = _resolve(current["tenant_id"])
    _assert_wf_in_tenant(wf_id, res["app_id"])
    if node_id not in _wf_node_ids(wf_id):
        raise HTTPException(status_code=404, detail="Node not found")
    # T1746: a mail step carries its own credential in its config, so deleting the step must take
    # the key with it. T2448: read it before the delete (afterwards the config is gone), revoke after.
    keys = _collect_email_keys(wf_id, node_id=node_id)
    _br_j(f"/api/automation/node/{node_id}/", "DELETE")
    _revoked, key_failed = _revoke_collected(keys, current["tenant_id"])   # T2448: after the delete worked, and said when it did not
    audit.log_change("automation.node.delete", None, None,
                     {"workflowId": wf_id, "nodeId": node_id, "keysNotRevoked": key_failed, "keysUnread": keys is None},   # T2450
                     current=current, source="automation-config")
    return {"ok": True, **({"keysNotRevoked": key_failed} if key_failed else {}), **({"keysUnread": True} if keys is None else {})}


# -- lifecycle: publish / test / history -------------------------
@router.post("/{wf_id}/publish")
def publish_automation(wf_id: int, current=Depends(get_current_user)):
    _require_workspace(current)
    res = _resolve(current["tenant_id"])
    _assert_wf_in_tenant(wf_id, res["app_id"])
    _atg.refuse_machine_workflow(current["tenant_id"], wf_id)   # T2459
    out = _br_j(f"/api/automation/workflows/{wf_id}/publish/async/", "POST")
    audit.log_change("automation.publish", None, None, {"workflowId": wf_id},
                     current=current, source="automation-config")
    return out if isinstance(out, dict) else {"ok": True}


@router.post("/{wf_id}/test")
def test_automation(wf_id: int, current=Depends(get_current_user)):
    """TEST RUN of the saved draft, recorded in history with is_test_run=true.
    Waits for the next event (allow_test_run_until = the frontend's countdown) or,
    for a Manual / Periodic trigger, starts now (`started`). See automation_test_run."""
    _require_workspace(current)
    res = _resolve(current["tenant_id"])
    wf = _assert_wf_in_tenant(wf_id, res["app_id"])
    _atg.refuse_machine_workflow(current["tenant_id"], wf_id)   # T2459
    out = _atr.start(_br_j, wf_id, wf)
    audit.log_change("automation.test_arm", None, None, {"workflowId": wf_id, "started": out["started"]},
                     current=current, source="automation-config")
    return out


@router.get("/{wf_id}/history")
def automation_history(wf_id: int, current=Depends(get_current_user)):
    _require_workspace(current)
    res = _resolve(current["tenant_id"])
    _assert_wf_in_tenant(wf_id, res["app_id"])
    return _ahi.history(_br_j, wf_id)   # T2497


# ================================================================
# T21 S3 -- NL -> automation ("Claude builds my workflow").
#   POST /api/automations/generate  { prompt }  ->  { spec, notes }
# READ-ONLY: turns the owner's prose into a normalized workflow SPEC
# constrained to exactly the blocks the S2/S5 editor can edit (row/periodic
# trigger, update/create/delete row, HTTP request, one router of condition
# branches). NOTHING is written here -- the frontend materializes an accepted
# spec through the ordinary audited node endpoints above as a DRAFT the owner
# reviews in the editor and publishes explicitly (never auto-publish).
# The model works on a tenant-wide table/field catalog (ids + labels + select
# options; tables from tenant_app_ids, so catalog membership IS the tenant
# guard -- and node PATCH re-guards at materialize time anyway) and keys
# everything by NUMERIC field id. Row references use the literal token
# {{trigger}} for the not-yet-created trigger node id; the frontend
# substitutes the real id right after it creates the trigger.
# Reuses router_ai's approach 1:1: anthropic_client.call_messages (501 no key /
# 502 API error) + ai_common._fetch_schema (shared TTL schema cache).
# Model via AUTOMATION_NL_MODEL env (default below).
# ================================================================
from .ai_settings import MODEL_SONNET            # noqa: E402
from .anthropic_client import call_messages, cached_system            # noqa: E402  (T21 S3; T1753 S6)
from . import ai_output                                                # noqa: E402  T1753 S2: the one output parser
from .ai_gate import require_ai                                        # noqa: E402  T1753 S4: the one permission gate
from .ai_common import _fetch_schema                                   # noqa: E402  (T21 S3)
from .tenant_manager import tenant_app_ids, is_internal_table_name   # noqa: E402  (T21 S3; T977 fixture tables)
from .pg import pg_connect                                             # noqa: E402  (T21 S3)

_NL_DEFAULT_MODEL = MODEL_SONNET   # override via AUTOMATION_NL_MODEL
# T1753 S7 -- prompt version; bump it when the prompt text changes.
# Why, and what pins it: backend/scripts/test_ai_evals.py, section 1.
AUTOMATION_PROMPT_VERSION = 5

_NL_MAX_PROMPT = 2000
_NL_MAX_TABLES = 40      # catalog caps -- keep the prompt bounded on big tenants
_NL_MAX_FIELDS = 80
_NL_MAX_OPTIONS = 30
_NL_TRIGGERS = {"local_baserow_rows_created", "local_baserow_rows_updated",
                "local_baserow_rows_deleted", "periodic"}
_NL_INTERVALS = {"MINUTE", "HOUR", "DAY", "WEEK", "MONTH"}
_NL_ROW_ACTIONS = {"local_baserow_update_row", "local_baserow_create_row",
                   "local_baserow_delete_row"}
_NL_METHODS = {"GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"}
_NL_BODY_TYPES = {"none", "json", "raw", "form"}
# Mirrors StepCards.isWritableField (uidt families the panel never writes as a
# row-action target) plus the raw Baserow field models, belt-and-braces.
_NL_RO_UIDT = {"Rollup", "Lookup", "Count", "AutoNumber", "UUID",
               "CreatedBy", "LastModifiedBy", "CreatedTime", "LastModifiedTime"}
_NL_RO_MODEL = {"formulafield", "rollupfield", "lookupfield", "countfield",
                "autonumberfield", "uuidfield", "createdonfield",
                "lastmodifiedfield", "createdbyfield", "lastmodifiedbyfield"}


def _nl_writable(f: dict) -> bool:
    u = str(f.get("uidt") or "")
    if u.startswith("Formula") or u in _NL_RO_UIDT:
        return False
    if str(f.get("model") or "") in _NL_RO_MODEL:
        return False
    return True


def _nl_int(v, default: int) -> int:
    try:
        return int(v)
    except (ValueError, TypeError, OverflowError):   # T1300: the three ways int() refuses a value
        return default


def _nl_tables(tenant_id: str) -> list:
    """[(id, name)] of the tenant's non-trashed tables across all its bases,
    minus the identity (users) system table and the panel's own fixture tables
    (T977) -- same exclusions as Raw Data. The model must not be offered a table
    the user cannot even see."""
    app_ids = tenant_app_ids(tenant_id)
    if not app_ids:
        return []
    conn = pg_connect(connect_timeout=6)
    try:
        cur = conn.cursor()
        cur.execute(
            'SELECT id, name FROM database_table '
            'WHERE database_id = ANY(%s) AND trashed = false '
            'ORDER BY database_id, "order" ASC', (app_ids,))
        rows = cur.fetchall()
    finally:
        conn.close()
    hidden = hidden_table_ids(tenant_id)   # T723 S0: identity + management-private
    return [(int(r[0]), r[1]) for r in rows
            if int(r[0]) not in hidden and not is_internal_table_name(r[1])]


def _nl_catalog(tenant_id: str):
    """Build the model-facing catalog text + a validation map.
    Returns (catalog_text, by_tid, notes) with by_tid:
    tid -> {"name": str, "fields": {fid(int): field-dict from _fetch_schema}}."""
    tables = _nl_tables(tenant_id)
    notes = []
    if len(tables) > _NL_MAX_TABLES:
        notes.append(f"Table catalog truncated to the first {_NL_MAX_TABLES} tables")
        tables = tables[:_NL_MAX_TABLES]
    lines, by_tid = [], {}
    for tid, tname in tables:
        try:
            _, fields = _fetch_schema(tid)
        except Exception:
            continue    # skip a broken table, keep the rest usable
        fields = fields[:_NL_MAX_FIELDS]
        by_tid[tid] = {"name": tname, "fields": {f["fid"]: f for f in fields}}
        lines.append(f'TABLE "{tname}" (tableId {tid}):')
        for f in fields:
            extra = ""
            if f.get("options"):
                extra = "  options: " + ", ".join(str(o) for o in f["options"][:_NL_MAX_OPTIONS])
            elif f.get("model") == "linkrowfield":
                extra = "  (link to another table)"
            ro = "" if _nl_writable(f) else "  (READ-ONLY - never write)"
            lines.append(f'  - fieldId {f["fid"]} "{f["title"]}"  [{f["uidt"]}]{extra}{ro}')
    return "\n".join(lines), by_tid, notes


def _nl_system_prompt(catalog_text: str) -> str:
    """T1753 S6: stable block (spec shape, action rules, this tenant's table
    catalogue) carries the cache breakpoint; today's date follows it. The date
    was the fourth LINE, which put a fresh prefix in front of the whole
    catalogue every day and made the biggest part of this prompt uncacheable."""
    return cached_system(_nl_stable_prompt(catalog_text),
                         volatile="Today is " + _dt.date.today().isoformat() + ".")


def _nl_stable_prompt(catalog_text: str) -> str:
    return (
        "You convert an app owner's plain-language request into ONE automation workflow spec "
        "for the Baserow automation engine, using ONLY the building blocks below. "
        "Respond with ONLY a JSON object -- no prose, no markdown code fences.\n\n"
        "SPEC SHAPE:\n"
        "{\n"
        ' "name": "<short workflow name, in the user\'s language>",\n'
        ' "trigger": {"type":"local_baserow_rows_created"|"local_baserow_rows_updated"|"local_baserow_rows_deleted","tableId":<id>}\n'
        '          | {"type":"periodic","interval":"MINUTE"|"HOUR"|"DAY"|"WEEK"|"MONTH","hour":<0-23>,"minute":<0-59>},\n'
        ' "actions": [Action, ...],\n'
        ' "branches": [{"label":"<short>","formula":"<condition formula string>","actions":[Action, ...]}, ...],\n'
        ' "elseActions": [Action, ...],\n'
        ' "notes": ["<anything requested that these blocks cannot express, in the user\'s language>", ...]\n'
        "}\n"
        '"actions" always run; "branches" are optional IF / ELSE-IF conditions checked in order; '
        '"elseActions" run when no branch matches. Omit empty keys.\n\n'
        "Action -- exactly four kinds:\n"
        '{"type":"http_request","method":"GET|POST|PUT|DELETE|PATCH|HEAD|OPTIONS","url":V,"headers":[{"key":"<name>","value":V}],"bodyType":"none|json|raw|form","body":V}\n'
        # T1746: email is a first-class action now. It is listed BEFORE the "nothing
        # else exists" rule below, which used to name email as impossible.
        '          | {"type":"edablo_email","to":V,"subject":V,"body":V,"html":true|false}\n'
        '{"type":"local_baserow_update_row","tableId":<id>,"rowId":V,"mappings":[{"fieldId":<id>,"value":V}]}\n'
        '{"type":"local_baserow_create_row","tableId":<id>,"mappings":[{"fieldId":<id>,"value":V}]}\n'
        '{"type":"local_baserow_delete_row","tableId":<id>,"rowId":V}\n\n'
        'V (a value) = {"text":"<string>","formula":true|false}. formula=false -> a plain literal used as-is. '
        "formula=true -> a Baserow formula expression evaluated at run time.\n\n"
        "RULES:\n"
        "- Use ONLY tableId / fieldId numbers from the catalog below. Never invent ids. Never write to READ-ONLY fields.\n"
        "- A row trigger exposes the triggering row. Reference its values ONLY inside a formula (formula=true) as "
        "get('previous_node.{{trigger}}.0.field_<fieldId>') and its row id as get('previous_node.{{trigger}}.0.id'). "
        "The .0 (first row) is required: without it the value is empty. Keep the literal token {{trigger}} -- it is substituted with the real node id later.\n"
        "- \"the row that fired the trigger\" as an update/delete target -> "
        "\"rowId\": {\"text\":\"get('previous_node.{{trigger}}.0.id')\",\"formula\":true}.\n"
        "- A branch \"formula\" is a raw formula STRING (no V wrapper), e.g. "
        "get('previous_node.{{trigger}}.0.field_123.value') = 'Done'. A single select is read with .value at the end; a multi-select and a link with .*.value (names joined with commas), "
        "tested with contains(concat(',', get('previous_node.{{trigger}}.0.field_123.*.value'), ','), ',Urgent,'). Option labels are quoted strings: single quotes, an interior quote doubled ('').\n"
        "- Formulas may use Baserow functions (today(), now(), concat(), upper(), ...). Airtable functions do NOT exist.\n"
        "- The engine sees only the row's NEW values -- there is no previous/old value. If the user asks "
        "\"when X changes to Y\", the closest expressible model is \"when a row is updated\" + a branch condition "
        "\"X = Y\"; it fires on EVERY such update, not only the transition -- add a note explaining this approximation.\n"
        "- Branches never rejoin: an action that must always run belongs in \"actions\", before the branches.\n"
        "- A periodic trigger has NO row context: get('previous_node...') is unavailable; use only literals and "
        "row-free formulas, and add a note if the request needs row data on a schedule.\n"
        "- Email: use the edablo_email action. `to` may be several addresses separated by commas, and any of "
        "to/subject/body may be a formula reading the trigger row. Do NOT build email as an http_request and do "
        "NOT invent an SMTP step -- there is no working SMTP here.\n"
        "- Nothing else exists: no Slack, AI, loops, delays or cross-workflow calls. Put such requests in "
        "notes (they are reachable via an http_request to the user's own webhook -- suggest that in a note, "
        "never invent URLs).\n"
        "- Keep the workflow minimal -- nothing the user did not ask for.\n\n"
        "TENANT TABLES:\n" + catalog_text + "\n"
    )


def _nl_val(v) -> dict:
    """Coerce a model value to {text, formula} (bare strings become literals)."""
    if v is None:
        return {"text": "", "formula": False}
    if isinstance(v, dict):
        return {"text": str(v.get("text") if v.get("text") is not None else ""),
                "formula": bool(v.get("formula"))}
    return {"text": str(v), "formula": False}


def _nl_action(a, by_tid: dict, notes: list):
    """Normalize one action; returns None (and appends a note) when dropped."""
    if not isinstance(a, dict):
        return None
    t = str(a.get("type") or "")
    if t == "http_request":
        m = str(a.get("method") or "POST").upper()
        headers = []
        for h in (a.get("headers") or [])[:15]:
            if isinstance(h, dict) and str(h.get("key") or "").strip():
                headers.append({"key": str(h["key"]).strip(), "value": _nl_val(h.get("value"))})
        bt = str(a.get("bodyType") or "none")
        return {"type": t,
                "method": m if m in _NL_METHODS else "POST",
                "url": _nl_val(a.get("url")),
                "headers": headers,
                "bodyType": bt if bt in _NL_BODY_TYPES else "none",
                "body": _nl_val(a.get("body"))}
    if t == EDABLO_EMAIL_TYPE:
        # Carried as the authored parts, NOT as a composed http_request: the node
        # is materialised (and its key minted) by _materialize_email_node, which
        # is the one place that knows how to build one.
        return {"type": t,
                "to": _nl_val(a.get("to")),
                "subject": _nl_val(a.get("subject")),
                "body": _nl_val(a.get("body")),
                "html": bool(a.get("html"))}
    if t in _NL_ROW_ACTIONS:
        tid = _nl_int(a.get("tableId"), 0)
        cat = by_tid.get(tid)
        short = t.replace("local_baserow_", "").replace("_", " ")
        if not cat:
            notes.append(f"Dropped a '{short}' action: unknown table")
            return None
        out = {"type": t, "tableId": tid, "tableName": cat["name"]}
        if t != "local_baserow_create_row":
            out["rowId"] = _nl_val(a.get("rowId"))
        if t != "local_baserow_delete_row":
            mappings = []
            for m in (a.get("mappings") or [])[:40]:
                if not isinstance(m, dict):
                    continue
                fid = _nl_int(m.get("fieldId"), 0)
                f = cat["fields"].get(fid)
                if not f or not _nl_writable(f):
                    notes.append(f'Skipped writing field {m.get("fieldId")} in "{cat["name"]}" (unknown or read-only)')
                    continue
                mappings.append({"fieldId": fid, "fieldName": f["title"], "value": _nl_val(m.get("value"))})
            if not mappings:
                notes.append(f'Dropped a \'{short}\' action on "{cat["name"]}": no writable fields resolved')
                return None
            out["mappings"] = mappings
        return out
    notes.append(f"Dropped an unsupported action type: {t or '(empty)'}")
    return None


def _nl_normalize(raw, by_tid: dict):
    """Model JSON -> validated spec + merged notes. 422 when nothing usable
    survives (bad trigger / zero actions) -- the caller surfaces the detail."""
    if not isinstance(raw, dict):
        raise HTTPException(status_code=502, detail="The model returned no usable spec - try again")
    notes = [str(n).strip() for n in (raw.get("notes") or []) if str(n).strip()][:10]
    trig = raw.get("trigger") if isinstance(raw.get("trigger"), dict) else {}
    ttype = str(trig.get("type") or "")
    if ttype not in _NL_TRIGGERS:
        raise HTTPException(status_code=422, detail="Could not derive a supported trigger - try rephrasing")
    if ttype == "periodic":
        iv = str(trig.get("interval") or "DAY").upper()
        trigger = {"type": ttype,
                   "interval": iv if iv in _NL_INTERVALS else "DAY",
                   "hour": max(0, min(23, _nl_int(trig.get("hour"), 9))),
                   "minute": max(0, min(59, _nl_int(trig.get("minute"), 0)))}
    else:
        tid = _nl_int(trig.get("tableId"), 0)
        cat = by_tid.get(tid)
        if not cat:
            raise HTTPException(status_code=422, detail="The trigger referenced an unknown table - try rephrasing")
        trigger = {"type": ttype, "tableId": tid, "tableName": cat["name"]}
    actions = []
    for a in (raw.get("actions") or [])[:12]:
        na = _nl_action(a, by_tid, notes)
        if na:
            actions.append(na)
    branches = []
    for b in (raw.get("branches") or [])[:5]:
        if not isinstance(b, dict):
            continue
        formula = str(b.get("formula") or "").strip()
        if not formula:
            notes.append("Dropped a branch without a condition")
            continue
        bacts = []
        for a in (b.get("actions") or [])[:12]:
            na = _nl_action(a, by_tid, notes)
            if na:
                bacts.append(na)
        branches.append({"label": str(b.get("label") or "")[:80],
                         "formula": formula, "actions": bacts})
    else_actions = []
    for a in (raw.get("elseActions") or [])[:12]:
        na = _nl_action(a, by_tid, notes)
        if na:
            else_actions.append(na)
    if not branches and else_actions:
        # A router with zero condition branches is meaningless: its else path
        # always runs, i.e. an unconditional action. Fold and keep semantics.
        actions.extend(else_actions)
        else_actions = []
    if not actions and not branches:
        raise HTTPException(status_code=422, detail="No supported actions could be derived - try rephrasing")
    name = str(raw.get("name") or "").strip()[:80] or "AI draft"
    spec = {"name": name, "trigger": trigger, "actions": actions,
            "branches": branches, "elseActions": else_actions}
    spec, seen, dedup = _arr.upgrade_value(spec, "{{trigger}}"), set(), []   # T2489: a model that dropped the row number
    for n in notes:
        if n not in seen:
            seen.add(n)
            dedup.append(n)
    return spec, dedup


class GenerateReq(BaseModel):
    prompt: str


@router.post("/generate")
def generate_automation(req: GenerateReq, current=Depends(get_current_user)):
    """T21 S3 -- NL -> normalized automation spec. Read-only (no Baserow writes,
    no audit -- same class as /api/ai/nl-filter); the frontend materializes an
    accepted spec as a draft through the audited node endpoints above."""
    _require_workspace(current)
    require_ai(current, "automations-generate")   # T1753 S4/S5: kill-switch + daily budget
    prompt = (req.prompt or "").strip()
    if len(prompt) < 3:
        raise HTTPException(status_code=400, detail="Describe the automation you want")
    if len(prompt) > _NL_MAX_PROMPT:
        prompt = prompt[:_NL_MAX_PROMPT]
    catalog_text, by_tid, cat_notes = _nl_catalog(current["tenant_id"])
    if not by_tid:
        raise HTTPException(status_code=422, detail="No tables available to automate")
    model = os.environ.get("AUTOMATION_NL_MODEL", _NL_DEFAULT_MODEL)
    text = call_messages(
        model, _nl_system_prompt(catalog_text),
        [{"role": "user", "content": prompt}],
        max_tokens=2000, service="AI",
        feature="automations-generate", current=current,   # T1753 S3
    )
    # T1753 S2: fifth and last copy of the fence-strip/json.loads/outermost-{...}
    # parser. `default=None` keeps THIS endpoint's sentinel -- it answers 502
    # below on an unusable reply, where the other four degrade to {}.
    raw = ai_output.parse_json(text, default=None)
    if raw is None:
        raise HTTPException(status_code=502, detail="The model returned no usable spec - try again")
    spec, notes = _nl_normalize(raw, by_tid)
    return {"spec": spec, "notes": cat_notes + notes}
