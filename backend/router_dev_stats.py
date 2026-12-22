# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_dev_stats.py — GET /panel/dev-stats (T989)
# One JSON snapshot of the in-RAM telemetry (dev_stats.py) + the pool counters
# (pg.pg_pool_stats), for the Topbar Activity pill. Gate:
# DEV build only + can_develop — whose beta branch (T84) also admits the beta
# dev-tools session on a client tenant, which is exactly where the maintainer watches it.
#
# Contract (T989): this endpoint reads MEMORY ONLY — no DB, no subprocess, no
# HTTP hops — so the widget's 2s poll can never load the server it observes.
# One exception (T1010): the last pre-warm's record, a local file of ~100 bytes
# (prewarm_status.py), read the way dev_stats reads /proc.

import os
from fastapi import APIRouter, Depends, HTTPException

from .deps import get_current_user
from .permissions import can_develop
from . import dev_stats, pg_headroom, prewarm_status
from .pg import pg_pool_stats
from .router_thumbnail import _CACHE as _THUMB_CACHE

router = APIRouter()


@router.get("/panel/dev-stats")
def get_dev_stats(current = Depends(get_current_user)):
    if os.environ.get("PANEL_ENV") != "dev":
        raise HTTPException(status_code=403)
    if not can_develop(current):
        raise HTTPException(status_code=403)
    try:
        pool = pg_pool_stats()
    except Exception:
        pool = None
    snap = dev_stats.snapshot(pool=pool)
    snap["pg"] = pg_headroom.state()   # T1008
    snap["prewarm"] = prewarm_status.read(_THUMB_CACHE)   # T1010
    return snap
