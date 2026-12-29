# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2680 -- the places for bases of a plan. The registry's list of bases is read, extended
and written back, so requests take turns. The caller passes its registry functions."""
import threading

from fastapi import HTTPException

_LOCK = threading.Lock()


def attach(tid, app_id, ids, limit, add) -> bool:
    """Attach a base if the plan still has a free place, counted and written in one turn.
    -> False when it has none. A base that is attached already stays (a repeated poll)."""
    with _LOCK:
        have = ids(tid)
        if app_id in have:
            return True
        if len(have) >= limit(tid):
            return False
        if not add(tid, app_id):
            raise HTTPException(502, "Failed to attach the base")
        return True


def in_turn(change, *args):
    """Run another change of the same list (detach) in its turn."""
    with _LOCK:
        return change(*args)
