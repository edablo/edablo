# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_comment_send.py -- T2585: a record comment in two steps, for a program that
# writes as a person (a personal token, the Claude connector):
#   POST /api/comments/preview   what would be posted and who would get a notification
#   POST /api/comments/send      the same input plus the logins the preview named (`notify`)
#
# Plain text in, never HTML: the comment is made by ai_comments.compose, the definition the
# card of the assistant uses. When other people would be notified than the preview said, `send`
# is a 409 and nothing is saved. A token reaches these two and the list, not the plain
# POST /api/comments, and not edit, resolve or delete (personal_tokens._ALLOW).
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StrictInt, StrictStr

from . import ai_comments, router_comments
from .person_keys import People
from .ai_tool_base import ToolError
from .comments import plain_text
from .deps import get_current_user
from .limits import RateLimiter, caller_key
from .router_comments import _require_comment_row

router = APIRouter(prefix="/api/comments", tags=["comments"])

MAX_PER_HOUR = 30   # saved comments of one token: a wrong loop must not mail a whole team
_INT4, _INT8 = 2 ** 31, 2 ** 63
_prepared = RateLimiter("comment previews", 60, 600.0)
_sent = RateLimiter("comments sent by a program", MAX_PER_HOUR, 3600.0)


def _readable(v):
    if any("\ud800" <= c <= "\udfff" for c in v):
        raise ValueError("half of a character (a surrogate) cannot be stored")
    return v


Text = Annotated[StrictStr, AfterValidator(_readable)]


class PreviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    table_id: StrictInt = Field(ge=1, lt=_INT4)
    row_id: StrictInt = Field(ge=1, lt=_INT4)
    text: Text
    mention: list[Text] | None = None
    parent_comment_id: StrictInt | None = Field(None, ge=1, lt=_INT8)


class SendIn(PreviewIn):
    notify: list[Text]


def _people(logins, names, people):
    """T2617: `login` is the key of users-map for a caller who may not see the user list."""
    return [{"login": people.ref(x), "name": names.get(x) or people.name(x)} for x in logins]


def _prepare(req, current):
    """What the preview answers, or the refusal: 401, 404, 422. Each route has asked the row gate."""
    from .router_baserow import get_table_record
    if not router_comments._me(current)[0]:
        raise HTTPException(status_code=401, detail="Unauthorized")
    get_table_record(table_id=str(req.table_id), row_id=req.row_id, pageId=None, widgetId=None, exact=0, current=current)   # 404: no such record, or in the trash
    try:
        parent = ai_comments._one(current, req.table_id, req.row_id, req.parent_comment_id) if req.parent_comment_id else None
    except ToolError as e:
        raise HTTPException(status_code=404, detail=str(e))
    if req.parent_comment_id and parent is None:
        raise HTTPException(status_code=422, detail="The comment you reply to is not on this record")
    why = []
    made = ai_comments.compose(current, req.table_id, req.row_id, req.text, req.mention, "comment", why)
    if made is None:
        raise HTTPException(status_code=422, detail="; ".join(why))
    if len(made["body"]) > router_comments._MAX_BODY:
        raise HTTPException(status_code=422, detail="comment: the text is too long")
    names, people = made["names"], People(current)
    return {"table_id": req.table_id, "row_id": req.row_id, "body": people.body(made["body"]), "text": plain_text(made["body"]),
            "notify": _people(made["told"], names, people), "silent": _people(made["silent"], names, people),
            "reply_to": {"id": parent["id"], "author": {"login": parent["author"], "name": ai_comments._author(parent, names)}, "text": plain_text(parent["body"]),
                         "resolved": parent["resolved"]} if parent else None}


@router.post("/preview")
def preview_comment(req: PreviewIn, current: dict = Depends(get_current_user)):
    """The comment as it would be posted. Nothing is saved, nobody is notified."""
    _prepared.require(caller_key(current), "Too many comment previews in a short time. Try again in a few minutes.")
    _require_comment_row(current, req.table_id, req.row_id)
    return _prepare(req, current)


@router.post("/send")
def send_comment(req: SendIn, current: dict = Depends(get_current_user)):
    """Save the comment, when exactly the people of the preview would be notified."""
    _require_comment_row(current, req.table_id, req.row_id)
    made = _prepare(req, current)
    if {x["login"] for x in made["notify"]} != {People(current).ref(x.strip().lower()) for x in req.notify}:
        raise HTTPException(status_code=409, detail={
            "code": "notify_changed", "notify": made["notify"],
            "message": "Nothing was saved: the people who would be notified are not those of the preview. Prepare the comment again."})
    _sent.require((caller_key(current), (current.get("session") or {}).get("pat")),
                  "Nothing was saved: at most %d comments an hour from one program. Try again later." % MAX_PER_HOUR)
    saved = router_comments.add_comment(router_comments.CommentIn(
        table_id=req.table_id, row_id=req.row_id, body=made["body"], parent_comment_id=req.parent_comment_id), current=current)
    return dict(saved, notify=made["notify"], silent=made["silent"])
