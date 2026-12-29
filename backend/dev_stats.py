# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/dev_stats.py — in-RAM live telemetry for the developer stats widget (T989)
#
# Feeds GET /panel/dev-stats (router_dev_stats.py) behind the Topbar Activity
# pill. Everything here is process memory: counters, ring buffers and /proc //
# cgroup-v2 reads — NO database, NO subprocess, NO HTTP. That is the contract
# that makes the widget's 2s poll free.
#
# PER-TENANT from day one (the maintainer, 2026-08-10): the middleware labels every
# request with tenant_id_from_host, so "usage per client" later (T989 S4) is a
# rollup over this shape, not a rewrite. Counters are process-lifetime and reset
# on restart (same caveat as the pool counters, T810) — snapshot() carries
# `since` so a reader can tell "quiet day" from "just restarted". LATENCY
# percentiles are the deliberate exception (T999): they cover a moving window,
# because a verdict that can never expire is not a verdict — see _LAT.
#
# Threading model: req_start/req_end run on the event loop (pure-ASGI
# middleware); snapshot() runs in the sync-endpoint threadpool. One lock guards
# every shared structure; critical sections only mutate/copy, all math happens
# outside the lock.

import os
import re
import time
import asyncio
import threading
import collections

from .access_log import safe_address   # T2719
from .observability.swallow import swallow, swallow_counts   # T1026: a fallback may be broad, not silent

_LOCK = threading.Lock()
_STARTED = time.time()

# ── HTTP counters (global) ───────────────────────────────────────────────────
_HTTP = {
    "in_flight": 0,        # non-stream requests currently being served
    "in_flight_hw": 0,     # max concurrent in_flight since process start
    "total": 0,
    "s2xx": 0, "s3xx": 0, "s4xx": 0, "s5xx": 0,
}

# req/s: per-second buckets (epoch_sec, count). 121 covers the 60s window with
# slack; snapshot() sums the last full 60 seconds.
_BUCKETS = collections.deque(maxlen=121)

# Latency ring of the last completed non-stream requests, as (ts, ms, endpoint).
#
# The TIMESTAMP is what makes p50/p95/max mean "right now" rather than "the
# worst 5% since the process started" (T999). A bare ring of values only rotates
# under traffic: at one developer's pace (~0.25 req/s) it never does, so the
# opening burst of a single page load — 29 thumbnails, a menu, a table fetch —
# stayed in the verdict for the whole session and the "Worth a look" strip had
# no way to go out, not even after a restart, because the first page load
# refilled it immediately.
#
# The ENDPOINT rides along so the tail can be attributed. A latency number the
# reader cannot trace back to a request is exactly the T989 S5 failure mode: the
# meter accusing the application of something the meter itself invented.
_LAT = collections.deque(maxlen=2000)
_LAT_WINDOW_S = 300     # percentiles cover the last 5 minutes
# "Nobody else in the way": at most this many requests in flight on arrival for a
# sample to count towards quiet_p50. Two, not one, because the widget's own poll
# and a stray keepalive should not disqualify an otherwise idle moment.
_QUIET_CONC = 2
# Anything that ran longer than this is a stream/download in disguise (an SSE
# path we did not list, a big file) — counted in totals, kept OUT of the ring
# so one 10-minute connection cannot poison the percentiles.
_LAT_CEILING_MS = 60_000

# Per-endpoint aggregates on the NORMALIZED path:
# [count, err5, ms_sum, ms_max, conc_sum]. conc_sum / count = the average queue
# depth this endpoint met on arrival, which is what stops the table from
# convicting the busiest endpoint of the burst's slowness (T1003).
# Capped so garbage 404 paths can never grow this without bound.
_ENDPOINTS: dict = {}
_ENDPOINTS_CAP = 400
# The latency ring stores its endpoint BY REFERENCE, so 2000 samples of the same
# path hold one string, not 2000 copies. Capped alongside _ENDPOINTS for the same
# reason; sys.intern would do the pooling too, but interned strings live for the
# life of the process and no cap applies to them.
_KEY_POOL: dict = {}

# Per-tenant aggregates. "-" = no tenant resolved (apex, localhost, the docker
# bridge — i.e. system/internal traffic like the dev-status probe of LIVE).
_TENANTS: dict = {}
_TENANT_CAP = 200


def _tenant_rec(tenant: str):
    rec = _TENANTS.get(tenant)
    if rec is None:
        if len(_TENANTS) >= _TENANT_CAP:
            return None
        rec = {"in_flight": 0, "total": 0, "e4": 0, "e5": 0,
               "ms_sum": 0.0, "ms_max": 0, "last": 0.0, "sse": 0,
               "lat": collections.deque(maxlen=120)}   # (ts, ms), same window as _LAT
        _TENANTS[tenant] = rec
    return rec


# ── Period aggregates (T2021) ────────────────────────────────────────────────
# Everything above is process-lifetime (or a moving 5-min window), which is what
# the widget wants and exactly what a daily report cannot use: a restart zeroes
# it, and a lifetime MAXIMUM cannot be differenced at all. telemetry_dump.py
# writes one JSONL line per period, and these are that period's own counters,
# swapped out (and reset) by take_period() -- its only caller. A second caller
# would steal half of every period, so the widget never touches them.
_P_HTTP = {"total": 0, "s2xx": 0, "s3xx": 0, "s4xx": 0, "s5xx": 0,
           "in_flight_hw": 0, "rps_max": 0, "lag_max_ms": 0.0}
_P_EP: dict = {}        # key -> [count, err5, ms_sum, ms_max]; capped like _ENDPOINTS
_P_TEN: dict = {}       # tenant -> [total, e4, e5]; capped like _TENANTS
# First epoch second of the current period: a req/s bucket older than this
# belongs to the previous line and must not set this period's rps_max.
_P_START = [int(_STARTED)]


# Error ring: the last 5xx / raised-exception requests, newest last.
_ERRORS = collections.deque(maxlen=50)

# Open SSE/stream gauge (global; per-tenant lives in the tenant record).
_STREAMS_OPEN = 0
# A prefix whitelist rots the moment someone adds a stream elsewhere: the very
# first day this widget ran, GET /api/notifications/stream (17s max) sat outside
# /api/sse/* and dragged p95 to 1.8s, i.e. the panel accused itself of being
# slow. Hence the suffix rule too — long-lived endpoints in this codebase are
# named for what they are.
_STREAM_PREFIXES = ("/api/sse",)
_STREAM_SUFFIXES = ("/stream", "/events", "/subscribe")

# ── Path normalization (cardinality control) ─────────────────────────────────
# Row/record ids, uuids and long hex tokens all collapse to one endpoint key so
# /api/rows/8412 and /api/rows/8413 are the same line in "slow endpoints".
_RE_UUID = re.compile(r"/[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}(?=/|$)")
_RE_HEX  = re.compile(r"/[0-9a-fA-F]{16,}(?=/|$)")
_RE_NUM  = re.compile(r"/\d+(?=/|$)")


def _norm_path(path: str) -> str:
    path = _RE_UUID.sub("/:id", path)
    path = _RE_HEX.sub("/:id", path)
    path = _RE_NUM.sub("/:n", path)
    return safe_address(path)[:120]


def is_stream(path: str) -> bool:
    return path.startswith(_STREAM_PREFIXES) or path.endswith(_STREAM_SUFFIXES)


# ── Event-loop lag monitor ───────────────────────────────────────────────────
# A 1s asyncio.sleep should wake ~on time; the drift IS the scheduling lag. A
# blocking call on the loop (the T299 bug class that froze /api/health) shows up
# here live, before anyone notices the health probe missing its window.
_LAG = {"cur_ms": 0.0, "max_ms": 0.0}
# Freezes leave a mark: when the loop is blocked, this monitor cannot report it
# live (it is blocked too) — but it wakes up afterwards knowing exactly how long
# it was gone. Without a timestamped ring, that evidence collapses into a single
# max_ms with no answer to "when, and how often?" (T989 S7).
_LAG_SPIKES = collections.deque(maxlen=20)
_LAG_SPIKE_MS = 250.0
_monitor_task = None


async def _loop_lag_monitor():
    while True:
        t0 = time.monotonic()
        await asyncio.sleep(1.0)
        lag = max(0.0, (time.monotonic() - t0 - 1.0) * 1000.0)
        _LAG["cur_ms"] = lag
        if lag > _LAG["max_ms"]:
            _LAG["max_ms"] = lag
        if lag > _P_HTTP["lag_max_ms"]:
            with _LOCK:
                if lag > _P_HTTP["lag_max_ms"]:
                    _P_HTTP["lag_max_ms"] = lag
        if lag >= _LAG_SPIKE_MS:
            with _LOCK:
                _LAG_SPIKES.append({"ts": time.time(), "ms": round(lag, 1)})


def ensure_loop_monitor():
    """Idempotent, called from the middleware on the running loop. Lazy so
    importing this module never touches asyncio at import time."""
    global _monitor_task
    if _monitor_task is None or _monitor_task.done():
        try:
            _monitor_task = asyncio.get_running_loop().create_task(_loop_lag_monitor())
        except RuntimeError:
            pass  # no running loop (unit test import) — monitor stays off


# ── Recording ────────────────────────────────────────────────────────────────

def req_start(tenant: str):
    """Returns an OPAQUE token that the middleware hands straight back to
    req_end. It is no longer just a start time: it also carries how many
    requests were already in flight when this one arrived (T1003).

    That single integer is the difference between "this endpoint is slow" and
    "this endpoint arrived in a crowd". Measured: /panel/health does identical
    work at every concurrency, yet reports 13ms alone and 549ms with 150 in
    flight, because throughput flattens around 250-370 req/s and the wait is
    then just queue depth over throughput. Without recording the depth, the
    panel blames whichever endpoint happened to be the most numerous in a burst
    -- which is how thumbnails, whose warm path costs 7 microseconds, ended up
    looking like the panel's slowest thing.
    """
    with _LOCK:
        _HTTP["in_flight"] += 1
        conc = _HTTP["in_flight"]          # counts this request too: alone -> 1
        if _HTTP["in_flight"] > _HTTP["in_flight_hw"]:
            _HTTP["in_flight_hw"] = _HTTP["in_flight"]
        if conc > _P_HTTP["in_flight_hw"]:
            _P_HTTP["in_flight_hw"] = conc
        rec = _tenant_rec(tenant)
        if rec is not None:
            rec["in_flight"] += 1
    return (time.monotonic(), conc)


def req_end(tenant: str, method: str, path: str, status: int, t0, note: str = None):
    started, conc = t0
    ms = (time.monotonic() - started) * 1000.0
    now = time.time()
    sec = int(now)
    npath = _norm_path(path or "")
    key = f"{method} {npath}"
    is5 = status >= 500
    with _LOCK:
        if _HTTP["in_flight"] > 0:
            _HTTP["in_flight"] -= 1
        _HTTP["total"] += 1
        if   status >= 500: _HTTP["s5xx"] += 1
        elif status >= 400: _HTTP["s4xx"] += 1
        elif status >= 300: _HTTP["s3xx"] += 1
        else:               _HTTP["s2xx"] += 1
        _P_HTTP["total"] += 1
        if   status >= 500: _P_HTTP["s5xx"] += 1
        elif status >= 400: _P_HTTP["s4xx"] += 1
        elif status >= 300: _P_HTTP["s3xx"] += 1
        else:               _P_HTTP["s2xx"] += 1
        if _BUCKETS and _BUCKETS[-1][0] == sec:
            _BUCKETS[-1][1] += 1
        else:
            if (_BUCKETS and _BUCKETS[-1][0] >= _P_START[0]
                    and _BUCKETS[-1][1] > _P_HTTP["rps_max"]):
                _P_HTTP["rps_max"] = _BUCKETS[-1][1]   # the second just closed
            _BUCKETS.append([sec, 1])
        pep = _P_EP.get(key)
        if pep is None and len(_P_EP) < _ENDPOINTS_CAP:
            pep = _P_EP[key] = [0, 0, 0.0, 0.0]
        if pep is not None:
            pep[0] += 1
            if is5: pep[1] += 1
            pep[2] += ms
            if ms > pep[3]: pep[3] = ms
        pt = _P_TEN.get(tenant)
        if pt is None and len(_P_TEN) < _TENANT_CAP:
            pt = _P_TEN[tenant] = [0, 0, 0]
        if pt is not None:
            pt[0] += 1
            if   status >= 500: pt[2] += 1
            elif status >= 400: pt[1] += 1
        if ms <= _LAT_CEILING_MS:
            ep_key = _KEY_POOL.get(key)
            if ep_key is None and len(_KEY_POOL) < _ENDPOINTS_CAP:
                ep_key = _KEY_POOL[key] = key
            _LAT.append((now, ms, ep_key, conc))
        ep = _ENDPOINTS.get(key)
        if ep is None and len(_ENDPOINTS) < _ENDPOINTS_CAP:
            ep = _ENDPOINTS[key] = [0, 0, 0.0, 0.0, 0]
        if ep is not None:
            ep[0] += 1
            if is5: ep[1] += 1
            ep[2] += ms
            if ms > ep[3]: ep[3] = ms
            ep[4] += conc
        rec = _tenant_rec(tenant)
        if rec is not None:
            rec["total"] += 1
            if   status >= 500: rec["e5"] += 1
            elif status >= 400: rec["e4"] += 1
            rec["ms_sum"] += ms
            if ms > rec["ms_max"]: rec["ms_max"] = ms
            rec["last"] = now
            if ms <= _LAT_CEILING_MS:
                rec["lat"].append((now, ms))
        if status >= 400 or note:
            # 4xx lands here too (T989 S7): a per-tenant "2 err" badge with no
            # way to see WHAT failed is an alarm without an address — and 4xx is
            # usually benign (a 401 on a probe, a 404 on a stale link), which is
            # exactly the distinction the reader needs to make. Rendered apart
            # from 5xx in the UI.
            _ERRORS.append({
                "ts": now, "tenant": tenant, "method": method,
                "path": safe_address(path or "")[:160], "status": status,
                "ms": round(ms, 1), "note": (note or "")[:300],
            })


def stream_start(tenant: str):
    global _STREAMS_OPEN
    with _LOCK:
        _STREAMS_OPEN += 1
        rec = _tenant_rec(tenant)
        if rec is not None:
            rec["sse"] += 1
            rec["last"] = time.time()


def stream_end(tenant: str):
    global _STREAMS_OPEN
    with _LOCK:
        if _STREAMS_OPEN > 0:
            _STREAMS_OPEN -= 1
        rec = _TENANTS.get(tenant)
        if rec is not None and rec["sse"] > 0:
            rec["sse"] -= 1


# ── /proc + cgroup-v2 readers (stdlib only — psutil is not installed) ───────
# Each reader answers None for "I do not know", and DevStatsPill renders that as
# a dash rather than a zero -- so a missing value is not a fake answer. What the
# original `except Exception` did hide was the OTHER kind of failure: a NameError
# or AttributeError left by a refactor swallowed here would show up as a tile
# reading "unknown" forever, with nothing in the journal and nothing in GlitchTip
# (T1026). So the handlers are split: the ENVIRONMENTAL failure a reader is
# genuinely built to expect stays quiet, everything else goes through swallow()
# and keeps the panel alive. /proc/self/status, /proc/self/stat and /proc/meminfo
# are stable kernel ABIs, so only absence is environmental there; the cgroup
# reader is the one with real host-to-host variation.

def _rss_bytes():
    try:
        with open("/proc/self/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) * 1024
    except OSError:
        pass                    # no /proc on this host -> unknown, not zero
    except Exception:
        swallow("dev_stats._rss_bytes")
    return None


def _cgroup_mem():
    """current/high/max of OUR cgroup — i.e. RSS against the systemd
    MemoryHigh=2G / MemoryMax=3G that ended the 2026-07-08 7G OOM runaway."""
    try:
        with open("/proc/self/cgroup") as f:
            rel = f.read().strip().split("::", 1)[1]
        base = "/sys/fs/cgroup" + rel
        def _read(name):
            with open(base + "/" + name) as fh:
                raw = fh.read().strip()
            return None if raw == "max" else int(raw)
        return {"current": _read("memory.current"),
                "high": _read("memory.high"),
                "max": _read("memory.max")}
    except (OSError, IndexError, ValueError):
        # Environmental: no cgroup fs, a v1 layout with no "::" in the line, the
        # memory controller not delegated, or a value we cannot read as a number.
        return None
    except Exception:
        swallow("dev_stats._cgroup_mem")
        return None


_CPU_LAST = {"t": 0.0, "ticks": 0}
_CPU_PERIOD = {"t": 0.0, "ticks": 0}   # T2021: the dump's own baseline, so the widget's 2s poll cannot shorten it
try:
    _CLK_TCK = os.sysconf("SC_CLK_TCK") or 100
except Exception:   # silent-ok: no sysconf on this platform -> the POSIX default is the right answer
    _CLK_TCK = 100


def _cpu_percent(last=_CPU_LAST):
    """utime+stime delta from /proc/self/stat between calls sharing `last`.
    First call (and any call <0.5s after the previous) reports None."""
    try:
        with open("/proc/self/stat") as f:
            parts = f.read().split()
        ticks = int(parts[13]) + int(parts[14])
        now = time.monotonic()
        prev_t, prev_ticks = last["t"], last["ticks"]
        last["t"], last["ticks"] = now, ticks
        if prev_t and (now - prev_t) >= 0.5:
            return round((ticks - prev_ticks) / _CLK_TCK / (now - prev_t) * 100.0, 1)
    except OSError:
        pass                    # no /proc on this host -> unknown, not zero
    except Exception:
        swallow("dev_stats._cpu_percent")
    return None


def _host_mem():
    try:
        vals = {}
        with open("/proc/meminfo") as f:
            for line in f:
                k, _, rest = line.partition(":")
                if k in ("MemTotal", "MemAvailable"):
                    vals[k] = int(rest.split()[0]) * 1024
                    if len(vals) == 2:
                        break
        return {"total": vals.get("MemTotal"), "available": vals.get("MemAvailable")}
    except OSError:
        return None             # no /proc/meminfo -> unknown, not zero
    except Exception:
        swallow("dev_stats._host_mem")
        return None


def _p_index(n, p):
    """Index of the p-th percentile in a sorted list of n values. Shared with
    _latency_window so "the tail" is the same set of samples the p95 came from —
    two copies of this arithmetic would drift by a sample and quietly disagree."""
    return min(n - 1, max(0, int(round(p / 100.0 * (n - 1)))))


def _percentile(sorted_vals, p):
    if not sorted_vals:
        return None
    return round(sorted_vals[_p_index(len(sorted_vals), p)], 1)


def _latency_window(samples, now):
    """Percentiles over the last _LAT_WINDOW_S seconds, plus who owns the tail.

    `max_all` stays lifetime on purpose: a one-off 17s freeze (the T989 S5 kind)
    must not disappear from the snapshot merely because it aged out of the
    window — the window decides the VERDICT, not what is worth remembering.

    `tail` names the endpoint holding most of the samples at or above p95, so
    the alarm arrives with an address instead of a bare number, and reports the
    median queue depth (`conc`) those samples met on arrival.

    `quiet_p50` is the honest counterpart to p95 (T1003): the median of requests
    that arrived with almost nobody else in flight — what the panel costs when
    it is NOT queueing. p95 says what the user waited; quiet_p50 says how much of
    that was work. High p95 with a low quiet_p50 means "a burst", not "a slow
    endpoint", and having both numbers is what makes that visible instead of
    guessable. Measured on this very backend: identical work reports 13ms alone
    and 549ms with 150 in flight, because throughput flattens near 250-370 req/s
    and the rest is queue depth divided by throughput.
    """
    all_ms = [ms for _ts, ms, _k, _c in samples]
    cut = now - _LAT_WINDOW_S
    win = sorted(((ms, k, c) for ts, ms, k, c in samples if ts >= cut),
                 key=lambda r: r[0])
    vals = [ms for ms, _k, _c in win]

    tail = None
    if win:
        rows = win[_p_index(len(win), 95):]
        named = [k for _ms, k, _c in rows if k]
        depths = sorted(c for _ms, _k, c in rows)
        if named:
            path, count = collections.Counter(named).most_common(1)[0]
            tail = {"path": path, "count": count, "of": len(rows),
                    "conc": depths[len(depths) // 2]}

    quiet = sorted(ms for ms, _k, c in win if c <= _QUIET_CONC)

    return {
        "p50": _percentile(vals, 50), "p90": _percentile(vals, 90),
        "p95": _percentile(vals, 95),
        "max": round(vals[-1], 1) if vals else None,
        "n": len(vals), "window_s": _LAT_WINDOW_S,
        "max_all": round(max(all_ms), 1) if all_ms else None,
        "tail": tail,
        "quiet_p50": _percentile(quiet, 50), "quiet_n": len(quiet),
        "quiet_conc": _QUIET_CONC,
    }


# ── Snapshot ─────────────────────────────────────────────────────────────────

def snapshot(pool=None) -> dict:
    now = time.time()
    with _LOCK:
        http = dict(_HTTP)
        buckets = [b[:] for b in _BUCKETS]
        lat = list(_LAT)
        endpoints = {k: v[:] for k, v in _ENDPOINTS.items()}
        tenants = {t: {**{k: v for k, v in r.items() if k != "lat"},
                       "lat": list(r["lat"])} for t, r in _TENANTS.items()}
        errors = list(_ERRORS)
        streams_open = _STREAMS_OPEN

    # req/s over the last full second + 60s average
    cur_sec = int(now)
    rps_now = next((c for s, c in reversed(buckets) if s == cur_sec - 1), 0)
    rps_60 = round(sum(c for s, c in buckets if s > cur_sec - 61 and s < cur_sec) / 60.0, 2)

    latency = _latency_window(lat, now)

    slow = sorted(endpoints.items(), key=lambda kv: kv[1][2], reverse=True)[:8]
    slow_endpoints = [{
        "path": k, "count": v[0], "err5": v[1],
        "avg_ms": round(v[2] / v[0], 1) if v[0] else 0,
        "max_ms": round(v[3], 1),
        "avg_conc": round(v[4] / v[0], 1) if v[0] else 0,
    } for k, v in slow]

    tenant_rows = []
    lat_cut = now - _LAT_WINDOW_S
    for t, r in sorted(tenants.items(), key=lambda kv: kv[1]["total"], reverse=True):
        tl = sorted(ms for ts, ms in r["lat"] if ts >= lat_cut)
        tenant_rows.append({
            "tenant": t, "total": r["total"], "e4": r["e4"], "e5": r["e5"],
            "in_flight": r["in_flight"], "sse": r["sse"],
            "avg_ms": round(r["ms_sum"] / r["total"], 1) if r["total"] else 0,
            "p95_ms": _percentile(tl, 95),
            "max_ms": round(r["ms_max"], 1),
            "last_ago_s": int(now - r["last"]) if r["last"] else None,
        })

    try:
        from .sse import subscriber_counts
        sse_counts = subscriber_counts()
    except Exception:
        sse_counts = None

    return {
        "ts": now,
        "since": _STARTED,
        "uptime_s": int(now - _STARTED),
        "http": {**http, "rps_now": rps_now, "rps_60": rps_60, "latency": latency},
        "slow_endpoints": slow_endpoints,
        "tenants": tenant_rows,
        "errors": [{**e} for e in reversed(errors)],
        "streams_open": streams_open,
        "sse": sse_counts,
        "pool": pool,
        "loop": {"lag_ms": round(_LAG["cur_ms"], 1), "lag_max_ms": round(_LAG["max_ms"], 1),
                 "spikes": [dict(s) for s in reversed(list(_LAG_SPIKES))]},
        # T1343: swallow_counts() had exactly one reader -- a test. Every
        # swallow() in the backend increments a counter nobody looked at, so a
        # fallback that started firing in production was visible only to whoever
        # happened to grep the journal. The Activity panel polls this payload
        # every 2 s; the counters ride along at zero cost.
        "fallbacks": swallow_counts(),
        "proc": {
            "rss": _rss_bytes(),
            "cgroup": _cgroup_mem(),
            "cpu_pct": _cpu_percent(),
        },
        "host": {
            "load": list(os.getloadavg()) if hasattr(os, "getloadavg") else None,
            "cores": os.cpu_count(),   # so the UI can judge loadavg instead of showing a bare number
            "mem": _host_mem(),
        },
    }


# ── Period take (T2021) ──────────────────────────────────────────────────────

_TOP_SLOW = 5
_ERRORS_PER_PERIOD = 20


def take_period(prev_ts: float) -> dict:
    """The period since `prev_ts` (the previous take, or process start), then a
    reset of the period counters. Memory only, like snapshot(): the T989
    contract holds for the dump too. Counts are increments, never lifetime
    totals, so a reader sums lines across restarts without differencing.

    Latency, per-tenant p95, errors and lag spikes are read from the existing
    timestamped rings filtered by `prev_ts` -- no second copy of the samples.
    Under heavy traffic the 2000-sample ring may cover less than the period;
    `latency.n` says how many samples the percentiles came from."""
    now = time.time()
    with _LOCK:
        http = dict(_P_HTTP)
        eps = {k: v[:] for k, v in _P_EP.items()}
        tens = {t: v[:] for t, v in _P_TEN.items()}
        for k in _P_HTTP:
            _P_HTTP[k] = 0
        _P_HTTP["lag_max_ms"] = 0.0
        # A period that starts mid-burst must not read as idle.
        _P_HTTP["in_flight_hw"] = _HTTP["in_flight"]
        _P_EP.clear()
        _P_TEN.clear()
        # The newest bucket has not been compared yet (that happens when the
        # NEXT second opens), so it is taken here if it lies in this period.
        cur = _BUCKETS[-1][1] if _BUCKETS and _BUCKETS[-1][0] >= _P_START[0] else 0
        # The next period starts at the next WHOLE second: the boundary second
        # is this line's, or it would stay "newest" and be counted again.
        _P_START[0] = int(now) + 1
        lat = [(ms, k) for ts, ms, k, _c in _LAT if ts >= prev_ts]
        ten_lat = {t: [ms for ts, ms in r["lat"] if ts >= prev_ts]
                   for t, r in _TENANTS.items() if t in tens}
        errors = [dict(e) for e in _ERRORS if e["ts"] > prev_ts]
        spikes = [s["ms"] for s in _LAG_SPIKES if s["ts"] > prev_ts]
        streams_open = _STREAMS_OPEN
    http["rps_max"] = max(http["rps_max"], cur)

    vals = sorted(ms for ms, _k in lat)
    slow = sorted(eps.items(), key=lambda kv: kv[1][2], reverse=True)[:_TOP_SLOW]
    tenants = []
    for t, (total, e4, e5) in sorted(tens.items(), key=lambda kv: kv[1][0], reverse=True):
        tenants.append({"tenant": t, "total": total, "e4": e4, "e5": e5,
                        "p95_ms": _percentile(sorted(ten_lat.get(t) or []), 95)})
    for e in errors:
        e["ts"] = round(e["ts"], 3)

    return {
        "requests": http["total"],
        "s2xx": http["s2xx"], "s3xx": http["s3xx"],
        "s4xx": http["s4xx"], "s5xx": http["s5xx"],
        "rps_max": http["rps_max"],
        "in_flight_hw": http["in_flight_hw"],
        "latency": {"p50": _percentile(vals, 50), "p95": _percentile(vals, 95),
                    "max": round(vals[-1], 1) if vals else None, "n": len(vals)},
        "loop": {"lag_max_ms": round(http["lag_max_ms"], 1),
                 "spikes": len(spikes), "spikes_ms": spikes},
        "streams_open": streams_open,
        "slow_endpoints": [{
            "path": k, "count": v[0], "err5": v[1],
            "avg_ms": round(v[2] / v[0], 1) if v[0] else 0,
            "max_ms": round(v[3], 1)} for k, v in slow],
        "tenants": tenants,
        "errors_n": len(errors),
        "errors": errors[-_ERRORS_PER_PERIOD:],
        "proc": {"rss": _rss_bytes(), "cgroup": _cgroup_mem(),
                 "cpu_pct": _cpu_percent(_CPU_PERIOD)},
    }
