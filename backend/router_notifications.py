# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_notifications.py
# REST surface for custom in-app notifications (T49 S1).
#
# No owner-gate: every authenticated user sees ONLY their own notifications.
# tenant_id + recipient (= session.login) are the isolation boundary and the
# server enforces it on every query -- a caller can NEVER read or mutate another
# user's / another tenant's rows. Front polls GET until the dedicated per-user
# SSE channel lands (S3).

from .live_limit import open_stream   # T2697
from .live_recheck import while_allowed   # T2736
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from .deps import get_current_user
from .pg import pg_connect
from .person_keys import People   # T2617
from .notifications import ensure_notifications_table
from . import notif_stream
from . import notif_email

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


def _me(current: dict):
    """(login, tenant_id) of the caller, lowercased. Mirrors audit._actor /
    audit._tenant so the recipient key matches the audit actor key exactly."""
    login = ((current.get("session") or {}).get("login") or "").strip().lower()
    tid = ((current.get("tenant_id") or "").strip().lower()) or None
    return login, tid


@router.get("")
def list_notifications(unread_only: bool = False, limit: int = 50,
                       current: dict = Depends(get_current_user)):
    """List the caller's notifications (newest first) + unread count for the
    badge. `unread_only=true` returns only unread; `limit` is clamped 1..200."""
    login, tid = _me(current)
    if not login:
        raise HTTPException(status_code=401, detail="Unauthorized")
    limit = max(1, min(int(limit or 50), 200))
    ensure_notifications_table()
    conn = pg_connect(connect_timeout=3)
    try:
        with conn, conn.cursor() as cur:
            sql = (
                "SELECT id, kind, title, body, link_table_id, link_row_id, actor, source, "
                "       extract(epoch from created_at)::bigint, "
                "       extract(epoch from read_at)::bigint "
                "FROM panel.notifications "
                "WHERE recipient = %s AND tenant_id IS NOT DISTINCT FROM %s "
            )
            args = [login, tid]
            if unread_only:
                sql += "AND read_at IS NULL "
            sql += "ORDER BY created_at DESC LIMIT %s"
            args.append(limit)
            cur.execute(sql, args)
            rows = cur.fetchall()
            cur.execute(
                "SELECT count(*) FROM panel.notifications "
                "WHERE recipient = %s AND tenant_id IS NOT DISTINCT FROM %s AND read_at IS NULL",
                (login, tid),
            )
            unread = cur.fetchone()[0]
    finally:
        conn.close()
    people = People(current)

    def title(r):   # T2617: titles stored before it start with the login of the actor
        return r[2].replace(r[6], people.name(r[6])) if r[6] and "@" in r[6] and r[2] else r[2]
    items = [
        {
            "id": r[0], "kind": r[1], "title": title(r), "body": r[3],
            "link_table_id": r[4], "link_row_id": r[5], "actor": people.ref(r[6]), "actor_name": people.name(r[6]),
            "source": r[7], "created_at": r[8], "read_at": r[9],
        }
        for r in rows
    ]
    return {"items": items, "unread": unread}


@router.post("/{notif_id}/read")
def mark_read(notif_id: int, current: dict = Depends(get_current_user)):
    """Mark one of the caller's notifications read. Scoped by recipient + tenant,
    so marking another user's notification is a no-op (updated=0)."""
    login, tid = _me(current)
    if not login:
        raise HTTPException(status_code=401, detail="Unauthorized")
    ensure_notifications_table()
    conn = pg_connect(connect_timeout=3)
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE panel.notifications SET read_at = now() "
                "WHERE id = %s AND recipient = %s AND tenant_id IS NOT DISTINCT FROM %s "
                "AND read_at IS NULL",
                (notif_id, login, tid),
            )
            updated = cur.rowcount
    finally:
        conn.close()
    return {"ok": True, "updated": updated}


@router.get("/stream")
async def stream(request: Request, current: dict = Depends(get_current_user)):
    """T49 S3 -- the caller's OWN live channel (SSE). The channel key comes from
    the session (tenant + login), never from a query param, so a client cannot
    ask for somebody else's stream. Frames are nudges ("something arrived"), not
    payloads: the browser refetches GET /api/notifications, which re-applies the
    recipient/tenant filter. Deliberately NOT hung off /api/sse/{page_id} --
    that route is a per-PAGE broadcast (and a path catch-all)."""
    login, tid = _me(current)
    if not login:
        raise HTTPException(status_code=401, detail="Unauthorized")
    slot = await open_stream(current)   # T2411 p.7 / T2414 p.7: bounded per account
    q = notif_stream.register(tid, login)

    async def gen():
        try:
            async for chunk in while_allowed(notif_stream.event_stream(q), request, current):
                yield chunk
        finally:
            notif_stream.unregister(tid, login, q)
            slot.release()

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",     # no proxy buffering (Caddy)
            "Connection": "keep-alive",
        },
    )


MAX_MUTED_KINDS = 20


class PrefsIn(BaseModel):
    email_enabled: bool | None = None
    muted_kinds: list[str] | None = None


@router.get("/prefs")
def get_prefs(current: dict = Depends(get_current_user)):
    """T49 S6 -- the caller's own e-mail preferences. No row = the default
    (mail on, nothing muted), so the channel works without any opt-in."""
    login, tid = _me(current)
    if not login:
        raise HTTPException(status_code=401, detail="Unauthorized")
    return notif_email.get_prefs(tid, login)


@router.put("/prefs")
def put_prefs(req: PrefsIn, current: dict = Depends(get_current_user)):
    """Update the caller's own e-mail preferences (own row only -- the login
    comes from the session, so one user can never mute another's mail)."""
    login, tid = _me(current)
    if not login:
        raise HTTPException(status_code=401, detail="Unauthorized")
    # T2404: LIVE maximum is 1 muted kind per person; the cap is 20x that.
    mk = req.muted_kinds
    if mk is not None and (len(mk) > MAX_MUTED_KINDS or any(len(str(k)) > 64 for k in mk)):
        raise HTTPException(status_code=422, detail=f"Too many muted notification kinds (limit {MAX_MUTED_KINDS}, 64 characters each).")
    return notif_email.set_prefs(tid, login,
                                 email_enabled=req.email_enabled,
                                 muted_kinds=req.muted_kinds)


@router.post("/read-all")
def mark_all_read(current: dict = Depends(get_current_user)):
    """Mark all of the caller's unread notifications read."""
    login, tid = _me(current)
    if not login:
        raise HTTPException(status_code=401, detail="Unauthorized")
    ensure_notifications_table()
    conn = pg_connect(connect_timeout=3)
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE panel.notifications SET read_at = now() "
                "WHERE recipient = %s AND tenant_id IS NOT DISTINCT FROM %s AND read_at IS NULL",
                (login, tid),
            )
            updated = cur.rowcount
    finally:
        conn.close()
    return {"ok": True, "updated": updated}
