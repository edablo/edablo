# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/control_plane.py -- T2340 (epic T719): the ONE place that knows the ids
# of the control plane (the Baserow workspace / database / tables / fields the
# panel itself is built on: the tenant registry, the write-token store, plans,
# usage history, the backlog).
#
# WHY. Until T2340 those ids were literals spread over six modules
# (tenant_manager, tenant_users, plan_limits, baserow_identity, usage_collector,
# baserow_admin, backlog_store): `database_table_935`, `field_11685`, workspace
# 161 ... They are the ids Baserow happened to hand out on OUR instance. A
# self-hosted installation starts from an empty Baserow and gets different ones,
# so the literals had to become a lookup.
#
# HOW IT RESOLVES
#   EDABLO_MODE unset / multi  -> DEFAULTS below: byte-for-byte the constants the
#       code carried before. Nothing is read from the database, so our servers
#       cannot change behaviour (and cannot fail to start on a database hiccup).
#   EDABLO_MODE=single         -> the map the first-run bootstrap
#       (backend/bootstrap.py) wrote to `panel.control_plane` after creating the
#       tables in that installation's own Baserow. Loaded ONCE, at import.
#   EDABLO_SELF_HOSTED=1 (T2358) -> the same, whatever EDABLO_MODE says: a
#       self-hosted installation for MANY companies starts from an empty Baserow
#       too. The image sets the variable; our servers never do, so `multi` there
#       still means DEFAULTS.
#
# The stored document also carries the installation's MODE once it has one
# (`"mode": "single" | "multi"`, T2358). An installation switched from one company
# to many keeps EDABLO_MODE=single in its .env, and the stored value wins:
# `stored_mode()` is what edablo_mode.mode() asks.
#
# IN `single` THERE IS NO FALLBACK TO DEFAULTS, AND THAT IS DELIBERATE. An id that
# the map does not carry resolves to 0 -- `database_table_0`, `field_0` -- which
# can never exist (Baserow's sequences start at 1), so a read of it FAILS instead
# of landing on whatever table 850 happens to be in the customer's Baserow. Our
# 850 is a legacy users table carrying password hashes; theirs would be a table
# of their own data read as one. The legacy tables (panel_users, platform_users)
# and the backlog are never created in a self-hosted installation and therefore
# always resolve to 0 there.
#
# Consumers keep their module-level constants (`_T_TBL`, `_T_ID`, ...) and only
# take the VALUE from here, so every f-string and importer is unchanged. That
# fixes one rule of order: this module must hold the final map BEFORE any of
# them is imported. In `single` that is main.py's job (it runs the bootstrap at
# the very top); a consumer imported earlier would have frozen zeros, and
# `assert_ready()` says so out loud instead of serving an empty registry.
#
# This module is a LEAF: os, json, and (in single, lazily) pg. It must never
# import a module that reads it.
from __future__ import annotations

import json
import os

# The SHAPE of the stored id document (keys: workspace, app, tables, fields,
# relations) -- NOT the schema version of the installation. That one is the
# ledger in backend/migrations.py (T2341): a table or field added to SCHEMA
# below reaches an installed control plane through a migration there, never by
# bumping this number.
SCHEMA_VERSION = 1

STORE_TABLE = "panel.control_plane"
MAP_KEY = "ids"

WORKSPACE_NAME = "EDABLO system"
DATABASE_NAME = "EDABLO control plane"

N0 = {"type": "number", "number_decimal_places": 0, "number_negative": False}
N1 = {"type": "number", "number_decimal_places": 1, "number_negative": False}
N2 = {"type": "number", "number_decimal_places": 2, "number_negative": False}
DT = {"type": "date", "date_format": "ISO", "date_include_time": True,
      "date_time_format": "24"}
TXT = {"type": "text"}
LONG = {"type": "long_text"}
BOOL = {"type": "boolean"}


def _link(table_key, related=False):
    """A link_row spec whose target is another control-plane table, named by key;
    the bootstrap swaps in the real table id."""
    return {"type": "link_row", "link_row_table": table_key, "has_related_field": related}


# What a self-hosted installation needs, in creation order. Each field is
# (key the code uses, the field's name in Baserow, the Baserow field spec). The
# FIRST field of a table is its primary. Names match our own control plane so
# the two are the same shape to anyone reading them in Baserow; the code never
# reads a name, only the id stored under the key.
SCHEMA = [
    ("plans", "Plans", [
        ("name", "Name", TXT),
        ("price_base", "Price base / month", N2),
        ("price_per_user", "Price per user / month", N2),
        ("included_users", "Included users", N0),
        ("max_users", "Max users", N0),
        ("max_records", "Max records", N0),
        ("max_storage_gb", "Max storage GB", N1),
        ("ai_credits", "AI credits / month", N0),
        ("max_databases", "Max databases", N0),
        ("traffic_gb", "Traffic GB / month", N1),
        ("active", "Active", BOOL),
    ]),
    ("tenants", "tenants", [
        ("tenant_id", "tenant_id", TXT),
        ("name", "name", TXT),
        ("baserow_app_id", "baserow_app_id", N0),
        ("active", "active", BOOL),
        ("branding", "branding", LONG),
        ("subdomain", "subdomain", TXT),
        ("users_table_id", "users_table_id", N0),
        ("extra_app_ids", "extra_app_ids", LONG),
        ("max_databases", "max_databases", N0),
        ("workspace_id", "workspace_id", N0),
        ("plan", "Plan", _link("plans", related=True)),
        ("ov_included_users", "Included users (override)", N0),
        ("ov_max_users", "Max users (override)", N0),
        ("ov_max_records", "Max records (override)", N0),
        ("ov_max_storage_gb", "Max storage GB (override)", N1),
        ("ov_ai_credits", "AI credits / month (override)", N0),
        ("ov_max_databases", "Max databases (override)", N0),
        ("ov_traffic_gb", "Traffic GB / month (override)", N1),
        ("usage_measured_at", "usage_measured_at", DT),
        ("usage_records_total", "usage_records_total", N0),
        ("usage_largest_table_rows", "usage_largest_table_rows", N0),
        ("usage_storage_files_mb", "usage_storage_files_mb", N1),
        ("usage_storage_db_mb", "usage_storage_db_mb", N1),
        ("usage_databases", "usage_databases", N0),
        ("usage_users_total", "usage_users_total", N0),
        ("usage_users_active_30d", "usage_users_active_30d", N0),
        ("usage_last_login", "usage_last_login", DT),
        ("usage_ai_credits_mtd", "usage_ai_credits_mtd", N0),
        ("usage_requests_mtd", "usage_requests_mtd", N0),
        ("usage_traffic_mb_mtd", "usage_traffic_mb_mtd", N1),
        ("usage_automations", "usage_automations", N0),
        ("usage_webhooks", "usage_webhooks", N0),
        ("usage_api_tokens", "usage_api_tokens", N0),
        ("usage_snapshots_mb", "usage_snapshots_mb", N1),
    ]),
    ("user_tokens", "baserow_user_tokens", [
        ("ref", "ref", TXT),
        ("tenant_id", "tenant_id", TXT),
        ("user_key", "user_key", TXT),
        ("token_enc", "token_enc", LONG),
        ("baserow_user_id", "baserow_user_id", N0),
        ("workspace_id", "workspace_id", N0),
        ("baserow_email", "baserow_email", TXT),
        ("active", "active", BOOL),
        ("updated_at", "updated_at", N0),
        ("baserow_token_id", "baserow_token_id", N0),
    ]),
    ("usage", "Tenant usage", [
        ("key", "Key", TXT),
        ("tenant", "Tenant", _link("tenants")),
        ("measured_at", "Measured at", DT),
        ("records_total", "Records total", N0),
        ("largest_table_rows", "Largest table rows", N0),
        ("storage_files_mb", "Storage files MB", N1),
        ("storage_db_mb", "Storage DB MB", N1),
        ("databases", "Databases", N0),
        ("users_total", "Users total", N0),
        ("users_active_30d", "Users active 30d", N0),
        ("last_login", "Last login", DT),
        ("ai_credits_mtd", "AI credits used (MTD)", N0),
        ("requests", "Requests", N0),
        ("traffic_mb", "Traffic MB", N1),
        ("automations", "Automations", N0),
        ("webhooks", "Webhooks", N0),
        ("api_tokens", "API tokens", N0),
        ("snapshots_mb", "Snapshots MB", N1),
    ]),
]

# ── today's ids on OUR instance (app 271). Used verbatim when EDABLO_MODE is
# unset / multi. `test_control_plane.py` pins every one of them, so an edit here
# is a visible act and not a typo. ────────────────────────────────────────────
DEFAULTS = {
    "workspace": 161,
    "app": 271,
    "tables": {
        "tenants": 935, "plans": 1282, "usage": 1283, "user_tokens": 939,
        # never created in a self-hosted installation (resolve to 0 in `single`):
        "platform_users": 936, "panel_users": 850, "tickets": 1079, "slices": 1080,
    },
    "fields": {
        "tenants": {
            "tenant_id": 11685, "name": 11688, "baserow_app_id": 11689, "active": 11690,
            "branding": 11691, "subdomain": 11692, "users_table_id": 11693,
            "extra_app_ids": 11725, "max_databases": 11726, "workspace_id": 11751,
            "plan": 15822,
            "ov_included_users": 15824, "ov_max_users": 15825, "ov_max_records": 15826,
            "ov_max_storage_gb": 15827, "ov_ai_credits": 15828, "ov_max_databases": 15829,
            "ov_traffic_gb": 15830,
            "usage_measured_at": 15835, "usage_records_total": 15836,
            "usage_largest_table_rows": 15837, "usage_storage_files_mb": 15838,
            "usage_storage_db_mb": 15839, "usage_databases": 15840,
            "usage_users_total": 15841, "usage_users_active_30d": 15842,
            "usage_last_login": 15843, "usage_ai_credits_mtd": 15844,
            "usage_requests_mtd": 15845, "usage_traffic_mb_mtd": 15846,
            "usage_automations": 15847, "usage_webhooks": 15848,
            "usage_api_tokens": 15849, "usage_snapshots_mb": 15850,
        },
        "plans": {
            "name": 15811, "price_base": 15812, "price_per_user": 15813,
            "included_users": 15814, "max_users": 15815, "max_records": 15816,
            "max_storage_gb": 15817, "ai_credits": 15818, "max_databases": 15819,
            "traffic_gb": 15820, "active": 15821,
        },
        "usage": {
            "key": 15851, "tenant": 15852, "measured_at": 15853, "records_total": 15854,
            "largest_table_rows": 15855, "storage_files_mb": 15856, "storage_db_mb": 15857,
            "databases": 15858, "users_total": 15859, "users_active_30d": 15860,
            "last_login": 15861, "ai_credits_mtd": 15862, "requests": 15863,
            "traffic_mb": 15864, "automations": 15865, "webhooks": 15866,
            "api_tokens": 15867, "snapshots_mb": 15868,
        },
        "user_tokens": {
            "ref": 11727, "tenant_id": 11730, "user_key": 11731, "token_enc": 11732,
            "baserow_user_id": 11733, "workspace_id": 11734, "baserow_email": 11735,
            "active": 11736, "updated_at": 11737, "baserow_token_id": 15502,
        },
        "platform_users": {
            "email": 11694, "password_hash": 11697, "name": 11698, "active": 11699,
            "developer": 11700,
        },
        "panel_users": {
            "email": 8441, "password_hash": 8444, "tenant_id": 8445, "role": 8446,
            "name": 8447, "active": 8448, "avatar": 11660, "must_reset": 11661,
            "invite": 11662, "invite_exp": 11663, "last_login": 11664, "last_ip": 11665,
        },
    },
    # link_row many-to-many tables: database_relation_<id>
    "relations": {"tenants.plan": 1663},
}

_EMPTY = {"workspace": 0, "app": 0, "tables": {}, "fields": {}, "relations": {}}

_IDS: dict = {}
_SOURCE = "unloaded"      # "defaults" | "database" | "missing"


def _env_single() -> bool:
    return (os.environ.get("EDABLO_MODE") or "").strip().lower() == "single"


def _self_hosted() -> bool:
    """A self-hosted installation: ids come from the database, never DEFAULTS.
    EDABLO_MODE=single implies it (T2340); EDABLO_SELF_HOSTED says it for an
    installation that serves many companies (T2358). Not in edablo_mode: that
    module imports FastAPI, and this one has to stay importable by a bare script."""
    if _env_single():
        return True
    return (os.environ.get("EDABLO_SELF_HOSTED") or "").strip().lower() in ("1", "true", "yes", "on")


def _single() -> bool:
    """ONE company: self-hosted, EDABLO_MODE=single, and not switched to many since."""
    return _env_single() and stored_mode() != "multi"


def stored_mode() -> str:
    """The mode recorded in this installation's database: 'single', 'multi', or ''
    when none is recorded (our servers; an installation older than T2358)."""
    v = _IDS.get("mode") if isinstance(_IDS, dict) else None
    return v if v in ("single", "multi") else ""


def read_store(cur):
    """The stored document under `key` MAP_KEY, or None. `cur` is any cursor on
    the Baserow database; never raises on a missing table."""
    cur.execute("SELECT to_regclass(%s)", (STORE_TABLE,))
    if cur.fetchone()[0] is None:
        return None
    cur.execute(f"SELECT value FROM {STORE_TABLE} WHERE key = %s", (MAP_KEY,))
    row = cur.fetchone()
    if not row:
        return None
    doc = row[0]
    if isinstance(doc, str):
        doc = json.loads(doc)
    return doc if isinstance(doc, dict) else None


def write_store(cur, doc: dict) -> None:
    """Upsert the document. The caller commits."""
    cur.execute("CREATE SCHEMA IF NOT EXISTS panel")
    cur.execute(f"CREATE TABLE IF NOT EXISTS {STORE_TABLE} ("
                "key text PRIMARY KEY, value jsonb NOT NULL, "
                "updated_at timestamptz NOT NULL DEFAULT now())")
    cur.execute(f"INSERT INTO {STORE_TABLE} (key, value) VALUES (%s, %s) "
                "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()",
                (MAP_KEY, json.dumps(doc)))


def _load_from_database():
    from .pg import _direct_connect
    conn = _direct_connect(_apply_snapshot=False, connect_timeout=5)
    try:
        cur = conn.cursor()
        return read_store(cur)
    finally:
        conn.close()


def load(force: bool = False) -> str:
    """(Re)build the id map and return its source. Called at import; the bootstrap
    calls it again with force=True after writing the map."""
    global _IDS, _SOURCE
    if _SOURCE != "unloaded" and not force:
        return _SOURCE
    if not _self_hosted():
        _IDS, _SOURCE = DEFAULTS, "defaults"
        return _SOURCE
    doc = None
    try:
        doc = _load_from_database()
    except Exception as e:   # noqa: BLE001 -- reported; `missing` is the visible outcome
        print(f"[control_plane] id map not readable: {e}", flush=True)
    if doc:
        _IDS, _SOURCE = doc, "database"
    else:
        _IDS, _SOURCE = _EMPTY, "missing"
    return _SOURCE


def source() -> str:
    return _SOURCE


def assert_ready() -> None:
    """Raise unless the map is usable. In `multi` always passes."""
    if _SOURCE == "missing":
        raise RuntimeError(
            "self-hosted: the control-plane id map is not in the database "
            f"({STORE_TABLE}). It is written by the first-run bootstrap "
            "(python3 -m backend.bootstrap), which main.py runs before anything "
            "else -- this module was read too early, or the bootstrap was skipped.")


def stored_schema_version() -> int:
    try:
        return int(_IDS.get("schema_version") or 0)
    except (TypeError, ValueError):
        return 0


# ── lookups ──────────────────────────────────────────────────────────────────
def _int(v) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def workspace_id() -> int:
    return _int(_IDS.get("workspace"))


def app_id() -> int:
    return _int(_IDS.get("app"))


def table_id(table: str) -> int:
    """Baserow table id, 0 when this installation does not have the table."""
    return _int((_IDS.get("tables") or {}).get(table))


def table(table_key: str) -> str:
    """`database_table_<id>` -- the PG table name."""
    return f"database_table_{table_id(table_key)}"


def field_id(table_key: str, field_key: str) -> int:
    return _int(((_IDS.get("fields") or {}).get(table_key) or {}).get(field_key))


def field(table_key: str, field_key: str) -> str:
    """`field_<id>` -- the PG column name and the Baserow REST key."""
    return f"field_{field_id(table_key, field_key)}"


def relation(name: str) -> str:
    """`database_relation_<id>` -- the many-to-many table behind a link_row field."""
    return f"database_relation_{_int((_IDS.get('relations') or {}).get(name))}"


def relation_column(table_key: str) -> str:
    """The column of a relation table that points at `table_key`'s rows."""
    return f"table{table_id(table_key)}model_id"


load()
