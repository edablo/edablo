# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/ai_row_many.py -- T2579: the data assistant changes up to 200 records at once: the
# same values, one card, one Undo. The shape of the step: proposal_row_many.py.
#
# RIGHTS are those of the person at a widget: the records are read the way the assistant
# reads (a record out of reach is "does not exist"), the fields are ones they may edit, and
# a widget of their menu must OFFER them Bulk edit -- the route judges Apply by that widget.
#
# WHAT THE CARD SAYS IS MADE HERE: how many records, their names, what they hold now. A
# record that holds the values already is left out and counted apart.
#
# NOTHING IS OVERWRITTEN IN SILENCE. When Apply takes the lock every record is read again:
# one that is gone, renamed or holds another value in one of the fields stops the whole
# (stale). Undo reads them once more (plan): the records that still hold what the step wrote
# get their earlier values back, every other one is left and named with the reason.
from collections import Counter

from fastapi import HTTPException

from . import ai_data_tools as dt
from .ai_data_tools import ToolError
from .proposal_files import number
from .proposal_row_many import INVERSE, KIND, MAX_ROWS, holds, listed, records

ACTION = "update_many"
BULK_OPS = [("allowBulkEdit", None)]
_EP = "/api/baserow/tables/{table_id}/rows/bulk-patch"
_SHOWN = 8           # names on the card before "and N more"
_WAS = 3             # different values of today per field
_NOT_UNIQUE = {"SingleSelect", "MultiSelect", "LinkToAnotherRecord", "Checkbox", "Date", "DateTime"}


def _title(f):
    return f.get("title")


def _read(current, tid, fields, titles, ids):
    """{id: row} of the records this person can read, the cells exact (row_exact)."""
    from .row_exact import exact
    from .router_baserow import get_table_data
    prim = dt._primary(fields)
    want = [f["id"] for f in fields if _title(f) in titles or (prim and f["id"] == prim["id"])]
    resp = get_table_data(table_id=str(tid), limit=len(ids), fields=",".join(want), filters="", row_id=None,
                          row_ids=",".join(str(i) for i in ids), pageId=None, widgetId=None, offset=0, count=0,
                          sort="", current=current)
    rows = exact(current, tid, fields, dt._json(resp).get("list") or [])
    return {int(r.get("id", r.get("Id"))): r for r in rows}


def _name(fields, row, rid):
    from .ai_data_write import _show
    prim = dt._primary(fields)
    return (_show(row.get(_title(prim))) if prim else "") or "#%d" % rid


def _seconds(v):
    """'1:30' -> the seconds it may mean (h:mm or m:ss, by the format of the field)."""
    p = v.strip().split(":") if isinstance(v, str) else []
    if len(p) not in (2, 3) or not all(x.replace(".", "", 1).isdigit() for x in p):
        return ()
    n = [float(x) for x in p]
    return (n[0] * 3600 + n[1] * 60, n[0] * 60 + n[1]) if len(n) == 2 else (n[0] * 3600 + n[1] * 60 + n[2],)


def _same(uidt, sent, got):
    """Does the record hold in this field what was sent?"""
    if holds(sent, got, uidt in dt.TEXT_UIDT):
        return True
    return uidt == "Duration" and isinstance(got, (int, float)) and float(got) in _seconds(sent)


def _ids(change, where, reasons):
    raw = change.get("ids")
    ids = [number(x) for x in raw] if isinstance(raw, list) else []
    if not ids or None in ids:
        reasons.append("%s: ids must be the list of the records' numbers (from edablo_search)" % where)
        return None
    ids = list(dict.fromkeys(ids))
    if len(ids) > MAX_ROWS:
        reasons.append("%s: %d records is more than %d -- propose the first %d, the rest after the person applied them"
                       % (where, len(ids), MAX_ROWS, MAX_ROWS))
        return None
    return ids


def _place(current, tid, titles, title, where, reasons):
    """(pageId, widgetId) of a widget that offers this person Bulk edit and hides none of the
    fields from them; for an owner without one, the Raw Data context. None with the reason."""
    from . import ai_record_ops
    from .baserow_rows_common import _reject_hidden_write, _require_widget_op
    from .table_reach import unrestricted

    def writable(place):
        try:
            _reject_hidden_write(current, place[0], place[1], tid, titles)
        except HTTPException as e:
            if e.status_code >= 500:
                raise
            return False
        return True
    place = ai_record_ops._place(current, tid, BULK_OPS, writable)
    if place is None and unrestricted(current):
        try:
            _require_widget_op(current, "__raw", None, ops=BULK_OPS, table_id=tid)
            place = ("__raw", None)
        except HTTPException as e:
            if e.status_code >= 500:
                raise
    if place is None:
        reasons.append("%s: you cannot change many records of %s at once in the panel (no page in your menu gives "
                       "your role Bulk edit there) -- change them with action 'update', one entry per record"
                       % (where, title))
    elif not writable(place):
        reasons.append("%s: where you have Bulk edit for %s, one of these fields is not shown to you" % (where, title))
        place = None
    return place


def _unique_reason(current, tid, fields, values, n):
    """A field that must be unique cannot get one value in several records. The route checks
    each record against the table as it is, so it would not see this one."""
    from .validate import _field_meta_fields
    if n < 2:
        return None
    meta = _field_meta_fields(tid, current.get("tenant_id")) or {}
    for f in fields:
        v = values.get(_title(f))
        if _title(f) not in values or v in (None, "", []) or f.get("uidt") in _NOT_UNIQUE:
            continue
        m = meta.get("field_%s" % str(f["id"]).replace("field_", "")) or {}
        if m.get("unique") is True or m.get("uniqueLoose") is True:
            return "field '%s' must be different in every record" % _title(f)
    return None


def _refusals(current, tid, values, rows, names):
    """{reason: [record name]} of the records whose own rules refuse the values. `values(row id)`."""
    from .ai_data_write import _validate
    out = {}
    for rid in rows:
        why = []
        _validate(current, tid, values(rid), rid, "", why)
        for w in why:
            out.setdefault(w[2:], []).append(names[rid])
    return out


def _was(uidt, title, rows):
    """What the records hold now in one field: the commonest values with their counts."""
    from .ai_data_write import _show
    c = Counter(_show(r.get(title)) for r in rows)
    top = c.most_common(_WAS)
    return {"was": [{"value": v[:120], "count": n} for v, n in top], "was_more": len(c) - len(top)}


def _dark(uidt, titles, rows, where):
    """The refusals of the fields whose present value cannot be read for sure: what they hold
    would be lost, and nobody could tell that somebody else changed it."""
    from .row_exact import unsure
    rows = list(rows)
    return ["%s: what field '%s' holds now cannot be read for sure, so the change could not be undone -- the person "
            "changes it on the record" % (where, k) for k in titles if any(unsure(uidt[k], r.get(k)) for r in rows)]


def step(current, change, where, reasons):
    """One update_many of the model -> (op, card line), or None with the reasons."""
    from .ai_data_write import _resolve_values, _validate, _will, write_shape
    from .widget_scope import ask_current
    try:
        tid, title = dt._table(current, change.get("table"))
    except ToolError as e:
        reasons.append("%s: %s" % (where, e))
        return None
    ids, fields = _ids(change, where, reasons), dt._fields(current, tid)
    values = _resolve_values(current, tid, title, fields, change.get("values"), where, reasons)
    if ids is None or values is None:
        return None
    place = _place(current, tid, list(values), title, where, reasons)
    if place is None:
        return None
    found = _read(ask_current(current), tid, fields, values, ids)
    lost = [str(i) for i in ids if i not in found]
    if lost:
        reasons.append("%s: %s record(s) %s do not exist or are outside what you may see" % (where, title, listed(lost)))
        return None
    uidt = {_title(f): f.get("uidt") for f in fields}
    dark = _dark(uidt, values, found.values(), where)
    if dark:
        reasons.extend(dark)
        return None
    _validate(current, tid, values, ids[0], where, [])   # brings the values into the shape a write takes; judged below
    todo = [i for i in ids if not all(_same(uidt[k], v, found[i].get(k)) for k, v in values.items())]
    if not todo:
        reasons.append("%s: every one of these records holds these values already -- there is nothing to change" % where)
        return None
    names = {i: _name(fields, found[i], i) for i in todo}
    why = _unique_reason(current, tid, fields, values, len(todo))
    if why:
        reasons.append("%s: %s" % (where, why))
        return None
    refused = _refusals(current, tid, lambda _rid: dict(values), todo, names)
    if refused:
        reasons.extend("%s: %s (%s)" % (where, w, listed(who)) for w, who in refused.items())
        return None
    rows = [{"id": i, "record": names[i], "before": {k: write_shape(uidt[k], found[i].get(k)) for k in values}}
            for i in todo]
    op = {"kind": KIND, "method": "POST", "endpoint": _EP, "payload": values,
          "target": {"tableId": tid, "pageId": place[0], "widgetId": place[1], "rows": rows}}
    now = [found[i] for i in todo]
    line = {"action": ACTION, "table": title, "tableId": tid, "count": len(todo), "same": len(ids) - len(todo),
            "records": [{"name": names[i], "link": dt.record_link(current, tid, i)} for i in todo[:_SHOWN]],
            "fields": [dict({"field": k, "will": _will(fields, k, v)}, **_was(uidt[k], k, now)) for k, v in values.items()]}
    return op, line


def headline(line):
    return "Change %s of %s" % (records(line["count"]), line["table"])


def _moved(row, before, uidt):
    """'Status is "Done" now' for every field that does not hold `before` any more."""
    from .ai_data_write import _show
    out = []
    for k, v in before.items():
        if not _same(uidt[k], v, row.get(k)):
            out.append("%s is %s now" % (k, '"%s"' % _show(row.get(k))[:80] if _show(row.get(k)) else "empty"))
    return "; ".join(out)


def _grouped(pairs):
    """[(record, why)] -> 'why: A, B' lines, one per reason."""
    by = {}
    for who, why in pairs:
        by.setdefault(why, []).append(who)
    return ["%s: %s" % (why, listed(who)) for why, who in by.items()]


def stale(current, op):
    """When Apply takes the lock: the reasons not to, [] when every record is as the card says."""
    from .widget_scope import ask_current
    t = op["target"]
    try:
        tid, _title_ = dt._table(current, t["tableId"])
    except ToolError:
        return ["the table is no longer there for you"]
    fields = dt._fields(current, tid)
    uidt = {_title(f): f.get("uidt") for f in fields}
    gone = [k for k in op["payload"] if k not in uidt]
    if gone:
        return ["a field of this change is no longer there for you: %s" % ", ".join(gone)]
    rows, bad = _read(ask_current(current), tid, fields, op["payload"], [r["id"] for r in t["rows"]]), []
    for r in t["rows"]:
        row = rows.get(number(r["id"]))
        if row is None:
            bad.append((r["record"], "no longer there for you"))
        elif _name(fields, row, r["id"]) != r["record"]:
            bad.append((r["record"], "called %s now" % _name(fields, row, r["id"])))
        else:
            why = _moved(row, r["before"], uidt)
            if why:
                bad.append((r["record"], why))
    return (_grouped(bad) + ["ask the assistant again for a new card"]) if bad else []


def step_of(proposal):
    """The update_many step of a stored proposal, or None."""
    ops = (proposal or {}).get("ops") or []
    return ops[0] if len(ops) == 1 and isinstance(ops[0], dict) and ops[0].get("kind") == KIND else None


def plan(current, op):
    """What an Undo of `op` would do now, read as this person: `back` = the items to write,
    `left` = [{record, why}], `already` = records that hold their earlier values, `held` =
    records that hold what the step writes (all of them: the step is in the data)."""
    t, sent = op["target"], op["payload"]
    out = {"total": len(t["rows"]), "held": 0, "already": 0, "back": [], "left": []}

    def left(r, why):
        out["left"].append({"id": r["id"], "record": r["record"], "why": why})
    try:
        tid, _t = dt._table(current, t["tableId"])
        fields = dt._fields(current, tid)
        # Without the widget boundary: a record that left the list of the page because of
        # this very change is still the person's to take back.
        rows = _read(current, tid, fields, sent, [r["id"] for r in t["rows"]])
    except (ToolError, HTTPException) as e:
        if isinstance(e, HTTPException) and e.status_code not in (403, 404):
            raise
        for r in t["rows"]:   # deny-ok: nothing is written back and every record is named
            left(r, "you can no longer open the table")
        return out
    uidt = {_title(f): f.get("uidt") for f in fields}
    hidden = [k for k in sent if k not in uidt]
    back = {}
    for r in t["rows"]:
        row = rows.get(number(r["id"]))
        if row is None:
            left(r, "no longer there for you")
        elif hidden:
            left(r, "a field of the change is no longer there for you")
        elif all(_same(uidt[k], v, row.get(k)) for k, v in sent.items()):
            out["held"] += 1
            back[r["id"]] = r
        elif not _moved(row, r["before"], uidt):
            out["already"] += 1
        else:
            left(r, "changed since: " + _changed(row, sent, uidt))
    refused = _refusals(current, tid, lambda rid: dict(back[rid]["before"]), list(back), {i: i for i in back})
    for why, who in refused.items():
        for rid in who:
            if rid in back:
                left(back.pop(rid), why)
    out["back"] = [dict(r["before"], id=r["id"]) for r in back.values()]
    return out


def _changed(row, sent, uidt):
    from .ai_data_write import _show
    return "; ".join("%s is %s now" % (k, '"%s"' % _show(row.get(k))[:80] if _show(row.get(k)) else "empty")
                     for k, v in sent.items() if not _same(uidt[k], v, row.get(k)))


__all__ = ["ACTION", "INVERSE", "KIND", "headline", "plan", "stale", "step", "step_of"]
