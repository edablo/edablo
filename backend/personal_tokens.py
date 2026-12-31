# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/personal_tokens.py -- T1840: personal API tokens (PAT).
#
# WHY THIS EXISTS. Every business endpoint authenticates with the browser session
# cookie only (deps.get_current_user). An assistant connector (the "EDABLO" MCP
# for Claude.ai, T1841) has no browser, and it must act AS A PERSON: the maintainer's
# connector sees what the maintainer sees, the office connector sees what Ewa sees, and a
# write is attributed to that person (_br_as_user reads session.login). The two
# bearer mechanisms that already exist do not fit:
#   * machine_auth (T76) is ONE synthetic owner of the management tenant and is
#     structurally pinned to the Customers surface -- no business data at all;
#   * router_tokens (T97/T249/T1085) mints NATIVE Baserow tokens, which talk to
#     Baserow directly and therefore BYPASS the EDABLO role layer (hidden fields,
#     row rules, audit). Handing one to a non-owner would hand them every field.
#
# SHAPE. A PAT resolves into the SAME `current` dict a session produces
# ({user, session{login, tenant_id, _pu}, role, tenant_id}), so role resolution,
# field stripping, validate_write, _br_as_user attribution and log_change all run
# unchanged -- there is no second permission model to drift.
#
# RULES (each one a decision, not an accident):
#   * Token = "edpat_<id>_<secret>". Only the sha256 of the secret is stored
#     (panel.personal_tokens); the plaintext exists once, at mint time. sha256 and
#     not bcrypt because it is checked on EVERY request and the secret is 256 bits
#     of randomness, not a human password.
#   * A present "Bearer edpat_..." NEVER falls back to the cookie: it authenticates
#     or it fails (same contract as machine_auth). A bearer WITHOUT the prefix is
#     not ours and is ignored here, so machine_auth keeps owning its own header.
#   * ALLOWLIST of (method, path) -- data routes only. Designer, publish, users,
#     tokens, customers, AI, recovery: refused with 403 even for an owner's token.
#     A new data route has to be added here on purpose.
#   * Pinned to (tenant, login). The request host stays authoritative exactly as
#     for a session: a token of tenant A presented on tenant B's host is 401.
#   * The role is LIVE, not frozen at mint: the user row is re-read (30 s cache),
#     so a role change or a deactivation in the panel reaches the token within
#     30 s. Revocation is checked on every request (primary-key lookup).
#   * SCOPE (T2072): a token is `data` (the default, everything above) or
#     `designer`. A designer token is a SEPARATE token, never an upgrade of a
#     data token -- minted on purpose, listed and revoked on its own. It adds
#     _ALLOW_DESIGNER: the build routes of a Proposal (T2071), their conditional
#     inverses, the reads they need and /api/ai-builder/*. The data token keeps
#     answering 403 on every one of them. A designer token also needs the
#     schema-edit capability LIVE, on every request: demote the user and the
#     token stops building within the user-cache TTL, even before anyone
#     revokes it. Routes deliberately NOT on it: publish, users, roles, tokens,
#     recovery, automations -- same as for data.
#   * No View-As, no second factor: a PAT is minted by someone already
#     authenticated (owner, or the CLI on the server); it is a credential of its
#     own, revocable and optionally expiring.
import hashlib
import hmac
import re
import secrets
import threading
import time

from fastapi import HTTPException

from .pg import pg_connect
from .limits import RateLimiter   # T2443
from .observability.swallow import swallow   # T2679

PREFIX = "edpat_"
TABLE = "panel.personal_tokens"

# (method, path regex) -- the whole surface a PAT may touch. Anchored at both
# ends; an optional trailing slash is tolerated.
_ALLOW = (
    ("GET",    r"/api/baserow/tables"),
    ("GET",    r"/api/baserow/tables/\d+/fields"),
    ("GET",    r"/api/field-meta/\d+"),
    ("GET",    r"/api/baserow/tables/\d+/data"),
    ("GET",    r"/api/baserow/tables/\d+/data/\d+"),
    ("PATCH",  r"/api/baserow/tables/\d+/data/\d+"),
    ("POST",   r"/api/baserow/tables/\d+/rows"),
    ("DELETE", r"/api/baserow/tables/\d+/rows/\d+"),
    # T2315: the batch twins of the three row writes above. A BOM import from the
    # SolidWorks model wrote one row per call (~12 s each: 102 rows = 21 min) and
    # re-stamped every unchanged row the same way on each sync. Each batch route
    # runs the SAME per-row gates as its single twin (field visibility/editRoles,
    # validate_write, the row boundary, audit as the token's person), and the
    # route itself holds a token to the synchronous mode and <=200 rows per call
    # (batch_guard below): the job-status route (/api/jobs/*) is NOT on this
    # list, so an async 202 would hand a token a job it can never read.
    # bulk-duplicate stays off -- nothing asked for it.
    ("POST",   r"/api/baserow/tables/\d+/rows/bulk-create"),
    ("POST",   r"/api/baserow/tables/\d+/rows/bulk-patch"),
    ("POST",   r"/api/baserow/tables/\d+/rows/bulk-delete"),
    # T2728: up to 200 single PATCHes in one request, each row with its own gates and answer.
    ("POST",   r"/api/baserow/tables/\d+/rows/patch-each"),
    ("GET",    r"/api/baserow/tables/\d+/rows/options"),
    ("GET",    r"/api/baserow/tables/\d+/links/\d+/options"),
    ("POST",   r"/api/baserow/tables/\d+/links/\d+/\d+"),
    ("DELETE", r"/api/baserow/tables/\d+/links/\d+/\d+"),
    ("POST",   r"/api/upload-file"),
    ("GET",    r"/api/file"),
    # T2016: read-only geocoding proxy, so a connector writes a Location field
    # with coordinates from the tenant's own geocoder (same provider, cache and
    # pacing as the panel's LocationEditor) -- never coordinates a model guessed.
    # /api/geo/route stays out: it is a planning call, not a data route.
    ("GET",    r"/api/geo/search"),
    ("GET",    r"/api/geo/reverse"),
    # T2062: read-only record history, so a connector answers "who changed what"
    # with the same per-role redaction as the panel timeline (router_audit,
    # _redact_changes on the REAL role; a PAT session never carries view_as).
    # /api/audit/tables (the cross-table activity stream) stays out.
    ("GET",    r"/api/audit/record"),
    # T2380: the user manual (router_docs), so an outside assistant answers "how do I" from
    # the same text as the Help button. Product documentation, no data of any company.
    ("GET",    r"/api/docs/search"),
    ("GET",    r"/api/docs/page"),
    # T2585: record comments, row-gated like the panel: read them (T2452: also the Undo of a
    # created row), prepare one, send the one prepared. The plain POST takes free HTML and
    # tells nobody who is notified, so it stays out, like edit, resolve and delete.
    ("GET",    r"/api/comments"),
    ("POST",   r"/api/comments/preview"),
    ("POST",   r"/api/comments/send"),
)
SCOPES = ("data", "designer", "backup")
# T2436: a `backup` token belongs to the program that fetches the daily copy. It gets
# these four reads and NOTHING from the lists around it, and the routes are owner-only, so
# the token dies with the owner role. What they return is encrypted with the owner's key.
_ALLOW_BACKUP = (
    ("GET",    r"/api/copies/ready"),
    ("GET",    r"/api/copies/\d+/file"),
    ("GET",    r"/api/copies/\d+/attachments"),
    ("GET",    r"/api/copies/\d+/attachments/[^/]+"),
)
_PAGE = r"[A-Za-z0-9_\-]+"

# T2072: the ADDITIONAL surface of a `designer` token. Each line is either a
# route a Proposal op names (proposal.ALLOWED_OPS, build kinds), the inverse an
# executor runs to undo one (state/proposalApply.js, the connector), a read the
# executor needs for its before-state, or the AI-builder API itself. A route a
# test cannot trace to one of those four is not allowed to be here
# (scripts/test_pat_scope_matrix.py).
_ALLOW_DESIGNER = (
    # reads: schema, before-states, emptiness proofs for the inverses
    ("GET",    r"/api/raw/tables"),
    ("GET",    r"/api/raw/tables/\d+/schema"),
    ("GET",    r"/api/raw/tables/\d+/fields/\d+"),
    ("GET",    r"/api/raw/tables/\d+/fields/\d+/distinct-values"),
    ("GET",    r"/api/raw/tables/\d+/fields/\d+/usage"),   # T2101: emptiness proof for every field kind
    ("GET",    r"/api/page-config/" + _PAGE),
    ("GET",    r"/api/sidebar/config"),
    ("GET",    r"/api/record-layouts/\d+"),
    ("GET",    r"/api/record-forms/\d+"),
    # proposal ops (build kinds)
    ("POST",   r"/api/raw/tables"),
    ("POST",   r"/api/raw/tables/\d+/fields"),
    ("PATCH",  r"/api/raw/tables/\d+/fields/\d+"),
    ("POST",   r"/api/page-config/" + _PAGE),
    ("POST",   r"/api/sidebar/config/full"),
    ("PUT",    r"/api/record-layouts/\d+"),
    ("PUT",    r"/api/record-forms/\d+"),
    ("PUT",    r"/api/field-meta/\d+"),     # T2116 field_meta.save; pat_inverse_guard holds it to the proposal
    ("GET",    r"/api/table-access"),       # T2562: read by the undo; the routes are owner-only
    ("PUT",    r"/api/table-access/\d+"),   # T2562 table_access.save; pat_inverse_guard holds it to the proposal
    # inverses ONLY (conditional: seed-only table, empty field, orphan draft page)
    ("DELETE", r"/api/raw/tables/\d+"),
    ("DELETE", r"/api/raw/tables/\d+/fields/\d+"),
    ("DELETE", r"/api/sidebar/unlinked-pages/" + _PAGE),
    # T2227: HIGH-RISK op and undo routes of an OWNER's connector (both tenant
    # switches on, confirm_destructive + typed name, backup under the lock --
    # router_ai_builder). Each is held by pat_inverse_guard to the locked proposal
    # that names exactly that object; a bare call is 403. The DELETEs above and
    # the field PATCH serve the forward op the same way (type only under the lock).
    ("POST",   r"/api/raw/tables/\d+/fields/\d+/convert-relational-to-select"),
    ("POST",   r"/api/raw/tables/\d+/fields/\d+/restore"),
    ("POST",   r"/api/raw/tables/\d+/restore"),
    # the strict checks (T2069/T2071) and the proposal store (T2072)
    ("GET",    r"/api/builder/kinds"),
    ("POST",   r"/api/builder/validate"),
    ("POST",   r"/api/builder/proposal/validate"),
    ("GET",    r"/api/ai-builder/proposals"),
    ("POST",   r"/api/ai-builder/proposals"),
    ("GET",    r"/api/ai-builder/proposals/last-applied"),
    ("GET",    r"/api/ai-builder/proposals/prp_[0-9a-f]{12}"),
    ("GET",    r"/api/ai-builder/proposals/prp_[0-9a-f]{12}/dependents"),   # T2102
    ("POST",   r"/api/ai-builder/proposals/prp_[0-9a-f]{12}/resolve"),      # T2519: names of a package -> verified ids, own proposal, while applying
    ("GET",    r"/api/ai-builder/proposals/prp_[0-9a-f]{12}/overlaps"),     # T2247: read, later proposals with the same changes
    ("GET",    r"/api/ai-builder/proposals/prp_[0-9a-f]{12}/impact"),       # T2113: read, what a high-risk op would do
    ("GET",    r"/api/ai-builder/proposals/prp_[0-9a-f]{12}/backup"),       # T2113: read, data the token's user already reads
    ("GET",    r"/api/ai-builder/proposals/prp_[0-9a-f]{12}/undo-plan"),    # T2450: read, row ids + counts an Undo writes back / keeps
    ("POST",   r"/api/ai-builder/proposals/prp_[0-9a-f]{12}/status"),
    ("GET",    r"/api/ai-builder/pages"),
    ("GET",    r"/api/ai-builder/config"),
    ("GET",    r"/api/ai-builder/access"),   # T2562: read, who sees what and why (the route is owner-only)
    ("GET",    r"/api/ai-builder/docs"),
    ("GET",    r"/api/ai-builder/docs/resource"),
)
_ALLOW_RE = tuple((m, re.compile(p + r"/?\Z")) for m, p in _ALLOW)
_ALLOW_BACKUP_RE = tuple((m, re.compile(p + r"\Z")) for m, p in _ALLOW_BACKUP)
_ALLOW_DESIGNER_RE = tuple((m, re.compile(p + r"/?\Z")) for m, p in _ALLOW_DESIGNER)


def path_allowed(method: str, path: str, scope: str = "data") -> bool:
    """May a token of `scope` call (method, path)? Unknown scope -> data only."""
    m = (method or "").upper()
    p = path or ""
    if scope == "backup":
        return any(m == am and rx.match(p) for am, rx in _ALLOW_BACKUP_RE)
    if any(m == am and rx.match(p) for am, rx in _ALLOW_RE):
        return True
    if scope == "designer":
        return any(m == am and rx.match(p) for am, rx in _ALLOW_DESIGNER_RE)
    return False


def path_allowed_any(method: str, path: str) -> bool:
    """Reachable by SOME scope -- the cheap refusal before the token lookup."""
    return path_allowed(method, path, "designer") or path_allowed(method, path, "backup")


def _route_path(request):
    """The path the router matches; request.url.path ends at a decoded question mark."""
    scope = getattr(request, "scope", None)
    return (scope.get("path") if isinstance(scope, dict) else None) or request.url.path


BATCH_MAX = 200   # = router_baserow_write._BR_BATCH_MAX (Baserow's batch cap)


def batch_guard(current, body, count: int) -> None:
    """T2315: what a token may NOT do on rows/bulk-* that a session may. Two
    limits, both shape, never permission (the permission gates are the ones the
    session path runs):
      * no {"mode": "async"} -- the 202 carries a job id and /api/jobs/* is not
        on _ALLOW, so the caller could never learn whether the write landed;
      * at most BATCH_MAX items -- one Baserow batch per call, a bounded unit.
    A cookie session (no 'pat' in the session) is untouched."""
    if not ((current or {}).get("session") or {}).get("pat"):
        return
    if (body or {}).get("mode") == "async":
        raise HTTPException(422, "API tokens use the synchronous mode: omit \"mode\" and "
                                 f"send at most {BATCH_MAX} rows per call.")
    if count > BATCH_MAX:
        raise HTTPException(422, f"API tokens may send at most {BATCH_MAX} rows per call "
                                 f"(got {count}); split the batch.")


# ── throttle (failed attempts per source IP) ───────────────────────────────────
# T2582: it refuses WRONG tokens only. It used to be asked before the token was
# checked, but an address is not a person: many people can share one (an office, a
# proxy, a connector), and the mistakes of one must not refuse the others. So a
# valid token is let through whatever its neighbours do. Guessing gains nothing from
# that: the secret is 256 random bits. (machine_auth keeps asking first: there a check is
# a bcrypt, ~100 ms of CPU, and only one credential exists.)
_FAIL_LIMIT = 10
_FAIL_WINDOW_S = 600.0
_fails = RateLimiter("wrong tokens", _FAIL_LIMIT, _FAIL_WINDOW_S)   # T2443: limits.py; counts failures only


def _throttled(ip: str) -> bool:
    from .attempt_guard import address_group
    return _fails.count(address_group(ip)) >= _FAIL_LIMIT


def _note_failure(ip: str) -> None:
    from .attempt_guard import address_group
    _fails.add(address_group(ip))


# ── storage ────────────────────────────────────────────────────────────────────
def _sha(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def split_token(token: str):
    """'edpat_<id>_<secret>' -> (id, secret) or None. The id is hex, so the first
    underscore after the prefix is the separator even though the secret
    (token_urlsafe) may itself contain underscores."""
    if not token or not token.startswith(PREFIX):
        return None
    rest = token[len(PREFIX):]
    tid, sep, secret = rest.partition("_")
    if not sep or not re.fullmatch(r"[0-9a-f]{12}", tid) or len(secret) < 32:
        return None
    return tid, secret


def ensure_table() -> None:
    """Idempotent DDL. Called on the write path (mint) only."""
    conn = pg_connect(connect_timeout=5)
    try:
        with conn, conn.cursor() as cur:
            cur.execute("CREATE SCHEMA IF NOT EXISTS panel")
            cur.execute(
                f"CREATE TABLE IF NOT EXISTS {TABLE} ("
                "  id            text PRIMARY KEY,"
                "  tenant_id     text NOT NULL,"
                "  login         text NOT NULL,"
                "  name          text NOT NULL,"
                "  secret_sha256 text NOT NULL,"
                "  created_by    text,"
                "  created_at    timestamptz NOT NULL DEFAULT now(),"
                "  expires_at    timestamptz,"
                "  last_used_at  timestamptz,"
                "  revoked_at    timestamptz)")
            # T2072: scope. Existing rows are data tokens -- the DEFAULT says so.
            cur.execute(f"ALTER TABLE {TABLE} ADD COLUMN IF NOT EXISTS "
                        "scope text NOT NULL DEFAULT 'data'")
            cur.execute(
                "CREATE INDEX IF NOT EXISTS personal_tokens_owner_idx "
                f"ON {TABLE} (tenant_id, login)")
    finally:
        conn.close()


_SCOPE_COL_OK = False


def _ensure_scope_column() -> None:
    """The scope column must exist BEFORE the first lookup that selects it -- a
    deploy of T2072 meets a table created by T1840, and a SELECT naming a column
    that is not there would answer 503 for every connector at once. Once per
    process; a failure is retried on the next request."""
    global _SCOPE_COL_OK
    if _SCOPE_COL_OK:
        return
    try:
        ensure_table()
        _SCOPE_COL_OK = True
    except Exception as exc:
        print(f"[PAT] scope column check failed: {exc}", flush=True)


def _lookup_row(token_id: str):
    """(tenant_id, login, secret_sha256, expires_epoch|None, revoked:bool, scope)
    or None. A missing table reads as "no such token" (nothing was ever minted)."""
    _ensure_scope_column()
    try:
        conn = pg_connect(connect_timeout=3)
    except Exception:
        raise HTTPException(503, "Token store unavailable")
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT tenant_id, login, secret_sha256, "
                "extract(epoch from expires_at)::bigint, revoked_at IS NOT NULL, scope "
                f"FROM {TABLE} WHERE id=%s", (token_id,))
            return cur.fetchone()
    except Exception as exc:
        if "does not exist" in str(exc):
            return None
        raise HTTPException(503, "Token store unavailable")
    finally:
        conn.close()


_last_used: dict[str, float] = {}
_last_used_lock = threading.Lock()   # T2404: threadpool threads write here
_LAST_USED_MAX = 5000


def _touch(token_id: str) -> None:
    """last_used_at, at most once a minute per token (not a write per request)."""
    now = time.time()
    with _last_used_lock:
        if now - _last_used.get(token_id, 0) < 60:
            return
        if len(_last_used) >= _LAST_USED_MAX:   # forget entries older than the window
            for k in [k for k, t in _last_used.items() if now - t >= 60]:
                del _last_used[k]
        _last_used[token_id] = now
    try:
        conn = pg_connect(connect_timeout=3)
        try:
            with conn, conn.cursor() as cur:
                cur.execute(f"UPDATE {TABLE} SET last_used_at=now() WHERE id=%s",
                            (token_id,))
        finally:
            conn.close()
    except Exception as exc:
        print(f"[PAT] last_used update failed {token_id}: {exc}", flush=True)


# ── identity ───────────────────────────────────────────────────────────────────
_USER_TTL_S = 30.0
# T2403: a ScopedTTLCache (lock, bounded, snapshot-aware) that invalidate_tenant_cache()
# empties -- a deactivated user's token stopped working only when its 30 s entry ran out.
from .scoped_cache import ScopedTTLCache   # noqa: E402
_user_cache = ScopedTTLCache("token owners", _USER_TTL_S)


def _user_snapshot(login: str, tenant_id: str):
    from .tenant_manager import get_tenant_user
    return _user_cache.get_or_load((tenant_id, login), lambda: get_tenant_user(login, tenant_id))


def _tenant_active(tenant_id: str) -> bool:
    from .tenant_manager import get_tenant
    return bool(get_tenant(tenant_id))


def _host_tenant(host: str):
    from .tenant_context import tenant_id_from_host
    return tenant_id_from_host(host or "")


def _client_ip(request) -> str:
    try:
        from .attempt_guard import client_ip
        return client_ip(request) or "?"
    except Exception:
        return (request.client.host if getattr(request, "client", None) else "") or "?"


def _principal(token_id: str, tenant_id: str, login: str, pu: dict,
               scope: str = "data") -> dict:
    from .tenant_auth import resolve_user_from_session
    from auth import get_effective_role
    from .tenant_users import _FLOOR_ROLE   # T2399
    role0 = pu.get("role", _FLOOR_ROLE)
    session = {
        "login":     login,
        "created":   time.time(),
        "ttl":       0,
        "view_as":   None,
        "tenant_id": tenant_id,
        "pat":       token_id,
        "pat_scope": scope,
        "_pu": {
            "name":      pu.get("name", login),
            "role":      role0,
            "roles":     pu.get("roles") or [role0],
            "designer":  bool(pu.get("designer")),
            "developer": bool(pu.get("developer")),
        },
    }
    user = resolve_user_from_session(session)
    return {
        "user":      user,
        "session":   session,
        "role":      get_effective_role(user, session),
        "tenant_id": tenant_id,
    }


def _prove(token: str, ip: str):
    """(token id, row) of a token whose secret matches, else None. Expiry and
    revocation are the caller's to check. A failure past the limit is not counted
    again, so the window drains."""
    parts = split_token(token)
    row = _lookup_row(parts[0]) if parts else None
    if row and hmac.compare_digest(row[2], _sha(parts[1])):
        return parts[0], row
    if not _throttled(ip):
        _note_failure(ip)
    return None


def live_token_company(request):
    """T2462: the company of the real, unexpired token the request carries, else None. For
    the body limit, which runs before any route: nothing is granted here, pat_principal_or_none still decides.
    A wrong one counts as a failed attempt (the route that would count it is not reached)."""
    header = (request.headers.get("authorization") or "").strip()
    token = header[7:].strip() if header[:7].lower() == "bearer " else ""
    proven = _prove(token, _client_ip(request)) if token.startswith(PREFIX) else None
    if not proven:
        return None
    row = proven[1]
    return row[0] if not row[4] and (row[3] is None or row[3] >= time.time()) else None


def pat_principal_or_none(request) -> dict | None:
    """Resolve `Authorization: Bearer edpat_...` into a session-shaped principal.
    None when no PAT is presented (caller continues with the cookie). A presented
    PAT authenticates or raises -- never a silent fallback to the cookie."""
    header = (request.headers.get("authorization") or "").strip()
    if header[:7].lower() != "bearer ":
        return None
    token = header[7:].strip()
    if not token.startswith(PREFIX):
        return None

    ip = _client_ip(request)
    blocked = _throttled(ip)   # before this attempt is counted: the 10th is still a 401
    proven = _prove(token, ip)
    if not proven:
        if blocked:
            raise HTTPException(429, "Too many failed attempts; try again later")
        print(f"[PAT] rejected token from {ip}: {request.method} {request.url.path[:200]!r}",
              flush=True)
        raise HTTPException(401, "Unauthorized")
    token_id, row = proven
    tenant_id, login, _h, expires, revoked, scope = row
    if revoked or (expires is not None and expires < time.time()):
        raise HTTPException(401, "Token revoked or expired")
    # T2147 (audit 2026-11-04, attachment E K-2): AFTER the token is proven, not
    # before. This check used to open the function, ahead of the throttle and the
    # lookup, so any string shaped like a token told a stranger which routes are
    # on the allowlist (403 here, 401 there) without ever failing an attempt.
    # Now an unproven token is 401 on every path and counts toward the throttle.
    if not path_allowed_any(request.method, _route_path(request)):
        raise HTTPException(403, "Personal API tokens are not accepted on this endpoint.")
    scope = scope if scope in SCOPES else "data"
    if not path_allowed(request.method, _route_path(request), scope):
        # Authenticated, but this token's SCOPE does not reach the route: a data
        # token on a build route. 403, not 401 -- the token is fine, the call is not.
        raise HTTPException(403, "This token's scope (%s) does not include this endpoint." % scope)

    from .tenant_context import request_host   # T2443
    host_tid = _host_tenant(request_host(request))
    if host_tid and host_tid != tenant_id:
        raise HTTPException(401, "Unauthorized")
    if not _tenant_active(tenant_id):
        raise HTTPException(401, "Unauthorized")

    pu = _user_snapshot(login, tenant_id)
    if not pu or not pu.get("active") or pu.get("must_reset"):
        raise HTTPException(401, "Account is not active")

    principal = _principal(token_id, tenant_id, login, pu, scope)
    if scope == "designer":
        from .tenant_settings import can_edit_schema
        if not can_edit_schema(principal):
            raise HTTPException(403, "A designer token needs the designer or owner role; "
                                     "this account no longer has it.")
    _touch(token_id)
    return principal


# ── management (CLI today; a panel screen can call the same functions) ─────────
def mint(tenant_id: str, login: str, name: str, created_by: str,
         expires_days: int | None = None, scope: str = "data", source: str = "cli") -> tuple[str, str]:
    """Returns (token_id, plaintext). The plaintext is never stored.
    scope='designer' (T2072) only for an account that holds the designer or
    owner role NOW -- checked again on every request (pat_principal_or_none)."""
    from . import audit
    tenant_id = (tenant_id or "").strip().lower()
    login = (login or "").strip().lower()
    name = (name or "").strip()
    if not tenant_id or not login or not name:
        raise ValueError("tenant, login and name are required")
    if not _tenant_active(tenant_id):
        raise ValueError(f"tenant {tenant_id!r} is not registered/active")
    from .tenant_manager import get_tenant_user
    pu = get_tenant_user(login, tenant_id)
    if not pu or not pu.get("active"):
        raise ValueError(f"user {login!r} is not an active user of {tenant_id!r}")
    if scope not in SCOPES:
        raise ValueError(f"scope must be one of {', '.join(SCOPES)}")
    if scope == "backup" and _principal("mint", tenant_id, login, pu, scope)["role"] != "owner":
        raise ValueError(f"user {login!r} is not an owner of {tenant_id!r}; a backup token would be refused anyway")
    if scope == "designer":
        from .tenant_settings import can_edit_schema
        if not can_edit_schema(_principal("mint", tenant_id, login, pu, scope)):
            raise ValueError(f"user {login!r} has neither the designer nor the owner role "
                             f"in {tenant_id!r}; a designer token would be refused anyway")
    ensure_table()
    token_id = secrets.token_hex(6)
    secret = secrets.token_urlsafe(32)
    conn = pg_connect(connect_timeout=5)
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                f"INSERT INTO {TABLE} (id, tenant_id, login, name, secret_sha256, "
                "created_by, expires_at, scope) VALUES (%s,%s,%s,%s,%s,%s, "
                "CASE WHEN %s::int IS NULL THEN NULL "
                "ELSE now() + make_interval(days => %s::int) END, %s)",
                (token_id, tenant_id, login, name, _sha(secret), created_by,
                 expires_days, expires_days, scope))
    finally:
        conn.close()
    audit.log_change("api_token.mint", None, None,
                     {"kind": "personal", "token_id": token_id, "login": login,
                      "name": name, "expires_days": expires_days, "scope": scope},
                     current={"session": {"login": created_by, "tenant_id": tenant_id},
                              "tenant_id": tenant_id},
                     source=source)
    return token_id, f"{PREFIX}{token_id}_{secret}"


def list_tokens(tenant_id: str, login: str | None = None) -> list[dict]:
    _ensure_scope_column()
    conn = pg_connect(connect_timeout=5)
    try:
        with conn.cursor() as cur:
            q = (f"SELECT id, login, name, created_by, created_at, expires_at, "
                 f"last_used_at, revoked_at, scope FROM {TABLE} WHERE tenant_id=%s")
            args = [tenant_id.strip().lower()]
            if login:
                q += " AND login=%s"
                args.append(login.strip().lower())
            cur.execute(q + " ORDER BY created_at DESC", args)
            cols = [d[0] for d in cur.description]
            return [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        conn.close()


def revoke(tenant_id: str, token_id: str, revoked_by: str, source: str = "cli") -> bool:
    """source: "cli" (edablo-pat) or "panel" (T2100) -- recorded in the audit row."""
    from . import audit
    tenant_id = (tenant_id or "").strip().lower()
    conn = pg_connect(connect_timeout=5)
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                f"UPDATE {TABLE} SET revoked_at=now() WHERE id=%s AND tenant_id=%s "
                "AND revoked_at IS NULL RETURNING login", (token_id, tenant_id))
            hit = cur.fetchone()
    finally:
        conn.close()
    if hit:
        audit.log_change("api_token.revoke", None, None,
                         {"kind": "personal", "token_id": token_id, "login": hit[0]},
                         current={"session": {"login": revoked_by, "tenant_id": tenant_id},
                                  "tenant_id": tenant_id},
                         source=source)
    return bool(hit)


def _live_ids(tenant_id: str, login: str) -> list:
    """Ids of the tokens of `login` that would still sign in (not revoked, not expired)."""
    now = time.time()
    return [r["id"] for r in list_tokens(tenant_id, login)
            if not r["revoked_at"] and (not r["expires_at"] or r["expires_at"].timestamp() >= now)]


def active_count(tenant_id: str, login: str) -> int:
    """For the screens that end sessions: how many tokens stay. 0 when not readable."""
    try:
        return len(_live_ids(tenant_id, login))
    except Exception:
        swallow("personal_tokens.active_count", tenant=tenant_id)
        return 0


def revoke_all(tenant_id: str, login: str, revoked_by: str) -> int:
    """The account behind `login` ends or changes its address: its tokens end with it."""
    return sum(revoke(tenant_id, tid, revoked_by, source="panel") for tid in _live_ids(tenant_id, login))
