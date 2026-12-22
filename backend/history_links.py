# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2472: name the linked rows of a record history at READ time.

A panel write stores a link change as old=[{id, value}] (the row as read before
the PATCH) and new=[52] (the ids the caller sent), so the new side showed a bare
number. The labels are resolved here instead of at write time, which also fixes
the entries already stored, and gives one rule for both sources and both sides:

  a linked row is named only if it is alive AND inside the caller's row boundary
  on the linked table AND its label column is not hidden from the caller.
  Otherwise it is '#<id>' -- including a name the entry itself had stored.

A link column that is hidden or masked for the role is redacted as a whole by
the caller (router_audit._redact_changes); nothing here re-opens it.
"""
import re

from .baserow_rows_common import _link_display_col, _display_label
from .schema_lookup import link_meta_many, select_options_many
from .row_scope import row_scope_id_clause
from .permissions import _field_meta_fields, blocked_cols_for_request
from .widget_scope import picker_current

_FIELD_KEY = re.compile(r"^field_(\d+)$")


def _ids(v):
    """Row ids of one link value: ints, digit strings or {id, ...} objects."""
    out = []
    for item in v if isinstance(v, list) else ([] if v is None else [v]):
        if isinstance(item, dict):
            item = item.get("id")
        if isinstance(item, str) and item.strip().isdigit():
            item = int(item)
        if isinstance(item, int) and not isinstance(item, bool):
            out.append(item)
        else:
            out.append(None)      # a row sent by NAME: unverifiable, not repeated
    return out


def _label(labels, rid):
    if rid is None:
        return "(linked record)"
    return labels.get(rid) or "#%s" % rid


def _render(v, labels):
    return [{"id": i, "value": _label(labels, i)} for i in _ids(v)]


def link_cells(changes):
    """Yield (field_id, holder, key) for every field cell of one changes payload."""
    if not isinstance(changes, dict):
        return
    holders = [changes]
    if isinstance(changes.get("row"), dict):
        holders.append(changes["row"])
    for holder in holders:
        for key in holder:
            m = _FIELD_KEY.match(str(key))
            if m:
                yield int(m.group(1)), holder, key


def apply_labels(changes, links, labels):
    """Pure. A copy of `changes` with every link cell rendered as [{id, value}].

    links = {field_id: target}, labels = {field_id: {row_id: name}} holding only
    the rows the caller may see."""
    if not isinstance(changes, dict):
        return changes
    out = dict(changes)
    if isinstance(out.get("row"), dict):
        out["row"] = dict(out["row"])
    for fid, holder, key in list(link_cells(out)):
        if fid not in links:
            continue
        cell, names = holder[key], labels.get(fid, {})
        if holder is out and isinstance(cell, dict) and ("old" in cell or "new" in cell):
            new = dict(cell, old=_render(cell.get("old"), names), new=_render(cell.get("new"), names))
            if "added" in cell or "removed" in cell:      # the rowhistory shape
                old_ids, new_ids = _ids(cell.get("old")), _ids(cell.get("new"))
                new["added"] = [_label(names, i) for i in new_ids if i not in old_ids]
                new["removed"] = [_label(names, i) for i in old_ids if i not in new_ids]
            holder[key] = new
        elif isinstance(cell, list):                      # a create/delete row snapshot
            holder[key] = _render(cell, names)
    return out


def _option_cell(v, names):
    """Pure. Option id(s) -> {id, value}; a value that already has its name stays."""
    if isinstance(v, list):
        return [_option_cell(i, names) for i in v]
    if isinstance(v, int) and not isinstance(v, bool):
        return {"id": v, "value": names.get(v) or "(deleted option)"}
    return v


def apply_options(changes, names_by_field):
    """Pure. T2508: a deleted row is logged as the database row, where a select is the
    number of its option. names_by_field = {field_id: {option_id: name}} for select fields."""
    if not isinstance(changes, dict):
        return changes
    out = dict(changes)
    if isinstance(out.get("row"), dict):
        out["row"] = dict(out["row"])
    for fid, holder, key in list(link_cells(out)):
        if fid not in names_by_field:
            continue
        cell, names = holder[key], names_by_field[fid]
        if isinstance(cell, dict):
            holder[key] = dict(cell, **{s: _option_cell(cell[s], names) for s in ("old", "new") if s in cell})
        else:
            holder[key] = _option_cell(cell, names)
    return out


def _name_options(cur, entries, fids):
    cur.execute("SELECT f.id FROM database_field f JOIN django_content_type c ON c.id = f.content_type_id "
                "WHERE f.id = ANY(%s) AND c.model IN ('singleselectfield', 'multipleselectfield')", [fids])
    names = {r[0]: {} for r in cur.fetchall()}
    if not names:
        return
    for fid, options in select_options_many(cur, names).items():
        names[fid] = {o[0]: o[1] for o in options}
    for e in entries:
        e["changes"] = apply_options(e.get("changes"), names)


def _visible_labels(cur, table_id, fid, target, ids, current, fm, previewing):
    col, _ = _link_display_col(cur, target, fid, fm)
    if not col or col in blocked_cols_for_request(current, target):
        return {}
    sql, params = row_scope_id_clause(cur, target, current)
    if previewing:                       # View-As can only hide more
        more, more_params = row_scope_id_clause(cur, target, picker_current(current))
        sql, params = sql + more, list(params) + list(more_params)
    cur.execute('SELECT id, "%s" FROM "database_table_%d" WHERE id = ANY(%%s) AND NOT trashed%s'
                % (col, int(target), sql), [list(ids), *params])
    return {r[0]: (_display_label(r[1]) or "Unnamed row") for r in cur.fetchall()}


def name_links(cur, current, by_table, previewing=False):
    """by_table = {table_id: [entry, ...]}; rewrites entry['changes'] in place."""
    for table_id, entries in by_table.items():
        wanted = {}                                       # field id -> ids named anywhere
        for e in entries:
            for fid, holder, key in link_cells(e.get("changes")):
                wanted.setdefault(fid, [])
                cell = holder[key]
                sides = [cell.get("old"), cell.get("new")] if isinstance(cell, dict) else [cell]
                wanted[fid].extend(sides)
        if not wanted:
            continue
        _name_options(cur, entries, list(wanted))
        links = {f: m[0] for f, m in link_meta_many(cur, list(wanted)).items()}
        if not links:
            continue
        fm = _field_meta_fields(table_id, current["tenant_id"]) or {}
        labels = {}
        for fid, target in links.items():
            ids = {i for side in wanted[fid] for i in _ids(side) if i is not None}
            if ids:
                labels[fid] = _visible_labels(cur, table_id, fid, target, ids, current, fm, previewing)
        for e in entries:
            e["changes"] = apply_labels(e.get("changes"), links, labels)
