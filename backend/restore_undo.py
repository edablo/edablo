# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/restore_undo.py  (T2417 follow-up)
# What an Undo of a restore may write, decided cell by cell, and said before the click.
#
# THE MISTAKE THIS MODULE EXISTS FOR (release review of 12935db9a). The Undo of a
# structure-only restore copied the WHOLE column of every field the restore had
# patched back from the pre-restore snapshot -- also after a mere rename, an
# options change or a settings change, where the restore never touched a cell.
# The owner restores, the team edits 200 rows for days, the owner clicks Undo:
# 200 edits went back silently, while the screen said rows stay untouched.
#
# THE RULE NOW:
#   * At restore time, record_changed_cells() writes down exactly which cells the
#     restore itself changed (pre-restore value != value after the restore, read
#     as text) and the value the restore LEFT BEHIND in each of them.
#   * The Undo puts back only those cells, and only the ones still holding that
#     value (nobody edited them since). An edited cell is kept and counted.
#   * What cannot be decided safely is kept and named: a field whose values do
#     not live in its own column or junction (links, formulas), a field whose type
#     was changed again after the restore, a restore made before cells were
#     recorded.
#   * Select options the team uses that the Undo would delete are kept.
#   * Before every Undo the current state is kept in a snapshot, so the Undo
#     itself can be taken back (snapshot_before_undo).
#   * plan() is the read-only answer the dialog shows BEFORE the click: cells and
#     fields per field, rows per table for a data Undo.
from psycopg2 import sql

from . import sql_ident as _sid, undo_progress

CELLS = "recovery_restore_cells"

# Values that do not sit in the field's own column (or its multi-select
# junction): links live in a relation shared with another field, the rest are
# computed by Baserow. A restore that changed such a field is not undone cell by
# cell -- it is NAMED, and the snapshot before the Undo keeps the state.
_NO_CELL_TYPES = {"link_row", "multiple_collaborators", "formula", "count", "rollup",
                  "lookup", "created_on", "created_by", "last_modified",
                  "last_modified_by", "autonumber", "uuid", "password"}
_SELECTS = ("single_select", "multiple_select")


def ensure_cells(cur):
    # DDL only when missing: the preview reads on a READ ONLY connection, where
    # even CREATE ... IF NOT EXISTS is refused (beta 2026-12-17: undo-preview 500).
    cur.execute("SELECT to_regclass('panel.recovery_restore_cells')")
    row = cur.fetchone()
    if row and row[0] is not None:
        return
    cur.execute("CREATE SCHEMA IF NOT EXISTS panel")
    cur.execute(
        "CREATE TABLE IF NOT EXISTS panel.recovery_restore_cells ("
        " restore_id bigint  NOT NULL,"
        " table_id   integer NOT NULL,"
        " field_id   integer NOT NULL,"
        " row_id     bigint  NOT NULL,"
        " after      text,"
        " PRIMARY KEY (restore_id, field_id, row_id))")


def _has(cur, schema, table, column=None):
    if column is None:
        cur.execute("SELECT 1 FROM information_schema.tables "
                    "WHERE table_schema=%s AND table_name=%s", (schema, table))
    else:
        cur.execute("SELECT 1 FROM information_schema.columns WHERE table_schema=%s "
                    "AND table_name=%s AND column_name=%s", (schema, table, column))
    return cur.fetchone() is not None


def value_expr(cur, schema, alias, table_id, field_id, ftype):
    """SQL for ONE cell as text in SCHEMA (row alias ALIAS), or None when the
    value cannot be read this way. A multi-select cell is its sorted option ids."""
    if not ftype or ftype in _NO_CELL_TYPES:
        return None
    if ftype == "multiple_select":
        j = _sid.mselect(field_id)
        if not _has(cur, schema, j):
            return None
        rc, oc = _sid.mselect_cols(field_id, table_id)
        return sql.SQL("(SELECT string_agg(j.{oc}::text, ',' ORDER BY j.{oc}) "
                       "FROM {s}.{j} j WHERE j.{rc} = {a}.id)").format(
            oc=sql.Identifier(oc), s=sql.Identifier(schema), j=sql.Identifier(j),
            rc=sql.Identifier(rc), a=sql.Identifier(alias))
    col = _sid.col(field_id)
    if not _has(cur, schema, _sid.tbl(table_id), col):
        return None
    return sql.SQL("{a}.{c}::text").format(a=sql.Identifier(alias), c=sql.Identifier(col))


def _types(a):
    before = (a.get("before") or {}).get("type")
    return before, a.get("after_type") or before


def record_changed_cells(cur, restore_id, undo_schema, actions):
    """After the fields were patched: write down every cell the restore changed
    and the value it left there. Annotates each patched action with
    a['cells'] = {'n': count} or {'undecided': reason}. Returns the actions."""
    ensure_cells(cur)
    for a in actions or []:
        if a.get("op") != "patched":
            continue
        tid, fid = int(a["table_id"]), int(a["field_id"])
        before_type, after_type = _types(a)
        table = _sid.tbl(tid)
        if not _has(cur, undo_schema, table):
            a["cells"] = {"undecided": "no_copy"}
            continue
        pre = value_expr(cur, undo_schema, "s", tid, fid, before_type)
        post = value_expr(cur, "public", "l", tid, fid, after_type)
        if pre is None or post is None:
            # Same computed/link type on both sides: no cell is the restore's.
            a["cells"] = ({"n": 0} if before_type == after_type
                          else {"undecided": "not_cells"})
            continue
        cur.execute(sql.SQL(
            "INSERT INTO panel.recovery_restore_cells "
            "(restore_id, table_id, field_id, row_id, after) "
            "SELECT %s, %s, %s, l.id, {post} FROM public.{t} l "
            "JOIN {s}.{t} s ON s.id = l.id WHERE {pre} IS DISTINCT FROM {post} "
            "ON CONFLICT DO NOTHING").format(
            post=post, pre=pre, t=sql.Identifier(table), s=sql.Identifier(undo_schema)),
            (int(restore_id), tid, fid))
        a["cells"] = {"n": int(cur.rowcount or 0)}
    return actions


def _live_types(cur, table_ids):
    from .schema_restore import _read_fields
    return {fid: f for fid, f in _read_fields(cur, "public", sorted(table_ids)).items()}


def _untouched(cur, restore_id, a, live_type):
    """Row ids whose cell still holds what the restore left (nobody edited it)."""
    tid, fid = int(a["table_id"]), int(a["field_id"])
    post = value_expr(cur, "public", "l", tid, fid, live_type)
    if post is None:
        return None
    cur.execute(sql.SQL(
        "SELECT c.row_id FROM panel.recovery_restore_cells c "
        "JOIN public.{t} l ON l.id = c.row_id "
        "WHERE c.restore_id = %s AND c.field_id = %s "
        "AND {post} IS NOT DISTINCT FROM c.after ORDER BY c.row_id").format(
        t=sql.Identifier(_sid.tbl(tid)), post=post), (int(restore_id), fid))
    return [int(r[0]) for r in cur.fetchall()]


def _used_option_ids(cur, a, ftype):
    tid, fid = int(a["table_id"]), int(a["field_id"])
    if ftype == "multiple_select":
        j = _sid.mselect(fid)
        if not _has(cur, "public", j):
            return set()
        _rc, oc = _sid.mselect_cols(fid, tid)
        cur.execute(sql.SQL("SELECT DISTINCT {oc} FROM public.{j}").format(
            oc=sql.Identifier(oc), j=sql.Identifier(j)))
    else:
        col = _sid.col(fid)
        if not _has(cur, "public", _sid.tbl(tid), col):
            return set()
        cur.execute(sql.SQL("SELECT DISTINCT {c} FROM public.{t} WHERE {c} IS NOT NULL")
                    .format(c=sql.Identifier(col), t=sql.Identifier(_sid.tbl(tid))))
    return {int(r[0]) for r in cur.fetchall() if r[0] is not None}


def _kept_options(cur, a, live_type):
    """Live options cells use that the Undo's option list would delete. Baserow
    empties every cell of a deleted option, so they are sent along and kept."""
    before = a.get("before") or {}
    if before.get("type") not in _SELECTS or live_type != before.get("type"):
        return []
    from .schema_restore import _read_options
    keep_ids = {int(o["id"]) for o in before.get("select_options") or []}
    used = _used_option_ids(cur, a, live_type)
    live = _read_options(cur, "public", [int(a["field_id"])]).get(int(a["field_id"]), [])
    return [{"id": o["id"], "value": o["value"], "color": o["color"]}
            for o in live if o["id"] in used and o["id"] not in keep_ids]


def plan_fields(cur, restore_id, actions):
    """Per field action of a structure restore: what its Undo does to values.
    Returns (fields, put_back_ids {field_id: [row ids]}, kept_options {fid: [..]})."""
    from .restore_preview import rows_with_value
    ensure_cells(cur)
    live = _live_types(cur, {int(a["table_id"]) for a in actions or [] if a.get("table_id")})
    fields, put_back, keep_opts = [], {}, {}
    for a in actions or []:
        op, tid, fid = a.get("op"), int(a.get("table_id") or 0), int(a.get("field_id") or 0)
        lf = live.get(fid) or {}
        item = {"field_id": fid, "table_id": tid, "op": op,
                "name": lf.get("name") or (a.get("before") or {}).get("name") or str(fid)}
        if op in ("untrashed", "created"):
            # Undo sends the field back to the trash, with every value in it.
            item["to_trash"] = rows_with_value(cur, "public", tid, fid, lf.get("type"))
        elif op == "trashed":
            item["from_trash"] = True
        elif op == "patched":
            before_type, after_type = _types(a)
            live_type = lf.get("type")
            if before_type != after_type:
                item["type_back"] = {"from": live_type, "to": before_type}
            cells = a.get("cells")
            if lf and live_type in _SELECTS:
                opts = _kept_options(cur, a, live_type)
                if opts:
                    keep_opts[fid] = opts
                    item["options_kept"] = [o["value"] for o in opts]
            if cells is None:
                item["kept_reason"] = "not_recorded"
            elif cells.get("undecided"):
                item["kept_reason"] = cells["undecided"]
            elif int(cells.get("n") or 0) == 0:
                item.update({"put_back": 0, "kept_edited": 0})
            elif not lf or live_type != after_type:
                item.update({"put_back": 0, "kept_edited": int(cells["n"]),
                             "kept_reason": "changed_again"})
            else:
                ids = _untouched(cur, restore_id, a, live_type) or []
                put_back[fid] = ids
                item.update({"put_back": len(ids), "kept_edited": int(cells["n"]) - len(ids)})
        fields.append(item)
    return fields, put_back, keep_opts


def plan_before_undo(restore_id, actions):
    """plan_fields on its own connection, decided BEFORE the fields move back:
    once a type goes back the comparison with what the restore left is no
    longer possible, so this cannot wait for the Undo's row transaction."""
    from .recovery_common import _conn
    c = _conn()
    try:
        with c, c.cursor() as cur:
            return plan_fields(cur, restore_id, actions)
    finally:
        c.close()


def _trash_counts(updated, trash_state):
    from .recovery_trash import undo_counts as counts   # late: it imports the restore half
    return counts(updated, trash_state)


def undo_counts(mode, fields_plan, cells_put_back, inserted, updated, deleted,
                kept_edited, pre, trash_state=None):
    """The Undo's answer and audit counts. Review of 12935db9a: `reverted` means
    ROWS everywhere else, and a structure Undo writes CELLS -- so it says cells,
    per field."""
    if mode == "schema":
        out = {"cells_put_back": cells_put_back,
               "cells_kept_edited": sum(f.get("kept_edited") or 0 for f in fields_plan),
               "fields": [{k: f[k] for k in ("field_id", "name", "put_back", "kept_edited",
                                             "kept_reason", "options_kept", "to_trash")
                           if k in f} for f in fields_plan][:50]}
    else:
        edited, again, back = _trash_counts(updated, trash_state)   # T2634
        out = {"deleted": len(inserted) + again, "reverted": edited,
               "reinserted": len(deleted) + back, "kept_edited": kept_edited}
    out["snapshot_before_undo"] = (pre or {}).get("id")
    return out


def rows_edited_since(cur, snap_schema, table, ids):
    """Of IDS, the rows that no longer hold what a ROW restore wrote from
    SNAP_SCHEMA (somebody edited or deleted them since). None = cannot tell (the
    recovery point is gone)."""
    from .recovery_restore import _compare_cols
    if not ids:
        return set()
    if not snap_schema or not _has(cur, snap_schema, table):
        return None
    cols = [c for c in _compare_cols(cur, snap_schema, table)]
    if not cols:
        return set()
    pred = sql.SQL("ROW({}) IS DISTINCT FROM ROW({})").format(
        sql.SQL(", ").join(sql.SQL("s.{}::text").format(sql.Identifier(c)) for c in cols),
        sql.SQL(", ").join(sql.SQL("l.{}::text").format(sql.Identifier(c)) for c in cols))
    cur.execute(sql.SQL("SELECT s.id FROM {s}.{t} s LEFT JOIN public.{t} l ON l.id = s.id "
                        "WHERE s.id = ANY(%s) AND (l.id IS NULL OR {p})").format(
        s=sql.Identifier(snap_schema), t=sql.Identifier(table), p=pred), (list(ids),))
    return {int(r[0]) for r in cur.fetchall()}


def snapshot_before_undo(tenant_id, restore_id, actor):
    """The current state, kept before an Undo writes anything, so the Undo can be
    taken back (Settings > Snapshots, restore with data)."""
    from . import snapshot_manager as sm
    return sm.create_snapshot(tenant_id, "Before Undo of restore #%d" % int(restore_id), actor)


# --------------------------------------------------------------------------- #
# the preview the dialog reads BEFORE the click (read-only)
# --------------------------------------------------------------------------- #
def plan(tenant_id, restore_id):
    from .pg import pg_connect
    from .recovery_common import _ensure_registry
    conn = pg_connect(_apply_snapshot=False, connect_timeout=10)
    try:
        with conn, conn.cursor() as cur:
            _ensure_registry(cur)
            ensure_cells(cur)
            conn.commit()
            conn.set_session(readonly=True)
            cur.execute("SELECT mode, schema_actions, undo_schema, snap_schema, table_id, "
                        "inserted_ids, updated_ids, deleted_ids, undone, trash_state, "
                        "EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = undo_schema) "
                        "FROM panel.recovery_restores WHERE id=%s AND tenant_id=%s",
                        (int(restore_id), tenant_id))
            r = cur.fetchone()
            if not r:
                raise ValueError("Restore not found")
            mode, actions, undo_schema, snap_schema, table_id, ins, upd, dele, undone, trash, anchor = r
            if undone:
                raise ValueError("This restore was already undone")
            if not anchor:                               # T2459
                raise undo_progress.AnchorGone()
            state = undo_progress.read_state(cur, tenant_id, int(restore_id))
            out = {"restore_id": int(restore_id), "mode": mode or "rows",
                   "snapshot_before_undo": True, "continues": bool(state)}
            if mode in ("schema", "schema+rows"):
                if state:      # an earlier Undo stopped halfway: what is LEFT to do
                    fields = undo_progress.drop_edited(cur, state)["fields"]
                else:
                    fields, _ids, _opts = plan_fields(cur, restore_id, actions or [])
                if mode == "schema+rows":
                    # The data half replays whole tables: per field cells do not apply.
                    for f in fields:
                        for k in ("put_back", "kept_edited", "kept_reason"):
                            f.pop(k, None)
                out["fields"] = fields
                out["cells_put_back"] = sum(f.get("put_back") or 0 for f in fields)
                out["cells_kept"] = sum(f.get("kept_edited") or 0 for f in fields)
            if mode in ("tenant", "schema+rows"):
                out["data"] = _data_plan(cur, tenant_id, undo_schema)
            elif mode not in ("schema", "schema+rows"):
                table = _sid.tbl(table_id)
                ins, upd = list(ins or []), list(upd or [])
                edited = rows_edited_since(cur, snap_schema, table, ins + upd)
                revert, again, back = _trash_counts([i for i in upd if edited is None or i not in edited], trash)
                out["rows"] = {
                    "table_id": int(table_id),
                    "removed": len([i for i in ins if edited is None or i not in edited]) + again,
                    "reverted": revert,
                    "reinserted": len(dele or []) + back,
                    "kept_edited": None if edited is None else len(edited),
                }
            return out
    finally:
        conn.close()


def _data_plan(cur, tenant_id, undo_schema):
    from .recovery_restore import _schema_tenant_tables
    from .restore_preview import table_row_changes
    from .tenant_context import require_table_in_tenant
    tables = []
    for t in _schema_tenant_tables(cur, undo_schema, tenant_id):
        try:
            require_table_in_tenant(int(t), tenant_id)
        # silent-ok: a table gone from live is skipped by the Undo the same way
        except Exception:
            continue
        c = table_row_changes(cur, undo_schema, t)
        c["id"] = int(t)
        tables.append(c)
    return {"tables": tables, "back": sum(t["back"] for t in tables),
            "revert": sum(t["revert"] for t in tables),
            "remove": sum(t["remove"] for t in tables)}
