# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/platform_tables.py -- T723 S0: what the management tenant may NOT
# reach through the panel's generic table API.
#
# WHY THIS EXISTS. The management tenant `edablo` is served from the control-plane
# app (271), and that app holds more than the customer registry: the operator
# identity (`platform_users`), the per-user Baserow token ciphertexts of EVERY
# tenant (`baserow_user_tokens`), and the backlog (`Tickets`, `Slices`). Until
# T723 S0 nobody on that tenant held Designer, so none of it was offered in a UI.
# The moment its owner turns Designer on (T2018), Raw Data and every widget
# picker would list all of them -- and every generic endpoint would read, edit
# and delete them, because require_table_in_tenant only asks "is this table in
# the tenant's app", which they are.
#
# THE DECISION (2026-10-24, recorded on T723):
#   PRIVATE  -- never reachable through the panel's table API on any tenant:
#               platform_users, baserow_user_tokens (secrets), Tickets, Slices
#               (the backlog is the CLI's -- edablo-ticket and backlog_store write
#               it with the admin JWT and never pass through this guard, so
#               hiding it here cannot break them). 404, exactly like the identity
#               table: no existence leak, one check in the guard hides it from
#               data, fields, stats, charts, export, links, forms, AI, search.
#   REGISTRY -- `tenants` (935) stays visible: it is what the management pages
#               are built from. But it is a MACHINE table: the resolver reads it
#               by field id on every request. So:
#                 * machine fields are read-only for a value write
#                   (validate_write -> code `read_only`);
#                 * no row create / duplicate / delete (a tenant is born and
#                   suspended on the Customers page, which writes with its own
#                   path and its own gate);
#                 * no type change / delete of any field the code reads, and no
#                   rename or delete of the table itself (how a number LOOKS may
#                   change: T2660, _DISPLAY_KEYS).
#               Fields the operator adds by hand are ordinary fields.
#
# Scope: ONLY the management tenant (registry-driven, tenant_manager.
# is_management_tenant). A client tenant that happens to have a table named
# "Tickets" is untouched -- names are matched inside the management app only.
from __future__ import annotations

import time

from fastapi import HTTPException

from .scoped_cache import ScopedTTLCache

PRIVATE_TABLE_NAMES = ("platform_users", "baserow_user_tokens", "Tickets", "Slices")
REGISTRY_TABLE_NAME = "tenants"
PLANS_TABLE_NAME = "Plans"                 # T723 S4: rows editable, code-read fields' type locked
HISTORY_TABLE_NAME = "Tenant usage"        # T723 S4: READ-ONLY from the panel (collector writes)

_CACHE: dict = {}          # tenant_id -> (expires_at, {name: table_id})
_TTL = 60.0


def _management_tables(tenant_id: str) -> dict:
    """{table name: id} for the management tenant's primary app; {} for any other
    tenant. Cached 60 s (the same horizon as the tenant registry cache)."""
    from .tenant_manager import is_management_tenant, get_tenant
    tid = (tenant_id or "").strip().lower()
    if not tid or not is_management_tenant(tid):
        return {}
    hit = _CACHE.get(tid)
    now = time.monotonic()
    if hit and hit[0] > now:
        return hit[1]
    app = (get_tenant(tid) or {}).get("baserow_app_id")
    if app is None:
        return {}
    from .pg import pg_connect
    conn = pg_connect(connect_timeout=4)
    try:
        cur = conn.cursor()
        cur.execute("SELECT id, name FROM database_table "
                    "WHERE database_id=%s AND trashed=false", (int(app),))
        found = {name: int(i) for i, name in cur.fetchall()}
    finally:
        conn.close()
    _CACHE[tid] = (now + _TTL, found)
    return found


_COPIES = ScopedTTLCache("identity_copies", _TTL, maxsize=500)   # (tenant, apps) -> ids


def identity_named_ids(tenant_id: str) -> set:
    """Every table named like the identity table in any of the tenant's apps. A
    duplicated base carries one under a new id, which the registry does not name
    (T2719). The apps are part of the key: a newly attached base is seen at once."""
    from .tenant_context import tenant_app_ids
    from .tenant_users import IDENTITY_TABLE_NAME
    apps = tuple(sorted(int(a) for a in tenant_app_ids(tenant_id)))
    if not apps:
        return set()
    hit = _COPIES.get((tenant_id, apps))
    if hit is not None:
        return hit
    from .pg import PgError, pg_connect
    try:
        conn = pg_connect(connect_timeout=4)
        try:
            cur = conn.cursor()
            cur.execute("SELECT id FROM database_table WHERE database_id = ANY(%s) AND name = %s "
                        "AND trashed=false", (list(apps), IDENTITY_TABLE_NAME))
            found = {int(r[0]) for r in cur.fetchall()}
        finally:
            conn.close()
    except PgError as exc:   # the same answer as the table lookup beside it: not "no copies"
        raise HTTPException(503, "Database temporarily unavailable, please retry") from exc
    _COPIES.put((tenant_id, apps), found)
    return found


def private_table_ids(tenant_id: str) -> set:
    t = _management_tables(tenant_id)
    return {t[n] for n in PRIVATE_TABLE_NAMES if n in t}


def hidden_table_ids(tenant_id: str) -> set:
    """Every table the panel must treat as non-existent for this tenant: the
    identity ('users') table plus, on the management tenant, the private ones.
    The SINGLE source for listing exclusions (Raw Data, widget pickers, search,
    automations, snapshots, schema restore) and for the guard."""
    from .tenant_users import tenant_identity_table_id
    out = set(private_table_ids(tenant_id)) | identity_named_ids(tenant_id)
    ident = tenant_identity_table_id(tenant_id)
    if ident:
        out.add(int(ident))
    return out


def _registry_field_ids() -> dict:
    """{field_id: role} for every registry field the code reads. Single source:
    the tenant_manager constants, so a field added there is protected here."""
    from . import tenant_manager as tm
    ids = {}
    for const, locked_value in (
            ("_T_ID", True), ("_T_NAME", False), ("_T_APP", True), ("_T_ACTIVE", True),
            ("_T_BRANDING", False), ("_T_SUBDOMAIN", True), ("_T_USERS_TBL", True),
            ("_T_EXTRA_APPS", True), ("_T_MAX_DB", False), ("_T_WORKSPACE", True)):
        col = getattr(tm, const, None)
        if col:
            ids[int(str(col).rsplit("_", 1)[1])] = locked_value
    from . import plan_limits as pl           # T723 S4: plan link, overrides, usage_*
    for fid in pl.REGISTRY_CODE_READ:
        ids.setdefault(fid, fid in pl.REGISTRY_VALUE_LOCKED)
    return ids


def code_read_field_ids() -> set:
    """Registry fields whose TYPE or existence the code depends on."""
    return set(_registry_field_ids())


def value_locked_field_ids() -> set:
    """Registry fields no generic panel write may set (machine-managed)."""
    return {fid for fid, locked in _registry_field_ids().items() if locked}


def locked_value_titles(table_id, tenant_id, schema: dict) -> set:
    """Titles in `schema` (validate._load_schema shape: {title: {id, ...}}) that a
    value write must not touch: registry machine fields, every history field."""
    if is_history(table_id, tenant_id):
        return set(schema or {})
    if not is_registry(table_id, tenant_id):
        return set()
    locked = value_locked_field_ids()
    return {title for title, f in (schema or {}).items()
            if isinstance(f, dict) and f.get("id") in locked}


def _is_named(table_id, tenant_id, name) -> bool:
    tid = _management_tables(tenant_id).get(name)
    try:
        return tid is not None and int(table_id) == tid
    except (TypeError, ValueError):
        return False


def is_registry(table_id, tenant_id) -> bool:
    return _is_named(table_id, tenant_id, REGISTRY_TABLE_NAME)


def is_history(table_id, tenant_id) -> bool:
    """`Tenant usage`: every row is a measurement; the panel only READS it."""
    return _is_named(table_id, tenant_id, HISTORY_TABLE_NAME)


def has_machine_tables(tenant_id) -> bool:
    """False for every tenant but the management one (no query is made for them)."""
    return bool(_management_tables(tenant_id))


def is_machine_rows(table_id, tenant_id) -> bool:
    """Tables whose rows the generic API may not create or delete."""
    return is_registry(table_id, tenant_id) or is_history(table_id, tenant_id)


def machine_row_table_ids(tenant_id) -> set:
    """The ids of the tables is_machine_rows names."""
    t = _management_tables(tenant_id)
    return {t[n] for n in (REGISTRY_TABLE_NAME, HISTORY_TABLE_NAME) if n in t}


_HISTORY_MSG = ("Usage history is recorded by edablo's hourly measurement and is "
                "read-only here.")
_ROWS_MSG = ("Customer registry rows are created, suspended and removed on the "
             "Customers page, not edited as table rows.")


def refuse_registry_row_change(table_id, tenant_id):
    """Create / duplicate / delete of a registry or usage-history row."""
    if is_registry(table_id, tenant_id):
        raise HTTPException(403, _ROWS_MSG)
    if is_history(table_id, tenant_id):
        raise HTTPException(403, _HISTORY_MSG)


# T2660: how a value LOOKS. The stored value is the same before and after, so the
# code that reads the field cannot tell. Decimal places are not here: fewer of
# them rounds what is stored.
_DISPLAY_KEYS = frozenset({"number_separator", "number_prefix", "number_suffix", "description"})


def _display_only(body, before) -> bool:
    """True when every key in `body` that differs from the stored field is a
    display key. The field editor sends the whole definition, so a key that is
    PRESENT says nothing; only a different value does."""
    if not isinstance(body, dict) or not isinstance(before, dict):
        return False
    return all(k in _DISPLAY_KEYS or (k in before and before[k] == v)
               for k, v in body.items())


def _is_plan_link_side(field_id) -> bool:
    """Is this the Plans side of the registry's Plan link? Both sides are one relation."""
    from . import plan_limits as pl
    from .pg import pg_connect
    from .schema_lookup import link_meta
    conn = pg_connect(connect_timeout=4)
    try:
        meta = link_meta(conn.cursor(), pl._fid(pl.T_PLAN))
    finally:
        conn.close()
    return bool(meta) and meta[2] is not None and int(meta[2]) == int(field_id)


def refuse_registry_schema_change(table_id, tenant_id, field_id=None, body=None, before=None):
    """Raw Data schema edits on the registry, Plans and the usage history.
    field_id=None = a TABLE-level change (rename/delete), refused outright; with
    a field id, refused when the code reads that field (every history field).
    T2660: a field UPDATE passes `body` and `before` (a callable returning the
    stored field), and a change of the display alone goes through."""
    reg, plans, hist = (is_registry(table_id, tenant_id),
                        _is_named(table_id, tenant_id, PLANS_TABLE_NAME),
                        is_history(table_id, tenant_id))
    if not (reg or plans or hist):
        return
    if field_id is None:
        raise HTTPException(403, "This table is managed by edablo "
                                 "and cannot be renamed or deleted.")
    try:
        fid = int(field_id)
    except (TypeError, ValueError):
        return
    from . import plan_limits as pl
    read = (code_read_field_ids() if reg else pl.PLANS_CODE_READ if plans else None)
    if read is None or fid in read or (plans and _is_plan_link_side(fid)):
        if body is not None and before is not None and _display_only(body, before()):
            return
        raise HTTPException(403, "This field is read by edablo itself. You can change its "
                                 "number format (separator, prefix, suffix) and description, "
                                 "but not its name, type or decimal places, and you cannot delete it.")
