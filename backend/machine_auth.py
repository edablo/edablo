# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/machine_auth.py -- T76 (track B): platform Admin API bearer token.
#
# A single machine credential that lets the EDABLO owner's OWN automation
# (n8n, billing hooks, monitoring) drive the Customers control-plane surface
# WITHOUT a browser session:
#   GET  /api/customers                 -- roster (registry/lifecycle fields only)
#   POST /api/customers                 -- provision a new customer tenant
#   POST /api/customers/active          -- suspend / re-activate
#   POST /api/customers/max-databases   -- base allowance
#   POST /api/customers/send-reset      -- mail-only owner recovery
#
# Post-T83 shape (IMPORTANT -- this deliberately diverges from the original
# T76-S3 sketch, which predates the operator cut):
#   * There is NO operator principal anymore (T83-S5 removed it) and
#     POST /api/provision/tenant was DELETED, not re-gated (it forwarded the
#     owner password = a login-as-customer hole). The machine token therefore
#     authenticates as a synthetic OWNER OF THE MANAGEMENT TENANT and can do
#     exactly what the human EDABLO owner can do in the Customers tab --
#     nothing more. All T83 privacy properties survive verbatim: provisioning
#     is invite-link based (no password crosses the API), send-reset resolves
#     recipients server-side and never returns the token, and there is no
#     cross-tenant user-management or business-data path at all.
#   * The allowlist is STRUCTURAL, not string-matched: only router_customers
#     endpoints depend on get_customers_principal, so the token cannot be
#     presented anywhere else -- every other route still sees only sessions.
#
# Credential: `ADMIN_API_TOKEN_HASH` in .env (bcrypt hash; the plaintext token
# is generated once by backend/scripts/edablo-admin-api-token and never stored
# server-side). Missing/empty hash = the feature is dormant and every Bearer
# attempt is a hard 401 -- a presented Bearer NEVER falls back to session auth,
# so a wrong/disabled token cannot be quietly "rescued" by an ambient cookie.
# Remember the .env-per-tree rule: the hash must live in all three .env files
# (edit / serving DEV / LIVE) -- `edablo-info` ENV PARITY flags the drift.
import os

import bcrypt
from fastapi import HTTPException, Request

from .admin_audit import remember_caller   # T2443
from .attempt_guard import client_ip
from .limits import RateLimiter   # T2443
from .deps import get_current_user
from .tenant_manager import management_tenant_id

_ENV_KEY = "ADMIN_API_TOKEN_HASH"

# Anti-brute-force: bcrypt is already slow (~100 ms/attempt), this throttle just
# caps sustained guessing per source IP. In-process (mirrors the login-challenge
# pattern): 10 failures within 10 minutes -> 429 until the window drains.
_FAIL_LIMIT = 10
_FAIL_WINDOW_S = 600.0
_fails = RateLimiter("wrong tokens", _FAIL_LIMIT, _FAIL_WINDOW_S)   # T2443: limits.py; counts failures only


def _throttled(ip: str) -> bool:
    return _fails.count(ip) >= _FAIL_LIMIT


def _note_failure(ip: str) -> None:
    _fails.add(ip)


def machine_principal_or_none(request: Request) -> dict | None:
    """Resolve `Authorization: Bearer <token>` into the synthetic management-
    tenant owner principal, or return None when NO bearer header is present
    (caller falls back to session auth). A PRESENT bearer either authenticates
    or raises -- it never silently degrades to the session path."""
    header = (request.headers.get("authorization") or "").strip()
    if not header.lower().startswith("bearer "):
        return None
    token = header[7:].strip()
    # T2356: the caller, not the proxy. Keyed on the socket peer, every caller behind
    # Caddy shared one counter: ten bad tokens from anyone locked everybody out.
    ip = client_ip(request)
    if _throttled(ip):
        raise HTTPException(status_code=429,
                            detail="Too many failed attempts; try again later")
    stored = (os.environ.get(_ENV_KEY) or "").strip()
    if not stored or not token:
        _note_failure(ip)
        raise HTTPException(status_code=401, detail="Unauthorized")   # T2409: the same words as a wrong token; it must not reveal whether the Admin API is on
    try:
        ok = bcrypt.checkpw(token.encode("utf-8"), stored.encode("utf-8"))
    except Exception:
        ok = False
    if not ok:
        _note_failure(ip)
        print(f"[ADMIN-API] rejected bearer from {ip}: "
              f"{request.method} {request.url.path}", flush=True)
        raise HTTPException(status_code=401, detail="Unauthorized")
    tid = management_tenant_id()
    if not tid:
        raise HTTPException(status_code=503,
                            detail="Management tenant is not registered")
    print(f"[ADMIN-API] machine call from {ip}: "
          f"{request.method} {request.url.path}", flush=True)
    user = {
        "email":   f"admin-api@{tid}",
        "name":    "Admin API",
        "roles":   ["owner"],
        "role":    "owner",
        "active":  True,
        "machine": True,
    }
    return {
        "user":      user,
        "session":   {"machine": True, "tenant_id": tid},
        "role":      "owner",
        "tenant_id": tid,
    }


def get_customers_principal(request: Request) -> dict:
    """FastAPI dependency for the Customers control-plane surface ONLY: a valid
    Admin API bearer token OR a normal logged-in session (deps.get_current_user
    with its full host-authority / suspend checks). Using this dependency is
    what puts an endpoint on the machine-token allowlist -- do not spread it."""
    principal = machine_principal_or_none(request)
    if principal is not None:
        return remember_caller(request, principal)
    return get_current_user(request)
