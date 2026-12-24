# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/row_exact.py -- T2579: a record as the read route gives it, with the values an Undo
# can write back. The route answers for the EYE: a select as its text, a multi-select as
# {value, color}, a decimal as a float, a failed read of people or options as an empty list.
# A name is not an identity and an empty list is not "I could not look": a change that keeps
# such values as its `before` restores nothing and does not see that somebody changed them.
#
# exact() replaces those cells, in place, by what the database holds:
#   SingleSelect           {id, value} or None      MultiSelect  [{id, value}]
#   MultipleCollaborators  [{id, name}]             Decimal      its text ("12.50")
# The other writable types are right already: links [{id, value}], files with their names,
# dates in ISO, a duration in seconds, text, checkbox, rating.
#
# The caller has read the rows with its own gates; only titles standing in them are touched.
# A read that fails is a 503, never an empty value.
from fastapi import HTTPException

from .observability.swallow import swallow

_SELECTS = ("SingleSelect", "MultiSelect")
_PEOPLE = "MultipleCollaborators"
_FROM_DB = _SELECTS + (_PEOPLE, "Decimal")
# What a change may take back: every type a person writes. A type that is not here (a
# password) has no value anybody could read.
_READABLE = _FROM_DB + ("LinkToAnotherRecord", "Attachment", "SingleLineText", "LongText", "Email", "PhoneNumber",
                        "URL", "Checkbox", "Rating", "Date", "DateTime", "Duration")


def _refuse(why):
    raise HTTPException(status_code=503, detail="The present values of the record could not be read (%s). "
                                                "Nothing was changed; try again." % why)


def _names(fids):
    """{field id: {option id: name}}"""
    from .pg import pg_connect
    from .schema_lookup import select_options_many
    conn = pg_connect()
    try:
        with conn.cursor() as cur:
            return {fid: {o[0]: o[1] for o in opts} for fid, opts in select_options_many(cur, fids).items()}
    finally:
        conn.close()


def _fid(f):
    return int(str(f["id"]).replace("field_", ""))


def exact(current, tid, fields, rows):
    """`rows` (dicts of the read route) with the cells above exact. Returns `rows`."""
    from .import_match import snapshot
    there = set().union(*(r.keys() for r in rows)) if rows else set()
    want = {f["title"]: f for f in fields if f.get("uidt") in _FROM_DB and f.get("title") in there}
    if not want:
        return rows
    ids = [int(r.get("id", r.get("Id"))) for r in rows]
    try:
        held = snapshot(tid, ids, list(want), current)
        selects = [_fid(f) for f in want.values() if f["uidt"] in _SELECTS]
        names = _names(selects) if selects else {}
    except HTTPException:
        raise
    except Exception:
        swallow("row_exact.exact", table_id=tid)
        _refuse("the database did not answer")
    for rid, row in zip(ids, rows):
        for title, f in want.items():
            if title not in row:
                continue
            if title not in held.get(rid, {}):   # deleted between the two reads
                _refuse("a record changed while it was read")
            row[title] = _cell(f["uidt"], held[rid][title], names.get(_fid(f)) or {}, row[title])
    return rows


def _cell(uidt, v, names, shown):
    if uidt == "SingleSelect":
        return None if v is None else {"id": v, "value": names.get(v)}
    if uidt == "MultiSelect":
        order = list(names)   # as the panel shows them: in the order of the options
        return [{"id": x, "value": names.get(x)} for x in sorted(v, key=lambda x: order.index(x) if x in names else len(order))]
    if uidt == _PEOPLE:
        who = {x.get("id"): x.get("name") for x in shown or [] if isinstance(x, dict)}
        return [{"id": x, "name": who.get(x) or ""} for x in v]
    return v


def unsure(uidt, cell):
    """True when the value of a cell of exact() cannot be written back for sure: a type
    nobody can read, or an item without its number (a linked record the role may not see)."""
    if uidt not in _READABLE:
        return True
    if uidt == "Attachment":
        return False
    items = cell if isinstance(cell, list) else [cell]
    return any(isinstance(x, dict) and not isinstance(x.get("id"), int) for x in items)


def with_junctions(tid, norm, olds, t2c, current):
    """`olds` of a bulk edit for the audit log, plus the old values _pg_rows_raw has no column
    for (links, multi-selects, people)
    of the fields this batch writes, as ids -- the history names them. Fail-open like it."""
    from .import_match import snapshot
    try:
        cols = {k for k in {k for _r, f in norm for k in f} if k in t2c}
        # Every live row has all its physical columns, so a column none of them has is a junction.
        have = set().union(*(r.keys() for r in olds.values())) if olds else set()
        titles = [k for k in cols if t2c[k] not in have]
        if not titles or not olds:
            return olds
        for rid, vals in snapshot(tid, list(olds), titles, current).items():
            olds[rid].update({t2c[k]: v for k, v in vals.items()})
    except Exception:
        swallow("row_exact.with_junctions", table_id=tid, rows=len(norm))
    return olds
