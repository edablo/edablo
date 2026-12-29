# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/ai_record_ops.py -- T2577: the data assistant (Ask mode) duplicates a record and
# deletes records, through the same card with Apply and Undo as any value.
#
# RIGHTS are those of the person at a widget: the record is read the way the assistant
# reads (their tables, fields, rows), and there must be a widget in their menu that offers
# them the operation -- the switch on, their role granted (op_reach.widget_offers) -- and
# lets the route through. Its page/widget travel with the op, so Apply is judged by exactly
# that widget, in their browser, with their session.
#
# WHAT THE CARD SAYS IS MADE HERE, never by the model: the name of every record to delete,
# the headline of a deletion, and for a copy the fields that stay empty because this person
# may not fill them (never a field they do not see). At Apply the records to delete are
# read again: one that is gone, or is called something else by now, stops the whole.
#
# These kinds come from this module only. A proposal somebody POSTs with one is refused
# (checked), so there is one place that decides what a card may delete.
from fastapi import HTTPException

from . import ai_data_tools as dt
from . import ai_comments, ai_file_ops, ai_row_many, ai_row_move, ai_row_shift
from .proposal_comments import KINDS as COMMENT_KINDS
from .proposal_row_ops import ASSISTANT_KINDS

ACTIONS = ("duplicate", "delete")
COPY_OPS = [("allowCopy", None)]
DELETE_OPS = [("allowDelete", None)]
_ROW_EP = "/api/baserow/tables/{table_id}/rows/{row_id}"
ALONE = ("deleting records never goes together with other changes -- propose the deletion alone, "
         "the rest after it")


def undo_allowed(current, tid, place):
    """T2578: may this person delete at the widget a record is added or copied through?
    Undo of a new record is that delete, so when not, the card says it before Apply."""
    from .baserow_rows_common import _require_widget_op
    from .tenant_context import require_table_for_row_delete
    try:
        require_table_for_row_delete(tid, current["tenant_id"])
        _require_widget_op(current, place[0], place[1], ops=DELETE_OPS, table_id=tid, own_new=True)   # T2706: a record just added may be taken back
    except HTTPException as e:
        if e.status_code >= 500:
            raise
        return False
    return True


def raw_context(current, tid, ops):
    """The Raw Data context when this person may do one of `ops` on the table there, else
    None: only the owner (and a designer as themselves), who needs no page in the menu."""
    from .baserow_rows_common import _require_widget_op
    from .table_reach import unrestricted
    if not unrestricted(current):
        return None
    try:
        _require_widget_op(current, *ai_row_many.RAW, ops=ops, table_id=tid)
    except HTTPException as e:
        if e.status_code >= 500:
            raise
        return None
    return ai_row_many.RAW


def _place(current, tid, ops, prefer=None):
    """(pageId, widgetId) of a widget in this person's menu that OFFERS them one of `ops`
    on the table, for an owner without one the Raw Data context, or None. The route's own
    gate reads a switch nobody set as allowed; in the panel there is then no button, so for
    a role the switch has to be on."""
    from .ai_data_write import widget_context
    from .op_reach import widget_offers
    from .table_reach import unrestricted
    free = unrestricted(current)
    return (widget_context(current, tid, ops, lambda w: free or widget_offers(current, w, tid, ops), prefer)
            or raw_context(current, tid, ops))


def _refused(where, e):
    d = e.detail
    return "%s: %s" % (where, d if isinstance(d, str) else "this record cannot be changed here")


def _copy_facts(current, rec, place, where, reasons):
    """The names of the fields a copy leaves empty, or None when it would be refused."""
    from .ai_data_write import _err_text
    from .row_copy import copy_check
    try:
        empty, errors = copy_check(current, rec[0], rec[4], *place)
    except HTTPException as e:
        if e.status_code >= 500:
            raise
        reasons.append(_refused(where, e))
        return None
    for title, err in sorted(errors.items()):
        reasons.append("%s: a copy is refused: %s: %s" % (where, "the table" if title == "_table" else "field '%s'" % title,
                                                         _err_text(err)))
    return None if errors else empty


def _may_delete(current, tid, where, reasons):
    from .tenant_context import require_table_for_row_delete
    try:
        require_table_for_row_delete(tid, current["tenant_id"])
        return True
    except HTTPException as e:
        if e.status_code >= 500:
            raise
        reasons.append(_refused(where, e))
        return False


def step(current, change, where, reasons):
    """One duplicate / delete of the model -> (op, card line), or None with the reasons."""
    rec = ai_file_ops._record(current, change, where, reasons)
    if rec is None:
        return None
    if change.get("values"):
        reasons.append("%s: %s takes no values%s" % (where, change["action"], (
            " -- the copy is made as the record is; change it in the next proposal") if change["action"] == "duplicate" else ""))
        return None
    tid, title, _fields, _row, rid, record = rec
    copying = change["action"] == "duplicate"
    place = _place(current, tid, COPY_OPS, lambda p: undo_allowed(current, tid, p)) if copying \
        else _place(current, tid, DELETE_OPS)
    if place is None:
        reasons.append("%s: you cannot %s records of %s in the panel (no page in your menu lets your role do it)"
                       % (where, change["action"], title))
        return None
    target = {"tableId": tid, "rowId": rid, "pageId": place[0], "widgetId": place[1]}
    line = {"action": change["action"], "table": title, "tableId": tid, "rowId": rid, "record": record,
            "link": dt.record_link(current, tid, rid), "fields": []}
    if copying:
        empty = _copy_facts(current, rec, place, where, reasons)
        if empty is None:
            return None
        if empty:
            line["empty"] = empty
        if not undo_allowed(current, tid, place):
            line["no_undo"] = True
        return {"kind": "row.duplicate", "method": "POST", "endpoint": _ROW_EP + "/duplicate", "target": target}, line
    if not _may_delete(current, tid, where, reasons):
        return None
    return {"kind": "row.trash", "method": "DELETE", "endpoint": _ROW_EP, "target": dict(target, record=record)}, line


def headline(lines):
    """What a deletion is called, or None. Not the model's sentence: it could say less."""
    if len(lines) == 1 and lines[0]["action"] == ai_row_many.ACTION:   # T2579
        return ai_row_many.headline(lines[0])
    if len(lines) == 1 and lines[0]["action"] == ai_row_shift.ACTION:   # T2580
        return ai_row_shift.headline(lines[0])
    if len(lines) == 1 and lines[0]["action"] == ai_row_move.ACTION:
        return ai_row_move.headline(lines[0])
    if not lines or any(ln["action"] != "delete" for ln in lines):
        return None
    tables = list(dict.fromkeys(ln["table"] for ln in lines))
    return "Delete %d record%s%s" % (len(lines), "" if len(lines) == 1 else "s",
                                     " from %s" % tables[0] if len(tables) == 1 else "")


def checked(current, proposal, package=False):
    """A proposal somebody POSTed: none of this module's kinds, and its file steps held to
    the records (ai_file_ops.checked). 422 with the reasons otherwise."""
    mine = sorted({o.get("kind") for o in proposal["ops"] if o.get("kind") in ASSISTANT_KINDS})
    if not mine and any(o.get("kind") == "row.create" and {"place", "beforeId"} & set(o.get("target") or {}) for o in proposal["ops"]):
        mine = ["the place of a new record"]   # T2580
    if mine:
        raise HTTPException(422, {"error": "proposal_rejected", "applied": 0, "reasons": [
            "%s is proposed only by the data assistant in the panel (Ask mode), from the records it "
            "reads as that person" % " / ".join(mine)]})
    return ai_file_ops.checked(current, proposal, package)


def refresh(current, proposal):
    """When the lock is taken: every record to delete is still there for this person and
    still has the name the card shows, every comment is as the card says and tells the same
    people (TransitionError otherwise); then the file lists."""
    from .ai_proposals import TransitionError
    reasons, placed = [], {}
    for i, op in enumerate((proposal or {}).get("ops") or []):
        if isinstance(op, dict) and op.get("kind") in ("row.create", ai_row_move.KIND) and (op.get("target") or {}).get("place"):   # T2580: a move, a new record at a place
            placed[i], why = ai_row_move.place_again(current, op)
            reasons += [why] if why else []
        if isinstance(op, dict) and op.get("kind") in COMMENT_KINDS:   # T2578
            moved = ai_comments.stale(current, op)
            reasons += [moved] if moved else []
        if isinstance(op, dict) and op.get("kind") == ai_row_many.KIND:   # T2579
            reasons += ai_row_many.stale(current, op)
        if isinstance(op, dict) and op.get("kind") == ai_row_shift.SHIFT:   # T2580
            reasons += ai_row_shift.stale(current, op)
        if not isinstance(op, dict) or op.get("kind") != "row.trash":
            continue
        t, why = op.get("target") or {}, []
        rec = ai_file_ops._record(current, {"table": t.get("tableId"), "id": t.get("rowId")}, "record", why)
        if rec is None:
            reasons.append("%s is no longer there for you" % t.get("record"))
        elif rec[5] != t.get("record"):
            reasons.append("%s is called %s now" % (t.get("record"), rec[5]))
    if reasons:
        raise TransitionError("Not applied, nothing was changed: " + "; ".join(reasons) + ".")
    if placed:
        proposal = dict(proposal, ops=[placed.get(i, op) for i, op in enumerate(proposal["ops"])])
    return ai_file_ops.refresh(current, proposal) or (proposal if placed else None)
