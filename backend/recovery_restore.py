# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/recovery_restore.py  (T71-S1/S2 / T1179 S7)
# The write half: edit/add/delete rows INSIDE a recovery sandbox, diff a sandbox
# table against live, and bring rows (or a whole table, or a whole tenant) back
# to live -- non-destructively, audited, and undoable.
#
# Split out of recovery_manager (T1179 S7). The rule this half exists to keep:
# a backup never overwrites live directly. Every bring-back takes an auto-snapshot
# of live first and records exactly which ids were inserted vs updated, which is
# what makes `undo_restore` exact rather than approximate.
from datetime import datetime, timezone

import psycopg2
from psycopg2 import sql

from . import sql_ident as _sid
# T1771: the junction half of a restore lives in its own module now -- see its
# header for the seam. These names are unchanged; only their home moved.
from .recovery_junctions import _sandbox_has_table, _restore_junctions
from .recovery_values import checked as _checked   # T2693
from .tenant_context import require_table_in_tenant, require_table_for_restore
from .tenant_manager import tenant_app_ids
from . import snapshot_manager as sm
from . import audit, recovery_trash as _rt, undo_progress as _up   # T2634, T2459
from .observability.swallow import swallow
from .recovery_common import (_conn, _ensure_registry, _owned_schema, _actor, _ROW_LIMIT, COPY_GONE,
                              _sync_id_sequence, _tables_changed)

# --------------------------------------------------------------------------- #
# What-if edits inside the sandbox (T71-S4)
#
# The sandbox becomes WRITABLE through this explicit surface only. The naive
# route (lifting the _SnapshotMiddleware write block for recovery schemas) is
# UNSAFE here: the panel's normal row writes go through the Baserow REST API,
# which knows nothing about sandbox schemas — an "unlocked" edit would land on
# LIVE. So what-if edits are direct SQL, addressed at the sandbox schema by
# name, and live is never touched. The loop back to live is the existing
# diff/cherry-pick pipeline: an edited sandbox row immediately shows as
# 'changed', a deleted one as 'added after backup', and Restore carries the
# what-if into live (with the usual auto-snapshot + undo).
# --------------------------------------------------------------------------- #
def _sandbox_write_target(cur, tenant_id, snap_schema, table_id):
    """Shared guard for every sandbox WRITE: the schema must be a recovery
    sandbox owned by this tenant, the table must belong to the tenant on LIVE
    and physically exist in the sandbox. Returns the safe table name."""
    if not _owned_schema(cur, tenant_id, snap_schema):
        raise ValueError(COPY_GONE)
    require_table_in_tenant(int(table_id), tenant_id)
    table = _sid.tbl(int(table_id))
    if not _sandbox_has_table(cur, snap_schema, table):
        raise ValueError("This table does not exist in the sandbox")
    return table

def _field_cols(cur, snap_schema, table, values):
    """Map {field_id -> value} onto physical field_<id> columns, refusing
    anything that is not an existing field_* column of the sandbox table
    (id/order/trashed and other system columns are not editable here)."""
    cur.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema=%s AND table_name=%s",
        (snap_schema, table),
    )
    present = {r[0] for r in cur.fetchall()}
    cols, vals = [], []
    for k, v in (values or {}).items():
        col = "field_{}".format(int(k))
        if col not in present:
            raise ValueError("Unknown field {}".format(k))
        cols.append(col)
        vals.append(v)
    return cols, vals

def _db_msg(e):
    return (getattr(getattr(e, "diag", None), "message_primary", None) or str(e))[:200]

def edit_sandbox_row(tenant_id, snap_schema, table_id, row_id, values, current):
    """Update one sandbox row's field cells (what-if). Values arrive as text
    and Postgres assignment-casts them to the column type — a bad literal
    (e.g. letters into a number column) surfaces as a 400 with the DB message."""
    if not values:
        raise ValueError("Nothing to update")
    conn = _conn()
    try:
        try:
            with conn, conn.cursor() as cur:
                _ensure_registry(cur)
                table = _sandbox_write_target(cur, tenant_id, snap_schema, table_id)
                cols, vals = _field_cols(cur, snap_schema, table, _checked(cur, snap_schema, table, table_id, row_id, values, tenant_id, current))
                sets = sql.SQL(", ").join(
                    sql.SQL("{} = %s").format(sql.Identifier(c)) for c in cols)
                cur.execute(
                    sql.SQL("UPDATE {}.{} SET {} WHERE id = %s").format(
                        sql.Identifier(snap_schema), sql.Identifier(table), sets),
                    vals + [int(row_id)],
                )
                if cur.rowcount == 0:
                    raise ValueError("Row not found in the sandbox")
        except psycopg2.Error as e:
            raise ValueError(_db_msg(e))
    finally:
        conn.close()
    audit.log_change(
        "recovery_sandbox_edit", int(table_id), int(row_id),
        {"snap_schema": snap_schema, "fields": sorted((values or {}).keys())},
        current, source="recovery",
    )
    return {"ok": True, "row_id": int(row_id)}

def add_sandbox_row(tenant_id, snap_schema, table_id, values, current):
    """Insert a what-if row into the sandbox table. The new id is allocated
    above BOTH the sandbox and the live max, so a later cherry-pick can never
    collide with (and silently overwrite) an untouched live row. The sandbox
    copy carries NO column defaults (the keep-set extract drops them), so every
    NOT NULL column the user did not provide is filled with a type-appropriate
    zero value (now() for timestamps, false, 0, '' ...). Live sequences are
    never consumed."""
    conn = _conn()
    try:
        try:
            with conn, conn.cursor() as cur:
                _ensure_registry(cur)
                table = _sandbox_write_target(cur, tenant_id, snap_schema, table_id)
                cols, vals = _field_cols(cur, snap_schema, table, _checked(cur, snap_schema, table, table_id, None, values, tenant_id, current))
                cur.execute(
                    sql.SQL("SELECT GREATEST("
                            "(SELECT COALESCE(MAX(id),0) FROM {snap}.{tbl}),"
                            "(SELECT COALESCE(MAX(id),0) FROM public.{tbl})) + 1").format(
                        snap=sql.Identifier(snap_schema), tbl=sql.Identifier(table)))
                new_id = int(cur.fetchone()[0])
                # fill NOT NULL columns that have no default in the sandbox copy
                cur.execute(
                    "SELECT column_name, data_type FROM information_schema.columns "
                    "WHERE table_schema=%s AND table_name=%s AND is_nullable='NO' "
                    "AND column_default IS NULL",
                    (snap_schema, table),
                )
                have = set(cols) | {"id"}
                now = datetime.now(timezone.utc)
                for cname, dtype in cur.fetchall():
                    if cname in have:
                        continue
                    if cname == "order":
                        v = new_id
                    elif dtype == "boolean":
                        v = False
                    elif dtype in ("integer", "bigint", "smallint", "numeric",
                                   "double precision", "real"):
                        v = 0
                    elif dtype.startswith("timestamp") or dtype == "date":
                        v = now
                    elif dtype in ("text", "character varying", "character"):
                        v = ""
                    elif dtype in ("json", "jsonb"):
                        v = "[]"
                    else:
                        raise ValueError(
                            "Column {} ({}) needs a value".format(cname, dtype))
                    cols.append(cname)
                    vals.append(v)
                ins_cols = [sql.Identifier("id")] + [sql.Identifier(c) for c in cols]
                ph = sql.SQL(", ").join(sql.SQL("%s") for _ in range(len(cols) + 1))
                cur.execute(
                    sql.SQL("INSERT INTO {}.{} ({}) VALUES ({})").format(
                        sql.Identifier(snap_schema), sql.Identifier(table),
                        sql.SQL(", ").join(ins_cols), ph),
                    [new_id] + vals,
                )
        except psycopg2.Error as e:
            raise ValueError(_db_msg(e))
    finally:
        conn.close()
    audit.log_change(
        "recovery_sandbox_add", int(table_id), new_id,
        {"snap_schema": snap_schema, "fields": sorted((values or {}).keys())},
        current, source="recovery",
    )
    return {"ok": True, "row_id": new_id}

def delete_sandbox_rows(tenant_id, snap_schema, table_id, row_ids, current):
    """Delete rows from the sandbox copy (what-if). Live is untouched — a
    deleted sandbox row simply stops being restorable and counts as 'added
    after backup' in the table diff."""
    ids = sorted({int(r) for r in (row_ids or [])})[:_ROW_LIMIT]
    if not ids:
        raise ValueError("No rows selected")
    conn = _conn()
    try:
        try:
            with conn, conn.cursor() as cur:
                _ensure_registry(cur)
                table = _sandbox_write_target(cur, tenant_id, snap_schema, table_id)
                cur.execute(
                    sql.SQL("DELETE FROM {}.{} WHERE id = ANY(%s)").format(
                        sql.Identifier(snap_schema), sql.Identifier(table)),
                    (ids,),
                )
                deleted = cur.rowcount
        except psycopg2.Error as e:
            raise ValueError(_db_msg(e))
    finally:
        conn.close()
    audit.log_change(
        "recovery_sandbox_delete", int(table_id), None,
        {"snap_schema": snap_schema, "deleted": deleted, "row_ids": ids},
        current, source="recovery",
    )
    return {"ok": True, "deleted": deleted}

def diff_table(tenant_id, snap_schema, table_id):
    """Sandbox vs live for one table (T71-S2). lost = in the backup but deleted
    from live since, still in the trash or not (T2634) · changed = present in
    both, data differs · added = in live, not in the backup (a full-table restore
    deletes these — the UI surfaces that count before the confirm). Rows that were
    already deleted in the backup are not counted anywhere."""
    table_id = int(table_id)
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure_registry(cur)
            if not _owned_schema(cur, tenant_id, snap_schema):
                raise ValueError(COPY_GONE)
            require_table_in_tenant(table_id, tenant_id)
            table = _sid.tbl(table_id)
            if not _sandbox_has_table(cur, snap_schema, table):
                raise ValueError("Table not present in this recovery point")
            snap_t, live_t = sql.Identifier(snap_schema), sql.Identifier(table)
            n = _rt.row_sets(cur, snap_schema, table)
            cur.execute(sql.SQL("SELECT count(*) FROM {}.{} WHERE NOT trashed").format(snap_t, live_t))
            snap_total = int(cur.fetchone()[0] or 0)
            cur.execute(sql.SQL("SELECT count(*) FROM public.{} WHERE NOT trashed").format(live_t))
            live_total = int(cur.fetchone()[0] or 0)
            return {"table_id": table_id, "lost": len(n["missing"]) + len(n["revived"]),
                    "changed": len(n["changed"]), "added": len(n["extra"]) + len(n["to_trash"]),
                    "snap_total": snap_total, "live_total": live_total}
    finally:
        conn.close()

# --------------------------------------------------------------------------- #
# Bring-back to live (cherry-pick rows / whole table) + undo
# --------------------------------------------------------------------------- #
def _shared_columns(cur, schema_a, schema_b, table):
    cur.execute("SELECT column_name FROM information_schema.columns "
                "WHERE table_schema=%s AND table_name=%s", (schema_a, table))
    a = {r[0] for r in cur.fetchall()}
    cur.execute("SELECT column_name FROM information_schema.columns "
                "WHERE table_schema=%s AND table_name=%s", (schema_b, table))
    b = {r[0] for r in cur.fetchall()}
    return a & b

# T71-S2: columns whose differences are NOT meaningful data changes for the
# diff. field_* columns and `trashed` stay in the comparison: rows_edited_since
# must see a row somebody deleted. "Changed" drops it (recovery_trash, T2634).
_SKIP_COMPARE = {"id", "order", "created_on", "updated_on",
                 "created_by_id", "last_modified_by_id"}

def _compare_cols(cur, snap_schema, table):
    """Shared columns that participate in the changed-row comparison (T71-S2)."""
    cols = _shared_columns(cur, snap_schema, "public", table)
    return sorted(c for c in cols if c not in _SKIP_COMPARE)

def _changed_pred(collist):
    """ROW(s.…) IS DISTINCT FROM ROW(l.…) over the compare columns; false when
    only id is shared (nothing comparable ⇒ nothing counts as changed)."""
    if not collist:
        return sql.SQL("false")
    s_row = sql.SQL(", ").join(sql.SQL("s.") + sql.Identifier(c) for c in collist)
    l_row = sql.SQL(", ").join(sql.SQL("l.") + sql.Identifier(c) for c in collist)
    return sql.SQL("ROW({}) IS DISTINCT FROM ROW({})").format(s_row, l_row)

def _upsert_sql(table, src_schema, collist):
    """INSERT ... SELECT ... FROM src_schema.table WHERE id=ANY(%s) ON CONFLICT.
    Falls back to DO NOTHING when id is the only shared column."""
    cols = sql.SQL(", ").join(sql.Identifier(c) for c in collist)
    if len(collist) > 1:
        setc = sql.SQL(", ").join(
            sql.SQL("{0}=EXCLUDED.{0}").format(sql.Identifier(c)) for c in collist if c != "id")
        tail = sql.SQL("ON CONFLICT (id) DO UPDATE SET {}").format(setc)
    else:
        tail = sql.SQL("ON CONFLICT (id) DO NOTHING")
    return sql.SQL("INSERT INTO public.{tbl} ({cols}) "
                   "SELECT {cols} FROM {src}.{tbl} WHERE id = ANY(%s) {tail}").format(
        tbl=sql.Identifier(table), cols=cols, src=sql.Identifier(src_schema), tail=tail)

# ── junctions: the half of a row that does not live in the row (T1748) ──────
#
# A row's LINKS and its MULTI-SELECT choices are not columns. They sit in side
# tables -- database_relation_<rid> and database_multipleselect_<fid> -- so the
# column-wise upsert below restored a row and left both empty, with no sign that
# anything was missing. help/admin/recovery.md promised a cherry-pick with no
# caveats, and the audit found the promise false.
#
def restore_rows(tenant_id, snap_schema, table_id, row_ids, current):
    """Cherry-pick rows from the sandbox back into live. Auto-snapshots live first
    (the undo anchor), then upserts by id, recording the insert/update split."""
    table_id = int(table_id)
    row_ids = [int(x) for x in (row_ids or [])]
    if not row_ids:
        raise ValueError("No rows selected")
    actor = _actor(current)

    # 1. checks (read-only)
    cc = _conn()
    try:
        with cc, cc.cursor() as cur:
            _ensure_registry(cur)
            if not _owned_schema(cur, tenant_id, snap_schema):
                raise ValueError(COPY_GONE)
    finally:
        cc.close()
    require_table_for_restore(table_id, tenant_id)  # raises 404 if not the tenant's live table

    # 2. auto-snapshot live = the "undo last restore" anchor
    undo = sm.create_snapshot(tenant_id, "Before restore · table {}".format(table_id), actor)
    undo_schema = undo["schema_name"]

    # 3. compute set + insert/update split, upsert, record — one transaction
    conn = _conn()
    conn.autocommit = False
    try:
        with conn.cursor() as cur:
            table = _sid.tbl(table_id)
            # T2634: a row that was already deleted in the backup is not offered, so
            # it is not restored either -- that would delete the live one.
            cur.execute(sql.SQL("SELECT id FROM {}.{} WHERE id = ANY(%s) AND NOT trashed").format(
                sql.Identifier(snap_schema), sql.Identifier(table)), (row_ids,))
            snap_ids = [r[0] for r in cur.fetchall()]
            if not snap_ids:
                conn.rollback()
                raise ValueError("Selected rows are not present in this recovery point")
            cur.execute(sql.SQL("SELECT id FROM public.{} WHERE id = ANY(%s)").format(
                sql.Identifier(table)), (snap_ids,))
            existing = {r[0] for r in cur.fetchall()}
            updated = [i for i in snap_ids if i in existing]
            inserted = [i for i in snap_ids if i not in existing]
            revived = _rt.trashed_ids(cur, table, updated)   # T2634
            cols = _shared_columns(cur, snap_schema, "public", table)
            collist = ["id"] + sorted(c for c in cols if c != "id")
            cur.execute(_upsert_sql(table, snap_schema, collist), (snap_ids,))
            _sync_id_sequence(cur, table)   # T2435: explicit ids bypass the sequence
            # T1748: the rows are in; now the half of them that is not a column.
            # ORDER MATTERS -- a junction row is a foreign key to a row that has
            # to exist first, so this cannot move above the upsert.
            junctions = _restore_junctions(cur, snap_schema, table_id, snap_ids)
            entries = _rt.settle(cur, table_id, snap_ids)
            cur.execute(
                "INSERT INTO panel.recovery_restores "
                "(tenant_id, snap_schema, table_id, undo_schema, inserted_ids, updated_ids, row_count, "
                "created_by, trash_state) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                (tenant_id, snap_schema, table_id, undo_schema, inserted, updated, len(snap_ids), actor,
                 _rt.state(entries, revived)),
            )
            restore_id = cur.fetchone()[0]
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        conn.close()
    _tables_changed([table_id])
    n_back = len(inserted) + len(revived)      # deleted since, in the trash or not
    n_updated = len(updated) - len(revived)

    audit.log_change(
        "recovery_restore_rows", table_id, None,
        {"snap_schema": snap_schema, "restored": len(snap_ids),
         "inserted": n_back, "updated": n_updated, "undo_schema": undo_schema,
         # T1748: the audit entry carries the junction outcome too. A restore
         # that silently dropped links used to leave no trace that there had
         # been any; now "what did this restore actually do" has one answer.
         "links_moved": junctions["moved"], "links_skipped": junctions["skipped"],
         "link_notes": junctions["notes"]},
        current, source="recovery",
    )
    return {"restored": len(snap_ids), "inserted": n_back, "updated": n_updated,
            "restore_id": restore_id, "undo_schema": undo_schema,
            "undo_snapshot_id": undo.get("id"),
            # T1748: surfaced, not buried -- the caller shows `link_notes` so a
            # partial restore says which field lost what and why.
            "links_moved": junctions["moved"], "links_skipped": junctions["skipped"],
            "link_notes": junctions["notes"]}

def restore_table(tenant_id, snap_schema, table_id, current):
    """Replace the live table's content with the sandbox version (T71-S2,
    bring-back option C). Auto-snapshots live first, then in one transaction:
    upsert rows that are new/changed in the backup and DELETE live rows created
    after it. The registry records the inserted/changed/deleted split so undo
    is exact (re-inserts the deleted rows from the undo snapshot)."""
    table_id = int(table_id)
    actor = _actor(current)

    # 1. checks + "anything to do?" pre-check (read-only; avoids an orphan
    #    auto-snapshot when live already matches the backup)
    cc = _conn()
    try:
        with cc, cc.cursor() as cur:
            _ensure_registry(cur)
            if not _owned_schema(cur, tenant_id, snap_schema):
                raise ValueError(COPY_GONE)
            require_table_for_restore(table_id, tenant_id)
            table = _sid.tbl(table_id)
            if not _sandbox_has_table(cur, snap_schema, table):
                raise ValueError("Table not present in this recovery point")
    finally:
        cc.close()
    pre = diff_table(tenant_id, snap_schema, table_id)
    if not (pre["lost"] or pre["changed"] or pre["added"]):
        raise ValueError("Live table already matches this recovery point")

    # 2. auto-snapshot live = the "undo" anchor (same order as restore_rows)
    undo = sm.create_snapshot(tenant_id, "Before table restore · table {}".format(table_id), actor)
    undo_schema = undo["schema_name"]

    # 3. recompute the sets authoritatively inside one transaction, apply
    conn = _conn()
    conn.autocommit = False
    try:
        with conn.cursor() as cur:
            live_t = sql.Identifier(table)
            n = _rt.row_sets(cur, snap_schema, table)
            inserted, deleted = n["missing"], n["extra"]
            changed = n["changed"] + n["revived"] + n["to_trash"]   # rows live still holds
            if not (inserted or changed or deleted):
                conn.rollback()
                raise ValueError("Live table already matches this recovery point")
            upsert_ids = inserted + changed
            if upsert_ids:
                cols = _shared_columns(cur, snap_schema, "public", table)
                collist = ["id"] + sorted(c for c in cols if c != "id")
                cur.execute(_upsert_sql(table, snap_schema, collist), (upsert_ids,))
                _sync_id_sequence(cur, table)   # T2435
            if deleted:
                cur.execute(sql.SQL("DELETE FROM public.{} WHERE id = ANY(%s)").format(live_t),
                            (deleted,))
            # T1748: the same junction move as restore_rows, for every row this
            # restore touched. Row restore and table restore are the same
            # promise at two sizes -- fixing one and not the other would mean
            # the links come back only when you happen to tick the boxes.
            junctions = _restore_junctions(cur, snap_schema, table_id, upsert_ids) \
                if upsert_ids else {"moved": 0, "skipped": 0, "notes": []}
            entries = _rt.settle(cur, table_id, upsert_ids + deleted)
            cur.execute(
                "INSERT INTO panel.recovery_restores "
                "(tenant_id, snap_schema, table_id, undo_schema, inserted_ids, updated_ids, "
                "deleted_ids, row_count, created_by, trash_state, mode) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'table') RETURNING id",
                (tenant_id, snap_schema, table_id, undo_schema, inserted, changed, deleted,
                 len(inserted) + len(changed) + len(deleted), actor,
                 _rt.state(entries, n["revived"], n["to_trash"])),
            )
            restore_id = cur.fetchone()[0]
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        conn.close()
    _tables_changed([table_id])
    counts = {"inserted": len(inserted) + len(n["revived"]), "updated": len(n["changed"]),
              "deleted": len(deleted) + len(n["to_trash"])}

    audit.log_change(
        "recovery_restore_table", table_id, None,
        {"snap_schema": snap_schema, **counts, "undo_schema": undo_schema,
         "links_moved": junctions["moved"], "links_skipped": junctions["skipped"],
         "link_notes": junctions["notes"]},
        current, source="recovery",
    )
    return {**counts,
            "restore_id": restore_id, "undo_schema": undo_schema,
            "undo_snapshot_id": undo.get("id"),
            "links_moved": junctions["moved"], "links_skipped": junctions["skipped"],
            "link_notes": junctions["notes"]}

# --------------------------------------------------------------------------- #
# Full tenant restore (T71-S5, bring-back option D)
# --------------------------------------------------------------------------- #
def _schema_tenant_tables(cur, schema, tenant_id):
    """Tenant data-table ids present in SCHEMA (discovered from that schema's
    point-in-time database_table meta, physical presence enforced). Used for
    both the sandbox (restore source) and the undo snapshot (undo source)."""
    app_ids = [int(a) for a in (tenant_app_ids(tenant_id) or [])]
    if not app_ids:
        return []
    cur.execute(
        sql.SQL("SELECT id FROM {}.database_table "
                "WHERE database_id = ANY(%s) AND trashed=false ORDER BY id")
        .format(sql.Identifier(schema)),
        (app_ids,),
    )
    out = []
    for (tid,) in cur.fetchall():
        if _sandbox_has_table(cur, schema, _sid.tbl(tid)):
            out.append(int(tid))
    return out

def _replace_from_schema(cur, src_schema, table, table_id=None, junctions=None,
                         mselect_fixups=None, entries=None, put_back=None):
    """Make public.TABLE identical to SRC_SCHEMA.TABLE (upsert new+changed,
    delete rows absent from the source). Returns (inserted, changed, deleted)
    counts, as the person sees them: a row back from the trash is an inserted
    one. The caller owns the transaction.

    T2634: with `table_id` the trash entries follow the rows (recovery_trash.settle).
    `entries` = a list that takes the entries removed, `put_back` = the entries a
    restore removed, for its Undo.

    T1748: pass `table_id` and the links and multi-select choices come back with
    the rows; leave it out and the behaviour is exactly what it was. This is the
    single place BOTH whole-table paths go through -- the tenant rewind below
    and schema_restore's per-table replace -- so the gap the audit found in two
    files closes once here rather than twice in parallel. `junctions` is an
    accumulator dict ({"moved","skipped","notes"}) because the return shape is
    a 3-tuple every caller unpacks positionally, and widening it to carry a
    report would break them for no gain.
    """
    src_t, live_t = sql.Identifier(src_schema), sql.Identifier(table)
    n = _rt.row_sets(cur, src_schema, table)
    deleted = n["extra"]
    upsert_ids = n["missing"] + n["revived"] + n["changed"] + n["to_trash"]
    if upsert_ids:
        cols = _shared_columns(cur, src_schema, "public", table)
        collist = ["id"] + sorted(c for c in cols if c != "id")
        cur.execute(_upsert_sql(table, src_schema, collist), (upsert_ids,))
        _sync_id_sequence(cur, table)   # T2435: tenant rewind, structure restore, their undo
    if deleted:
        cur.execute(sql.SQL("DELETE FROM public.{} WHERE id = ANY(%s)").format(live_t),
                    (deleted,))
    def _collect(rep):
        if junctions is None:
            return
        junctions["moved"] = junctions.get("moved", 0) + rep["moved"]
        junctions["skipped"] = junctions.get("skipped", 0) + rep["skipped"]
        junctions.setdefault("notes", []).extend(rep["notes"])

    if table_id is not None and upsert_ids:
        _collect(_restore_junctions(cur, src_schema, table_id, upsert_ids,
                                    mselect_fixups=mselect_fixups))   # T1771
    # T1771 -- A REBUILT FIELD HAS NO ROW CHANGES TO RIDE ON, and that is why the
    # pass above was not enough on its own. It is gated on `upsert_ids`, which is
    # right for a link: a row whose columns match the point has not been touched
    # and its links are left alone. It is wrong for a multiple-select field the
    # structural restore just re-created, because THE JUNCTION IS THE VALUE -- the
    # new field's junction is empty, no row changed, and the restore reported
    # "0 inserted, 0 updated" while every value stayed gone. Measured on the
    # sandbox 2026-09-20 with the rest of this ticket already in place:
    # recreated_fields 1, rows unchanged, tags empty.
    # So the rebuilt fields get a SECOND pass over the rows the first did not
    # cover -- narrowed to those fields, because re-laying every link of every
    # unchanged row is a different decision and not this one.
    if table_id is not None and mselect_fixups:
        # only rows live has: one purged from the trash since has no row to point at
        cur.execute(sql.SQL("SELECT s.id FROM {s}.{t} s JOIN public.{t} l ON l.id = s.id")
                    .format(s=src_t, t=live_t))
        done = set(upsert_ids)
        rest = [r[0] for r in cur.fetchall() if r[0] not in done]
        if rest:
            _collect(_restore_junctions(cur, src_schema, table_id, rest,
                                        mselect_fixups=mselect_fixups,
                                        only_fields=list(mselect_fixups)))
    if table_id is not None:
        removed = _rt.settle(cur, table_id, n["missing"] + n["revived"] + n["to_trash"] + deleted,
                             put_back)
        if entries is not None:
            entries.extend(removed)
    return (len(n["missing"]) + len(n["revived"]), len(n["changed"]),
            len(deleted) + len(n["to_trash"]))

def restore_tenant(tenant_id, snap_schema, confirm, current):
    """Bring-back option D: rewind EVERY tenant table to the recovery point.
    Destructive by nature (changes made after the point are lost), so the
    server itself enforces the type-to-confirm (confirm must equal the tenant
    id — the UI gate alone is not trusted). One tenant-wide auto-snapshot is
    the undo anchor; the replace of all tables runs in ONE transaction; undo
    (mode='tenant') replays the same replace with the undo snapshot as the
    source — an exact, symmetric rewind. Tables that exist only in the sandbox
    (deleted from live since the point) are SKIPPED and reported: recreating a
    table is a schema operation that must go through Baserow, not raw SQL."""
    if (confirm or "").strip().lower() != (tenant_id or "").lower():
        raise ValueError("Type the workspace id to confirm a full restore")
    actor = _actor(current)

    # 1. read-only checks + scope + "anything to do?" (no orphan snapshot)
    cc = _conn()
    try:
        with cc, cc.cursor() as cur:
            _ensure_registry(cur)
            if not _owned_schema(cur, tenant_id, snap_schema):
                raise ValueError(COPY_GONE)
            snap_tables = _schema_tenant_tables(cur, snap_schema, tenant_id)
    finally:
        cc.close()
    if not snap_tables:
        raise ValueError("This recovery point has no tables for this workspace")
    tables, skipped = [], []
    for tid in snap_tables:
        try:
            require_table_for_restore(tid, tenant_id)
            tables.append(tid)
        except Exception:
            skipped.append(tid)   # gone from live since the point
    if not tables:
        raise ValueError("None of the recovery point's tables still exist live")
    pending = False
    for tid in tables:
        d = diff_table(tenant_id, snap_schema, tid)
        if d["lost"] or d["changed"] or d["added"]:
            pending = True
            break
    if not pending:
        raise ValueError("Live already matches this recovery point")

    # 2. tenant-wide auto-snapshot = the exact undo anchor
    undo = sm.create_snapshot(tenant_id, "Before workspace restore", actor)
    undo_schema = undo["schema_name"]

    # 3. replace every table — ONE transaction (all or nothing)
    totals = {"inserted": 0, "updated": 0, "deleted": 0}
    touched = 0
    conn = _conn()
    conn.autocommit = False
    try:
        with conn.cursor() as cur:
            _junctions, entries = {"moved": 0, "skipped": 0, "notes": []}, []
            for tid in tables:
                ins, chg, dele = _replace_from_schema(cur, snap_schema, _sid.tbl(tid),
                                                      table_id=tid, junctions=_junctions,
                                                      entries=entries)
                if ins or chg or dele:
                    touched += 1
                totals["inserted"] += ins
                totals["updated"] += chg
                totals["deleted"] += dele
            cur.execute(
                "INSERT INTO panel.recovery_restores "
                "(tenant_id, snap_schema, table_id, undo_schema, row_count, created_by, trash_state, mode) "
                "VALUES (%s,%s,0,%s,%s,%s,%s,'tenant') RETURNING id",
                (tenant_id, snap_schema, undo_schema,
                 totals["inserted"] + totals["updated"] + totals["deleted"], actor,
                 _rt.state(entries)),
            )
            restore_id = cur.fetchone()[0]
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        conn.close()
    _tables_changed(tables)

    audit.log_change(
        "recovery_restore_tenant", 0, None,
        {"snap_schema": snap_schema, "tables": len(tables), "touched": touched,
         "skipped": skipped, "undo_schema": undo_schema, **totals,
         # T1748: a rewind that moved the rows but not their links would say so
         # nowhere at all; a whole-panel restore is the LAST place that silence
         # is acceptable.
         "links_moved": _junctions["moved"], "links_skipped": _junctions["skipped"],
         "link_notes": _junctions["notes"][:20]},
        current, source="recovery",
    )
    return {"tables": len(tables), "touched": touched, "skipped": skipped,
            "restore_id": restore_id, "undo_schema": undo_schema,
            "undo_snapshot_id": undo.get("id"), **totals,
            "links_moved": _junctions["moved"], "links_skipped": _junctions["skipped"],
            "link_notes": _junctions["notes"][:20]}

def list_restores(tenant_id):
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure_registry(cur)
            cur.execute(
                "SELECT r.id, r.table_id, r.row_count, r.created_at, r.undone, r.undone_at, "
                "cardinality(r.inserted_ids), cardinality(r.updated_ids), "
                "cardinality(r.deleted_ids), r.mode, jsonb_array_length(r.schema_actions), t.name, "
                "COALESCE(jsonb_array_length(r.trash_state->'revived'), 0), "
                "COALESCE(jsonb_array_length(r.trash_state->'to_trash'), 0) "
                "FROM panel.recovery_restores r LEFT JOIN public.database_table t ON t.id = r.table_id "
                "WHERE r.tenant_id=%s ORDER BY r.created_at DESC LIMIT 30",
                (tenant_id,),
            )
            return [{
                "id": r[0], "table_id": r[1], "table_name": r[11], "row_count": r[2],
                "created_at": r[3].isoformat() if r[3] else None,
                "undone": r[4], "undone_at": r[5].isoformat() if r[5] else None,
                # T2634: updated_ids holds the rows that came from and went to the trash too
                "inserted": (r[6] or 0) + r[12], "updated": (r[7] or 0) - r[12] - r[13],
                "deleted": (r[8] or 0) + r[13], "mode": r[9] or "rows",
                # T1069: how many FIELDS a structure restore moved — without it
                # the Recovery list renders a schema restore as "table 0".
                "schema_fields": r[10] or 0,
            } for r in cur.fetchall()]
    finally:
        conn.close()

def undo_restore(tenant_id, restore_id, current):
    """Reverse a bring-back: delete rows it inserted, revert rows it updated to
    their pre-restore values (from the auto-snapshot)."""
    restore_id = int(restore_id)

    # T1069-S3: a structure restore is undone in two steps that CANNOT share a
    # transaction. The field half travels through Baserow's REST API on its own
    # connection, so it has to finish before we open a transaction that takes
    # locks on the very tables it is altering — and it has to come first anyway,
    # so the columns are back before the rows that fill them arrive.
    schema_undo_failed = []
    # T2435: CLAIM the restore before anything moves. This used to read
    # `undone=false` here and flip it only at the very end, so two Undo clicks
    # (two tabs, a double click, a retry after a slow answer) both passed the
    # read and both ran: the structure half deleted/re-patched fields twice and
    # the row half replayed twice. One conditional UPDATE is the only reader that
    # can win; the loser gets the ordinary "already undone" answer. If the undo
    # then FAILS, the claim is handed back (_release_claim) so it can be retried.
    cc = _conn()
    try:
        with cc, cc.cursor() as cur0:
            _ensure_registry(cur0)
            cur0.execute(
                "UPDATE panel.recovery_restores SET undone=true, undone_at=now() "
                "WHERE id=%s AND tenant_id=%s AND undone=false "
                "RETURNING mode, schema_actions", (restore_id, tenant_id))
            r0 = cur0.fetchone()
    finally:
        cc.close()
    if not r0:
        raise ValueError("Restore not found or already undone")
    try:
        # T2417 follow-up: the state the Undo is about to change, kept FIRST, so
        # the Undo can itself be taken back (Snapshots, restore with data). No
        # snapshot, no Undo: an Undo that cannot be reversed is what the review
        # of 12935db9a found.
        from .restore_undo import snapshot_before_undo
        _up.require_anchor(tenant_id, restore_id)   # T2459: asked before anything moves
        try:
            pre = snapshot_before_undo(tenant_id, restore_id, _actor(current))
        except Exception as e:
            raise ValueError("Could not keep the current state before Undo (%s); "
                             "nothing was changed" % type(e).__name__) from e
        return _undo_claimed(tenant_id, restore_id, r0, current, pre)
    except BaseException as e:
        _release_claim(tenant_id, restore_id)
        if isinstance(e, Exception) and not isinstance(e, _up.AnchorGone) \
                and _up.is_halfway(tenant_id, restore_id):
            raise _up.halfway(restore_id, r0[0], current) from e
        raise


def _release_claim(tenant_id, restore_id):
    """Hand a claimed restore back after a failed undo (see undo_restore)."""
    try:
        c = _conn()
        try:
            with c, c.cursor() as cur:
                cur.execute("UPDATE panel.recovery_restores SET undone=false, undone_at=NULL "
                            "WHERE id=%s AND tenant_id=%s", (restore_id, tenant_id))
        finally:
            c.close()
    except Exception:
        swallow("recovery_restore.undo_release_claim", restore_id=restore_id)


def _undo_claimed(tenant_id, restore_id, r0, current, pre=None):
    schema_undo_failed = []
    fields_plan, put_back = [], {}
    if r0[0] in ("schema+rows", "schema"):
        fields_plan, put_back, schema_undo_failed = _up.undo_fields(
            tenant_id, restore_id, r0[0], r0[1])

    conn = _conn()
    conn.autocommit = False
    try:
        with conn.cursor() as cur:
            _ensure_registry(cur)
            cur.execute(
                "SELECT table_id, undo_schema, inserted_ids, updated_ids, deleted_ids, mode, "
                "snap_schema, trash_state FROM panel.recovery_restores WHERE id=%s AND tenant_id=%s FOR UPDATE",
                (restore_id, tenant_id),
            )
            r = cur.fetchone()
            if not r:
                conn.rollback()
                raise ValueError("Restore not found or already undone")
            table_id, undo_schema, inserted, updated, deleted, mode, snap_schema, trash_state = r
            trash_entries = (trash_state or {}).get("entries") or []      # T2634
            kept_edited = cells_put_back = 0
            inserted = list(inserted or [])
            updated = list(updated or [])
            deleted = list(deleted or [])
            cur.execute("SELECT 1 FROM information_schema.schemata WHERE schema_name=%s",
                        (undo_schema,))
            if not cur.fetchone():
                conn.rollback()
                raise ValueError("Undo snapshot is no longer available")
            _undo_junctions = {"moved": 0, "skipped": 0, "notes": []}
            _undo_tables = [table_id]
            if mode == "schema":
                # T2417: a STRUCTURE-ONLY restore wrote no rows, so its undo must
                # not replay whole tables either (that would remove every row
                # added since the restore). Only the columns of the fields it
                # patched come back from the pre-restore snapshot.
                # Follow-up: and only the cells it changed that nobody edited since.
                from . import schema_restore_values as _srv
                _w, _f = _srv.undo_patched_columns(cur, undo_schema, r0[1] or [], put_back)
                schema_undo_failed = list(schema_undo_failed) + _f
                _undo_tables = sorted({int(a.get("table_id") or 0) for a in (r0[1] or [])
                                       if a.get("table_id")})
                inserted, updated, deleted = [], [], []
                cells_put_back = _w
            elif mode in ("tenant", "schema+rows"):
                # T71-S5: a workspace restore is undone symmetrically — replay
                # the same all-tables replace with the undo snapshot (the exact
                # pre-restore state) as the source. T1069-S3: a structure
                # restore ends the same way, its field half already undone above.
                t_ins = t_chg = t_del = 0
                for tid in _schema_tenant_tables(cur, undo_schema, tenant_id):
                    try:
                        require_table_for_restore(int(tid), tenant_id)
                    except Exception:
                        continue
                    # T1748: an undo that puts the rows back but not their
                    # links is not an undo -- it restores the state minus the
                    # half this ticket is about.
                    i, c, d = _replace_from_schema(cur, undo_schema, _sid.tbl(tid),
                                                   table_id=tid, junctions=_undo_junctions,
                                                   put_back=trash_entries)
                    t_ins += i; t_chg += c; t_del += d
                    _undo_tables.append(tid)
                inserted, updated, deleted = [0] * t_del, [0] * t_chg, [0] * t_ins
                # (only the counts matter for the audit line below)
            else:
                require_table_for_restore(int(table_id), tenant_id)
                table = _sid.tbl(table_id)
                # T2417 follow-up: a row somebody edited (or deleted) after the
                # restore no longer holds what the restore wrote; the Undo leaves
                # it as it is and counts it. Unknown (recovery point gone): the
                # old behaviour, with the snapshot taken before this Undo.
                from .restore_undo import rows_edited_since
                edited = rows_edited_since(cur, snap_schema, table,
                                           list(inserted) + list(updated))
                if edited:
                    kept_edited = len(edited)
                    inserted = [i for i in inserted if i not in edited]
                    updated = [i for i in updated if i not in edited]
                if inserted:
                    cur.execute(sql.SQL("DELETE FROM public.{} WHERE id = ANY(%s)").format(
                        sql.Identifier(table)), (inserted,))
                if updated or deleted:
                    cols = _shared_columns(cur, undo_schema, "public", table)
                    collist = ["id"] + sorted(c for c in cols if c != "id")
                    if updated:
                        cur.execute(_upsert_sql(table, undo_schema, collist), (updated,))
                    if deleted:
                        # T71-S2: rows a table-restore deleted — bring them back
                        # from the pre-restore snapshot
                        cur.execute(_upsert_sql(table, undo_schema, collist), (deleted,))
                    _sync_id_sequence(cur, table)   # T2435
                    # T1748: and their junctions, from the same pre-restore
                    # snapshot, for exactly the rows just put back.
                    _r = _restore_junctions(cur, undo_schema, int(table_id),
                                            list(updated) + list(deleted))
                    _undo_junctions["moved"] += _r["moved"]
                    _undo_junctions["skipped"] += _r["skipped"]
                    _undo_junctions["notes"].extend(_r["notes"])
                _rt.settle(cur, int(table_id), inserted + updated + deleted, trash_entries)
            _up.clear_state(cur, tenant_id, restore_id)
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        conn.close()
    _tables_changed(_undo_tables)

    from .restore_undo import undo_counts
    counts = undo_counts(mode, fields_plan, cells_put_back, inserted, updated, deleted,
                         kept_edited, pre, trash_state)
    audit.log_change(
        "recovery_undo_restore", int(table_id), None,
        {"restore_id": restore_id, "mode": mode, **counts,
         "schema_undo_failed": schema_undo_failed,
         "links_moved": _undo_junctions["moved"],
         "links_skipped": _undo_junctions["skipped"]},
        current, source="recovery",
    )
    return {"undone": True, "mode": mode, **counts, "schema_undo_failed": schema_undo_failed}