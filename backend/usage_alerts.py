# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/usage_alerts.py -- T723 S7: 80% / 100% of a customer's limits.
#
# DISPLAY AND NOTIFY ONLY. Nothing here blocks a write; a customer over a limit
# keeps working exactly as before. The levels feed two readers:
#   * the Customers page (badges per customer),
#   * the hourly collector, which notifies the operator when a level RISES
#     (none -> 80, 80 -> 100, none -> 100). Staying at a level is silent, and
#     falling back below it only re-arms the alert -- one message per crossing,
#     not one per hour.
#
# Limits are the EFFECTIVE ones (plan_limits: override > plan > legacy); a limit
# with no value never alerts. `max_databases` is deliberately NOT here: creating
# a base is already refused at the limit (tenant_max_databases), so "1 of 1" is
# the normal state of every single-base customer and would alert all of them.
from __future__ import annotations

WARN, FULL = 80, 100

# key, label, usage -> value in the limit's unit, limit key
METRICS = (
    ("records", "Records", lambda u: u.get("records_total"), "max_records"),
    ("storage", "Storage GB",
     lambda u: None if u.get("storage_files_mb") is None and u.get("storage_db_mb") is None
     else round((float(u.get("storage_files_mb") or 0) + float(u.get("storage_db_mb") or 0)) / 1000, 2),
     "max_storage_gb"),
    ("users", "Users", lambda u: u.get("users_total"), "max_users"),
    ("ai", "AI credits (month)", lambda u: u.get("ai_credits_mtd"), "ai_credits"),
    ("traffic", "Traffic GB (month)",
     lambda u: None if u.get("traffic_mb_mtd") is None else round(float(u["traffic_mb_mtd"]) / 1000, 2),
     "traffic_gb"),
)


def _measure(used, lim):
    """(pct, level) of `used` against `lim`, or None when there is no usable
    limit (empty, non-numeric or <= 0) or nothing measured yet."""
    if lim in (None, "") or used is None:
        return None
    try:
        lim_f, used_f = float(lim), float(used)
    except (TypeError, ValueError):
        return None
    if lim_f <= 0:
        return None
    pct = round(100 * used_f / lim_f)
    return pct, (FULL if used_f >= lim_f else WARN if pct >= WARN else 0)


def levels(usage: dict, limits: dict) -> list:
    """[{key, label, used, limit, pct, level}] for every metric at >= 80%."""
    out = []
    for key, label, get, lim_key in METRICS:
        lim = (limits or {}).get(lim_key)
        used = get(usage or {})
        m = _measure(used, lim)
        if m and m[1]:
            out.append({"key": key, "label": label, "used": used, "limit": lim,
                        "pct": m[0], "level": m[1]})
    return out


# T723 S8: what the customer's own Usage page draws -- EVERY metric, with or
# without a limit, plus databases. Databases are shown ("1 of 1" tells the owner
# why a second base is refused) but never alerted, see the header.
SHOWN = METRICS + (
    ("databases", "Databases", lambda u: u.get("databases"), "max_databases"),
)


def meters(usage: dict, limits: dict) -> list:
    """[{key, label, used, limit, pct, level}] for every metric in SHOWN.
    `limit`/`pct` are None when no limit is recorded ("no limit"), `used` is
    None before the first measurement."""
    out = []
    for key, label, get, lim_key in SHOWN:
        lim = (limits or {}).get(lim_key)
        used = get(usage or {})
        m = _measure(used, lim)
        if m and key == "databases":
            # a base beyond the limit cannot be created, so "1 of 1" is the
            # normal full state, not a warning; only OVER the limit (a lowered
            # limit) is red.
            m = (m[0], FULL if m[0] > FULL else 0)
        out.append({"key": key, "label": label, "used": used,
                    "limit": lim if lim not in ("",) else None,
                    "pct": m[0] if m else None, "level": m[1] if m else 0})
    return out


def rises(prev: dict, now_levels: list) -> tuple:
    """(alerts to send, new state {metric: level}). `prev` is the last state."""
    cur = {a["key"]: a["level"] for a in now_levels}
    send = [a for a in now_levels if a["level"] > int((prev or {}).get(a["key"], 0))]
    return send, cur


def message(rows: list) -> str:
    """One Telegram message for every customer that crossed a level this run.
    rows = [(tenant_id, name, [alert, ...]), ...]."""
    lines = ["edablo — limity klientów"]
    for tid, name, alerts in rows:
        lines.append("")
        lines.append(f"{name} ({tid})")
        for a in alerts:
            mark = "🔴 100%" if a["level"] >= FULL else "🟡 80%"
            lines.append(f"  {mark} {a['label']}: {a['used']} / {a['limit']} ({a['pct']}%)")
    lines.append("")
    lines.append("Tylko informacja — nic nie jest blokowane.")
    return "\n".join(lines)
