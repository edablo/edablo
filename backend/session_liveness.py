# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2441 (Gemini audit part 29; T2412 point 2): is the person behind a session
still allowed in?

A browser session carries a SNAPSHOT of the user (`session["_pu"]`, frozen at
login) and `deps.get_current_user` used to trust it for the whole TTL -- up to
30 days. So a user who was deleted, renamed (e-mail change), deactivated or
flagged for a forced password reset kept working until the cookie ran out,
unless some code path remembered to revoke the session. Personal API tokens
re-read the user row on every call (30 s cache); sessions now do the same.

Answers, per (tenant, login):
  "ok"          active, no forced reset
  "gone"        no such user in the tenant's users table (deleted / e-mail changed)
  "inactive"    the account is deactivated
  "must_reset"  an owner forced a password reset
  None          the lookup FAILED -- unknown, not "gone"

On a failed lookup the last known answer is reused for up to STALE_S; past that
the caller answers 503 (never 401: a database blip must not send every user to
the login page, and never "ok": an unreadable rule must not open the door --
T2443 b).

T2465 (follow-up of T2457 / R2-23): the SAME row read also carries what the
person may do -- role(s), designer, developer. `account()` returns
(answer, rights) and `deps.get_current_user` uses those rights instead of the
snapshot, so a demotion holds on every process within TTL_S even if an old
snapshot survives somewhere. One query, a few more columns; no second round trip.

The cache is process-local and dropped by `invalidate()`, which
`tenant_manager.invalidate_tenant_cache()` calls -- every write to a user row
(activate, deactivate, e-mail, must_reset, invite accepted) already calls that.
"""
from __future__ import annotations

import threading
import time

TTL_S = 30.0
STALE_S = 300.0

_CACHE: dict[tuple, tuple] = {}     # (tenant, login) -> (checked_at, answer[, rights])
_LOCK = threading.Lock()
_MAX_KEYS = 5000

# T2442 (release review of 0d94aa34b): single flight per (tenant, login). The probe
# opens a connection OUTSIDE the pool, so a page firing 20-30 API calls right after
# the 30 s cache ran out (or after invalidate(), which wipes every user) used to open
# one connection per thread. Now the first caller looks up, the rest wait for ITS
# answer. A FAILED lookup is remembered for _FAIL_TTL_S too, so the waiters do not
# each retry a 5 s connect one after another -- they all get "unknown" (None), or the
# last known answer inside STALE_S, exactly as before; never "ok".
_FAIL_TTL_S = 1.0
_FLIGHT: dict[tuple, threading.Lock] = {}
_FAILED: dict[tuple, float] = {}
_GEN = 0                             # bumped by invalidate(): an in-flight answer from before it is not cached


def invalidate(login: str | None = None, tenant_id: str | None = None) -> None:
    """Forget cached answers: one identity, or everything when called bare."""
    global _GEN
    with _LOCK:
        _GEN += 1
        _FAILED.clear()
        if login is None and tenant_id is None:
            _CACHE.clear()
            return
        _CACHE.pop(((tenant_id or "").strip().lower(), (login or "").strip().lower()), None)


def _read(login: str, tenant_id: str):
    """One indexed row read. Returns (answer, rights), or None on failure.
    rights = {"role", "roles", "designer", "developer"} for an "ok" account, else None."""
    from .tenant_users import tenant_users_table, _parse_roles, _primary_role
    from .pg import pg_connect
    tid, fmap = tenant_users_table(tenant_id)
    if not tid or not fmap or not fmap.get("email"):
        return None
    # T2465: a column the table does not have reads as "no such right" (NULL / false),
    # never as "whatever the session says".
    cols = [fmap.get("active") or "true", fmap.get("must_reset") or "false",
            fmap.get("role") or "NULL", fmap.get("designer") or "false",
            fmap.get("developer") or "false"]
    where = f"NOT trashed AND lower({fmap['email']}) = %s"
    args: list = [login]
    if "tenant" in fmap:                       # shared 850 -> scope to this tenant
        where += f" AND lower({fmap['tenant']}) = %s"
        args.append(tenant_id)
    conn = None
    try:
        conn = pg_connect(_apply_snapshot=False, connect_timeout=5)
        with conn.cursor() as cur:
            cur.execute(f"SELECT {', '.join(cols)} FROM database_table_{int(tid)} "
                        f"WHERE {where} LIMIT 1", args)
            row = cur.fetchone()
    except Exception as exc:                   # noqa: BLE001 -- any DB failure = unknown
        print(f"[session_liveness] lookup failed {tenant_id}/{login}: {exc}", flush=True)
        return None   # deny-ok: None = unknown, and every caller refuses on unknown
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception as exc:           # noqa: BLE001
                print(f"[session_liveness] close failed: {exc}", flush=True)
    if not row:
        return "gone", None
    active, must_reset, role, designer, developer = row
    if not active:
        return "inactive", None
    if must_reset:
        return "must_reset", None
    roles = _parse_roles(role)                 # same parsing as sign-in (tenant_users)
    return "ok", {"role": _primary_role(roles), "roles": roles,
                  "designer": bool(designer), "developer": bool(developer)}


def _pair(res):
    """(answer, rights) from what _read gave; a bare answer carries no rights."""
    if isinstance(res, tuple):
        return res[0], (res[1] if len(res) > 1 else None)
    return res, None


def _hit(entry):
    return entry[1], (entry[2] if len(entry) > 2 else None)


def status(login: str, tenant_id: str):
    """Answer for (login, tenant), cached TTL_S; None when it cannot be known."""
    return account(login, tenant_id)[0]


def account(login: str, tenant_id: str):
    """(answer, rights) for (login, tenant), cached TTL_S. answer is None when it
    cannot be known; rights is a dict only next to "ok" (a copy -- callers may keep it)."""
    ans, rights = _lookup(login, tenant_id)
    if ans == "ok" and isinstance(rights, dict):
        return ans, dict(rights, roles=list(rights.get("roles") or []))
    return ans, None


def _lookup(login: str, tenant_id: str):
    lk = (login or "").strip().lower()
    tk = (tenant_id or "").strip().lower()
    if not lk or not tk:
        return "gone", None
    key = (tk, lk)
    now = time.time()
    with _LOCK:
        hit = _CACHE.get(key)
    if hit and now - hit[0] < TTL_S:
        return _hit(hit)
    with _LOCK:
        flight = _FLIGHT.setdefault(key, threading.Lock())
    with flight:
        now = time.time()
        with _LOCK:
            hit = _CACHE.get(key)
            failed_at = _FAILED.get(key)
            gen = _GEN
        if hit and now - hit[0] < TTL_S:           # the caller before us just filled it
            return _hit(hit)
        if failed_at is not None and time.monotonic() - failed_at < _FAIL_TTL_S:
            return _hit(hit) if hit and now - hit[0] < STALE_S else (None, None)
        ans, rights = _pair(_read(lk, tk))
        with _LOCK:
            if len(_FLIGHT) > _MAX_KEYS:
                _FLIGHT.clear()
            if ans is None:
                _FAILED[key] = time.monotonic()
            elif gen == _GEN:                      # not wiped while we were reading
                if len(_CACHE) >= _MAX_KEYS:
                    _CACHE.clear()
                _CACHE[key] = (now, ans, rights)
        if ans is None:
            if hit and now - hit[0] < STALE_S:
                return _hit(hit)
            return None, None
        return ans, rights
