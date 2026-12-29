# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/proposal_row_ops.py -- T2577: the record ops whose target says it all:
#   row.duplicate   a copy of one record, made by the panel's own duplicate route
#   row.trash       one record goes to the trash. NOT called row.delete: that is the name
#                   of the INVERSE of a create, which takes a record back that is still as
#                   the proposal left it. This one deletes what a person typed.
#
# Both are made by the data assistant's own executor only (ai_record_ops), never taken
# from a proposal somebody POSTs. The shape is held here for every proposal all the same,
# so a malformed one is a 422 before anything reads it.
#
# A deletion stands alone: every step of its proposal is a row.trash, at most MAX_TRASH of
# them, no record twice, risk `high`. Each names its record (target.record), which is what
# the red card lists and what the server compares again when Apply is clicked.
from . import proposal_comments, proposal_row_many, proposal_row_move
from .proposal_files import number

ASSISTANT_KINDS = ("row.duplicate", "row.trash", proposal_row_move.KIND) + proposal_row_many.KINDS + proposal_comments.KINDS
MAX_TRASH = 20
PLACE_KEYS = {"place", "beforeId"}   # T2580: only a new record and a moved one have a place
_KEYS = {"row.duplicate": {"tableId", "rowId", "pageId", "widgetId"},
         "row.trash": {"tableId", "rowId", "pageId", "widgetId", "record"}}


def check_ids(kind, target, where):
    """T2693: a row.update's table and record id become part of the request path.
    T2719: so does every other id of a target; none may hold a path separator."""
    from .proposal import OpError
    for key, value in target.items():
        if str(key).endswith("Id") and isinstance(value, str) and ("/" in value or "\\" in value or value in (".", "..")):
            raise OpError("%s: target.%s is not an id" % (where, key))
    if kind != "row.update":
        return
    from .proposal_files import number
    for key in ("tableId", "rowId"):
        value = target.get(key)
        if value is not None and number(value) is None and not str(value).startswith(("$table:", "$row:")):
            raise OpError("%s: target.%s must be a positive number" % (where, key))


def check(kind, target, payload, where):
    """validate_op's question for ASSISTANT_KINDS, and the place of a new record: OpError (a 422)."""
    from .proposal import OpError
    if kind not in ("row.create", proposal_row_move.KIND) and PLACE_KEYS & set(target):
        raise OpError("%s: %s has no place in the order: target.%s is for row.create and row.move"
                      % (where, kind, " / ".join(sorted(PLACE_KEYS & set(target)))))
    if kind == "row.create":   # T2580
        return proposal_row_move.check_create(target, where)
    if kind in proposal_comments.KINDS:   # T2578
        return proposal_comments.check(kind, target, payload, where)
    if kind in proposal_row_many.KINDS:   # T2579, T2580
        return proposal_row_many.check(target, payload, where, kind)
    if kind == proposal_row_move.KIND:   # T2580
        return proposal_row_move.check(target, payload, where)
    if payload:
        raise OpError("%s: %s takes no payload -- the target names the record" % (where, kind))
    extra = sorted(str(k) for k in set(target) - _KEYS[kind])
    if extra:
        raise OpError("%s: %s: unknown target key(s) %s" % (where, kind, ", ".join(extra)))
    if number(target.get("tableId")) is None or number(target.get("rowId")) is None:
        raise OpError("%s: %s needs target.tableId and target.rowId (numbers)" % (where, kind))
    for k in ("pageId", "widgetId"):
        if target.get(k) is not None and not isinstance(target[k], str):
            raise OpError("%s: %s: target.%s must be text" % (where, kind, k))
    if kind == "row.trash" and not (isinstance(target.get("record"), str) and target["record"].strip()):
        raise OpError("%s: row.trash needs target.record, the name of the record it deletes" % where)


def deletes(ops):
    """Is this a proposal that deletes records? OpError when it does and is not only that."""
    from .proposal import OpError
    proposal_comments.alone(ops)   # T2578
    proposal_row_many.alone(ops)   # T2579
    proposal_row_move.alone(ops)   # T2580
    gone = [op["target"] for op in ops if op["kind"] == "row.trash"]
    if not gone:
        return False
    if len(gone) != len(ops):
        raise OpError("proposal: deleting records never goes together with other changes -- "
                      "propose the deletion alone")
    if len(gone) > MAX_TRASH:
        raise OpError("proposal: %d records to delete is more than %d" % (len(gone), MAX_TRASH))
    if len({(number(t["tableId"]), number(t["rowId"])) for t in gone}) != len(gone):
        raise OpError("proposal: a record to delete is named twice")
    return True


def field_reasons(ctx, o):
    """Role boundary on the FIELDS a row.update / row.create writes."""
    from .proposal import _fid
    if not isinstance(o.payload, dict):
        return []
    out = []
    by_title = {f.get("title") or f.get("name"): fid for fid, f in o.fields.items()}
    for key in o.payload:
        if str(key).startswith("__"):
            continue
        fid = _fid(key)
        known = (fid in o.fields) if fid is not None else (key in by_title)
        if not known:
            out.append("%s: field %r is not visible to this user in table %d" % (o.where, key, o.tid))
    return out
