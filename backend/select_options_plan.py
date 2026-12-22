# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2302: what a new `select_options` list really does to a select field.

Baserow reads an option sent WITHOUT an id as a new one: the old option is
deleted and every cell holding it is emptied (30.11.2026: a field.update naming
the options by text wiped Status on 117 offers). So before any such PATCH the
list is matched against the field's options -- by id, then by text. Same rule as
the connector's select_plan.
"""
from . import sql_ident as _sid
from .provenance import get_provenance

SELECT_TYPES = ("single_select", "multiple_select")


def plan(existing, wanted):
    """-> {options, removed, added, renamed: [(old, new)], unknown_ids, repeated_ids}.

    `options` is the list safe to send: every option that survives carries its
    id. An id the field does not have is dropped (the option is matched by text,
    or is new) and reported in `unknown_ids`; the caller decides if that is fatal."""
    old = [o for o in existing or [] if isinstance(o, dict) and o.get("id") is not None]
    by_id = {int(o["id"]): o for o in old}
    items, used, unknown, repeated = [], set(), [], []
    for o in wanted or []:
        item = dict(o) if isinstance(o, dict) else {"value": str(o)}
        raw = item.pop("id", None)
        if raw is not None:
            try:
                oid = int(raw)
            except (TypeError, ValueError):
                oid = None
            if oid not in by_id:
                unknown.append(raw)
            elif oid in used:
                repeated.append(raw)
            else:
                item["id"] = oid
                used.add(oid)
        items.append(item)
    # Text matching AFTER every explicit id, so a name never takes an id that
    # another item of the same list states.
    for exact in (True, False):
        for item in items:
            if "id" in item:
                continue
            val = str(item.get("value") or "")
            for o in old:
                have = str(o.get("value") or "")
                if int(o["id"]) not in used and (have == val if exact else have.casefold() == val.casefold()):
                    item["id"] = int(o["id"])
                    used.add(item["id"])
                    break
    for item in items:
        prev = by_id.get(item.get("id"))
        if not item.get("color"):
            item["color"] = (prev or {}).get("color") or "blue"
    return {
        "options": items,
        "removed": [o for o in old if int(o["id"]) not in used],
        "added": [str(i.get("value")) for i in items if "id" not in i],
        "renamed": [(str(by_id[i["id"]].get("value")), str(i.get("value"))) for i in items
                    if "id" in i and str(by_id[i["id"]].get("value")) != str(i.get("value"))],
        "unknown_ids": unknown,
        "repeated_ids": repeated,
    }


def rows_per_option(table_id, field_id, ftype, option_ids):
    """{option_id: live rows holding it}, the whole table (a removal empties all)."""
    tid, fid, ids = int(table_id), int(field_id), [int(i) for i in option_ids]
    if not ids:
        return {}
    from .pg import pg_connect   # lazy: proposal.py imports this module and stays light
    conn = pg_connect()
    try:
        cur = conn.cursor()
        if ftype == "multiple_select":
            row_col, opt_col = _sid.mselect_cols(fid, tid)
            cur.execute('SELECT j."%s", count(*) FROM "%s" j JOIN "database_table_%d" t '
                        'ON t.id = j."%s" AND NOT t.trashed WHERE j."%s" = ANY(%%s) GROUP BY 1'
                        % (opt_col, _sid.mselect(fid), tid, row_col, opt_col), (ids,))   # noqa: link-dim
        else:
            col = _sid.col(fid)
            cur.execute('SELECT t."%s", count(*) FROM "database_table_%d" t WHERE NOT t.trashed '
                        'AND t."%s" = ANY(%%s) GROUP BY 1' % (col, tid, col), (ids,))
        return {int(r[0]): int(r[1]) for r in cur.fetchall()}
    finally:
        conn.close()


def in_use(table_id, field_id, ftype, removed):
    """['"Lost" (12 records)', ...] for the removed options that hold values."""
    counts = rows_per_option(table_id, field_id, ftype, [o["id"] for o in removed])
    return ['"%s" (%d record%s)' % (o.get("value"), n, "" if n == 1 else "s")
            for o in removed for n in [counts.get(int(o["id"]), 0)] if n]


def keep_option_ids(table_id, field_id, before, payload):
    """The field PATCH: give every surviving option its id (in place). An AI apply
    or its Undo may not delete a used option; a person in the field editor may.
    -> (current) -> None, to call after the write: one history entry per emptied
    cell (T2475)."""
    if "select_options" not in payload or before.get("type") not in SELECT_TYPES \
            or (payload.get("type") or before.get("type")) not in SELECT_TYPES:
        return lambda current: 0
    got = plan(before.get("select_options"), payload["select_options"])
    payload["select_options"] = got["options"]
    if get_provenance() is None:
        from .option_history import removal_recorder   # lazy, like pg
        return removal_recorder(table_id, field_id, before, got["removed"], payload.get("type"))
    busy = in_use(table_id, field_id, before["type"], got["removed"])
    if busy:
        from fastapi import HTTPException   # lazy, like pg: proposal.py imports this module
        raise HTTPException(409, "Removing %s would empty those cells; the options were left "
                                 "as they are" % ", ".join(busy))
    return lambda current: 0


def removal_impact(table_id, field_id, before, wanted):
    """T2475: what saving `wanted` would delete, for the warning before the save:
    [{id, value, records}], options in no record included with 0."""
    if before.get("type") not in SELECT_TYPES:
        return []
    gone = plan(before.get("select_options"), wanted)["removed"]
    counts = rows_per_option(table_id, field_id, before["type"], [o["id"] for o in gone])
    return [{"id": int(o["id"]), "value": o.get("value"), "records": counts.get(int(o["id"]), 0)} for o in gone]


def update_reasons(ctx, fid, o):
    """Why a proposed field.update must be refused for its option list, or []."""
    if "select_options" not in o.payload:
        return []
    fdef = ctx.field_def(o.tid, fid)
    if fdef is None:
        return ["%s: field %d cannot be read, so its options cannot be checked" % (o.where, fid)]
    if fdef.get("type") not in SELECT_TYPES:
        return []
    if not isinstance(o.payload["select_options"], list):
        return ["%s: payload.select_options must be a list" % o.where]
    got = plan(fdef.get("select_options"), o.payload["select_options"])
    bad = got["unknown_ids"] + got["repeated_ids"]
    if bad:
        return ["%s: unknown or repeated option id %s -- list every existing option with the id "
                "from the schema" % (o.where, ", ".join(str(i) for i in bad))]
    count = getattr(ctx, "options_in_use", in_use)
    busy = count(o.tid, fid, fdef["type"], got["removed"]) if got["removed"] else []
    if busy:
        return ["%s: removes option%s %s -- those cells would be emptied. List every existing option "
                "(with its id); a person removes a used option in the field editor"
                % (o.where, "" if len(busy) == 1 else "s", ", ".join(busy))]
    return []
