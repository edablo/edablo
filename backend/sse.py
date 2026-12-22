# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/sse.py
# SSE connection manager — broadcasts Baserow table change events to all
# connected clients on the same page.
#
# Each browser tab opens GET /api/sse/{pageId}. The tables it may subscribe to
# are filtered to the caller's tenant in router_webhook.py (T139-S0).
# Event sources: baserow_ws.py (Baserow WebSocket listener — the live driver)
# and router_stat.py, both via sse_manager.broadcast().

import asyncio
import json
import time
from typing import AsyncGenerator
from collections import defaultdict

# (tenant_id, page_id) -> set of asyncio.Queue objects (one per connected client)
_subscribers: dict[tuple, set] = defaultdict(set)

# table_id -> set of (tenant_id, page_id) keys with a subscriber for this table
# Populated lazily when clients connect (passed from frontend via query param)
_table_pages: dict[str, set] = defaultdict(set)

# queue -> the table ids THAT client subscribed to (already filtered by the route
# to the caller's tenant and to what their role may see).
#
# T2147 (audit 2026-11-04, S-17). Two things were wrong with fan-out by page:
#   * the key was the bare page id. "home" exists in every tenant, so a change
#     in tenant A's table woke every "home" stream of tenant B as well, with the
#     table id -- and since T1984 the changed/deleted row ids -- in the frame;
#   * an event went to EVERY queue of the page, whatever that client had asked
#     for. A role subscribed to table 10 received table 20's events because a
#     colleague on the same page was subscribed to 20; the per-table filter the
#     route applies to one client's list did nothing for the next client's.
# So the key carries the tenant, and delivery is per queue: a client gets the
# events of the tables in ITS list and no others.
_queue_tables: dict = {}

# T1963: the loop that owns the page queues, recorded at register() (always
# called from the async endpoint). A worker thread -- the AI fill job -- may not
# touch an asyncio.Queue directly; push_table_event() hands over through it.
_loop = None


def subscriber_counts() -> dict:
    """Live subscriber tally for the dev stats widget (T989): open page streams,
    distinct pages with at least one listener, and global (app-event) streams.
    Read-only over the live sets — same GIL-atomic access the broadcasters use,
    no locking added."""
    pages = {k: len(v) for k, v in _subscribers.items() if v}
    return {
        "page_streams": sum(pages.values()),
        "pages": len(pages),
        "global_streams": len(_global_subscribers),
    }


def _key(page_id, tenant_id=None) -> tuple:
    return (str(tenant_id or ""), str(page_id))


def register(page_id: str, table_ids: list[str], tenant_id=None, q=None) -> asyncio.Queue:
    """Register a new SSE client. Returns a queue to push events into.

    `table_ids` is the list THIS client receives events for -- the route has
    already cut it to the caller's tenant and role. `q` lets a test hand in its
    own queue; the route never passes it."""
    global _loop
    if q is None:
        q = asyncio.Queue(maxsize=32)
    try:
        _loop = asyncio.get_running_loop()
    except RuntimeError:   # silent-ok: called outside a loop (tests) -- push_table_event then no-ops
        pass
    key = _key(page_id, tenant_id)
    _subscribers[key].add(q)
    _queue_tables[q] = frozenset(str(t) for t in table_ids)
    for tid in table_ids:
        _table_pages[str(tid)].add(key)
    return q


def unregister(page_id: str, table_ids: list[str], q: asyncio.Queue, tenant_id=None) -> None:
    """Remove client on disconnect."""
    key = _key(page_id, tenant_id)
    subs = _subscribers.get(key)
    if subs is not None:
        subs.discard(q)
    _queue_tables.pop(q, None)
    gone = not _subscribers.get(key)
    if gone:
        _subscribers.pop(key, None)   # T2410: empty keys piled up in multi
    for tid in table_ids:
        pages = _table_pages.get(str(tid))
        if pages is None:
            continue
        # Only remove page mapping if no more subscribers on that page
        if gone:
            pages.discard(key)
        if not pages:
            _table_pages.pop(str(tid), None)


def _queues_for(table_id) -> list:
    """Every queue subscribed to THIS table -- not every queue of a page that
    has some subscriber for it (T2147)."""
    tid = str(table_id)
    out = []
    for key in list(_table_pages.get(tid, set())):
        for q in list(_subscribers.get(key, set())):
            if tid in _queue_tables.get(q, ()):
                out.append(q)
    return out


# T1984: above this many row ids an event goes out table-only (= full reload on
# the client). Keeps one frame small and bounds the client's row_ids fetch.
ROW_EVENT_MAX_IDS = 500

# T2270: a per-table WRITE GENERATION, bumped by every broadcast(). Caches keyed
# on it (the tab-count cache in router_aggregate) go stale the moment the table
# changes -- and ONLY that table -- instead of waiting out their TTL. In-process
# and lost on restart, which is harmless: a restart empties those caches too.
_table_gen = {}


def table_generation(table_id) -> int:
    """T2270: how many broadcasts this table has had since the process started."""
    return _table_gen.get(str(table_id), 0)


async def broadcast(table_id: str, changed=None, deleted=None) -> int:
    """Push a refresh event to all clients on pages using table_id.
    Returns number of clients notified.

    T1984: `changed` / `deleted` are the row ids of a row-level change. With
    them the client re-reads only those rows (row_ids=) instead of the whole
    table -- the Airtable model; an n8n backfill becomes many tiny reads. An
    event WITHOUT them (schema change, internal write, too many ids) keeps the
    old table-only shape, which every client answers with a full reload. Every
    consumer that reads only `.table` is unaffected."""
    _table_gen[str(table_id)] = _table_gen.get(str(table_id), 0) + 1   # T2270: before any early exit
    event = {"table": table_id, "ts": int(time.time() * 1000)}
    if changed is not None or deleted is not None:
        ch = [int(i) for i in (changed or [])]
        de = [int(i) for i in (deleted or [])]
        if len(ch) + len(de) <= ROW_EVENT_MAX_IDS:
            event["changed"] = ch
            event["deleted"] = de
    count = 0
    for q in _queues_for(table_id):
        try:
            q.put_nowait(event)
            count += 1
        except asyncio.QueueFull:
            pass  # slow client — skip, they'll catch up on next change
    return count


def _offer_table_event(table_id: str, event: dict) -> None:
    for q in _queues_for(table_id):
        try:
            q.put_nowait(event)
        except asyncio.QueueFull:
            pass  # slow client -- the fill-jobs snapshot catches it up


def push_table_event(table_id, event_type: str, data: dict) -> bool:
    """T1963: push a NAMED event (not a refresh) to every page subscribed to
    table_id. Safe from a worker thread; never raises into the caller. Returns
    False when no stream loop is known yet (nobody connected)."""
    loop = _loop
    if loop is None:
        return False
    event = {"type": event_type, "table": str(table_id), **(data or {}),
             "ts": int(time.time() * 1000)}
    try:
        loop.call_soon_threadsafe(_offer_table_event, str(table_id), event)
        return True
    except RuntimeError:   # loop closed (shutdown)
        return False


async def event_stream(
    page_id: str,
    table_ids: list[str],
    q: asyncio.Queue,
    cut=None,
) -> AsyncGenerator[str, None]:
    """Async generator that yields SSE-formatted strings.

    `cut` (T2391): async event -> event | None, the subscriber's row rule
    (sse_row_scope.RowCut). It runs here, per stream, so a slow check holds up
    one browser and not the fan-out."""
    # Send an initial connected event so client knows SSE is live
    # T2410: json.dumps -- a quote or a line break in the id used to break the JSON
    # or start a second SSE frame.
    yield "event: connected\ndata: " + json.dumps({"pageId": page_id}) + "\n\n"

    heartbeat_interval = 25  # seconds — keeps connection alive through proxies
    beat = time.monotonic()
    while True:
        try:
            event = await asyncio.wait_for(q.get(), timeout=heartbeat_interval)
            if cut is not None:
                event = await cut(event)
                if event is None:          # nothing this subscriber may hear about
                    if time.monotonic() - beat > heartbeat_interval:
                        beat = time.monotonic()
                        yield ": ping\n\n"
                    continue
            beat = time.monotonic()
            # T1963: a named event (aifill) keeps its own SSE event name, so the
            # client's 'refresh' listener never mistakes it for a data change.
            yield f"event: {event.get('type') or 'refresh'}\ndata: {json.dumps(event)}\n\n"
        except asyncio.TimeoutError:
            # Heartbeat ping — browser ignores comment lines
            beat = time.monotonic()
            yield ": ping\n\n"


# ── Global broadcast (app-level events, not per-page) ──────────────────────
# Used for: app_update (a new build is served), maintenance, etc.
# queue -> tenant id of the stream. broadcast_global() ignores the tenant and reaches
# everyone; push_tenant_event() (T2149) reaches one tenant's streams only.
_global_subscribers: dict = {}

def register_global(tenant_id=None) -> asyncio.Queue:
    """Register a client for global app events."""
    global _loop
    q: asyncio.Queue = asyncio.Queue(maxsize=8)
    try:
        _loop = asyncio.get_running_loop()
    except RuntimeError:   # silent-ok: called outside a loop (tests) -- push_tenant_event then no-ops
        pass
    _global_subscribers[q] = tenant_id
    return q


def unregister_global(q: asyncio.Queue) -> None:
    _global_subscribers.pop(q, None)


def _offer_tenant_event(tenant_id, event: dict) -> None:
    for q, tid in list(_global_subscribers.items()):
        if tid != tenant_id:
            continue
        try:
            q.put_nowait(event)
        except asyncio.QueueFull:
            pass  # slow client -- the listener's fallback poll catches it up


def push_tenant_event(tenant_id, event_type: str, data: dict = None) -> bool:
    """T2149: a NAMED event on the global streams of ONE tenant. Every stream of
    that tenant gets it, whatever the user's role, so carry no content here: it says
    "go and ask", and the guarded route decides what the asker may read. Reaches this
    process only -- LIVE and DEV are separate processes, so the listener keeps a slow
    poll. Safe from a worker thread; never raises. False when no stream loop is known."""
    loop = _loop
    if loop is None or not tenant_id:
        return False
    event = {"type": event_type, **(data or {}), "ts": int(time.time() * 1000)}
    try:
        loop.call_soon_threadsafe(_offer_tenant_event, tenant_id, event)
        return True
    except RuntimeError:   # loop closed (shutdown)
        return False


async def broadcast_global(event_type: str, data: dict = None) -> int:
    """Push an app-level event to all connected clients."""
    payload = {"type": event_type, **(data or {}), "ts": int(time.time() * 1000)}
    count = 0
    for q in list(_global_subscribers):
        try:
            q.put_nowait(payload)
            count += 1
        except asyncio.QueueFull:
            pass
    return count


async def global_event_stream(q: asyncio.Queue) -> AsyncGenerator[str, None]:
    """SSE stream for global app events."""
    import json as _json
    yield "event: connected\ndata: {}\n\n"
    heartbeat_interval = 25
    while True:
        try:
            event = await asyncio.wait_for(q.get(), timeout=heartbeat_interval)
            yield f"event: {event.get('type', 'message')}\ndata: {_json.dumps(event)}\n\n"
        except asyncio.TimeoutError:
            yield ": ping\n\n"
