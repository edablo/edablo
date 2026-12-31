# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2696 -- which routes take turns (limits.Turns), and how many at once.

The routes behind these are plain `def` functions: they share one thread pool (40)
with sign-in and every other request. A request that has to wait for slow work waits
HERE, before it takes a thread. Use: `dependencies=[turn(HEAVY_READ)]` on the route.
The numbers are per process and far above what one person at a screen starts."""
import os

from fastapi import Depends, HTTPException, Query

from .deps import get_current_user
from .limits import OpenJobs, RateLimiter, Turns, caller_key


def _tenant(current):
    return (current or {}).get("tenant_id")


# the whole candidate set of a link picker: a long wait rather than a refusal
PICKER_INDEX = Turns("picker indexes", per_key=4, total=8, wait_s=120)
# totals over a whole table (footer, tabs, pivot, tiles): each holds a database connection
HEAVY_READ = Turns("heavy reads", per_key=6, total=12)
# whole-table loads, the same three as router_baserow's slots
FULL_LOAD = Turns("full table loads", per_key=2, total=3, wait_s=20)
# T2718: one CSV / XLSX export at a time per person, the next one of theirs waits (router_export
# holds three places for the whole server)
EXPORT = Turns("table exports", per_key=1, total=3, wait_s=60)
# T2718: global search reads every table in turn on one database connection
SEARCH = Turns("searches", per_key=2, total=8, wait_s=30)
# bulk row requests, per company
BULK_WRITE = Turns("bulk writes", per_key=3, total=9, wait_s=120)
# one model call of an AI button or field helper
AI_CALL = Turns("ai calls", per_key=3, total=10)
# drawing a picture or a preview that is not cached yet, per company
RENDER = Turns("renders", per_key=2, total=int(os.environ.get("THUMB_RENDER_CONCURRENCY", "2")), wait_s=120)
PREVIEW = Turns("office previews", per_key=1, total=2, wait_s=120)

# T2704: a picture fetched from another website (/api/image-proxy), per company
REMOTE_PICTURE = Turns("remote pictures", per_key=6, total=10, wait_s=120)
# T2704: a sheet of QR codes or barcodes, per company; pure Python
CODE_SHEET = Turns("code sheets", per_key=2, total=3, wait_s=120)

# bulk requests sent to the background (mode=async) that are queued or running
BULK_JOBS = OpenJobs(per_person=20, per_company=40)


_AVATAR = RateLimiter("avatar upload", 30, 600)   # far above setting up a whole team by hand


_AVATAR_DAY = RateLimiter("avatar uploads of a day", 300, 86400)


def avatar_turn(current):
    # one after the other: what the short limit refuses is not counted for the day
    if not current:
        return
    if _AVATAR.take(caller_key(current)) < 0:
        raise HTTPException(429, "Too many pictures in a short time. Try again in a few minutes.",
                            headers={"Retry-After": "600"})
    if _AVATAR_DAY.take(caller_key(current)) < 0:
        raise HTTPException(429, "Very many pictures were added today. Try again tomorrow.",
                            headers={"Retry-After": "3600"})


def turn(gate, key=caller_key):
    async def _turn(current=Depends(get_current_user)):
        async with gate.hold(key(current)):
            yield
    return Depends(_turn, scope="function")   # freed when the handler returns, not after a slow download


def company_turn(gate):
    return turn(gate, _tenant)


async def _full_load_turn(limit: int = Query(200), row_id: int = Query(None), row_ids: str = Query(""),
                          current=Depends(get_current_user)):
    from .router_baserow import is_full_load
    if not is_full_load(limit, row_id, row_ids):
        yield
        return
    async with FULL_LOAD.hold(caller_key(current)):
        yield


full_load_turn = Depends(_full_load_turn, scope="function")


async def _picker_index_turn(index: str = Query(None), current=Depends(get_current_user)):
    if (index or "").lower() not in ("1", "true", "yes"):
        yield
        return
    async with PICKER_INDEX.hold(caller_key(current)):
        yield


picker_index_turn = Depends(_picker_index_turn, scope="function")


async def _thumbnail_turn(name: str = Query(...), mime_type: str = Query(""), current=Depends(get_current_user)):
    """A turn only for a picture that still has to be drawn; a cached one goes straight through."""
    from . import router_thumbnail as t
    kind = t._thumb_kind(mime_type, name) if t._VALID_NAME.match(name) else None
    if kind in (None, "step") or os.path.exists(t.thumbnail_cache_path(name, t._THUMB_SPEC[kind][0])):
        yield
        return
    async with RENDER.hold(_tenant(current)):
        yield


async def _preview_turn(name: str = Query(...), current=Depends(get_current_user)):
    """The same for the PDF preview of an Office file, taken before the file is read."""
    from . import router_thumbnail as t
    if not t._VALID_NAME.match(name) or os.path.exists(t._office_pdf_path(name)):
        yield
        return
    async with PREVIEW.hold(_tenant(current)):
        yield


thumbnail_turn = Depends(_thumbnail_turn, scope="function")
preview_turn = Depends(_preview_turn, scope="function")
