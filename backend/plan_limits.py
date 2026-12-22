# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/plan_limits.py -- T723 S4: a customer's EFFECTIVE limits.
#
# the maintainer's model (2026-10-24): a customer has a PLAN (table `Plans`, app 271) and
# may carry per-customer OVERRIDES on its registry row (table 935). The rule is
# one line, and every reader goes through `resolve`:
#
#     override (non-empty)  >  the linked plan's value  >  the legacy field
#
# Only `max_databases` HAS a legacy field (11726, set by the Customers page
# since T38). The other limits are new, so with no override and no plan they are
# None = "no limit recorded", never 0 -- a 0 would read as "nothing allowed".
#
# Ids, not names, like every registry read in tenant_manager: a rename in Raw
# Data must not break the resolver. platform_tables locks the TYPE of every
# field listed here (and the values of the usage_* columns, which only the
# collector writes).
from __future__ import annotations

# A credit is a unit of the customer's PRICE, not of our cost (the maintainer 2026-10-25):
# 1 credit = EUR 0.01, priced at AI_MARKUP times the model cost. USD is taken 1:1
# as EUR (the dollar is the weaker currency, so the margin stays >= AI_MARKUP).
# Here, not in usage_collector, so the live budget gate (ai_budget, T2109) and the
# hourly collector convert with ONE number.
CREDIT_EUR = 0.01
AI_MARKUP = 2
EUR_PER_USD = 1.0
CREDITS_PER_USD = AI_MARKUP * EUR_PER_USD / CREDIT_EUR      # 200

# T2340: every id below comes from control_plane -- on our servers exactly the
# values this file used to spell (Plans 1282, registry 935, relation 1663,
# field_158xx); in a self-hosted installation the ids its own Baserow assigned.
from . import control_plane as _cp

# -- Plans -------------------------------------------------------------------
P_TBL = _cp.table("plans")
P_NAME = _cp.field("plans", "name")
P_ACTIVE = _cp.field("plans", "active")

# -- registry: the plan link and its many-to-many relation --------------------
R_TBL = _cp.table("tenants")
R_TENANT = _cp.field("tenants", "tenant_id")
T_PLAN = _cp.field("tenants", "plan")
PLAN_REL = _cp.relation("tenants.plan")       # (table<registry>model_id, table<plans>model_id)
PLAN_REL_REGISTRY = _cp.relation_column("tenants")
PLAN_REL_PLAN = _cp.relation_column("plans")

_LIMIT_KEYS = ("included_users", "max_users", "max_records", "max_storage_gb",
               "ai_credits", "max_databases", "traffic_gb")
# limit key -> (registry override field, plan field)
LIMITS = {k: (_cp.field("tenants", "ov_" + k), _cp.field("plans", k)) for k in _LIMIT_KEYS}
PLAN_PRICES = (_cp.field("plans", "price_base"),          # base / per user -- read by billing (T726)
               _cp.field("plans", "price_per_user"))

# usage_* (latest measurement) -- written ONLY by the usage collector (S1).
_USAGE_KEYS = ("measured_at", "records_total", "largest_table_rows", "storage_files_mb",
               "storage_db_mb", "databases", "users_total", "users_active_30d",
               "last_login", "ai_credits_mtd", "requests_mtd", "traffic_mb_mtd",
               "automations", "webhooks", "api_tokens", "snapshots_mb")
USAGE_FIELDS = {k: _cp.field("tenants", "usage_" + k) for k in _USAGE_KEYS}

# -- Tenant usage: history, written ONLY by the collector ---------------------
U_TBL_ID = _cp.table_id("usage")


def _fid(col: str) -> int:
    return int(col.rsplit("_", 1)[1])


# platform_tables reads these two sets.
REGISTRY_VALUE_LOCKED = {_fid(c) for c in USAGE_FIELDS.values()}
REGISTRY_CODE_READ = ({_fid(T_PLAN)} | {_fid(o) for o, _ in LIMITS.values()}
                      | REGISTRY_VALUE_LOCKED)
PLANS_CODE_READ = ({_fid(P_NAME), _fid(P_ACTIVE)} | {_fid(p) for _, p in LIMITS.values()}
                   | {_fid(c) for c in PLAN_PRICES})


def _num(v):
    if v in (None, ""):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return int(f) if f.is_integer() else f


def resolve(override, plan_value, legacy=None):
    """override > plan > legacy; each step only when the previous is empty."""
    for v in (override, plan_value, legacy):
        n = _num(v)
        if n is not None:
            return n
    return None


def overlay(cur) -> dict:
    """{tenant key: {"plan": name|None, "limits": {key: value|None}}} for every
    registry row, from ONE query. A tenant linked to several plans takes the
    lowest plan id (deterministic; the UI should keep it to one)."""
    keys = list(LIMITS)
    ukeys = list(USAGE_FIELDS)
    sel = ", ".join(f"t.{LIMITS[k][0]}, p.{LIMITS[k][1]}" for k in keys)
    usel = ", ".join(f"t.{USAGE_FIELDS[k]}" for k in ukeys)
    cur.execute(
        f"SELECT DISTINCT ON (t.id) t.{R_TENANT}, p.{P_NAME}, {sel}, {usel}, p.id "
        f"FROM {R_TBL} t "
        f"LEFT JOIN {PLAN_REL} r ON r.{PLAN_REL_REGISTRY} = t.id "
        f"LEFT JOIN {P_TBL} p ON p.id = r.{PLAN_REL_PLAN} AND NOT p.trashed "
        f"WHERE NOT t.trashed ORDER BY t.id, p.id NULLS LAST")
    out = {}
    for row in cur.fetchall():
        key = (row[0] or "").strip().lower()
        if not key:
            continue
        vals = row[2:2 + 2 * len(keys)]
        uvals = row[2 + 2 * len(keys):2 + 2 * len(keys) + len(ukeys)]
        plan_id = row[2 + 2 * len(keys) + len(ukeys)] if len(row) > 2 + 2 * len(keys) + len(ukeys) else None
        out[key] = {"plan": row[1] or None,
                    # T2273: the raw halves of the rule, so the Customers editor can show
                    # "from the plan" and "override" next to the effective value.
                    "plan_id": int(plan_id) if plan_id is not None else None,
                    "overrides": {k: _num(vals[2 * i]) for i, k in enumerate(keys)},
                    "plan_limits": {k: _num(vals[2 * i + 1]) for i, k in enumerate(keys)},
                    "limits": {k: resolve(vals[2 * i], vals[2 * i + 1])
                               for i, k in enumerate(keys)},
                    # the latest measurement (S1); dates stay as returned
                    "usage": {k: (_num(v) if k not in ("measured_at", "last_login") else v)
                              for k, v in zip(ukeys, uvals)}}
    return out


# -- T2273: writing overrides from the Customers page -------------------------
# Minimum per key and whether the Baserow field takes decimals (t723_s4_schema:
# N1 = one decimal place for storage and traffic, N0 = whole numbers elsewhere).
# included_users may legitimately be 0 (a plan that bills every user); every
# other limit at 0 would read as "nothing allowed", so it starts above zero.
LIMIT_SPEC = {
    "included_users": {"min": 0, "decimals": 0},
    "max_users":      {"min": 1, "decimals": 0},
    "max_records":    {"min": 1, "decimals": 0},
    "max_storage_gb": {"min": 0.1, "decimals": 1},
    "ai_credits":     {"min": 1, "decimals": 0},
    "max_databases":  {"min": 1, "decimals": 0},
    "traffic_gb":     {"min": 0.1, "decimals": 1},
}


def validate_override(key, value):
    """None -> None (clear the override). Otherwise the value normalised to the
    field's precision. Raises KeyError for an unknown key and ValueError for a
    value that is not a number or is below the key's minimum."""
    if key not in LIMIT_SPEC:
        raise KeyError(key)
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool):
        raise ValueError(f"{key}: not a number")
    try:
        f = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{key}: not a number")
    if f != f or f in (float("inf"), float("-inf")):
        raise ValueError(f"{key}: not a number")
    spec = LIMIT_SPEC[key]
    f = round(f, spec["decimals"])
    if spec["decimals"] == 0 and float(value) != f:
        raise ValueError(f"{key}: must be a whole number")
    if f < spec["min"]:
        raise ValueError(f"{key}: must be at least {spec['min']}")
    return int(f) if spec["decimals"] == 0 else f


def list_plans(cur, active_only=True) -> list[dict]:
    """Plans (table 1282) as [{id, name, active, limits:{key: value|None}}]."""
    keys = list(LIMITS)
    sel = ", ".join(LIMITS[k][1] for k in keys)
    cur.execute(f"SELECT id, {P_NAME}, {P_ACTIVE}, {sel} FROM {P_TBL} "
                f"WHERE NOT trashed ORDER BY id")
    out = []
    for row in cur.fetchall():
        if active_only and not row[2]:
            continue
        out.append({"id": int(row[0]), "name": row[1] or f"Plan {row[0]}",
                    "active": bool(row[2]),
                    "limits": {k: _num(v) for k, v in zip(keys, row[3:])}})
    return out
