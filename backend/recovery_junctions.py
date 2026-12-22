# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/recovery_junctions.py -- T1748, extended T1771.

A ROW IS NOT ONLY ITS COLUMNS. Its links live in database_relation_<rid> and its
multiple-select choices in database_multipleselect_<fid>, so a column-wise upsert
"restores a row" and hands back a row with both emptied. This module is the half
of a restore that puts those back, for every path that restores rows: one row, one
table, one tenant, and the structural restore.

Carved out of recovery_restore.py (T1771) when that file crossed its 900-line
watch line. A seam by the test the gate itself names: this block reads `_sid`,
psycopg2's `sql` and the schema probe below it, hands back a report, and nothing
in it reads anything defined further down in the file it came from.

`_sandbox_has_table` moved with it, and lives here rather than staying behind,
because this is where it is asked most and most consequentially -- twice per field,
once about the POINT and once about LIVE, and the two answers mean different things
("the backup does not carry this" against "the field is gone now"). The row and
table restores import it from here; the dependency runs one way only.
"""
from psycopg2 import sql

from . import sql_ident as _sid


def _sandbox_has_table(cur, snap_schema, table):
    cur.execute("SELECT 1 FROM information_schema.tables "
                "WHERE table_schema=%s AND table_name=%s", (snap_schema, table))
    return cur.fetchone() is not None


# WHAT THE POINT CONTAINS IS ASKED, NOT ASSUMED. A snapshot made by the panel
# before this ticket froze relations but never multi-select junctions; a recovery
# sandbox is built by the external PITR helper restoring the whole cluster, so it
# holds every junction and always did. No flag written at create time can
# describe both -- but the presence of the table answers for either, and for the
# third case too (a junction whose copy hit the swallow path). So the probe is
# the contract, and a junction the point does not carry is REPORTED, never
# silently treated as "the row had none".

def _link_junctions(cur, table_id):
    """Live link fields of one table -> (label, junction, src col, tgt col,
    far table). `far table` is where the ids on the other side must still
    exist; column naming (including the self-referential from_/to_ case) comes
    from sql_ident, never rebuilt here."""
    cur.execute(
        "SELECT f.id, f.name, lrf.link_row_relation_id, lrf.link_row_table_id, "
        "       lrf.link_row_related_field_id "
        "FROM database_linkrowfield lrf "
        "JOIN database_field f ON f.id = lrf.field_ptr_id "
        "WHERE f.table_id = %s AND f.trashed = false "
        "AND lrf.link_row_relation_id IS NOT NULL",
        (int(table_id),))
    out = []
    for fid, fname, rid, rtid, rfid in cur.fetchall():
        src, tgt = _sid.link_relation_cols(table_id, rtid, fid, rfid)
        out.append((fname or "link", _sid.rel(rid), src, tgt, _sid.tbl(rtid), int(fid)))
    return out


def _mselect_junctions(cur, table_id):
    """Live multiple-select fields of one table, same tuple shape. The far side
    is an OPTION, so the existence check runs against database_selectoption --
    an option deleted since the point is exactly as unrestorable as a deleted
    row, and is reported the same way."""
    cur.execute(
        "SELECT f.id, f.name FROM database_field f "
        "JOIN django_content_type ct ON ct.id = f.content_type_id "
        "WHERE f.table_id = %s AND f.trashed = false "
        "AND ct.model = 'multipleselectfield'",
        (int(table_id),))
    out = []
    for fid, fname in cur.fetchall():
        src, tgt = _sid.mselect_cols(fid, table_id)
        # T1771: the FIELD ID rides along. The caller needs it to look up what a
        # structural restore had to do to this field -- a junction whose field was
        # RE-CREATED sits in the point under the old id, in both the table name and
        # the option column, and its option ids are the point's.
        out.append((fname or "multi-select", _sid.mselect(fid), src, tgt,
                    "database_selectoption", int(fid)))
    return out


def _restore_one_junction(cur, snap_schema, junction, src, tgt, far, row_ids,
                          option_map=None, snap_junction=None, snap_tgt=None):
    """Move one junction's rows for `row_ids` from the point into live.

    Returns (moved, skipped, reason). The live side is cleared FIRST for exactly
    these rows: restoring a row means restoring the links it had at the point,
    not merging them with whatever it has now -- the same semantics the column
    upsert already has. A pair whose far end no longer exists in live is left
    out and counted; inserting it would violate the FK, and skipping it in
    silence is what this whole ticket is about.

    T1771 -- THE THREE ARGUMENTS FOR A FIELD A STRUCTURAL RESTORE HAD TO REBUILD.
    A multiple-select field that was DELETED and re-created by schema_restore
    comes back with a new id, and the id is in every name: the point holds
    `database_multipleselect_<OLD>` with an option column named after the OLD
    field, while live has both named after the new one. So `snap_junction` and
    `snap_tgt` say where to READ when that differs from where to WRITE; without
    them the lookup misses entirely and the field is reported as "not in this
    recovery point" -- which is true of the NAME and false of the DATA.
    `option_map` is the second half: the pairs carry the POINT's option ids, and
    a re-created option has a new one (database_selectoption has no `trashed`
    column, so Baserow allocates rather than restores an id -- see
    schema_restore._option_map). An unmapped pair is dropped by the far-side
    check below, correctly and uselessly.

    ⚠ The map is applied through a LEFT JOIN over `unnest`, not a branch: with no
    map the join matches nothing, COALESCE falls through to the stored id, and
    the statement is the one that ran before this argument existed. One path, so
    the no-map case cannot drift from the mapped one.
    """
    snap_junction = snap_junction or junction
    snap_tgt = snap_tgt or tgt
    if not _sandbox_has_table(cur, snap_schema, snap_junction):
        return 0, 0, "not in this recovery point"
    if not _sandbox_has_table(cur, "public", junction):
        return 0, 0, "the field no longer exists in live"
    olds = [int(k) for k in (option_map or {})]
    news = [int(v) for v in (option_map or {}).values()]
    ident = {"j": sql.Identifier(junction), "sj": sql.Identifier(snap_junction),
             "src": sql.Identifier(src), "tgt": sql.Identifier(tgt),
             "stgt": sql.Identifier(snap_tgt), "far": sql.Identifier(far),
             "snap": sql.Identifier(snap_schema)}
    cur.execute(sql.SQL(
        "SELECT count(*) FROM {snap}.{sj} s "
        "LEFT JOIN unnest(%s::int[], %s::int[]) AS m(old_id, new_id) ON m.old_id = s.{stgt} "
        "WHERE s.{src} = ANY(%s) "
        "AND COALESCE(m.new_id, s.{stgt}) NOT IN (SELECT id FROM public.{far})"
    ).format(**ident), (olds, news, row_ids))
    skipped = int(cur.fetchone()[0] or 0)
    cur.execute(sql.SQL("DELETE FROM public.{j} WHERE {src} = ANY(%s)").format(**ident), (row_ids,))
    # id is NOT carried over: the point's junction ids can collide with live
    # rows that belong to OTHER source rows, which the delete above did not
    # touch. The pair is the data; the surrogate key is not.
    # DISTINCT because a map can send two point ids to one live id; the pair is
    # the data, so a repeat is nothing, and the junction's unique index would
    # refuse it.
    cur.execute(sql.SQL(
        "INSERT INTO public.{j} ({src}, {tgt}) "
        "SELECT DISTINCT s.{src}, COALESCE(m.new_id, s.{stgt}) FROM {snap}.{sj} s "
        "LEFT JOIN unnest(%s::int[], %s::int[]) AS m(old_id, new_id) ON m.old_id = s.{stgt} "
        "WHERE s.{src} = ANY(%s) "
        "AND COALESCE(m.new_id, s.{stgt}) IN (SELECT id FROM public.{far})"
    ).format(**ident), (olds, news, row_ids))
    return cur.rowcount or 0, skipped, ""


def _restore_junctions(cur, snap_schema, table_id, row_ids, mselect_fixups=None,
                       only_fields=None):
    """Every junction of one table, for the rows just restored. Returns a report
    the caller hands back to the UI: what moved, and what could not, with the
    reason attached to the FIELD NAME the person recognises.

    T1771: `only_fields` narrows the sweep to named live field ids -- for the
    second pass over rows that did NOT change, where the only thing that can have
    lost its values is a field the structural restore just rebuilt. Without the
    narrowing that pass would also re-lay every LINK of every unchanged row, which
    is a different decision and not this ticket's.

    T1771: `mselect_fixups` is {live_field_id: (old_field_id_or_None, option_map)}
    -- what a STRUCTURAL restore had to do to a multiple-select field a moment
    ago, and therefore what its junction needs to be read correctly. Absent (the
    ordinary row restore, which changes no schema) the call is exactly what it
    was."""
    report = {"moved": 0, "skipped": 0, "notes": []}
    fixups = mselect_fixups or {}
    wanted = set(only_fields) if only_fields is not None else None
    for label, junction, src, tgt, far, fid in (_link_junctions(cur, table_id)
                                                + _mselect_junctions(cur, table_id)):
        if wanted is not None and fid not in wanted:
            continue
        old_fid, option_map = fixups.get(fid, (None, None))
        snap_junction = _sid.mselect(old_fid) if old_fid else None
        snap_tgt = _sid.mselect_cols(old_fid, table_id)[1] if old_fid else None
        moved, skipped, reason = _restore_one_junction(
            cur, snap_schema, junction, src, tgt, far, row_ids,
            option_map=option_map, snap_junction=snap_junction, snap_tgt=snap_tgt)
        report["moved"] += moved
        report["skipped"] += skipped
        if reason:
            report["notes"].append("{}: {}".format(label, reason))
        elif skipped:
            report["notes"].append(
                "{}: {} link(s) point at rows that are gone from live and were not "
                "restored".format(label, skipped))
    return report
