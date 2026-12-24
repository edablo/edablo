# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/proposal_row_move.py -- T2580: the PLACE of a record in the table's own order.
#
#   row.move     target {tableId, rowId, pageId, widgetId, record, place, was, to}, no payload
#   row.create   may carry target.place and target.beforeId: the new record is put there
#
#   place        {at: before | after, id, record} | {at: first | last}   what the card says
#   was, to      {prev, next}: the records it stands between, before and after the move
#                (null = none). `to.next` is what the panel's own move route takes.
#
# Undo: row.move_back. It goes where the record stood, asked again then (ai_row_move.plan).
# Pure rules, no database. Only the data assistant makes them (ai_record_ops.checked); the
# shape is held here for every proposal, so a malformed one is a 422. A move stands alone:
# the neighbours of a second one would be those of a table the first has changed already.
from .proposal_files import number

KIND = "row.move"
INVERSE = "row.move_back"
_KEYS = {"tableId", "rowId", "pageId", "widgetId", "record", "place", "was", "to"}
_BESIDE = ("before", "after")
_ENDS = ("first", "last")
WORDS = {"before": "above %s", "after": "below %s", "first": "to the top", "last": "to the bottom"}
ALONE = "moving a record to another place never goes together with other changes -- propose it alone"


def _text(v):
    return isinstance(v, str) and bool(v.strip())


def place_reason(p):
    """Why `p` is not a place, or None."""
    if not isinstance(p, dict) or not isinstance(p.get("at"), str) or p["at"] not in _BESIDE + _ENDS:
        return "target.place is {at: before | after, id, record} or {at: first | last}"
    if set(p) != ({"at", "id", "record"} if p["at"] in _BESIDE else {"at"}):
        return "target.place has other keys than its kind"
    if p["at"] in _BESIDE and (number(p["id"]) is None or not _text(p["record"])):
        return "target.place needs the id and the name of the record it is beside"
    return None


def _between(v):
    return isinstance(v, dict) and set(v) == {"prev", "next"} and all(x is None or number(x) is not None for x in v.values())


def check(target, payload, where):
    """validate_op's question for row.move: OpError (a 422) with the reason."""
    from .proposal import OpError
    extra, why = sorted(str(k) for k in set(target) - _KEYS), None
    if extra:
        why = "unknown target key(s) %s" % ", ".join(extra)
    elif payload:
        why = "takes no payload -- the target says where the record goes"
    elif number(target.get("tableId")) is None or number(target.get("rowId")) is None:
        why = "needs target.tableId and target.rowId (numbers)"
    elif any(target.get(k) is not None and not isinstance(target[k], str) for k in ("pageId", "widgetId")):
        why = "target.pageId and target.widgetId must be text"
    elif not _text(target.get("record")):
        why = "needs target.record, the name of the record it moves"
    elif not _between(target.get("was")) or not _between(target.get("to")):
        why = "target.was and target.to are {prev, next}, record ids or null"
    else:
        why = place_reason(target.get("place"))
    if why:
        raise OpError("%s: %s: %s" % (where, KIND, why))


def check_create(target, where):
    """The place of a new record, when it has one."""
    from .proposal import OpError
    why = place_reason(target["place"]) if "place" in target else None
    if not why and target.get("beforeId") is not None and number(target["beforeId"]) is None:
        why = "target.beforeId must be a record id (a number)"
    if why:
        raise OpError("%s: row.create: %s" % (where, why))


def alone(ops):
    from .proposal import OpError
    if len(ops) > 1 and any(o["kind"] == KIND for o in ops):
        raise OpError("proposal: " + ALONE)


def words(place):
    """'above "B02"', 'to the top'."""
    w = WORDS[place["at"]]
    return w % ('"%s"' % place["record"]) if "%s" in w else w


def inverse_reason(inv, op):
    """Why `inv` is not the inverse of the move `op`, or None (the table is checked by the caller)."""
    t = op.get("target") or {}
    if number(inv.get("rowId")) is None or number(inv.get("rowId")) != number(t.get("rowId")):
        return "rowId %r is not the record the op moved" % inv.get("rowId")
    if any((inv.get(k) or None) != (t.get(k) or None) for k in ("pageId", "widgetId")):
        return "pageId/widgetId differ from the op's"
    return None


def fill_inverse(d, op, proposal_id):
    """Where it goes back to is never the client's word: the plan is made from the stored step."""
    d["record"], d["proposalId"] = op["target"].get("record"), proposal_id


def op_key(tid, op):
    """One record has one place: a newer card for it replaces the older."""
    rid = number((op.get("target") or {}).get("rowId"))
    return (KIND, tid, str(rid)) if tid and rid else None


def describe(op, table):
    t = op.get("target") or {}
    where = words(t["place"]) if t.get("place") else "to another place"
    return {"icon": "row", "text": "%s → record \"%s\" moves %s" % (table, t.get("record"), where)}
