# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/proposal_comments.py -- T2578: comments on a record as steps of a proposal.
#   comment.create    a comment or a reply            undo: comment.delete
#   comment.resolve   a comment marked resolved / open undo: comment.set_resolved
# Pure rules, no database (the inverse check asks its probe). The data assistant is the
# only one who makes them (ai_comments); a proposal somebody POSTs with one is refused by
# ai_record_ops.checked. The shape is held here for every proposal all the same.
#
# WHO IS NOTIFIED stands in target.notify, made by the server from the body and the rights
# of each person mentioned: the card shows it, Apply compares it. A comment that mentions
# somebody goes out to a person, so it stands alone: one card, one click.
from .proposal_files import number

KINDS = ("comment.create", "comment.resolve")
MAX_TEXT = 4000      # of the plain text; the route takes 20 000 of HTML
_MAX_BODY = 20000    # router_comments._MAX_BODY
_KEYS = {"comment.create": {"tableId", "rowId", "record", "notify", "replyTo"},
         "comment.resolve": {"tableId", "rowId", "record", "commentId", "said"}}
ALONE = ("a comment that mentions a person goes out to them, so it never goes together with other "
         "changes -- propose it alone")


def _text(v):
    return isinstance(v, str) and bool(v.strip())


def _notify_ok(v):
    return isinstance(v, list) and all(isinstance(x, dict) and set(x) == {"login", "name"} and
                                       _text(x["login"]) and _text(x["name"]) for x in v)


def _payload_reason(kind, t, p):
    if not isinstance(p, dict):
        return "needs an object payload"
    if kind == "comment.resolve":
        if set(p) != {"resolved"} or not isinstance(p["resolved"], bool):
            return "payload is {resolved: true|false}"
        return None
    if not {"table_id", "row_id", "body"} <= set(p) <= {"table_id", "row_id", "body", "parent_comment_id"}:
        return "payload is {table_id, row_id, body, parent_comment_id?}"
    if number(p["table_id"]) != number(t.get("tableId")) or number(p["row_id"]) != number(t.get("rowId")):
        return "the payload names another record than the target"
    if not _text(p["body"]) or len(p["body"]) > _MAX_BODY:
        return "payload.body must be text of at most %d characters" % _MAX_BODY
    if p.get("parent_comment_id") is not None and number(p["parent_comment_id"]) is None:
        return "payload.parent_comment_id must be a number"
    return None


def check(kind, target, payload, where):
    """validate_op's question for the two kinds: OpError (a 422) with the reason."""
    from .proposal import OpError
    extra = sorted(str(k) for k in set(target) - _KEYS[kind])
    why = "unknown target key(s) %s" % ", ".join(extra) if extra else None
    if not why and (number(target.get("tableId")) is None or number(target.get("rowId")) is None):
        why = "needs target.tableId and target.rowId (numbers)"
    if not why and not _text(target.get("record")):
        why = "needs target.record, the name of the record"
    if not why and kind == "comment.create" and not _notify_ok(target.get("notify")):
        why = "needs target.notify, a list of {login, name}"
    if not why and kind == "comment.resolve" and number(target.get("commentId")) is None:
        why = "needs target.commentId (a number)"
    if not why and any(k in target and not isinstance(target[k], str) for k in ("replyTo", "said")):
        why = "target.replyTo and target.said must be text"
    why = why or _payload_reason(kind, target, payload)
    if why:
        raise OpError("%s: %s %s" % (where, kind, why))


def alone(ops):
    """OpError when a comment that mentions somebody travels with anything else."""
    from .comments import parse_mentions
    from .proposal import OpError
    if len(ops) > 1 and any(o["kind"] == "comment.create" and
                            (o["target"]["notify"] or parse_mentions(o["payload"]["body"])) for o in ops):
        raise OpError("proposal: " + ALONE)


def inverse_reason(inv, op, probe, floor):
    """Why `inv` is not the inverse of the comment step `op`, or None. Ids are the
    database's: the new comment is above the floor taken at the lock, on that record,
    with exactly the body of the step."""
    t = op.get("target") or {}
    if number(inv.get("rowId")) is None or number(inv.get("rowId")) != number(t.get("rowId")):
        return "rowId %r is not the record of the comment" % (inv.get("rowId"),)
    cid = number(inv.get("commentId"))
    if op["kind"] == "comment.resolve":
        return None if cid is not None and cid == number(t.get("commentId")) else \
            "commentId %r is not the comment the op changed" % (inv.get("commentId"),)
    low = (floor or {}).get("comment")
    if cid is None or low is None or cid <= int(low) or \
            cid not in probe.comment_ids(t["tableId"], t["rowId"], op["payload"]["body"]):
        return "commentId %r is not a comment this apply made" % (inv.get("commentId"),)
    return None


def describe(op):
    """The line of the review page: whose record, the whole text, who is told."""
    from .comments import plain_text
    t, p = op.get("target") or {}, op.get("payload") or {}
    if op.get("kind") == "comment.resolve":
        return "Marks a comment on record \"%s\" as %s: \"%s\"" % (
            t.get("record"), "resolved" if p.get("resolved") else "open again", t.get("said") or "")
    who = ", ".join(x["name"] for x in t.get("notify") or [])
    return "%s on record \"%s\": \"%s\" -- %s" % (
        "Replies to a comment" if p.get("parent_comment_id") else "Comments", t.get("record"),
        plain_text(p.get("body")), "notifies %s" % who if who else "nobody is notified")
