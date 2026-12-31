# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2674 -- the signed-in person proves who they are before a sensitive action.

One check for every screen that asks for it: the caller's own password, and the code when
the account has two-factor sign-in. Used by "My copy" (router_copies) and by the actions
on owner accounts in Workspace > Users (router_provision).
"""
from fastapi import HTTPException

ASK = "Confirm with your own password, and the two-factor code if you use one."
OWN_ACCOUNT = ("This is your own account. Open Settings, tab Account: there you change your "
               "password and turn two-factor sign-in off.")


def _login(current):
    return ((current.get("session") or {}).get("login") or "").strip().lower()


def prove_identity(current, password, code):
    """The password again, and the second factor when the account has one."""
    from . import twofa
    from .attempt_guard import password_ok_guarded
    from .tenant_manager import get_tenant_user, verify_password
    tenant_id, login = current["tenant_id"], _login(current)
    user = get_tenant_user(login, tenant_id)
    if not user:
        raise HTTPException(400, "This account cannot confirm with a password")
    if not password:
        raise HTTPException(403, ASK)      # not an attempt: nothing was tried
    key = "%s:%s" % (tenant_id, login)
    if not password_ok_guarded(key, lambda: verify_password(password, user["password_hash"])):
        raise HTTPException(403, "The password is incorrect")
    if twofa.totp_enabled(tenant_id, user["id"]) and not password_ok_guarded(
            key + ":2fa", lambda: twofa.verify_code(tenant_id, user["id"], code)):
        raise HTTPException(403, "The two-factor code is incorrect")


def prove_for_owner(current, req, rec):
    """The write changes how the account `rec` signs in (e-mail, password). The account of an
    owner, a designer or a developer, one's own included: the caller proves who they are
    (T2713: a designer sees all data too). Anybody else: no question."""
    from .tenant_manager import has_owner_role
    if has_owner_role(rec) or rec.get("designer") or rec.get("developer"):
        prove_identity(current, req.own_password, req.own_code)


def prove_for_owner_account(current, req, rec):
    """A new link or a 2FA reset for the account `rec`. One's own account: the Account
    screen. Another owner, a designer, a developer: the caller proves who they are. Anybody else: one click."""
    if (rec.get("email") or "").strip().lower() == _login(current):
        raise HTTPException(409, OWN_ACCOUNT)
    prove_for_owner(current, req, rec)


def prove_for_owner_role(current, req, roles, old_roles=(), account=""):
    """The write gives somebody the role owner, or takes it from another person (`account`):
    the caller proves who they are. Without the second half, an owner's account could be
    changed without the question by removing the role first (T2719)."""
    taken = "owner" in old_roles and "owner" not in roles and (account or "").strip().lower() != _login(current)
    if taken or ("owner" in roles and "owner" not in old_roles):
        prove_identity(current, req.own_password, req.own_code)


def prove_for_capabilities(current, req, rec, designer, developer):
    """The write takes Designer or Developer from another person: the caller proves who they
    are. Without it, such an account could be changed without the question by switching the
    flag off first (T2713). Giving a flag, or keeping it, asks nothing."""
    taken = (rec.get("designer") and not designer) or (rec.get("developer") and not developer)
    if taken and (rec.get("email") or "").strip().lower() != _login(current):
        prove_identity(current, req.own_password, req.own_code)
