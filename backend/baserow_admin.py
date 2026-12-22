# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/baserow_admin.py
# Single source for the Baserow admin JWT (AUD-08 dedup). router_baserow had
# _admin_jwt() (cached, ~9 min TTL, internal URL + Host header) for schema/trash
# REST the static Token can't do; baserow_ws had its own independent token-auth
# login on every (re)connect. Both now route through get_admin_jwt():
#   get_admin_jwt()                -> cached token (reused while >60s of life left)
#   get_admin_jwt(force_refresh=1) -> always a fresh login (the WS loop uses this,
#                                     keeping its own ~9 min refresh/reconnect cycle)
# The token is host-agnostic, so the internal-URL login serves both the internal
# REST calls and the external wss connection.
import os
import re
import json
import time
import threading
import uuid
import logging
import contextvars
import urllib.error
from .public_errors import error_kind, log_answer, upstream_error   # T2513
from .baserow_client import br_host_headers   # T1347
from .formula_now import refresh_before   # T2517
import urllib.request
from fastapi import HTTPException

log = logging.getLogger(__name__)

# T2340: the Baserow admin account the panel logs in as. BASEROW_ADMIN_EMAIL in the
# environment; there is no default. An installation MUST set it (the first-run bootstrap refuses to start
# without it, and creates that account in the installation's own Baserow).
BASEROW_ADMIN_EMAIL = (os.environ.get("BASEROW_ADMIN_EMAIL") or "").strip()
BASEROW_ADMIN_PASS  = os.environ.get("BASEROW_ADMIN_PASS", "")

_ADMIN_JWT = {"token": None, "exp": 0.0}
_ADMIN_JWT_LOCK = threading.Lock()   # T2428 p7
_TTL  = 540   # token lives ~10 min; refresh after 9
_SKEW = 60    # reuse cached token only while >60s of life remains

# ── T683: transient-vs-real failure on the admin login ────────────────────
# Baserow's all-in-one image answers on its internal Caddy from the first
# second, but the gunicorn behind it needs tens of seconds to come up -- so for
# a while after `docker restart baserow` POST /api/user/token-auth/ returns 502
# ("dial tcp [::1]:8000: connect: connection refused" in `docker logs baserow`).
# That is a transport problem, not a credential one, yet it used to surface as
# "Baserow JWT auth failed" and reach GlitchTip as an error (issue 49, 13 events
# since 08.07). Callers that can afford to wait pass retry_transient=True and get
# these delays between attempts; a 401/403 still fails on the FIRST try, because
# hiding a real auth failure behind a backoff is exactly what we do not want.
_JWT_RETRY_DELAYS = (2, 5, 10)   # before retry 1/2/3 -> 4 attempts, ~17 s of waiting


class BaserowJwtUnavailable(HTTPException):
    """Baserow was reachable but not ready (5xx / refused connection), and still
    was after the retries. Transport, not credentials -- a caller in a restart-
    tolerant loop should log it as a warning, not an error."""


class BaserowJwtRejected(HTTPException):
    """Baserow answered and said no (401/403). A real auth failure: report it."""

# ── T136 S5: schema-undo session context ────────────────────────────────────
# A schema mutation handler calls set_undo_session(<X-Edablo-Session>) once at
# the top; from then on EVERY _br_j call in that request carries the panel
# tab's ClientSessionId plus ONE per-request ClientUndoRedoActionGroupId, so
# Baserow registers the whole mutation (main PATCH + any helper writes) as a
# single undoable step for that tab. Sync handlers run in a threadpool with a
# per-call COPY of the context, so the var is request-local by construction --
# no reset needed, leakage between requests is impossible.
_UNDO_CTX = contextvars.ContextVar("edablo_schema_undo_ctx", default=None)


def sanitize_session_id(session_id) -> str:
    """Baserow accepts only [A-Za-z0-9-] in ClientSessionId; strip the rest,
    cap at 64 chars. Empty result == no session."""
    return re.sub(r"[^A-Za-z0-9-]", "", session_id or "")[:64]


def set_undo_session(session_id):
    """Enter the schema-undo scope for the CURRENT request. No-op when the
    header is missing/invalid (returns None)."""
    sid = sanitize_session_id(session_id)
    if not sid:
        return None
    return _UNDO_CTX.set((sid, str(uuid.uuid4())))


def br_schema_undo_redo(direction: str, session_id: str, table_id: int) -> dict:
    """T136 S5: PATCH Baserow /api/user/{undo|redo}/ with the admin JWT and the
    given ClientSessionId, scoped to ONE table. S0 empirics (2026-07-10): the
    method is PATCH (POST -> 405) and {"root": true} does NOT match
    table-scoped actions -- the scopes payload must be {"table": <id>}."""
    assert direction in ("undo", "redo")
    from .router_baserow import _br_internal_url  # lazy: avoid import cycle
    jwt  = get_admin_jwt()
    url  = f"{_br_internal_url()}/api/user/{direction}/"
    data = json.dumps({"scopes": {"table": int(table_id)}}).encode()
    req  = urllib.request.Request(url, data=data, method="PATCH", headers=br_host_headers(
        Authorization=f"JWT {jwt}", ClientSessionId=session_id, **{"Content-Type": "application/json"}))
    try:
        resp = urllib.request.urlopen(req, timeout=60)
        raw  = resp.read()
        return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        log_answer(f"baserow_admin.{direction}", e.code, e.read().decode("utf-8", "replace"))
        raise HTTPException(502, f"Baserow {direction} failed (HTTP {e.code})")
    except Exception as e:
        raise upstream_error(e, f"Baserow {direction} failed", f"baserow_admin.{direction}")


def _jwt_login_once() -> str:
    """One POST to /api/user/token-auth/. Raises BaserowJwtRejected for a real
    auth refusal, BaserowJwtUnavailable while Baserow is still coming up (T683),
    and a plain HTTPException for anything else."""
    from .router_baserow import _br_internal_url  # lazy: avoid import cycle
    url  = f"{_br_internal_url()}/api/user/token-auth/"
    data = json.dumps({"email": BASEROW_ADMIN_EMAIL, "password": BASEROW_ADMIN_PASS}).encode()
    req  = urllib.request.Request(
        url, data=data, method="POST",
        headers=br_host_headers(**{"Content-Type": "application/json"}),
    )
    try:
        resp   = urllib.request.urlopen(req, timeout=15)
        result = json.loads(resp.read())
    except urllib.error.HTTPError as e:
        # HTTPError is a subclass of URLError/OSError -- it has to come first.
        if e.code in (401, 403):
            raise BaserowJwtRejected(502, f"Baserow JWT auth rejected ({e.code})")
        if e.code in (500, 502, 503, 504):
            raise BaserowJwtUnavailable(502, f"Baserow JWT auth unavailable (HTTP {e.code})")
        raise upstream_error(e, "Baserow JWT auth failed", "baserow_admin.jwt")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        # Connection refused / reset / DNS / socket timeout: gunicorn is not up yet.
        raise BaserowJwtUnavailable(502, f"Baserow JWT auth unavailable: {error_kind(e)}")
    except Exception as e:
        raise upstream_error(e, "Baserow JWT auth failed", "baserow_admin.jwt")
    token = result.get("token") or result.get("access_token")
    if not token:
        raise HTTPException(502, "Baserow JWT auth: no token in response")
    return token


def get_admin_jwt(force_refresh: bool = False, retry_transient: bool = False) -> str:
    """Cached Baserow admin JWT. Schema/trash ops and the WS loop need a real
    JWT (the static Token lacks those perms). Pass force_refresh=True to bypass
    the cache and always perform a fresh login. Pass retry_transient=True (T683)
    to ride out a Baserow restart: 5xx / refused connections are retried with the
    _JWT_RETRY_DELAYS backoff, a rejected credential still fails immediately.
    Request-path callers leave it False -- nobody should wait 17 s on a click."""
    seen = _ADMIN_JWT["token"]   # what this caller saw: a refresh that lands while it waits is reused
    if (not force_refresh and seen
            and time.time() < _ADMIN_JWT["exp"] - _SKEW):
        return seen
    # T2428 p7: ONE login per expiry. Threadpool threads that all find the token
    # expired queue here; the first logs in, the rest take its result.
    with _ADMIN_JWT_LOCK:
        cur_tok = _ADMIN_JWT["token"]
        if cur_tok and cur_tok != seen:
            return cur_tok                      # someone refreshed while we waited
        if (not force_refresh and cur_tok
                and time.time() < _ADMIN_JWT["exp"] - _SKEW):
            return cur_tok
        attempts = len(_JWT_RETRY_DELAYS) + 1 if retry_transient else 1
        token = None
        for attempt in range(1, attempts + 1):
            try:
                token = _jwt_login_once()
                break
            except BaserowJwtUnavailable as e:
                if attempt >= attempts:
                    raise BaserowJwtUnavailable(502, f"{e.detail} (after {attempt} attempt(s))")
                delay = _JWT_RETRY_DELAYS[attempt - 1]
                log.warning(
                    "[BaserowAdmin] JWT login attempt %d/%d failed (%s) - retrying in %ds",
                    attempt, attempts, e.detail, delay)
                time.sleep(delay)
        _ADMIN_JWT["token"] = token
        _ADMIN_JWT["exp"]   = time.time() + _TTL
        return token


# ── Admin-JWT REST helper (AUD-12: moved from router_baserow) ──────
# Shared by router_trash_api (trash list/restore), router_baserow
# (add_select_option) and router_provision. BASEROW_WORKSPACE_ID is the
# EDABLO control-plane / operator workspace. T53 reorg (2026-06-19): was 157
# (old shared workspace); control-plane app 271 now lives in its own ws 161,
# and each tenant gets its own workspace (provisioning, S2). This constant
# locates the control-plane database (find_database) for migrations/admin ops.
from . import control_plane as _cp   # noqa: E402 -- T2340: ids in one place
BASEROW_WORKSPACE_ID = _cp.workspace_id()   # ours: 161

_admin_jwt = get_admin_jwt  # alias so the moved _br_j body stays byte-identical


def _br_internal_url():
    from .router_baserow import _br_internal_url as _f  # lazy: avoid import cycle
    return _f()


# T34 S3: known Baserow error CODEs mapped to our stable i18n codes (front
# resolves via t('errors.<code>')). Baserow has hundreds of validation codes;
# we only special-case ones seen in practice. Anything unmapped falls through
# as "backend_generic" carrying the flattened message as a param, so the UI
# still shows today's exact text -- it just isn't translated for that edge case.
_BR_CODE_MAP = {
    "ERROR_FIELD_WITH_SAME_NAME_ALREADY_EXISTS": "field_name_taken",
    "ERROR_TABLE_DOES_NOT_EXIST": "table_not_found",
    "ERROR_FIELD_DOES_NOT_EXIST": "field_not_found",
}


def _humanize_br_error(raw: str) -> dict:
    """Flatten a Baserow 400 body into a {code, params} payload (T34 S3 -- server
    stays language-agnostic, front translates). Handles both shapes:
    {"error": CODE, "detail": "sentence"} and validation dicts
    {"error":"ERROR_REQUEST_BODY_VALIDATION","detail":{"name":[{"error":"...","code":"..."}]}}.
    Known Baserow CODEs map to our i18n codes; everything else passes through as
    "backend_generic" with the flattened original text in params.message (front
    falls back to that verbatim when the code has no translation -- zero
    behavior change for the un-mapped majority of Baserow's error surface)."""
    try:
        j = json.loads(raw)
    except (ValueError, TypeError):   # T1300: not JSON (or not a string) -- anything else is ours
        return {"code": "backend_generic", "params": {"message": raw[:400]}}
    if not isinstance(j, dict):
        return {"code": "backend_generic", "params": {"message": raw[:400]}}
    br_code = j.get("error")
    d = j.get("detail")
    message = None
    if isinstance(d, str) and d.strip():
        message = d.strip()[:400]
    elif isinstance(d, dict):
        parts = []
        for k, v in d.items():
            if isinstance(v, list) and v and isinstance(v[0], dict) and v[0].get("error"):
                parts.append(f"{k}: {v[0]['error']}")
            else:
                parts.append(f"{k}: {v}")
        if parts:
            message = "; ".join(parts)[:400]
    if message is None:
        message = str(br_code or raw)[:400]
    mapped = _BR_CODE_MAP.get(br_code)
    return {"code": mapped, "params": {"message": message}} if mapped else \
        {"code": "backend_generic", "params": {"message": message}}


def _br_error_code(raw: str):
    """The `error` code of a Baserow refusal, None when the body is not one."""
    try:
        body = json.loads(raw)
    except ValueError:
        return None
    return body.get("error") if isinstance(body, dict) else None


def _body_shape(body, depth: int = 0):
    """Key names of a request body, nested two levels, no values (T2205)."""
    if isinstance(body, dict):
        if depth >= 2:
            return sorted(str(k) for k in body)
        return {str(k): _body_shape(v, depth + 1) for k, v in body.items()}
    if isinstance(body, list):
        return f"list[{len(body)}]"
    return type(body).__name__


class BaserowBusy(HTTPException):
    """Refused before anything was written: Baserow still applies an earlier change."""


def _br_j(path: str, method: str = "GET", body: dict = None, raise_400_as_422: bool = False, timeout: int = 30,
         not_found: str = None, denied_is_not_found: bool = False) -> dict:
    """Like _br() but authenticates with the admin JWT instead of the static Token.
    raise_400_as_422=True translates a Baserow 400 (validation) into HTTP 422
    with a human-readable detail string so the frontend can surface it inline
    (E12 S1 field editor); all other errors stay 502 as before.
    not_found="..." (T2481) turns Baserow's 404 into OUR 404 with that detail:
    for a route whose own guard passed an object Baserow no longer has (a table
    in the trash), "gone" is an answer, not a 502 + error report.
    denied_is_not_found=True (T2498), with not_found: Baserow's PERMISSION_DENIED (the
    object lives in a workspace the platform account is not in) gives the same 404. ONLY
    for a check "is this object ours?"; any other 401, an expired login first of all,
    stays a loud 502."""
    from .maintenance import guard_write   # T1993: 423 on admin/schema writes while maintenance is on
    guard_write(method)
    jwt  = _admin_jwt()
    url  = f"{_br_internal_url()}{path}"
    data = json.dumps(body).encode() if body else None
    refresh_before(method, path, body)   # T2517: today()/now() start with today
    _hdrs = br_host_headers(Authorization=f"JWT {jwt}", **{"Content-Type": "application/json"})
    # T136 S5: inside a schema-undo scope every admin-JWT call carries the
    # panel tab's ClientSessionId + the request's ActionGroupId, so Baserow
    # registers the mutation as ONE undoable step for that tab.
    _ctx = _UNDO_CTX.get()
    if _ctx:
        _hdrs["ClientSessionId"], _hdrs["ClientUndoRedoActionGroupId"] = _ctx
    req  = urllib.request.Request(url, data=data, method=method, headers=_hdrs)
    try:
        resp = urllib.request.urlopen(req, timeout=timeout)
        raw  = resp.read()
        return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        msg = e.read().decode("utf-8", errors="replace")[:1000]
        if raise_400_as_422 and e.code == 400:
            raise HTTPException(422, _humanize_br_error(msg))
        if not_found and e.code == 404:
            raise HTTPException(404, not_found)
        if not_found and denied_is_not_found and e.code == 401 and _br_error_code(msg) == "PERMISSION_DENIED":
            raise HTTPException(404, not_found)
        if e.code == 409 and "ERROR_FAILED_TO_LOCK" in msg:
            # T2269 (GlitchTip #338): Baserow is still applying an earlier schema
            # change to this table (2026-11-22: a create_field on 857 ran 64 s, the
            # user retried after our timeout and got this). Nothing was written by
            # THIS call, and an automatic retry could duplicate the earlier one once
            # it lands -- so say what is going on, as a 409, and let the user reload.
            raise BaserowBusy(409, "The table is still applying a previous change. "
                                     "Wait a moment and reload before trying again.")
        if e.code >= 500:
            # T2205 (GlitchTip EDABLO-BACKEND-6H): Baserow's 500 is a bare HTML page,
            # and the request body is deliberately never shipped (T2147), so the
            # event said "PATCH node 328 failed" and nothing about WHAT was sent.
            # The body's SHAPE -- key names only, never values -- lands as a WARNING
            # breadcrumb on the event this raise produces. The HTML page is dropped
            # from the detail: the user read a raw `<!doctype html>` in the toast.
            log.warning("Baserow %s on %s %s; body keys: %s",
                        e.code, method, path, _body_shape(body))
            if msg.lstrip().startswith("<"):
                msg = "internal server error"
        raise HTTPException(502, f"Baserow {e.code}: {msg[:400]}")
    except HTTPException:
        raise
    except TimeoutError as e:
        # T2269 (GlitchTip #337): a write that times out HERE may still complete in
        # Baserow (the 2026-11-22 field landed 34 s after our give-up), so the
        # message must not invite a blind retry.
        if method != "GET":
            raise HTTPException(502, f"Baserow did not answer within {timeout} s; the change "
                                     "may still be applied. Reload before trying again.")
        raise upstream_error(e, "Baserow error", "baserow_admin._br_j")
    except Exception as e:
        raise upstream_error(e, "Baserow error", "baserow_admin._br_j")


def _br_job(job_id: int) -> dict:
    """GET /api/jobs/<id>/ with one refusal made clean (T2453, GlitchTip #381):
    Baserow drops finished jobs after a while, and polling one raised the 502 +
    error event of any Baserow failure. A vanished job cannot be proven to be the
    caller's tenant's, so it answers the same 404 a foreign job gets."""
    try:
        return _br_j(f"/api/jobs/{int(job_id)}/")
    except HTTPException as e:
        if "ERROR_JOB_DOES_NOT_EXIST" in str(e.detail):
            raise HTTPException(404, "This duplicate job no longer exists")
        raise


# ── Database token CRUD (T97: self-service per-tenant API tokens) ──────────────
# A tenant owner mints a NATIVE Baserow database token (workspace-scoped) from the
# panel and pastes it into n8n's native Baserow node. We mint with the admin JWT
# (user 1 is ADMIN in EVERY tenant workspace -> one identity mints anywhere, zero
# per-tenant setup); the resulting token is user-1-owned but WORKSPACE-scoped, so
# it physically reaches only that tenant's data. A freshly created token DEFAULTS
# to global full CRUD on every database/table in the workspace (Baserow's create
# default, verified on the live instance) -> exactly the "full read+write on my
# own data" scope T97-S1 wants, no follow-up PATCH needed. (Per-table / read-only
# narrowing would PATCH `permissions` -> T97-S3.) The 32-char `key` is returned on
# create (and is technically readable via list/get too, but the panel deliberately
# shows it once and offers Regenerate rather than re-surfacing a stored secret).
# These go through _br_j (admin JWT, internal URL) like the /api/applications/
# calls above; the panel keeps only the token id (to revoke) -- Baserow holds the
# secret.

def create_database_token(workspace_id: int, name: str) -> dict:
    """Mint a workspace-scoped Baserow database token. Returns the full token
    object including `key` (shown to the user once; never persisted by the panel).
    Default permissions = global full CRUD across the whole workspace."""
    return _br_j("/api/database/tokens/", method="POST",
                 body={"name": name, "workspace": int(workspace_id)})


