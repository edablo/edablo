# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/tenant_context.py — tenant data-isolation guard (E5 Slice 1)
# Maps a tenant to its Baserow app (database) and rejects any table_id that does
# not belong to that app. The DB is shared (one Postgres for all apps — D1=A),
# so psycopg2 can see every app's tables; this module is the LOGICAL isolation
# boundary. Composes with permissions.py (E4): the tenant guard answers "which
# app", the role/field guard answers "what within it".

import re
import os
from .platform_tables import (private_table_ids, identity_named_ids, hidden_table_ids,   # noqa: F401 -- T723 S0: hidden_table_ids re-exported for routers
                              refuse_registry_row_change, refuse_registry_schema_change)
from fastapi import HTTPException
from .pg import pg_connect
from .observability.swallow import swallow
from .tenant_manager import get_tenant, tenant_for_subdomain, tenant_app_ids, tenant_identity_table_id, any_tenants
from .tenant_manager import single_tenant_id   # T2340
from .edablo_mode import is_single, is_self_hosted   # T2340, T2358
from .tenant_manager import management_tenant_id     # T2358

# Root domain for subdomain-based tenant routing (T54-S0). Overridable via env so
# LIVE/other deployments aren't pinned to one domain; defaults to example.com.
# T2358: a self-hosted installation for many companies names its domain in
# EDABLO_DOMAIN (the variable its Caddy already reads); without one it is `localhost`,
# so that a trial works in a browser as acme.localhost.
_ROOT_DOMAIN = (os.environ.get("PANEL_ROOT_DOMAIN")
                or ((os.environ.get("EDABLO_DOMAIN") or "localhost") if is_self_hosted() else "")
                or "example.com").strip().lower()


def root_domain() -> str:
    """The root domain tenants live under (PANEL_ROOT_DOMAIN, default example.com) -- the one
    answer for anything that has to cut a host into <subdomain>.<root> (T2153)."""
    return _ROOT_DOMAIN


def host_name(raw: str) -> str:
    """The name in a Host header: lower case, no port, no trailing dot. "[::1]:8083"
    gives "::1". Brackets that hold no IPv6 address are left in, and is_known_host
    refuses such a name (T2704)."""
    h = (raw or "").strip().lower()
    if h.startswith("["):
        m = re.fullmatch(r"\[([0-9a-f.]*:[0-9a-f:.]*(?:%[\w.-]+)?)\](?::\d*)?", h)
        return m.group(1) if m else h
    if h.count(":") == 1:
        h = h.split(":")[0]
    return h.rstrip(".")


def request_host(request_or_scope) -> str:
    """T2443: the ONE answer to "which address was asked for", for a Request or an
    ASGI scope. Always the Host header. X-Forwarded-Host is never read: the
    middlewares believed it and the sign-in did not, so behind a proxy that passes
    it through, one request could be two workspaces at once."""
    if isinstance(request_or_scope, dict):
        for k, v in request_or_scope.get("headers") or []:
            if k == b"host":
                return host_name(v.decode("latin-1"))
        return ""
    return host_name(request_or_scope.headers.get("host") or "")


def _label(host):
    """<label> of <label>.<root-domain>; "" for the domain itself, another domain, or
    a name with more levels (a.b.<root> is nobody's: it used to open workspace a)."""
    suffix = "." + _ROOT_DOMAIN
    label = host[:-len(suffix)] if host.endswith(suffix) else ""
    return "" if "." in label else label


def tenant_id_from_host(host: str, include_inactive: bool = False) -> str | None:
    """Resolve a Host header to a tenant_id via the registry `subdomain` column.
    Normalizes: lowercase, drop :port, take the left-most label of
    <label>.<root-domain>. Unknown / non-matching host -> None (the caller decides
    the default; wiring host-authority into the request path is T54-S1).
    include_inactive=True also resolves a *suspended* tenant's host, letting the
    login path distinguish "suspended" from "unknown host" (T83-S3). Pure
    routing/isolation, not privacy."""
    if is_single():
        # T2340: a self-hosted installation has ONE tenant and lives at whatever
        # address its owner chose (a bare IP, localhost:8083, panel.example.com),
        # so there is no label to read: every host is that tenant. None only
        # before the first-run bootstrap has created it.
        return single_tenant_id(include_inactive=include_inactive)
    h = host_name(host)
    if not h:
        return None
    suffix = "." + _ROOT_DOMAIN
    if not h.endswith(suffix):
        # T2358: self-hosted for many companies. A company lives at
        # <subdomain>.<EDABLO_DOMAIN>; EVERY other address of the installation (the
        # domain itself, an IP, localhost) is the operator's panel -- there is no
        # "default tenant" to fall back to, and the person who installed it has to
        # land somewhere before any DNS exists.
        return management_tenant_id() if is_self_hosted() else None
    label = _label(h)
    if not label:
        return None
    tid = tenant_for_subdomain(label, include_inactive=include_inactive)
    if tid is None and is_self_hosted() and label in _system_labels():
        return management_tenant_id()        # T2358: www.<domain> is the operator's panel too
    return tid


# Non-tenant subdomain labels under the root domain that legitimately serve the
# app WITHOUT mapping to a tenant (they fall back to the default tenant
# downstream): www + the dev sandbox host. Overridable via env (comma list).
# Every OTHER *.<root> label that is not one of these and not a registered tenant
# is an unknown workspace and must be rejected (T104).
_SYSTEM_LABELS = {
    s.strip().lower()
    for s in (os.environ.get("PANEL_SYSTEM_HOSTS") or "www,dev").split(",")
    if s.strip()
}


def _system_labels():
    return _SYSTEM_LABELS


def is_known_host(host: str) -> bool:
    """Should the app serve this Host header at all? (T104 -- close the wildcard
    fail-open.) The DNS wildcard + wildcard cert make *.<root> resolve for ANY
    label, and each unresolved label used to fall back to the default tenant, so
    the app answered -- and offered the default tenant's login -- on unlimited
    hostnames. A host is KNOWN when: (a) it is not under the root domain at all
    (the apex itself, localhost, the server address, legacy aliases -- none reachable via
    the wildcard catch-all, so they keep the pre-existing default fallback); or
    (b) its left-most label is a system label (www / dev); or (c) that label
    resolves to a registered tenant (active OR suspended -- a suspended tenant is
    still a known host; its 'suspended' message is shown downstream, not a 404).
    Any other *.<root> label is unknown -> the caller returns 404. FAIL OPEN when
    the registry is empty/unreadable (any_tenants() False, e.g. PG down): never
    404 a real tenant just because the registry is momentarily unavailable. Pure
    host classification, not authorization."""
    if is_single():      # T2340: no wildcard domain to close -- every host is the installation
        return True
    h = host_name(host)
    if not h:
        return True
    if not re.fullmatch(r"[a-z0-9._-]+|[0-9a-f.]*:[0-9a-f:.]*(%[\w.-]+)?", h):   # T2704: no host name looks so
        return False
    suffix = "." + _ROOT_DOMAIN
    if h == _ROOT_DOMAIN or not h.endswith(suffix):
        return True
    label = _label(h)
    if not label:
        return False
    if label in _SYSTEM_LABELS:
        return True
    if not any_tenants():
        return True
    return tenant_for_subdomain(label, include_inactive=True) is not None


# table_id -> database_id (app). A table never moves between apps, so cache for
# the process lifetime. (trashed tables keep their database_id.)
_TABLE_APP_CACHE: dict = {}


def tenant_app_id(tenant_id: str):
    """Baserow app (database) id for a tenant, or None if the tenant is unknown."""
    t = get_tenant(tenant_id)
    return t.get("baserow_app_id") if t else None


def _table_database_id(table_id: int):
    """database_id (app) that owns table_id, via PG. Cached. None ONLY when the
    row genuinely does not exist.

    T229: this used to swallow EVERY exception into `return None`, which the
    caller cannot tell apart from "no such table" -- and it answers 404. So one
    transient infrastructure failure (pg_connect raises HTTPException 503 when
    the connection pool is exhausted) surfaced as a hard 404 "Table not found"
    on a table that exists. Observed 2026-07-25 11:15:05 (smoke FAIL): four
    concurrent POST /api/noco/tables/860/aggregate, three 200 + one 404, and a
    single "[pg] pool exhausted" line in the same second -- the cold
    _TABLE_APP_CACHE meant all four raced into this lookup at once. A DB blip is
    503 (transient, retryable); 404 is a permanent statement about existence and
    must be reserved for a real miss."""
    if table_id in _TABLE_APP_CACHE:
        return _TABLE_APP_CACHE[table_id]
    try:
        conn = pg_connect(connect_timeout=4)
        try:
            cur = conn.cursor()
            cur.execute("SELECT database_id FROM database_table WHERE id=%s", (table_id,))
            row = cur.fetchone()
        finally:
            conn.close()
    except HTTPException:
        raise                      # 503 from an exhausted pool stays a 503
    except Exception as e:
        raise HTTPException(
            status_code=503,
            detail="Database temporarily unavailable, please retry") from e
    if not row:
        return None
    _TABLE_APP_CACHE[table_id] = row[0]
    return row[0]


def require_table_in_tenant(table_id, tenant_id: str):
    """Raise HTTP 404 unless table_id belongs to ONE OF the tenant's Baserow apps.
    A single-base tenant (the default) sees exactly its app's tables -> byte-for-
    byte the old 1:1 behaviour (membership in a 1-element set == equality, zero
    regression). T38: a tenant may own several bases (primary + extras); the
    isolation set is tenant_app_ids(). A table_id from any UN-owned app is treated
    as non-existent (404 — no cross-tenant existence leak)."""
    try:
        tid = int(table_id)
    except (TypeError, ValueError):
        raise HTTPException(status_code=404, detail="Table not found")
    app_ids = tenant_app_ids(tenant_id)
    if not app_ids:
        raise HTTPException(status_code=404, detail="Table not found")
    db_id = _table_database_id(tid)
    if db_id is None or int(db_id) not in app_ids:
        raise HTTPException(status_code=404, detail="Table not found")
    # The per-tenant identity ('users') table is a SYSTEM table: it must never be
    # reachable through any generic table-scoped endpoint. Data/fields/PATCH/stat/
    # chart/export/links/forms/record-layout/audit/trash/AI/automations all funnel
    # through this guard, so one check here hides the table everywhere. Auth and
    # user-management use dedicated paths (tenant_users_table / direct PG / the
    # provision endpoints) that do NOT call this guard, so blocking it here cannot
    # break login. 404 (treat as non-existent) matches the cross-tenant behaviour
    # above -- no existence leak.
    if tid == tenant_identity_table_id(tenant_id):
        raise HTTPException(status_code=404, detail="Table not found")
    # T723 S0: on the management tenant the control-plane app also holds the
    # operator identity, every tenant's token ciphertexts and the backlog --
    # hidden the same way as the identity table. See platform_tables.
    if tid in private_table_ids(tenant_id) or tid in identity_named_ids(tenant_id):   # T2719: copies
        raise HTTPException(status_code=404, detail="Table not found")


def require_table_for_row_delete(table_id, tenant_id: str):
    """require_table_in_tenant + T723 S0: a customer-registry row is never deleted
    through the generic row API (Customers page only). See platform_tables."""
    require_table_in_tenant(table_id, tenant_id)
    refuse_registry_row_change(table_id, tenant_id)


def require_table_for_restore(table_id, tenant_id: str):
    """A recovery writes live rows directly: the same two answers as a row delete
    (the registry and the usage history are not put back from a copy). T2694."""
    require_table_for_row_delete(table_id, tenant_id)


def require_table_for_schema_edit(table_id, tenant_id: str, field_id=None, body=None, before=None):
    """require_table_in_tenant + T723 S0: no rename/delete of the customer
    registry, no type change/delete of a registry field the code reads (T2660:
    an update passes body + before, so its display may change)."""
    require_table_in_tenant(table_id, tenant_id)
    refuse_registry_schema_change(table_id, tenant_id, field_id, body, before)


def filter_table_ids_in_tenant(table_ids: list, tenant_id: str) -> list:
    """Given raw client-supplied table_id strings (SSE `tables=` query param),
    return only the ones that belong to ONE OF tenant_id's Baserow apps -- as
    strings, in the same representation the caller passed in (the SSE layer
    keys its page/table maps by that raw string). Non-numeric/unparsable ids
    are silently dropped (client may hold a stale id for a deleted table).

    T139-S0: closes the cross-tenant SSE activity oracle -- unfiltered, a
    user of tenant A could pass tenant B's tableId in `tables=` and receive
    B's change-event timestamps (no row data, but "tenant B edited orders at
    14:32" is itself a leak). ONE batched query, not N x
    require_table_in_tenant -- this runs on every SSE connect."""
    app_ids = tenant_app_ids(tenant_id)
    if not app_ids or not table_ids:
        return []
    raw_by_int = {}
    for t in table_ids:
        try:
            raw_by_int[int(t)] = t
        except (TypeError, ValueError):
            continue  # not a valid table id -> silently dropped
    if not raw_by_int:
        return []
    try:
        conn = pg_connect(connect_timeout=4)
        try:
            cur = conn.cursor()
            cur.execute(
                "SELECT id FROM database_table WHERE id = ANY(%s) AND database_id = ANY(%s)",
                (list(raw_by_int.keys()), app_ids),
            )
            allowed = {row[0] for row in cur.fetchall()}
        finally:
            conn.close()
        # T2443 (T2401): the user table and the control plane are as closed here as
        # in require_table_in_tenant.
        allowed -= {tenant_identity_table_id(tenant_id), *private_table_ids(tenant_id)}
    except Exception:
        swallow('tenant_context.filter_table_ids_in_tenant')
        return []  # deny-ok: DB hiccup -> zero subscriptions, not all of them
    return [raw_by_int[i] for i in raw_by_int if i in allowed]
