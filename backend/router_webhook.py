# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_webhook.py
# GET /api/sse/{pageId}  — SSE stream for a browser tab (per-page table events)
# GET /api/sse/global    — SSE stream for app-level events (new build, maintenance)
#
# Event SOURCES (this module only serves the streams, it does not produce events):
#   * baserow_ws.py  -> sse_manager.broadcast(table_id)  -- the Baserow WebSocket
#     listener; this is what actually drives live refresh today.
#   * router_stat.py -> sse.broadcast(tableId)           -- internal, after a write.
#   * sse.push_tenant_event(...)                         -- a named event for one tenant.
#
# T139-S1: the old inbound `POST /api/webhook/noco` (a NocoDB-era push hook, kept
# through the Baserow migration) was REMOVED, not secret-guarded. It was
# unauthenticated -- anyone reaching it could call broadcast(table_id) for any id
# and force a refetch on every subscriber (audit 2026-07-10, finding B2) -- and it
# was also dead: zero Baserow webhooks exist (database_tablewebhook is empty) and
# the endpoint took zero hits across the whole journal (LIVE + DEV). Guarding a
# dead endpoint with a shared secret would have bought an .env key in 3 trees plus
# a grace-mode rollout to protect code nothing calls; deleting it removes the
# attack surface outright. If an inbound push hook is ever needed again, add it
# authenticated from the start (hmac.compare_digest on a shared secret).

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from .deps import get_current_user
from .tenant_context import filter_table_ids_in_tenant
from .table_reach import reachable_tables, hidden_for   # T2147 (S-17)
from .permissions_common import refuse_unreadable        # T1422
from .sse_row_scope import RowCut                         # T2391
from .live_limit import open_stream   # T2697
from .live_recheck import while_allowed   # T2736
from . import baserow_ws, sse as sse_manager
from . import presence

router = APIRouter()


# T1985: DECLARED FIRST, and the order is the fix. Starlette matches routes in
# declaration order, and `/api/sse/{page_id}` used to sit above this one -- so
# `global` was taken as a page id and this handler never ran: no app-level event
# ever reached a tab. test_sse_global_route.py pins the order.
@router.get('/api/sse/global')
async def sse_global(request: Request, current=Depends(get_current_user)):
    """Global SSE stream — app-level events (deploy, maintenance)."""
    # T1974's presence signal rode the shadowed route; it moves here with the
    # stream, so the Users list keeps seeing every open tab.
    tenant_id = current.get("tenant_id")
    slot = await open_stream(current)   # T2443: bounded per account
    q = sse_manager.register_global(tenant_id)
    login = (current.get("session") or {}).get("login")

    async def stream():
        first = True
        try:
            async for chunk in while_allowed(sse_manager.global_event_stream(q), request, current):
                await asyncio.to_thread(presence.touch, tenant_id, login, first)
                first = False
                yield chunk
        finally:
            sse_manager.unregister_global(q)
            slot.release()

    return StreamingResponse(
        stream(),
        media_type='text/event-stream',
        headers={
            'Cache-Control': 'no-cache',
            'X-Accel-Buffering': 'no',
            'Connection': 'keep-alive',
        },
    )


def _visible_table_ids(current, table_ids):
    """`table_ids` (already this tenant's) cut to what the caller's role may
    see: the reachable set (None = unrestricted) minus the tables the
    table-level setting hides. Blocking (files, and the link hop reads the
    database) -- the route runs it in a thread."""
    try:
        reach = reachable_tables(current)
        hidden = hidden_for(current)
    except HTTPException:
        raise                      # a 503 "rules unreadable" is the answer
    except Exception:
        refuse_unreadable('router_webhook._visible_table_ids')
    out = []
    for t in table_ids:
        try:
            tid = int(t)
        except (TypeError, ValueError):
            continue
        if tid in hidden or (reach is not None and tid not in reach):
            continue
        out.append(t)
    return out


def _row_cut(current, table_ids):
    """Blocking. Row rules that will not read refuse the stream (503)."""
    try:
        return RowCut(current, table_ids)
    except HTTPException:
        raise
    except Exception:
        refuse_unreadable('router_webhook._row_cut')


@router.get('/api/sse/{page_id}')
async def sse_stream(
    request: Request,
    page_id: str,
    tables: str = Query(''),  # comma-separated tableIds used on this page
    current=Depends(get_current_user),
):
    """SSE endpoint — one persistent connection per browser tab."""
    if len(page_id) > 200:   # T2410: an id is a short name; the frame echoes it back
        raise HTTPException(status_code=400, detail="Invalid page id")
    requested = [t.strip() for t in tables.split(',') if t.strip()]
    # T139-S0: only subscribe to tables this tenant actually owns. Unfiltered,
    # a user could pass another tenant's tableId here and receive that
    # tenant's change-event timestamps (cross-tenant activity oracle -- no row
    # data leaks, since refetch still goes through the guarded /data route,
    # but "tenant B edited orders at 14:32" is itself sensitive). Ids outside
    # the tenant are silently dropped -- the client may be holding a stale id.
    table_ids = await asyncio.to_thread(filter_table_ids_in_tenant, requested, current["tenant_id"])
    # T2147 (audit 2026-11-04, S-17): ...and only to tables this ROLE may see.
    # The tenant filter left every table of the workspace subscribable by any
    # login, so a role shut out of a table (no page shows it, T1953; or the
    # table-level setting hides it, T2139) still learned when it changed, which
    # rows (T1984: changed/deleted ids) and -- from the AI fill job's `aifill`
    # event (T1963) -- which fields and the first 300 characters of an error.
    # No content leaked (the refetch goes through the scoped /data), but it is
    # an oracle on a table the role is not supposed to know about. Dropped
    # silently, like an id outside the tenant; rules that will not read refuse
    # the stream (503) rather than subscribe unfiltered.
    table_ids = await asyncio.to_thread(_visible_table_ids, current, table_ids)
    # T2391: ...and of those tables only the ROWS this person may see.
    slot = await open_stream(current)   # T2443; T2696: before the id scans, not after
    cut = await asyncio.to_thread(_row_cut, current, table_ids)
    tenant_id = current.get("tenant_id")
    q = sse_manager.register(page_id, table_ids, tenant_id)
    baserow_ws.want_tables(table_ids)   # T2494: a table made just now is followed from here on
    # T1974: every open stream is a presence signal for the Users list. Each
    # chunk -- an event or the 25 s ping -- refreshes last_seen; presence.touch
    # throttles it to one write a minute per login. (Until T1985 the app's
    # `/api/sse/global` landed HERE as page_id "global"; sse_global above now
    # serves it and touches presence the same way.)
    login = (current.get("session") or {}).get("login")

    def still_visible(now):
        return len(_visible_table_ids(now, table_ids)) == len(table_ids)

    async def stream():
        first = True
        try:
            async for chunk in while_allowed(sse_manager.event_stream(page_id, table_ids, q, cut),
                                             request, current, still_visible):
                await asyncio.to_thread(presence.touch, tenant_id, login, first)
                first = False
                yield chunk
        finally:
            sse_manager.unregister(page_id, table_ids, q, tenant_id)
            slot.release()

    return StreamingResponse(
        stream(),
        media_type='text/event-stream',
        headers={
            'Cache-Control': 'no-cache',
            'X-Accel-Buffering': 'no',   # disables Nginx buffering
            'Connection': 'keep-alive',
        },
    )
