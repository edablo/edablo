# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/deps.py — FastAPI dependency injection (multi-tenant)
# get_current_user: sprawdza sesję, zwraca user dict z tenant_id
# tenant_id: HOST-authoritative (T54-S2b), fallback sesja (rejestr w tenant_manager.py)

from fastapi import Request, HTTPException
import auth as _auth
from .tenant_auth import resolve_user_from_session
from .admin_audit import remember_caller   # T2443
from .tenant_context import request_host, tenant_id_from_host
from auth import get_effective_role


def _cookies_str(request: Request) -> str:
    """Skleja cookies z Request do formatu 'key=val; key2=val2'."""
    return "; ".join(f"{k}={v}" for k, v in request.cookies.items())


def _check_live_account(session: dict, tenant_id: str) -> dict:
    """The account may still come in -> its CURRENT rights (T2465); else raises."""
    from . import session_liveness
    login = (session.get("login") or "").strip().lower()
    ans, rights = session_liveness.account(login, tenant_id)
    if ans == "ok":
        if not isinstance(rights, dict):
            # "Allowed in" without knowing as whom is not an answer: never fall back
            # to the session snapshot for rights.
            raise HTTPException(status_code=503, detail="Account check unavailable, try again")
        return rights
    if ans is None:
        # Unknown is not "gone": a database blip answers 503 and keeps the cookie.
        raise HTTPException(status_code=503, detail="Account check unavailable, try again")
    if ans in ("gone", "inactive"):
        try:
            _auth.revoke_sessions(login, tenant_id)
        except Exception as exc:                  # noqa: BLE001 -- the 401 below still holds
            print(f"[deps] revoke after {ans} failed for {tenant_id}/{login}: {exc}", flush=True)
    detail = {"gone": "Unauthorized",
              "inactive": "Your account has been deactivated",
              "must_reset": "Password reset required"}.get(ans, "Unauthorized")
    raise HTTPException(status_code=401, detail=detail)


def get_current_user(request: Request) -> dict:
    """
    FastAPI Depends — wymaga zalogowania.
    Zwraca {user, session, role, tenant_id}.
    """
    # T1840: `Authorization: Bearer edpat_...` (personal API token) resolves to
    # the same principal shape as a session, on an allowlist of data routes only.
    # A presented PAT authenticates or raises -- it never falls back to the
    # cookie. No PAT -> None -> the session path below, unchanged.
    from .personal_tokens import pat_principal_or_none
    _pat = pat_principal_or_none(request)
    if _pat is not None:
        return remember_caller(request, _pat)
    token = _auth.parse_cookie(_cookies_str(request), "edablo_session")
    session = _auth.get_session(token)
    if not session:
        raise HTTPException(status_code=401, detail="Unauthorized")
    user = resolve_user_from_session(session)
    if not user:
        raise HTTPException(status_code=401, detail="Unauthorized")
    # T54-S2b: the request HOST is authoritative for the active tenant. A session
    # is minted bound to the tenant the user logged into (tenant_auth.tenant_login
    # resolves the user inside that tenant's own users table). If the request
    # arrives on a *different* registered tenant's host -- e.g. a cookie shared
    # across *.example.com subdomains and replayed -- reject it: the session does not
    # belong to this tenant (no cross-tenant access via a replayed cookie). Hosts
    # that don't map to a registry subdomain (the panel.example.com alias,
    # the DEV host, localhost) resolve to None and fall back to the session tenant,
    # so Northwind and DEV are unaffected.
    #
    # T83-S5: host authority is now ABSOLUTE -- there is no bypass left. The old
    # platform-operator session (`_op`, T54-S4) was authoritative OVER the host,
    # which is precisely what let a single session drive ANY tenant's workspace
    # ("enter as dev"). That operator is gone: no session can act outside the
    # tenant it was minted for, so in-app cross-tenant reach no longer exists.
    # Emergency access to customer data = SSH/psql, OUTSIDE the application.
    # Legacy `_op` cookies minted before this cut carry a tenant like any other
    # session and now face the same host check -- they simply stop being special.
    #
    # A well-formed session always carries the tenant it was minted for
    # (tenant_login sets it). A session WITHOUT a tenant is malformed/legacy ->
    # reject; never silently assume northwind (or any tenant), so nobody can land on
    # a tenant by accident.
    sess_tid = session.get("tenant_id")
    if not sess_tid:
        raise HTTPException(status_code=401, detail="Unauthorized")
    host_tid = tenant_id_from_host(request_host(request))
    if host_tid and host_tid != sess_tid:
        raise HTTPException(status_code=401, detail="Unauthorized")
    active_tid = host_tid or sess_tid
    # T83-S3: a tenant suspended (active=False on the registry) AFTER this session
    # was minted must lose access on its very next request, not linger until the
    # cookie expires. get_tenant returns None for an inactive/unknown tenant ->
    # drop the session (bounced to login, which shows the 'suspended' message).
    # The management tenant + northwind + dev are always active, so this is a no-op for
    # them. (T83-S5: the operator exemption that used to skip this is gone.)
    from .tenant_manager import get_tenant
    if not get_tenant(active_tid):
        raise HTTPException(status_code=401, detail="Unauthorized")

    # T2441 (audit part 29) + T2412 p2: the user snapshot in the session is frozen
    # at login. Re-check the live row (30 s cache, see session_liveness): a deleted
    # or renamed account, a deactivated one or one with a forced password reset
    # loses the session on its next request, not when the cookie runs out. Its
    # sessions are revoked too, so a later reactivation does not revive them.
    #
    # T2465 (R2-23 follow-up): the same read answers what the person may do NOW.
    # role / roles / designer / developer come from the users table, not from the
    # snapshot (`_pu`), which is frozen at sign-in and shared by two processes --
    # a demotion holds within the cache window even if an old snapshot survives.
    rights = _check_live_account(session, active_tid)
    user = dict(user, role=rights["role"], roles=list(rights["roles"]),
                designer=bool(rights["designer"]), developer=bool(rights["developer"]))

    role = get_effective_role(user, session)
    current = {
        "user":      user,
        "session":   session,
        "role":      role,
        "tenant_id": active_tid,
        # T2232: the browser reads the draft interface (Designer / View-As);
        # permissions_common.gate_namespace honours it for a designer only.
        "read_draft": request.headers.get("x-edablo-read-draft") == "1",
    }
    # T2365: the company may require 2FA of this person (off by default).
    from . import twofa_policy
    twofa_policy.enforce(request.url.path, current)
    return remember_caller(request, current)
