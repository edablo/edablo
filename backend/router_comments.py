# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_comments.py
# T36 -- REST surface for record comments + @mentions.
#
# Isolation: every endpoint requires auth and gates the target table with
# require_table_in_tenant (same guard as /api/audit/record), and every query is
# additionally scoped by tenant_id -- a caller can never read or mutate another
# tenant's thread. Authorship comes from the SESSION login, never from the
# payload.
#
# Rights inside a tenant:
#   - read / add / resolve / unresolve: any authenticated tenant user
#   - edit: the comment's author only
#   - delete: the author or an owner (real role, View-As never widens)
#
# Mentions (S2): the composer stamps <span data-mention="login"> into the body;
# on create every mentioned login gets notifications.notify(kind='mention') with
# a deep link to the record (the bell already opens edablo:open-record from
# link_table_id/link_row_id). On edit only NEWLY added mentions are notified --
# fixing a typo must not re-ping everyone. notify() itself skips self-mentions.
#
# Live refresh (S3): every mutation nudges comments_stream (per-record SSE);
# frames are nudges, the client refetches the list, so the tenant guard on GET
# stays the single isolation boundary.

from .live_limit import open_stream   # T2697
from .live_recheck import while_allowed   # T2736
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from .deps import get_current_user
from .table_reach import require_table_reachable   # T1953
from .pg import pg_connect
from .tenant_context import require_table_in_tenant
from .comments import ensure_comments_table, parse_mentions, plain_excerpt, sanitize_body
from .notifications import notify
from .person_keys import People   # T2617
from . import comments_stream

router = APIRouter(prefix="/api/comments", tags=["comments"])

_MAX_LIMIT = 500
# T2437 p2 (Gemini audit parts 22, 27, 28). The longest comment on LIVE was 172
# characters on 2026-12-17; 20 000 leaves room for any real note and stops
# megabytes of HTML. Twenty mentions is a whole team; more is a mailing list.
_MAX_BODY = 20000
_MAX_MENTIONS = 20


def _me(current: dict):
    """(login, tenant_id, is_owner) of the caller, lowercased. Login mirrors
    audit._actor / notifications recipient keys. is_owner reads the REAL role
    set (effective_roles, T2437: it used to read the scalar user["role"], so an
    owner whose last slot was another role could not delete) -- View-As never
    widens it."""
    from .permissions_common import effective_roles
    login = ((current.get("session") or {}).get("login") or "").strip().lower()
    tid = ((current.get("tenant_id") or "").strip().lower()) or None
    return login, tid, "owner" in effective_roles(current)


def _require_comment_row(current, table_id, row_id):
    """T2371: a comment thread belongs to ONE ROW, so every route here is
    gated like a read of that row -- tenant (404), a way to the table (403),
    the row boundary (404). Before this the list, add and stream asked about
    the table only, and edit / resolve / delete asked about neither: a role
    could read and write the thread of a record its row rule hides, and
    resolve a comment in a table no page of theirs shows."""
    from .baserow_rows_common import _require_rows_in_scope
    require_table_in_tenant(table_id, current["tenant_id"])
    require_table_reachable(current, table_id)   # T1953: no visible page/card leads here -> 403
    _require_rows_in_scope(current, int(table_id), [row_id])


def _row_dict(r, people):
    """T2617: `author` and the mentions carry a login only for the owner and the person
    themselves, everybody else gets the key of users-map; `author_name` is what to show."""
    return {
        "id": r[0], "author": people.ref(r[1]), "author_name": people.name(r[1]), "body": people.body(r[2]), "parent_comment_id": r[3],
        "created_at": r[4], "edited_at": r[5], "resolved": r[6],
    }


_SELECT_COLS = ("id, author, body, parent_comment_id, "
                "extract(epoch from created_at)::bigint, "
                "extract(epoch from edited_at)::bigint, resolved")


@router.get("")
def list_comments(table_id: int = Query(...), row_id: int = Query(...),
                  comment_id: int | None = Query(None, ge=1, lt=2 ** 63),
                  current: dict = Depends(get_current_user)):
    """The newest _MAX_LIMIT comments of one record, oldest first (chat flow);
    `more` = there are older ones. Flat render for now -- parent_comment_id is
    stored but not yet threaded in the UI.
    T2578: `comment_id` = that comment and its answers only, however old it is:
    "it is not in the list" is no proof that a comment is gone."""
    login, tid, _ = _me(current)
    if not login:
        raise HTTPException(status_code=401, detail="Unauthorized")
    _require_comment_row(current, table_id, row_id)
    ensure_comments_table()
    conn = pg_connect(connect_timeout=3)
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                f"SELECT {_SELECT_COLS} FROM panel.comments "
                "WHERE tenant_id IS NOT DISTINCT FROM %s AND table_id = %s AND row_id = %s "
                "AND (%s::bigint IS NULL OR id = %s OR parent_comment_id = %s) "
                "ORDER BY created_at DESC, id DESC LIMIT %s",
                (tid, table_id, row_id, comment_id, comment_id, comment_id, _MAX_LIMIT + 1),
            )
            rows = cur.fetchall()
    finally:
        conn.close()
    people = People(current)
    return {"items": [_row_dict(r, people) for r in rows[:_MAX_LIMIT]][::-1], "more": len(rows) > _MAX_LIMIT}


class CommentIn(BaseModel):
    table_id: int
    row_id: int
    body: str = Field(max_length=_MAX_BODY)
    parent_comment_id: int | None = None


def _check_mentions(body):
    """422 above _MAX_MENTIONS distinct people in one comment."""
    if len(parse_mentions(body)) > _MAX_MENTIONS:
        raise HTTPException(status_code=422,
                            detail=f"A comment can mention at most {_MAX_MENTIONS} people")


def _check_parent(cur, parent_id, tid, table_id, row_id):
    """A reply must answer a comment of the SAME record in the same tenant."""
    if parent_id is None:
        return
    cur.execute("SELECT 1 FROM panel.comments WHERE id = %s AND tenant_id IS NOT DISTINCT FROM %s "
                "AND table_id = %s AND row_id = %s", (int(parent_id), tid, table_id, row_id))
    if not cur.fetchone():
        raise HTTPException(status_code=422, detail="The comment you reply to is not on this record")


def _mention_principal(pu, tenant_id, login):
    return {"tenant_id": tenant_id,
            "session": {"login": login, "view_as": None},
            "role": pu.get("role"),
            "user": {"roles": list(pu.get("roles") or []),
                     "role": pu.get("role"),
                     "designer": bool(pu.get("designer")),
                     "developer": bool(pu.get("developer"))}}


def _reachable_recipients(logins, tenant_id, table_id, row_id):
    """T2437 p2: only ACTIVE users of THIS tenant who can open THIS record get a
    mention. Before, every <span data-mention="..."> went to notify(), whose mail
    copy defaults to on -- so any signed-in user could make our domain mail any
    address on the internet, with the comment text, and a colleague the row rule
    hides the record from got its text by mail. Anything we cannot confirm is
    dropped (a mention is a courtesy; a leak is not)."""
    from .tenant_users import get_tenant_user
    out = []
    for login in sorted(logins):
        try:
            pu = get_tenant_user(login, tenant_id)
            if not pu or not pu.get("active"):
                continue
            _require_comment_row(_mention_principal(pu, tenant_id, login), table_id, row_id)
        except HTTPException:
            continue
        except Exception as exc:                  # noqa: BLE001 -- unknown = not delivered
            print(f"[comments] mention check failed {tenant_id}/{table_id}/{row_id}: "
                  f"{type(exc).__name__}", flush=True)
            continue
        out.append(login)
    return out


def _notify_mentions(logins, actor, tenant_id, table_id, row_id, body):
    """Fan a mention notification out to the mentioned people who may see the
    record. notify() is fail-open and skips self-mentions."""
    logins = [lg for lg in logins if lg != actor]
    if not logins:
        return
    excerpt = plain_excerpt(body)
    # T2617: the bell and its mail go to colleagues, so the sender's name, never the address
    who = People({"tenant_id": tenant_id}).name(actor)
    for rec in _reachable_recipients(logins, tenant_id, table_id, row_id):
        notify(rec, "mention", f"{who} mentioned you in a comment",
               body=excerpt, link_table_id=table_id, link_row_id=row_id,
               tenant_id=tenant_id, actor=actor)


@router.post("")
def add_comment(req: CommentIn, current: dict = Depends(get_current_user)):
    login, tid, _ = _me(current)
    if not login:
        raise HTTPException(status_code=401, detail="Unauthorized")
    _require_comment_row(current, req.table_id, req.row_id)
    people = People(current)
    body = people.restore_mentions(sanitize_body((req.body or "").strip()))   # T2411 p.5
    if not body.strip():
        raise HTTPException(status_code=422, detail="Empty comment")
    _check_mentions(body)
    ensure_comments_table()
    conn = pg_connect(connect_timeout=3)
    try:
        with conn, conn.cursor() as cur:
            _check_parent(cur, req.parent_comment_id, tid, req.table_id, req.row_id)
            cur.execute(
                "INSERT INTO panel.comments (tenant_id, table_id, row_id, author, body, parent_comment_id) "
                f"VALUES (%s, %s, %s, %s, %s, %s) RETURNING {_SELECT_COLS}",
                (tid, req.table_id, req.row_id, login, body, req.parent_comment_id),
            )
            row = cur.fetchone()
    finally:
        conn.close()
    _notify_mentions(parse_mentions(body), login, tid, req.table_id, req.row_id, body)
    comments_stream.push(tid, req.table_id, req.row_id, {"op": "create", "id": row[0]})
    return {"ok": True, "comment": _row_dict(row, people)}


class CommentPatch(BaseModel):
    body: str = Field(max_length=_MAX_BODY)


@router.patch("/{comment_id}")
def edit_comment(comment_id: int, req: CommentPatch,
                 current: dict = Depends(get_current_user)):
    """Edit own comment. Only mentions ADDED by the edit are notified."""
    login, tid, _ = _me(current)
    if not login:
        raise HTTPException(status_code=401, detail="Unauthorized")
    body = sanitize_body((req.body or "").strip())   # T2411 p.5
    if not body.strip():
        raise HTTPException(status_code=422, detail="Empty comment")
    _check_mentions(body)
    ensure_comments_table()
    conn = pg_connect(connect_timeout=3)
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                "SELECT table_id, row_id, author, body FROM panel.comments "
                "WHERE id = %s AND tenant_id IS NOT DISTINCT FROM %s",
                (comment_id, tid),
            )
            old = cur.fetchone()
            if not old:
                raise HTTPException(status_code=404, detail="Comment not found")
            table_id, row_id, author, old_body = old
            _require_comment_row(current, table_id, row_id)
            if author != login:
                raise HTTPException(status_code=403, detail="Only the author can edit a comment")
            people = People(current)
            body = people.restore_mentions(body, also=parse_mentions(old_body))
            cur.execute(
                "UPDATE panel.comments SET body = %s, edited_at = now() "
                f"WHERE id = %s RETURNING {_SELECT_COLS}",
                (body, comment_id),
            )
            row = cur.fetchone()
    finally:
        conn.close()
    new_mentions = parse_mentions(body) - parse_mentions(old_body)
    _notify_mentions(new_mentions, login, tid, table_id, row_id, body)
    comments_stream.push(tid, table_id, row_id, {"op": "edit", "id": comment_id})
    return {"ok": True, "comment": _row_dict(row, people)}


class ResolveIn(BaseModel):
    resolved: bool


@router.post("/{comment_id}/resolve")
def resolve_comment(comment_id: int, req: ResolveIn,
                    current: dict = Depends(get_current_user)):
    """Resolve / unresolve -- any tenant user (marking a question answered is a
    team action, not an author privilege)."""
    login, tid, _ = _me(current)
    if not login:
        raise HTTPException(status_code=401, detail="Unauthorized")
    ensure_comments_table()
    conn = pg_connect(connect_timeout=3)
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                "SELECT table_id, row_id FROM panel.comments "
                "WHERE id = %s AND tenant_id IS NOT DISTINCT FROM %s",
                (comment_id, tid),
            )
            found = cur.fetchone()
            if not found:
                raise HTTPException(status_code=404, detail="Comment not found")
            table_id, row_id = found
            _require_comment_row(current, table_id, row_id)
            cur.execute(
                "UPDATE panel.comments SET resolved = %s WHERE id = %s",
                (bool(req.resolved), comment_id),
            )
    finally:
        conn.close()
    comments_stream.push(tid, table_id, row_id, {"op": "resolve", "id": comment_id})
    return {"ok": True}


@router.delete("/{comment_id}")
def delete_comment(comment_id: int, current: dict = Depends(get_current_user)):
    """Hard delete -- the author or an owner (real role; View-As never widens)."""
    login, tid, is_owner = _me(current)
    if not login:
        raise HTTPException(status_code=401, detail="Unauthorized")
    ensure_comments_table()
    conn = pg_connect(connect_timeout=3)
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                "SELECT table_id, row_id, author FROM panel.comments "
                "WHERE id = %s AND tenant_id IS NOT DISTINCT FROM %s",
                (comment_id, tid),
            )
            found = cur.fetchone()
            if not found:
                raise HTTPException(status_code=404, detail="Comment not found")
            table_id, row_id, author = found
            _require_comment_row(current, table_id, row_id)
            if author != login and not is_owner:
                raise HTTPException(status_code=403, detail="Only the author or an owner can delete a comment")
            cur.execute("DELETE FROM panel.comments WHERE id = %s", (comment_id,))
    finally:
        conn.close()
    comments_stream.push(tid, table_id, row_id, {"op": "delete", "id": comment_id})
    return {"ok": True}


@router.get("/stream")
async def stream(request: Request, table_id: int = Query(...), row_id: int = Query(...),
                 current: dict = Depends(get_current_user)):
    """T36 S3 -- live channel for ONE record's thread. Tenant membership of the
    table is enforced on subscribe (same gate as GET); frames are nudges, the
    client refetches the guarded list endpoint."""
    login, tid, _ = _me(current)
    if not login:
        raise HTTPException(status_code=401, detail="Unauthorized")
    require_table_in_tenant(table_id, current["tenant_id"])
    from fastapi.concurrency import run_in_threadpool   # T1953: file + DB I/O off the event loop
    await run_in_threadpool(_require_comment_row, current, table_id, row_id)   # T2371: reach + the row boundary
    slot = await open_stream(current)   # T2411 p.7 / T2414 p.7: bounded per account
    q = comments_stream.register(tid, table_id, row_id)

    def row_open(now):
        try:
            _require_comment_row(now, table_id, row_id)
        except HTTPException as e:
            return e.status_code >= 500
        return True

    async def gen():
        try:
            async for chunk in while_allowed(comments_stream.event_stream(q), request, current, row_open):
                yield chunk
        finally:
            comments_stream.unregister(tid, table_id, row_id, q)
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
