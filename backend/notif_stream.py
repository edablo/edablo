# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/notif_stream.py
# T49 S3 -- the per-user SSE hub for in-app notifications.
#
# Why not reuse sse.py: that manager broadcasts a bare table_id to every client
# on a page (baserow_ws.py drops the frame body), so it can address a PAGE but
# never a PERSON. A notification is addressed to exactly one recipient, so it
# needs its own channel keyed by (tenant_id, login) -- and the server, not the
# client, decides which channel a connection is attached to (the login comes
# from the session, never from a query param). A user can NEVER subscribe to
# someone else's stream.
#
# Threading: notify() runs in FastAPI's sync threadpool, while the queues are
# asyncio queues owned by the event loop serving the stream. Each subscriber
# therefore records the loop it was created on, and push() hands the item over
# with loop.call_soon_threadsafe -- the only safe way to touch an asyncio.Queue
# from a worker thread. Fail-open by contract: a dead/full stream never raises
# into the caller's write path.
#
# The stream is a NUDGE, not a payload channel: the client refetches
# GET /api/notifications on every event, so a dropped frame can only ever delay
# a badge, never corrupt state (and the tenant/recipient filter on that GET
# stays the single isolation boundary).

import asyncio
import json
import time
from collections import defaultdict

# (tenant_id, login) -> set of (queue, loop) pairs -- one per open browser tab
_subs: dict = defaultdict(set)

HEARTBEAT = 25          # seconds; keeps the connection alive through Caddy
_QUEUE_MAX = 16


def _key(tenant_id, login):
    return ((tenant_id or "").strip().lower(), (login or "").strip().lower())


def register(tenant_id, login):
    """Attach a client to its OWN channel. Returns the queue to stream from.
    Called from the async endpoint, so the running loop is the stream's loop."""
    q: asyncio.Queue = asyncio.Queue(maxsize=_QUEUE_MAX)
    loop = asyncio.get_running_loop()
    _subs[_key(tenant_id, login)].add((q, loop))
    return q


def unregister(tenant_id, login, q):
    k = _key(tenant_id, login)
    subs = _subs.get(k)
    if not subs:
        return
    for item in list(subs):
        if item[0] is q:
            subs.discard(item)
    if not subs:
        _subs.pop(k, None)


def push(tenant_id, login, payload=None):
    """Nudge every open tab of ONE user. Safe to call from a sync worker thread
    (notify()). Returns the number of tabs reached; never raises."""
    k = _key(tenant_id, login)
    subs = _subs.get(k)
    if not subs:
        return 0
    event = {"ts": int(time.time() * 1000), **(payload or {})}
    n = 0
    for q, loop in list(subs):
        try:
            # put_nowait must run ON the loop that owns the queue.
            loop.call_soon_threadsafe(_offer, q, event)
            n += 1
        except Exception:
            # loop already closed (tab gone, shutdown) -> drop the subscriber
            subs.discard((q, loop))
    return n


def _offer(q, event):
    try:
        q.put_nowait(event)
    except asyncio.QueueFull:
        pass          # slow tab -- it will catch up on its next GET anyway


async def event_stream(q):
    """SSE frames for one subscriber. `notification` = "something changed, refetch"."""
    yield "event: connected\ndata: {}\n\n"
    while True:
        try:
            event = await asyncio.wait_for(q.get(), timeout=HEARTBEAT)
            yield f"event: notification\ndata: {json.dumps(event)}\n\n"
        except asyncio.TimeoutError:
            yield ": ping\n\n"
