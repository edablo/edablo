# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/automation_integration_guard.py -- T2438 (Gemini audit part 23, point 3).
#
# Two things a workflow write must never take from the client:
#   * the integration a node's service runs under. router_automations used to
#     catch a failure of _wf_bot_integration(), print it and send the client's
#     service on -- so a client-supplied integration_id (another tenant's, or the
#     default integration whose authorized user is the Baserow superuser) reached
#     Baserow. pin() sets it server-side or refuses the write (503);
#   * who gets the workflow's failure mails. Baserow takes any global auth_user
#     id in notification_recipient_ids; checked_recipients() allows only members
#     of the tenant's own workspace.
# Kept out of router_automations.py, which sits on its file-size cap.

from fastapi import HTTPException


def pin(wf_bot_integration, res, tenant_id, wf_id, wf_name) -> int:
    """The workflow's bot integration id, or 503 -- never a fallback."""
    try:
        return wf_bot_integration(res, tenant_id, wf_id, wf_name)
    except Exception as e:
        print(f"[T2438] bot integration pin failed wf={wf_id}: {e}")
        raise HTTPException(status_code=503,
                            detail="Could not prepare this automation's identity; nothing was "
                                   "saved. Try again in a moment.")


_TABLES = {"local_baserow": "integrations_localbaserowintegration", "ai": "integrations_aiintegration"}


def find(br_j, app_id, kind, name=None):
    """The company's integration of this kind (and name), or None when there is none.
    T2635: read from the database, inside the company's OWN automation application. Baserow's
    list carries every table of the company for every integration: 10 s on every opening of the
    editor. The application matters: a test run or a publish clones the automation, with its
    integration and the same account, into an application of its own, so asking by account
    alone finds two. The list is asked only when the database cannot be read."""
    from .observability.swallow import swallow
    from .pg import PgError, pg_connect
    try:
        conn = pg_connect()
        try:
            with conn.cursor() as cur:
                cur.execute(f"SELECT i.id FROM core_integration i JOIN {_TABLES[kind]} k "
                            "ON k.integration_ptr_id = i.id "
                            "WHERE i.application_id = %s AND NOT i.trashed "
                            "AND (%s::text IS NULL OR i.name = %s) "
                            'ORDER BY i."order", i.id LIMIT 1', (int(app_id), name, name))
                row = cur.fetchone()
        finally:
            conn.close()
        return int(row[0]) if row else None
    except PgError as e:
        swallow("automation_integration_guard.find", exc=e, app_id=app_id, kind=kind)
    listed = br_j(f"/api/application/{int(app_id)}/integrations/")
    for i in (listed if isinstance(listed, list) else []):
        if i.get("type") == kind and name in (None, i.get("name")):
            return int(i["id"])
    return None


AI_STEP_TYPE = "ai_agent"
AI_INTEGRATION_NAME = "edablo-ai"


def _ai_integration(br_j, res) -> int:
    """T1760: the "AI prompt" step runs on an integration of type `ai`; the bot's
    local_baserow one makes Baserow answer 500. One per application, created on
    first use with empty settings, so provider, key and models come from the
    server. It touches no tables, hence no bot identity."""
    found = find(br_j, res["app_id"], "ai", AI_INTEGRATION_NAME)
    if found:
        return found
    made = br_j(f"/api/application/{res['app_id']}/integrations/", "POST",
                {"type": "ai", "name": AI_INTEGRATION_NAME, "ai_settings": {}})
    return int(made["id"])


def pin_step(br_j, service, wf_bot_integration, res, tenant_id, wf_id, wf_name):
    """pin() for one step: the AI step gets the AI integration, a step on our tables the
    workflow's bot (set here, or 503). None for the rest (an address, a branch, a loop, a
    file): they act on no table, and Baserow 3 refuses the bot's account on a call to an
    address ("not a http_auth integration", T2733)."""
    kind = str(service.get("type") or "")
    if kind == AI_STEP_TYPE:
        return pin(lambda *_a: _ai_integration(br_j, res), res, tenant_id, wf_id, wf_name)
    if kind.startswith("local_baserow_"):
        return pin(wf_bot_integration, res, tenant_id, wf_id, wf_name)
    return None


def set_account(out, *step) -> None:
    """The account of a step, always ours: one that the client sent never goes on. Without
    an account to set, the step keeps the one it has in Baserow."""
    out.pop("integration_id", None)
    account = pin_step(*step)
    if account is not None:
        out["integration_id"] = account


def give_back_key(key, tenant_id) -> None:
    """Revoke an automation key minted for a node that was then not written."""
    from .router_automation_keys import revoke_key_by_value
    try:
        revoke_key_by_value(key, tenant_id)
    except Exception as exc:
        print(f"[T1746] orphan key not revoked: {exc}")


def _workspace_member_ids(workspace_id) -> set:
    """Baserow user ids of the PEOPLE of this tenant's workspace. T2462 (R2-07): the
    platform's own Baserow account and the automation bots are members of it too
    (the collaborator picker leaves them out, T206 / T2430), and they do not get a
    company's failure mails."""
    from .baserow_admin import BASEROW_ADMIN_EMAIL
    from .baserow_identity import BOT_EMAIL_DOMAIN
    from .pg import pg_connect
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute("SELECT wu.user_id FROM core_workspaceuser wu "
                    "JOIN auth_user u ON u.id = wu.user_id "
                    "WHERE wu.workspace_id=%s AND u.is_active "
                    "AND NOT u.is_staff AND NOT u.is_superuser "
                    "AND u.email NOT LIKE %s AND LOWER(u.email) <> %s",
                    (int(workspace_id), "%@" + BOT_EMAIL_DOMAIN, (BASEROW_ADMIN_EMAIL or "").lower()))
        out = {int(r[0]) for r in cur.fetchall()}
        cur.close()
        return out
    finally:
        conn.close()


def checked_recipients(ids, workspace_id) -> list:
    """`ids` as ints when every one is a member of the workspace; else 403/422."""
    try:
        want = {int(x) for x in ids}
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="notification_recipient_ids must be user ids")
    if want - _workspace_member_ids(workspace_id):
        raise HTTPException(status_code=403,
                            detail="Notifications go only to members of this workspace.")
    return sorted(want)


def owner_recipient_ids(tenant_id, workspace_id) -> list:
    """[Baserow user id of the company's owner], the first active owner who has an
    account in the workspace; [] when none has one yet. An empty list loses no mail:
    scripts/automation_alert_scan sends every failure to the owner's login address."""
    from .alert_recipients import active_owner_emails
    from .baserow_identity import baserow_user_id
    owners = active_owner_emails(tenant_id)
    members = _workspace_member_ids(workspace_id) if owners else set()
    for email in owners:
        uid = baserow_user_id(tenant_id, email)
        if uid and int(uid) in members:
            return [int(uid)]
    return []


def owner_gets_failures(br_j, tenant_id, res, wf):
    """T2469: Baserow makes the account that CREATES a workflow its failure recipient,
    and the panel creates with the platform's account. Hand a new workflow over to the
    company's owner. Never fails the creation -- the workflow already exists."""
    from .observability.swallow import swallow
    try:
        ids = owner_recipient_ids(tenant_id, res["workspace_id"])
        out = br_j(f"/api/automation/workflows/{wf['id']}/", "PATCH", {"notification_recipient_ids": ids})
        # T2621: an answer without the id must not cost the caller the id of what it just made
        return out if isinstance(out, dict) and out.get("id") else wf
    except Exception:
        swallow("automations.owner_gets_failures", tenant=tenant_id)
        return wf
