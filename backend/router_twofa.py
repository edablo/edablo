# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_twofa.py — two-factor authentication endpoints (T33).
# Mounted under /api/auth (main.py), next to router_auth:
#   GET  /api/auth/2fa/status     — current user's 2FA state
#   POST /api/auth/2fa/setup      — issue a pending secret (QR + otpauth URI)
#   POST /api/auth/2fa/enable     — confirm the pending secret, mint recovery codes
#   POST /api/auth/2fa/disable    — turn 2FA off (requires a valid code)
#   POST /api/auth/login/2fa      — PUBLIC: exchange (challenge, code) for a session
#
# The login challenge is minted by router_auth.login when the password checks out
# but the account has TOTP enabled (tenant_auth returns "totp_required"). The
# cookie minted here is byte-identical to the one /login sets on a non-2FA account.

import threading

from fastapi import APIRouter, Request, HTTPException, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from .audit import log_auth   # T1788
from .attempt_guard import (SIGN_IN_ACCOUNT, SIGN_IN_IP, TOO_MANY, account_key, client_ip,   # T1424
                            known_device)
from .session_cookie import set_device_cookie   # T2691
from . import security_alerts   # T2286
from .deps import get_current_user
from .observability.swallow import swallow
from . import twofa, twofa_policy
from .permissions_common import require_owner
from .identity_proof import prove_identity   # T2679
from .tenant_manager import get_tenant, get_tenant_user, get_user_record, list_tenant_users
from .tenant_auth import mint_session, revoke_other_sessions
from .tenant_paths import DEFAULT_TENANT   # T2457
from .limits import RateLimiter, caller_key

# T2403 p1: switching 2FA on or off takes a code, and without a limit a session
# somebody got hold of for a minute could try codes until one fits. Every
# attempt counts, right or wrong: these are once-a-year actions.
_CHANGE = RateLimiter("two-factor change", 5, 900)


def _change_limit(current):
    if _CHANGE.take("%s:%s" % caller_key(current)) < 0:
        raise HTTPException(429, "Too many attempts. Wait 15 minutes and try again.",
                            headers={"Retry-After": "900"})

router = APIRouter()
from .session_cookie import COOKIE, set_session_cookie  # noqa: F401


def _self_identity(current) -> tuple[str, int]:
    """(tenant_id, row_id) of the CALLER, resolved from the session login inside
    the caller's own tenant users table. 503 when the user store cannot resolve
    (legacy shared-850 tenants have no per-tenant row id -> 2FA unsupported there)."""
    login = (current.get("session") or {}).get("login", "")
    tenant_id = current.get("tenant_id")
    rec = get_user_record(login, tenant_id)
    if not rec or rec.get("row_id") is None:
        raise HTTPException(503, "2FA is not available for this account")
    return tenant_id, int(rec["row_id"])


class CodeRequest(BaseModel):
    code: str


class SetupRequest(BaseModel):
    password: str = ""


@router.get("/2fa/status")
def twofa_status(current=Depends(get_current_user)):
    tenant_id, row_id = _self_identity(current)
    enabled = twofa.totp_enabled(tenant_id, row_id)
    return {
        "enabled": enabled,
        "recovery_left": twofa.recovery_left(tenant_id, row_id) if enabled else 0,
    }


@router.post("/2fa/setup")
def twofa_setup(req: SetupRequest | None = None, current=Depends(get_current_user)):
    """Issue a fresh PENDING secret and hand back the QR. Idempotent while
    pending (each call re-issues); refused once 2FA is enabled. T2679: asks for the
    password, as the other changes to how an account signs in do."""
    from . import public_demo   # T2386: a second factor on the shared login locks out everyone
    public_demo.refuse_for_demo_account(current, "turn on two-factor sign-in")
    tenant_id, row_id = _self_identity(current)
    if not twofa.totp_enabled(tenant_id, row_id):   # enabled = the 409 below, nothing to prove
        prove_identity(current, req.password if req else "", None)
    login = (current.get("session") or {}).get("login", "")
    issuer = (get_tenant(tenant_id) or {}).get("name") or "edablo"
    from . import crypto
    try:
        out = twofa.begin_setup(tenant_id, row_id, login, issuer)
    except crypto.CryptoKeyMissing:
        raise HTTPException(503, "Encryption key not configured on the server")
    if out is None:
        raise HTTPException(409, "Two-factor authentication is already enabled")
    secret, uri = out
    import segno
    qr = segno.make(uri, error="m").svg_data_uri(scale=4, border=2)
    return {"secret": secret, "otpauth_uri": uri, "qr_svg": qr}


@router.post("/2fa/enable")
def twofa_enable(req: CodeRequest, request: Request, current=Depends(get_current_user)):
    from . import public_demo   # T2386
    public_demo.refuse_for_demo_account(current, "turn on two-factor sign-in")
    tenant_id, row_id = _self_identity(current)
    _change_limit(current)
    codes = twofa.confirm_enable(tenant_id, row_id, req.code)
    if codes is None:
        raise HTTPException(400, "Invalid code — scan the QR again and retry")
    # T2403: sessions opened before the second factor existed end here (this tab
    # stays), and the log says when it was switched on.
    login = (current.get("session") or {}).get("login", "")
    revoked = revoke_other_sessions(login, tenant_id, cookies=request.cookies)
    log_auth("auth.2fa_enabled", login, tenant_id, ip=client_ip(request), sessions_revoked=revoked)
    return {"ok": True, "recovery_codes": codes}


@router.post("/2fa/disable")
def twofa_disable(req: CodeRequest, request: Request, current=Depends(get_current_user)):
    """Self-service off switch. Requires a valid current TOTP or recovery code so
    a hijacked (unlocked) session cannot silently strip the second factor."""
    tenant_id, row_id = _self_identity(current)
    if not twofa.totp_enabled(tenant_id, row_id):
        twofa.purge(tenant_id, row_id)   # clears a dangling PENDING setup, if any
        return {"ok": True}
    _change_limit(current)
    login = (current.get("session") or {}).get("login", "")
    ip = client_ip(request)
    if not twofa.verify_code(tenant_id, row_id, req.code):
        log_auth("auth.2fa_disable_failed", login, tenant_id, ip=ip)
        raise HTTPException(400, "Invalid code")
    twofa.purge(tenant_id, row_id)
    log_auth("auth.2fa_disabled", login, tenant_id, ip=ip)
    security_alerts.twofa_off(tenant_id, login, ip=ip)
    return {"ok": True}


# ── T2365: the company rule "these people must use 2FA" (owner only) ─────────

def _policy_view(tenant_id) -> dict:
    """The rule, plus the active accounts without 2FA (`required` = named by it)."""
    kinds = twofa_policy.stored_kinds(tenant_id)
    enrolled = twofa.enabled_row_ids(tenant_id)
    without = []
    for u in list_tenant_users(tenant_id):
        if not u.get("active") or u.get("row_id") in enrolled:
            continue
        roles = u.get("roles") or ([u["role"]] if u.get("role") else [])
        without.append({
            "email": u.get("email"), "name": u.get("name"),
            "required": twofa_policy.applies_to(
                kinds, roles, bool(u.get("designer")), bool(u.get("developer"))),
        })
    return {"roles": [k for k in twofa_policy.KINDS if k in kinds], "without": without,
            "suspended": twofa_policy.suspended()}   # T2374: switched off in the server's .env


class PolicyRequest(BaseModel):
    roles: list[str]


@router.get("/2fa/policy")
def twofa_policy_get(current=Depends(get_current_user)):
    require_owner(current)
    return _policy_answer(current)


def _policy_answer(current) -> dict:
    view = _policy_view(current["tenant_id"])
    login = (current.get("session") or {}).get("login", "")
    view["self_enabled"] = not any((u["email"] or "").lower() == login for u in view["without"])
    return view


@router.put("/2fa/policy")
def twofa_policy_put(req: PolicyRequest, request: Request, current=Depends(get_current_user)):
    require_owner(current)
    unknown = [r for r in req.roles if r not in twofa_policy.KINDS]
    if unknown:
        raise HTTPException(400, "Unknown role: %s" % unknown[0])
    tenant_id, row_id = _self_identity(current)
    login = (current.get("session") or {}).get("login", "")
    # Whoever switches it on must already have it, or could lock themselves out.
    if req.roles and not twofa.totp_enabled(tenant_id, row_id):
        raise HTTPException(409, "Turn on two-factor sign-in on your own account first")
    kinds = twofa_policy.set_required_kinds(tenant_id, req.roles, login)
    log_auth("auth.2fa_policy", login, tenant_id, ip=client_ip(request), roles=",".join(kinds) or "off")
    return _policy_answer(current)


TOO_MANY_CODES = ("Too many wrong codes. Try again in %d seconds, or set a new password with "
                  "\"Forgot password\".")


class Login2FARequest(BaseModel):
    challenge: str
    code: str


def _tell_code_wait(tenant_id: str, email: str, accept_language: str | None) -> None:
    """Mails the person that their code step now waits. Off the request."""
    def _send():
        try:
            from . import mailer
            from .tenant_manager import get_tenant
            mailer.send_code_wait_email(email, (get_tenant(tenant_id) or {}).get("name", ""),
                                        lang=(accept_language or "")[:2])
        except Exception:
            swallow("router_twofa._tell_code_wait", tenant=tenant_id)
    threading.Thread(target=_send, name="code-wait-mail", daemon=True).start()


@router.post("/login/2fa")
def login_2fa(req: Login2FARequest, request: Request):
    """PUBLIC second step of login. The challenge proves the password step
    passed moments ago (single-use, 5 min TTL, max 5 attempts); the code is a
    TOTP or a one-time recovery code.

    T1424: the SAME two counters the password step uses, not a second set. The
    per-challenge limit above is real but narrow -- it dies with the challenge,
    and a caller holding a correct password can mint a fresh one whenever it
    runs out. Counting the code step on the sign-in's own allowance is what
    stops this from being the unmetered floor below the password step."""
    ip_key = client_ip(request)
    wait = SIGN_IN_IP.retry_after(ip_key)
    if wait:
        raise HTTPException(429, TOO_MANY % wait, headers={"Retry-After": str(wait)})

    ch = twofa.peek_challenge(req.challenge)
    if not ch:
        raise HTTPException(401, "This sign-in attempt has expired — start again")

    login, tenant_id = ch["login"], ch["tenant_id"]
    # T2403: the challenge belongs to the company whose address took the
    # password; finishing it on another company's address is not a sign-in there.
    from .tenant_context import request_host, tenant_id_from_host
    # T2457 (R2-27): DEFAULT_TENANT, as in router_auth.login -- not a literal id.
    if (tenant_id_from_host(request_host(request)) or DEFAULT_TENANT) != tenant_id:
        raise HTTPException(401, "This sign-in attempt has expired — start again")
    acct_key = account_key(request, tenant_id, login)   # T2691
    wait = SIGN_IN_ACCOUNT.retry_after(acct_key)
    if wait:
        security_alerts.sign_in_failed(tenant_id, login, ip_key, refused=True)   # T2286
        raise HTTPException(429, TOO_MANY % wait, headers={"Retry-After": str(wait)})
    pu = get_tenant_user(login, tenant_id)
    # Re-check the account gates: state may have changed since the password step.
    if not pu or not pu.get("active") or pu.get("must_reset") or pu.get("id") is None:
        twofa.consume_challenge(req.challenge)
        raise HTTPException(401, "This sign-in attempt has expired — start again")

    # T2403 p6: the attempt is reserved BEFORE the code is checked, under a lock,
    # so parallel requests cannot share one count.
    if twofa.claim_try(req.challenge) is None:
        raise HTTPException(401, "Too many attempts — start again")
    # T2691: wrong codes are also counted over time, across challenges, for a browser
    # that has never completed a sign-in to this account.
    if not known_device(request, tenant_id, login):
        wait = twofa.claim_code_try(tenant_id, int(pu["id"]), pu.get("password_hash"))
        if wait:
            log_auth("auth.2fa_failed", login, tenant_id, ip=ip_key)
            security_alerts.sign_in_failed(tenant_id, login, ip_key, refused=True)
            raise HTTPException(429, TOO_MANY_CODES % wait, headers={"Retry-After": str(wait)})
    if not twofa.verify_code(tenant_id, int(pu["id"]), req.code):
        SIGN_IN_IP.fail(ip_key)
        SIGN_IN_ACCOUNT.fail(acct_key)
        # T1788: haslo bylo POPRAWNE, a druga skladowa nie -- to jest inny sygnal
        # niz zle haslo i musi dac sie odroznic w dzienniku. Seria takich wpisow
        # znaczy, ze ktos MA juz haslo.
        log_auth("auth.2fa_failed", login, tenant_id, ip=ip_key)
        security_alerts.sign_in_failed(tenant_id, login, ip_key)   # T2286
        if twofa.code_wait_began(tenant_id, int(pu["id"])):
            _tell_code_wait(tenant_id, login, request.headers.get("accept-language"))
        if not twofa.bump_challenge(req.challenge):
            raise HTTPException(401, "Too many attempts — start again")
        raise HTTPException(400, "Invalid code")

    twofa.consume_challenge(req.challenge)
    log_auth("auth.2fa_passed", login, tenant_id, ip=ip_key)
    SIGN_IN_ACCOUNT.passed(acct_key)   # the sign-in is complete: forget the account's count
    twofa.clear_code_tries(tenant_id, int(pu["id"]))   # T2691
    remember = bool(ch.get("remember"))
    token = mint_session(login, pu, tenant_id, remember=remember)

    # best-effort last-login stamp, same as router_auth.login
    try:
        from .tenant_manager import record_login
        record_login(login, ip_key, tenant_id=tenant_id)   # T1424: the hop Caddy wrote
    except Exception:
        pass

    response = JSONResponse({"ok": True, "tenant_id": tenant_id})
    set_session_cookie(response, token, remember=remember, request=request)
    set_device_cookie(response, request, tenant_id, login)   # T2691
    return response
