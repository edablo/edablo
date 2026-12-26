# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/recovery_trash.py -- T2634. Deleted rows in Recovery and in the data half of a
snapshot restore.

A ROW DELETED IN THE PANEL IS NOT GONE: Baserow sets `trashed` and keeps it, with an entry in
core_trashentry, until the trash is emptied. Two mistakes came from forgetting that:

  1. Recovery asked "is the id missing from live", so four deleted bookings were "changed"
     and the screen said "0 lost". `row_sets` and the conditions below are the one answer,
     for the screen AND for what a restore writes (restore_preview.table_row_changes counts
     the same way).
  2. A restore wrote trashed=false and left the entry. The row could not be deleted again
     (502 ALREADY_DELETED), and a row of a BULK delete was lost for good when the entry ran
     out: Baserow empties a 'rows' entry without looking whether its rows are visible.

THE RULE NOW, `settle`, run in the same transaction after every write: a visible row has no
trash entry, a deleted row has exactly one. A restore remembers the entries it removed
(panel.recovery_restores.trash_state); its Undo puts them back, so "Recently deleted records"
shows again what it showed before.
"""
import json
from datetime import datetime, timedelta, timezone

from psycopg2 import sql

from . import sql_ident as _sid
from .deleted_rows import TRASH_HOURS, _claim, _part
from .observability.swallow import swallow
from .pg import PgError

# s = the row in the point, l = the same row in live. For a LEFT JOIN from s, resp. from l.
LOST = sql.SQL("NOT s.trashed AND (l.id IS NULL OR l.trashed)")
ADDED = sql.SQL("NOT l.trashed AND (s.id IS NULL OR s.trashed)")
BOTH = sql.SQL("NOT s.trashed AND NOT l.trashed")


def cells_differ(cur, snap_schema, table):
    """The cells differ. `trashed` is not a cell: a deleted row is lost, not edited."""
    from .recovery_restore import _changed_pred, _compare_cols
    return _changed_pred([c for c in _compare_cols(cur, snap_schema, table) if c != "trashed"])


def row_sets(cur, src_schema, table):
    """What making public.TABLE like SRC_SCHEMA.TABLE writes, as lists of ids:
    missing  -- in the source, not in live at all: inserted
    revived  -- in the source, deleted in live: comes back from the trash
    changed  -- in both, the cells differ
    to_trash -- deleted in the source, visible in live: deleted again
    extra    -- not in the source, visible in live: removed
    A row that is deleted on both sides, or deleted in live and unknown to the source, is
    left alone: it stays in the trash with its entry."""
    ident = {"s": sql.Identifier(src_schema), "t": sql.Identifier(table)}
    cur.execute(sql.SQL("SELECT s.id, l.id IS NULL FROM {s}.{t} s LEFT JOIN public.{t} l ON l.id = s.id "
                        "WHERE {w}").format(w=LOST, **ident))
    lost = cur.fetchall()
    cur.execute(sql.SQL("SELECT s.id FROM {s}.{t} s JOIN public.{t} l ON l.id = s.id "
                        "WHERE {b} AND {p}").format(b=BOTH, p=cells_differ(cur, src_schema, table), **ident))
    changed = [r[0] for r in cur.fetchall()]
    cur.execute(sql.SQL("SELECT l.id, s.id IS NULL FROM public.{t} l LEFT JOIN {s}.{t} s ON s.id = l.id "
                        "WHERE {w}").format(w=ADDED, **ident))
    added = cur.fetchall()
    return {"missing": [i for i, gone in lost if gone], "revived": [i for i, gone in lost if not gone],
            "changed": changed,
            "extra": [i for i, new in added if new], "to_trash": [i for i, new in added if not new]}


def trashed_ids(cur, table, ids):
    cur.execute(sql.SQL("SELECT id FROM public.{} WHERE id = ANY(%s) AND trashed").format(
        sql.Identifier(table)), (list(ids),))
    return [r[0] for r in cur.fetchall()]


# ── the trash entries ───────────────────────────────────────────────────────
def _entries_of(cur, table_id, ids):
    """[{table_id, row_ids, names, entry}] for IDS, each id once, in its newest entry."""
    cur.execute(
        "SELECT to_jsonb(e), jsonb_build_array(e.trash_item_id) FROM core_trashentry e "
        "WHERE e.trash_item_type = 'row' AND e.parent_trash_item_id = %s AND e.trash_item_id = ANY(%s) "
        "UNION ALL "
        "SELECT to_jsonb(e), r.row_ids FROM core_trashentry e JOIN database_trashedrows r "
        "ON r.id = e.trash_item_id AND r.table_id = e.parent_trash_item_id "
        "WHERE e.trash_item_type = 'rows' AND e.parent_trash_item_id = %s AND EXISTS "
        "(SELECT 1 FROM jsonb_array_elements_text(r.row_ids) AS x(id) WHERE x.id::int = ANY(%s))",
        (int(table_id), list(ids), int(table_id), list(ids)))
    wanted, out = set(ids), []
    for entry, row_ids in sorted(cur.fetchall(), key=lambda r: (_when(r[0]), r[0]["id"]), reverse=True):
        row_ids = [int(i) for i in row_ids]
        mine = [i for i in row_ids if i in wanted]
        if mine:
            wanted -= set(mine)
            names = entry.pop("names", None)
            out.append({"table_id": int(table_id), "row_ids": mine,
                        "names": _part(names, row_ids, mine), "entry": entry})
    return out


def _when(entry):
    return datetime.fromisoformat(entry["trashed_at"])


def _put_entry(cur, table_id, ids, names, entry):
    """One trash entry for IDS, all of them trashed and without one. ENTRY = the entry they
    had before the restore, or {} when nobody knows it."""
    now = datetime.now(timezone.utc)
    cur.execute("SELECT t.name, t.database_id, a.workspace_id FROM database_table t "
                "JOIN core_application a ON a.id = t.database_id WHERE t.id = %s", (int(table_id),))
    parent, app_id, workspace_id = cur.fetchone()
    new = {"name": " ", "parent_name": parent, "trashed_at": now.isoformat(), **entry,
           "application_id": app_id, "workspace_id": workspace_id, "names": names,
           "parent_trash_item_id": int(table_id), "should_be_permanently_deleted": False}
    # Its time ran out while the row was back: a fresh window, never a row that the next
    # clean-up deletes a minute after the Undo.
    if _when(new) < now - timedelta(hours=TRASH_HOURS):
        new["trashed_at"] = now.isoformat()
    # a user removed since: the foreign key is checked at COMMIT and would undo everything
    for col in ("user_who_trashed_id", "trash_item_owner_id"):
        if new.get(col):
            cur.execute("SELECT 1 FROM auth_user WHERE id = %s", (new[col],))
            if not cur.fetchone():
                new[col] = None
    if new.get("trash_item_type") == "row" and len(ids) == 1:
        new["trash_item_id"] = ids[0]
    else:
        cur.execute("INSERT INTO database_trashedrows (table_id, row_ids) VALUES (%s, %s::jsonb) RETURNING id",
                    (int(table_id), json.dumps(ids)))
        new.update(trash_item_type="rows", trash_item_id=cur.fetchone()[0])
    cur.execute("SELECT attname FROM pg_attribute WHERE attrelid = 'core_trashentry'::regclass "
                "AND attnum > 0 AND NOT attisdropped AND attname <> 'id'")
    cols = sql.SQL(", ").join(sql.Identifier(r[0]) for r in cur.fetchall())
    cur.execute(sql.SQL("INSERT INTO core_trashentry ({c}) SELECT {c} FROM "
                        "jsonb_populate_record(NULL::core_trashentry, %s::jsonb)").format(c=cols),
                (json.dumps(new),))


def settle(cur, table_id, ids, put_back=None):
    """After rows IDS of one table were written: visible (or gone) -> no trash entry, deleted
    -> exactly one. PUT_BACK = the entries the restore removed, for its Undo. Returns the
    entries removed now. The caller owns the transaction."""
    ids = sorted({int(i) for i in ids})
    if not ids:
        return []
    trashed = set(trashed_ids(cur, _sid.tbl(table_id), ids))
    back = [i for i in ids if i not in trashed]
    removed = _entries_of(cur, table_id, back) if back else []
    if removed:
        _claim(cur, int(table_id), [i for e in removed for i in e["row_ids"]], keep=False)
    bare = set(trashed)
    if trashed:
        bare -= {i for e in _entries_of(cur, table_id, sorted(trashed)) for i in e["row_ids"]}
    for e in put_back or []:
        mine = [i for i in e["row_ids"] if i in bare] if e["table_id"] == int(table_id) else []
        if mine:
            _put_entry(cur, table_id, mine, _part(e["names"], e["row_ids"], mine), e["entry"])
            bare -= set(mine)
    if bare:
        # Nobody knows the old entry: deleted at the point, visible now. A new one, so the row
        # is listed and cleaned up like any other. If this Baserow refuses it, the row is only
        # not listed, as before T2634; the restore itself must not fail over it.
        cur.execute("SAVEPOINT t2634_entry")
        try:
            _put_entry(cur, table_id, sorted(bare), None, {})
            cur.execute("RELEASE SAVEPOINT t2634_entry")
        except PgError:
            cur.execute("ROLLBACK TO SAVEPOINT t2634_entry")
            swallow("recovery_trash.settle.new_entry", table_id=int(table_id), rows=len(bare))
    return removed


# ── what a restore keeps for its Undo and for "Recent restores" ─────────────
def state(entries, revived=(), to_trash=()):
    """panel.recovery_restores.trash_state. REVIVED and TO_TRASH stand in updated_ids too
    (the Undo writes them like an edited row); here they are told apart for the counts."""
    return json.dumps({"entries": entries, "revived": list(revived), "to_trash": list(to_trash)})


def undo_counts(updated, trash_state):
    """(edited, deleted again, back from the trash): what an Undo does to its updated_ids.
    A workspace or snapshot Undo passes no ids, only a list as long as the number of rows
    ([0, 0, ...]): so the list is counted, never turned into a set."""
    st, upd = trash_state or {}, list(updated or [])
    revived, to_trash = set(st.get("revived") or []), set(st.get("to_trash") or [])
    again, back = sum(i in revived for i in upd), sum(i in to_trash for i in upd)
    return len(upd) - again - back, again, back
