# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/ai_row_shift.py -- T2580: the data assistant moves a record in time TOGETHER with
# the records that depend on it, the way a Timeline does when its bar is dragged. The shape
# of the step (row.shift, a sibling of row.update_many): proposal_row_many.py.
#
# WHICH records move is decided by the panel's own rule (router_timeline.plan_shift) with the
# settings of a Timeline in the person's menu: its date fields, its Dependencies field, its
# cascade mode, and dragging switched on for them. No such Timeline = no such action; the
# dates are then changed as any other value.
#
# THE CARD LISTS EVERY RECORD THAT MOVES, with its old and new dates, and Apply writes exactly
# those: one request of the panel's bulk edit, whole or not at all, not a second calculation.
# When Apply takes the lock the plan is made once more (stale): another answer stops it.
from fastapi import HTTPException

from . import ai_data_tools as dt
from . import ai_file_ops, ai_row_many
from .proposal_files import number
from .proposal_row_many import MAX_ROWS, SHIFT, listed
from .router_timeline import MAX_DAYS, dependents_closure, plan_shift, shift_ymd, successors_of

ACTION = "shift"
_EP = "/api/baserow/tables/{table_id}/rows/bulk-patch"
_DRAG = [("allowDragEdit", None)]


def _timelines(w):
    """(settings, view id) of every Timeline view of a widget."""
    from .pdf_common import widget_config
    from .pdf_scope import widget_views
    views = widget_views(w)
    if views:
        return [(v.get("typeConfig") if isinstance(v.get("typeConfig"), dict) else {}, v.get("viewId"))
                for v in views if str(v.get("type") or "").lower() == "timeline"]
    return [(widget_config(w), None)] if str(w.get("type") or "").lower() == "timeline" else []


def _rule(fields, cfg):
    """{start, end, depends, mode} of a Timeline that carries dependent records along, or None.
    A field this person does not see is not there."""
    by_id = {str(f["id"]).replace("field_", ""): f for f in fields}

    def field(key):
        return by_id.get(str(cfg.get(key) or "").replace("field_", ""))
    start, end, depends = field("startFieldId"), field("endFieldId"), field("dependsFieldId")
    if not start or not depends or cfg.get("cascadeMode") not in ("push", "rigid"):
        return None
    if start.get("uidt") in dt.READ_ONLY_UIDT:
        return None
    end = None if end is None or end.get("uidt") in dt.READ_ONLY_UIDT else end["title"]
    return {"start": start["title"], "end": end, "depends": depends["title"], "mode": cfg["cascadeMode"]}


def _place(current, tid, fields):
    """((pageId, widgetId), rule) of a Timeline of this table in the person's menu whose bars
    they may drag, or None. Its bulk edit gate and hidden fields are asked too: Apply goes
    through that widget."""
    from .ai_data_write import widget_context
    from .baserow_rows_common import _reject_hidden_write, _require_widget_op
    from .permissions import _widget_table_id, widget_op_allowed
    rules = {}

    def offers(w):
        if str(_widget_table_id(w)) != str(tid):
            return False
        for cfg, view_id in _timelines(w):
            rule = _rule(fields, cfg) if cfg.get("allowDragEdit") is not False else None
            if rule and widget_op_allowed(current, w, "allowDragEdit", None, view_id):
                rules[str(w.get("id") or w.get("widgetId") or w.get("i"))] = rule
                return True
        return False

    def writable(place):
        try:
            _require_widget_op(current, *place, ops=ai_row_many.BULK_OPS, table_id=tid)
            _reject_hidden_write(current, place[0], place[1], tid, [t for t in (rules[place[1]]["start"], rules[place[1]]["end"]) if t])
        except HTTPException as e:
            if e.status_code >= 500:
                raise
            return False
        return True
    place = widget_context(current, tid, _DRAG, offers, writable)
    return (place, rules[place[1]]) if place and writable(place) else None


def _days(v, where, reasons):
    n = int(v) if isinstance(v, (int, str)) and not isinstance(v, bool) and str(v).strip().lstrip("+-").isdecimal() else None
    if not n:
        reasons.append("%s: days must be a whole number of days, not 0: positive = later, negative = earlier" % where)
        return None
    if abs(n) > MAX_DAYS:
        reasons.append("%s: at most %d days" % (where, MAX_DAYS))
        return None
    return n


def _chain(current, tid, place, rule, rid, days):
    """(ids that move after the record, dependents without a date, dependents that stay because
    a move to an earlier day carries nobody along)."""
    from .router_timeline import _all_rows
    rows = _all_rows(tid, place[0], place[1], current)
    every = dependents_closure(successors_of(rows, rule["depends"]), rid)
    moved = [s["rowId"] for s in plan_shift(rows, rid, days, rule["mode"], rule["start"], rule["end"], rule["depends"])]
    stays = rule["mode"] == "push" and days < 0
    return moved, 0 if stays else len(every) - len(moved), len(every) if stays else 0


def _plan(current, rec, days, where, reasons):
    """Everything about one shift: {place, rows, names, undated, stay}, or None with the reasons."""
    from .ai_data_write import _resolve_values
    from .widget_scope import ask_current
    tid, title, _f, _row, rid, record = rec
    fields = dt._fields(current, tid)
    got = _place(current, tid, fields)
    if got is None:
        reasons.append("%s: %s has no Timeline in this person's menu that moves dependent records along (Dependencies field "
                       "and cascade set, dragging allowed for them). Change the dates with action 'update'; read the "
                       "records that depend on it first and ask whether they move too" % (where, title))
        return None
    place, rule = got
    keys = [k for k in (rule["start"], rule["end"]) if k]
    if _resolve_values(current, tid, title, fields, dict.fromkeys(keys, ""), where, reasons) is None:
        return None
    moved, undated, stay = _chain(current, tid, place, rule, rid, days)
    ids = [rid] + moved
    if len(ids) > MAX_ROWS:
        reasons.append("%s: %d records would move, more than %d -- the person moves the bar on the Timeline" % (where, len(ids), MAX_ROWS))
        return None
    found = ai_row_many._read(ask_current(current), tid, fields, keys, ids)
    if any(i not in found for i in ids):
        reasons.append("%s: records depend on this one that you cannot read in this chat, so the card could not list them "
                       "-- the person moves the bar on the Timeline" % where)
        return None
    rows = []
    for i in ids:
        before = {k: found[i].get(k) for k in keys if found[i].get(k) not in (None, "")}
        after = {k: shift_ymd(v, days) for k, v in before.items()}
        if rule["start"] not in before or None in after.values():
            reasons.append("%s: %s has no start date that can be moved" % (where, record if i == rid else "a record that depends on it"))
            return None
        rows.append({"id": i, "record": ai_row_many._name(fields, found[i], i), "before": before, "after": after})
    by_id = {r["id"]: r for r in rows}
    refused = ai_row_many._refusals(current, tid, lambda i: dict(by_id[i]["after"]), ids, {i: by_id[i]["record"] for i in ids})
    if refused:
        reasons.extend("%s: %s (%s)" % (where, w, listed(who)) for w, who in refused.items())
        return None
    return {"place": place, "rows": rows, "undated": undated, "stay": stay}


def _day(v):
    return str(v)[:16].replace("T", " ")


def step(current, change, where, reasons):
    """One shift of the model -> (op, card line), or None with the reasons."""
    if change.get("values"):
        reasons.append("%s: shift takes days, no values" % where)
        return None
    days = _days(change.get("days"), where, reasons)
    rec = ai_file_ops._record(current, change, where, reasons)
    got = _plan(current, rec, days, where, reasons) if rec and days else None
    if got is None:
        return None
    tid, title, rid, rows = rec[0], rec[1], rec[4], got["rows"]
    op = {"kind": SHIFT, "method": "POST", "endpoint": _EP,
          "target": {"tableId": tid, "pageId": got["place"][0], "widgetId": got["place"][1], "rowId": rid, "days": days, "rows": rows}}
    line = {"action": ACTION, "table": title, "tableId": tid, "rowId": rid, "record": rows[0]["record"], "days": days,
            "link": dt.record_link(current, tid, rid), "count": len(rows), "undated": got["undated"], "stay": got["stay"],
            "records": [{"name": r["record"], "link": dt.record_link(current, tid, r["id"]),
                         "dates": [{"field": k, "was": _day(v), "will": _day(r["after"][k])} for k, v in r["before"].items()]}
                        for r in rows]}
    return op, line


def headline(line):
    n = abs(line["days"])
    more = line["count"] - 1
    return "Move %s %d day%s %s%s" % (line["record"], n, "" if n == 1 else "s", "later" if line["days"] > 0 else "earlier",
                                     "" if not more else " with %d dependent record%s" % (more, "" if more == 1 else "s"))


def stale(current, op):
    """When Apply takes the lock: the reasons not to, [] when the same records move by the same dates."""
    t, reasons = op["target"], []
    rec = ai_file_ops._record(current, {"table": t["tableId"], "id": t["rowId"]}, "this change", reasons)
    got = _plan(current, rec, number(t["days"]) if t["days"] > 0 else t["days"], "this change", reasons) if rec else None
    if got is None:
        return reasons
    now, then = {r["id"]: r for r in got["rows"]}, {r["id"]: r for r in t["rows"]}
    if now == then and tuple(got["place"]) == (t.get("pageId"), t.get("widgetId")):
        return []
    who = [r["record"] for i, r in then.items() if now.get(i) != r]
    new = [r["record"] for i, r in now.items() if i not in then]
    return ([*(["changed since the card was made: " + listed(who)] if who else []),
             *(["these depend on it now too: " + listed(new)] if new else [])]
            or ["the Timeline it was planned with was changed"]) + ["ask the assistant again for a new card"]
