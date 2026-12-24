# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/ai_row_move.py -- T2580: the data assistant moves a record to another place in the
# table's own order, and puts a new record at a place. The shape: proposal_row_move.py.
#
# RIGHTS are those of the person at a widget. Moving needs a list in their menu with Manual
# order in the table's own order (manual_order_gate.require_move, the gate of the drag); an
# owner without one gets the Raw Data context. Inserting needs what adding needs, no more.
#
# THE PLACE is worked out among the records this person can read (the row boundary of the
# assistant): the ones it stands between, never a record they do not see. It is worked out
# again when Apply takes the lock (place_again), so a record added beside it meanwhile does
# not matter. Gone or renamed = nothing is moved.
#
# UNDO (plan) asks a third time. The record still stands where the step put it when one of
# its two neighbours is still beside it; otherwise somebody moved it since and it stays.
from fastapi import HTTPException

from . import ai_data_tools as dt
from . import ai_file_ops
from .proposal_row_move import KIND, words

ACTION = "move"
_EP = "/api/baserow/tables/{table_id}/rows/{row_id}/move"
_OPS = [("manualOrder", None)]
_ASKED = ("before", "after", "place")


def _ordered(current, tid):
    """The ids of the records this person can read here, in the table's own order."""
    from .baserow_client import _pg
    from .row_scope import row_scope_ids
    from .widget_scope import ask_current
    scope = row_scope_ids(int(tid), ask_current(current))
    conn = _pg()
    try:
        cur = conn.cursor()
        cur.execute('SELECT id FROM "database_table_%d" WHERE NOT trashed ORDER BY "order" ASC, id ASC' % int(tid))
        return [r[0] for r in cur.fetchall() if scope is None or r[0] in scope]
    finally:
        conn.close()


def _slot(ids, rid, place):
    """{prev, next} of `place` with the record itself taken out, or None: no such neighbour."""
    rest = [i for i in ids if i != rid]
    if place["at"] in ("first", "last"):
        k = 0 if place["at"] == "first" else len(rest)
    elif int(place["id"]) not in rest:
        return None
    else:
        k = rest.index(int(place["id"])) + (place["at"] == "after")
    return {"prev": rest[k - 1] if k else None, "next": rest[k] if k < len(rest) else None}


def _between_twins(tid, slot):
    """Records made in the same moment get ONE order value. Nothing can be put between two of
    them: the table would put it in front of both. True when `slot` is such a gap."""
    from .baserow_client import _pg
    if None in (slot["prev"], slot["next"]):
        return False
    conn = _pg()
    try:
        cur = conn.cursor()
        cur.execute('SELECT COUNT(DISTINCT "order") FROM "database_table_%d" WHERE id IN (%%s, %%s)' % int(tid), (slot["prev"], slot["next"]))
        return cur.fetchone()[0] == 1
    finally:
        conn.close()


_TWINS = ("%s and the record next to that place were added in the same moment and share one position, so nothing can stand "
          "between them. Take another place, or drag one of the two to another place in the list first")


def _stands(ids, rid):
    k = ids.index(rid)
    return {"prev": ids[k - 1] if k else None, "next": ids[k + 1] if k + 1 < len(ids) else None}


def asks(change):
    return any(change.get(k) not in (None, "") for k in _ASKED)


def place_of(current, tid, change, where, reasons):
    """The place the model named, with the name of the record beside it, or None with the reason."""
    given = [k for k in _ASKED if change.get(k) not in (None, "")]
    if len(given) != 1:
        reasons.append("%s: say one place: before:<record id>, after:<record id> or place:'first' | 'last'" % where)
        return None
    if given[0] == "place":
        at = change["place"].strip().lower() if isinstance(change["place"], str) else ""
        if at not in ("first", "last"):
            reasons.append("%s: place is 'first' or 'last'; beside a record it is before:<record id> or after:<record id>" % where)
            return None
        return {"at": at}
    rec = ai_file_ops._record(current, {"table": tid, "id": change[given[0]]}, "%s %s" % (where, given[0]), reasons)
    return {"at": given[0], "id": rec[4], "record": rec[5]} if rec else None


def new_at(current, tid, change, where, reasons):
    """(place, the record it is put in front of) for a new record, or None with the reason."""
    place = place_of(current, tid, change, where, reasons)
    slot = _slot(_ordered(current, tid), None, place) if place else None
    if place and slot is None:
        reasons.append("%s: the record beside it is not there for you" % where)
    elif place and _between_twins(tid, slot):
        reasons.append("%s: %s" % (where, _TWINS % place["record"]))
        return None
    return (place, slot["next"]) if slot else None


def card_place(current, tid, place):
    return dict(place, link=dt.record_link(current, tid, place["id"])) if "id" in place else dict(place)


def _context(current, tid):
    """(pageId, widgetId) where this person may drag a record of the table, or None."""
    from .ai_data_write import widget_context
    from .ai_record_ops import raw_context
    from .manual_order_gate import _offered, require_move
    from .permissions import _widget_table_id

    def may(place, gate):
        try:
            gate(current, place[0], place[1])
        except HTTPException as e:
            if e.status_code >= 500:
                raise
            return False
        return True

    def movable(place):
        return may(place, lambda c, p, w: require_move(c, p, w, tid))
    place = widget_context(current, tid, _OPS, lambda w: str(_widget_table_id(w)) == str(tid) and _offered(current, w, "native"), movable)
    if place and movable(place):
        return place
    return raw_context(current, tid, _OPS)


def step(current, change, where, reasons):
    """One move of the model -> (op, card line), or None with the reasons."""
    if change.get("values"):
        reasons.append("%s: move takes no values -- propose them as an update of their own" % where)
        return None
    rec = ai_file_ops._record(current, change, where, reasons)
    place = place_of(current, rec[0], change, where, reasons) if rec else None
    if place is None:
        return None
    tid, title, fields, _row, rid, record = rec
    if place.get("id") == rid:
        reasons.append("%s: a record cannot stand beside itself" % where)
        return None
    ctx = _context(current, tid)
    if ctx is None:
        reasons.append("%s: you cannot move records of %s in the panel (no list in your menu lets your role put them in "
                       "the table's own order by hand)" % (where, title))
        return None
    ids = _ordered(current, tid)
    to = _slot(ids, rid, place)
    if rid not in ids or to is None:
        reasons.append("%s: the record is not there for you" % where)
        return None
    was = _stands(ids, rid)
    if was == to:
        reasons.append("%s: %s stands there already -- there is nothing to move" % (where, record))
        return None
    if _between_twins(tid, to):
        reasons.append("%s: %s" % (where, _TWINS % place["record"]))
        return None
    from .ai_row_many import _name, _read
    from .widget_scope import ask_current
    above = _read(ask_current(current), tid, fields, [], [was["prev"]]).get(was["prev"]) if was["prev"] else None
    op = {"kind": KIND, "method": "PATCH", "endpoint": _EP,
          "target": {"tableId": tid, "rowId": rid, "pageId": ctx[0], "widgetId": ctx[1], "record": record,
                     "place": place, "was": was, "to": to}}
    line = {"action": ACTION, "table": title, "tableId": tid, "rowId": rid, "record": record,
            "link": dt.record_link(current, tid, rid), "fields": [], "place": card_place(current, tid, place),
            "below": _name(fields, above, was["prev"]) if above else None}
    return op, line


def headline(line):
    return "Move %s %s" % (line["record"], words(line["place"]))


def place_again(current, op):
    """When Apply takes the lock: (the step with its place as it is NOW, None) or (None, why not)."""
    t, why = op["target"], []
    place, tid = t["place"], t["tableId"]
    named = [(t["rowId"], t["record"])] if op["kind"] == KIND else []
    named += [(place["id"], place["record"])] if "id" in place else []
    for rid, name in named:
        bad = []
        rec = ai_file_ops._record(current, {"table": tid, "id": rid}, "record", bad)
        if rec is None:
            why.append("%s is no longer there for you" % name)
        elif rec[5] != name:
            why.append("%s is called %s now" % (name, rec[5]))
    if why:
        return None, "; ".join(why)
    ids, rid = _ordered(current, tid), int(t["rowId"]) if op["kind"] == KIND else None
    slot = _slot(ids, rid, place)
    if slot is None or (rid is not None and rid not in ids):
        return None, "a record of this change is no longer there for you"
    was = _stands(ids, rid) if rid is not None else None
    if was == slot:
        return None, "%s stands there already" % t["record"]
    if _between_twins(tid, slot):
        return None, _TWINS % place["record"]
    if rid is None:
        return dict(op, target=dict(t, beforeId=slot["next"])), None
    return dict(op, target=dict(t, was=was, to=slot)), None


def step_of(proposal):
    """The move of a stored proposal, or None."""
    ops = (proposal or {}).get("ops") or []
    return ops[0] if len(ops) == 1 and isinstance(ops[0], dict) and ops[0].get("kind") == KIND else None


def plan(current, op):
    """What an Undo of `op` would do now, read as this person: {beforeId: put it in front of
    this record (None = last), held: it stands where the step put it, already: it stands
    where it was, why: the reason it stays}."""
    t = op["target"]
    out = {"beforeId": None, "held": False, "already": False, "why": None}
    try:
        tid, _title = dt._table(current, t["tableId"])
        ids = _ordered(current, tid)
    except (dt.ToolError, HTTPException) as e:
        if isinstance(e, HTTPException) and e.status_code not in (403, 404):
            raise
        return dict(out, why="you can no longer open the table")   # deny-ok: nothing is moved
    rid, was, to = int(t["rowId"]), t["was"], t["to"]
    if rid not in ids:
        return dict(out, why="%s is no longer there for you" % t["record"])
    now = _stands(ids, rid)
    if now == was:
        return dict(out, already=True)
    if now["prev"] != to["prev"] and now["next"] != to["next"]:
        return dict(out, why="%s was moved again since" % t["record"])
    out["held"] = True
    if was["next"] in ids:
        return dict(out, beforeId=was["next"])
    if was["prev"] in ids:
        return dict(out, beforeId=_slot(ids, rid, {"at": "after", "id": was["prev"]})["next"])
    if was["prev"] is None:
        return dict(out, beforeId=_slot(ids, rid, {"at": "first"})["next"])
    if was["next"] is None:
        return out
    return dict(out, why="the records %s stood between are gone" % t["record"])
