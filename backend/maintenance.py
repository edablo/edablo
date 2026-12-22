# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/maintenance.py
# T1993: planned-maintenance mode (read-only panel while Baserow restarts).
#
# WHY THIS EXISTS. A restart of the Baserow container (image swap, upgrade) takes
# 1-3 min and was invisible to the panel: /api/health asks PostgreSQL only, and
# PostgreSQL stays up, so the offline overlay never showed. Reads kept working
# (they go to pg), while every WRITE goes through Baserow REST and failed with a
# raw "Baserow error: Connection refused". Caddy's handle_errors page covers the
# case where the PANEL process is down -- not this one.
#
# HOW IT WORKS.
#   * The switch is the PRESENCE of one file on the serving host, read by BOTH
#     serving processes (LIVE :8082 and DEV :8083 share the host):
#       /path/to/edablo-maintenance.json   (override: EDABLO_MAINTENANCE_FILE)
#     `edablo-maintenance on|off|status` writes/removes it. Presence alone is the
#     switch -- an unreadable or empty file still means ON, so a half-written file
#     can never silently re-open writes during a restart.
#   * guard_write() sits in the two Baserow write transports (_br_user_write for
#     row writes, _br_j for admin/schema writes). Gating the TRANSPORT instead of a
#     list of routes is deliberate: many POST routes are reads (aggregate, pivot,
#     export, formula-preview...), and a route list would either block reads or
#     miss the next write route. Every Baserow mutation funnels through these two.
#   * 423 Locked, same family as snapshot read-only mode: a 4xx tells the client
#     "this did NOT land" (optimistic rollback + a clear message), a 5xx would say
#     "unknown" and raise the reconnect overlay. T2150: the detail is a {code, params}
#     payload (params.message = the English sentence below) so the client resolves it
#     through errors.maintenance_on in the user's language; both
#     jsonOrThrowQuiet and _throwApiError show a string detail verbatim.
#   * baserow_ok(): a cached probe of Baserow's own /api/_health/, so the panel
#     also tells users when Baserow is down WITHOUT the flag (unplanned restart).
#     It only feeds the banner; it never blocks anything (a false negative must
#     not be able to stop writes).

import json, os, threading, time, urllib.request

from fastapi import HTTPException

MAINT_FILE = os.environ.get("EDABLO_MAINTENANCE_FILE") or "/srv/edablo-maintenance.json"
MAINT_STATUS = 423
MAINT_DETAIL = ("Scheduled maintenance: saving is paused for a few minutes. "
                "This change was not saved - please try again shortly.")

_READ_METHODS = ("GET", "HEAD", "OPTIONS")

# Re-stat at most once a second: every Baserow write consults this, so it must
# cost nothing, yet `edablo-maintenance on` must take effect within a second.
_STAT_EVERY_S = 1.0
_cache = {"checked": 0.0, "mtime": None, "state": None}


def state():
    """{'on': True, 'msg': str, 'since': str|None} while the flag file exists, else None."""
    now = time.monotonic()
    if now - _cache["checked"] < _STAT_EVERY_S:
        return _cache["state"]
    _cache["checked"] = now
    try:
        st = os.stat(MAINT_FILE)
    except FileNotFoundError:
        _cache["mtime"] = None
        _cache["state"] = None
        return None
    # silent-ok: a stat that fails for another reason keeps the last known answer
    except OSError:
        return _cache["state"]
    if _cache["state"] is not None and st.st_mtime == _cache["mtime"]:
        return _cache["state"]
    data = {}
    try:
        with open(MAINT_FILE, encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            data = raw
    # silent-ok: presence is the switch -- an unreadable file is still ON (see header)
    except Exception:
        data = {}
    s = {"on": True,
         "msg": str(data.get("msg") or "")[:300],
         "since": str(data.get("since") or "")[:40] or None}
    _cache["mtime"] = st.st_mtime
    _cache["state"] = s
    return s


def guard_write(method: str) -> None:
    """Raise 423 for a Baserow MUTATION while maintenance is on. Reads pass."""
    if (method or "GET").upper() in _READ_METHODS:
        return
    if state() is not None:
        raise HTTPException(status_code=MAINT_STATUS, detail={"code": "maintenance_on", "params": {"message": MAINT_DETAIL}},
                            headers={"Retry-After": "60"})


# ── Baserow reachability (banner only) ──────────────────────────────────────
_PROBE_TTL_S = 10.0
_PROBE_TIMEOUT_S = 2
_probe = {"at": 0.0, "ok": True}
_probe_lock = threading.Lock()


def baserow_ok() -> bool:
    """True when Baserow's /api/_health/ answers 2xx. Cached for 10 s and
    single-flight: every signed-in tab polls /api/health every 15 s, and a dead
    Baserow must not turn that into one 2 s timeout per tab per poll."""
    now = time.monotonic()
    if now - _probe["at"] < _PROBE_TTL_S:
        return _probe["ok"]
    if not _probe_lock.acquire(blocking=False):
        return _probe["ok"]          # someone else is probing right now
    try:
        from .baserow_client import _br_internal_url, br_host_headers   # lazy: no import cycle
        ok = False
        try:
            req = urllib.request.Request(f"{_br_internal_url()}/api/_health/",
                                         headers=br_host_headers())
            with urllib.request.urlopen(req, timeout=_PROBE_TIMEOUT_S) as r:
                ok = 200 <= r.status < 300
        # silent-ok: any failure to reach Baserow IS the answer (down)
        except Exception:
            ok = False
        _probe["ok"] = ok
        _probe["at"] = time.monotonic()
        return ok
    finally:
        _probe_lock.release()
