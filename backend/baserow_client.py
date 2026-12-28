# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/baserow_client.py
# T214: Baserow transport + acting-user write identity, extracted VERBATIM from
# router_baserow.py (which keeps re-exporting every name for back-compat
# importers). Pure plumbing -- no routes; the only FastAPI surface is
# HTTPException for error translation. Import direction is strictly leaf-ward
# (pg / tenant_* / baserow_identity / crypto); router modules import from here,
# never the other way around. baserow_admin keeps its LAZY import of
# _br_internal_url (via the router_baserow re-export) exactly as before.

import json, os, time, urllib.parse, urllib.request, urllib.error

from fastapi import HTTPException

from .public_errors import upstream_error   # T2513
from .pg import pg_connect
from .tenant_context import tenant_app_id
from .tenant_manager import get_tenant_user  # T53-S3: display name for attribution
from . import baserow_identity, crypto  # T53-S3: acting-user write token (native attribution)
from . import maintenance  # T1993: read-only while Baserow restarts (423 on writes)
from .observability.rejected_write import log_rejected_write  # T2063: name what Baserow refused
from .observability.swallow import swallow  # T2159: provisioning failure reason -> GlitchTip


BASEROW_TOKEN = os.environ.get("BASEROW_TOKEN", "")

# T2340: the Baserow address (public URL, Host header, internal URL) lives in
# baserow_net.py -- a leaf module the first-run bootstrap can import too. Every
# name is re-exported here, so importers of baserow_client are unchanged.
from .baserow_net import (BASEROW_URL, BASEROW_HOST, BASEROW_MEDIA,   # noqa: F401
                          br_host_headers, _br_internal_url)


# ── T53-S3: acting-user write path (native last_modified_by attribution) ──
# Row WRITES (PATCH/POST/DELETE) go out with the ACTING USER's own Baserow API
# token instead of the shared service token, so Baserow stamps created_by /
# last_modified_by with the real person (collaborator/assignee fields + the
# panel's change-flash avatar all become correct). READS go through _br_read
# (admin JWT, cross-workspace, T53 reorg); only writes need a per-user identity. The token ciphertext lives
# in the operator-only control plane (baserow_identity, table 939) and needs
# BASEROW_TOKEN_KEY to decrypt.
#
# Fallback policy (decided 2026-06-21): no active token -> lazy-provision the
# user's write identity on their first write -> if that can't complete, BLOCK with
# a clear error. We NEVER silently fall back to the service token: a write
# attributed to the wrong person is the worst bug this feature could ship. The
# acting-user token hits the PUBLIC Baserow URL (mirrors S2 provisioning; the
# internal nginx route is reserved for service/admin ops).

class _DeadUserToken(Exception):
    """A per-user Baserow write token that decrypted fine but Baserow no longer
    recognises (ERROR_TOKEN_DOES_NOT_EXIST) -- e.g. tokens wiped by a Baserow
    migration/consolidation. Signals _br_as_user to rotate the stored token,
    re-provision a fresh one, and retry the write once."""


# T1353: the only upstream 404s that mean "the object is gone" rather than
# "you may not see it". Kept to what has actually been observed on this path;
# a code that is not on this list keeps its 502, so widening it is a deliberate
# act with a measurement behind it, not a default.
_ROW_GONE_ERRORS = frozenset({"ERROR_ROW_DOES_NOT_EXIST"})
# T2659 (GlitchTip 477): the same answer as a 400, for a DELETE that came second. Two
# people pressed Delete on one record; the record is in the trash, nothing was written.
_ALREADY_DELETED = "ERROR_CANNOT_DELETE_ALREADY_DELETED_ITEM"


def _not_written(exc):
    """T2605: mark an error that proves nothing was stored although its status alone
    (5xx) does not say so. Read by write_refused()."""
    exc.not_written = True
    return exc


def write_refused(exc) -> bool:
    """T2605: True only when the write was clearly refused, so sending it again cannot
    store it twice. A timeout, a dropped connection or a gateway error is not a refusal:
    the outcome is unknown. 408 counts as unknown for the same reason."""
    if not isinstance(exc, HTTPException):
        return False
    return bool(getattr(exc, "not_written", False)) or (400 <= exc.status_code < 500 and exc.status_code != 408)


def _raise_br_error_body(code: int, raw: str):
    """Map a Baserow error (status code + raw body) to a clean panel error. A 400
    field-validation error becomes a 422 {field_title: message} map so the panel
    renders inline cell errors; a 404 passes through as a 404; anything else
    surfaces as a 502.

    T1353: the 404 is the second half of T1292's rule. 502/503/504 tell the client
    "we do not know whether this landed", so the grid keeps the optimistic value
    and says the server is still saving; a 4xx tells it "it did not land", which
    rolls the cell back and says why. A row deleted from under the user is the
    most definite answer upstream can give -- it did not land, and it never will --
    and it arrived dressed as an outage. Measured: GlitchTip EDABLO-BACKEND-2F/2G/2H,
    rows 290/291/292 of one bulk operation on 2026-08-29, three issues for one
    incident, each reported as a dead gateway.

    The passthrough is keyed on the ERROR CODE, never on the bare 404, and that
    narrowness is the point. Baserow's 401/403 means OUR service token is wrong and
    its non-validation 400 means WE sent a malformed request -- both are panel faults
    that must keep reaching telemetry as 5xx. And a 404 alone does not settle which
    of the two it is: "no such row" and "no access to it" are the same SHAPE of
    answer with opposite meanings, because hiding an object behind 404 is how APIs
    (this one included -- tenant_context does it deliberately) avoid leaking
    existence. Only ERROR_ROW_DOES_NOT_EXIST states the outcome without ambiguity:
    another user deleted the row. An unrecognised code, or a body that will not
    parse, stays 502 -- unknown stays unknown, which is the whole rule."""
    if code == 400:
        try:
            _j = json.loads(raw)
        except Exception:
            _j = None
        if isinstance(_j, dict) and _j.get("error") == "ERROR_REQUEST_BODY_VALIDATION":
            _det = _j.get("detail")
            _fmap = {}
            if isinstance(_det, dict):
                for _k, _v in _det.items():
                    if isinstance(_v, list) and _v and isinstance(_v[0], dict):
                        _fmap[_k] = _v[0].get("error") or "Invalid value."
                    else:
                        _fmap[_k] = str(_v)
            elif isinstance(_det, str):
                _fmap["_general"] = _det
            raise HTTPException(status_code=422, detail=_fmap or {"_general": "Validation failed."})
        if isinstance(_j, dict) and _j.get("error") == _ALREADY_DELETED:
            raise HTTPException(status_code=404, detail="This record is already deleted.")
    if code == 404:
        try:
            _e404 = json.loads(raw)
        except Exception:
            _e404 = None
        if isinstance(_e404, dict) and _e404.get("error") in _ROW_GONE_ERRORS:
            raise HTTPException(status_code=404, detail=f"Baserow {code}: {raw[:400]}")
    err = HTTPException(502, f"Baserow {code}: {raw[:400]}")
    raise _not_written(err) if 400 <= code < 500 and code != 408 else err   # T2605


def _raise_br_http_error(e: urllib.error.HTTPError):
    """Shared Baserow HTTPError -> clean panel error (used by _br above and the
    acting-user write path below)."""
    raw = e.read().decode("utf-8", errors="replace")
    _raise_br_error_body(e.code, raw)


def _acting_login(current: dict) -> str:
    """The acting user's Baserow-identity key = their lowercased login (email).
    resolve_user_from_session does NOT carry the email, so it is read off the
    session the dependency already validated."""
    sess = (current or {}).get("session") or {}
    return (sess.get("login") or "").strip().lower()


def _ensure_acting_token(tenant_id: str, login: str) -> str:
    """Return the user's active Baserow token, lazy-provisioning a write identity on
    first write. Blocks (503) if provisioning can't complete — never the service
    token. provision_write_identity is idempotent (no-op if a token already exists)."""
    ws_id = baserow_identity.tenant_workspace_id(tenant_id)
    app_id = tenant_app_id(tenant_id)
    if not ws_id or not app_id:
        raise _not_written(HTTPException(status_code=503,
            detail="Write identity unavailable: tenant workspace is not provisioned."))
    # Resolve the panel user's display name so Baserow attributes writes to their real
    # name (not the email prefix). Best-effort — provisioning still works without it.
    try:
        _rec = get_tenant_user(login, tenant_id)
        disp = (_rec or {}).get("name") or None
    except Exception:
        disp = None
    try:
        baserow_identity.provision_write_identity(tenant_id, login, ws_id, app_id, name=disp)
        tok = baserow_identity.get_token(tenant_id, login)
    except Exception as exc:
        # T2159: the reason goes to GlitchTip WITH the Baserow answer (the old bare
        # print left only "admin/users 400" in the breadcrumbs, never which field).
        # Login is not logged: the tenant + the error body identify the case.
        swallow("baserow_client.ensure_acting_token", tenant=tenant_id,
                reason=str(exc)[:600])
        tok = None
    if not tok:
        raise _not_written(HTTPException(status_code=503,
            detail="Saving is not available for your account yet: the workspace could "
                   "not set up your data access. Please ask the workspace owner to "
                   "contact edablo support."))
    return tok


_BR_SLOW_LOG_MS = 1500   # T1000 S1: log upstream Baserow writes slower than this

# T2316: upstream budget for ONE row write (cell edit, link edit, single create or
# delete). Was 30 s. Measured on LIVE 2026-12-03 12:58 UTC (GlitchTip 303): Baserow
# answered table-860 (BOM: 235 fields, 69 formula + 68 lookup) PATCHes strictly ONE
# AT A TIME, ~4 s each, so the 7th write of a 13-row burst queued 31.6 s -- we gave
# up at 30.0 s and Baserow committed the row 1.6 s later (database_rowhistory id
# 1360087): the user was told "failed" for a change that saved. 50 s covers that
# queue with margin and stays BELOW the client ceilings that wait on these routes
# (addBrRow / deleteBrRow / proposal row writes: 60 s), so the server still
# answers first and the browser never has to guess (the T1000 ordering rule).
_BR_SINGLE_WRITE_TIMEOUT = 50


def _is_upstream_timeout(e) -> bool:
    """T2316: the socket gave up waiting for Baserow's answer. Distinct from a
    gateway drop (_is_gateway_drop): the request REACHED Baserow and is very likely
    still running there, so it must NOT be re-sent and must not read as "failed"."""
    if isinstance(e, TimeoutError):   # socket.timeout is TimeoutError since 3.10; ssl's "The read operation timed out" too
        return True
    return (isinstance(e, urllib.error.URLError)
            and isinstance(getattr(e, "reason", None), TimeoutError))

# T2008: methods that may be re-sent after the upstream connection died mid-flight.
# PATCH sets values, so sending it twice lands the same state. POST creates rows
# (a second send can duplicate them) and DELETE/batch-delete would answer the
# retry with a 404 -- neither is retried, they keep their 502.
_GATEWAY_RETRY_METHODS = frozenset({"PATCH"})


def _is_gateway_drop(e) -> bool:
    """True when the request died at the connection level rather than being
    answered by Baserow: a 502 with an EMPTY body (the shape Baserow's internal
    Caddy produces when gunicorn resets the upstream connection), or a reset /
    remote disconnect seen by urllib itself.

    T2008, measured on GlitchTip EDABLO-BACKEND-43 (2026-10-23 12:52:47Z): the
    container Caddy logged `read tcp 127.0.0.1:...->127.0.0.1:8000: connection
    reset by peer` while all six gunicorn workers had been up for 21 hours. Gunicorn
    runs with its default 2 s keep-alive and the previous call on that path was
    exactly 2 s earlier: the proxy reused a pooled connection gunicorn was closing,
    and Caddy never retries a PATCH itself. A 502 that carries a body is Baserow
    (or Caddy) actually answering, so it is NOT treated as a drop."""
    if isinstance(e, urllib.error.HTTPError):
        return False   # the HTTPError branch decides on code + body, see below
    if isinstance(e, ConnectionResetError):   # includes http.client.RemoteDisconnected
        return True
    return (isinstance(e, urllib.error.URLError)
            and isinstance(getattr(e, "reason", None), ConnectionResetError))


def _br_user_write(path: str, method: str, body: dict, token: str,
                   timeout: int = _BR_SINGLE_WRITE_TIMEOUT) -> dict:
    """A single REST write issued with a USER's API token against the PUBLIC Baserow
    URL. Same 400->422 / 502 translation as _br so inline cell errors keep working.

    T1000: `timeout` is a parameter because a batch write is not the same animal as
    a single-cell PATCH. Measured on BOM (table 860: 235 fields, of which 69 formula
    + 68 lookup, 4351 rows), writing a link_row value costs ~4.6 s FIXED per batch
    call plus ~0.12 s per row -- so a full 200-row batch legitimately runs ~27-30 s
    idle, and longer under concurrent load. With the old hardcoded 30 s the request
    died on OUR side while Baserow committed the write anyway: the user saw
    "Fill failed", the values reverted on screen, and F5 showed them saved after
    all. Call sites that write one cell keep the short default; batch call sites
    pass a budget that matches what the work actually takes."""
    maintenance.guard_write(method)   # T1993: before anything leaves the process
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        f"{BASEROW_URL}{path}", data=data, method=method,
        headers={
            "Authorization": f"Token {token}",
            "Content-Type": "application/json",
        },
    )
    # Baserow returns 409 ERROR_DATABASE_DEADLOCK when a concurrent operation holds the
    # same row/resource. It is transient and explicitly retryable (Baserow's own message:
    # "please try again after other concurrent operations have finished"). A deadlock rolls
    # the write back -- nothing is persisted -- so retrying is safe for every method
    # (PATCH/POST/DELETE, incl. bulk ops which all funnel through here). Retry a few times
    # with a short backoff before surfacing it; otherwise a routine concurrent edit that
    # Baserow would have accepted on the next attempt becomes a user-facing 502.
    # T1000: retries are capped by a TOTAL budget, not just a count -- with a long
    # per-call timeout a run of deadlocks could otherwise hold the request (and its
    # worker thread) for minutes. Once the budget is spent the deadlock surfaces.
    _attempts = 4
    _deadline = time.monotonic() + 30
    # T2008: at most ONE re-send after a dropped upstream connection, PATCH only.
    _drop_retry_left = 1 if method in _GATEWAY_RETRY_METHODS else 0

    def _retry_drop(_i, why):
        nonlocal _drop_retry_left
        if (_drop_retry_left and _i < _attempts - 1
                and time.monotonic() < _deadline):
            _drop_retry_left -= 1
            print(f"[T2008] baserow {method} {path.split('?')[0]} upstream drop ({why}); retrying once")
            time.sleep(0.3)
            return True
        return False

    for _i in range(_attempts):
        try:
            _t0 = time.monotonic()
            resp = urllib.request.urlopen(req, timeout=timeout)
            raw = resp.read()
            # T1000 S1: upstream timing, so a slow write is attributable without
            # re-running a benchmark by hand. Logs the ROW COUNT next to the
            # duration -- that pair is what distinguishes "Baserow's fixed
            # per-call cost" from "we sent too much in one go".
            _ms = (time.monotonic() - _t0) * 1000
            if _ms >= _BR_SLOW_LOG_MS:
                try:
                    _n = len(body.get("items") or body.get("ids") or []) if isinstance(body, dict) else 0
                except Exception:
                    _n = 0
                print(f"[T1000] baserow {method} {path.split('?')[0]} rows={_n} {_ms:.0f}ms")
            return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            _raw = e.read().decode("utf-8", errors="replace")
            if e.code == 401 and "ERROR_TOKEN_DOES_NOT_EXIST" in _raw:
                raise _DeadUserToken(_raw)
            if (e.code == 409 and "ERROR_DATABASE_DEADLOCK" in _raw
                    and _i < _attempts - 1 and time.monotonic() < _deadline):
                time.sleep(0.15 * (_i + 1))  # 0.15s -> 0.30s -> 0.45s backoff
                continue
            if e.code == 502 and not _raw.strip() and _retry_drop(_i, "empty 502"):
                continue
            if e.code == 400: log_rejected_write(method, path, body, _raw)  # T2063
            _raise_br_error_body(e.code, _raw)
        except Exception as e:
            if _is_gateway_drop(e) and _retry_drop(_i, type(e).__name__):
                continue
            if _is_upstream_timeout(e):
                # T2316: never retried (the first send is most likely still being
                # applied) and never worded as a failure -- 504, so every client
                # path that reads 502/503/504 as "outcome unknown" re-reads the row.
                print(f"[T2316] baserow {method} {path.split('?')[0]} no answer in {timeout}s; outcome unknown")
                raise HTTPException(504, f"Baserow did not answer within {timeout} s while saving. "
                                         "The change may still be applied -- reload before editing it again.")
            raise upstream_error(e, "Baserow error", "baserow_client._br_send")


def _write_and_tell(path, method, body, tok, timeout):
    """T2673: whatever the answer (a timeout may still have written), who is who is
    looked up again when the People table was the one written to."""
    from .people_map import table_changed   # local: people_map reaches back here
    try:
        return _br_user_write(path, method, body, tok, timeout)
    finally:
        table_changed((path.split("/rows/table/", 1) + [""])[1].split("/", 1)[0])


def _br_as_user(current: dict, path: str, method: str, body: dict = None,
                timeout: int = _BR_SINGLE_WRITE_TIMEOUT) -> dict:
    """T53-S3 acting-user REST WRITE. Resolves the actor's own Baserow token
    (decrypted from the control-plane store), lazy-provisions it on first write, and
    issues the write so Baserow attributes it to the real person. The row-write
    call-sites (cell + link edits) use this; reads go through _br_read (admin JWT).
    Never falls back to the service token."""
    tenant_id = current["tenant_id"]
    login = _acting_login(current)
    if not login:
        raise HTTPException(status_code=403, detail="No acting user for write attribution.")
    try:
        tok = baserow_identity.get_token(tenant_id, login)
    except crypto.CryptoKeyMissing:
        # config error, not the user's fault — surface clearly, never write unattributed
        raise _not_written(HTTPException(status_code=500, detail="Write identity key is not configured."))
    except crypto.CryptoError:
        tok = None  # corrupt/rotated ciphertext -> re-provision below
    if not tok:
        tok = _ensure_acting_token(tenant_id, login)
    try:
        return _write_and_tell(path, method, body, tok, timeout)
    except _DeadUserToken:
        # Stored token decrypts but Baserow no longer recognises it (e.g. tokens
        # wiped by a Baserow migration/consolidation). Rotate the dead token,
        # re-provision a fresh one, and retry the write ONCE so the user never sees
        # a 502 for a recoverable token loss.
        print(f"[T53-S3] dead Baserow write token tenant={tenant_id} user={login}; rotating + retrying")
        try:
            baserow_identity.revoke_token(tenant_id, login)
        except Exception as _re:
            print(f"[T53-S3] revoke during self-heal failed tenant={tenant_id} user={login}: {_re}")
        tok = _ensure_acting_token(tenant_id, login)
        try:
            return _write_and_tell(path, method, body, tok, timeout)
        except _DeadUserToken:
            raise _not_written(HTTPException(502, "Baserow rejected a freshly provisioned write token."))


def _br_read(path: str) -> dict:
    """Cross-workspace row/field READ.

    Reads used to go through the static service Token (_br). Per-tenant workspace
    isolation (T53 reorg, 2026-06-19) moved each tenant's database into its own
    Baserow workspace -- e.g. Northwind -> ws 162, control plane -> ws 161 --
    while the service Token stays locked to the old shared workspace, so _br now
    401s (ERROR_NO_PERMISSION_TO_TABLE) on every tenant's tables. The admin JWT is
    a workspace member everywhere (already used for schema/trash ops), so a read
    resolves regardless of which workspace the data sits in. Safe as an elevated
    read: the caller has already passed require_table_in_tenant (tenant ownership)
    and role-level field visibility is still stripped afterwards by the panel
    (_strip_blocked_row / permissions.py). Writes keep their per-user identity
    (_br_as_user) for Baserow attribution; only reads route here."""
    from .baserow_admin import _br_j   # lazy import: avoid any module cycle
    return _br_j(path)


# ── Baserow PostgreSQL (metadata) ────────────────────────────────
def _pg():
    return pg_connect()
