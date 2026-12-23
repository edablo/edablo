# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_customers.py  (T83-S1)
# EDABLO control-plane: the owner of the EDABLO management tenant manages the
# CUSTOMER roster (tenant lifecycle + provisioning + future billing) WITHOUT ever
# seeing a customer's business data. This module is the read surface for S1.
#   GET /api/customers   -> registered tenants (registry/lifecycle fields only)
#
# Hard privacy boundary (T83, the maintainer 2026-06-25): this endpoint returns ONLY
# registry/lifecycle fields (subdomain, name, active, max_databases, base usage)
# -- never a customer's rows, tables, or interface. There is deliberately NO
# "log in as customer" path anywhere on the platform; customer debugging is the
# beta channel (T84, on the customer's own screen) and break-glass is SSH/psql
# (outside the application, logged at the OS level).
#
# Gate: effective_role(current) == 'owner' AND the active tenant is the EDABLO
# management tenant (is_management_tenant). effective_role reads the REAL role so
# View-As never grants it; the tenant check keeps a CLIENT-tenant owner (who is
# 'owner' of their own tenant) out -- Customers belongs to EDABLO alone. The
# active tenant is host-authoritative (deps.get_current_user already rejects a
# replayed cross-subdomain cookie), so the tenant half cannot be spoofed.
#
# T76 (track B): every endpoint here authenticates via get_customers_principal --
# a normal owner session (unchanged) OR the platform Admin API bearer token
# (backend/machine_auth.py, hash in .env ADMIN_API_TOKEN_HASH). The dependency
# IS the allowlist: the machine token works on this router and nowhere else.
from fastapi import APIRouter, Depends, HTTPException

from .admin_audit import admin_act, audited_routes   # T2443
from .limits import RateLimiter   # T2399
from .tenant_auth import revoke_other_sessions   # T2399
from .machine_auth import get_customers_principal
from .permissions import effective_role
from pydantic import BaseModel
from typing import Dict, Optional, Union
from .tenant_manager import (
    is_management_tenant, list_customers, set_active, set_ai_credits, set_max_databases,
    set_limit_overrides, set_plan, list_plans,            # T2273: plan + every limit override
    get_tenant, list_tenant_users, tenant_users_table,   # T83-S4: resolve the customer's OWN owners
)
from .router_provision import _do_provision_tenant   # T83-S2: shared provisioning core
from . import invite_tokens                          # T83-S4: one-time reset token (72h, single use)
from . import mailer                                 # T83-S4: the ONE sender (T35)
from . import alert_recipients                       # T1063: who gets this customer's alerts
from .baserow_admin import _br_j

router = APIRouter(tags=["customers"], route_class=audited_routes(
    add_customer_ep=admin_act("customer.create", "name", "subdomain", "owner_email", "max_databases"),
    set_customer_active_ep=admin_act("customer.active", "tenant_id", "active"),
    set_customer_max_databases_ep=admin_act("customer.settings", "tenant_id", "max_databases"),
    set_customer_ai_credits_ep=admin_act("customer.settings", "tenant_id", "ai_credits"),
    set_customer_limits_ep=admin_act("customer.settings", "tenant_id", "limits"),
    set_customer_plan_ep=admin_act("customer.settings", "tenant_id", "plan_id"),
    send_customer_reset_ep=admin_act("customer.send_reset", "tenant_id"),
    set_customer_alert_recipient_ep=admin_act("customer.settings", "tenant_id", "email"),
))


def _require_edablo_owner(current):
    """Single gate for every Customers endpoint: the owner of the EDABLO
    management tenant only. 403 for a non-owner and for an owner of any OTHER
    tenant. (Later slices -- add customer, suspend/activate, base limit -- reuse
    this exact gate.)"""
    if effective_role(current) != "owner" or not is_management_tenant(current["tenant_id"]):
        raise HTTPException(status_code=403, detail="edablo owner only")


@router.get("/api/customers")
def list_customers_ep(current=Depends(get_customers_principal)):
    """The customer roster for the EDABLO owner: every registered tenant as
    registry/lifecycle records only (NO business data). The EDABLO tenant itself
    is excluded -- it is not a customer of itself."""
    _require_edablo_owner(current)
    rows = list_customers(exclude_tenant_id=current["tenant_id"])
    # T1063: the explicit alert recipient rides along -- ONE query over a panel table,
    # no per-tenant Baserow read, so the roster does not pay for it. The expensive half
    # (what the OWNER fallback would be) is fetched only when the editor opens.
    overrides = alert_recipients.get_all()
    for row in rows:
        row["alert_recipient"] = overrides.get(str(row.get("tenant_id") or "").lower(), "")
    # T2358: the domain companies live under. The page used to print ".example.com"; a
    # self-hosted installation for many companies has its own (EDABLO_DOMAIN).
    from .tenant_context import root_domain
    return {"customers": rows, "domain": root_domain()}


class AddCustomerRequest(BaseModel):
    name: str
    subdomain: str
    owner_email: str
    owner_name: str = ""
    max_databases: int = 1
    # T1739: the provisioning core has relabelled the four starter roles into the
    # tenant's language since T34 -- nothing ever passed the parameter, so every
    # customer started with Northwind's English labels (Technician / Office / Manager /
    # HR). Unknown values fall through to the English seed inside the core, so an
    # unexpected code degrades to today's behaviour rather than failing the tenant.
    language: str = "en"
    # T2559: the panel language of the person adding the customer -- the invitation
    # is written in it, whatever `language` the new company is seeded with.
    lang: str | None = None


@router.post("/api/customers")
def add_customer_ep(req: AddCustomerRequest, current=Depends(get_customers_principal)):
    """EDABLO owner provisions a NEW customer tenant (T83-S2). Reuses the shared
    provisioning core with NO owner password -> the new customer-owner activates
    their account and sets their OWN password through a one-time invite link, so
    the EDABLO owner never sets or learns the customer's credentials (the T83
    privacy boundary). tenant_id == subdomain (the core slug-safes both). The
    response carries the one-time inviteToken for the owner to relay to the
    customer; e-mailing the link straight to the customer is S4.
    """
    _require_edablo_owner(current)
    return _do_provision_tenant(
        name=req.name,
        slug=req.subdomain,
        subdomain=req.subdomain,
        owner_email=req.owner_email,
        owner_password="",          # invite flow: the owner sets their own password
        owner_name=req.owner_name,
        language=(req.language or "en").strip().lower(),
        mail_lang=req.lang,
        max_databases=req.max_databases,
        created_by=(current.get("session") or {}).get("login"),   # T2286: names the actor in the alert
    )


class SetActiveRequest(BaseModel):
    tenant_id: str
    active: bool


@router.post("/api/customers/active")
def set_customer_active_ep(req: SetActiveRequest, current=Depends(get_customers_principal)):
    """EDABLO owner suspends (active=False) or re-activates (active=True) a
    customer tenant (T83-S3). Suspended -> the customer can no longer log in (a
    clear 'suspended' message) and any live session drops on its next request;
    NO business data is touched and NOTHING is deleted -- it is a reversible
    lifecycle flag. The EDABLO management tenant itself can never be suspended
    from here (it would lock the owner out of Customers) -- nor can the tenant the
    owner is currently signed in on."""
    _require_edablo_owner(current)
    target = (req.tenant_id or "").strip().lower()
    if not target or is_management_tenant(target) or target == current["tenant_id"]:
        raise HTTPException(status_code=400, detail="This tenant cannot be changed here")
    if not set_active(target, req.active):
        raise HTTPException(status_code=404, detail="Unknown customer")
    return {"ok": True, "tenant_id": target, "active": bool(req.active)}


class SetMaxDatabasesRequest(BaseModel):
    tenant_id: str
    max_databases: int


@router.post("/api/customers/max-databases")
def set_customer_max_databases_ep(req: SetMaxDatabasesRequest, current=Depends(get_customers_principal)):
    """EDABLO owner sets a customer's total base allowance (max_databases, primary
    base incl.; floored at 1 by the registry writer) -- T83-S3. This is the
    control moved off the operator switcher into Customers; the legacy operator
    endpoint stays alive until S5 removes the operator entirely."""
    _require_edablo_owner(current)
    target = (req.tenant_id or "").strip().lower()
    if not target or is_management_tenant(target):
        raise HTTPException(status_code=400, detail="This tenant cannot be changed here")
    if not set_max_databases(target, req.max_databases):
        raise HTTPException(status_code=404, detail="Unknown customer")
    return {"ok": True, "tenant_id": target, "max_databases": max(1, int(req.max_databases))}


class SetAiCreditsRequest(BaseModel):
    tenant_id: str
    ai_credits: Optional[int] = None     # null / absent = clear the override (the plan applies)


@router.post("/api/customers/ai-credits")
def set_customer_ai_credits_ep(req: SetAiCreditsRequest, current=Depends(get_customers_principal)):
    """EDABLO owner sets -- or clears -- a customer's monthly AI credits override (T2109).
    The live budget gate (ai_budget) reads the same registry value, so the change
    holds within a minute without a deploy."""
    _require_edablo_owner(current)
    target = (req.tenant_id or "").strip().lower()
    if not target or is_management_tenant(target):
        raise HTTPException(status_code=400, detail="This tenant cannot be changed here")
    if req.ai_credits is not None and req.ai_credits < 1:
        raise HTTPException(status_code=400, detail="AI credits must be at least 1 (empty = use the plan)")
    if not set_ai_credits(target, req.ai_credits):
        raise HTTPException(status_code=404, detail="Unknown customer")
    from . import ai_budget
    ai_budget.forget_limits()
    return {"ok": True, "tenant_id": target, "ai_credits": req.ai_credits}


def _limits_target(req_tenant_id, current):
    """Same gate and target rules as ai-credits / max-databases (T2273)."""
    _require_edablo_owner(current)
    target = (req_tenant_id or "").strip().lower()
    if not target or is_management_tenant(target):
        raise HTTPException(status_code=400, detail="This tenant cannot be changed here")
    if not get_tenant(target):
        raise HTTPException(status_code=404, detail="Unknown customer")
    return target


class SetLimitsRequest(BaseModel):
    tenant_id: str
    # key -> number, or null to clear the override (the plan applies again).
    # Keys not sent are left untouched.
    limits: Dict[str, Optional[Union[int, float, str]]]


@router.post("/api/customers/limits")
def set_customer_limits_ep(req: SetLimitsRequest, current=Depends(get_customers_principal)):
    """EDABLO owner sets -- or clears -- any per-customer limit OVERRIDE (T2273):
    override > plan > legacy (plan_limits.resolve). One request, one registry PATCH,
    all or nothing: an unknown key or a bad value rejects the whole request (422)
    before anything is written. ai-credits stays as the one-key alias."""
    from . import plan_limits
    target = _limits_target(req.tenant_id, current)
    if not req.limits:
        raise HTTPException(status_code=422, detail="No limits given")
    clean, errors = {}, []
    for key, val in req.limits.items():
        try:
            clean[key] = plan_limits.validate_override(key, val)
        except KeyError:
            errors.append(f"unknown limit: {key}")
        except ValueError as exc:
            errors.append(str(exc))
    if errors:
        raise HTTPException(status_code=422, detail="; ".join(errors))
    if not set_limit_overrides(target, clean):
        raise HTTPException(status_code=502, detail="Could not save the limits")
    if "ai_credits" in clean:
        from . import ai_budget
        ai_budget.forget_limits()
    t = get_tenant(target) or {}
    return {"ok": True, "tenant_id": target, "overrides": clean,
            "limits": t.get("limits") or {}}


@router.get("/api/customers/plans")
def list_customer_plans_ep(current=Depends(get_customers_principal)):
    """Active plans (table 1282) with their limits, for the plan picker (T2273)."""
    _require_edablo_owner(current)
    return {"plans": list_plans(active_only=True)}


class SetPlanRequest(BaseModel):
    tenant_id: str
    plan_id: Optional[int] = None        # null = no plan (overrides / legacy only)


@router.post("/api/customers/plan")
def set_customer_plan_ep(req: SetPlanRequest, current=Depends(get_customers_principal)):
    """EDABLO owner links a customer to ONE active plan, or unlinks it (T2273).
    Overrides stay as they are -- they still win over the new plan."""
    target = _limits_target(req.tenant_id, current)
    if req.plan_id is not None:
        if not any(p["id"] == req.plan_id for p in list_plans(active_only=True)):
            raise HTTPException(status_code=422, detail="Unknown or inactive plan")
    if not set_plan(target, req.plan_id):
        raise HTTPException(status_code=502, detail="Could not save the plan")
    from . import ai_budget
    ai_budget.forget_limits()
    t = get_tenant(target) or {}
    return {"ok": True, "tenant_id": target, "plan_id": req.plan_id,
            "plan": t.get("plan"), "limits": t.get("limits") or {}}


class SendResetRequest(BaseModel):
    tenant_id: str          # the ONLY input about WHO -- see _mask/recipient note below
    lang: str | None = None  # T2559: language of the page the reset was asked from


def _mask_email(email: str) -> str:
    """c***@example.com -- enough for the EDABLO owner to confirm WHERE the link
    went, without echoing the full address back into the management surface."""
    e = (email or "").strip().lower()
    if "@" not in e:
        return "***"
    local, _, domain = e.partition("@")
    head = local[:1] if local else ""
    return f"{head}***@{domain}"


_RESET = RateLimiter("customer reset", 5, 3600)


@router.post("/api/customers/send-reset")
def send_customer_reset_ep(req: SendResetRequest, current=Depends(get_customers_principal)):
    """T83-S4 -- privacy-preserving account recovery for a customer whose owner is
    locked out. The EDABLO owner presses "Send reset link"; the link is MAILED
    STRAIGHT TO THE CUSTOMER (mailer.send_reset_email -> T35 n8n channel) and is
    NEVER returned here.

    Three properties make this recovery and not a back door -- the whole point of
    T83 (operator cut):
      1. NO recipient parameter. The address is resolved from the CUSTOMER'S OWN
         users table (active owners only). If the caller could name the recipient,
         they would just name themselves, set the password through the link and be
         the customer's owner -- exactly the god-mode this epic removes.
      2. The token is NEVER in the response (unlike the S2 invite flow, where a
         copyable link is a fine fallback because the tenant is brand-new and holds
         no data yet). Here the account HAS the customer's business data, so a link
         the EDABLO owner can see IS a login-as-customer path. A mail failure is an
         error (502), never a token handed back.
      3. Nothing else changes: no password is set or seen, no session is minted, no
         business data is read. The customer sets their own password at the link.

    must_reset is flagged so an old password (if the account is merely locked out,
    not forgotten) cannot keep being used as if nothing happened. T1620: this used
    to say it mirrored /api/provision/user/force-reset -- that endpoint is gone
    (zero calls in 90 days, the maintainer's decision), so THIS is the reset path an owner
    has, alongside the user's own "Forgot password" in router_auth.
    """
    _require_edablo_owner(current)
    target = (req.tenant_id or "").strip().lower()
    if not target or is_management_tenant(target) or target == current["tenant_id"]:
        raise HTTPException(status_code=400, detail="This tenant cannot be changed here")
    t = get_tenant(target)
    if not t:
        raise HTTPException(status_code=404, detail="Unknown customer")
    # T2399: each press mails every owner and forces a new password; five an hour
    # per customer is more than any recovery needs.
    _RESET.require("t:%s" % target, "Reset links were sent to this customer several "
                   "times in the last hour. Wait before sending another.")

    tid, fmap = tenant_users_table(target)
    if not tid or not fmap:
        raise HTTPException(status_code=503, detail="User store unavailable")

    # recipients = the customer's ACTIVE OWNERS, straight from their users table.
    owners = [u for u in list_tenant_users(target)
              if u.get("active") and "owner" in (u.get("roles")
                                                 or ([u["role"]] if u.get("role") else []))]
    if not owners:
        raise HTTPException(status_code=404,
                            detail="This customer has no active owner to send a reset link to")

    ws_name = (t.get("name") or target)
    sent = []
    for u in owners:
        # fresh one-time token (72h) bound to that row; overwrites any previous invite
        token = invite_tokens.create_for_row(u["row_id"], target, tid, fmap)
        # T2435: mail FIRST, flag after. must_reset used to be set before the
        # send, so with the mail channel down every active owner was forced to
        # reset with no link in their inbox -- the customer locked out of their
        # own workspace by the recovery meant to let them in. An owner whose
        # mail did not go out keeps their current password untouched.
        if not mailer.send_reset_email(target, u["email"], token, workspace_name=ws_name,
                                       lang=req.lang):
            continue
        sent.append(_mask_email(u["email"]))
        if fmap.get("must_reset"):
            try:
                _br_j(f"/api/database/rows/table/{tid}/{u['row_id']}/",
                      method="PATCH", body={fmap["must_reset"]: True})
            except Exception as exc:            # flag is a nicety; the link still works
                print(f"[customers] must_reset flag deferred for {target}/{u['row_id']}: {exc}",
                      flush=True)
        # T2399: the account is being recovered because somebody else may hold it;
        # its open sessions end with the reset, not when must_reset is next read.
        revoke_other_sessions(u["email"], target)

    if not sent:
        # Deliberately NO token fallback: handing the link to the EDABLO owner would
        # re-open the login-as-customer path this epic exists to close.
        raise HTTPException(status_code=502,
                            detail="Could not deliver the reset e-mail. Check the mail "
                                   "channel and try again.")
    return {"ok": True, "tenant_id": target, "sent": len(sent), "recipients": sent}


class SetAlertRecipientRequest(BaseModel):
    tenant_id: str
    email: str = ""          # empty clears the override and restores the owner fallback


def _alert_target(req_tenant_id, current):
    """Same gate and same target rules as the other Customers mutations."""
    _require_edablo_owner(current)
    target = (req_tenant_id or "").strip().lower()
    if not target or is_management_tenant(target):
        raise HTTPException(status_code=400, detail="This tenant cannot be changed here")
    if not get_tenant(target):
        raise HTTPException(status_code=404, detail="Unknown customer")
    return target


@router.get("/api/customers/alert-recipient")
def get_customer_alert_recipient_ep(tenant_id: str, current=Depends(get_customers_principal)):
    """What this customer's automation-failure alerts are addressed to, and what they
    WOULD be addressed to if the override were cleared (T1063).

    The asymmetry is deliberate and matches the T83 boundary: `recipient` is echoed in
    full because the EDABLO owner typed it himself, while the fallback -- which comes out
    of the CUSTOMER'S own users table -- is masked exactly like send-reset masks it.
    `owner_count` is the honest part: with more than one active owner the fallback is an
    alphabetical tie-break, and the operator deserves to see that before relying on it.
    """
    target = _alert_target(tenant_id, current)
    override = alert_recipients.get(target)
    owner, count = alert_recipients.owner_fallback(target)
    return {
        "tenant_id": target,
        "recipient": override,
        "source": "override" if override else ("owner" if owner else "none"),
        "fallback_masked": _mask_email(owner) if owner else "",
        "owner_count": count,
    }


@router.post("/api/customers/alert-recipient")
def set_customer_alert_recipient_ep(req: SetAlertRecipientRequest,
                                    current=Depends(get_customers_principal)):
    """Set -- or clear, with an empty email -- where this customer's automation alerts
    go (T1063). Validated before it is stored: an address that cannot be an address would
    otherwise become a silent black hole for every alert this tenant ever raises, which
    is the failure T1059 was born from.
    """
    target = _alert_target(req.tenant_id, current)
    try:
        stored = alert_recipients.set_recipient(target, req.email)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"ok": True, "tenant_id": target, "recipient": stored}
