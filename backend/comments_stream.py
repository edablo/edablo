# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/comments_stream.py
# T36 S3 -- per-RECORD SSE hub for the comment thread.
#
# Why a NEW channel and not the page SSE: an open record drawer is not a "page"
# with a pageId -- /api/sse/{page_id} broadcasts a bare table_id to page
# subscribers, and its client-side guard is per-page. A comment thread lives on
# exactly one (tenant, table_id, row_id), so it gets its own channel keyed that
# way -- mirroring notif_stream (per-user hub, T49 S3) mechanics one-to-one:
# asyncio queues owned by the stream's loop, thread-safe push via
# call_soon_threadsafe, nudge-not-payload frames (the client refetches
# GET /api/comments, which re-applies the tenant guard).
#
# Fail-open by contract: a dead/full stream never raises into the caller's
# write path.

import asyncio
import json
import time
from collections import defaultdict

# (tenant_id, table_id, row_id) -> set of (queue, loop) pairs -- one per open thread view
_subs: dict = defaultdict(set)

HEARTBEAT = 25          # seconds; keeps the connection alive through Caddy
_QUEUE_MAX = 16


def _key(tenant_id, table_id, row_id):
    return ((tenant_id or "").strip().lower(), int(table_id), int(row_id))


def register(tenant_id, table_id, row_id):
    """Attach a client to one record's comment channel. Returns the queue to
    stream from. Called from the async endpoint, so the running loop is the
    stream's loop."""
    q: asyncio.Queue = asyncio.Queue(maxsize=_QUEUE_MAX)
    loop = asyncio.get_running_loop()
    _subs[_key(tenant_id, table_id, row_id)].add((q, loop))
    return q


def unregister(tenant_id, table_id, row_id, q):
    k = _key(tenant_id, table_id, row_id)
    subs = _subs.get(k)
    if not subs:
        return
    for item in list(subs):
        if item[0] is q:
            subs.discard(item)
    if not subs:
        _subs.pop(k, None)


def push(tenant_id, table_id, row_id, payload=None):
    """Nudge every open view of ONE record's thread. Safe to call from a sync
    worker thread (router_comments write handlers). Returns the number of
    subscribers reached; never raises."""
    try:
        k = _key(tenant_id, table_id, row_id)
    except Exception:
        return 0
    subs = _subs.get(k)
    if not subs:
        return 0
    event = {"ts": int(time.time() * 1000), **(payload or {})}
    n = 0
    for q, loop in list(subs):
        try:
            loop.call_soon_threadsafe(_offer, q, event)
            n += 1
        except Exception:
            subs.discard((q, loop))
    return n


def _offer(q, event):
    try:
        q.put_nowait(event)
    except asyncio.QueueFull:
        pass          # slow tab -- it will catch up on its next GET anyway


async def event_stream(q):
    """SSE frames for one subscriber. `comment` = "the thread changed, refetch"."""
    yield "event: connected\ndata: {}\n\n"
    while True:
        try:
            event = await asyncio.wait_for(q.get(), timeout=HEARTBEAT)
            yield f"event: comment\ndata: {json.dumps(event)}\n\n"
        except asyncio.TimeoutError:
            yield ": ping\n\n"
