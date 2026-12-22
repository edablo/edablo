# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/telemetry_dump.py — periodic JSONL dump of the dev-stats telemetry (T2021)
#
# /panel/dev-stats answers only on the DEV build, only to a developer session,
# and only about the last few minutes since the process started. A daily report
# read by a cron job has none of those three: no cookie, LIVE traffic, a whole
# day across restarts. So BOTH processes (LIVE and DEV) append one line every
# _PERIOD_S to
#
#     <state dir>/telemetry/<env>-YYYYMMDD.jsonl      (server local date)
#
# and each line is the INCREMENT since the previous one (dev_stats.take_period),
# never a lifetime counter: a day is the plain sum of its lines, a restart is a
# new `since`, and no reader ever differences two counters across a reset.
#
# Contract (T989, unchanged): memory only — no DB query, no HTTP. The line is
# built and written in a worker thread (asyncio.to_thread), never on a request
# path, and a failed write is logged ONCE and then the process carries on: the
# meter must not be the thing that takes the panel down.
#
# A restart under SSE is a SIGKILL after 5 s, so the last partial period is
# written from a chained SIGTERM handler, not only from the shutdown event.
#
# Retention: the writer deletes its own env's files older than _KEEP_DAYS, once
# per local day. No cron to forget, and each process cleans only its own prefix.

import os
import json
import time
import signal
import asyncio
import threading

from . import dev_stats
from .observability.swallow import swallow, swallow_counts

_PERIOD_S = 300
_KEEP_DAYS = 30
# Same literal as backend/scripts/tool_state.STATE_DIR_DEFAULT (that module is a
# script helper, not importable from the app); $EDABLO_STATE_DIR overrides both.
_STATE_DIR_DEFAULT = "/srv/edablo-state"

_LOCK = threading.Lock()          # one line at a time: the loop tick vs the shutdown flush
_STATE = {"prev_ts": dev_stats._STARTED, "pool": None, "fallbacks": {},
          "first": True, "pruned_day": None, "failed": False, "flushed": False}
_task = None


def enabled() -> bool:
    return os.environ.get("EDABLO_TELEMETRY", "1") != "0"


def env_name() -> str:
    return "dev" if os.environ.get("PANEL_ENV", "live") == "dev" else "live"


def out_dir() -> str:
    return (os.environ.get("EDABLO_TELEMETRY_DIR")
            or os.path.join(os.environ.get("EDABLO_STATE_DIR") or _STATE_DIR_DEFAULT,
                            "telemetry"))


def _pool_delta():
    """Pool counters as increments, maxima as this period's peaks. None when the
    pool module is unusable (a test import with no DB config)."""
    try:
        from .pg import pg_pool_take_period
        cur = pg_pool_take_period()
    except ImportError:
        return None
    prev = _STATE["pool"] or {}
    # pg's counters reset with the process exactly like ours, so prev is always
    # this process's previous take (or nothing): an increment can't go negative.
    out = {k: cur[k] - prev.get(k, 0) for k in ("checkouts", "waited", "exhausted")}
    out.update(high_water=cur["high_water"], wait_ms_max=cur["wait_ms_max"],
               in_use=cur["in_use"], max=cur["max"])
    _STATE["pool"] = cur
    return out


def _fallbacks_delta():
    cur = swallow_counts()
    prev = _STATE["fallbacks"]
    _STATE["fallbacks"] = dict(cur)
    return {k: v - prev.get(k, 0) for k, v in cur.items() if v - prev.get(k, 0)}


def build_line(now: float = None) -> dict:
    now = time.time() if now is None else now
    prev = _STATE["prev_ts"]
    body = dev_stats.take_period(prev)
    line = {
        "v": 1,
        "ts": round(now, 3),
        "local": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(now)),
        "env": env_name(),
        "since": round(dev_stats._STARTED, 3),
        "pid": os.getpid(),
        "period_s": round(now - prev, 1),
        "first": _STATE["first"],      # first line of this process: period counts from start
    }
    line.update(body)
    line["pool"] = _pool_delta()
    line["fallbacks"] = _fallbacks_delta()
    _STATE["prev_ts"] = now
    _STATE["first"] = False
    return line


def _prune(d: str, today: str):
    prefix = env_name() + "-"
    cutoff = time.strftime("%Y%m%d", time.localtime(time.time() - _KEEP_DAYS * 86400))
    for name in os.listdir(d):
        if not (name.startswith(prefix) and name.endswith(".jsonl")):
            continue
        day = name[len(prefix):-len(".jsonl")]
        if len(day) == 8 and day.isdigit() and day < cutoff:
            os.remove(os.path.join(d, name))
    _STATE["pruned_day"] = today


def write_once(now: float = None, final: bool = False):
    """Build one line and append it. Never raises. After the final (shutdown)
    line nothing more is written, so a tick racing the exit adds no stub."""
    with _LOCK:
        if _STATE["flushed"]:
            return None
        if final:
            _STATE["flushed"] = True
        try:
            line = build_line(now)
            d = out_dir()
            os.makedirs(d, exist_ok=True)
            day = time.strftime("%Y%m%d", time.localtime(line["ts"]))
            path = os.path.join(d, f"{line['env']}-{day}.jsonl")
            data = json.dumps(line, separators=(",", ":"), default=str) + "\n"
            with open(path, "a", encoding="utf-8") as f:
                f.write(data)       # one write per line: readers never see half of one
            if _STATE["pruned_day"] != day:
                _prune(d, day)
            if _STATE["failed"]:
                print(f"[T2021] telemetry dump writing again: {path}", flush=True)
            _STATE["failed"] = False
            return path
        except OSError as e:
            # Environmental (disk full, permissions, missing mount): log on the
            # first failure of a streak only, the next success says so.
            if not _STATE["failed"]:
                print(f"[T2021] telemetry dump failed, will keep trying: {e!r}", flush=True)
            _STATE["failed"] = True
        except Exception:
            swallow("telemetry_dump.write_once")
        return None


async def _loop():
    while True:
        # Align to wall-clock multiples of the period, so LIVE and DEV lines
        # share timestamps and a day splits cleanly at midnight.
        now = time.time()
        await asyncio.sleep(_PERIOD_S - (now % _PERIOD_S) + 0.05)
        await asyncio.to_thread(write_once)


def _chain_sigterm():
    """Write the last partial period when systemd says stop.

    The shutdown event alone does NOT do it, measured on the first deploy: an
    open SSE stream keeps uvicorn in "Waiting for connections to close" until
    TimeoutStopSec (5 s) runs out and systemd sends SIGKILL, so shutdown
    handlers never run and every restart dropped up to a period from the file.
    uvicorn installs its own SIGTERM handler (signal.signal, before startup);
    this wraps it and then calls it, so its behaviour is unchanged.

    The line is written from a THREAD, never in the handler: a signal handler
    runs on the loop thread between bytecodes, possibly while that thread holds
    dev_stats._LOCK inside req_end, and take_period needs the same lock. The
    thread is non-daemon so a fast clean exit still waits the few ms it takes."""
    if threading.current_thread() is not threading.main_thread():
        return
    prev = signal.getsignal(signal.SIGTERM)

    def _on_term(sig, frame):
        threading.Thread(target=write_once, kwargs={"final": True},
                         name="telemetry-final", daemon=False).start()
        if callable(prev):
            prev(sig, frame)
        elif prev == signal.SIG_DFL:
            signal.signal(sig, signal.SIG_DFL)
            signal.raise_signal(sig)

    signal.signal(signal.SIGTERM, _on_term)


def start():
    """Idempotent; called from the app's startup event on the running loop."""
    global _task
    if not enabled():
        return
    if _task is None or _task.done():
        _task = asyncio.get_running_loop().create_task(_loop())
        _chain_sigterm()


def flush_on_shutdown():
    """The clean-exit path; the SIGTERM chain usually got there first, and the
    `flushed` guard makes the second call a no-op."""
    if enabled() and _task is not None:
        write_once(final=True)
