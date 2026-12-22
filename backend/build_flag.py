# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/build_flag.py — single source of truth for "is a build in progress?"
#
# Whoever rebuilds the frontend in place may touch /tmp/panel_<env>_building for the
# duration of the build; while it exists the building page keeps polling. The flag must
# fail OPEN: a build that is killed never clears it, so a STALE flag counts as absent.
#
# STALE_SEC is deliberately generous (much longer than a real build, which runs ~1-2 min,
# or ~5 with a cold npm cache) -- the flag is refreshed only once, at build start, so a
# too-tight bound would drop the splash mid-build. The failure mode of expiring too early
# is mild (users see the previous, working build instead of a spinner); the failure mode
# of never expiring is a dead panel. When in doubt, expire.

import os
import time

STALE_SEC = 15 * 60


def flag_path() -> str:
    env = os.environ.get("PANEL_ENV", "live")
    return f"/tmp/panel_{env}_building"


def is_building() -> bool:
    """True only while a build is plausibly still running.

    A flag older than STALE_SEC is considered orphaned (the deploy died without
    clearing it) and reported as NOT building, so the panel serves the existing
    dist rather than hanging on the splash forever.
    """
    path = flag_path()
    try:
        age = time.time() - os.path.getmtime(path)
    except OSError:
        return False  # missing (or unreadable) -> not building
    return age < STALE_SEC
