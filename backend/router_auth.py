# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_auth.py — endpointy autentykacji (multi-tenant)
# POST /api/auth/login, POST /api/auth/logout, GET /api/auth/me

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import contextvars
import os, re
from fastapi import APIRouter, Body, Depends, Request, HTTPException, UploadFile, File, Form
from fastapi.responses import JSONResponse
from pydantic import BaseModel
import auth as _auth
from .public_errors import upstream_error   # T2513
from .audit import log_auth   # T1788
from .deps import get_current_user
from .baserow_client import br_host_headers   # T1347
# T83-S5: operator_login + the operator-only registry helpers (list_all_tenants,
# set_max_databases) left with the /operator/* endpoints. Both helpers still exist
# in tenant_manager and are used by the Customers tab (router_customers).
from .attempt_guard import SIGN_IN_ACCOUNT, SIGN_IN_IP, TOO_MANY, account_key, address_group, client_ip, checked_sign_in   # T1424
from . import security_alerts   # T2286
from .tenant_auth import tenant_login
from .tenant_paths import DEFAULT_TENANT
from .limits import RateLimiter   # T2443
from .turn_gates import avatar_turn
from .tenant_manager import get_tenant
from .observability.swallow import swallow

router = APIRouter()
from .session_cookie import (  # noqa: F401  -- COOKIE re-exported: imported from here by other modules
    COOKIE, OLD_COOKIE, set_session_cookie, clear_session_cookie, session_max_age, set_device_cookie,
)


def _initials(name: str) -> str:
    parts = name.split()
    if len(parts) >= 2:
        return (parts[0][0] + parts[-1][0]).upper()
    return name[:2].upper() if name else "?"


_AVATAR_MAX  = 2 * 1024 * 1024  # 2 MB
_AVATAR_MIME = {"image/png": ".png", "image/jpeg": ".jpg",
                "image/webp": ".webp", "image/gif": ".gif"}
_SAFE_LOGIN  = re.compile(r"[^a-z0-9._-]")


def _avatar_url_from_files(files, tenant_id: str = None):
    """Build a /api/file proxy URL from a Baserow file-field value (JSONB list
    of file objects). Returns None when unset. T137: when tenant_id is known
    the URL carries a signed file token (sig/exp) for that tenant."""
    if isinstance(files, str):
        import json as _json
        try:
            files = _json.loads(files)
        except Exception:
            return None
    if not isinstance(files, list) or not files:
        return None
    f0 = files[0] or {}
    name = f0.get("name")
    if not name:
        return None
    from urllib.parse import quote as _q
    url = f"/api/file?name={_q(name)}&inline=true"
    mime = f0.get("mime_type") or ""
    if mime:
        url += f"&mime_type={_q(mime)}"
    if tenant_id:
        try:
            from .file_tokens import sig_query as _sig_q
            url += _sig_q(name, tenant_id)          # T137 S1
        except Exception:
            pass
    return url


def _avatar_url_for(login: str, tenant_id: str = None):
    """Avatar /api/file URL for a login (email), read from the user's identity
    row. T54-S3: the tenant's OWN users table when tenant_id resolves to one,
    else the shared master panel_users (850). None if unset / unknown / on error."""
    if not login:
        return None
    try:
        from .pg import pg_connect
        from .tenant_manager import tenant_users_table
        tid, fmap = tenant_users_table(tenant_id or "")
        if not (tid and fmap and fmap.get("avatar") and fmap.get("email")):
            return None
        conn = pg_connect(connect_timeout=5)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    f"SELECT {fmap['avatar']} FROM database_table_{tid} "
                    f"WHERE lower({fmap['email']})=lower(%s) AND NOT trashed LIMIT 1",
                    (login,),
                )
                r = cur.fetchone()
        finally:
            conn.close()
    except Exception:
        return None
    return _avatar_url_from_files(r[0], tenant_id) if r else None


def _set_avatar_file(login: str, value, tenant_id: str = None):
    """PATCH the user's avatar file field (matched by email) on their tenant
    identity row. value=[] clears it, [{"name": <baserow_file_name>}] sets it.
    T54-S3: the tenant's OWN users table when tenant_id resolves to one, else the
    shared master panel_users (850)."""
    from .pg import pg_connect
    from .tenant_manager import tenant_users_table
    from .baserow_admin import _br_j
    tid, fmap = tenant_users_table(tenant_id or "")
    if not (tid and fmap and fmap.get("avatar") and fmap.get("email")):
        raise HTTPException(404, "User record not found")
    conn = pg_connect(connect_timeout=5)
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT id FROM database_table_{tid} "
                f"WHERE lower({fmap['email']})=lower(%s) AND NOT trashed LIMIT 1",
                (login,),
            )
            r = cur.fetchone()
    finally:
        conn.close()
    if not r:
        raise HTTPException(404, "User record not found")
    _br_j(f"/api/database/rows/table/{tid}/{r[0]}/", "PATCH", {fmap['avatar']: value})


def _live_name(login: str, tenant_id: str | None = None):
    """Display name read live from the user's row, so name edits show up without
    re-login. Reads the tenant's own users table when tenant_id resolves to one
    (T54-S2a), else the shared master panel_users (850). None on miss/error."""
    if not login:
        return None
    try:
        from .pg import pg_connect
        from .tenant_manager import (get_tenant, _tenant_user_fieldmap,
                                     _U_TBL, _U_EMAIL, _U_NAME)
        users_tid = None
        tk = (tenant_id or "").strip().lower()
        if tk:
            users_tid = (get_tenant(tk) or {}).get("users_table_id")
        if users_tid:
            fmap = _tenant_user_fieldmap(int(users_tid))
            if fmap and fmap.get("email") and fmap.get("name"):
                conn = pg_connect(connect_timeout=5)
                try:
                    with conn.cursor() as cur:
                        cur.execute(
                            f"SELECT {fmap['name']} FROM database_table_{int(users_tid)} "
                            f"WHERE lower({fmap['email']})=lower(%s) AND NOT trashed LIMIT 1",
                            (login,),
                        )
                        r = cur.fetchone()
                finally:
                    conn.close()
                return (r[0] or None) if r else None
        # fallback: shared master panel_users (850)
        conn = pg_connect(connect_timeout=5)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    f"SELECT {_U_NAME} FROM {_U_TBL} "
                    f"WHERE lower({_U_EMAIL})=lower(%s) AND NOT trashed LIMIT 1",
                    (login,),
                )
                r = cur.fetchone()
        finally:
            conn.close()
    except Exception:
        return None
    return (r[0] or None) if r else None


def _too_many(seconds):
    """T1424: a refused attempt, in the shape /login already answers in.

    {error} and not {detail}, because api/auth.js reads res.json() whatever the
    status and the sign-in form renders `error` -- a 429 shaped like the 401
    beside it needs no client change to be readable. It names no account and no
    reason beyond the limit: SIGN_IN_ACCOUNT counts ANY username, existing or
    not, so this cannot become the enumeration oracle that the generic
    "Invalid username or password" exists to avoid."""
    return JSONResponse({"error": TOO_MANY % seconds}, status_code=429,
                        headers={"Retry-After": str(seconds)})


def _sign_in_failed(ip_key, acct_key):
    SIGN_IN_IP.fail(ip_key)
    SIGN_IN_ACCOUNT.fail(acct_key)


def _sign_in_passed(acct_key):   # not the address: it counts failures against EVERY account
    SIGN_IN_ACCOUNT.passed(acct_key)


@router.post("/login")
# T299b: sync `def` (threadpool). tenant_login does PG reads + password-hash
# verification (CPU-bound) and record_login writes PG -- as `async def` all of
# it ran ON the event loop, so a burst of logins starved /api/health (the T299
# bug class). Form parsing becomes explicit Form(...) params (sync handlers
# cannot await request.form()); `request` stays for headers/client (sync-safe).
def login(request: Request, username: str = Form(""), password: str = Form(""),
          remember: str = Form("")):
    """Loguje użytkownika — ustawia cookie sesji (session_cookie.py)."""
    username = str(username or "").strip()
    password = str(password or "")
    remember = str(remember or "") == "on"

    # T1424: the address brake comes FIRST, before this request is allowed to
    # cost anything. bcrypt is ~0.1-0.3 s of CPU per try, so a limiter placed
    # after the password check would stop the guessing and pay the DoS in full.
    ip_key = client_ip(request)
    wait = SIGN_IN_IP.retry_after(ip_key)
    if wait:
        # T2286: a REFUSED attempt is not written to the audit log, so the alert
        # counter is the only place the loud part of a guessing run is seen.
        security_alerts.sign_in_failed(None, username, ip_key, refused=True)
        return _too_many(wait)

    # Tenant is decided by the HOST (T54-S2a). dev.example.com and the
    # panel.example.com alias don't map to a registry subdomain, so they
    # fall back to the operator tenant (northwind), matching the registry fallback.
    from .tenant_context import request_host, tenant_id_from_host
    _host = request_host(request)
    host_tenant = tenant_id_from_host(_host)
    if host_tenant is None:
        # The active-only resolve missed. Distinguish a SUSPENDED customer (its
        # subdomain stops resolving while active=False) from a genuinely unknown
        # host (apex / www / the alias / dev). A known but inactive subdomain ->
        # tell the user the workspace is suspended, instead of silently falling
        # back to northwind and returning "Invalid" (which would also try the
        # customer's credentials against northwind). T83-S3.
        if tenant_id_from_host(_host, include_inactive=True) is not None:
            # Not counted as a failed attempt: this answer costs a registry read
            # and can never succeed while the workspace is suspended, so there is
            # no expensive path behind it to protect -- and counting it would
            # lock a customer out of the address they will use again the day
            # their workspace comes back.
            return JSONResponse(
                {"error": "This workspace has been suspended. Contact your administrator."},
                status_code=401,
            )
        host_tenant = DEFAULT_TENANT   # genuine apex / unknown host -> operator tenant (unchanged)

    # T1424: the per-account brake, once the host has said WHICH account this is.
    # Keyed on the username as typed, whether or not it exists -- an account that
    # only locks when it is real would answer "does this address have an account
    # here?" for anyone willing to knock five times.
    acct_key = account_key(request, host_tenant, username)   # T2691
    # T2386: the demo login's password is printed on this page, so a per-ACCOUNT brake
    # protects nothing and lets one visitor lock out all; the address brake applies.
    from . import public_demo
    if public_demo.is_demo_login(host_tenant, username):
        acct_key = "demo:%s:%s" % (host_tenant, address_group(ip_key))
        if not public_demo.take_sign_in(ip_key):   # T2691: so many per address,
            return _too_many(600)
        remember = False                           # and never a long session
    # T2718: the check and the count of its failure are one turn, so parallel guesses get no extra tries
    wait, checked = checked_sign_in(
        ((SIGN_IN_IP, ip_key), (SIGN_IN_ACCOUNT, acct_key)), lambda: _sign_in_failed(ip_key, acct_key),
        lambda: tenant_login(username, password, remember=remember, tenant_id=host_tenant))
    if wait:
        security_alerts.sign_in_failed(host_tenant, username, ip_key, refused=True)   # T2286
        return _too_many(wait)
    token, tenant_id, must_reset, error = checked
    if error == "deactivated":
        log_auth("auth.login_deactivated", username, host_tenant, ip=ip_key)
        security_alerts.sign_in_failed(host_tenant, username, ip_key)   # T2286
        return JSONResponse(
            {"error": "Your account has been deactivated. Contact your administrator."},
            status_code=401,
        )
    if error == "unavailable":
        # T2437 p1, T2605: the 2FA store or the user store could not be read. No session, and not a failed
        # attempt either (a database blip must not lock anyone out); the user reads
        # what happened instead of "wrong password".
        if tenant_id:
            log_auth("auth.login_2fa_unavailable", username, host_tenant, ip=ip_key)
        else:
            log_auth("auth.login_unavailable", username, host_tenant, ip=ip_key)   # T2605
        return JSONResponse(
            {"error": "Sign-in is temporarily unavailable. Try again in a moment."},
            status_code=503,
        )
    if must_reset:
        _sign_in_passed(acct_key)              # the password WAS right
        return JSONResponse({"requires_password_reset": True, "email": username})
    if error == "totp_required":
        # T33: password right, second factor due: a short-lived single-use challenge,
        # exchanged with a TOTP / recovery code at POST /api/auth/login/2fa.
        from . import twofa
        challenge = twofa.new_challenge(username, tenant_id, remember)
        # Neither passed nor failed: the password was right but the sign-in is
        # not over. The counts stay standing so that the code step continues on
        # the same allowance -- see router_twofa.login_2fa.
        return JSONResponse({"requires_2fa": True, "challenge": challenge})
    if error or not token:
        # ⚠ ZAPISUJEMY LOGIN, KTORY PODANO: konto moze nie istniec, a seria porazek
        # na nieistniejacy login wyglada inaczej niz na prawdziwy.
        log_auth("auth.login_failed", username, host_tenant, ip=ip_key)
        security_alerts.sign_in_failed(host_tenant, username, ip_key)   # T2286
        return JSONResponse({"error": "Invalid username or password"}, status_code=401)

    # best-effort: stamp last login time + client IP (behind nginx → X-Forwarded-For)
    try:
        # T1424: the same trustworthy hop the guards key on, never the FIRST
        # X-Forwarded-For entry, which is whatever the caller sent.
        from .tenant_manager import record_login
        record_login(username, ip_key, tenant_id=tenant_id)
    except Exception:
        pass

    _sign_in_passed(acct_key)
    log_auth("auth.login", username, tenant_id, ip=ip_key, remember=bool(remember))
    response = JSONResponse({"ok": True, "tenant_id": tenant_id})
    set_session_cookie(response, token, remember=remember, request=request)
    set_device_cookie(response, request, tenant_id, username)   # T2691
    return response


class InvitePasswordRequest(BaseModel):
    new_password: str


# T2399: a token is 256 random bits, so this limit is not about guessing it -- it
# stops a loop of bcrypt hashes (one per POST) and of database lookups per address.
# T2448: only FAILURES count (an unknown or expired link). A company behind one
# address whose staff all open their invite mails in the same minute used to be
# refused at the thirty-first person; a valid link costs nothing against the allowance.
_INVITE = RateLimiter("invite link", 30, 900)


def _invite_limit(request):
    if _INVITE.count("ip:%s" % client_ip(request)) >= 30:
        raise HTTPException(429, "Too many attempts. Wait a few minutes and try again.",
                            headers={"Retry-After": "900"})


def _invite_failed(request):
    _INVITE.add("ip:%s" % client_ip(request))


@router.get("/invite/{token}")
def invite_info(token: str, request: Request):
    """Public: validate an invite token and return the bound email so the
    set-password page can prefill it (read-only). 404 if invalid/expired. T54-S3:
    the HOST decides which tenant's users table the token lives in. T2559:
    `returning` is told only to the holder of a valid link."""
    from . import invite_tokens
    from .tenant_context import request_host, tenant_id_from_host
    _invite_limit(request)
    host_tenant = tenant_id_from_host(request_host(request)) or DEFAULT_TENANT
    info = invite_tokens.peek(token, host_tenant)
    if not info:
        _invite_failed(request)
        raise HTTPException(404, "This invite link is invalid or has expired")
    return {"email": info["email"], "returning": bool(info.get("returning"))}


@router.post("/invite/{token}")
def invite_accept(token: str, req: InvitePasswordRequest, request: Request):
    """Public: consume an invite token, set the user's password, clear the
    must_reset flag and sign the user in (full session cookie). The email is
    taken from the token (owner-controlled) — never from the request body.

    T2399: the same link serves the first invite AND "Forgot password", so it is
    a sign-in and gets a sign-in's gates: an account deactivated after the link
    went out is refused; an account with two-factor sign-in gets a challenge, not
    a session (whoever reads the mailbox must still pass the second factor); the
    link is burned by one UPDATE, so two parallel POSTs cannot both set a
    password; every other session of the account ends (the password changed);
    and the audit log says it happened."""
    from . import invite_tokens, twofa
    from .pg import pg_connect
    from .tenant_context import request_host, tenant_id_from_host
    from .tenant_manager import (
        tenant_users_table, hash_password, invalidate_tenant_cache,
        get_tenant,
    )
    from .baserow_admin import _br_j

    if not req.new_password or len(req.new_password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters")
    _invite_limit(request)
    ip = client_ip(request)

    host_tenant = tenant_id_from_host(request_host(request)) or DEFAULT_TENANT
    info = invite_tokens.peek(token, host_tenant)
    if not info:
        _invite_failed(request)
        raise HTTPException(404, "This invite link is invalid or has expired")
    email = info["email"]
    row_id = info["row_id"]
    tenant_id = info["tenant_id"]
    if not get_tenant(tenant_id):
        raise HTTPException(403, "Tenant is inactive")

    tid, fmap = tenant_users_table(tenant_id)
    if not tid or not fmap:
        raise HTTPException(503, "User store unavailable")

    # role + name + CAPABILITIES for the session (token already gave us
    # row_id/email/tenant). T1739: the capability columns used to be left out, so
    # the session this hands the user straight after they pick their password had
    # designer=False even when the row said True -- for a tenant's first owner that
    # is the whole difference between landing in the panel and landing on "This page
    # doesn't exist.", and logging out and back in was the undocumented cure.
    role_c = fmap.get("role"); name_c = fmap.get("name")
    des_c = fmap.get("designer"); dev_c = fmap.get("developer")
    act_c = fmap.get("active")
    try:
        with closing(pg_connect(connect_timeout=5)) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"SELECT {role_c or 'NULL'}, {name_c or 'NULL'}, "
                    f"{des_c or 'NULL'}, {dev_c or 'NULL'}, {act_c or 'true'} "
                    f"FROM database_table_{tid} WHERE id = %s AND NOT trashed LIMIT 1",
                    (row_id,))
                row = cur.fetchone()
    except Exception:
        raise HTTPException(503, "Database unavailable")
    if not row:
        _invite_failed(request)
        raise HTTPException(404, "This invite link is invalid or has expired")
    role, name, designer, developer, active = row
    if not active:
        # T2399: deactivated inside the 72 h window. The link stays unused, so
        # re-activating the account makes it work again without a new mail.
        log_auth("auth.invite_deactivated", email, tenant_id, ip=ip)
        raise HTTPException(403, "Your account has been deactivated. Contact your administrator.")
    # Asked BEFORE the link is burned: TwofaUnavailable (503) leaves it usable.
    has_2fa = twofa.totp_enabled(tenant_id, row_id)

    # The password is written by the same statement that burns the link (password
    # in panel.user_secrets, out of the in-app users table): either both happen or
    # neither does. The must_reset flag is a non-sensitive roster field and stays
    # in-table.
    if not invite_tokens.consume(token, tenant_id, row_id,
                                 password_hash=hash_password(req.new_password)):
        # Another request used it between the peek above and now.
        raise HTTPException(404, "This invite link is invalid or has expired")

    if fmap.get("must_reset"):
        _br_j(f"/api/database/rows/table/{tid}/{row_id}/", "PATCH",
              {fmap["must_reset"]: False})
    invalidate_tenant_cache()
    from .tenant_auth import revoke_other_sessions
    revoked = revoke_other_sessions(email, tenant_id)   # no cookie spared: none is ours yet
    log_auth("auth.invite_accepted", email, tenant_id, ip=ip, sessions_revoked=revoked,
             second_factor=has_2fa)

    if has_2fa:
        # The password is set; the session waits for the code, exactly as after a
        # password sign-in (router_twofa.login_2fa mints it).
        return JSONResponse({"ok": True, "requires_2fa": True, "email": email,
                             "challenge": twofa.new_challenge(email, tenant_id, False)})

    # auto sign-in -- T1033: ONE place mints sessions (tenant_auth.mint_session);
    # this path used to hand-roll a SESSIONS entry, drifting from the login/2FA
    # shape (no roles list, no designer/developer flags) and pinning the default
    # TTL by hand.
    # T1977: the column holds the whole SET ('role1,role4,role5'). It used to go
    # through _clamp_role, which keeps ONE slot, with no "roles" key -- so every
    # account's first session after its invite carried ['role1'] and a narrow
    # sidebar until a re-login. Parse it the way a password login does.
    from .tenant_auth import mint_session
    from .tenant_users import _parse_roles, _primary_role
    _roles = _parse_roles(role)
    sess_token = mint_session(email, {"name": name or email, "role": _primary_role(_roles),
                                      "roles": _roles,
                                      "designer": bool(designer), "developer": bool(developer)},
                              tenant_id, remember=False)

    # stamp last_login + IP (same as normal login)
    try:
        from .tenant_manager import record_login
        record_login(email, ip, tenant_id=tenant_id)   # T1424: the hop Caddy wrote
    except Exception:
        pass

    response = JSONResponse({"ok": True, "tenant_id": tenant_id})
    set_session_cookie(response, sess_token, request=request)
    set_device_cookie(response, request, tenant_id, email)
    return response


# ── T35-S2: self-service password reset ("Forgot password") ──────────────────
class ForgotPasswordRequest(BaseModel):
    email: str
    lang: str | None = None     # T2559: language of the page that asked, for the mail


# in-memory throttle: (tenant, email) and client IP -> [timestamps]. Process-local
# (like auth.SESSIONS) — enough to stop a mail-bomb loop; not a distributed limiter.
_FORGOT_WINDOW = 3600          # 1 h
_FORGOT_MAX    = 3            # per key, per window


_FORGOT = RateLimiter("password reset", _FORGOT_MAX, _FORGOT_WINDOW)   # T2443: limits.py


def _forgot_throttled(key: str) -> bool:
    return _FORGOT.take(key) < 0


@router.post("/forgot-password")
def forgot_password(req: ForgotPasswordRequest, request: Request):
    """Public: mail a one-time reset link to a registered address of THIS host's
    tenant. Always answers {ok:true} — an unknown address, a deactivated account or
    a mail hiccup must all look identical, otherwise this endpoint becomes a user
    enumeration oracle. Same token mechanism as the invite link (72 h, single use)."""
    from . import mailer
    from .tenant_context import request_host, tenant_id_from_host

    email = (req.email or "").strip().lower()
    host_tenant = tenant_id_from_host(request_host(request)) or DEFAULT_TENANT
    from . import public_demo
    if public_demo.mail_blocked(host_tenant):      # T2386: the demo sends no mail
        return {"ok": True}

    # T1424: same correction as the sign-in guards -- the first X-Forwarded-For
    # entry is client input, so this throttle was one forged header away from
    # being no throttle at all.
    if _forgot_throttled(f"ip:{address_group(client_ip(request))}") or _forgot_throttled(f"u:{host_tenant}:{email}"):
        return {"ok": True}                            # silent: same shape as success

    from .edablo_mode import is_self_hosted
    if is_self_hosted() and not mailer.configured():
        # T2357: no mail in this installation, so "check your inbox" would be a lie. Said
        # before the address is looked at: the answer is the same for everybody.
        return {"ok": True, "mail": False}
    if "@" in email:
        # T1564: everything that depends on whether the account exists happens
        # AFTER the answer. The lookup, the token and above all the mail took
        # time only for a real address, so the clock named the accounts.
        _RESET_POOL.submit(contextvars.copy_context().run,
                           _mail_reset_link, host_tenant, email, req.lang)
    return {"ok": True}


_RESET_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="reset-mail")


def _mail_reset_link(host_tenant: str, email: str, lang: str | None = None) -> None:
    """The account-dependent half of "Forgot password". Runs off the request, so
    a failure has nowhere to go but the log."""
    try:
        from . import invite_tokens, mailer
        from .tenant_manager import tenant_users_table, get_tenant_user, get_tenant

        user = get_tenant_user(email, host_tenant)
        if not user or not user.get("active"):
            return                                     # unknown / deactivated
        tid, fmap = tenant_users_table(host_tenant)
        if not tid or not fmap:
            return
        from .router_provision import _find_user_row_id   # single source for this lookup
        row_id = _find_user_row_id(email, tid, fmap, host_tenant)
        if not row_id:
            return

        token = invite_tokens.create_for_row(row_id, host_tenant, tid, fmap)
        mailer.send_reset_email(host_tenant, email, token,
                                workspace_name=(get_tenant(host_tenant) or {}).get("name", ""),
                                lang=lang)
    except Exception:
        swallow("router_auth._mail_reset_link", tenant=host_tenant)


# ── T83-S5: the platform operator is GONE ────────────────────────────────────
# `/operator/login`, `/operator/tenants`, `/operator/enter` ("enter as dev") and
# `/operator/tenant/max-databases` used to live here. Together they were a
# cross-tenant god-mode: one login against the control-plane platform_users table
# minted an `_op` session that overrode host authority and entered ANY customer's
# workspace with owner visibility. The entire capability is removed, not re-gated
# -- a re-gated version pointed at the EDABLO owner would be the same back door
# with a different key.
#
# Replacements, all data-blind (they touch the registry, never customer rows):
#   * add a customer            -> POST /api/customers          (T83-S2)
#   * suspend / activate, limit -> /api/customers/*             (T83-S3)
#   * recover a locked-out user -> POST /api/customers/send-reset (T83-S4; the
#                                  link is mailed to the CUSTOMER, never shown
#                                  to the EDABLO owner)
#   * debug a customer's build  -> per-tenant beta channel      (T84)
#   * emergency data access     -> SSH/psql, outside the app
@router.post("/logout")
# T299b: sync `def` -- no awaits existed; _auth.logout persists the session
# store to disk, which ran ON the event loop.
def logout(request: Request):
    """Wylogowuje — usuwa sesję i cookie."""
    # A left-over cookie of the earlier name signs nobody in, but its session is still
    # stored: end it too, not only the cookie (T2572).
    for token in {request.cookies.get(name) for name in (COOKIE, OLD_COOKIE)} - {None, ""}:
        # kto sie wylogowal, trzeba odczytac PRZED skasowaniem sesji -- potem nie ma juz skad
        _sess = _auth.get_session(token)
        if not _sess:
            continue                 # no such session: nothing to end, nothing to record
        log_auth("auth.logout", _sess.get("login"), _sess.get("tenant_id"),
                 ip=client_ip(request))
        _auth.logout(token)
    response = JSONResponse({"ok": True})
    clear_session_cookie(response, request=request)
    return response


@router.post("/logout-everywhere")
def logout_everywhere(request: Request, current=Depends(get_current_user), revoke_tokens: bool = Body(False, embed=True)):
    """T1787 (audyt P-03): konczy WSZYSTKIE sesje wolajacego poza biezaca.

    Mieszka TU, obok `logout`, a nie w provisioningu -- to jest ta sama czynnosc
    o szerszym zasiegu, a nie zarzadzanie kontem. (Pierwsza wersja wyladowala
    w router_provision i zapadka rozmiaru slusznie ja stamtad wypchnela.)

    Dostepne dla KAZDEGO zalogowanego, nie tylko dla wlasciciela: to jest reakcja
    na „chyba zostawilem sie zalogowanego na cudzym laptopie", a takiej reakcji nie
    warunkuje sie rola. Do 2026-09-20 nie bylo jej wcale -- `logout` kasowal dokladnie
    jeden token, a zmiana hasla zadnego, wiec jedyna droga byla prosba do wlasciciela
    o dezaktywacje i ponowne wlaczenie konta. Pomiar z tego dnia: 1761 waznych sesji
    na 10 loginow, max 829 na jeden, ttl 30 dni.

    Wlasna sesja przezywa celowo: uzytkownik ma zobaczyc potwierdzenie, a nie ekran
    logowania, ktory wyglada jak blad.
    """
    from . import public_demo   # T2386: one shared login -- this would sign out every visitor
    public_demo.refuse_for_demo_account(current, "sign out other sessions")
    _cookies = "; ".join(f"{k}={v}" for k, v in request.cookies.items())
    token = _auth.session_token(_cookies)
    login = (current.get("session", {}).get("login") or "").strip().lower()
    n = _auth.revoke_sessions(login, current.get("tenant_id"), except_token=token)
    log_auth("auth.logout_everywhere", login, current.get("tenant_id"),
             ip=client_ip(request), revoked=n)
    security_alerts.logout_everywhere(current.get("tenant_id"), login,
                                      ip=client_ip(request), revoked=n)   # T2286
    from .invite_tokens import end_link_of
    end_link_of(login, current.get("tenant_id"))   # T2674
    from .account_links import after_sign_out   # T2679
    return {"ok": True, "sessions_revoked": n, **after_sign_out(current, current.get("tenant_id"), login, revoke_tokens)}


def _public_demo_flag(tenant_id):
    from . import public_demo
    return public_demo.is_public(tenant_id)


@router.get("/demo-login")
def demo_login(request: Request):
    """T2386, public: the shared sign-in of the public demo tenant behind THIS host,
    so the login page can print it. {demo:false} on every other host -- the same
    shape whether the tenant exists or not."""
    from . import public_demo
    from .tenant_context import request_host, tenant_id_from_host
    cfg = public_demo.config(tenant_id_from_host(request_host(request)))
    if not cfg:
        return {"demo": False}
    return {"demo": True, "login": cfg["login"], "password": cfg["password"]}


@router.get("/me")
def me(request: Request):
    """Zwraca dane zalogowanego użytkownika lub 401."""
    ctx = get_current_user(request)
    user      = ctx["user"]
    session   = ctx["session"]
    role      = ctx["role"]
    tenant_id = ctx["tenant_id"]
    real_role = user.get("role", role)
    # T56: view_as is now a role SET (list) or None. real_roles = the user's
    # actual tags; roles = the effective set for UI gating (a non-empty View-As
    # preview narrows it). The frontend mirrors gates with `roles`.
    # T2416: both read the server's own derivation -- the preview is honored for an
    # owner OR a designer, and a designer not previewing is judged as an owner by
    # the data gates (gate_roles), so the UI mirror gets the same set.
    from .permissions_common import view_as_preview as _vap, gate_roles as _gate_roles
    va_list    = sorted(_vap(ctx))
    real_roles = user.get("roles") or ([real_role] if real_role else [])
    ui_roles   = va_list if va_list else (
        real_roles if "owner" in real_roles or "owner" not in _gate_roles(ctx)
        else list(real_roles) + ["owner"])
    tenant    = get_tenant(tenant_id)
    tenant_name = tenant.get("name", tenant_id) if tenant else tenant_id
    _login     = session.get("login", "")
    avatar_url = _avatar_url_for(_login, tenant_id)
    name       = _live_name(_login, tenant_id) or user.get("name", "")
    from .permissions import capabilities as _caps        # T63: capability axis
    from .tenant_manager import is_dev_tenant as _is_dev
    from .edablo_mode import mode as _edablo_mode, is_self_hosted as _is_self_hosted   # T2338, T2358
    from .recovery_selfhosted import level as _recovery_level   # T2642
    from .compose_profiles import previews_off as _previews_off   # T2531
    from .tenant_settings import roles_payload as _roles_payload   # T65 role config
    _cap = _caps(ctx)
    try:
        from . import baserow_identity as _bid
        _br_uid = _bid.baserow_user_id(tenant_id, _login)   # T53: my own Baserow account id — lets the UI self-filter change-flash; T2434: this tenant's, not the first with that e-mail
    except Exception:
        _br_uid = None
    from .twofa_policy import setup_required as _twofa_setup_required   # T2365
    return {
        # T2365: the company requires 2FA of this person and they have none yet --
        # the frontend shows the setup screen instead of the app.
        "twofa_setup_required": _twofa_setup_required(ctx),
        "name":      name,
        "email":     _login,
        "baserow_user_id": _br_uid,
        "role":      role,
        "roles":     ui_roles,
        "real_role": real_role,
        "real_roles": real_roles,
        "view_as":   va_list,
        "initials":  _initials(name),
        "env":       os.environ.get("PANEL_ENV", "live"),
        "tenant_id":   tenant_id,
        "tenant_name": tenant_name,
        "avatarUrl":   avatar_url,
        # T83-S5: `is_operator` is gone from /me -- no session is an operator any
        # more, and the UI it used to unlock (operator switcher, tenant creation
        # under Users) has been removed with it.
        # T63 capability axis (orthogonal to roles): owner=>both, developer implies designer.
        "designer":      _cap["designer"],
        "developer":     _cap["developer"],
        "is_dev_tenant": _is_dev(tenant_id),
        # T2338: installation mode. `single` (self-hosted, one tenant) hides the
        # platform chrome -- Customers, Usage/plans, the code-lab; the API refuses
        # the same surfaces on its own (backend/edablo_mode.py).
        "edablo_mode":   _edablo_mode(),
        # T2358: somebody's own installation (one company or many) -- no code-lab, no
        # Recovery, Integrations instead. False on our servers.
        "self_hosted":   _is_self_hosted(),
        # T2642: Recovery in THIS installation: "platform" on our servers, else the
        # installation's own setting ("off" hides the menu entry, "nightly" shows it).
        "recovery":      _recovery_level(),
        # T2531: previews this installation has not switched on ("office", "cad"); the
        # files then show an icon and a sentence instead of a request that must fail.
        "previews_off":  _previews_off(),
        # T2386: the public demo tenant -- the frontend shows the reset banner.
        "public_demo":   _public_demo_flag(tenant_id),
        # T58: every tenant keeps draft/live interface namespaces (T58-S3
        # normalised Northwind too), so the owner's Draft/Live toggle +
        # interface-publish UI is always available.
        "interface_namespaced": True,
        # T65: per-tenant opaque role slots — {config:{slot:{label,color,active}},
        # active:[ordered slot ids]}. The UI reads labels/colours/active from here
        # and every role picker iterates `active` (inactive slots never shown).
        "roles_config": _roles_payload(tenant_id),
        # T2271: the caller's row in the tenant's DECLARED people table (T1762,
        # people_map) -- what a client-side "Mine" filter compares a link to that
        # table against (the production tree's person filter). Matched on the
        # login e-mail, never the name; null when nothing is mapped or the
        # account has no row, and the filter then says so instead of guessing.
        "person": _person_of(ctx),
    }


def _person_of(ctx):
    """{tableId, rowId} or None. No mapping -> no query at all (the common case)."""
    from . import people_map as _pm
    m = _pm.mapping_for(ctx.get("tenant_id"))
    if not m:
        return None
    from .pg import pg_connect
    conn = pg_connect()
    try:
        rid = _pm.row_id_for(conn.cursor(), ctx.get("tenant_id"), ctx)
    finally:
        conn.close()
    return {"tableId": int(m["tableId"]), "rowId": int(rid)} if rid is not None else None


_AVATAR_FORMATS = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp", "GIF": "image/gif"}


def _avatar_type(data: bytes) -> str:
    """The mime type of a picture Pillow can read, or "" (T2399)."""
    import io
    from PIL import Image
    try:
        with Image.open(io.BytesIO(data), formats=tuple(_AVATAR_FORMATS)) as im:   # T2695: no other decoder
            fmt = im.format
            im.verify()
    # silent-ok: anything Pillow cannot read is "not a picture" -- the caller answers 400
    except Exception:   # noqa: BLE001
        return ""
    return _AVATAR_FORMATS.get(fmt or "", "")


def read_avatar_upload(file, current=None):
    """(bytes, mime, ext) of an avatar upload, or 400: own and owner's (router_provision).
    T2399: never more than one byte past the limit in memory (body_limit.py allows
    a signed-in caller 64 MB); the type is what the BYTES are, not the claim."""
    avatar_turn(current)
    data = file.file.read(_AVATAR_MAX + 1)
    if len(data) > _AVATAR_MAX:
        raise HTTPException(400, "File too large (max 2 MB)")
    ct = _avatar_type(data)
    ext = _AVATAR_MIME.get(ct)
    if not ext:
        raise HTTPException(400, "Unsupported file type (png/jpg/webp/gif)")
    return data, ct, ext


@router.post("/avatar")
# T299b: sync `def` -- the Baserow upload (requests, timeout=60) and the
# identity-row write ran ON the event loop. file.file is the sync spooled
# tempfile, so no await is needed to read the upload.
def upload_avatar(request: Request, file: UploadFile = File(...)):
    """Upload/replace own avatar (max 2 MB, png/jpg/webp/gif). Stored as a file
    on the master-base panel_users row; served via the /api/file proxy."""
    ctx = get_current_user(request)
    from . import public_demo   # T2386: the shared demo account keeps its face
    public_demo.refuse_for_demo_account(ctx, "change its picture")
    login = ctx["session"].get("login", "")
    tenant_id = ctx["tenant_id"]
    data, ct, ext = read_avatar_upload(file, ctx)
    import requests as _requests
    from .router_baserow import _br_internal_url, BASEROW_TOKEN
    stem = _SAFE_LOGIN.sub("_", login.lower())[:48] or "user"
    try:
        up = _requests.post(
            f"{_br_internal_url()}/api/user-files/upload-file/",
            headers=br_host_headers(Authorization=f"Token {BASEROW_TOKEN}"),   # T1347
            files={"file": (f"avatar_{stem}{ext}", data, ct)},
            timeout=60,
        )
    except Exception as e:
        raise upstream_error(e, "The picture could not be uploaded", "router_auth.avatar")
    if not up.ok:
        raise HTTPException(502, f"Baserow upload error {up.status_code}")
    _set_avatar_file(login, [{"name": up.json().get("name")}], tenant_id)
    return {"avatarUrl": _avatar_url_for(login, tenant_id)}


@router.delete("/avatar")
def delete_avatar(request: Request):
    """Remove own avatar (clears the file field on the tenant identity row)."""
    ctx = get_current_user(request)
    from . import public_demo   # T2457 (R2-27): same refusal as upload_avatar -- one shared face
    public_demo.refuse_for_demo_account(ctx, "change its picture")
    _set_avatar_file(ctx["session"].get("login", ""), [], ctx["tenant_id"])
    return {"ok": True}


@router.get("/users-map")
def get_users_map(request: Request):
    """Return person -> {name, avatarUrl} map for ALL active panel users in this tenant.
    T2617: the key is the login for the owner, a designer and the caller's own row; everybody else
    gets a neutral key (person_keys), the same one the history and the comments carry.
    avatarUrl is null when no avatar file exists (widget falls back to coloured initials).
    Used by HistoryWidget to resolve audit actor logins to display names + photos.
    Response: {map: {"jan": {name: "Jan Kowalski", avatarUrl: "..."}, ...}}
    """
    ctx = get_current_user(request)
    tenant_id = ctx["tenant_id"]
    result: dict = {}
    from .person_keys import People
    people = People(ctx)

    # T54-S3: read from the tenant's OWN users table (or the shared 850 fallback).
    # login == email; avatar from the file field.
    try:
        from .pg import pg_connect
        from .tenant_manager import tenant_users_table
        tid, fmap = tenant_users_table(tenant_id)
        if tid and fmap and fmap.get("email") and fmap.get("name"):
            e_col, n_col = fmap["email"], fmap["name"]
            av_col = fmap.get("avatar")
            sel = f"{e_col}, {n_col}" + (f", {av_col}" if av_col else "")
            where = "NOT trashed"
            args: list = []
            if fmap.get("active"):
                where += f" AND {fmap['active']}=true"
            if "tenant" in fmap:                   # shared 850 -> scope to this tenant
                where += f" AND {fmap['tenant']}=%s"
                args.append(tenant_id)
            conn = pg_connect(connect_timeout=5)
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        f"SELECT {sel} FROM database_table_{tid} WHERE {where}", args)
                    for r in cur.fetchall():
                        email = r[0]; name = r[1]
                        files = r[2] if av_col else None
                        if not email:
                            continue
                        result[people.ref(email)] = {"name": people.label(name or email),
                                         "avatarUrl": _avatar_url_from_files(files, tenant_id)}
            finally:
                conn.close()
    except Exception:
        pass

    return JSONResponse({"map": result})


# —— Alias dla backward-compat (używany przez router_pageconfig) ——
require_auth = get_current_user
