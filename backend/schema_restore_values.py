# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/schema_restore_values.py  (T2417)
# The VALUE half of a structure-only snapshot restore and of its Undo, split out
# of schema_restore.py (size cap). schema_restore decides WHAT changes in the
# structure; this module makes sure no value is lost on the way:
#   merged_options         -- select options added since the point are kept
#   structure_only_values  -- a recreated field is filled from the point, for the
#                             rows that exist on both sides only
#   undo_patched_columns   -- the Undo puts back only the cells the restore
#                             changed and nobody edited since (restore_undo)
from psycopg2 import sql

from .public_errors import bulk_error_text   # T2513
from . import sql_ident as _sid


def merged_options(point_opts, live_opts):
    """The point's options, in the point's order, then live options the point
    does not have. A point option that was deleted and re-created since (same
    VALUE, new id) takes the LIVE id, so cells holding it keep their value and
    no duplicate appears; the point's colour wins."""
    live_ids = {int(o["id"]) for o in live_opts}
    live_by_value = {}
    for o in live_opts:
        live_by_value.setdefault(o["value"], o)
    out, used = [], set()
    for o in point_opts:
        oid = int(o["id"])
        if oid not in live_ids and o["value"] in live_by_value \
                and int(live_by_value[o["value"]]["id"]) not in used:
            oid = int(live_by_value[o["value"]]["id"])
        used.add(oid)
        out.append({"id": oid, "value": o["value"], "color": o["color"]})
    for o in live_opts:
        if int(o["id"]) not in used:
            used.add(int(o["id"]))
            out.append({"id": int(o["id"]), "value": o["value"], "color": o["color"]})
    return out


def structure_only_values(cur, snap_schema, actions, junctions):
    """T2417: the values a structure-only restore owes, and nothing else.

    A field that came back from the trash brought its column along. A field that
    had to be RECREATED is empty, so it is filled from the point -- for the rows
    that exist on both sides only, so no row is inserted or rewritten. A
    recreated multiple-select keeps its values in a junction, which
    `_restore_junctions` relays for exactly those fields. Returns cells filled."""
    from .recovery_junctions import _restore_junctions
    filled = 0
    fixups = {}
    for a in actions or []:
        if a.get("op") != "created":
            continue
        filled += _fill_created(cur, snap_schema, a)
        if a.get("point_type") == "multiple_select":
            omap = {int(k): int(v) for k, v in (a.get("option_map") or {}).items()}
            fixups.setdefault(int(a["table_id"]), {})[int(a["field_id"])] = (
                int(a.get("old_field_id") or 0) or None, omap)
    for tid, fx in fixups.items():
        table = _sid.tbl(tid)
        cur.execute("SELECT 1 FROM information_schema.tables "
                    "WHERE table_schema=%s AND table_name=%s", (snap_schema, table))
        if not cur.fetchone():
            continue
        cur.execute(sql.SQL("SELECT s.id FROM {s}.{t} s JOIN public.{t} l ON l.id = s.id")
                    .format(s=sql.Identifier(snap_schema), t=sql.Identifier(table)))
        ids = [r[0] for r in cur.fetchall()]
        if not ids:
            continue
        rep = _restore_junctions(cur, snap_schema, tid, ids, mselect_fixups=fx,
                                 only_fields=list(fx))
        junctions["moved"] += rep["moved"]
        junctions["skipped"] += rep["skipped"]
        junctions["notes"].extend(rep["notes"])
    return filled


_COLUMN_TYPES_SKIP = {"link_row", "multiple_select", "multiple_collaborators",
                      "formula", "count", "rollup", "lookup", "created_on",
                      "created_by", "last_modified", "last_modified_by",
                      "autonumber", "uuid", "button"}


def undo_patched_columns(cur, undo_schema, actions, only_ids):
    """T2417: the row half of undoing a STRUCTURE-ONLY restore.

    Release review of 12935db9a: this used to copy the WHOLE column of every
    patched field back -- after a mere rename too -- so every edit made since
    the restore went back silently. Now ONLY_IDS ({field_id: [row ids]}, from
    restore_undo.plan_fields) names the cells to write: the ones the restore
    itself changed AND nobody edited since. Anything else stays as it is.
    Select cells are re-pointed by option VALUE (an option the type change
    deleted came back with a new id), again only in those rows.
    Returns (cells written, [failures])."""
    from .recovery_junctions import _restore_junctions
    written, failed = 0, []
    for a in actions or []:
        if a.get("op") != "patched":
            continue
        tid, fid = int(a["table_id"]), int(a["field_id"])
        ids = sorted(int(x) for x in (only_ids or {}).get(fid) or [])
        if not ids:
            continue
        before_type = (a.get("before") or {}).get("type")
        table, col = _sid.tbl(tid), _sid.col(fid)
        S, T = sql.Identifier(undo_schema), sql.Identifier(table)
        cur.execute("SAVEPOINT t2417_col")
        try:
            omap = _value_option_map(cur, undo_schema, fid)
            if before_type == "multiple_select":
                cur.execute(sql.SQL("SELECT s.id FROM {s}.{t} s JOIN public.{t} l ON l.id = s.id "
                                    "WHERE s.id = ANY(%s)").format(s=S, t=T), (ids,))
                ids = [r[0] for r in cur.fetchall()]
                if ids:
                    _restore_junctions(cur, undo_schema, tid, ids,
                                       mselect_fixups={fid: (None, omap)}, only_fields=[fid])
                    written += len(ids)
            elif before_type not in _COLUMN_TYPES_SKIP:
                cur.execute("SELECT count(*) FROM information_schema.columns "
                            "WHERE table_name=%s AND column_name=%s "
                            "AND table_schema IN (%s, 'public')", (table, col, undo_schema))
                if int(cur.fetchone()[0]) == 2:
                    C = sql.Identifier(col)
                    cur.execute(sql.SQL(
                        "UPDATE public.{t} l SET {c} = s.{c} FROM {s}.{t} s "
                        "WHERE s.id = l.id AND l.id = ANY(%s) AND l.{c} IS DISTINCT FROM s.{c}")
                        .format(t=T, s=S, c=C), (ids,))
                    written += cur.rowcount or 0
                    if before_type == "single_select":
                        _remap_options(cur, tid, fid, omap, row_ids=ids)
            cur.execute("RELEASE SAVEPOINT t2417_col")
        except Exception as e:
            cur.execute("ROLLBACK TO SAVEPOINT t2417_col")
            failed.append({"field_id": fid, "op": "values", "error": bulk_error_text(e, "schema_restore_values")[:200]})
    return written, failed


def _value_option_map(cur, src_schema, field_id):
    """{src option id: live option id} by VALUE for one select field, for the
    options whose id differs (deleted and re-created in between)."""
    cur.execute("SELECT 1 FROM information_schema.tables "
                "WHERE table_schema=%s AND table_name='database_selectoption'", (src_schema,))
    if not cur.fetchone():
        return {}
    cur.execute(sql.SQL("SELECT id, value FROM {}.database_selectoption WHERE field_id=%s")
                .format(sql.Identifier(src_schema)), (int(field_id),))
    src = cur.fetchall()
    cur.execute("SELECT id, value FROM public.database_selectoption WHERE field_id=%s",
                (int(field_id),))
    live_by_value = {}
    for oid, val in cur.fetchall():
        live_by_value.setdefault(val, int(oid))
    live_ids = set(live_by_value.values())
    out = {}
    for oid, val in src:
        if int(oid) not in live_ids and val in live_by_value:
            out[int(oid)] = live_by_value[val]
    return out


# Types whose value does not live in the field's own column: a link row and a
# multiple select are junction tables (which a snapshot does not freeze at all
# for selects), and the formula family is COMPUTED by Baserow — writing into
# those columns would either miss the data or fight the engine that owns it.
_UNFILLABLE_TYPES = {"link_row", "multiple_select", "multiple_collaborators",
                     "formula", "count", "rollup", "lookup",
                     "created_on", "created_by", "last_modified",
                     "last_modified_by", "autonumber", "uuid", "button"}


def _fill_created(cur, snap_schema, action):
    """Copy a recreated field's values out of the point, from the OLD column
    name into the new one. Returns rows touched."""
    if action.get("point_type") in _UNFILLABLE_TYPES:
        return 0
    table = _sid.tbl(action["table_id"])
    old_col, new_col = _sid.col(action["old_field_id"]), _sid.col(action["field_id"])
    cur.execute("SELECT table_schema, column_name FROM information_schema.columns "
                "WHERE (table_schema=%s AND table_name=%s AND column_name=%s) "
                "   OR (table_schema='public' AND table_name=%s AND column_name=%s)",
                (snap_schema, table, old_col, table, new_col))
    if len({r[0] for r in cur.fetchall()}) != 2:
        return 0
    cur.execute(sql.SQL("UPDATE public.{t} l SET {new} = s.{old} "
                        "FROM {snap}.{t} s WHERE s.id = l.id").format(
        t=sql.Identifier(table), new=sql.Identifier(new_col),
        old=sql.Identifier(old_col), snap=sql.Identifier(snap_schema)))
    return cur.rowcount or 0


def _remap_options(cur, table_id, field_id, option_map, row_ids=None):
    """Point single-select cells at their live option ids, ALL MAPPINGS IN ONE
    STATEMENT. Returns rows touched. A column that is not an integer
    single-select simply matches nothing.

    T2432: this used to send one `UPDATE ... SET c = new WHERE c = old` per
    mapping, and a map can CHAIN -- the live id one point option is matched to
    can itself be the point id of another option (point 10 'A' and 11 'B'; live
    renamed 11 to 'A' and 'B' had to be re-created as 12 -> {10: 11, 11: 12}).
    Run one after the other, the second statement also caught the cells the
    first had just moved, so every 'A' became 'B' and two options merged into
    one -- silently, and undo could not tell them apart afterwards. A single
    CASE reads every cell's ORIGINAL value, so each cell moves exactly once."""
    pairs = sorted((int(k), int(v)) for k, v in (option_map or {}).items()
                   if int(k) != int(v))
    if not pairs:
        return 0
    col = _sid.col(field_id)
    cur.execute("SELECT 1 FROM information_schema.columns "
                "WHERE table_schema='public' AND table_name=%s AND column_name=%s",
                (_sid.tbl(table_id), col))
    if not cur.fetchone():
        return 0
    c = sql.Identifier(col)
    whens = sql.SQL(" ").join(sql.SQL("WHEN %s THEN %s") for _ in pairs)
    params = [x for p in pairs for x in p] + [[o for o, _ in pairs]]
    # ROW_IDS (an Undo): only the rows it just wrote, never a cell edited since.
    only = sql.SQL("")
    if row_ids is not None:
        only = sql.SQL(" AND id = ANY(%s)")
        params.append(list(row_ids))
    cur.execute(sql.SQL("UPDATE public.{t} SET {c} = CASE {c} {whens} ELSE {c} END "
                        "WHERE {c} = ANY(%s){only}").format(
        t=sql.Identifier(_sid.tbl(table_id)), c=c, whens=whens, only=only), params)
    return cur.rowcount or 0
