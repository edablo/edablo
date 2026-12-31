# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/tenant_auth.py — multi-tenant aware authentication
# Extends auth.py without modifying it.
# Tenant comes from the HOST (T54-S2a): a user authenticates against the `users`
# table inside that tenant's own Baserow app (get_tenant_user, bcrypt). When no
# host tenant is supplied (legacy call) the lookup falls back to the shared master
# panel_users and the tenant is taken from the user record.

import time
import auth as _auth
# T83-S5 dropped operator_login and the platform_users (936) auth source, and pulled
# verify_password out of this import along with them -- but tenant_login() below still
# verifies every ordinary user's password with it, so login raised NameError -> HTTP 500
# for ALL tenants (caught by post-deploy smoke, 2026-07-12). get_platform_user stays gone;
# verify_password comes back. tenant_manager re-exports it from tenant_users at module
# level (same import router_provision uses).
from .tenant_manager import (
    get_panel_user, get_tenant_user, get_tenant, hash_password, verify_password)
from .observability.swallow import swallow
from .tenant_users import sign_in_reads, UserStoreUnavailable   # T2605


# T1564: what a sign-in without a usable stored hash is checked against (unknown
# address, or an invited account that has not chosen a password yet). Made by
# hash_password(), so its cost factor follows the real ones; made at import, so the
# first such request after a restart is not the one that takes twice as long.
_DUMMY_HASH = hash_password("edablo-timing-equaliser")


def tenant_login(username: str, password: str, remember: bool = False,
                 tenant_id: str | None = None):
    """
    Returns (token, tenant_id, must_reset, error) where error is one of:
      None        — success (token set) or must_reset (token=None, must_reset=True)
      "invalid"   — user not found or wrong password
      "deactivated" — correct password but account is deactivated
      "unavailable" — the 2FA store (T2437; tenant_id set) or the user store
                      (T2605; tenant_id empty) could not be read: the caller
                      answers 503, never a session, and counts no attempt
    tenant_id (T54-S2a) is the HOST-resolved tenant and is authoritative: the user
    is looked up inside that tenant's own users table (get_tenant_user, bcrypt).
    When None (legacy call) the lookup falls back to the shared master panel_users
    and the tenant is taken from the user record.
    """
    uname = (username or "").strip().lower()
    thost = (tenant_id or "").strip().lower()

    if thost:
        try:
            with sign_in_reads():
                pu = get_tenant_user(uname, thost)
        except UserStoreUnavailable:
            return None, "", False, "unavailable"
        resolved_tenant = thost
    else:
        pu = get_panel_user(uname)
        resolved_tenant = (pu or {}).get("tenant_id", "")

    # T1564: exactly one bcrypt round whether or not the account exists. bcrypt
    # answers an empty or foreign hash at once, so those go to the dummy too.
    stored = str((pu or {}).get("password_hash") or "")
    if not stored.startswith("$2"):
        verify_password(password, _DUMMY_HASH)
    if not (stored and verify_password(password, stored)):
        return None, "", False, "invalid"
    if not pu.get("active"):
        return None, "", False, "deactivated"

    if not resolved_tenant or not get_tenant(resolved_tenant):
        return None, "", False, "invalid"

    if pu.get("must_reset"):
        return None, resolved_tenant, True, None

    # T33: TOTP gate — the password checked out, but the account requires a
    # second factor. No session is minted here; router_auth turns this into a
    # short-lived challenge and the session is minted by /login/2fa instead.
    # Fail-closed: a storage error while asking "is 2FA on?" refuses the login
    # (the user retries) rather than silently skipping the second factor.
    if pu.get("id") is not None:
        from .twofa import totp_enabled, TwofaUnavailable
        try:
            if totp_enabled(resolved_tenant, pu["id"]):
                return None, resolved_tenant, False, "totp_required"
        except TwofaUnavailable:
            # T2437 p1: fail-CLOSED (no session) but say what happened: the caller
            # answers 503 "try again", not "invalid credentials", and does not
            # count it as a failed attempt -- a database blip must neither let a
            # password through nor lock the account.
            return None, resolved_tenant, False, "unavailable"
        except Exception:
            # T1300: anything else unexpected is still fail-closed.
            swallow("tenant_auth.tenant_login.totp", tenant=resolved_tenant)
            return None, resolved_tenant, False, "unavailable"

    token = mint_session(uname, pu, resolved_tenant, remember=remember)
    return token, resolved_tenant, False, None


from .observability.swallow import swallowed  # noqa: E402
from .tenant_users import _FLOOR_ROLE  # noqa: E402 -- T2399: no tenant-specific role name


def revoke_other_sessions(login: str, tenant_id: str, cookies=None) -> int:
    """T1787 (audyt P-03): konczy sesje tej tozsamosci POZA biezaca. Zwraca liczbe.

    Mieszka TU, a nie w routerze, z dwoch powodow. Merytorycznie: to jest operacja
    na sesjach, a sesje sa tutaj. Praktycznie: router_provision stal dokladnie na
    swojej zapadce rozmiaru, a przycinanie komentarzy, zeby sie zmiescic, byloby
    obchodzeniem zapadki zamiast uszanowaniem jej.

    ⚠ TOKEN BIERZEMY Z CIASTECZEK, NIE Z `current`. Slownik z `get_current_user`
    niesie {user, session, role, tenant_id} i NIE MA w nim tokenu -- siegniecie po
    `session["_token"]` daloby ciche None, czyli uniewaznienie WLASNEJ sesji razem
    z reszta, bez sladu bledu. `cookies=None` (reset przez wlasciciela) jest wiec
    czyms innym niz „nie udalo sie odczytac": tam nie ma czego oszczedzac, bo to nie
    jest jego sesja, i wszystkie sesje celu maja paść.

    Nigdy nie rzuca: zmiana hasla ma sie UDAC nawet wtedy, gdy sprzatanie sesji
    zawiedzie -- odwrotna kolejnosc zostawialaby uzytkownika ze starym haslem i
    komunikatem o bledzie, czyli w gorszym miejscu niz przed reakcja.
    """
    try:
        token = None
        if cookies:
            joined = "; ".join(f"{k}={v}" for k, v in cookies.items())
            token = _auth.session_token(joined)
        return _auth.revoke_sessions(login, tenant_id, except_token=token)
    except Exception as exc:                      # noqa: BLE001
        swallowed("revoke_other_sessions", 0, error=str(exc),
                  login=login, tenant=tenant_id)
        return 0


def mint_session(uname: str, pu: dict, tenant_id: str, remember: bool = False) -> str:
    """Create and persist a session for an already-verified user. Shared by
    tenant_login (password-only accounts) and router_twofa.login_2fa (accounts
    that just passed their second factor) — the cookie payload is identical."""
    ttl = _auth.SESSION_TTL_REMEMBER if remember else _auth.SESSION_TTL_DEFAULT
    token = _auth.generate_token()
    with _auth._MEM_LOCK:                        # T2441: no dict writes outside the lock
        _auth.SESSIONS[_auth.store_key(token)] = {   # T1787 P-16: key shape per phase
            "login":     (uname or "").strip().lower(),
            "created":   time.time(),
            "ttl":       ttl,
            "view_as":   None,
            "tenant_id": tenant_id,
            "_pu": {
                "name": pu.get("name", uname),
                "role": pu.get("role", _FLOOR_ROLE),
                "roles": pu.get("roles") or [pu.get("role", _FLOOR_ROLE)],
                "designer": bool(pu.get("designer")),
                "developer": bool(pu.get("developer")),
            },
        }
        _auth._save()
    # T1787: przyciecie po KAZDYM zalozeniu sesji, tak samo jak w auth.login().
    # Tu, a nie w `_save`, bo `_save` wola takze `logout` i `set_view_as` -- wieszanie
    # przycinania na zapisie znaczyloby kasowanie sesji przy zmianie widoku roli.
    from . import public_demo
    _auth.prune_login_sessions((uname or "").strip().lower(), tenant_id,
                               keep=public_demo.SESSIONS_KEPT if public_demo.is_demo_login(tenant_id, uname) else None)
    return token


# T83-S5: `operator_login` (T54-S4) is GONE. It minted a session with `_op=True`
# + role=owner that was authoritative over the request host, i.e. a cross-tenant
# god-mode login into any customer's workspace ("enter as dev"). Tenant management
# now lives in the Customers tab of the EDABLO tenant (provisioning, lifecycle,
# mail-only password recovery), none of which reads customer business data;
# emergency access to that data is SSH/psql, outside the app. There is deliberately
# NO replacement entry point -- `tenant_login` is the only way to mint a session.


def resolve_user_from_session(session: dict | None) -> dict | None:
    """
    Given a session dict (from auth.get_session), returns a user dict.
    Compatible with get_current_user in deps.py.
    Returns dict with: name, role, password, tenant_id
    """
    if not session:
        return None
    login = session.get("login", "")
    tenant_id = session.get("tenant_id")   # no northwind default; deps rejects tenant-less sessions

    # Tenant user (panel_users): snapshot cached in session under "_pu".
    pu = session.get("_pu")
    if pu:
        _role = pu.get("role", _FLOOR_ROLE)
        return {
            "name":      pu.get("name", login),
            "role":      _role,
            "roles":     pu.get("roles") or [_role],   # old sessions lack roles -> derive
            "password":  "",
            "tenant_id": tenant_id,
            "designer":  bool(pu.get("designer")),      # T63 capability (old sessions -> False)
            "developer": bool(pu.get("developer")),     # T63 capability (old sessions -> False)
        }
    return None


def _patch_live_sessions(login: str, tenant_id: str, patch: dict) -> int:
    """Apply ``patch`` to the ``_pu`` snapshot of every live session of
    (login, tenant_id). Returns the number of sessions updated.

    T1865: reads the session FILE merged with this process's memory, the same way
    ``auth.revoke_sessions`` does. The file is shared by LIVE (:8082) and beta
    (:8083); a session minted by the other channel exists only on disk, and a walk
    over ``_auth.SESSIONS`` alone left exactly those sessions stale. Patched
    entries are written by ``_save(mutate=...)`` (see below); when the file cannot
    be written, ``_save`` still applies the change to this process's memory."""
    em = (login or "").strip().lower()
    if not em or not tenant_id:
        return 0
    # T2441: revoked keys are never patched (the merge leaves them out), all under
    # the session lock. T2457 (R2-23): the patch is applied INSIDE `_save`, on the
    # merged entry (newest revision per key) while the file lock is held, and bumps
    # its revision -- so neither this process's stale copy nor the other process's
    # next save can put the old role / capability back.
    def change(store):
        n = 0
        for sess in store.values():
            if not isinstance(sess, dict):
                continue
            if (sess.get("login") or "").strip().lower() != em or sess.get("tenant_id") != tenant_id:
                continue
            pu = sess.get("_pu")
            if isinstance(pu, dict):
                pu.update(patch)
                _auth._bump(sess)
                n += 1
        return n

    counted = []

    def run(store):
        n = change(store)
        counted.append(n)
        return n

    with _auth._MEM_LOCK:
        _auth._save(mutate=run)
    return counted[0] if counted else 0


def refresh_session_capabilities(login: str, tenant_id: str, designer: bool, developer: bool) -> int:
    """T63: live-update the cached capability snapshot (``_pu``) on every active
    session of (login, tenant_id). The capability flags are frozen into ``_pu`` at
    login (tenant_login), and ``/me`` reads them from there -- so without this a
    capability change (e.g. an owner granting THEMSELVES Designer/Developer) would
    only take effect after re-login. Patching the live session(s) makes the next
    ``/me`` poll (the frontend refreshUser() after a self-edit) return the new
    flags immediately, with no re-login. Returns the number of sessions updated."""
    return _patch_live_sessions(login, tenant_id,
                                {"designer": bool(designer), "developer": bool(developer)})


def refresh_session_roles(login: str, tenant_id: str, roles: list) -> int:
    """T1865: live-update the cached ROLE snapshot (``_pu.roles``/``_pu.role``)
    after an owner changes someone's roles. Roles are frozen into ``_pu`` at login
    exactly like capabilities, but only capabilities were refreshed -- measured
    2026-10-13 on LIVE: a user with roles role1..role8 in the users table browsed
    with a session holding ``['role1']``, so every role-gated sidebar section
    (Biuro, Zadania, Serwisy...) stayed hidden until she logged out and back in.
    ``role`` is the same backward-compat single role a fresh login stores
    (tenant_users._primary_role: 'owner' when held). T2435: it used to be
    ``roles[-1]``, so an owner given an extra slot (["owner", "role2"]) carried
    role "role2" in the session until re-login, and everything still reading the
    scalar (router_audit._preview_roles and friends) treated them as role2."""
    from .tenant_users import _primary_role
    roles = [r for r in (roles or []) if r]
    if not roles:
        return 0
    return _patch_live_sessions(login, tenant_id,
                                {"roles": list(roles), "role": _primary_role(roles)})
