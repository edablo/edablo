# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pg_headroom.py -- how close PostgreSQL is to max_connections (T1008)
#
# On 2026-08-12 the database ran out of connection slots overnight and the only
# signal was a user who could not enter beta: the panel's own pool looked healthy
# (pg_pool_stats counts OUR connections, the leak was in another client).
#
# No connection of its own: the reading rides on the health probe's dedicated
# connection (router_health._db_probe_cached), at most once per SAMPLE_EVERY_S.
# Everybody else -- /panel/dev-stats -- reads memory only (the T989 contract).
#
# The alarm is one ERROR log line (= a GlitchTip issue) when the level enters
# "bad", repeated at most every ALARM_EVERY_S while it stays there.

import logging
import threading
import time

from .observability.swallow import swallow

log = logging.getLogger(__name__)

SAMPLE_EVERY_S = 30.0
ALARM_EVERY_S = 3600.0
WARN_AT = 0.6    # the same two thresholds colour the row in DevStatsPill
BAD_AT = 0.8

_SQL = (
    "SELECT count(*), "
    "       count(*) FILTER (WHERE state = 'idle'), "
    "       current_setting('max_connections')::int "
    "FROM pg_stat_activity WHERE backend_type = 'client backend'"
)

_lock = threading.Lock()
_state = {"at": 0.0, "used": None, "idle": None, "max": None,
          "high_water": 0, "refused": 0, "last_refused": None}
_alarm = {"at": None}


def level(used, limit) -> str:
    if not used or not limit:
        return "ok"
    r = used / limit
    return "bad" if r >= BAD_AT else "warn" if r >= WARN_AT else "ok"


def _raise_alarm(message: str, now: float) -> None:
    with _lock:
        if _alarm["at"] is not None and now - _alarm["at"] < ALARM_EVERY_S:
            return
        _alarm["at"] = now
    log.error(message)


def record(used: int, idle: int, limit: int, now: float | None = None) -> None:
    """One reading. Split from sample() so the alarm is testable without a database."""
    now = time.monotonic() if now is None else now
    with _lock:
        _state.update(at=now, used=used, idle=idle, max=limit,
                      high_water=max(_state["high_water"], used))
    lv = level(used, limit)
    if lv == "bad":
        _raise_alarm(f"[pg-headroom] {used} of {limit} PostgreSQL connections in use "
                     f"({idle} idle)", now)
    elif lv == "ok":
        with _lock:
            _alarm["at"] = None   # recovered: the next climb is a new alarm, not a repeat


def sample(conn) -> None:
    """Read the server-wide count on a connection the caller already holds.
    Throttled; never raises -- it runs inside the health probe."""
    now = time.monotonic()
    with _lock:
        if _state["at"] and now - _state["at"] < SAMPLE_EVERY_S:
            return
    try:
        cur = conn.cursor()
        cur.execute(_SQL)
        used, idle, limit = cur.fetchone()
        record(int(used), int(idle), int(limit), now)
    except Exception as e:                                       # noqa: BLE001
        swallow("pg_headroom.sample", error=str(e)[:200])


def note_failure(exc) -> None:
    """The probe could not connect. "No slot left" is the one failure this module
    exists for, and it is also the one where sample() cannot run."""
    text = str(exc).lower()
    if "too many clients" not in text and "remaining connection slots" not in text:
        return
    with _lock:
        _state["refused"] += 1
        _state["last_refused"] = time.time()
    _raise_alarm("[pg-headroom] PostgreSQL refused a connection: no slot left", time.monotonic())


def state() -> dict:
    """Memory only. `age_s` says how old the reading is: nobody polls health on an
    idle night, and an old number must not pass for a current one."""
    with _lock:
        s = dict(_state)
    at = s.pop("at")
    s["age_s"] = int(time.monotonic() - at) if at else None
    s["level"] = level(s["used"], s["max"])
    return s
