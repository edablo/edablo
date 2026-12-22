# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2475: the record history of a select option deleted in the field settings.

Deleting an option makes Baserow empty every cell that held it, and neither
Baserow's row history nor panel.audit_log noted it: 117 offers lost their Status
with nothing in "Revision history". So the cells are read BEFORE the field is
written and each affected record gets an `update` entry: field, old value, new
value, who, and `reason` inside the field's diff (there it is redacted together
with the value, and it is not a new top-level key every reader must skip).

The native undo / redo of that field change moves the same cells back and forth,
so it is recorded the same way (watch) -- otherwise the history would end at
"emptied" while the record shows the value.
"""
from . import sql_ident as _sid
from .audit import _actor, _tenant, log_changes_bulk
from .observability.swallow import swallow
from .pg import PgError, pg_connect
from .schema_lookup import field_catalog, select_options_many

SOURCE = "field_settings"      # audit_log.source of these entries; watch() finds them by it
REMOVED, RESTORED = "option_removed", "option_restored"
_MODELS = {"singleselectfield": "single_select", "multipleselectfield": "multiple_select"}


def read_cells(cur, table_id, field_id, ftype, option_ids=None, row_ids=None):
    """{row_id: [option ids]} of the rows holding any of `option_ids`, or of exactly
    `row_ids` (an empty cell is []). Rows in the trash count: they lose the value too."""
    tid, fid = int(table_id), int(field_id)
    wanted = [int(i) for i in (option_ids if row_ids is None else row_ids)]
    out = {} if row_ids is None else {r: [] for r in wanted}
    if not wanted:
        return out
    if ftype == "multiple_select":
        row_col, opt_col = _sid.mselect_cols(fid, tid)
        j = _sid.mselect(fid)
        match = ('"%s" = ANY(%%s)' % row_col) if row_ids is not None else \
            '"%s" IN (SELECT "%s" FROM "%s" WHERE "%s" = ANY(%%s))' % (row_col, row_col, j, opt_col)
        cur.execute('SELECT "%s", "%s" FROM "%s" WHERE %s ORDER BY id'
                    % (row_col, opt_col, j, match), (wanted,))   # noqa: link-dim
    else:
        col = _sid.col(fid)
        cur.execute('SELECT id, "%s" FROM "database_table_%d" WHERE "%s" = ANY(%%s)'
                    % (col, tid, "id" if row_ids is not None else col), (wanted,))
    for rid, oid in cur.fetchall():
        out.setdefault(int(rid), [])
        if oid is not None:
            out[int(rid)].append(int(oid))
    return out


def cell_value(ftype, ids, labels):
    """Option ids -> the shape the history renders (row_history.normalize_change)."""
    vals = [{"id": i, "value": labels.get(i, "#%s" % i)} for i in ids]
    return vals if ftype == "multiple_select" else (vals[0] if vals else None)


def _labels(options):
    return {int(o["id"]): o.get("value") for o in options or [] if o.get("id") is not None}


def removal_recorder(table_id, field_id, before, removed, new_type=None):
    """Call before the field is written; call the result after it: (current) -> entries.
    A read that fails here refuses the write -- nothing has been emptied yet."""
    gone = {int(o["id"]) for o in removed or []}
    if not gone:
        return lambda current: 0
    ftype, labels = before["type"], _labels(before.get("select_options"))
    conn = pg_connect()
    try:
        held = read_cells(conn.cursor(), table_id, field_id, ftype, option_ids=gone)
    finally:
        conn.close()

    def record(current):
        changes = {rid: {"field_%d" % int(field_id): {
            "old": cell_value(ftype, ids, labels),
            "new": cell_value(new_type or ftype, [i for i in ids if i not in gone], labels),
            "reason": REMOVED}} for rid, ids in held.items()}
        log_changes_bulk("update", table_id, list(changes), changes, current=current, source=SOURCE)
        return len(changes)
    return record


def _snapshot(cur, table_id, rows_by_field):
    """{field_id: (ftype, labels, cells)} for the fields that are selects right now."""
    types = {int(fid): _MODELS.get(model) for fid, _n, model in field_catalog(cur, table_id)}
    fids = [f for f in rows_by_field if types.get(f)]
    opts = select_options_many(cur, fids)
    return {f: (types[f], {int(o[0]): o[1] for o in opts.get(f, [])},
                read_cells(cur, table_id, f, types[f], row_ids=rows_by_field[f])) for f in fids}


def _recent_rows(cur, table_id, current):
    """{field_id: {row ids}} this person's option removals touched in the last day.
    The undo stack lives in a browser tab, so older ones cannot be undone anyway."""
    cur.execute("SELECT DISTINCT a.row_id, k FROM panel.audit_log a, jsonb_object_keys(a.changes) k "
                "WHERE a.tenant_id = %s AND a.actor = %s AND a.table_id = %s AND a.source = %s "
                "AND a.action = 'update' AND a.ts > now() - interval '1 day' AND k LIKE 'field\\_%%'",
                (_tenant(current), _actor(current), int(table_id), SOURCE))
    out = {}
    for rid, key in cur.fetchall():
        out.setdefault(int(key.split("_")[1]), set()).add(int(rid))
    return out


def watch(table_id, current):
    """Around a schema undo / redo: call before it, call the result after it. Records
    the cells that came back or went away. Never blocks the undo: it only describes it."""
    try:
        conn = pg_connect()
        try:
            cur = conn.cursor()
            rows = _recent_rows(cur, table_id, current)
            before = _snapshot(cur, table_id, rows) if rows else {}
        finally:
            conn.close()
    except PgError:
        swallow("option_history.watch", table_id=table_id)
        before = {}
    if not before:
        return lambda: 0

    def record():
        try:
            conn = pg_connect()
            try:
                after = _snapshot(conn.cursor(), table_id, rows)
            finally:
                conn.close()
        except PgError:
            swallow("option_history.watch_after", table_id=table_id)
            return 0
        changes = {}
        for fid, (ftype, labels, cells) in before.items():
            if fid not in after:
                continue
            new_type, new_labels, new_cells = after[fid]
            for rid, ids in cells.items():
                now = new_cells.get(rid, [])
                if sorted(now) == sorted(ids):
                    continue
                changes.setdefault(rid, {})["field_%d" % fid] = {
                    "old": cell_value(ftype, ids, labels), "new": cell_value(new_type, now, new_labels),
                    "reason": RESTORED if set(now) - set(ids) else REMOVED}
        log_changes_bulk("update", table_id, list(changes), changes, current=current, source=SOURCE)
        return len(changes)
    return record
