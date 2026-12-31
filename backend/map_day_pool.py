# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2739 -- one day's Esri tiles, shared by all companies of this server.

Esri gives a key MONTH_FREE tiles a month without charge. POOL_PER_DAY keeps the longest month
under that number; COMPANY_PER_DAY keeps one company from taking the day of the others.

The count lives in one small file, not in the process: a restart does not start the day again,
and several processes with one key count together (they must run as the same system user: the
lock file is private to it). A process takes STEP tiles from the file at a time and spends them
from memory, so the file is written once per STEP tiles.
A file that cannot be used is reported once; the process then counts for itself."""
import os
import threading
import time
from datetime import date

from fastapi import HTTPException

from .atomic_json import read_json_or_empty, write_json_atomic
from .config_lock import config_write_lock
from .tenant_paths import DATA_ROOT, LIVE_DATA_ROOT

MONTH_FREE = 2_000_000
POOL_PER_DAY = 60_000          # x 31 = 1,860,000
COMPANY_PER_DAY = 5_000
STEP = 20
RETRY_FILE = 60                # seconds without the file after it failed

_lock = threading.Lock()
_state = {"day": "", "held": {}, "said": set(), "own": None, "file_after": 0.0}


def path():
    return os.path.join(LIVE_DATA_ROOT or DATA_ROOT, ".map_tiles_day.json")


def _say(key, text):
    """One line a day in the journal per `key`."""
    if key not in _state["said"]:
        _state["said"].add(key)
        print("[map_tiles] " + text, flush=True)


def _today():
    day = date.today().isoformat()
    if _state["day"] != day:
        _state.update(day=day, held={}, said=set(), own=None)
    return day


def _counts(raw, day):
    if not isinstance(raw, dict) or raw.get("day") != day or not isinstance(raw.get("companies"), dict):
        return {"day": day, "total": 0, "companies": {}}
    return raw


def _room(counts, company):
    """How many tiles this company may still take today; says which limit is reached."""
    left_all = POOL_PER_DAY - counts["total"]
    left_own = COMPANY_PER_DAY - counts["companies"].get(company, 0)
    if left_all <= 0:
        _say("all", "DAY LIMIT of all companies reached: %d satellite tiles on %s. Maps show the street map until midnight."
             % (counts["total"], counts["day"]))
    elif left_own <= 0:
        _say(company, "DAY LIMIT of one company reached: tenant=%s %d satellite tiles on %s. Its maps show the street map until midnight."
             % (company, counts["companies"][company], counts["day"]))
    return max(0, min(left_all, left_own))


def _file_failed(exc):
    _state["file_after"] = time.monotonic() + RETRY_FILE
    _say("file", "the shared tile count is not available (%s); this process counts for itself" % type(exc).__name__)


def _reserve(day, company):
    """Up to STEP tiles moved from the shared count to this process."""
    def give(counts):
        n = min(STEP, _room(counts, company))
        if n:
            counts["total"] += n
            counts["companies"][company] = counts["companies"].get(company, 0) + n
        return n

    if time.monotonic() >= _state["file_after"] and os.path.isdir(os.path.dirname(path())):
        try:
            with config_write_lock(path(), wait=1):
                counts = _counts(read_json_or_empty(path()), day)
                n = give(counts)
                if n:
                    write_json_atomic(path(), counts)
            _state["own"] = counts           # goes on from here should the file fail later
            return n
        except (OSError, HTTPException) as exc:
            _file_failed(exc)
    _state["own"] = _counts(_state["own"], day)
    return give(_state["own"])


def take(company):
    """Use one tile. False when the day is used up, for this company or for all."""
    company = str(company or "-")
    with _lock:
        day = _today()
        held = _state["held"]
        if not held.get(company):
            held[company] = _reserve(day, company)
        if not held[company]:
            return False
        held[company] -= 1
        return True


def is_open(company):
    """May this company still get a picture today? Takes nothing."""
    company = str(company or "-")
    with _lock:
        day = _today()
        if _state["held"].get(company):
            return True
        if time.monotonic() >= _state["file_after"] and os.path.isdir(os.path.dirname(path())):
            return _room(_counts(read_json_or_empty(path()), day), company) > 0
        return _room(_counts(_state["own"], day), company) > 0
