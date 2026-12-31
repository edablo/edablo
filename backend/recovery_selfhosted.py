# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/recovery_selfhosted.py  (T2642)
# Recovery as an OPTION of a self-hosted installation.
#
#   EDABLO_RECOVERY=off      (or unset) as before T2642: no menu entry, /api/recovery
#                            answers 404, nothing runs.
#   EDABLO_RECOVERY=nightly  the service `recovery` of selfhosted/docker-compose.yml makes
#                            a copy of the database every night and opens one on request.
#   EDABLO_RECOVERY=minute   nightly, and the same service records every change of the
#                            database as it happens (no replication slot, nothing set on
#                            the live database), so any second of the last days can be opened.
#
# On OUR servers the variable is never read: Recovery there is what it was (systemd unit,
# pgBackRest, the encrypted nightly dump), and level() answers "platform".
#
# The panel never touches a backup file and has no docker socket. It asks through the
# database: a row in panel.recovery_jobs (phase 'queued') is the request, and the worker
# (selfhosted/recovery-worker.sh) reports what it has in panel.recovery_worker and
# panel.recovery_points. Everything after "the sandbox is ready" -- comparing, bringing
# rows back, Undo -- is the same code as on our servers.
import os
import re
from datetime import datetime, timezone

from . import edablo_mode
from .pg import PgError
from .recovery_common import _conn
from .observability.swallow import swallowed

ENV_VAR = "EDABLO_RECOVERY"
OFF = "off"
NIGHTLY = "nightly"
MINUTE = "minute"
PLATFORM = "platform"
_LEVELS = (OFF, NIGHTLY, MINUTE)

_WORKER_DEAD_SEC = 120            # the worker reports every 30 s
_OPEN_MARGIN = 1024 ** 3          # opening: 2 x database + this must be free
_OPEN_MIN_MEMORY = 300 * 1024 ** 2
_HISTORY_FRESH_SEC = 150          # "to now": the worker said so at most this long ago

_NOT_RUNNING = ("The recovery service is not running on this server. Start it in the "
                "installation folder with ./recovery.sh nightly, or look at its log: "
                "sudo docker compose logs recovery. If that folder has no recovery.sh, its files "
                "are older than the edablo image: unpack the files of this version "
                "(README, section 6 \"Update\")")


def level():
    """`platform` on our servers; otherwise the installation's setting. A value that is
    not known reads as `off`: the careful side, and db-setup has then not made the role."""
    if not edablo_mode.is_self_hosted():
        return PLATFORM
    v = (os.environ.get(ENV_VAR) or "").strip().lower()
    return v if v in _LEVELS else OFF


def active():
    """True when THIS installation runs the self-hosted Recovery (not off, not ours)."""
    return level() in (NIGHTLY, MINUTE)


def keeps_history():
    """True at level "minute": the installation records every change."""
    return level() == MINUTE


def require_recovery():
    """FastAPI dependency of /api/recovery: 404 in a self-hosted installation whose
    Recovery is off -- the surface does not exist there."""
    if level() == OFF:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Not available in this installation")


def is_installation_admin(current):
    """Who may see the sizes of the SERVER's disk: the owner of the one company, or the
    owner of the operator's panel when there are many (mirrors installation.require_admin)."""
    from . import tenant_manager as tm
    return edablo_mode.is_single() or tm.is_management_tenant((current or {}).get("tenant_id"))


def human_bytes(n):
    try:
        n = float(n)
    except (TypeError, ValueError):
        return "an unknown amount"
    if n < 0:
        return "an unknown amount"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return ("%.0f %s" if unit in ("B", "KB", "MB") else "%.1f %s") % (n, unit)
        n /= 1024.0


_SIZES = re.compile(r" \([^()]*\d [KMGT]?B\b[^()]*\)|: it needs about .*? is free(?=\.)")


def without_sizes(text):
    """A sentence for the owner of one company among many: the same, without the numbers of
    the server's disk and memory (T2734)."""
    return _SIZES.sub("", text) if isinstance(text, str) else text


def points_for_company(out):
    """The answer of /api/recovery/points for that owner: what can be opened and why not."""
    out["list"] = [{**{k: v for k, v in p.items() if k != "bytes"},
                    **({"refused": without_sizes(p["refused"])} if "refused" in p else {})} for p in out["list"]]
    win = {k: v for k, v in out["pitr"].items() if k not in ("restore_bytes", "need_bytes", "free_bytes")}
    if win.get("reason"):
        win["reason"] = without_sizes(win["reason"])
    out["pitr"] = win
    if out.get("installation"):
        out["installation"]["warnings"] = [without_sizes(x) for x in out["installation"]["warnings"]]
    return out


def _read():
    """(worker row or None, points). Both empty when the worker has never run here:
    its tables are made by the worker, so their absence is an answer, not an error."""
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            cur.execute("SELECT to_regclass('panel.recovery_worker'), "
                        "to_regclass('panel.recovery_points')")
            if None in cur.fetchone():
                return None, []
            cur.execute(
                "SELECT EXTRACT(epoch FROM now() - beat_at), free_bytes, used_bytes, db_bytes, "
                "mem_avail_bytes, mem_limit_bytes, last_backup_at, backup_error, keep_nights, "
                "backup_at FROM panel.recovery_worker WHERE id = 1")
            w = cur.fetchone()
            h = None
            if w:
                # The columns of level "minute" come with the worker of that version.
                cur.execute("SELECT count(*) FROM information_schema.columns WHERE table_schema = 'panel' "
                            "AND table_name = 'recovery_worker' AND column_name = 'history_from'")
                if cur.fetchone()[0]:
                    cur.execute(
                        "SELECT EXTRACT(epoch FROM history_from), EXTRACT(epoch FROM history_to), "
                        "history_bytes, history_error, keep_days, cluster_bytes, "
                        "EXTRACT(epoch FROM now() - history_to), level "
                        "FROM panel.recovery_worker WHERE id = 1")
                    h = cur.fetchone()
            cur.execute("SELECT id, EXTRACT(epoch FROM made_at), bytes, db_bytes "
                        "FROM panel.recovery_points ORDER BY id DESC")
            pts = [{"id": r[0], "ts": float(r[1] or 0), "bytes": int(r[2] or 0),
                    "db_bytes": int(r[3] or 0)} for r in cur.fetchall()]
    except PgError as e:
        return swallowed("recovery_selfhosted.read", (None, []), error=type(e).__name__)
    finally:
        conn.close()
    if not w:
        return None, pts
    return {"age": float(w[0] if w[0] is not None else 1e9),
            "free": int(w[1] or 0), "used": int(w[2] or 0), "db": int(w[3] or 0),
            "mem_avail": int(w[4] or 0), "mem_limit": int(w[5] or 0),
            "last_backup_at": w[6], "backup_error": w[7] or "",
            "keep": int(w[8] or 0), "at": w[9] or "",
            "h_from": float(h[0]) if h and h[0] is not None else None,
            "h_to": float(h[1]) if h and h[1] is not None else None,
            "h_bytes": int(h[2] or 0) if h else 0, "h_error": (h[3] or "") if h else "",
            "keep_days": int(h[4] or 0) if h else 0, "cluster": int(h[5] or 0) if h else 0,
            "h_to_age": float(h[6]) if h and h[6] is not None else None,
            "level": (h[7] or "") if h else ""}, pts


def need_bytes(db_bytes):
    """What opening one night takes for a while: the throwaway copy in the worker and
    the sandbox in the live database, each at most the size of the database, plus a
    margin that is never eaten."""
    return 2 * int(db_bytes or 0) + _OPEN_MARGIN


def _refusal(w, point):
    """Why this night cannot be opened NOW, as a sentence; '' when it can."""
    if w is None or w["age"] > _WORKER_DEAD_SEC:
        return _NOT_RUNNING
    need = need_bytes(max(point["db_bytes"], w["db"]))
    if w["free"] < need:
        return ("Not enough free disk on the server to open this backup: it needs about {} "
                "for a while and {} is free. Free some space and try again.".format(
                    human_bytes(need), human_bytes(w["free"])))
    if w["mem_avail"] and w["mem_avail"] < _OPEN_MIN_MEMORY:
        return ("Not enough free memory on the server to open a backup now ({} available, "
                "{} needed). Try again when the server is less busy.".format(
                    human_bytes(w["mem_avail"]), human_bytes(_OPEN_MIN_MEMORY)))
    return ""


def _label(point_id):
    try:
        return datetime.strptime(point_id, "%Y%m%d_%H%M").strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return point_id or ""


def _moment(point_id):
    try:
        return datetime.strptime(point_id, "%Y%m%d_%H%M").astimezone()
    except (TypeError, ValueError):
        return None


def list_points(born=None):
    """The nights the worker holds, newest first, in the shape recovery_manager.list_points
    gives. `refused` says why one cannot be opened now (disk, memory, worker down)."""
    w, pts = _read()
    out = []
    for p in pts:
        m = _moment(p["id"])
        out.append({"id": p["id"], "label": _label(p["id"]), "ts": p["ts"], "bytes": p["bytes"],
                    "before_tenant": bool(born and m and m < born),
                    "refused": _refusal(w, p)})
    return out


def check_can_open(point_id):
    """Raises ValueError with a plain sentence when the night cannot be opened now."""
    w, pts = _read()
    point = next((p for p in pts if p["id"] == point_id), None)
    if w is None or w["age"] > _WORKER_DEAD_SEC:
        raise ValueError(_NOT_RUNNING)
    if point is None:
        raise ValueError("That backup is no longer on the server. Pick another night.")
    why = _refusal(w, point)
    if why:
        raise ValueError(why)


def _iso(epoch):
    return datetime.fromtimestamp(epoch, tz=timezone.utc).astimezone().isoformat()


def _history_stalled(w):
    """True when the record of changes does not reach "now"."""
    return bool(w["h_error"]) or w["h_to_age"] is None or w["h_to_age"] > _HISTORY_FRESH_SEC


def _stalled_sentence(w):
    upto = (" Minutes up to {} can still be opened.".format(
        datetime.fromtimestamp(w["h_to"], tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC"))
        if w["h_to"] and w["h_from"] and w["h_to"] > w["h_from"] else "")
    why = w["h_error"] or "the recovery service does not say why (sudo docker compose logs recovery)"
    return ("The record of changes stands still: {}.{} The live database is not affected, "
            "and the nightly backups go on.".format(why.rstrip("."), upto))


def window():
    """The any-second window of level "minute", in the shape recovery_pitr.pitr_window
    gives. Not available -> `pending` with the honest reason in `reason`."""
    if not keeps_history():
        return {"available": False}
    w, _pts = _read()
    if w is None or w["age"] > _WORKER_DEAD_SEC:
        return {"available": False, "pending": True, "reason": _NOT_RUNNING}
    if w["level"] != MINUTE:
        return {"available": False, "pending": True,
                "reason": "The recovery service still runs at the level of the nightly backups. "
                          "Run in the installation folder: sudo docker compose up -d"}
    if not w["h_from"]:
        return {"available": False, "pending": True,
                "reason": ("The first base copy is not made yet"
                           + (": " + w["h_error"].rstrip(".") if w["h_error"] else "")
                           + ". Any minute can be opened from when it is done; press Refresh to look again.")}
    stalled = _history_stalled(w)
    latest = w["h_to"] if stalled else None
    if stalled and (not latest or latest <= w["h_from"]):
        return {"available": False, "pending": True, "reason": _stalled_sentence(w)}
    need = need_bytes(w["cluster"] or w["db"])
    out = {"available": True, "earliest": _iso(w["h_from"]),
           "latest": _iso(latest) if latest else datetime.now().astimezone().isoformat(),
           "stalled": stalled, "self_hosted": True,
           "restore_bytes": w["cluster"] or w["db"], "need_bytes": need, "free_bytes": w["free"],
           "enough_disk": w["free"] >= need}
    if stalled:
        out["reason"] = _stalled_sentence(w)
    return out


def check_can_open_minute(tgt):
    """Raises ValueError with a plain sentence when the second `tgt` (aware datetime)
    cannot be opened now. The window itself (earliest, future) is checked by the caller."""
    w, _pts = _read()
    if w is None or w["age"] > _WORKER_DEAD_SEC:
        raise ValueError(_NOT_RUNNING)
    if _history_stalled(w) and (not w["h_to"] or tgt.timestamp() > w["h_to"]):
        raise ValueError(_stalled_sentence(w))
    if w["mem_avail"] and w["mem_avail"] < _OPEN_MIN_MEMORY:
        raise ValueError("Not enough free memory on the server to open a backup now ({} available, "
                         "{} needed). Try again when the server is less busy.".format(
                             human_bytes(w["mem_avail"]), human_bytes(_OPEN_MIN_MEMORY)))


def plan(tgt):
    """What opening the second `tgt` will do, for the picker."""
    win = window()
    if not win.get("available"):
        return {"available": False}
    covered = datetime.fromisoformat(win["earliest"]) <= tgt <= datetime.fromisoformat(win["latest"])
    return {"available": True, "covered": covered, "offsite": False, "estimate_sec": 0}


def status(admin=False):
    """What the Recovery screen says about the installation. Sizes of the server's disk
    go to the installation's admin only; everybody else gets the level and the warnings
    that concern them."""
    w, pts = _read()
    running = bool(w and w["age"] <= _WORKER_DEAD_SEC)
    warnings = []
    if not running:
        warnings.append(_NOT_RUNNING)
    else:
        if w["backup_error"]:
            warnings.append("The last nightly backup was not made: " + w["backup_error"])
        if not pts:
            warnings.append("There is no backup yet. The first one is made right after "
                            "Recovery is switched on; it can take a few minutes.")
        else:
            why = _refusal(w, pts[0])
            if why:
                warnings.append(why)
        if keeps_history() and w["level"] == MINUTE and w["h_from"] and _history_stalled(w):
            warnings.append(_stalled_sentence(w))
    out = {"level": level(), "running": running, "warnings": warnings,
           "points": len(pts)}
    if keeps_history() and running and w["h_from"]:
        out["history_from"] = _iso(w["h_from"])
        out["history_to"] = _iso(w["h_to"]) if _history_stalled(w) and w["h_to"] else None
        out["keep_days"] = w["keep_days"]
    if admin and w:
        last = w["last_backup_at"]
        out.update({
            "backups_bytes": w["used"], "free_bytes": w["free"], "database_bytes": w["db"],
            "open_needs_bytes": need_bytes(w["db"]),
            "memory_available_bytes": w["mem_avail"], "memory_limit_bytes": w["mem_limit"],
            "keep_nights": w["keep"], "backup_at": w["at"],
            "history_bytes": w["h_bytes"],
            "open_minute_needs_bytes": need_bytes(w["cluster"] or w["db"]),
            "last_backup_at": last.astimezone(timezone.utc).isoformat() if last else None,
        })
    return out
