# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2697: a link cell names no record that a row rule hides from the caller.

The cell keeps the id, so that editing it does not drop the link; the name reads
"No access". Called by the row reads (router_baserow) and by the echo of a write.

T2678, T2703: the same for a lookup (or a formula that lists values) of any
column of the linked record. Its entries carry the linked row's id. A formula
that joins them into one text, and a total, are not covered."""
from .baserow_client import _pg
from .row_scope import row_scope_id_clause
from .schema_lookup import field_catalog, link_meta_many
from .table_access import NO_ACCESS


def _linked_ids(rows, title):
    return {i["id"] for r in rows if isinstance(r.get(title), list) for i in r[title]
            if isinstance(i, dict) and isinstance(i.get("id"), int)}


def _lookups(cur, rows, field_rows):
    """{field id: target table} of the fields that list values of the records
    behind one link field."""
    listed = [fid for fid, name, model in field_rows
              if model in ("lookupfield", "formulafield") and _linked_ids(rows, name)]
    if not listed:
        return {}
    cur.execute("SELECT dependant_id, via_id FROM database_fielddependency "
                "WHERE dependant_id = ANY(%s) AND via_id IS NOT NULL", (sorted(listed),))
    vias = {}
    for fid, via in cur.fetchall():
        vias.setdefault(fid, set()).add(via)
    one = {fid: next(iter(v)) for fid, v in vias.items() if len(v) == 1}
    if not one:
        return {}
    meta = link_meta_many(cur, sorted(set(one.values())))
    return {fid: meta[via][0] for fid, via in one.items() if via in meta}


def _no_access(entry):
    out = {"id": entry["id"], "value": NO_ACCESS}
    if "visible_name" in entry:   # a looked-up file: the chip shows this name
        out["visible_name"] = NO_ACCESS
    return out


def mask_hidden_links(cur, rows, field_rows, current):
    """Rewrite in place the link and lookup cells of `rows` (keyed by field TITLE);
    field_rows = [(field id, title, model)]. Raises when it cannot look."""
    names = {fid: name for fid, name, _m in field_rows}
    links = [fid for fid, name, model in field_rows if model == "linkrowfield" and _linked_ids(rows, name)]
    targets = {fid: meta[0] for fid, meta in link_meta_many(cur, links).items()} if links else {}
    targets.update(_lookups(cur, rows, field_rows))
    by_table = {}
    for fid, target in targets.items():
        by_table.setdefault(target, []).append(names[fid])
    for target, cols in by_table.items():
        sql, params = row_scope_id_clause(cur, target, current)
        if not sql:
            continue
        ids = set().union(*(_linked_ids(rows, name) for name in cols))
        cur.execute('SELECT id FROM "database_table_%d" WHERE id = ANY(%%s)%s' % (int(target), sql),
                    [sorted(ids), *params])
        hidden = ids - {r[0] for r in cur.fetchall()}
        if not hidden:
            continue
        for r in rows:
            for name in cols:
                if isinstance(r.get(name), list):
                    r[name] = [_no_access(i) if isinstance(i, dict) and i.get("id") in hidden else i
                               for i in r[name]]


def mask_hidden_echo(data, tid, current):
    """The same for the one row a write echoes back."""
    if not isinstance(data, dict) or not any(isinstance(v, list) and v and isinstance(v[0], dict) and "id" in v[0]
                                             for v in data.values()):
        return
    conn = _pg()
    try:
        cur = conn.cursor()
        mask_hidden_links(cur, [data], field_catalog(cur, tid), current)
    finally:
        conn.close()
