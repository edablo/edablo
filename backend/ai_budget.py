# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/ai_budget.py -- T2109 (G4): the MONTHLY AI budget of a tenant.
#
# Daily limits (ai_settings / ai_usage.check_limits) stop a runaway loop; this
# module answers the other question -- "has this customer spent what its PLAN
# pays for this month?". The limit is the effective `ai_credits` of the tenant
# (plan_limits.resolve: registry override > linked plan > nothing), so it lives
# in Baserow where the operator edits plans (T723/T2018), never in code. A tenant
# of the practice programme gets its own, separate threshold the same way: an
# `ai_credits` override on its registry row.
#
#   used   = SUM(panel.ai_usage.cost_usd) since local month start * CREDITS_PER_USD
#   >= 80%  -> ONE alert per month: e-mail (EN) to the tenant's owner + the
#              operator channel; the panel shows it from status() (Workspace > AI)
#   >= 100% -> check() refuses with 429 and a sentence a user can act on
#
# No limit recorded (None / 0) = no monthly budget: nothing is counted, nothing
# alerts, nothing blocks. builder_mcp is exempt from the BLOCK -- the model there
# is the customer's own, it costs us nothing.
#
# The alert hook (after_record) runs in a daemon thread after every recorded
# call: a failing mail must never cost the user the answer that was already paid
# for, and it dedups through panel.ai_budget_alerts (PRIMARY KEY tenant, month,
# level) so a restart or two workers cannot send it twice.
import datetime as _dt
import os
import threading
import time

from fastapi import HTTPException

from . import edablo_mode, plan_limits
from .observability.swallow import swallow
from .pg import pg_connect

WARN, FULL = 80, 100
EXEMPT_FEATURES = ("builder_mcp",)

_LIMITS_TTL = 60.0
_limits_cache = {"at": 0.0, "data": {}}
_lock = threading.Lock()
_DDL_DONE = False
_DDL_LOCK = threading.Lock()
_daily_checked_at = 0.0

# Daily cost of ALL tenants together, USD, above which the operator is told once
# a day. 0 disables. Env, because it is an operator knob, not tenant data.
def daily_alert_usd():
    try:
        return float(os.environ.get("AI_DAILY_ALERT_USD", "20"))
    except ValueError:
        return 20.0


# ---- T2339: self-hosted (EDABLO_MODE=single) -------------------------------
# A self-hosted installation runs on its OWN Anthropic key, so EDABLO's credit
# pool does not apply there: no plan, no credits, no operator alerts to us. What
# replaces it is ONE optional cap the installation's admin sets in .env:
#
#   AI_MONTHLY_LIMIT_USD=50     estimated spend of the whole installation this
#                               calendar month, in USD (panel.ai_usage.cost_usd,
#                               the same estimate the usage report shows);
#                               unset / empty / 0 = no cap.
#
# Same levels as the plan budget (80% mail to the owner, 100% -> 429), so the
# panel shows it with the same bar. Read only in single: on our servers (multi,
# the variable unset) the plan credits below stay exactly what they are today.
# A value that is not a number makes the app refuse to START in single
# (validate_at_startup) -- silently reading a typo as "no cap" would lift the
# one limit the admin meant to set.
LIMIT_ENV = "AI_MONTHLY_LIMIT_USD"


def _parse_limit_usd(raw):
    raw = (raw or "").strip()
    if not raw:
        return None
    v = float(raw)                       # ValueError on a typo -- the caller decides
    if v != v or v in (float("inf"), float("-inf")):
        raise ValueError("not a finite number")
    return v if v > 0 else None


def installation_limit_usd():
    """The admin's monthly cap in USD, or None (no cap). single mode only."""
    try:
        return _parse_limit_usd(os.environ.get(LIMIT_ENV))
    except ValueError:
        # Only reachable when startup validation was bypassed (a test, a hand
        # edit without restart): no cap, loudly, never an exception in a request.
        swallow("ai_budget.installation_limit_usd", value_len=len(os.environ.get(LIMIT_ENV) or ""))
        return None


def validate_at_startup():
    """single: refuse to boot on an AI_MONTHLY_LIMIT_USD that is not a number."""
    if not edablo_mode.is_self_hosted():
        return None
    try:
        return _parse_limit_usd(os.environ.get(LIMIT_ENV))
    except ValueError:
        raise RuntimeError("%s=%r is not valid: use a number of US dollars per month "
                           "(e.g. 50), or leave it empty for no limit."
                           % (LIMIT_ENV, os.environ.get(LIMIT_ENV)))


def usd_used(now=None):
    """Estimated USD spent by the WHOLE installation this month -- the key is the
    installation's, so the cap is too (single has one tenant anyway)."""
    conn = pg_connect(connect_timeout=6)
    try:
        cur = conn.cursor()
        cur.execute("SELECT to_regclass('panel.ai_usage')")
        if cur.fetchone()[0] is None:
            return 0.0
        cur.execute("SELECT COALESCE(SUM(cost_usd), 0) FROM panel.ai_usage WHERE created_at >= %s",
                    (month_start(now),))
        return float(cur.fetchone()[0] or 0)
    finally:
        conn.close()


def _key_configured():
    from . import ai_key
    return ai_key.configured()


def _status_single(now):
    """status() for a self-hosted installation. Extra fields: `unit` = "usd"
    (limit/used are dollars, not credits), `key_configured` (a bool -- never the
    key) so Workspace > AI can say why AI does nothing."""
    base = {"unit": "usd", "installation": True, "key_configured": _key_configured(),
            "month": now.strftime("%Y-%m")}
    lim = installation_limit_usd()
    if lim is None:
        return dict(base, limit=None, used=None, pct=None, level=0)
    used = usd_used(now)
    return dict(base, limit=round(lim, 2), used=round(used, 2), pct=round(100 * used / lim),
                level=level_of(used, lim))


def month_start(now=None):
    now = now or _dt.datetime.now().astimezone()
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def _plan_limits_by_tenant():
    """{tenant: effective ai_credits or None}, one registry query per minute."""
    with _lock:
        if time.monotonic() - _limits_cache["at"] < _LIMITS_TTL and _limits_cache["data"]:
            return _limits_cache["data"]
    conn = pg_connect(connect_timeout=6)
    try:
        cur = conn.cursor()
        ov = plan_limits.overlay(cur)
    finally:
        conn.close()
    data = {k: v["limits"].get("ai_credits") for k, v in ov.items()}
    with _lock:
        _limits_cache.update(at=time.monotonic(), data=data)
    return data


def forget_limits():
    """Drop the cached registry read so a limit changed in Customers applies at once."""
    with _lock:
        _limits_cache.update(at=0.0, data={})


def credits_limit(tenant_id):
    if edablo_mode.is_self_hosted():
        return None                     # T2339: no plan, no credits in a self-hosted install
    lim = _plan_limits_by_tenant().get(str(tenant_id or "").strip().lower())
    return lim if lim and lim > 0 else None


def credits_used(tenant_id, now=None):
    conn = pg_connect(connect_timeout=6)
    try:
        cur = conn.cursor()
        # T2435: no CREATE SCHEMA here -- this runs on EVERY budget check (each
        # AI call), and to_regclass already answers NULL when the schema is missing.
        cur.execute("SELECT to_regclass('panel.ai_usage')")
        if cur.fetchone()[0] is None:
            return 0
        cur.execute("SELECT COALESCE(SUM(cost_usd), 0) FROM panel.ai_usage "
                    "WHERE tenant_id = %s AND created_at >= %s",
                    (tenant_id, month_start(now)))
        usd = float(cur.fetchone()[0] or 0)
    finally:
        conn.close()
    return int(round(usd * plan_limits.CREDITS_PER_USD))


def level_of(used, limit):
    if not limit:
        return 0
    return FULL if used >= limit else WARN if used * 100 >= WARN * limit else 0


def status(tenant_id, now=None):
    """{limit, used, pct, level, month} -- limit/pct None when no budget applies."""
    now = now or _dt.datetime.now().astimezone()
    if edablo_mode.is_self_hosted():
        return _status_single(now)
    lim = credits_limit(tenant_id)
    if lim is None:
        return {"limit": None, "used": None, "pct": None, "level": 0,
                "month": now.strftime("%Y-%m")}
    used = credits_used(tenant_id, now)
    return {"limit": lim, "used": used, "pct": round(100 * used / lim),
            "level": level_of(used, lim), "month": now.strftime("%Y-%m")}


def check(tenant_id, feature):
    """Raise 429 when the month's credits are spent. A failure to COUNT does not
    block (unlike the daily check): this is a billing guard, not a safety
    control, and the daily limits still stand behind it."""
    if str(feature) in EXEMPT_FEATURES:
        return
    try:
        st = status(tenant_id)
    except Exception:
        swallow("ai_budget.check", tenant=tenant_id)
        return
    if st["level"] >= FULL and st.get("unit") == "usd":
        # T2339 single. Worded WITHOUT "AI credits": the front maps that phrase to
        # the plan sentence ("review the plan"), which does not exist here.
        raise HTTPException(
            status_code=429,
            detail="This installation has reached its monthly AI spending limit "
                   "(USD %.2f) for %s. AI features are paused until next month; the "
                   "installation administrator can raise %s in the .env file."
                   % (st["limit"], st["month"], LIMIT_ENV))
    if st["level"] >= FULL:
        raise HTTPException(
            status_code=429,
            detail="This workspace has used all %d AI credits of its plan for %s. "
                   "AI features (assistant, help, filters) are paused until next month "
                   "- ask your workspace owner." % (st["limit"], st["month"]))


# ---- alerts -----------------------------------------------------------------
def _ensure(cur):
    global _DDL_DONE
    if _DDL_DONE:
        return
    with _DDL_LOCK:                      # T2435: the flag is read and set by many threads
        if _DDL_DONE:
            return
        cur.execute("CREATE SCHEMA IF NOT EXISTS panel")
        cur.execute("CREATE TABLE IF NOT EXISTS panel.ai_budget_alerts ("
                    " tenant_id TEXT NOT NULL, period TEXT NOT NULL, level TEXT NOT NULL,"
                    " created_at TIMESTAMPTZ NOT NULL DEFAULT now(),"
                    " PRIMARY KEY (tenant_id, period, level))")
        _DDL_DONE = True


def _claim(tenant_id, period, level):
    """True exactly once per (tenant, period, level) across processes."""
    conn = pg_connect(connect_timeout=6)
    try:
        cur = conn.cursor()
        _ensure(cur)
        cur.execute("INSERT INTO panel.ai_budget_alerts (tenant_id, period, level)"
                    " VALUES (%s,%s,%s) ON CONFLICT DO NOTHING RETURNING 1",
                    (tenant_id, period, str(level)))
        got = cur.fetchone() is not None
        conn.commit()
        return got
    finally:
        conn.close()


def _release(tenant_id, period, level):
    conn = pg_connect(connect_timeout=6)
    try:
        cur = conn.cursor()
        cur.execute("DELETE FROM panel.ai_budget_alerts WHERE tenant_id=%s AND period=%s AND level=%s",
                    (tenant_id, period, str(level)))
        conn.commit()
    finally:
        conn.close()


def email_text(tenant_id, st):
    pct = FULL if st["level"] >= FULL else WARN
    if st.get("unit") == "usd":         # T2339 single: the admin's own cap, no EDABLO in the loop
        head = ("This edablo installation has reached its monthly AI spending limit."
                if pct == FULL else
                "This edablo installation has used %d%% of its monthly AI spending limit." % st["pct"])
        tail = ("AI features are paused until next month." if pct == FULL
                else "At 100% AI features pause until next month.")
        return ("edablo - AI spending (%s)" % st["month"],
                "%s\n\nEstimated spend: USD %.2f of USD %.2f (%d%%).\n%s\n\n"
                "To change the limit, set %s in the installation's .env file and restart edablo."
                % (head, st["used"], st["limit"], st["pct"], tail, LIMIT_ENV))
    if pct == FULL:
        head = "Your workspace has used all of its monthly AI credits."
        tail = "AI features are paused until next month."
    else:
        head = "Your workspace has used %d%% of its monthly AI credits." % st["pct"]
        tail = "At 100%% AI features pause until next month."
    return ("edablo - AI credits (%s)" % st["month"],
            "%s\n\nUsed: %d of %d credits (%d%%).\n%s\n\nTo raise the limit, contact edablo."
            % (head, st["used"], st["limit"], st["pct"], tail))


def _owner_email(tenant_id):
    from . import alert_recipients
    return alert_recipients.get(tenant_id) or alert_recipients.owner_fallback(tenant_id)[0]


def _notify_operator(text):
    from .usage_collector import notify
    return notify(text)


def _alert_budget(tenant_id):
    """Operator message and owner mail are claimed SEPARATELY. The operator line
    is sent once per (tenant, month, level) whatever happens to the mail; the mail
    is retried only on a TRANSIENT failure. A PERMANENT one (measured on sandbox:
    its owner address is on a domain that does not exist) keeps its claim --
    releasing it re-sent both messages on every single AI call."""
    st = status(tenant_id)
    if not st["level"]:
        return
    level = st["level"]
    # T2339: a self-hosted installation has no EDABLO operator -- our n8n alert
    # channel is ours, so in single only the owner mail goes out.
    if not edablo_mode.is_self_hosted() and _claim(tenant_id, st["month"], level):
        try:
            _notify_operator("edablo - AI budget %d%%: %s used %d / %d credits (%d%%)"
                             % (level, tenant_id, st["used"], st["limit"], st["pct"]))
        except Exception:
            _release(tenant_id, st["month"], level)
            swallow("ai_budget.alert.operator", tenant=tenant_id)
    mail_level = "%s-mail" % level
    if not _claim(tenant_id, st["month"], mail_level):
        return
    keep = True
    try:
        to = _owner_email(tenant_id)
        if to:
            from .mailer import deliver, TRANSIENT
            subject, body = email_text(tenant_id, st)
            outcome, reason = deliver(to, subject, text=body)
            if outcome == TRANSIENT:
                keep = False                  # try again on the next call
            elif outcome != "delivered":
                swallow("ai_budget.alert.mail_permanent", tenant=tenant_id, reason=str(reason)[:120])
    except Exception:
        keep = False
        swallow("ai_budget.alert.mail", tenant=tenant_id)
    if not keep:
        _release(tenant_id, st["month"], mail_level)


def _alert_daily():
    """Whole-system cost today above AI_DAILY_ALERT_USD -> one operator message a day.
    Looked at most once per 5 minutes per process."""
    global _daily_checked_at
    if edablo_mode.is_self_hosted():
        return                          # T2339: operator-only alert, no operator in single
    thr = daily_alert_usd()
    if thr <= 0 or time.monotonic() - _daily_checked_at < 300:
        return
    _daily_checked_at = time.monotonic()
    today = _dt.datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
    conn = pg_connect(connect_timeout=6)
    try:
        cur = conn.cursor()
        cur.execute("SELECT COALESCE(SUM(cost_usd),0) FROM panel.ai_usage WHERE created_at >= %s", (today,))
        usd = float(cur.fetchone()[0] or 0)
        cur.execute("SELECT tenant_id, SUM(cost_usd) c FROM panel.ai_usage WHERE created_at >= %s"
                    " GROUP BY 1 ORDER BY c DESC LIMIT 3", (today,))
        top = cur.fetchall()
    finally:
        conn.close()
    if usd < thr:
        return
    day = today.strftime("%Y-%m-%d")
    if _claim("*", day, "daily"):
        try:
            _notify_operator("edablo - AI dzienny koszt %s: $%.2f (prog $%.2f). Top: %s"
                             % (day, usd, thr, ", ".join("%s $%.2f" % (t, float(c)) for t, c in top)))
        except Exception:
            _release("*", day, "daily")
            swallow("ai_budget.daily")


_PENDING = set()                 # tenants waiting for an alert check (T2435)
_PENDING_LOCK = threading.Lock()
_WAKE = threading.Event()
_WORKER = None


def _worker():
    while True:
        _WAKE.wait()
        with _PENDING_LOCK:
            todo = sorted(_PENDING)
            _PENDING.clear()
            _WAKE.clear()
        for tenant_id in todo:
            try:
                _alert_budget(tenant_id)
            except Exception:
                swallow("ai_budget.after_record", tenant=tenant_id)
        if todo:
            try:
                _alert_daily()
            except Exception:
                swallow("ai_budget.after_record.daily")


def after_record(tenant_id):
    """Called by ai_usage.record() after each row; never raises, never blocks.

    T2435: ONE worker thread and a set of tenants, not a thread per AI call. An
    AI fill over 200 rows started 200 threads, each taking pool connections for
    the same two checks at the same moment -- the pool ran dry for everybody.
    A tenant already queued is not queued twice: the check reads the month's
    total, so one run after the burst answers for all of it."""
    global _WORKER
    with _PENDING_LOCK:
        _PENDING.add(tenant_id)
        if _WORKER is None or not _WORKER.is_alive():
            _WORKER = threading.Thread(target=_worker, name="ai-budget-alerts", daemon=True)
            _WORKER.start()
    _WAKE.set()
