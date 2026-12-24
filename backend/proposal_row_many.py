# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/proposal_row_many.py -- T2579: row.update_many, the SAME values written into up to
# 200 records of one table as one step on one card. Undo: row.patch_many.
#
#   target   {tableId, pageId, widgetId, rows: [{id, record, before: {field: value}}]}
#   payload  {field: value}           -- one set of values, for every record
#
# T2580: row.shift is its sibling: a record moved in time with the ones that depend on it.
# Every record has its OWN values, so they stand with the record and there is no payload:
#
#   target   {tableId, pageId, widgetId, rowId, days, rows: [{id, record, before, after}]}
#
# Pure rules, no database (ai_row_many reads the records). The data assistant is the only
# one who makes this kind (ai_record_ops.checked refuses it from anybody else); the shape is
# held here for every proposal all the same, so a malformed one is a 422.
#
# The step stands alone: "N records" on the card is then the whole of what Apply does. The
# write is ONE request of the panel's own bulk edit, whole or not at all (at most 200
# records are one batch there), and it notifies nobody.
import re

from .proposal_files import number

KIND = "row.update_many"
SHIFT = "row.shift"   # T2580
KINDS = (KIND, SHIFT)
INVERSE = "row.patch_many"
MAX_ROWS = 200       # router_baserow_write._BR_BATCH_MAX: one batch, so all or nothing
_KEYS = {"tableId", "pageId", "widgetId", "rows"}
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}(T[0-9:.+Z-]*)?$")
ALONE = ("changing many records at once never goes together with other changes -- propose it alone, "
         "the rest after it")


def values_of(op, r):
    """What the step writes into the record `r` of its target.rows."""
    return r["after"] if op["kind"] == SHIFT else op["payload"]


def _dates_reason(r):
    """T2580: the dates of one record of a shift: the same fields before and after, all text."""
    a, b = r.get("after"), r.get("before")
    if not isinstance(a, dict) or not a or not isinstance(b, dict) or set(a) != set(b):
        return "each of target.rows needs the same fields before and after"
    if not all(isinstance(v, str) and _DATE.match(v) for v in (*a.values(), *b.values())):
        return "the values of a shift are dates"
    return "may not write id or order" if {str(k).strip().lower() for k in a} & {"id", "order", ""} else None


def _row_reason(r, keys, seen):
    want = {"id", "record", "before"} | ({"after"} if keys is None else set())
    if not isinstance(r, dict) or set(r) != want:
        return "each of target.rows is {%s}" % ", ".join(sorted(want))
    if keys is None:
        why = _dates_reason(r)
        if why:
            return why
        keys = set(r["after"])
    rid = number(r["id"])
    if rid is None:
        return "each of target.rows needs the id of a record (a number)"
    if rid in seen:
        return "record %d is named twice" % rid
    seen.add(rid)
    if not (isinstance(r["record"], str) and r["record"].strip()):
        return "each of target.rows needs the name of its record"
    if not isinstance(r["before"], dict) or set(r["before"]) != keys:
        return "the values before of record %d are not those of the fields it changes" % rid
    return None


def _shift_reason(target, payload):
    """T2580: what only a shift carries."""
    days, rows = target.get("days"), target.get("rows")
    if payload:
        return "takes no payload -- every record has its own dates"
    if isinstance(days, bool) or not isinstance(days, int) or not days:
        return "needs target.days, a whole number that is not 0"
    if number(target.get("rowId")) is None or number(target["rowId"]) not in [number(r.get("id")) for r in rows if isinstance(r, dict)]:
        return "needs target.rowId, the record that is moved, among target.rows"
    return None


def check(target, payload, where, kind=KIND):
    """validate_op's question for both kinds: OpError (a 422) with the reason."""
    from .proposal import OpError
    shift = kind == SHIFT
    extra = sorted(str(k) for k in set(target) - (_KEYS | {"rowId", "days"} if shift else _KEYS))
    rows, why = target.get("rows"), None
    if extra:
        why = "unknown target key(s) %s" % ", ".join(extra)
    elif number(target.get("tableId")) is None:
        why = "needs target.tableId (a number)"
    elif any(target.get(k) is not None and not isinstance(target[k], str) for k in ("pageId", "widgetId")):
        why = "target.pageId and target.widgetId must be text"
    elif not shift and (not isinstance(payload, dict) or not payload or not all(isinstance(k, str) and k.strip() for k in payload)):
        why = "needs a payload {field: value}"
    elif not shift and {k.strip().lower() for k in payload} & {"id", "order"}:
        why = "may not write id or order"
    elif not isinstance(rows, list) or not rows:
        why = "needs target.rows, the records it changes"
    elif len(rows) > MAX_ROWS:
        why = "%d records is more than %d" % (len(rows), MAX_ROWS)
    else:
        seen = set()
        why = next((x for x in (_row_reason(r, None if shift else set(payload), seen) for r in rows) if x), None)
        why = why or (_shift_reason(target, payload) if shift else None)
    if why:
        raise OpError("%s: %s: %s" % (where, kind, why))


def alone(ops):
    from .proposal import OpError
    if len(ops) > 1 and any(o["kind"] in KINDS for o in ops):
        raise OpError("proposal: " + ALONE)


def records(n):
    return "%d record%s" % (n, "" if n == 1 else "s")


def listed(names, top=10):
    """'A, B, C and 7 more'."""
    return ", ".join(names[:top]) + (" and %d more" % (len(names) - top) if len(names) > top else "")


# ---- Undo ------------------------------------------------------------------------------
def inverse_reason(inv, op):
    """Why `inv` is not the inverse of the step `op`, or None (the table is checked by the caller)."""
    t = op.get("target") or {}
    for k in ("pageId", "widgetId"):
        if (inv.get(k) or None) != (t.get(k) or None):
            return "pageId/widgetId differ from the op's"
    return None


def fill_inverse(d, op, proposal_id):
    """What the Undo writes back is the server's own: the values of the step, which it read
    itself and compared with the records again under the lock (ai_row_many.stale)."""
    d["rows"] = [{"id": r["id"], "record": r["record"], "restore": r["before"], **({"applied": r["after"]} if op["kind"] == SHIFT else {})}
                 for r in op["target"]["rows"]]
    d["applied"] = dict(op.get("payload") or {})
    d["proposalId"] = proposal_id


def op_key(tid, op):
    if op.get("kind") == SHIFT:   # T2580: one record is moved; a newer card for it replaces the older
        rid = number((op.get("target") or {}).get("rowId"))
        return (SHIFT, tid, str(rid)) if tid and rid else None
    ids = sorted(str(r.get("id")) for r in (op.get("target") or {}).get("rows") or [] if isinstance(r, dict))
    p = op.get("payload")
    if not tid or not ids or not isinstance(p, dict):
        return None
    return (KIND, tid, tuple(sorted(str(k) for k in p)), tuple(ids))


# ---- does a record hold a value? -------------------------------------------------------
def _empty(v):
    return v is None or v == "" or v == [] or v == {}


def _number(v):
    from decimal import Decimal, InvalidOperation
    if isinstance(v, bool) or not isinstance(v, (int, float, str)):
        return None
    try:
        d = Decimal(str(v).strip())
    except InvalidOperation:
        return None
    return d if d.is_finite() else None


def _moment(v):
    from datetime import datetime, timezone
    if not isinstance(v, str) or len(v.strip()) < 10:
        return None
    try:
        d = datetime.fromisoformat(v.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _is_item(sent, got):
    """One option / linked record / person: `sent` by its id, its name or {id}."""
    gid, name = (got.get("id"), got.get("value", got.get("name"))) if isinstance(got, dict) else (got, got)
    if isinstance(sent, dict):
        if sent.get("id") is None:
            return sent.get("value") is not None and sent["value"] == name
        sent = sent["id"]
    if isinstance(sent, str):
        return sent == name or sent.strip() == str(name or "") or sent.strip() == str(gid)
    return not isinstance(sent, bool) and sent == gid


def holds(sent, got, text=False):
    """Is `got`, a value as the record route READS it, the value `sent` in a write? `text` =
    a text field, compared to the letter ("007" is not "7" there)."""
    if isinstance(sent, bool) or isinstance(got, bool):
        return bool(sent) == bool(got) and not isinstance(sent, (list, dict, str))
    if _empty(sent) or _empty(got):
        return _empty(sent) and _empty(got)
    if isinstance(got, list) or isinstance(sent, list):
        s, g = sent if isinstance(sent, list) else [sent], list(got) if isinstance(got, list) else [got]
        if len(s) != len(g):
            return False
        for x in s:
            hit = next((i for i, y in enumerate(g) if _is_item(x, y)), None)
            if hit is None:
                return False
            g.pop(hit)
        return True
    if isinstance(got, dict) or isinstance(sent, dict):
        return _is_item(sent, got)
    if str(sent) == str(got):
        return True
    if text:
        return False
    a, b = _number(sent), _number(got)
    if a is not None and b is not None:
        return a == b
    a, b = _moment(sent), _moment(got)
    return a is not None and a == b


def describe(op, table, cells):
    """The line of the review page, with every record under it."""
    rows = (op.get("target") or {}).get("rows") or []
    if op.get("kind") == SHIFT:   # T2580
        return {"icon": "row", "text": "%s → %s moved by %s day(s)" % (table, records(len(rows)), op["target"].get("days")),
                "details": ["%s: %s" % (r.get("record"), "; ".join("%s %s → %s" % (k, r["before"].get(k), v) for k, v in (r.get("after") or {}).items()))
                            for r in rows]}
    return {"icon": "row", "text": "%s → %s → %s" % (table, records(len(rows)), "; ".join(cells or [])),
            "details": [str(r.get("record")) for r in rows]}
