# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/usage_collector.py -- T723 S1/S5/S6: the hourly usage measurement.
#
#   cd /path/to/edablo && python3 -m backend.usage_collector [--dry-run]
#   (systemd: edablo-usage-collect.timer on the production box, hourly)
#
# For every tenant in the registry it measures COUNTS AND SIZES ONLY -- the T83
# line: no row content leaves Postgres, every number below is an aggregate the
# database computes (COUNT, SUM of sizes, pg_total_relation_size). It then
#   * writes ONE row per tenant per hour to `Tenant usage` (1283), key
#     "<tenant> · YYYY-MM-DD HH:00" (Europe/Warsaw). A rerun inside the same hour
#     UPDATES that row instead of adding a second -- idempotent by key;
#   * writes the same numbers to the tenant's usage_* columns on the registry
#     (935), so a designer tile can show "now" without a rollup.
#
# Requests / traffic (S5) come from the edge access log (usage_traffic). The
# window is [previous run, now); its end is kept in a small state file, so the
# history row carries the interval and the registry carries month-to-date.
# AI credits (S6) are summed from panel.ai_usage, which anthropic_client already
# records for every call. A credit is a unit of the customer's PRICE, not of
# our cost (the maintainer 2026-10-25): 1 credit = EUR 0.01, priced at AI_MARKUP times
# the model cost -- see CREDITS_PER_USD.
#
# T2149: the file total walks the JSON of every row of every file field, and on the
# largest tenant it is most of what this job asks of Postgres (northwind 0.66 s of 1.2 s for
# all 27 tenants, measured on production on 2026-11-06). It runs on the first run of each day
# and the hourly rows carry that value. Row counts stay exact and hourly on purpose:
# count(*) took 0.14 s in total (index-only scans), while pg_class.reltuples was 16% too
# high on northwind, 76% on sandbox and fourfold on the demos, because it counts trashed rows
# and goes stale on small tables -- and records_total feeds the limit alerts.
#
# A tenant that cannot be measured (no app, a table vanished mid-run) is logged
# and skipped; the others are still written. Any failure ends the run with exit
# 1 and an ERROR log line, which GlitchTip receives when GLITCHTIP_BACKEND_DSN is
# set (same DSN as the app).
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from .atomic_json import write_json_atomic   # T2443
from . import plan_limits as pl
from . import usage_alerts
from . import tenant_manager as tm
from . import usage_traffic
from .baserow_admin import _br_j
from .pg import pg_connect
from .platform_tables import hidden_table_ids

log = logging.getLogger("usage_collector")
TZ = ZoneInfo("Europe/Warsaw")
# credits <-> USD: plan_limits.CREDITS_PER_USD (shared with ai_budget, T2109)
CREDITS_PER_USD = pl.CREDITS_PER_USD
STATE_FILE = os.environ.get(
    "EDABLO_USAGE_STATE", "/srv/edablo-data/_runtime/usage_collector.json")
FIRST_WINDOW_DAYS = 14          # the access log keeps 14 days (T1799)
# S7: the n8n workflow "EDABLO · KLIENCI - alert limitów zużycia" posts to the
# operator channel "edablo powiadomienia". Not a secret; the secret is the header.
ALERT_URL = os.environ.get("USAGE_ALERT_WEBHOOK_URL", "")

# Tenant usage field ids, by key. T2340: from control_plane (ours: 15851..15868).
from . import control_plane as _cp   # noqa: E402
U = {k: _cp.field_id("usage", k) for k in (
    "key", "tenant", "measured_at", "records_total", "largest_table_rows",
    "storage_files_mb", "storage_db_mb", "databases", "users_total", "users_active_30d",
    "last_login", "ai_credits_mtd", "requests", "traffic_mb", "automations", "webhooks",
    "api_tokens", "snapshots_mb")}


def _mb(n) -> float:
    return round(float(n or 0) / 1_000_000, 1)   # PG sums arrive as Decimal


def _one(cur, sql, args=()):
    cur.execute(sql, args)
    r = cur.fetchone()
    return r[0] if r else None


def _regclass(cur, name) -> bool:
    return _one(cur, "SELECT to_regclass(%s) IS NOT NULL", (name,))


def carried_files_mb(state, tenant_id, day):
    """Today's file total for this tenant if a run already measured it, else None
    (first run of the day, or a tenant not measured yet)."""
    if state.get("files_day") != day:
        return None
    return (state.get("files_mb") or {}).get(tenant_id)


def measure_tables(cur, tenant_id, app_ids, files_mb=None):
    """records_total, largest_table_rows, storage_db_mb, storage_files_mb.
    `files_mb` not None: keep that file total instead of computing it (T2149)."""
    hidden = hidden_table_ids(tenant_id)
    cur.execute("SELECT id FROM database_table WHERE database_id = ANY(%s) AND NOT trashed",
                (app_ids,))
    tids = [r[0] for r in cur.fetchall() if r[0] not in hidden]
    total = largest = db_bytes = 0
    for t in tids:
        if not _regclass(cur, f"database_table_{t}"):
            continue
        n = _one(cur, f"SELECT count(*) FROM database_table_{t} WHERE NOT trashed")
        total += n
        largest = max(largest, n)
        db_bytes += _one(cur, "SELECT pg_total_relation_size(%s)", (f"database_table_{t}",)) or 0
    # Link junctions belong to the tenant's storage too.
    cur.execute(
        "SELECT DISTINCT l.link_row_relation_id FROM database_linkrowfield l "
        "JOIN database_field f ON f.id = l.field_ptr_id "
        "WHERE f.table_id = ANY(%s) AND NOT f.trashed", (tids or [0],))
    for (rel,) in cur.fetchall():
        if rel and _regclass(cur, f"database_relation_{rel}"):
            db_bytes += _one(cur, "SELECT pg_total_relation_size(%s)",
                             (f"database_relation_{rel}",)) or 0
    if files_mb is not None:
        return {"records_total": total, "largest_table_rows": largest,
                "storage_db_mb": _mb(db_bytes), "storage_files_mb": files_mb}
    # Files: the size Baserow stored with each file, summed per DISTINCT file
    # name, computed inside Postgres -- only the total comes back.
    cur.execute(
        "SELECT f.table_id, f.id FROM database_field f "
        "JOIN django_content_type ct ON ct.id = f.content_type_id "
        "WHERE ct.model = 'filefield' AND NOT f.trashed AND f.table_id = ANY(%s)",
        (tids or [0],))
    parts = [f"SELECT e->>'name' AS n, (e->>'size')::bigint AS s FROM database_table_{t} r, "
             f"jsonb_array_elements(CASE WHEN jsonb_typeof(r.field_{f}) = 'array' "
             f"THEN r.field_{f} ELSE '[]'::jsonb END) e WHERE NOT r.trashed"
             for t, f in cur.fetchall()]
    files = 0
    if parts:
        files = _one(cur, "SELECT coalesce(sum(s), 0) FROM (SELECT n, max(s) AS s FROM ("
                     + " UNION ALL ".join(parts) + ") x GROUP BY n) y") or 0
    return {"records_total": total, "largest_table_rows": largest,
            "storage_db_mb": _mb(db_bytes), "storage_files_mb": _mb(files)}


def measure_users(tenant_id, now_ts):
    from .tenant_users import list_tenant_users
    users = list_tenant_users(tenant_id) or []
    active = [u for u in users if u.get("active")]
    logins = [int(u["lastLogin"]) for u in users if u.get("lastLogin")]
    recent = [u for u in active if u.get("lastLogin") and int(u["lastLogin"]) >= now_ts - 30 * 86400]
    return {"users_total": len(active), "users_active_30d": len(recent),
            "last_login": max(logins) if logins else None}


def measure_platform(cur, tenant_id, app_ids, month_start):
    out = {"automations": 0, "webhooks": 0, "api_tokens": 0, "snapshots_mb": 0.0,
           "ai_credits_mtd": 0}
    out["webhooks"] = _one(
        cur, "SELECT count(*) FROM database_tablewebhook w JOIN database_table t "
             "ON t.id = w.table_id WHERE t.database_id = ANY(%s) AND NOT t.trashed",
        (app_ids,)) or 0
    out["automations"] = _one(
        cur, "SELECT count(*) FROM automation_automationworkflow w "
             "JOIN core_application ap ON ap.id = w.automation_id AND NOT ap.trashed "
             "WHERE NOT w.trashed AND ap.name = 'Panel Automations' AND ap.workspace_id = "
             "(SELECT workspace_id FROM core_application WHERE id = %s)", (app_ids[0],)) or 0
    tok = 0
    if _regclass(cur, "panel.api_tokens"):
        tok += _one(cur, "SELECT count(*) FROM panel.api_tokens WHERE tenant_id = %s",
                    (tenant_id,)) or 0
    if _regclass(cur, "panel.personal_tokens"):
        tok += _one(cur, "SELECT count(*) FROM panel.personal_tokens WHERE tenant_id = %s "
                         "AND revoked_at IS NULL AND (expires_at IS NULL OR expires_at > now())",
                    (tenant_id,)) or 0
    out["api_tokens"] = tok
    if _regclass(cur, "panel.snapshots"):
        out["snapshots_mb"] = _mb(_one(
            cur, "SELECT coalesce(sum(size_bytes), 0) FROM panel.snapshots WHERE tenant_id = %s",
            (tenant_id,)))
    if _regclass(cur, "panel.ai_usage"):
        usd = _one(cur, "SELECT coalesce(sum(cost_usd), 0) FROM panel.ai_usage "
                        "WHERE tenant_id = %s AND created_at >= %s", (tenant_id, month_start))
        out["ai_credits_mtd"] = int(round(float(usd or 0) * CREDITS_PER_USD))
    return out


# -- state ---------------------------------------------------------------------

def load_state(path=STATE_FILE) -> dict:
    try:
        with open(path) as fh:
            return json.load(fh)
    except FileNotFoundError:
        return {}


def save_state(state, path=STATE_FILE):
    write_json_atomic(path, state, indent=1, sort_keys=True)


def advance_traffic(state, window, until_ts, month):
    """Fold one window's counts into the month-to-date accumulators. A new month
    starts from zero. Returns the new state (pure)."""
    st = dict(state)
    mtd = {} if st.get("month") != month else {k: dict(v) for k, v in (st.get("mtd") or {}).items()}
    for t, agg in window.items():
        if t.startswith("_"):
            continue
        m = mtd.setdefault(t, {"requests": 0, "bytes": 0})
        m["requests"] += agg["requests"]
        m["bytes"] += agg["bytes"]
    st.update({"month": month, "mtd": mtd, "traffic_until": until_ts})
    return st


# -- writes --------------------------------------------------------------------

def hour_key(tenant_id, now: datetime) -> str:
    return f"{tenant_id} · {now.strftime('%Y-%m-%d %H')}:00"


def _iso(ts):
    return None if ts is None else datetime.fromtimestamp(ts, TZ).isoformat(timespec="seconds")


def write_tenant(cur, registry_row_id, tenant_id, m, interval, now, dry):
    key = hour_key(tenant_id, now)
    existing = _one(cur, f"SELECT id FROM database_table_{pl.U_TBL_ID} "
                         f"WHERE field_{U['key']} = %s AND NOT trashed LIMIT 1", (key,))
    hist = {f"field_{U[k]}": m[k] for k in (
        "records_total", "largest_table_rows", "storage_files_mb", "storage_db_mb",
        "databases", "users_total", "users_active_30d", "ai_credits_mtd",
        "automations", "webhooks", "api_tokens", "snapshots_mb")}
    hist[f"field_{U['measured_at']}"] = _iso(now.timestamp())
    hist[f"field_{U['last_login']}"] = _iso(m["last_login"])
    req, mb = interval["requests"], _mb(interval["bytes"])
    if existing:   # same hour again: the interval ADDS to what the row already holds
        cur.execute(f"SELECT field_{U['requests']}, field_{U['traffic_mb']} "
                    f"FROM database_table_{pl.U_TBL_ID} WHERE id = %s", (existing,))
        r0, t0 = cur.fetchone()
        req += int(r0 or 0)
        mb = round(mb + float(t0 or 0), 1)
    hist[f"field_{U['requests']}"] = req
    hist[f"field_{U['traffic_mb']}"] = mb
    reg = {pl.USAGE_FIELDS[k]: m[k] for k in pl.USAGE_FIELDS if k in m and k not in ("measured_at", "last_login")}
    reg[pl.USAGE_FIELDS["measured_at"]] = _iso(now.timestamp())
    reg[pl.USAGE_FIELDS["last_login"]] = _iso(m["last_login"])
    if dry:
        return {"key": key, "update" if existing else "create": hist, "registry": reg}
    if existing:
        _br_j(f"/api/database/rows/table/{pl.U_TBL_ID}/{existing}/", "PATCH", hist)
    else:
        hist[f"field_{U['key']}"] = key
        hist[f"field_{U['tenant']}"] = [registry_row_id]
        _br_j(f"/api/database/rows/table/{pl.U_TBL_ID}/", "POST", hist)
    _br_j(f"/api/database/rows/table/{tm._T_TBL_ID}/{registry_row_id}/", "PATCH", reg)
    return {"key": key, "written": "update" if existing else "create"}


def notify(text) -> bool:
    """POST the alert to n8n (X-EDABLO-Secret, host allowlist -- backend.mailer
    owns both, like every other producer of operator mail/alerts)."""
    if not ALERT_URL:
        log.info("usage: limit alert not sent, USAGE_ALERT_WEBHOOK_URL is not set")
        return False
    from .mailer import deliver_payload, DELIVERED
    outcome, reason = deliver_payload({"text": text}, url=ALERT_URL,
                                      secret=os.environ.get("N8N_WEBHOOK_SECRET", ""),
                                      timeout=20, needs_recipient=False)
    if outcome != DELIVERED:
        log.error("usage: limit alert NOT delivered: %s", reason)
        return False
    log.info("usage: limit alert delivered (%d chars)", len(text))
    return True


def run(dry=False, now=None, state_path=STATE_FILE, full=False) -> int:
    t_start = time.monotonic()
    now = now or datetime.now(TZ)
    month = now.strftime("%Y-%m")
    day = now.strftime("%Y-%m-%d")
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    state = load_state(state_path)
    since = float(state.get("traffic_until") or
                  (now - timedelta(days=FIRST_WINDOW_DAYS)).timestamp())
    until = now.timestamp()
    tenants = tm._load_tenants()
    subs = {(v.get("subdomain") or ""): k for k, v in tenants.items() if v.get("subdomain")}
    try:
        window = usage_traffic.count_window(
            usage_traffic.log_files(usage_traffic.LOG_DIR, since), since, until, subs)
    except OSError as e:
        # T2160: the log is root:root 0600 and the timer unit reads it through
        # CAP_DAC_READ_SEARCH (infra edablo-usage-collect.service). A HAND run as
        # ubuntu has no such capability -- GlitchTip #291 was exactly that (a
        # `--dry` probe, 2026-10-26), not the hourly timer. Outside systemd
        # (no INVOCATION_ID) it is a warning with the way out, not an incident.
        if os.environ.get("INVOCATION_ID"):
            log.error("usage: access log unreadable (%s) -- traffic skipped this run", e)
        else:
            log.warning("usage: access log unreadable outside the timer unit (%s) -- traffic "
                        "skipped; run `sudo systemctl start edablo-usage-collect` instead", e)
        window = {}
    new_state = advance_traffic(state, window, until, month)
    failures, done, crossed = [], [], []
    alert_state = dict(state.get("alerts") or {})
    files_state = dict(state.get("files_mb") or {})
    files_computed = 0
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute(f"SELECT {tm._T_ID}, id FROM {tm._T_TBL} WHERE NOT trashed")
        row_of = {(k or "").strip().lower(): rid for k, rid in cur.fetchall()}
        for tid in sorted(tenants):
            t = tenants[tid]
            apps = tm.tenant_app_ids(tid) if t.get("active") else \
                [a for a in [t.get("baserow_app_id"), *(t.get("extra_app_ids") or [])] if a]
            if not apps or tid not in row_of:
                log.warning("usage: %s skipped (no app / no registry row)", tid)
                continue
            try:
                carried = None if full else carried_files_mb(state, tid, day)
                m = measure_tables(cur, tid, apps, files_mb=carried)
                files_computed += carried is None
                files_state[tid] = m["storage_files_mb"]
                m.update(measure_users(tid, until))
                m.update(measure_platform(cur, tid, apps, month_start))
                m["databases"] = len(apps)
                mtd = new_state["mtd"].get(tid, {"requests": 0, "bytes": 0})
                m["requests_mtd"] = mtd["requests"]
                m["traffic_mb_mtd"] = _mb(mtd["bytes"])
                res = write_tenant(cur, row_of[tid], tid, m,
                                   window.get(tid, {"requests": 0, "bytes": 0}), now, dry)
                done.append(tid)
                lv = usage_alerts.levels(m, t.get("limits") or {})
                send, alert_state[tid] = usage_alerts.rises(alert_state.get(tid), lv)
                if send:
                    crossed.append((tid, t.get("name") or tid, send))
                if dry:
                    print(json.dumps({tid: dict(m, **{"_write": res})}, default=str))
            except Exception as e:   # noqa: BLE001 -- one tenant must not stop the rest
                conn.rollback()
                failures.append(tid)
                log.error("usage: %s failed: %s", tid, e, exc_info=True)
    finally:
        conn.close()
    if crossed:
        text = usage_alerts.message(crossed)
        if dry:
            print("ALERT (dry run, not sent):\n" + text)
        elif not notify(text):
            # Not delivered: keep the OLD levels for these tenants, so the next
            # run sees the same rise and tries again instead of eating the alert.
            for tid, _n, _a in crossed:
                alert_state[tid] = dict((state.get("alerts") or {}).get(tid) or {})
            failures.append("alert-delivery")
    new_state["alerts"] = alert_state
    new_state["files_mb"] = files_state
    new_state["files_day"] = day
    if not dry:
        save_state(new_state, state_path)
    log.info("usage: %d tenant(s) measured (file totals computed for %d), %d failed, traffic window %s..%s (%d skipped log lines), %.2fs",
             len(done), files_computed, len(failures), _iso(since), _iso(until),
             window.get("_skipped", 0), time.monotonic() - t_start)
    return 1 if failures else 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true",
                    help="measure and print, write nothing (no state either)")
    ap.add_argument("--full", action="store_true",
                    help="compute the file totals even if today's run already did")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s",
                        stream=sys.stdout)
    try:
        from .observability.sentry_backend import init_sentry
        init_sentry()
    except Exception as e:   # noqa: BLE001 -- reporting is best-effort, the run is not
        log.warning("usage: GlitchTip init skipped: %s", e)
    try:
        rc = run(dry=a.dry_run, full=a.full)
    except Exception as e:   # noqa: BLE001 -- whole-run failure: say it loudly, exit 1
        log.error("usage: run failed: %s", e, exc_info=True)
        rc = 1
    sys.exit(rc)


if __name__ == "__main__":
    main()
