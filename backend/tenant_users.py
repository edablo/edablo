# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/tenant_users.py — tenant identity / user store (T81 S6 split)
# Relocated 1:1 from tenant_manager.py: the tenant_users_table fork-point (the
# SINGLE place deciding per-tenant users table vs the legacy shared 850), the
# per-tenant auth reads (get_tenant_user / get_panel_user / get_platform_user),
# user-management reads (list/get/count), bcrypt helpers, the panel.user_secrets
# credential store (passwords + one-time invite tokens live OUT of any
# token-reachable Baserow table) and the T56 role parsing.
# tenant_manager re-exports everything here, so importers are unchanged.
# Cycle safety: the only dependency on tenant_manager (get_tenant, for the
# registry lookup) is LATE-IMPORTED inside function bodies — this module has no
# top-level tenant_manager import, so load order can never deadlock.

from contextlib import contextmanager
from contextvars import ContextVar
import time
import bcrypt
from psycopg2.errors import UndefinedTable
from .pg import pg_connect, PgError
from .observability.swallow import swallow

from .roles_pool import ROLE_POOL as _POOL, pool_index as _pool_index  # T65 opaque slots
from fastapi import HTTPException   # T1300: pg_connect raises it on an exhausted pool
# Floor for empty/garbage stored roles. Behaviour-preserving: the legacy floor was
# "technik" (least privilege) and the T65 migration maps technik -> role1, so the
# floor stays mechanically identical. Revisit if a true deny-by-absence is wanted.
_FLOOR_ROLE = "role1"


# ── platform_users (T54-S2c): operator identity, control plane (app 271) ──────
# Independent of tenants; powers operator login + cross-tenant "enter as dev"
# (T54-S4). Created + seeded by scripts/t54_s2c_edablo_control_plane.py; auth
# against it is wired in S4 (the seeded operator carries an empty password_hash
# until then -> fail-closed). Exposed as constants now so S4 has a single anchor.
# T2340: ids come from control_plane. On our servers these are 936 / 850 and the
# field ids they always were. A self-hosted installation (EDABLO_MODE=single) has
# NEITHER table -- both are legacy -- so every name below resolves to
# `database_table_0` / `field_0` there: a read of it fails (and the readers below
# already answer None on failure) instead of landing on whatever table 850 is in
# that customer's Baserow.
from . import control_plane as _cp
_PLATFORM_USERS_TBL = _cp.table("platform_users")
_PU_EMAIL, _PU_HASH, _PU_NAME, _PU_ACTIVE, _PU_DEVELOPER = tuple(
    _cp.field("platform_users", k) for k in ("email", "password_hash", "name", "active", "developer"))
_U_TBL = _cp.table("panel_users")       # panel_users (legacy shared master base)
_U_EMAIL, _U_HASH, _U_TENANT, _U_ROLE, _U_NAME, _U_ACTIVE = tuple(
    _cp.field("panel_users", k) for k in ("email", "password_hash", "tenant_id", "role", "name", "active"))
_U_AVATAR = _cp.field("panel_users", "avatar")          # file field: user avatar (DB-stored, served via /api/file proxy)
_U_MUST_RESET = _cp.field("panel_users", "must_reset")  # boolean: force password change on next login
_U_INVITE = _cp.field("panel_users", "invite")          # text: active one-time invite/reset token (shared master base)
_U_INVITE_EXP = _cp.field("panel_users", "invite_exp")  # number: invite token expiry (epoch seconds)
_U_LAST_LOGIN = _cp.field("panel_users", "last_login")  # number: last successful login (epoch seconds)
_U_LAST_IP = _cp.field("panel_users", "last_ip")        # text: client IP of the last successful login

# Numeric id of the shared master panel_users table (the Baserow REST rows API
# needs the int, not the PG table name). Single source -> derived, no magic id.
_U_TBL_ID = int(_U_TBL.rsplit("_", 1)[1])


def _pg():
    # Mirrors tenant_manager._pg (kept local to avoid a top-level import cycle).
    return pg_connect(connect_timeout=5)


class UserStoreUnavailable(Exception):
    """T2605: the user store could not be read. Raised only inside sign_in_reads()."""


_SIGN_IN_READ: ContextVar[bool] = ContextVar("sign_in_read", default=False)


@contextmanager
def sign_in_reads():
    """T2605: inside this block a database error in the user readers below is raised as
    UserStoreUnavailable. Everywhere else they keep answering None / {}, which their
    other callers rely on; a sign-in would read that as a wrong password."""
    mark = _SIGN_IN_READ.set(True)
    try:
        yield
    finally:
        _SIGN_IN_READ.reset(mark)


def _not_read(exc, where, instead):
    """What a reader answers after a database error: `instead`, or the error itself
    while somebody is signing in."""
    if _SIGN_IN_READ.get():
        swallow(where, error=type(exc).__name__)
        raise UserStoreUnavailable(where) from exc
    return instead


@contextmanager
def _pg_cursor(commit=False):
    """A cursor whose connection goes back to the pool however the block ends.
    T2432: these reads used to be `conn = _pg(); ...; conn.close()` in straight
    line, so any SQL error between the two (a dropped column, a timeout) left the
    connection checked out for good -- and they run on every login and /me."""
    conn = _pg()
    try:
        with conn.cursor() as cur:
            yield cur
        if commit:
            conn.commit()
    finally:
        conn.close()


def _clamp_role(role: str) -> str:
    r = (role or "").strip().lower()
    return r if r in _POOL else _FLOOR_ROLE   # floor on typo/unknown (T65)


def _parse_roles(raw) -> list[str]:
    """Parse the stored role value (T56 composable roles) into a clamped,
    canonically-ordered list. Accepts a JSON array '["role2","role4"]', a CSV
    'role2,role4', or a legacy scalar 'role1'. Unknown roles dropped; empty ->
    [_FLOOR_ROLE] (matches the legacy _clamp_role default). Mirrors
    permissions.coerce_roles (stored list vs request-time set)."""
    parts: list = []
    if isinstance(raw, (list, tuple)):
        parts = [str(x) for x in raw]
    elif isinstance(raw, str):
        st = raw.strip()
        if st.startswith('['):
            try:
                import json as _j
                arr = _j.loads(st)
                if isinstance(arr, list):
                    parts = [str(x) for x in arr]
            except Exception:
                parts = []
        if not parts:
            parts = st.split(',')
    clamped: list = []
    seen: set = set()
    for p in parts:
        r = (p or "").strip().lower()
        if r in _POOL and r not in seen:
            seen.add(r)
            clamped.append(r)
    clamped.sort(key=_pool_index)
    return clamped or [_FLOOR_ROLE]


def _primary_role(roles: list) -> str:
    """Backward-compat single role from a role list: 'owner' if held, else a
    representative non-owner slot (stable via pool order; cosmetic, NOT rank)."""
    if not roles:
        return _FLOOR_ROLE
    if "owner" in roles:
        return "owner"
    return sorted(roles, key=_pool_index)[-1]


def record_login(email: str, ip: str = "", tenant_id: str | None = None) -> None:
    """Best-effort stamp of last_login (now) + last_ip on a user's row. Called on
    every successful login. Never raises -- a login must not fail if this write
    does. When tenant_id resolves to a per-tenant users table (T54-S2a) the stamp
    lands there (row + columns resolved by canonical field name); otherwise it
    falls back to the shared master panel_users (850) for not-yet-migrated tenants."""
    from .tenant_manager import get_tenant
    em = (email or "").strip().lower()
    if not em:
        return
    tkey = (tenant_id or "").strip().lower()
    try:
        users_tid = (get_tenant(tkey) or {}).get("users_table_id") if tkey else None
        if users_tid:
            fmap = _tenant_user_fieldmap(int(users_tid))
            if fmap and fmap.get("email"):
                with _pg_cursor() as cur:
                    cur.execute(
                        f"SELECT id FROM database_table_{int(users_tid)} "
                        f"WHERE NOT trashed AND lower({fmap['email']}) = %s LIMIT 1", (em,))
                    r = cur.fetchone()
                if not r:
                    return
                patch = {}
                if fmap.get("last_login"):
                    patch[fmap["last_login"]] = int(time.time())
                if fmap.get("last_ip"):
                    patch[fmap["last_ip"]] = (ip or "")[:64]
                if patch:
                    from .baserow_admin import _br_j
                    _br_j(f"/api/database/rows/table/{int(users_tid)}/{r[0]}/", "PATCH", patch)
                return
        # not migrated -> shared master base panel_users (850)
        with _pg_cursor() as cur:
            cur.execute(
                f"SELECT id FROM {_U_TBL} WHERE NOT trashed AND lower({_U_EMAIL}) = %s LIMIT 1",
                (em,))
            r = cur.fetchone()
        if not r:
            return
        from .baserow_admin import _br_j
        _br_j(f"/api/database/rows/table/{_U_TBL_ID}/{r[0]}/", "PATCH",
              {_U_LAST_LOGIN: int(time.time()), _U_LAST_IP: (ip or "")[:64]})
    except Exception:
        pass


def get_panel_user(email: str) -> dict | None:
    """Look up a tenant user in the master base by email (case-insensitive).
    Returns {email, password_hash, tenant_id, role, name, active} for an ACTIVE
    user, else None. Northwind users come from config.py USERS (tenant_auth handles
    that), so this is purely the non-northwind path."""
    key = (email or "").strip().lower()
    if not key:
        return None
    try:
        with _pg_cursor() as cur:
            cur.execute(
                f'SELECT {_U_EMAIL}, {_U_HASH}, {_U_TENANT}, {_U_ROLE}, {_U_NAME}, {_U_ACTIVE}, {_U_MUST_RESET} '
                f'FROM {_U_TBL} WHERE NOT trashed AND lower({_U_EMAIL}) = %s LIMIT 1',
                (key,))
            row = cur.fetchone()
    except Exception as e:
        return _not_read(e, "tenant_users.get_panel_user", None)
    if not row:
        return None
    em, ph, tid, role, name, active, must_reset = row
    # NOTE: returns inactive users too — callers check ["active"] themselves.
    # This lets tenant_login distinguish "wrong password" from "deactivated account".
    _roles = _parse_roles(role)
    return {
        "email":         (em or "").strip().lower(),
        "password_hash": ph or "",
        "tenant_id":     (tid or "").strip().lower(),
        "role":          _primary_role(_roles),   # backward-compat single role
        "roles":         _roles,                  # T56 composable role set (list)
        "name":          name or em,
        "active":        bool(active),
        "must_reset":    bool(must_reset),
    }


# ── T54-S4: platform-operator identity (control plane) ───────────
# The operator (the maintainer) is NOT a tenant user: it lives in the EDABLO control-plane
# `platform_users` table (936), independent of any tenant. Powers operator login
# + cross-tenant "enter as dev". AUTHZ is the dedicated `developer` flag, NOT a
# T56 role-tag (role tags = data visibility within a tenant; `developer` = who may
# enter a workspace as a builder — orthogonal, complementary flags).
def get_platform_user(email: str) -> dict | None:
    """Operator lookup in the control-plane platform_users table (936) by email
    (case-insensitive). Returns {email, password_hash, name, active, developer}
    for the row (ACTIVE *and* INACTIVE — the caller checks), else None. PG-direct
    (master-base reads bypass the REST token, like get_panel_user). The seeded
    operator carries an empty password_hash until scripts/t54_s4_set_operator_password
    runs -> verify_password() fails closed on it."""
    key = (email or "").strip().lower()
    if not key:
        return None
    try:
        with _pg_cursor() as cur:
            cur.execute(
                f"SELECT id, {_PU_EMAIL}, {_PU_NAME}, {_PU_ACTIVE}, {_PU_DEVELOPER} "
                f"FROM {_PLATFORM_USERS_TBL} WHERE NOT trashed AND lower({_PU_EMAIL}) = %s LIMIT 1",
                (key,))
            row = cur.fetchone()
    except Exception:
        return None
    if not row:
        return None
    rid, em, name, active, dev = row
    # The operator's password_hash lives OUT of platform_users, in panel.user_secrets
    # under the reserved key (see _PLATFORM_SECRET_KEY) -- so not even a Baserow token
    # minted under the operator's own account can read it. A platform_users column,
    # if not yet dropped, is only a transition fallback.
    ph = (get_user_secret(_PLATFORM_SECRET_KEY, rid).get("password_hash")
          or _legacy_platform_hash(rid))
    return {
        "email":         (em or "").strip().lower(),
        "password_hash": ph or "",
        "name":          name or em,
        "active":        bool(active),
        "developer":     bool(dev),
    }


# ── T54-S2a: per-tenant users table (auth path) ──────────────────
# Each tenant authenticates against the `users` table inside its OWN Baserow app
# (the app IS the tenant; no tenant column). The registry's users_table_id points
# at it. Columns resolve by canonical NAME because every tenant's table has its
# own field_ids. northwind -> table 934; tenants not yet migrated fall back to the
# shared master panel_users (850), scoped to the requested tenant.
_USERS_CANON = ("email", "password_hash", "role", "name", "active",
                "avatar", "must_reset", "invite", "invite_exp",
                "last_login", "last_ip", "designer", "developer")

# Display name for the per-tenant identity table. Deliberately namespaced and
# underscore-prefixed: (a) a client cannot realistically collide with it by
# creating an ordinary table (no one names a table "__edablo_users" by accident),
# and (b) it reads unmistakably as a system table in Baserow's own UI. The panel
# NEVER resolves this table by name -- the registry's users_table_id (an ID) is
# the only handle (see tenant_identity_table_id); the name is cosmetic + a
# defence-in-depth backstop. Renaming it is safe (nothing greps the table name).
IDENTITY_TABLE_NAME = "__edablo_users"

# T977: tables the PANEL ITSELF creates for its own machinery inside real tenant
# apps -- hidden from every user-facing table list (Raw Data, widget pickers,
# Automations, Webhooks). Matched by EXACT name: a leading underscore is NOT a
# system marker, because a client may legitimately name a table "_scratch" and
# must keep seeing it. Only the names listed here disappear.
#   _smoke_test -- post-deploy Playwright smoke fixture (T120,
#   backend/scripts/smoke/ensure-smoke-table.py), living in the northwind app.
# Unlike the identity table (hidden because it fronts credentials) this exclusion
# is COSMETIC, not a security boundary: the smoke run opts back in with
# ?include_system=1 on /api/baserow/tables, which reveals ONLY these names and NEVER
# the identity table. Keep this set tiny -- it is a list of OUR fixtures, not a
# general "hide tables" feature.
INTERNAL_TABLE_NAMES = frozenset({"_smoke_test"})


def is_internal_table_name(name) -> bool:
    """True for a panel-internal fixture table (INTERNAL_TABLE_NAMES) that must
    not appear in user-facing table lists. Exact-name match, never a prefix rule.
    SINGLE source for that exclusion: /api/raw/tables and /api/baserow/tables both
    filter on this helper."""
    return isinstance(name, str) and name in INTERNAL_TABLE_NAMES


def tenant_identity_table_id(tenant_id: str):
    """Baserow table id of this tenant's identity ('users') table, per the
    registry's users_table_id, or None when the tenant has no registered identity
    table. This is a SYSTEM table and must be excluded from EVERY table picker
    (widget data source, linked-record target, master-detail, ...) -- this helper
    is the SINGLE source for that exclusion (both /api/raw/tables and
    /api/baserow/tables filter on it). Returns int|None."""
    from .tenant_manager import get_tenant
    raw = (get_tenant(tenant_id) or {}).get("users_table_id")
    try:
        return int(raw) if raw not in (None, "") else None
    except (TypeError, ValueError):
        return None


# Canonical schema for provisioning a NEW tenant `users` table (T54-S3). email is
# the primary text field (Baserow creates a primary, we rename it); the rest are
# created in this order. Names match _USERS_CANON (the auth/mgmt resolver); types
# match the original master panel_users (850). Single source ->
# router_provision._create_users_table builds the table from this.
# NOTE: credentials live OUT of this table. password_hash + invite + invite_exp
# moved to panel.user_secrets (PG meta schema), unreachable by any Baserow
# database token a tenant might mint (e.g. for n8n). NEW tenants therefore never
# get those columns; secrets are keyed (tenant_id, user_row_id). Roster / display
# fields (incl. must_reset -- a non-sensitive flag) stay in-table.
USER_TABLE_FIELD_SPEC = [
    ("email",         {"type": "text"}),     # primary
    ("role",          {"type": "text"}),
    ("name",          {"type": "text"}),
    ("active",        {"type": "boolean"}),
    ("avatar",        {"type": "file"}),
    ("must_reset",    {"type": "boolean"}),
    ("last_login",    {"type": "number", "number_decimal_places": 0, "number_negative": False}),
    ("last_ip",       {"type": "text"}),
    ("designer",      {"type": "boolean"}),   # T63: interface-design capability
    ("developer",     {"type": "boolean"}),   # T63: code/deploy capability (active only in the dev tenant)
]
_USERS_FMAP_CACHE: dict = {}        # users_table_id -> (exp_epoch, {canon: "field_<id>"})
_USERS_FMAP_TTL = 300.0


def _tenant_user_fieldmap(users_table_id: int):
    """Resolve {canonical_name -> 'field_<id>'} for a tenant's users table by
    matching field NAMES (each tenant table has distinct field_ids). Cached 300s,
    mirroring the schema cache. Returns None when the table is missing or not a
    valid users table (email + password_hash + active are mandatory)."""
    now = time.time()
    c = _USERS_FMAP_CACHE.get(users_table_id)
    if c and now < c[0]:
        return c[1]
    try:
        with _pg_cursor() as cur:
            cur.execute(
                "SELECT id, name FROM database_field "
                "WHERE table_id = %s AND trashed = false", (users_table_id,))
            rows = cur.fetchall()
    except Exception as e:
        return _not_read(e, "tenant_users._tenant_user_fieldmap", None)
    by_name = {(n or "").strip().lower(): fid for fid, n in rows}
    fmap = {canon: "field_%s" % by_name[canon]
            for canon in _USERS_CANON if canon in by_name}
    # password_hash is no longer a mandatory in-table column: it moved OUT of the
    # tenant's in-app users table into panel.user_secrets (see set/get_user_secret),
    # which no Baserow token can reach. A valid users table needs only email +
    # active; password_hash / invite are still resolved IFF the column is present
    # (legacy 850, or a migrated table whose columns are not yet dropped) so the
    # transition fallback in _read_tenant_user / invite_tokens.peek keeps working.
    if not all(k in fmap for k in ("email", "active")):
        return None
    _USERS_FMAP_CACHE[users_table_id] = (now + _USERS_FMAP_TTL, fmap)
    return fmap


def _read_tenant_user(users_table_id: int, email_key: str, tenant_key: str):
    """Read one user from a tenant's users table by email (case-insensitive),
    ACTIVE or INACTIVE (caller checks). Same dict shape as get_panel_user, else
    None on miss/failure."""
    fmap = _tenant_user_fieldmap(users_table_id)
    if not fmap:
        return None
    want = [c for c in ("email", "password_hash", "role", "name",
                        "active", "must_reset", "designer", "developer") if c in fmap]
    sel = "id" + "".join(", " + fmap[c] for c in want)
    try:
        with _pg_cursor() as cur:
            cur.execute(
                f"SELECT {sel} FROM database_table_{users_table_id} "
                f"WHERE NOT trashed AND lower({fmap['email']}) = %s LIMIT 1",
                (email_key,))
            row = cur.fetchone()
    except Exception as e:
        return _not_read(e, "tenant_users._read_tenant_user", None)
    if not row:
        if _SIGN_IN_READ.get():
            # T2605: the same reads for an address nobody has, so an unreadable secret
            # store gives both the same answer.
            get_user_secret(tenant_key, 0)
        return None
    rid = int(row[0])
    data = dict(zip(want, row[1:]))
    # password_hash lives OUT of the in-app users table (panel.user_secrets),
    # invisible to any Baserow token. Read it from the store; an in-table column,
    # if still present (legacy / not-yet-dropped table), is only a fallback.
    _sec = get_user_secret(tenant_key, rid)
    _ph = _sec.get("password_hash") or data.get("password_hash") or ""
    _roles = _parse_roles(data.get("role"))
    return {
        "id":            rid,   # row id in the tenant's users table (T33: keys panel.user_totp)
        "email":         (data.get("email") or "").strip().lower(),
        "password_hash": _ph,
        "tenant_id":     tenant_key,
        "role":          _primary_role(_roles),
        "roles":         _roles,
        "name":          data.get("name") or data.get("email"),
        "active":        bool(data.get("active")) if "active" in data else True,
        "must_reset":    bool(data.get("must_reset")),
        "designer":      bool(data.get("designer")),
        "developer":     bool(data.get("developer")),
    }


def get_tenant_user(email: str, tenant_id: str) -> dict | None:
    """Auth lookup of a user WITHIN a tenant (T54-S2a). Reads the tenant's own
    users table (resolved via the registry's users_table_id); falls back to the
    shared master panel_users (850) only for tenants not yet migrated, scoped to
    the requested tenant. tenant_id is authoritative -- the host decides it, never
    the user row. Returns the get_panel_user shape (incl. password_hash + active;
    callers check active themselves) or None."""
    from .tenant_manager import get_tenant
    key = (email or "").strip().lower()
    tkey = (tenant_id or "").strip().lower()
    if not key or not tkey:
        return None
    t = get_tenant(tkey)
    if not t:
        return None
    users_tid = t.get("users_table_id")
    if users_tid:
        # migrated tenant: its app users table is authoritative -- do NOT fall
        # through to 850 on a miss (that would cross tenant identities).
        return _read_tenant_user(int(users_tid), key, tkey)
    # not yet migrated: shared master base, scoped to this tenant
    pu = get_panel_user(key)
    if pu and (pu.get("tenant_id") or "") == tkey:
        return pu
    return None


# Canonical-name -> field-id map for the shared master panel_users (850). Lets the
# 850 fallback expose the SAME interface as a per-tenant users table (which is
# resolved by _tenant_user_fieldmap). The 'tenant' key is UNIQUE to 850: per-tenant
# tables have no tenant column (the app IS the tenant). Callers therefore add a
# `lower(fmap['tenant'])=tenant` scope iff 'tenant' is present in the returned map.
_LEGACY_USER_FMAP = {
    "email": _U_EMAIL, "password_hash": _U_HASH, "role": _U_ROLE,
    "name": _U_NAME, "active": _U_ACTIVE, "avatar": _U_AVATAR,
    "must_reset": _U_MUST_RESET, "invite": _U_INVITE, "invite_exp": _U_INVITE_EXP,
    "last_login": _U_LAST_LOGIN, "last_ip": _U_LAST_IP, "tenant": _U_TENANT,
}


def tenant_users_table(tenant_id: str):
    """T54-S3 -- the SINGLE fork point for a tenant's identity store. Returns
    (table_id, {canonical_name: 'field_<id>'}) describing where that tenant's
    users live:
      * migrated tenant       -> (users_table_id, per-tenant fieldmap)  [no 'tenant' key]
      * not-yet-migrated tenant-> (850, _LEGACY_USER_FMAP)              [has 'tenant' key]
      * unknown / misconfigured-> (None, None)
    A caller scopes the shared 850 table by adding `lower(fmap['tenant'])=tenant`
    IFF 'tenant' is in fmap; a per-tenant table needs no such filter. ALL
    management / invite / avatar reads+writes route through this, so the
    850-vs-own-table choice exists in exactly one place (no scattered forks).
    Cached via get_tenant (60s) + _tenant_user_fieldmap (300s)."""
    from .tenant_manager import get_tenant
    t = get_tenant(tenant_id)
    if not t:
        return None, None
    users_tid = t.get("users_table_id")
    if users_tid:
        fmap = _tenant_user_fieldmap(int(users_tid))
        if fmap:
            return int(users_tid), fmap
        return None, None            # pointer set but table invalid -> fail closed
    return _U_TBL_ID, dict(_LEGACY_USER_FMAP)


def list_tenant_users(tenant_id: str) -> list[dict]:
    """All non-trashed users of a tenant, ACTIVE *and* INACTIVE, each
    {row_id, email, name, role, active, avatarUrl} -- NO password hash. PG-direct read
    (master-base reads bypass the REST token, like the rest of this module).
    Owner-side user management (T13): the list must include deactivated users so
    they can be reactivated. Returns [] on any failure or for an empty tenant."""
    import json as _json
    from urllib.parse import quote as _q

    def _avatar(raw) -> str | None:
        try:
            files = _json.loads(raw) if isinstance(raw, str) else raw
            if not isinstance(files, list) or not files:
                return None
            f = files[0]
            name = f.get("name") or f.get("visible_name")
            if not name:
                return None
            ct = f.get("mime_type") or "image/jpeg"
            url = f"/api/file?name={_q(name)}&inline=true&mime_type={_q(ct)}"
            try:
                from .file_tokens import sig_query as _sig_q
                url += _sig_q(name, key)            # T137 S1 (key = tenant id)
            except Exception:
                pass
            return url
        except Exception:
            return None

    key = (tenant_id or "").strip().lower()
    if not key:
        return []
    # T54-S3: read from the tenant's own users table (or the shared 850 fallback).
    tid, fmap = tenant_users_table(key)
    if not tid or not fmap or not fmap.get("email"):
        return []
    e = fmap["email"]
    name_c   = fmap.get("name")       or "NULL"
    role_c   = fmap.get("role")       or "NULL"
    active_c = fmap.get("active")     or "true"
    av_c     = fmap.get("avatar")     or "NULL"
    ll_c     = fmap.get("last_login") or "NULL"
    ip_c     = fmap.get("last_ip")    or "NULL"
    des_c    = fmap.get("designer")   or "false"   # T63 capability columns (may be absent on legacy tables)
    dev_c    = fmap.get("developer")  or "false"
    # T2713: invited and never signed in. A password reset sets must_reset too, but on an
    # account that has signed in. Without both columns nobody can be told apart: false.
    new_c = (f"({fmap['must_reset']} IS TRUE AND {fmap['last_login']} IS NULL)"
             if fmap.get("must_reset") and fmap.get("last_login") else "false")
    where = "NOT trashed"
    args: list = []
    if "tenant" in fmap:                       # shared 850 -> scope to this tenant
        where += f" AND lower({fmap['tenant']}) = %s"
        args.append(key)
    out: list[dict] = []
    try:
        with _pg_cursor() as cur:
            cur.execute(
                f"SELECT id, {e}, {name_c}, {role_c}, {active_c}, {av_c}, {ll_c}, {ip_c}, {des_c}, {dev_c}, {new_c} "
                f"FROM database_table_{tid} WHERE {where} "
                f"ORDER BY lower({e}) ASC", args)
            for rid, em, name, role, active, av, last_login, last_ip, designer, developer, invited in cur.fetchall():
                _roles = _parse_roles(role)
                out.append({
                    "row_id":    int(rid),
                    "email":     (em or "").strip().lower(),
                    "name":      name or em or "",
                    "role":      _primary_role(_roles),   # backward-compat single role
                    "roles":     _roles,                  # T56 composable role set (list)
                    "active":    bool(active),
                    "avatarUrl": _avatar(av),
                    "lastLogin": int(last_login) if last_login is not None else None,
                    "lastIp":    last_ip or None,
                    "designer":  bool(designer),          # T63 capability flags
                    "developer": bool(developer),
                    "neverSignedIn": bool(invited),       # T2713
                })
    except Exception:
        return []
    return out


def get_user_record(email: str, tenant_id: str) -> dict | None:
    """Single user by email WITHIN a tenant (case-insensitive), ACTIVE OR
    INACTIVE, with the Baserow row id. Returns {row_id, email, tenant_id, role,
    roles, active, designer, developer} -- NO hash -- or None. Management lookup (T13): resolves
    deactivated users (so they can be reactivated) and carries the row id for a
    direct PATCH. T54-S3: reads the tenant's OWN users table (tenant_users_table);
    tenant_id is authoritative (the caller's tenant) because email is no longer
    globally unique -- two tenants may share an email as different people."""
    key = (email or "").strip().lower()
    tkey = (tenant_id or "").strip().lower()
    if not key or not tkey:
        return None
    tid, fmap = tenant_users_table(tkey)
    if not tid or not fmap or not fmap.get("email"):
        return None
    e = fmap["email"]
    role_c   = fmap.get("role")   or "NULL"
    active_c = fmap.get("active") or "true"
    des_c    = fmap.get("designer")  or "false"
    dev_c    = fmap.get("developer") or "false"
    where = f"NOT trashed AND lower({e}) = %s"
    args: list = [key]
    if "tenant" in fmap:                       # shared 850 -> scope to this tenant
        where += f" AND lower({fmap['tenant']}) = %s"
        args.append(tkey)
    try:
        with _pg_cursor() as cur:
            cur.execute(
                f"SELECT id, {e}, {role_c}, {active_c}, {des_c}, {dev_c} "
                f"FROM database_table_{tid} WHERE {where} LIMIT 1", args)
            row = cur.fetchone()
    except Exception:
        return None
    if not row:
        return None
    rid, em, role, active, designer, developer = row
    _roles = _parse_roles(role)
    return {
        "row_id": int(rid),
        "email": (em or "").strip().lower(),
        "tenant_id": tkey,
        "role": _primary_role(_roles),   # backward-compat single role
        "roles": _roles,                 # T56 composable role set (list)
        "active": bool(active),
        "designer": bool(designer),      # T2713: such an account sees all data (identity_proof)
        "developer": bool(developer),
    }


def has_owner_role(rec) -> bool:
    """T2412: 'owner' among a user record's roles. rec["role"] is the LAST slot
    only, so an owner who also held another role slipped past the last-owner
    guard of delete and deactivate (update_user_role already read `roles`)."""
    roles = rec.get("roles") or ([rec["role"]] if rec.get("role") else [])
    return "owner" in roles


def count_active_owners(tenant_id: str) -> int:
    """Number of ACTIVE owner-role users in a tenant. Used to block removing the
    last owner (deactivate or demote) -- self-lockout guard (T13). Returns the
    real count, or -1 if the read fails / the store is unknown: callers treat a
    non-positive result (<=1, including the -1 'unknown') as 'do not remove this
    owner', so a transient PG error can never strand a tenant without an owner.
    T54-S3: counts in the tenant's own users table (tenant_users_table)."""
    key = (tenant_id or "").strip().lower()
    if not key:
        return 0
    tid, fmap = tenant_users_table(key)
    if not tid or not fmap:
        return -1                              # unknown store -> caller refuses removal
    role_c = fmap.get("role")
    if not role_c:
        return 0                               # no role column -> no owners resolvable
    active_c = fmap.get("active")
    where = "NOT trashed"
    args: list = []
    if active_c:
        where += f" AND {active_c} = true"
    if "tenant" in fmap:                       # shared 850 -> scope to this tenant
        where += f" AND lower({fmap['tenant']}) = %s"
        args.append(key)
    try:
        with _pg_cursor() as cur:
            # T56: a role may be stored as a CSV/JSON set (e.g. 'biuro,owner'), so a
            # SQL '= owner' match would miss multi-role owners. Fetch + parse in
            # Python (tenant user sets are small) -> storage-format agnostic.
            cur.execute(
                f"SELECT {role_c} FROM database_table_{tid} WHERE {where}", args)
            n = sum(1 for (r,) in cur.fetchall() if "owner" in _parse_roles(r))
        return int(n)
    except Exception:
        swallow("tenant_users.count_active_owners", tenant=tenant_id)   # T1300: the refusal is visible, its cause was not
        return -1   # unknown -> caller refuses the removal (fail-safe)


def verify_password(plain: str, hashed: str) -> bool:
    """bcrypt verify. False on any malformed input/hash (never raises)."""
    try:
        return bcrypt.checkpw((plain or "").encode(), (hashed or "").encode())
    except Exception:
        return False


def hash_password(plain: str) -> str:
    """bcrypt hash for provisioning (Slice 4). Replaces the dead SHA-256."""
    return bcrypt.hashpw((plain or "").encode(), bcrypt.gensalt()).decode()


# ── per-tenant secret store ──────────────────────────────────────────────────
# Credentials (bcrypt password_hash + the one-time invite/reset token) live HERE,
# in a PG meta-schema table -- NOT in the tenant's in-app `users` table. A tenant
# may mint a Baserow database token (e.g. to drive n8n); such a token can read
# EVERY table in its app, including the users table, row-JSON and all (Baserow
# token scoping is per-table, never per-field). Roster fields there are the
# tenant's own org data (acceptable to expose), but credentials must never be
# reachable that way -- the invite token especially is directly usable for account
# takeover while unexpired. panel.* tables are addressable ONLY by this backend via
# pg.py (no Baserow REST/token path), so moving secrets here closes the exposure.
# Keyed (tenant_id, user_row_id); row_id is stable across an email rename. The
# dormant legacy master path (panel_users 850, app 257) keeps its own columns:
# app 257 is never handed to a tenant as a token, so it is not exposed.
_SECRETS_TBL = "panel.user_secrets"
_SECRET_UNSET = object()


def _ensure_user_secrets_table():
    """Idempotently create panel.user_secrets (+ invite lookup index). Cheap to
    call before a write; never called on the read path."""
    conn = _pg()
    try:
        with conn.cursor() as cur:
            cur.execute("CREATE SCHEMA IF NOT EXISTS panel")
            cur.execute(
                "CREATE TABLE IF NOT EXISTS panel.user_secrets ("
                "  tenant_id     text   NOT NULL,"
                "  user_row_id   bigint NOT NULL,"
                "  password_hash text,"
                "  invite        text,"
                "  invite_exp    bigint,"
                "  updated_on    timestamptz NOT NULL DEFAULT now(),"
                "  PRIMARY KEY (tenant_id, user_row_id))")
            cur.execute(
                "CREATE INDEX IF NOT EXISTS user_secrets_invite_idx "
                "ON panel.user_secrets (invite) WHERE invite IS NOT NULL")
        conn.commit()
    finally:
        conn.close()


def set_user_secret(tenant_id, row_id, *, password_hash=_SECRET_UNSET,
                    invite=_SECRET_UNSET, invite_exp=_SECRET_UNSET):
    """Upsert credential fields for (tenant_id, row_id). Only the fields you pass
    are written; the rest are preserved. PG-direct (panel.* never sees a token).
    T2674: a new password ends the open invite/reset link in the same statement (a link
    without an expiry opens nothing, see invite_tokens._MATCH)."""
    cols, vals = [], []
    if password_hash is not _SECRET_UNSET:
        cols.append("password_hash"); vals.append(password_hash)
        invite = None if invite is _SECRET_UNSET else invite
        invite_exp = None if invite_exp is _SECRET_UNSET else invite_exp
    if invite is not _SECRET_UNSET:
        cols.append("invite"); vals.append(invite)
    if invite_exp is not _SECRET_UNSET:
        cols.append("invite_exp"); vals.append(invite_exp)
    if not cols:
        return
    tkey = (tenant_id or "").strip().lower()
    _ensure_user_secrets_table()
    col_list = ", ".join(["tenant_id", "user_row_id"] + cols)
    placeholders = ", ".join(["%s"] * (2 + len(cols)))
    set_clause = ", ".join(f"{c} = EXCLUDED.{c}" for c in cols)
    conn = _pg()
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"INSERT INTO panel.user_secrets ({col_list}) VALUES ({placeholders}) "
                f"ON CONFLICT (tenant_id, user_row_id) DO UPDATE SET "
                f"{set_clause}, updated_on = now()",
                [tkey, int(row_id)] + vals)
        conn.commit()
    finally:
        conn.close()


def get_user_secret(tenant_id, row_id) -> dict:
    """{password_hash, invite, invite_exp} for (tenant_id, row_id), or {} on miss /
    any failure (incl. the table not existing yet -- callers then fall back to a
    still-present in-table column during the migration window)."""
    tkey = (tenant_id or "").strip().lower()
    try:
        with _pg_cursor() as cur:
            cur.execute(
                "SELECT password_hash, invite, invite_exp FROM panel.user_secrets "
                "WHERE tenant_id = %s AND user_row_id = %s LIMIT 1",
                (tkey, int(row_id)))
            r = cur.fetchone()
    except UndefinedTable:
        return {}
    except Exception as e:
        return _not_read(e, "tenant_users.get_user_secret", {})
    if not r:
        return {}
    return {"password_hash": r[0] or "", "invite": r[1], "invite_exp": r[2]}


def find_user_by_invite(tenant_id, token):
    """(user_row_id, invite_exp) for a token in panel.user_secrets, or (None, None)
    on miss / failure. Expiry is checked by the caller."""
    tkey = (tenant_id or "").strip().lower()
    try:
        with _pg_cursor() as cur:
            cur.execute(
                "SELECT user_row_id, invite_exp FROM panel.user_secrets "
                "WHERE tenant_id = %s AND invite = %s LIMIT 1", (tkey, token))
            r = cur.fetchone()
    except (PgError, HTTPException, RuntimeError, OSError):
        # T1300: (None, None) means "no such invite" to the caller -- an outage
        # must not read as an expired link without a trace.
        swallow("tenant_users.find_user_by_invite", tenant=tkey)
        return None, None
    if not r:
        return None, None
    return int(r[0]), r[1]


def delete_user_secret(tenant_id, row_id):
    """Remove a user's stored credentials (called when the user row is deleted).
    Best-effort -- an orphan secret is harmless (unreachable), but we clean up.
    T33: the user's TOTP row (panel.user_totp) is torn down here too — this is
    the single credentials-teardown point for a deleted user."""
    tkey = (tenant_id or "").strip().lower()
    try:
        with _pg_cursor(commit=True) as cur:
            cur.execute("DELETE FROM panel.user_secrets "
                        "WHERE tenant_id = %s AND user_row_id = %s",
                        (tkey, int(row_id)))
    except Exception:
        pass
    try:
        from .twofa import purge as _totp_purge
        _totp_purge(tkey, row_id)
    except Exception:
        pass


def set_user_password(tenant_id, table_id, fmap, row_id, password_hash):
    """Persist a bcrypt hash for a user. Migrated tenant -> panel.user_secrets (out
    of the token-exposed in-app table); legacy shared 850 -> its own column (not
    exposed). `fmap`/`table_id` come from tenant_users_table()."""
    if "tenant" in (fmap or {}):                 # legacy shared 850 -> column
        from .baserow_admin import _br_j
        _br_j(f"/api/database/rows/table/{int(table_id)}/{int(row_id)}/", "PATCH",
              {fmap["password_hash"]: password_hash})
    else:                                        # migrated -> secret store
        set_user_secret(tenant_id, int(row_id), password_hash=password_hash)


def clear_user_invite(tenant_id, table_id, fmap, row_id):
    """Burn a consumed/expired invite token. Migrated tenant -> clear it in
    panel.user_secrets; legacy shared 850 -> clear the row column."""
    if "tenant" in (fmap or {}):                 # legacy shared 850 -> column
        from .baserow_admin import _br_j
        patch = {}
        if fmap.get("invite"):
            patch[fmap["invite"]] = ""
        if fmap.get("invite_exp"):
            patch[fmap["invite_exp"]] = None
        if patch:
            _br_j(f"/api/database/rows/table/{int(table_id)}/{int(row_id)}/", "PATCH", patch)
    else:                                        # migrated -> secret store
        set_user_secret(tenant_id, int(row_id), invite=None, invite_exp=None)


# Operator (platform_users) credential also lives in panel.user_secrets, under a
# reserved tenant key (no real tenant uses a double-underscore subdomain), keyed by
# the platform_users row id. Closes the residual where a Baserow token minted under
# the operator's OWN account (the only account in the control-plane workspace) could
# read platform_users.password_hash.
_PLATFORM_SECRET_KEY = "__platform__"


def _legacy_platform_hash(row_id) -> str:
    """Transition fallback: read the operator hash from the platform_users column
    if it still exists (pre-drop). Returns '' once the column is gone (the SELECT
    then raises and is swallowed) -- by which point the store is authoritative."""
    try:
        with _pg_cursor() as cur:
            cur.execute(f"SELECT {_PU_HASH} FROM {_PLATFORM_USERS_TBL} WHERE id = %s",
                        (int(row_id),))
            r = cur.fetchone()
    except Exception:
        return ""
    return (r[0] if r and r[0] else "") or ""
