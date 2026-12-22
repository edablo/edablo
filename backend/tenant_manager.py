# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/tenant_manager.py — tenant REGISTRY (E5; T81 S6 split)
# The identity / user-store half (tenant_users_table fork-point, per-tenant auth
# reads, user secrets, invites, role parsing) lives in backend/tenant_users.py
# and is re-exported at the bottom of this module, so every existing importer
# keeps working via tenant_manager unchanged.
# Slice 0: NocoDB excised, local resolver. Slice 3: non-northwind tenants/users are
# backed by Baserow bases read directly via psycopg2 (pg.py), NOT via the REST
# token — this sidesteps Baserow token-scoping entirely (every base is just
# another app in the same postgres_baserow instance). Northwind stays resolvable with
# zero hard dependency on PG (hard fallback below). Passwords verified with
# bcrypt; the SHA-256 NocoDB era is over.
#
# Two physically-separated planes (T54-S2c — registry relocated 257/849 -> EDABLO):
#   Control plane -> EDABLO base (Baserow app 271, "EDABLO control plane"):
#     tenants        -> database_table_935  (registry; relocated from 257/849)
#       tenant_id  field_11685 (text, pk)    name            field_11688 (text)
#       baserow_app_id field_11689 (number)  active          field_11690 (boolean)
#       branding   field_11691 (long_text)   subdomain       field_11692 (text)
#       users_table_id field_11693 (number)
#     platform_users -> database_table_936  (operator identity; auth in T54-S4)
#       email field_11694 (pk)  password_hash field_11697  name field_11698
#       active field_11699      developer     field_11700
#   Tenant plane  -> each tenant authenticates against the `users` table inside
#     its OWN app (registry users_table_id points at it). The shared panel_users
#     below is a LEGACY fallback only for not-yet-migrated tenants.
#
# Legacy master panel_users (Panel Master, app 257, database_table_850):
#   email field_8441 (pk)  password_hash field_8444  tenant_id field_8445
#   role  field_8446       name          field_8447  active    field_8448
# The old tenants table (257/849) is left intact as a T54-S2c rollback artifact.
# If a table/schema is ever rebuilt, update the *_TBL / field_* constants below.

import time
from . import usage_alerts as _usage_alerts   # T723 S7 (pure, no imports back)
from .pg import pg_connect
from .edablo_mode import is_single, is_self_hosted   # T2338 / T2358: one tenant; somebody's own installation
from . import control_plane as _cp   # T2340: the ONE place that knows the control-plane ids


# ── control plane coordinates (T54-S2c: relocated 257/849 -> EDABLO app 271) ──
# The tenants registry now lives in the EDABLO control plane (Baserow app 271),
# physically separate from any tenant plane. Read PG-direct (master-base reads
# bypass the REST token), so the owning app is irrelevant at the PG level — only
# these table/field ids are. router_provision derives _T_TBL_ID from _T_TBL, so
# pointing these here re-points reads AND provisioning writes in one place.
# T2340: the VALUES come from control_plane (on our servers: exactly the ids in
# the header comment above -- 935 / field_11685 ...; in a self-hosted installation:
# whatever its own Baserow handed out at first run). The names stay module
# constants, so every f-string and importer below is unchanged.
_T_TBL = _cp.table("tenants")            # tenants registry (control plane)
_T_ID, _T_NAME, _T_APP, _T_ACTIVE = (_cp.field("tenants", "tenant_id"), _cp.field("tenants", "name"),
                                     _cp.field("tenants", "baserow_app_id"), _cp.field("tenants", "active"))
_T_BRANDING = _cp.field("tenants", "branding")           # long_text (provisioning writes this)
_T_SUBDOMAIN = _cp.field("tenants", "subdomain")         # text: host subdomain -> tenant (T54-S0)
_T_USERS_TBL = _cp.field("tenants", "users_table_id")    # number: id of the tenant's own `users` table (T54-S2a)
_T_EXTRA_APPS = _cp.field("tenants", "extra_app_ids")    # long_text: JSON/CSV of the tenant's ADDITIONAL Baserow app ids (T38-S1)
_T_MAX_DB = _cp.field("tenants", "max_databases")        # number: total bases the tenant may hold, primary incl.; default 1 (T38-S1)
_T_WORKSPACE = _cp.field("tenants", "workspace_id")      # number: the tenant's dedicated Baserow workspace id (T53 reorg)

_T_TBL_ID = int(_T_TBL.rsplit("_", 1)[1])   # Baserow REST needs the int table id (registry writes: T38-S5)

# -- tenant registry fallback (T54-S0 -> T54/T58-S3) ----------------
# The control-plane registry (table 935) is the SOLE source of tenant records
# -- northwind included, as an ordinary data row with NO built-in privilege (T54-S3
# locked: Northwind behaves like any client tenant, zero exceptions). The former
# hardcoded northwind net is retired; tenant resolution is fully data-driven now.
# Unknown/empty hosts still default to northwind, but as a routing identity
# (tenant_paths.DEFAULT_TENANT), not a tenant record baked in here.
# NOTE (flagged for review): with _FALLBACK empty, a registry/PG read failure
# leaves NO tenant resolvable -- acceptable, since login already needs PG
# (panel_users). To restore a PG-down net, re-seed northwind here; registry overlays.
_FALLBACK: dict = {}

_TENANT_CACHE = {"data": None, "exp": 0.0}
_TENANT_TTL = 60.0


def invalidate_tenant_cache():
    """Force the next get_tenant() to re-read the master base. Call after a
    provisioning write so a brand-new tenant resolves immediately (E5 Slice 4)."""
    _TENANT_CACHE["data"] = None
    _TENANT_CACHE["exp"] = 0.0
    # T2441: a write to a user row is followed by this call everywhere, so the
    # live account check of sessions forgets its answers here too.
    from . import scoped_cache, session_liveness
    session_liveness.invalidate()
    scoped_cache.clear_all()   # T2443: a base attached or detached changes what search may list


def _pg():
    return pg_connect(connect_timeout=5)


def _parse_app_ids(raw) -> list[int]:
    """Parse the stored extra_app_ids value into a deduped list of positive ints.
    Accepts a JSON array '[266, 272]', a CSV '266,272', or a single scalar; blank
    / unparseable -> []. First-occurrence order preserved. Mirrors _parse_roles
    (a stored multi-value scalar -> a clean typed list)."""
    parts: list = []
    if isinstance(raw, (list, tuple)):
        parts = list(raw)
    elif isinstance(raw, str):
        st = raw.strip()
        if st.startswith('['):
            try:
                import json as _j
                arr = _j.loads(st)
                if isinstance(arr, list):
                    parts = arr
            except Exception:
                parts = []
        if not parts:
            parts = st.split(',')
    out: list[int] = []
    seen: set = set()
    for p in parts:
        try:
            n = int(str(p).strip())
        except (TypeError, ValueError):
            continue
        if n > 0 and n not in seen:
            seen.add(n)
            out.append(n)
    return out


def _load_tenants() -> dict:
    """All tenants keyed by lowercased id (cached 60s). The registry (control
    plane table 935) is the SOLE source of truth -- northwind included, as a normal
    data row (T54/T58-S3). _FALLBACK is empty, so a registry read failure yields
    no tenants until PG recovers (acceptable: login needs PG anyway). The
    seed/overlay shape is kept so a PG-down net can be restored by re-seeding
    _FALLBACK."""
    now = time.time()
    if _TENANT_CACHE["data"] is not None and now < _TENANT_CACHE["exp"]:
        return _TENANT_CACHE["data"]
    out: dict = {k: dict(v) for k, v in _FALLBACK.items()}     # safety net
    conn = None   # T2432: closed in `finally` -- a failed SELECT used to keep it checked out
    try:
        conn = _pg(); cur = conn.cursor()
        cur.execute(
            f'SELECT {_T_ID}, {_T_NAME}, {_T_APP}, {_T_ACTIVE}, {_T_SUBDOMAIN}, '
            f'{_T_USERS_TBL}, {_T_EXTRA_APPS}, {_T_MAX_DB}, id '
            f'FROM {_T_TBL} WHERE NOT trashed')
        for tid, name, app, active, sub, users_tid, extra_apps, max_db, _rid in cur.fetchall():
            key = (tid or "").strip().lower()
            if not key:
                continue
            out[key] = {                       # registry wins over fallback
                "tenant_id": key,
                "name": name or key,
                "active": bool(active),
                "baserow_app_id": int(app) if app is not None else None,
                "subdomain": (sub or "").strip().lower() or None,
                "users_table_id": int(users_tid) if users_tid not in (None, "") else None,
                "extra_app_ids": _parse_app_ids(extra_apps),
                "max_databases": int(max_db) if max_db not in (None, "") else 1,
                "_row_id": int(_rid),          # T2340: registry row id (single_tenant_id's tie-break)
            }
        # T723 S4: plan + overrides. Its OWN guard: if the plan columns cannot be
        # read, every tenant keeps exactly the pre-S4 values (legacy max_databases,
        # no other limits) instead of the whole registry failing over.
        try:
            from . import plan_limits
            for key, ov in plan_limits.overlay(cur).items():
                if key in out:
                    eff = ov["limits"].get("max_databases")
                    out[key]["plan"] = ov["plan"]
                    out[key]["plan_id"] = ov.get("plan_id")
                    out[key]["overrides"] = ov.get("overrides") or {}
                    out[key]["plan_limits"] = ov.get("plan_limits") or {}
                    out[key]["usage"] = ov["usage"]
                    out[key]["limits"] = dict(ov["limits"], max_databases=(
                        eff if eff is not None else out[key]["max_databases"]))
                    out[key]["max_databases"] = max(1, int(out[key]["limits"]["max_databases"]))
        except Exception as _pe:   # noqa: BLE001 -- see above; logged, never silent
            print(f"[tenant_manager] plan overlay skipped: {_pe}")
            conn.rollback()
    except Exception:
        # T229: stale-while-error. Emptying the registry on a TRANSIENT read
        # failure (e.g. one exhausted-pool 503) is the same bug class as
        # tenant_context._table_database_id: with no tenants, tenant_app_ids()
        # is [] and EVERY table-scoped endpoint answers 404 "Table not found"
        # for tables that exist -- for the whole 5s grace window. The last good
        # snapshot is strictly better: it is at most as stale as the normal
        # 60s TTL already allows, and it keeps isolation intact (it is
        # previously VERIFIED registry data, not a widened set). Only a cold
        # cache falls through to _FALLBACK.
        stale = _TENANT_CACHE["data"]
        if stale:
            _TENANT_CACHE["exp"] = now + 5
            return stale
        fb = {k: dict(v) for k, v in _FALLBACK.items()}
        _TENANT_CACHE["data"] = fb
        _TENANT_CACHE["exp"] = now + 5      # brief cache so we don't hammer a down PG
        return fb
    finally:
        if conn is not None:
            conn.close()
    _TENANT_CACHE["data"] = out
    _TENANT_CACHE["exp"] = now + _TENANT_TTL
    return out


def any_tenants() -> bool:
    """True if the registry currently resolves at least one tenant. False when the
    registry is genuinely empty OR unreadable (PG down -> _load_tenants returns the
    empty _FALLBACK). The unknown-host reject (T104, tenant_context.is_known_host)
    uses this to FAIL OPEN when the registry is unavailable, so a PG outage never
    turns a real tenant host into a 404 (the app still serves + shows its DB-offline
    overlay, exactly as before). Cheap: reads the same 60s cache as _load_tenants."""
    return bool(_load_tenants())


def get_tenant(tenant_id: str) -> dict | None:
    """Tenant config dict, or None if unknown/inactive. Reads the registry
    (table 935) where northwind is a normal row with NO special-case fallback
    (T54/T58-S3 -- fully data-driven). Signature unchanged since Slice 0."""
    key = (tenant_id or "").strip().lower()
    t = _load_tenants().get(key)
    if not t or not t.get("active"):
        return None
    return t


def tenant_for_subdomain(subdomain: str, include_inactive: bool = False) -> str | None:
    """Reverse lookup: tenant_id whose registry `subdomain` matches, else None.
    By default ACTIVE only (routing/isolation -- a suspended tenant's host must
    stop resolving). include_inactive=True also matches a suspended tenant: the
    login path (router_auth) uses it to tell a *suspended* subdomain apart from a
    genuinely unknown host, so it can return a clear 'suspended' message instead
    of silently falling back to northwind (T83-S3). The host->tenant resolver
    (tenant_context) normalizes a Host header to a label and calls this.
    Registry-backed + cached; northwind maps to 'northwind' (T54-S0). Routing/isolation
    only -- not privacy."""
    key = (subdomain or "").strip().lower()
    if not key:
        return None
    for tid, t in _load_tenants().items():
        if (include_inactive or t.get("active")) and (t.get("subdomain") or "") == key:
            return tid
    return None


def is_dev_tenant(tenant_id: str) -> bool:
    """T63 -- is this the DEV / sandbox tenant (served at dev.example.com, the only
    tenant where Develop mode lives -- View-As + Dev, no Live)? Identified by its
    registry subdomain == 'dev'. SINGLE source so the develop-mode gate
    (permissions.can_develop) and any future per-kind logic key off one place; if
    the registry ever grows an explicit `kind` column this is the only function to
    change. Inactive / unknown tenant -> False."""
    if is_self_hosted():     # T2338: a self-hosted installation has no dev tenant
        return False
    t = get_tenant((tenant_id or "").strip().lower())
    return bool(t and (t.get("subdomain") or "").strip().lower() == "dev")


def is_management_tenant(tenant_id: str) -> bool:
    """T83 -- is this the EDABLO control-plane / management tenant (served at
    edablo.example.com)? It is the ONLY tenant whose owner manages CUSTOMERS
    (tenant lifecycle, provisioning, future billing) via the Customers area;
    every other tenant's owner administers only their OWN data/users. Identified
    by its registry subdomain == 'edablo' -- the same registry-driven shape as
    is_dev_tenant (subdomain 'dev'), so if the registry ever grows an explicit
    `kind` column this is the single place to change. Inactive / unknown -> False.
    The router-level Customers gate is effective_role == 'owner' AND this (a
    client-tenant owner is 'owner' of their own tenant, so the tenant check is
    what keeps them out of platform management)."""
    if is_single():          # T2338: no management tenant, no Customers, in a single installation
        return False
    t = get_tenant((tenant_id or "").strip().lower())
    return bool(t and (t.get("subdomain") or "").strip().lower() == "edablo")


def management_tenant_id() -> str | None:
    """T76 -- the tenant_id of the EDABLO management tenant (registry subdomain
    'edablo'), or None when it is not registered/active. Machine principals
    (the platform Admin API bearer token, backend/machine_auth.py) are pinned to
    this tenant so they pass the same _require_edablo_owner gate as the human
    owner of the Customers area -- never any other tenant. Registry-driven like
    is_management_tenant; a future explicit `kind` column changes only these."""
    if is_single():          # T2338: the platform Admin API has no tenant to pin to
        return None
    for tid, t in _load_tenants().items():
        if t.get("active") and (t.get("subdomain") or "").strip().lower() == "edablo":
            return tid
    return None


def single_tenant_id(include_inactive: bool = False) -> str | None:
    """T2340: THE tenant of a self-hosted installation (EDABLO_MODE=single), or
    None before the first-run bootstrap has created it. There is exactly one by
    construction (tenant creation is refused in `single`, T2338); should a
    registry ever hold more, the oldest ACTIVE row wins, deterministically.
    tenant_context.tenant_id_from_host answers with this for EVERY host, because
    a self-hosted installation lives at whatever address its owner gave it --
    there is no <subdomain>.<root-domain> to read a tenant from."""
    best = None
    for tid, t in _load_tenants().items():
        if not (include_inactive or t.get("active")):
            continue
        rank = (0 if t.get("active") else 1, t.get("_row_id") or 0)
        if best is None or rank < best[0]:
            best = (rank, tid)
    return best[1] if best else None


def all_app_ids() -> list[int]:
    """Every Baserow app (database) id the panel serves, from the merged tenant
    registry (northwind + active master-base tenants). Used by the WS bridge to
    subscribe to the right tables dynamically (no hardcoded ids). Cached via
    _load_tenants()."""
    ids: set[int] = set()
    for _t in _load_tenants().values():
        if not _t.get("active"):
            continue
        a = _t.get("baserow_app_id")
        if a is not None:
            ids.add(int(a))
        for x in _t.get("extra_app_ids") or []:
            ids.add(int(x))
    return sorted(ids)


def tenant_app_ids(tenant_id: str) -> list[int]:
    """Every Baserow app (database) id this tenant owns: [primary, *extras] --
    primary first, deduped, order-stable (T38). The primary (home) base is
    baserow_app_id; extras come from extra_app_ids. Unknown/inactive tenant or no
    primary -> []. This is the membership set tenant_context.require_table_in_tenant
    checks a table's database_id against (T38-S2: one change covers every
    table-scoped endpoint)."""
    t = get_tenant((tenant_id or "").strip().lower())
    if not t:
        return []
    out: list[int] = []
    seen: set = set()
    prim = t.get("baserow_app_id")
    if prim is not None:
        out.append(int(prim)); seen.add(int(prim))
    for x in t.get("extra_app_ids") or []:
        xi = int(x)
        if xi not in seen:
            seen.add(xi); out.append(xi)
    return out


def tenant_max_databases(tenant_id: str) -> int:
    """How many bases the tenant may hold in total (primary counts as 1). From the
    registry, default 1 -- the single-base, zero-regression baseline. Unknown
    tenant -> 1 (any base-management UI stays hidden until the operator raises
    this above 1)."""
    t = get_tenant((tenant_id or "").strip().lower())
    if not t:
        return 1
    try:
        return max(1, int(t.get("max_databases")))
    except (TypeError, ValueError):
        return 1


def app_assigned_tenant(app_id) -> str | None:
    """tenant_id that already owns the given Baserow app id (as primary OR extra),
    scanning the whole registry; else None. Powers the owner 'connect existing'
    flow (T38-S5): an app may be attached only if this returns None
    (one-base-one-tenant, server-enforced). Inactive tenants count too -- their
    base is still assigned."""
    try:
        aid = int(app_id)
    except (TypeError, ValueError):
        return None
    for tid, t in _load_tenants().items():
        prim = t.get("baserow_app_id")
        if prim is not None and int(prim) == aid:
            return tid
        for x in t.get("extra_app_ids") or []:
            if int(x) == aid:
                return tid
    return None


def _registry_row_id(tenant_id: str) -> int | None:
    """Baserow row id of a tenant's registry row (table 935), or None. Writes to
    the registry (extra_app_ids / max_databases) go through the Baserow REST API,
    which needs the row id; PG-direct writes would bypass Baserow and desync its
    index/search. The PG row id == the Baserow row id (935 is a Baserow table)."""
    key = (tenant_id or "").strip().lower()
    if not key:
        return None
    try:
        conn = _pg()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    f'SELECT id FROM {_T_TBL} WHERE lower({_T_ID}) = %s AND NOT trashed '
                    f'ORDER BY id LIMIT 1', (key,))
                row = cur.fetchone()
        finally:
            conn.close()                       # T2432: also when the SELECT fails
        return int(row[0]) if row else None
    except Exception:
        return None


def add_extra_app_id(tenant_id: str, app_id) -> bool:
    """Attach an additional Baserow base to a tenant: append app_id to the
    registry's extra_app_ids (deduped, JSON) via the Baserow REST API and
    invalidate the tenant cache so the new base resolves immediately. Returns
    True on success. The slot/limit + one-base-one-tenant gates are the caller's
    responsibility (router_provision). The primary base / users table is never
    touched. T38-S5."""
    import json as _json
    from .baserow_admin import _br_j
    try:
        ai = int(app_id)
    except (TypeError, ValueError):
        return False
    rid = _registry_row_id(tenant_id)
    if rid is None:
        return False
    cur = list((get_tenant(tenant_id) or {}).get("extra_app_ids") or [])
    if ai not in cur:
        cur.append(ai)
    try:
        _br_j(f"/api/database/rows/table/{_T_TBL_ID}/{rid}/", "PATCH",
              {_T_EXTRA_APPS: _json.dumps(cur)})
    except Exception:
        return False
    invalidate_tenant_cache()
    return True


def remove_extra_app_id(tenant_id: str, app_id) -> bool:
    """DETACH an additional Baserow base from a tenant: drop app_id from the
    registry's extra_app_ids (JSON) via the Baserow REST API and invalidate the
    tenant cache so the base stops resolving immediately. The mirror image of
    add_extra_app_id -- and deliberately NOTHING more: the Baserow app and every
    row in it survive untouched, so a detach is reversible (re-attach via the
    existing connect path, since app_assigned_tenant() now returns None for it).
    Returns True only when the app really WAS an extra of this tenant and the
    registry write went through; False for an unknown tenant, an app that is not
    attached, or -- guarded here, not only at the endpoint -- the PRIMARY base,
    which is baserow_app_id and holds the tenant's `users` table: detaching it
    would leave the tenant with no home base and no identity. T1145.
    """
    import json as _json
    from .baserow_admin import _br_j
    from .observability.swallow import swallow
    try:
        ai = int(app_id)
    except (TypeError, ValueError):
        return False
    t = get_tenant(tenant_id)
    if not t:
        return False
    prim = t.get("baserow_app_id")
    if prim is not None and int(prim) == ai:
        return False                                  # never the home base
    cur = list(t.get("extra_app_ids") or [])
    if ai not in [int(x) for x in cur]:
        return False                                  # not attached here
    rid = _registry_row_id(tenant_id)
    if rid is None:
        return False
    left = [int(x) for x in cur if int(x) != ai]
    try:
        _br_j(f"/api/database/rows/table/{_T_TBL_ID}/{rid}/", "PATCH",
              {_T_EXTRA_APPS: _json.dumps(left)})
    except Exception:
        # The neighbours above are baselined silent fallbacks; a detach that
        # fails must not join them -- the owner only sees "Failed to detach",
        # so the reason has to reach the journal / GlitchTip.
        swallow("tenant_manager.remove_extra_app_id", tenant=tenant_id, app_id=ai)
        return False
    invalidate_tenant_cache()
    return True


def set_max_databases(tenant_id: str, n) -> bool:
    """Operator: set the tenant's total base allowance (primary incl.; floored at
    1) on the registry via the Baserow REST API + invalidate the cache. Returns
    True on success. T38-S5."""
    from .baserow_admin import _br_j
    try:
        val = max(1, int(n))
    except (TypeError, ValueError):
        return False
    rid = _registry_row_id(tenant_id)
    if rid is None:
        return False
    try:
        # T723 S4: the Customers page sets a per-customer OVERRIDE (wins over the
        # plan); the legacy field 11726 stays as the last fallback, untouched.
        from .plan_limits import LIMITS
        _br_j(f"/api/database/rows/table/{_T_TBL_ID}/{rid}/", "PATCH",
              {LIMITS["max_databases"][0]: val})
    except Exception:
        return False
    invalidate_tenant_cache()
    return True


def set_ai_credits(tenant_id: str, n) -> bool:
    """Operator: set -- or CLEAR, with None -- a customer's monthly AI credits
    OVERRIDE on the registry (T2109). Cleared means the linked plan's value
    applies again (plan_limits.resolve: override > plan). Returns True on success."""
    from .baserow_admin import _br_j
    from .observability.swallow import swallow
    from .plan_limits import LIMITS
    if n is None:
        val = None
    else:
        try:
            val = int(n)
        except (TypeError, ValueError):
            return False
        if val < 1:
            return False
    rid = _registry_row_id(tenant_id)
    if rid is None:
        return False
    try:
        _br_j(f"/api/database/rows/table/{_T_TBL_ID}/{rid}/", "PATCH",
              {LIMITS["ai_credits"][0]: None if val is None else str(val)})
    except Exception:
        swallow("tenant_manager.set_ai_credits", tenant=tenant_id)
        return False
    invalidate_tenant_cache()
    return True


def set_limit_overrides(tenant_id: str, values: dict) -> bool:
    """T2273: set -- or CLEAR, with None -- any of the per-customer limit OVERRIDES
    on the registry in ONE PATCH. `values` must already be validated
    (plan_limits.validate_override); keys are plan_limits.LIMITS keys. Cleared means
    the linked plan's value applies again. Returns True on success."""
    from .baserow_admin import _br_j
    from .observability.swallow import swallow
    from .plan_limits import LIMITS
    if not values:
        return True
    rid = _registry_row_id(tenant_id)
    if rid is None:
        return False
    body = {LIMITS[k][0]: (None if v is None else str(v)) for k, v in values.items()}
    try:
        _br_j(f"/api/database/rows/table/{_T_TBL_ID}/{rid}/", "PATCH", body)
    except Exception:
        swallow("tenant_manager.set_limit_overrides", tenant=tenant_id)
        return False
    invalidate_tenant_cache()
    return True


def list_plans(active_only: bool = True) -> list[dict]:
    """T2273: the Plans table (1282) for the Customers plan picker."""
    from . import plan_limits
    conn = _pg(); cur = conn.cursor()
    try:
        return plan_limits.list_plans(cur, active_only=active_only)
    finally:
        cur.close(); conn.close()


def set_plan(tenant_id: str, plan_id) -> bool:
    """T2273: link a customer to ONE plan (registry link field 15822), or unlink with
    None. Replaces whatever was linked, so a tenant never carries two plans. Returns
    True on success; the caller checks that the plan exists and is active."""
    from .baserow_admin import _br_j
    from .observability.swallow import swallow
    from .plan_limits import T_PLAN
    rid = _registry_row_id(tenant_id)
    if rid is None:
        return False
    try:
        _br_j(f"/api/database/rows/table/{_T_TBL_ID}/{rid}/", "PATCH",
              {T_PLAN: [] if plan_id is None else [int(plan_id)]})
    except Exception:
        swallow("tenant_manager.set_plan", tenant=tenant_id)
        return False
    invalidate_tenant_cache()
    return True


def set_active(tenant_id: str, active) -> bool:
    """Customer lifecycle (T83-S3): suspend (active=False) or re-activate
    (active=True) a tenant on the registry via the Baserow REST API + invalidate
    the cache so the change takes effect immediately (the next login / next
    request re-reads the registry). Returns True on success, False if the tenant
    has no registry row. A suspend is purely a reversible flag -- no data is
    touched. Consequences of active=False: the subdomain stops resolving
    (tenant_for_subdomain is active-only), tenant_login rejects with a 'suspended'
    message, and any live session is dropped on its next request
    (deps.get_current_user). The EDABLO-owner gate + management-tenant guard live
    at the endpoint (router_customers); this is the pure registry write."""
    from .baserow_admin import _br_j
    rid = _registry_row_id(tenant_id)
    if rid is None:
        return False
    try:
        _br_j(f"/api/database/rows/table/{_T_TBL_ID}/{rid}/", "PATCH",
              {_T_ACTIVE: bool(active)})
    except Exception:
        return False
    invalidate_tenant_cache()
    return True


def set_subdomain(tenant_id: str, subdomain: str) -> bool:
    """T2358: the address label of a tenant on the registry. The tenant's id, data
    and files do not move -- only the host that resolves to it. The caller validates
    the label (subdomain_rules) and decides who may ask; today that is one caller, the
    switch of a self-hosted installation from one company to many."""
    from .baserow_admin import _br_j
    from .pg import PgError
    rid = _registry_row_id(tenant_id)
    if rid is None:
        return False
    try:
        _br_j(f"/api/database/rows/table/{_T_TBL_ID}/{rid}/", "PATCH",
              {_T_SUBDOMAIN: (subdomain or "").strip().lower()})
    except (OSError, ValueError, RuntimeError, PgError) as e:
        print(f"[tenant_manager] set_subdomain({tenant_id!r}) failed: {e!r}", flush=True)
        return False
    invalidate_tenant_cache()
    return True


def app_is_database(app_id, workspace_id="any") -> bool:
    """True if app_id is an existing (non-trashed) Baserow DATABASE application.
    The connect-existing flow (T38-S5) validates a base before attaching it. Uses
    the Baserow REST API (it already excludes trashed apps and carries `type`).

    T2198: with `workspace_id` the base must ALSO live in that workspace; a falsy
    one (tenant without a workspace) is never satisfied. Measured 2026-11-11: base
    313 sat in the control-plane workspace 161 yet was attached to sandbox (ws 163)
    -- readable through the panel (admin JWT), unwritable for everyone (user tokens
    are bound to the tenant workspace: ERROR_NO_PERMISSION_TO_TABLE). Without this
    any owner could attach any unassigned base of any workspace and read it."""
    from .baserow_admin import _br_j
    try:
        aid = int(app_id)
    except (TypeError, ValueError):
        return False
    try:
        app = _br_j(f"/api/applications/{aid}/")
    except Exception:
        return False
    if not (isinstance(app, dict) and app.get("type") == "database"):
        return False
    if workspace_id == "any":
        return True
    ws = app.get("workspace") if isinstance(app.get("workspace"), dict) else {}
    return bool(workspace_id) and str(ws.get("id")) == str(workspace_id)


def list_all_tenants() -> list[dict]:
    """Every ACTIVE registered tenant as [{tenant_id, name, subdomain}], for the
    operator's 'enter as dev' picker (T54-S4). Operator-only at the router level
    (the operator IS the platform owner -> seeing every tenant is the point).
    Registry-backed + cached via _load_tenants()."""
    out = []
    for tid, t in _load_tenants().items():
        if t.get("active"):
            out.append({"tenant_id": tid, "name": t.get("name", tid),
                        "subdomain": t.get("subdomain") or "",
                        # T38-S5: surface the base allowance + current usage so the
                        # operator's customer management can show used/limit and edit it.
                        "max_databases": int(t.get("max_databases") or 1),
                        "base_count": (1 if t.get("baserow_app_id") is not None else 0)
                                      + len(t.get("extra_app_ids") or [])})
    return sorted(out, key=lambda x: x["tenant_id"])


def list_customers(exclude_tenant_id: str | None = None) -> list[dict]:
    """T83-S1 -- every registered tenant for the EDABLO owner's Customers area,
    as registry/lifecycle records ONLY: {tenant_id, name, subdomain, active,
    max_databases, base_count}. ZERO business data crosses this boundary -- the
    privacy line of T83 is that EDABLO management sees the customer roster + its
    lifecycle, never a customer's interface or rows. Differs from
    list_all_tenants (active-only, operator 'enter as dev' picker) in two ways:
    it INCLUDES suspended tenants (so the owner can re-activate them -- lifecycle
    is S3), and `exclude_tenant_id` drops one row (the EDABLO tenant itself -- it
    is not a customer of itself). Registry-backed + cached via _load_tenants();
    the router gate (owner of EDABLO) is the only access control."""
    skip = (exclude_tenant_id or "").strip().lower()
    out = []
    for tid, t in _load_tenants().items():
        if tid == skip:
            continue
        out.append({
            "tenant_id": tid,
            "name": t.get("name", tid),
            "subdomain": t.get("subdomain") or "",
            "active": bool(t.get("active")),
            "max_databases": int(t.get("max_databases") or 1),
            "base_count": (1 if t.get("baserow_app_id") is not None else 0)
                          + len(t.get("extra_app_ids") or []),
            # T723 S4/S7: counters + metadata only (T83) -- the plan, the
            # effective limits, the latest measurement and the 80/100% levels.
            "plan": t.get("plan"),
            # T2273: the two halves the effective limit is made of, for the editor.
            "plan_id": t.get("plan_id"),
            "overrides": t.get("overrides") or {},
            "plan_limits": t.get("plan_limits") or {},
            "limits": t.get("limits") or {},
            "usage": t.get("usage") or {},
            "alerts": _usage_alerts.levels(t.get("usage") or {}, t.get("limits") or {}),
        })
    return sorted(out, key=lambda x: x["tenant_id"])


# ── T81 S6: identity / user store relocated to tenant_users ─────────────────
# Everything below moved 1:1 into backend/tenant_users.py. Re-exported here so
# every existing importer (routers, tenant_auth, deps, permissions, scripts)
# keeps importing from tenant_manager unchanged. tenant_users late-imports
# get_tenant from THIS module inside function bodies, so this bottom import can
# never form a top-level cycle regardless of which module loads first.
from .tenant_users import (  # noqa: F401,E402
    _FLOOR_ROLE, _clamp_role, _parse_roles, _primary_role,
    _PLATFORM_USERS_TBL, _PU_EMAIL, _PU_HASH, _PU_NAME, _PU_ACTIVE, _PU_DEVELOPER,
    _U_TBL, _U_EMAIL, _U_HASH, _U_TENANT, _U_ROLE, _U_NAME, _U_ACTIVE,
    _U_AVATAR, _U_MUST_RESET, _U_INVITE, _U_INVITE_EXP, _U_LAST_LOGIN, _U_LAST_IP,
    _U_TBL_ID,
    record_login, get_panel_user, get_platform_user,
    _USERS_CANON, IDENTITY_TABLE_NAME, tenant_identity_table_id, USER_TABLE_FIELD_SPEC,
    INTERNAL_TABLE_NAMES, is_internal_table_name,   # T977: panel-internal fixture tables
    _tenant_user_fieldmap, _read_tenant_user, get_tenant_user, _LEGACY_USER_FMAP,
    tenant_users_table, list_tenant_users, get_user_record, count_active_owners, has_owner_role,
    verify_password, hash_password,
    _SECRETS_TBL, _ensure_user_secrets_table,
    set_user_secret, get_user_secret, find_user_by_invite, delete_user_secret,
    set_user_password, clear_user_invite,
    _PLATFORM_SECRET_KEY, _legacy_platform_hash,
)
