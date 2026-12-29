# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_tokens.py
# T97 — Self-service API tokens (owner-only). A tenant owner mints a NATIVE
# Baserow database token, scoped to their workspace, and pastes it into n8n's
# native Baserow node (read+write on their own tables) without ever touching
# Baserow's UI. The panel is a thin mint / list / revoke / regenerate overlay:
# the SECRET lives in Baserow; we keep only {tenant_id, baserow_token_id, name,
# workspace_id, created_by, created_at} in panel.api_tokens (PG, addressable only
# by this backend via pg.py -> never reachable by the very token it mints).
#
# Scope: T97-S1 shipped ONE token per tenant; T251 (the maintainer 2026-07-28) lifts
# that -- MANY tokens per workspace, one per external service, names unique per
# tenant. Each token gets its OWN attribution bot (baserow_identity, slug of the
# name) so created_by / last_modified_by show which service wrote the row.
# Regenerate = revoke + re-mint (fresh key, same name -> same bot, permission
# toggles carried over). T249: four owner-editable permission toggles
# (Create / Read / Update / Delete), workspace-global each --
# stored ONLY in Baserow's own permission rows (database_tokenpermission; no
# panel-side mirror), read+written PG-DIRECT via baserow_identity because the
# REST token API is user-scoped and blind to bot-owned tokens (see there),
# New tokens default to READ-ONLY (the maintainer 2026-07-27: "not everything enabled");
# Regenerate carries the previous token's toggles over to the fresh key.
# T1085 lifts the last T249 limit: a token can now be narrowed to a chosen set
# of TABLES (Baserow's table-level permission rows), so "this key may only see
# Orders" is expressible. The storage model is per-operation, but the panel
# offers ONE table scope per token -- see _shared_scope for why, and for what
# happens when Baserow's own UI was used to set the ops apart.
#
# Security: mint is owner-only (effective_role == 'owner'; View-As ignored). The
# token bypasses the EDABLO role layer (T56 field-hiding) for the tenant's OWN
# data, so it must only be issued by someone trusted with full data access. Blast
# radius on leak = that tenant's workspace only (structurally isolated -- a token
# pinned to ws N cannot reach another tenant); revoke is immediate. Credentials
# are NOT exposed by such a token: T53 moved password_hash + the one-time invite
# token out of the in-app users table into panel.user_secrets precisely because a
# tenant token can read every table (see tenant_manager._ensure_user_secrets_table).
from contextlib import closing
import os

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel

from .public_errors import upstream_error   # T2513
from .deps import get_current_user
from .permissions_common import refuse_unreadable, require_owner   # T2464, T1347
from .pg import pg_connect, PgError
from .baserow_client import BASEROW_URL   # T1347
from . import baserow_admin, audit
from . import baserow_identity
from .baserow_identity import tenant_workspace_id
from .tenant_manager import tenant_app_ids   # T1085: allow-list for table narrowing
from .platform_tables import hidden_table_ids, machine_row_table_ids   # T2438: identity + control-plane tables
from .observability.swallow import swallow   # T1125: a fallback may be broad, never silent

router = APIRouter()

_TOKENS_TBL = "panel.api_tokens"
_DEFAULT_NAME = "n8n automation"


class MintReq(BaseModel):
    name: str | None = None


class PermsReq(BaseModel):
    create: bool
    read: bool
    update: bool
    delete: bool
    # T1085: which tables the enabled operations may reach. None -- the default,
    # and what any pre-T1085 client sends -- means every table in the workspace,
    # i.e. exactly the old behaviour. A list narrows EVERY enabled operation to
    # those tables.
    tables: list[int] | None = None


_PERM_OPS = ("create", "read", "update", "delete")
# Default scope for a freshly minted token (T249): read-only. The owner opens
# up write operations explicitly via the toggles.
_DEFAULT_PERMS = {"create": False, "read": True, "update": False, "delete": False}


# ── helpers ──────────────────────────────────────────────────────────────────
def _public_baserow_url() -> str:
    """Externally reachable Baserow URL for the paste-card Host (what n8n uses).
    Prefer BASEROW_PUBLIC_URL (client-facing host, e.g. baserow.example.com), then
    fall back to BASEROW_URL. The two are intentionally split: the backend's own
    REST calls AND the realtime websocket use BASEROW_URL, and Baserow's websocket
    layer only completes the upgrade on the legacy host -> so the backend stays on
    BASEROW_URL while the n8n-facing card can advertise the branded public host.
    Never hardcoded here."""
    return (os.environ.get("BASEROW_PUBLIC_URL")
            or os.environ.get("BASEROW_URL")
            or BASEROW_URL).rstrip("/")   # T1347


def _require_owner(current) -> str:
    """Owner gate (real role, View-As ignored) + active tenant. Returns the
    lowercased tenant_id."""
    require_owner(current)
    tid = (current.get("tenant_id") or "").strip().lower()
    if not tid:
        raise HTTPException(400, "No tenant in session.")
    return tid


def _created_by(current):
    try:
        u = current.get("user") or {}
        return (u.get("email") or u.get("login")
                or (current.get("session") or {}).get("login") or None)
    except Exception:
        return None


def _ensure_tokens_table():
    """Idempotently create panel.api_tokens (+ tenant index). Called before a
    write; never on the read path (mirrors panel.user_secrets / recovery_*)."""
    conn = pg_connect(connect_timeout=5)
    try:
        with conn, conn.cursor() as cur:
            cur.execute("CREATE SCHEMA IF NOT EXISTS panel")
            cur.execute(
                "CREATE TABLE IF NOT EXISTS panel.api_tokens ("
                "  id                bigserial PRIMARY KEY,"
                "  tenant_id         text   NOT NULL,"
                "  baserow_token_id  bigint NOT NULL,"
                "  name              text   NOT NULL,"
                "  workspace_id      bigint,"
                "  kind              text   NOT NULL DEFAULT 'baserow_full',"
                "  created_by        text,"
                "  created_at        timestamptz NOT NULL DEFAULT now())")
            cur.execute(
                "CREATE INDEX IF NOT EXISTS api_tokens_tenant_idx "
                "ON panel.api_tokens (tenant_id)")
            # T2434: "All tables" is stored as an explicit list (T2438), so the
            # INTENT is kept here; token_scope_sync adds a new table to such keys.
            cur.execute("ALTER TABLE panel.api_tokens ADD COLUMN IF NOT EXISTS all_tables boolean")
    finally:
        conn.close()


def _registry_rows(tenant_id: str) -> list:
    """All registry rows for a tenant (newest first). [] on miss / any failure
    (incl. the table not existing yet -> empty panel, the Generate CTA shows)."""
    try:
        with closing(pg_connect(connect_timeout=5)) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, baserow_token_id, name, workspace_id, created_by, "
                    "extract(epoch from created_at)::bigint "
                    f"FROM {_TOKENS_TBL} WHERE tenant_id=%s ORDER BY id DESC",
                    (tenant_id,))
                rows = cur.fetchall()
    except Exception:
        return []
    return [{
        "id": r[0], "baserow_token_id": r[1], "name": r[2],
        "workspace_id": r[3], "created_by": r[4], "created_at": r[5],
    } for r in rows]


def _registry_get(tenant_id: str, row_id: int):
    for r in _registry_rows(tenant_id):
        if int(r["id"]) == int(row_id):
            return r
    return None


def _registry_insert(tenant_id, baserow_token_id, name, workspace_id, created_by,
                     all_tables=None) -> dict:
    _ensure_tokens_table()
    conn = pg_connect(connect_timeout=5)
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                f"INSERT INTO {_TOKENS_TBL} "
                "(tenant_id, baserow_token_id, name, workspace_id, created_by, all_tables) "
                "VALUES (%s,%s,%s,%s,%s,%s) "
                "RETURNING id, extract(epoch from created_at)::bigint",
                (tenant_id, int(baserow_token_id), name, int(workspace_id), created_by, all_tables))
            rid, created = cur.fetchone()
    finally:
        conn.close()
    return {"id": rid, "created_at": created}


def _all_tables_flag(tenant_id: str, row_id: int):
    """T2434: the stored "All tables" intent of a registry row (None = unknown)."""
    _ensure_tokens_table()
    with closing(pg_connect(connect_timeout=5)) as conn, conn.cursor() as cur:
        cur.execute(f"SELECT all_tables FROM {_TOKENS_TBL} WHERE tenant_id=%s AND id=%s",
                    (tenant_id, int(row_id)))
        r = cur.fetchone()
    return r[0] if r else None


def _set_all_tables(tenant_id: str, row_id: int, value: bool):
    _ensure_tokens_table()
    conn = pg_connect(connect_timeout=5)
    try:
        with conn, conn.cursor() as cur:
            cur.execute(f"UPDATE {_TOKENS_TBL} SET all_tables=%s WHERE tenant_id=%s AND id=%s",
                        (bool(value), tenant_id, int(row_id)))
    finally:
        conn.close()


def _record_all_tables(tenant_id, row_id, value, message):
    try:
        _set_all_tables(tenant_id, row_id, value)
    except PgError as e:
        raise HTTPException(503, message) from e


def _registry_delete(tenant_id: str, row_id: int):
    _ensure_tokens_table()
    conn = pg_connect(connect_timeout=5)
    try:
        with conn, conn.cursor() as cur:
            cur.execute(f"DELETE FROM {_TOKENS_TBL} WHERE tenant_id=%s AND id=%s",
                        (tenant_id, int(row_id)))
    finally:
        conn.close()


def _live_perms_map(workspace_id) -> dict:
    """{baserow_token_id: {op: bool}} for the workspace, read straight from
    Baserow's PG (database_tokenpermission) -- the REST list is scoped to the
    authenticated user and cannot see bot-owned tokens (T249 debug). {} on any
    failure -> panel hides the toggles for that render instead of erroring."""
    if not workspace_id:
        return {}
    try:
        return baserow_identity.get_workspace_token_permissions(int(workspace_id))
    except Exception:
        # T1125: the toggles disappear for this render. An admin reads that as
        # "this token grants nothing", which is a statement about the token, not
        # about our failure to read it.
        swallow("router_tokens._live_perms_map", workspace_id=workspace_id)
        return {}


def _live_scopes_map(workspace_id) -> dict:
    """{baserow_token_id: {op: None | [table_id, ...]}} for the workspace (T1085).
    {} on failure -> every token renders as un-narrowed, which is the shape the
    panel showed before T1085 and never claims a scope that is not there."""
    if not workspace_id:
        return {}
    try:
        return baserow_identity.get_workspace_token_scopes(int(workspace_id))
    except Exception:
        # T1125: every token then renders UN-NARROWED. That is the safe shape to
        # draw, but it is also indistinguishable from the truth, so an admin
        # auditing which tables a key can reach is told "all of them" by a failed
        # read. The fallback stays; the silence goes.
        swallow("router_tokens._live_scopes_map", workspace_id=workspace_id)
        return {}


def _tenant_table_ids(tenant_id: str) -> set:
    """Every Baserow table id the tenant owns, across all of its bases (T1085).

    This is the allow-list for narrowing, and it is a SECURITY boundary, not a
    convenience filter: Baserow honours a table-level permission row on its own,
    without re-checking that the table sits in the token's workspace, so an
    unvalidated id would hand this tenant's key a foothold in another tenant's
    data. Same app_ids source as GET /api/baserow/tables (the picker), so validator
    and picker cannot drift apart."""
    app_ids = tenant_app_ids(tenant_id)
    if not app_ids:
        return set()
    conn = pg_connect(connect_timeout=5)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM database_table "
                        "WHERE database_id = ANY(%s) AND NOT trashed", (app_ids,))
            found = {int(r[0]) for r in cur.fetchall()}
    finally:
        conn.close()
    # T2438: the identity table (__edablo_users: role/designer/developer/active)
    # and, on the management tenant, the control-plane tables are NEVER reachable
    # by a tenant-minted key. A key that could PATCH the users table could make
    # anyone owner. Same single source the panel uses to hide them everywhere.
    return found - hidden_table_ids(tenant_id)


def _safe_scopes(tenant_id: str, perms: dict | None, scopes: dict | None) -> dict:
    """T2438: the scopes actually WRITTEN for a token -- every enabled operation
    narrowed to an explicit table list that excludes the hidden tables.

    Baserow has no "workspace minus these tables" row: a NULL/NULL row (what
    "All tables" used to write) or a database-level row reaches the identity
    table too. So "All tables" now means "every table the tenant can see, as of
    this save", written as one row per table. An op whose requested scope is
    None, or names a hidden/foreign table, is cut back to the allowed set; an op
    left with nothing is refused rather than silently written as a dead key.
    T2694: the machine tables (customer registry, usage history) are read-only for
    a key: Baserow asks nobody what the panel locks."""
    allowed = _tenant_table_ids(tenant_id)
    read_only = machine_row_table_ids(tenant_id)
    out = {}
    for op in _PERM_OPS:
        if not (perms or {}).get(op):
            continue
        want = (scopes or {}).get(op)
        tables = allowed if want is None else ({int(t) for t in want} & allowed)
        if op != "read":
            tables = tables - read_only
        if not tables:
            raise HTTPException(422, "This token has no table it may reach.")
        out[op] = sorted(tables)
    return out


def _shared_scope(perms: dict | None, scope: dict | None, read_only: set = frozenset()):
    """(tables, mixed) -- the panel's ONE-scope-per-token view of a per-operation
    storage model.

    Baserow keeps a scope per operation, so "read on three tables, create on one"
    is representable. The panel deliberately does not offer that: the ask behind
    T1085 is "this key may only touch Orders", and four pickers would cost more
    clarity than the extra expressiveness buys. So when every enabled op narrows
    to the same set, that set IS the token's scope.

    When they disagree -- only reachable by editing the token in Baserow's own UI
    -- we return the union and flag `mixed`, so the panel can say the scope was
    set elsewhere instead of silently picking one of them and then writing it
    back over the other. None = not narrowed (whole workspace)."""
    if not perms:
        return None, False
    vals = []
    for op in _PERM_OPS:
        if perms.get(op):
            v = (scope or {}).get(op)
            if v is not None:
                v = {int(x) for x in v}
                if op != "read" and perms.get("read"):
                    # a write scope lacks the read-only tables by construction; not "mixed"
                    v |= read_only & {int(x) for x in (scope or {}).get("read") or ()}
                v = tuple(sorted(v))
            vals.append(v)
    if not vals:
        return None, False
    first = vals[0]
    if all(v == first for v in vals):
        return (None if first is None else list(first)), False
    union = sorted({t for v in vals if v is not None for t in v})
    return (union or None), True


def _serialize(row: dict, perms: dict | None = None, scopes: dict | None = None,
               allowed: set | None = None, read_only: set = frozenset()) -> dict:
    """Registry row -> client list shape. NEVER includes a key. Merges live
    permission toggles (T249) and the table scope (T1085) when the maps are
    supplied; `permissions` is None (toggles hidden) when the live read failed.
    NOTE (T251): no usage stats -- Baserow 2.3.1 declares
    database_token.handled_calls/last_call but never writes them anywhere
    (verified in the vendor source), so the T97-S2 'last used' line could only
    ever say 'Never used' and was removed as a lie."""
    btid = row.get("baserow_token_id")
    p = (perms or {}).get(int(btid)) if btid is not None else None
    sc = (scopes or {}).get(int(btid)) if btid is not None else None
    tables, mixed = _shared_scope(p, sc, read_only)
    # T2438: "All tables" is stored as the explicit allowed list; draw it as
    # All tables again while it still covers every table the tenant can see.
    # A token still on the old whole-workspace row (tables None) is flagged:
    # it can reach the users table until its scope is saved again.
    legacy_wide = bool(p) and any(p.get(op) for op in _PERM_OPS) and tables is None
    # (a key that cannot read covers all of them without the read-only ones, T2694)
    whole = set(allowed or ()) - (set() if (p or {}).get("read") else read_only)
    if allowed and tables is not None and not mixed and set(tables) == whole:
        tables = None
    return {
        "id": row["id"],
        "name": row["name"],
        "created_by": row.get("created_by"),
        "created_at": row.get("created_at"),
        "permissions": p,
        "tables": tables,
        "tables_mixed": mixed,
        "legacy_wide": legacy_wide,
    }


def _mint(tenant_id: str, name: str, workspace_id: int, current,
          perms: dict | None = None, scopes: dict | None = None, all_tables=None) -> dict:
    """Create a Baserow token + register it; returns the show-once reveal shape.
    `perms` = initial permission toggles (defaults to read-only, T249) and
    `scopes` = the optional per-op table narrowing carried over by Regenerate
    (T1085); both applied best-effort AFTER creation because Baserow's create
    endpoint has no permissions field (fresh tokens are born full-CRUD).
    Fail-open: if the narrowing PATCH fails the token stays full CRUD and the
    panel's live-read toggles show that truthfully -- no state lie, just a
    wider-than-asked scope the owner can retry from the UI."""
    tok = baserow_admin.create_database_token(workspace_id, name)
    key = tok.get("key")
    btid = tok.get("id")
    if not key or btid is None:
        raise HTTPException(502, "Baserow did not return a token key.")
    want = {op: bool((perms or _DEFAULT_PERMS).get(op)) for op in _PERM_OPS}
    try:
        baserow_identity.set_token_permissions(
            btid, want, _safe_scopes(tenant_id, want, scopes))
    except Exception as e:
        # T2438: a token whose narrowing failed is born FULL CRUD on the whole
        # workspace (Baserow's create default), users table included. Fail
        # closed: delete it and tell the owner, never hand out that key.
        print(f"[TOKENS][T249] initial permissions write failed for token {btid}: {e}")
        try:
            _revoke_baserow(btid)
        # silent-ok: _revoke_baserow printed why; the answer below is the one that counts
        except HTTPException:
            pass
        raise HTTPException(502, "Could not set the new token's permissions; "
                                 "no token was created. Try again.")
    try:
        # T206/T251: the token is minted under the Baserow admin (admin JWT), so
        # its writes would land in created_by as a PERSON. Hand ownership to a
        # PER-TOKEN automation account whose display name mirrors the TOKEN NAME
        # -- with many tokens (T251, one per service) created_by / last_modified_by
        # then show WHICH service wrote the row. Key is unchanged -> survives
        # Regenerate (same name -> same slug -> same bot), no re-paste. Fail-open:
        # on any hiccup the token still works (keeps admin attribution).
        _slug = baserow_identity.n8n_token_slug(name)
        _bot_uid = baserow_identity.ensure_n8n_bot(tenant_id, workspace_id, name, slug=_slug)
        baserow_identity.reassign_token_owner(btid, _bot_uid)
    except Exception as e:
        print(f"[TOKENS][T206] n8n bot owner assignment failed for token {btid}: {e}")
    reg = _registry_insert(tenant_id, btid, name, workspace_id, _created_by(current),
                           (scopes is None) if all_tables is None else all_tables)
    return {"id": reg["id"], "name": name, "key": key,
            "host": _public_baserow_url(), "created_at": reg["created_at"],
            "workspace_id": workspace_id, "baserow_token_id": btid}


def _revoke_baserow(token_id):
    """Delete the Baserow token PG-direct (baserow_identity.delete_token) --
    the admin-JWT REST delete is user-scoped and silently 404s on bot-owned
    tokens, which used to leave the LIVE KEY behind as an orphan while the
    panel registry got cleaned (T249 debug 2026-07-28). An already-gone token
    just logs and lets the registry cleanup proceed; a delete that FAILED stops
    with 503, so the key stays listed and can be revoked again (T2719)."""
    try:
        gone = baserow_identity.delete_token(token_id)
        if not gone:
            print(f"[TOKENS] Baserow token {token_id} was already gone (registry cleanup proceeds)")
    except Exception as e:
        print(f"[TOKENS] Baserow revoke of {token_id} failed: {e}")
        raise HTTPException(503, "The key could not be revoked. Nothing was changed, try again.")


def _token_key(baserow_token_id) -> str | None:
    """Live token key, read straight from Baserow's own `public.database_token`
    row. Baserow stores the database-token key in PLAINTEXT (it authenticates the
    `Authorization: Token <key>` header by an exact match on this 32-char column),
    so what we read here is the SAME secret shown at mint time -- we re-read it
    from its single home in Baserow instead of duplicating it into the panel;
    re-surfacing the key is no new capability, only a new owner-gated read path.
    Schema-qualified `public.` so an active Snapshot search_path cannot shadow
    the table. None on any failure / miss (revoked out-of-band)."""
    if baserow_token_id is None:
        return None
    try:
        with closing(pg_connect(connect_timeout=5)) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT key FROM public.database_token WHERE id=%s",
                            (int(baserow_token_id),))
                r = cur.fetchone()
    except Exception:
        return None
    return (r[0] or None) if r else None


# ── endpoints (all owner-only) ───────────────────────────────────────────────
@router.get("/api/tokens")
def list_tokens(current=Depends(get_current_user)):
    tid = _require_owner(current)
    rows = _registry_rows(tid)
    wid = tenant_workspace_id(tid) if rows else None
    perms = _live_perms_map(wid)
    scopes = _live_scopes_map(wid)
    allowed = _tenant_table_ids(tid) if rows else set()
    read_only = machine_row_table_ids(tid) if rows else set()
    return {
        "host": _public_baserow_url(),
        "tokens": [_serialize(r, perms, scopes, allowed, read_only) for r in rows],
    }


@router.patch("/api/tokens/{row_id}/permissions")
def set_token_permissions(row_id: int, req: PermsReq, current=Depends(get_current_user)):
    """T249: flip the four toggles (create/read/update/delete) on the EXISTING
    token. T1085: `tables` narrows every enabled operation to a chosen set of
    tables (None = the whole workspace, as before). The key never changes -- the
    new scope applies to the already-pasted secret immediately. Owner-only, like
    every other token op."""
    tid = _require_owner(current)
    row = _registry_get(tid, row_id)
    if not row:
        raise HTTPException(404, "Token not found.")
    new_perms = {op: bool(getattr(req, op)) for op in _PERM_OPS}
    scopes = None
    tables = None
    if req.tables is not None:
        want = {int(t) for t in req.tables}
        if not want:
            # An empty list would write no permission rows at all, i.e. silently
            # disable the token -- say so instead of "saving" a dead key.
            raise HTTPException(422, "Pick at least one table, or allow all tables.")
        outside = want - _tenant_table_ids(tid)
        if outside:
            # T2438: also the answer for the users table and control-plane tables.
            raise HTTPException(403, "Some of those tables are not in this workspace "
                                     "or are system tables a token may not reach.")
        tables = sorted(want)
        scopes = {op: tables for op in _PERM_OPS if new_perms.get(op)}
    # T2438: None ("All tables") is written as the explicit allowed list.
    scopes = _safe_scopes(tid, new_perms, scopes)
    # T2434: the "All tables" intent (token_scope_sync widens such keys) is moved
    # in the SAFE order. Narrowing: the flag goes false FIRST, so a failure leaves
    # the key as it was and the sync can never widen it back. Widening: Baserow
    # first, then the flag, so a failure leaves a key that merely stops growing.
    # Either failure answers 503 with what happened; nothing is swallowed.
    if tables is not None:
        _record_all_tables(tid, row_id, False,
                           "Could not save the token's table choice; nothing was changed. Try again.")
    try:
        baserow_identity.set_token_permissions(row["baserow_token_id"], new_perms, scopes)
    except HTTPException:
        raise
    except Exception as e:
        raise upstream_error(e, "Could not update token permissions", "router_tokens.set_token_permissions")
    flag_failure = None
    if tables is None:
        try:
            _record_all_tables(tid, row_id, True,
                               "The token now reaches all tables, but tables added later will not be "
                               "added to it automatically. Save \"All tables\" again.")
        except HTTPException as e:
            flag_failure = e          # T2448: the key WAS widened in Baserow -- that is recorded either way
    audit.log_change("api_token.permissions", None, None,
                     {"name": row.get("name"),
                      "baserow_token_id": row.get("baserow_token_id"),
                      "permissions": new_perms,
                      "tables": tables,
                      **({"all_tables_flag": "not saved"} if flag_failure else {})},
                     current=current, source="tokens")
    if flag_failure is not None:
        raise flag_failure
    return {"ok": True, "permissions": new_perms, "tables": tables}


def _no_store(response: Response) -> None:
    """T2408: an answer carrying a plain key must not stay in a browser or proxy cache."""
    response.headers["Cache-Control"] = "no-store, private"
    response.headers["Pragma"] = "no-cache"


@router.get("/api/tokens/{row_id}/reveal")
def reveal_token(row_id: int, response: Response, current=Depends(get_current_user)):
    """Re-surface an existing token's key so the owner can copy it again WITHOUT
    rotating it -- rotation forces re-pasting the new key into every place that
    uses it (n8n credentials, scripts). Owner-only (real role, View-As ignored);
    the key is read live from Baserow and never cached by the panel. Scoped to the
    caller's tenant via the registry, so a tenant can only reveal its own token."""
    _no_store(response)
    tid = _require_owner(current)
    row = _registry_get(tid, row_id)
    if not row:
        raise HTTPException(404, "Token not found.")
    key = _token_key(row["baserow_token_id"])
    if not key:
        # Registered here but gone from Baserow (revoked out-of-band) -> tell the
        # client to rotate rather than silently handing back an empty secret.
        raise HTTPException(404, "Token key is no longer available in Baserow. Use Regenerate.")
    audit.log_change("api_token.reveal", None, None,
                     {"name": row.get("name"),
                      "baserow_token_id": row.get("baserow_token_id")},
                     current=current, source="tokens")
    return {"id": row["id"], "name": row.get("name"),
            "key": key, "host": _public_baserow_url()}


@router.post("/api/tokens")
def mint_token(response: Response, req: MintReq = MintReq(), current=Depends(get_current_user)):
    _no_store(response)
    tid = _require_owner(current)
    name = ((req.name or "").strip()[:80])
    if not name:
        raise HTTPException(422, "Token name is required.")
    # T251: MANY tokens per workspace (one per service), so the old one-token
    # guard (T97-S1) is gone. Names must be unique per tenant -- the name is the
    # token's identity in the panel AND the anchor for its attribution bot
    # (slug), so two tokens whose names differ only by punctuation are also
    # rejected (identical slugs).
    slug = baserow_identity.n8n_token_slug(name)
    for r in _registry_rows(tid):
        rn = (r.get("name") or "")
        if rn.strip().lower() == name.lower() or baserow_identity.n8n_token_slug(rn) == slug:
            raise HTTPException(409, "A token with this name already exists in this workspace.")
    wid = tenant_workspace_id(tid)
    if not wid:
        raise HTTPException(400, "This workspace has no Baserow workspace configured.")
    out = _mint(tid, name, int(wid), current)
    audit.log_change("api_token.mint", None, None,
                     {"name": name, "baserow_token_id": out["baserow_token_id"],
                      "workspace_id": int(wid)},
                     current=current, source="tokens")
    out.pop("baserow_token_id", None)   # internal id stays server-side
    return out


@router.delete("/api/tokens/{row_id}")
def revoke_token(row_id: int, current=Depends(get_current_user)):
    tid = _require_owner(current)
    row = _registry_get(tid, row_id)
    if not row:
        raise HTTPException(404, "Token not found.")
    _revoke_baserow(row["baserow_token_id"])
    _registry_delete(tid, row_id)
    # T251: retire the token's attribution bot (1:1 with slugged tokens; the
    # legacy shared bot is slug-less and deactivate_n8n_bot refuses to touch it).
    try:
        baserow_identity.deactivate_n8n_bot(
            tid, baserow_identity.n8n_token_slug(row.get("name")))
    except Exception as e:
        print(f"[TOKENS][T251] bot deactivation after revoke failed: {e}")
    audit.log_change("api_token.revoke", None, None,
                     {"name": row.get("name"),
                      "baserow_token_id": row.get("baserow_token_id")},
                     current=current, source="tokens")
    return {"ok": True}


@router.post("/api/tokens/{row_id}/regenerate")
def regenerate_token(row_id: int, response: Response, current=Depends(get_current_user)):
    _no_store(response)
    tid = _require_owner(current)
    row = _registry_get(tid, row_id)
    if not row:
        raise HTTPException(404, "Token not found.")
    name = row.get("name") or _DEFAULT_NAME
    wid = tenant_workspace_id(tid) or row.get("workspace_id")
    if not wid:
        raise HTTPException(400, "This workspace has no Baserow workspace configured.")
    # T249: carry the old token's permission toggles over to the fresh key --
    # rotation changes the SECRET, not the owner's chosen scope. T1085: the same
    # holds for the table narrowing, which travels in `old_scopes`. T2464: when they
    # will not read, nothing is touched and the old key stands -- a key limited to
    # one table used to come back reaching every table. (A key already gone from
    # Baserow reads as "no permissions", not as an error.)
    all_tables = _all_tables_flag(tid, row_id)   # T2434: rotation keeps "All tables"
    try:
        old_perms = baserow_identity.get_token_permissions(row["baserow_token_id"])
        old_scopes = baserow_identity.get_token_scopes(row["baserow_token_id"])
    except Exception:   # noqa: BLE001 -- psycopg2 / pool errors
        refuse_unreadable("router_tokens.regenerate_token", row_id=row_id)
    # Revoke old (resilient) + drop its registry row, then mint fresh.
    _revoke_baserow(row["baserow_token_id"])
    _registry_delete(tid, row_id)
    out = _mint(tid, name, int(wid), current, perms=old_perms, scopes=old_scopes,
                all_tables=bool(all_tables))
    audit.log_change("api_token.regenerate", None, None,
                     {"name": name, "old_baserow_token_id": row.get("baserow_token_id"),
                      "baserow_token_id": out["baserow_token_id"], "workspace_id": int(wid)},
                     current=current, source="tokens")
    out.pop("baserow_token_id", None)
    return out


# ── T2100: personal access tokens (PAT, T1840/T2072) -- list + one-click revoke ─
# the maintainer's condition for a NON-EXPIRING designer token was "revoke with one click
# in the panel"; until now revoke existed only as `edablo-pat revoke` on the
# server. Owner-only, session-only: these paths are on neither _ALLOW nor
# _ALLOW_DESIGNER, so a PAT presented here is refused 403 in deps before this
# code runs -- a token never lists or revokes tokens. Minting stays on the CLI.
def _pat_state(row: dict, account_ok: bool = True) -> str:
    from datetime import datetime, timezone
    if row.get("revoked_at"):
        return "revoked"
    exp = row.get("expires_at")
    if exp and exp <= datetime.now(timezone.utc):
        return "expired"
    # T2147 (attachment E K-1): a token whose ACCOUNT was deactivated (or must
    # reset its password) is refused on every request, yet the list said
    # "active" -- an owner checking after an offboarding saw a live credential.
    if not account_ok:
        return "account inactive"
    return "active"


def _pat_account_ok(tenant_id, login) -> bool:
    """Would a request with this login's token pass the account check right now?
    The same snapshot pat_principal_or_none reads. Unknown counts as not ok: the
    list must not call a credential active on a lookup that failed."""
    from . import personal_tokens as pt
    try:
        pu = pt._user_snapshot((login or "").strip().lower(), tenant_id)
    except Exception:
        swallow("router_tokens.pat_account_lookup", tenant=str(tenant_id))
        return False
    return bool(pu) and bool(pu.get("active")) and not pu.get("must_reset")


@router.get("/api/personal-tokens")
def list_personal_tokens(current=Depends(get_current_user)):
    from . import personal_tokens as pt
    tid = _require_owner(current)
    rows = pt.list_tokens(tid)
    ok = {login: _pat_account_ok(tid, login) for login in {r.get("login") for r in rows}}
    return {"tokens": [{**r, "state": _pat_state(r, ok.get(r.get("login"), False))} for r in rows]}


@router.delete("/api/personal-tokens/{token_id}")
def revoke_personal_token(token_id: str, current=Depends(get_current_user)):
    from . import personal_tokens as pt
    tid = _require_owner(current)
    if not pt.revoke(tid, token_id, _created_by(current) or "panel", source="panel"):
        # Unknown id, another tenant's token, or already revoked: one answer.
        raise HTTPException(404, "Token not found or already revoked.")
    return {"ok": True}
