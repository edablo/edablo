# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/twofa_policy.py -- T2365 (audit F-07): a company may REQUIRE two-factor
# sign-in for chosen people. Off by default; an empty rule changes nothing.
#
# The rule names who must use it: `owner` (the role), `designer` and `developer`
# (capabilities). Stored in panel.twofa_policy, one row per tenant -- not in
# settings.json, which the interface publish copies from draft to live: a sign-in
# rule must not travel with page design.
#
# Enforcement lives in ONE place, deps.get_current_user, on the COOKIE path only:
# personal API tokens return earlier and the platform machine token never calls
# it, so automations and connectors are not affected. A person the rule names and
# who has no authenticator gets 403 everywhere except /api/auth/me and the 2FA
# setup endpoints (ALLOWED), and the frontend shows the setup screen.
#
# Both serving processes read the same table and cache it for a few seconds, so a
# change reaches the other one within POLICY_TTL.
#
# T2374: EDABLO_TWOFA_RULE=off in .env of a SELF-HOSTED installation suspends the rule
# for every company on it, for whoever runs the server and has to let people in without
# the setup screen. The stored rule stays and works again when the line is removed. It
# does not switch off anybody's own 2FA: for a lost phone there is `edablo reset-2fa`.
# On our servers the variable is ignored.

from __future__ import annotations

from contextlib import closing
import os
import time

import psycopg2.errors
from fastapi import HTTPException

from .pg import pg_connect
from .observability.swallow import swallowed
from . import twofa

KINDS = ("owner", "designer", "developer")
ERROR_CODE = "2fa_setup_required"
ALLOWED = frozenset({
    "/api/auth/me",
    "/api/auth/2fa/status",
    "/api/auth/2fa/setup",
    "/api/auth/2fa/enable",
    "/api/auth/2fa/disable",
})
POLICY_TTL = 15
ENROLLED_TTL = 60

_POLICY: dict = {}     # tenant -> (expires, frozenset of kinds)
_ENROLLED: dict = {}   # (tenant, login) -> expires; only "yes" is ever cached


def _tkey(tenant_id) -> str:
    return (tenant_id or "").strip().lower()


def _clean(roles) -> list:
    wanted = {str(r).strip().lower() for r in (roles or [])}
    return [k for k in KINDS if k in wanted]


def suspended() -> bool:
    """The server's emergency switch (self-hosted only), see the header."""
    from .control_plane import _self_hosted
    return ((os.environ.get("EDABLO_TWOFA_RULE") or "on").strip().lower() in ("off", "0", "false", "no")
            and _self_hosted())


def required_kinds(tenant_id) -> frozenset:
    """The rule in force now: the stored one, or nothing while it is suspended."""
    return frozenset() if suspended() else stored_kinds(tenant_id)


def stored_kinds(tenant_id) -> frozenset:
    """The tenant's rule; empty = off. A failed read keeps the last known rule;
    with none known it is a 503 (T2437) -- never a silent "off"."""
    key = _tkey(tenant_id)
    now = time.time()
    hit = _POLICY.get(key)
    if hit and hit[0] > now:
        return hit[1]
    try:
        with closing(pg_connect(connect_timeout=5)) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT roles FROM panel.twofa_policy WHERE tenant_id = %s", (key,))
                row = cur.fetchone()
        kinds = frozenset(_clean(row[0].split(",") if row else []))
    except psycopg2.errors.UndefinedTable:
        kinds = frozenset()               # deny-ok: no table = the rule was never switched on anywhere
    except Exception as exc:
        # T2437 (audit part 29): the last known rule is kept on a blip, but with
        # NO known rule (cold cache, fresh process) "off" is a guess that opens
        # the door for the whole company -- answer 503 instead. Same rule as
        # session_liveness: unknown is not ok.
        if hit:
            return swallowed("twofa_policy.stored_kinds", hit[1], tenant_id=key)
        swallowed("twofa_policy.stored_kinds", None, tenant_id=key)
        raise HTTPException(503, "Could not check the two-factor sign-in rule, try again") from exc
    _POLICY[key] = (now + POLICY_TTL, kinds)
    return kinds


def set_required_kinds(tenant_id, roles, login: str) -> list:
    """Persist the rule (empty list = off). Returns the stored kinds."""
    kinds = _clean(roles)
    key = _tkey(tenant_id)
    with closing(pg_connect(connect_timeout=5)) as conn:
        with conn.cursor() as cur:
            cur.execute("CREATE SCHEMA IF NOT EXISTS panel")
            cur.execute(
                "CREATE TABLE IF NOT EXISTS panel.twofa_policy ("
                "  tenant_id  text PRIMARY KEY,"
                "  roles      text NOT NULL DEFAULT '',"
                "  updated_by text,"
                "  updated_on timestamptz NOT NULL DEFAULT now())")
            cur.execute(
                "INSERT INTO panel.twofa_policy (tenant_id, roles, updated_by) VALUES (%s, %s, %s) "
                "ON CONFLICT (tenant_id) DO UPDATE SET roles = EXCLUDED.roles, "
                "updated_by = EXCLUDED.updated_by, updated_on = now()",
                (key, ",".join(kinds), login))
        conn.commit()
    _POLICY.pop(key, None)
    return kinds


def applies_to(kinds, roles, designer: bool, developer: bool) -> bool:
    """Does the rule name a person with these REAL roles / capabilities?"""
    return bool(("owner" in kinds and "owner" in (roles or ()))
                or ("designer" in kinds and (designer or developer))
                or ("developer" in kinds and developer))


def forget_enrolled(tenant_id=None):
    """Drop the cached "has 2FA" answers (after a disable / reset / deletion)."""
    for k in [k for k in _ENROLLED if tenant_id is None or k[0] == _tkey(tenant_id)]:
        _ENROLLED.pop(k, None)


def enrolled(tenant_id, login: str) -> bool:
    """True when this person passes the rule: a confirmed authenticator. A
    session whose user row is gone is a 401; an unreadable users table or 2FA
    store is a 503, never a quiet pass (T2437)."""
    key = (_tkey(tenant_id), (login or "").strip().lower())
    now = time.time()
    if _ENROLLED.get(key, 0) > now:
        return True
    from .tenant_manager import get_user_record
    rec = get_user_record(login, tenant_id)
    if not rec or rec.get("row_id") is None:
        # T2437 (audit part 29): get_user_record answers None both for "no such
        # row" and for a failed read, and this used to pass both. Ask the one
        # place that tells them apart (session_liveness, T2441): gone -> 401,
        # anything else means the row exists but could not be read -> 503.
        from . import session_liveness
        ans = session_liveness.status(key[1], key[0])
        if ans in ("gone", "inactive"):
            raise HTTPException(401, "Unauthorized")
        raise HTTPException(503, "Could not check two-factor sign-in, try again")
    try:
        with closing(pg_connect(connect_timeout=5)) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT enabled FROM panel.user_totp "
                            "WHERE tenant_id = %s AND user_row_id = %s",
                            (key[0], int(rec["row_id"])))
                row = cur.fetchone()
    except psycopg2.errors.UndefinedTable:
        row = None   # deny-ok: no table = nobody enrolled, so setup is asked for
    except Exception as exc:
        swallowed("twofa_policy.enrolled", 0, tenant_id=key[0])
        raise HTTPException(503, "Could not check two-factor sign-in, try again") from exc
    ok = bool(row and row[0])
    if ok:
        _ENROLLED[key] = now + ENROLLED_TTL
    return ok


def setup_required(current) -> bool:
    """True when the rule names the caller and they have no authenticator yet."""
    tenant_id = current.get("tenant_id")
    kinds = required_kinds(tenant_id)
    if not kinds:
        return False
    from .permissions import capabilities, effective_roles
    caps = capabilities(current)
    if not applies_to(kinds, effective_roles(current), caps["designer"], caps["developer"]):
        return False
    return not enrolled(tenant_id, (current.get("session") or {}).get("login", ""))


def enforce(path: str, current) -> None:
    if path in ALLOWED or not setup_required(current):
        return
    raise HTTPException(403, {"code": ERROR_CODE,
                              "message": "Set up two-factor sign-in to continue"})


twofa.on_change(forget_enrolled)
