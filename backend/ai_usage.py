# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/ai_usage.py -- T1753 S3+S5: what every AI call cost, and the budget
# that stops the next one.
#
# Before this module the panel made nine kinds of Anthropic call and kept NO
# record of any of them: anthropic_client.py:51 read the response's `usage`
# block and threw it away, so "how much does AI cost us" and "which tenant is
# spending it" had no answer anywhere in the system, and a runaway loop would
# have been discovered on the invoice.
#
# Two halves, deliberately in one module because they are one loop:
#   record()       -- one row per ATTEMPTED call (ok, error or refused alike)
#   check_limits() -- reads today's rows back and refuses when a budget is spent
# Splitting them would let the counter and the thing it counts drift apart.
#
# panel.ai_usage is bookkeeping, like panel.ai_provenance: fully qualified so a
# snapshot search_path never redirects it, and never part of a tenant's data.
#
# FAIL-OPEN on write, FAIL-CLOSED on read -- and the asymmetry is the point.
# A logging failure must not cost the user their answer (the call already
# happened and was already paid for), so record() swallows loudly. A COUNTING
# failure inside check_limits() is different: it would silently lift the limit
# and the kill-switch, so it refuses instead.

import datetime as _dt
import threading

from fastapi import HTTPException

from . import ai_key, ai_settings
from .audit import _actor as _audit_actor, _tenant as _audit_tenant   # one identity convention, not two
from .observability.swallow import swallow
from .pg import pg_connect

_DDL_DONE = False
_ddl_lock = threading.Lock()

# ---- estimated cost ---------------------------------------------------------
# USD per MILLION tokens, matched by PREFIX so a dated id (claude-haiku-4-5-
# 20251001, which router_ai_article and router_ai both pin) lands on its family.
# Longest prefix wins, so a more specific row can be added above a family one.
#
# ESTIMATED, and the column is named that way on purpose: the authority on what
# Anthropic charged is the Anthropic console, not this table, and a price change
# upstream will not announce itself here. It is good enough for "which tenant,
# which feature, roughly how much", which is the question S3 was written for.
# Checked against platform.claude.com/docs/en/about-claude/pricing on 2026-12-21
# (T2490). A new minor version needs its OWN row: without one "claude-opus-5-6"
# lands on the "claude-opus-5" family card and overcharges the workspace's credits.
_PRICES = {
    "claude-fable-5":   (10.0, 50.0),
    "claude-mythos-5":  (10.0, 50.0),
    "claude-fable-5-2": (8.0, 40.0),
    "claude-mythos-5-2": (8.0, 40.0),
    "claude-opus-5-6":  (4.0, 20.0),
    "claude-opus-5-5":  (4.0, 20.0),
    "claude-opus-5":    (5.0, 25.0),
    "claude-opus-4":    (5.0, 25.0),
    "claude-sonnet-5-6": (2.0, 10.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-sonnet-5":  (2.0, 10.0),
    "claude-sonnet-4":  (3.0, 15.0),
    "claude-haiku-5":   (0.10, 0.50),
    "claude-haiku-4":   (1.0, 5.0),
}
# A family priced by PROMPT LENGTH: past the threshold the whole request bills at
# the second card (T2120). The prompt is everything the request sent -- uncached
# input plus cache reads plus cache writes -- so a caller that prices one request
# in parts must pass the request's prompt_tokens, or each part looks short.
_LONG_PROMPT = {
    "claude-haiku-5": (100_000, (0.50, 2.50)),
}
# A cache READ, as a fraction of the input rate: 0.1x, except the models below
# (T2490: until then every model was billed 0.1x, twice the real rate on 5.5).
_CACHE_READ_FACTOR = 0.10
_READ_FACTORS = {
    "claude-fable-5-1":  0.025,
    "claude-fable-5-2":  0.025,
    "claude-mythos-5-1": 0.025,
    "claude-mythos-5-2": 0.025,
    "claude-opus-5-5":   0.05,
    "claude-opus-5-6":   0.05,
    "claude-sonnet-5-5": 0.05,
    "claude-sonnet-5-6": 0.05,
}
# A cache WRITE is billed above the input rate, and how far above depends on how
# long we asked the entry to live: ~1.25x for the default 5 minutes, ~2x for the
# 1-hour TTL that the Help KB uses (router_help). Two numbers instead of one
# because a single 1.25 would quietly under-bill exactly the biggest prompt in
# the product -- a wrong cost column is worse than none, it just takes longer
# to find out.
_CACHE_WRITE_FACTORS = {"5m": 1.25, "1h": 2.0}
_DEFAULT_CACHE_TTL = "5m"


def _family(model, table):
    m = str(model or "")
    best = ""
    for prefix in table:
        if m.startswith(prefix) and len(prefix) > len(best):
            best = prefix
    return best


def price_of(model, prompt_tokens=0):
    """(input, output) USD per MTok for a model id, or (0, 0) when unknown.
    `prompt_tokens` picks the long-prompt card where the family has one.

    Unknown returns ZERO rather than a guess: a made-up price in a cost column
    is worse than a visibly missing one, because nobody audits a number that
    looks plausible."""
    long = _LONG_PROMPT.get(_family(model, _LONG_PROMPT))
    if long and (prompt_tokens or 0) > long[0]:
        return long[1]
    best = _family(model, _PRICES)
    return _PRICES[best] if best else (0.0, 0.0)


def estimate_cost(model, tokens_in=0, tokens_out=0, cache_read=0, cache_write=0,
                  cache_ttl=_DEFAULT_CACHE_TTL, prompt_tokens=None):
    """USD for one call. Cache reads/writes are priced off the INPUT rate.
    `prompt_tokens` = the whole request's prompt when this call prices only a part."""
    if prompt_tokens is None:
        prompt_tokens = (tokens_in or 0) + (cache_read or 0) + (cache_write or 0)
    pin, pout = price_of(model, prompt_tokens)
    if not pin and not pout:
        return 0.0
    read_factor = _READ_FACTORS.get(_family(model, _READ_FACTORS), _CACHE_READ_FACTOR)
    write_factor = _CACHE_WRITE_FACTORS.get(cache_ttl or _DEFAULT_CACHE_TTL,
                                            _CACHE_WRITE_FACTORS[_DEFAULT_CACHE_TTL])
    total = (
        (tokens_in or 0) * pin
        + (tokens_out or 0) * pout
        + (cache_read or 0) * pin * read_factor
        + (cache_write or 0) * pin * write_factor
    ) / 1_000_000.0
    return round(total, 6)


# ---- table ------------------------------------------------------------------
def _ensure(cur):
    global _DDL_DONE
    if _DDL_DONE:
        return
    with _ddl_lock:
        if _DDL_DONE:
            return
        cur.execute("CREATE SCHEMA IF NOT EXISTS panel")
        cur.execute(
            "CREATE TABLE IF NOT EXISTS panel.ai_usage ("
            "  id            BIGSERIAL   PRIMARY KEY,"
            "  created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),"
            "  tenant_id     TEXT        NOT NULL,"
            "  actor         TEXT,"
            "  feature       TEXT        NOT NULL,"
            "  model         TEXT        NOT NULL,"
            "  tokens_in     INTEGER     NOT NULL DEFAULT 0,"
            "  tokens_out    INTEGER     NOT NULL DEFAULT 0,"
            "  cache_read    INTEGER     NOT NULL DEFAULT 0,"
            "  cache_write   INTEGER     NOT NULL DEFAULT 0,"
            "  ms            INTEGER     NOT NULL DEFAULT 0,"
            "  attempts      SMALLINT    NOT NULL DEFAULT 1,"
            "  status        TEXT        NOT NULL,"
            "  cost_usd      NUMERIC(12,6) NOT NULL DEFAULT 0,"
            "  detail        TEXT)")
        # The one query that runs on EVERY call is check_limits' "today, this
        # tenant" -- so that is the index. created_at first would make the
        # tenant scan the whole day across every tenant.
        cur.execute(
            "CREATE INDEX IF NOT EXISTS ai_usage_tenant_day "
            "ON panel.ai_usage (tenant_id, created_at)")
        _DDL_DONE = True


def record(current, feature, model, *, tokens_in=0, tokens_out=0, cache_read=0,
           cache_write=0, ms=0, attempts=1, status="ok", detail=None,
           tenant_id=None, actor=None, cache_ttl=_DEFAULT_CACHE_TTL, cost_usd=None):
    """One row per attempted call. Returns the row id, or None when the write
    failed (which is logged, never raised -- see the module header).

    `cost_usd` overrides the estimate for a caller that priced the call more
    precisely than one TTL allows (T2107: a loop writes the 1h system prompt AND
    5-minute conversation breakpoints, and the API reports the two apart)."""
    tenant = tenant_id or _audit_tenant(current) or "unknown"
    who = actor if actor is not None else _audit_actor(current)
    cost = (round(float(cost_usd), 6) if cost_usd is not None else
            estimate_cost(model, tokens_in, tokens_out, cache_read, cache_write, cache_ttl))
    conn = None
    try:
        conn = pg_connect(connect_timeout=6)
        cur = conn.cursor()
        _ensure(cur)
        cur.execute(
            "INSERT INTO panel.ai_usage (tenant_id, actor, feature, model, tokens_in,"
            " tokens_out, cache_read, cache_write, ms, attempts, status, cost_usd, detail)"
            " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
            (tenant, who, str(feature), str(model), int(tokens_in or 0),
             int(tokens_out or 0), int(cache_read or 0), int(cache_write or 0),
             int(ms or 0), int(attempts or 1), str(status),
             cost, (ai_key.redact(str(detail))[:500] if detail else None)))   # T2339: never the key
        row_id = cur.fetchone()[0]
        conn.commit()
        try:
            from . import ai_budget          # T2109: 80%/100% alert after the row exists
            ai_budget.after_record(tenant)
        except Exception:
            swallow("ai_usage.record.budget", tenant=tenant)
        return row_id
    except Exception:
        swallow("ai_usage.record", tenant=tenant, feature=feature, status=status)
        return None
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                swallow("ai_usage.record.close", tenant=tenant)


def usage_from_response(usage):
    """Anthropic `usage` object (or dict) -> the four token counts we store.

    Accepts both shapes because the SDK hands back a pydantic model and the
    tests hand back a dict; neither should have to know about the other."""
    def g(name):
        if usage is None:
            return 0
        v = usage.get(name) if isinstance(usage, dict) else getattr(usage, name, 0)
        try:
            return int(v or 0)
        except (TypeError, ValueError):
            return 0
    return {
        "tokens_in": g("input_tokens"),
        "tokens_out": g("output_tokens"),
        "cache_read": g("cache_read_input_tokens"),
        "cache_write": g("cache_creation_input_tokens"),
    }


def cache_write_split(usage):
    """(5m, 1h) cache-write tokens from an Anthropic `usage`, or None when the
    response does not break the write down (older API, tests passing a dict
    without it) -- the caller then falls back to one TTL for the whole write."""
    cc = usage.get("cache_creation") if isinstance(usage, dict) else getattr(usage, "cache_creation", None)
    if cc is None:
        return None

    def g(name):
        v = cc.get(name) if isinstance(cc, dict) else getattr(cc, name, 0)
        try:
            return int(v or 0)
        except (TypeError, ValueError):
            return 0
    return g("ephemeral_5m_input_tokens"), g("ephemeral_1h_input_tokens")


# ---- today's spend ----------------------------------------------------------
def _local_midnight(d):
    """Midnight of date `d` in the SERVER's local zone, as an AWARE datetime.

    T2072, measured 2026-10-30 00:49 CET: a bare `date` handed to psycopg2 is
    compared by PostgreSQL in the SESSION zone, which is UTC on production --
    so "since local midnight" meant "since 00:00 UTC". From local midnight to
    01:00 (02:00 in summer) the window lay in the FUTURE and every daily limit
    counted zero calls (a 2/day builder_mcp limit let a third call through);
    for the rest of the day it started an hour late. An aware value carries its
    own offset and needs no agreement between the two clocks."""
    return _dt.datetime.combine(d, _dt.time()).astimezone()


def day_totals(tenant_id, feature=None, actor=None, day=None):
    """(calls, tokens) for one tenant since local midnight.

    `feature`/`actor` narrow it; `day` is a date for tests. Counts every row
    including failures -- a call that errored still reached the API and may
    still have been billed, so hiding it from the budget would let a failing
    loop spend without limit. Raises on a DB failure: the caller is the limit
    check, and a limit that cannot count must not answer 'fine'."""
    d = day or _dt.date.today()
    where = ["tenant_id = %s", "created_at >= %s", "created_at < %s"]
    args = [tenant_id, _local_midnight(d), _local_midnight(d + _dt.timedelta(days=1))]
    if feature:
        where.append("feature = %s")
        args.append(str(feature))
    if actor:
        where.append("actor = %s")
        args.append(str(actor))
    conn = pg_connect(connect_timeout=6)
    try:
        cur = conn.cursor()
        _ensure(cur)
        cur.execute(
            "SELECT COUNT(*), COALESCE(SUM(tokens_in + tokens_out), 0) "
            "FROM panel.ai_usage WHERE " + " AND ".join(where), tuple(args))
        calls, tokens = cur.fetchone()
        return int(calls or 0), int(tokens or 0)
    finally:
        conn.close()


def check_limits(current, feature, tenant_id=None, actor=None):
    """Kill-switch and daily budget for one tenant. Raises, or returns silently.

    403 = the workspace turned AI off (a state, not a failure);
    429 = a budget is spent and comes back tomorrow;
    503 = the usage counter cannot be read -- the one real FAULT here.
    The kill-switch was 503 until T1889 and that was wrong twice over: the
    Sentry FastAPI integration reports every 5xx, so each click on an AI
    feature in a workspace with AI off (the default since T1793) mailed an
    error alert (GlitchTip EDABLO-BACKEND-3K), and api/client.js reads 503 as
    a database outage (isDbError, offline report). A 4xx is neither.
    Both carry a sentence a USER can act on -- the audit found the old refusals
    saying "Owner only" to people who were not asking about ownership."""
    tenant = tenant_id or _audit_tenant(current) or "unknown"
    cfg = ai_settings.load(tenant)
    if not cfg.get("enabled", ai_settings.DEFAULT_ENABLED):
        raise HTTPException(
            status_code=403,
            # THE SCREEN LANDED, SO THE TEXT NAMES IT (T1805, the other half).
            # History, because the wording has now been wrong in two different
            # ways: it once said "an owner can switch them back on in workspace
            # settings" while no such setting existed, and T1793 -- which flipped
            # the default OFF and so made that sentence the first thing every new
            # workspace reads -- replaced it with something true but unhelpful
            # ("they are off until an owner turns them on"), because there was
            # still nowhere to send anyone. Workspace > AI exists now
            # (frontend/src/pages/AiSettingsPage.jsx, route /workspace/ai,
            # owner-only on both sides), so the refusal can carry the one fact
            # the reader actually needs.
            # ⚠ The path is named in PROSE, not built from a constant, and that
            # is a real cost: move or rename the page and this string is wrong
            # with nothing failing. test_ai_settings_screen.cjs is what notices --
            # it reads this literal and requires the route to still exist.
            detail="AI features are turned off for this workspace. "
                   "An owner can turn them on in Workspace > AI.")
    from . import ai_budget          # T2109: the plan's MONTHLY credits, after the kill-switch
    ai_budget.check(tenant, feature)
    scopes = ai_settings.limits_for(cfg, feature)
    if not any(v for s in scopes.values() for v in s.values()):
        return                      # nothing configured -> no query, no cost
    who = actor if actor is not None else _audit_actor(current)
    # Each budget is counted at ITS OWN scope: a tenant-wide limit across every
    # feature, a features.<name> limit over that feature alone. Counting a
    # per-feature limit against the user's whole day was the T1753 Verify bug --
    # see ai_settings.limits_for.
    try:
        for scope, lim in (("tenant", scopes["tenant"]), ("feature", scopes["feature"])):
            if not any(lim.values()):
                continue
            only = feature if scope == "feature" else None
            if lim["daily_calls"] or lim["daily_tokens"]:
                calls, tokens = day_totals(tenant, feature=only)
            else:
                calls = tokens = 0
            user_calls = 0
            if lim["user_daily_calls"] and who:
                user_calls, _ = day_totals(tenant, feature=only, actor=who)
            _refuse_if_spent(lim, scope, feature, calls, tokens, user_calls)
    except HTTPException:
        raise
    except Exception:
        swallow("ai_usage.check_limits", tenant=tenant, feature=feature)
        raise HTTPException(
            status_code=503,
            detail="AI is briefly unavailable (usage limits cannot be checked). "
                   "Please try again in a moment.")


def _plural(n, word):
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


def _refuse_if_spent(lim, scope, feature, calls, tokens, user_calls):
    """Raise 429 when one of the three budgets is spent. `scope` decides whether
    the message names the feature, because "you have used your daily AI limit"
    is a confusing thing to read when only Help is capped and the user was
    asking about something else."""
    what = " for %s" % feature if scope == "feature" else ""
    if lim["daily_calls"] and calls >= lim["daily_calls"]:
        raise HTTPException(
            status_code=429,
            detail="This workspace has used its daily AI limit%s (%s). "
                   "It resets at midnight." % (what, _plural(lim["daily_calls"], "request")))
    if lim["daily_tokens"] and tokens >= lim["daily_tokens"]:
        raise HTTPException(
            status_code=429,
            detail="This workspace has used its daily AI limit%s. "
                   "It resets at midnight." % what)
    if lim["user_daily_calls"] and user_calls >= lim["user_daily_calls"]:
        raise HTTPException(
            status_code=429,
            detail="You have used your daily AI limit%s (%s). "
                   "It resets at midnight." % (what, _plural(lim["user_daily_calls"], "request")))


# ---- reading it back --------------------------------------------------------
def summary(tenant_id=None, days=30, limit=500):
    """Rows + per-feature totals for GET /api/ai/usage.

    tenant_id None = every tenant (the operator view); the ENDPOINT decides who
    may ask for that, this function only answers."""
    since = _dt.date.today() - _dt.timedelta(days=max(1, int(days)) - 1)
    where, args = ["created_at >= %s"], [_local_midnight(since)]   # T2072: aware, see above
    if tenant_id:
        where.append("tenant_id = %s")
        args.append(tenant_id)
    clause = " WHERE " + " AND ".join(where)
    conn = pg_connect(connect_timeout=8)
    try:
        cur = conn.cursor()
        _ensure(cur)
        cur.execute(
            "SELECT tenant_id, feature, model, COUNT(*), COALESCE(SUM(tokens_in),0),"
            " COALESCE(SUM(tokens_out),0), COALESCE(SUM(cache_read),0),"
            " COALESCE(SUM(cost_usd),0) FROM panel.ai_usage" + clause +
            " GROUP BY tenant_id, feature, model ORDER BY SUM(cost_usd) DESC",
            tuple(args))
        totals = [{"tenant": r[0], "feature": r[1], "model": r[2], "calls": int(r[3]),
                   "tokensIn": int(r[4]), "tokensOut": int(r[5]),
                   "cacheRead": int(r[6]), "costUsd": float(r[7])}
                  for r in cur.fetchall()]
        cur.execute(
            "SELECT created_at, tenant_id, actor, feature, model, tokens_in, tokens_out,"
            " cache_read, cache_write, ms, attempts, status, cost_usd, detail"
            " FROM panel.ai_usage" + clause +
            " ORDER BY created_at DESC LIMIT %s", tuple(args) + (int(limit),))
        rows = [{"at": r[0].isoformat(), "tenant": r[1], "actor": r[2], "feature": r[3],
                 "model": r[4], "tokensIn": int(r[5]), "tokensOut": int(r[6]),
                 "cacheRead": int(r[7]), "cacheWrite": int(r[8]), "ms": int(r[9]),
                 "attempts": int(r[10]), "status": r[11], "costUsd": float(r[12]),
                 "detail": r[13]}
                for r in cur.fetchall()]
        return {"days": int(days), "since": since.isoformat(),
                "totals": totals, "rows": rows}
    finally:
        conn.close()
