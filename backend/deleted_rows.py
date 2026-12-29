# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2629 -- the deleted records of ONE table: who may see them, the list, the restore.

ONE RULE (`rule`), asked by the list and by both restore routes, so the list can never
show a record the restore would refuse, nor the other way round:

  * who may build (owner, designer: T2416 they see all data) -- every deleted record;
  * everybody else -- a record whose LATEST delete is their own and not older than
    24 hours (T1102), on a table they can reach, while they still have Delete there,
    and only if the record is inside their row rule (T2462). The rule is asked of the
    trashed row itself: it keeps its cells and links.
Identity is the real one, as on every builder surface: View-As is ignored here.

THE TRASH HOLDS TWO SHAPES. A single delete leaves a trash entry of type 'row'. A bulk
delete leaves ONE entry of type 'rows', and the ids stand in database_trashedrows.row_ids.
Emptying the trash deletes every id of such an entry for good WITHOUT looking whether the
row is still trashed. Until T2629 the restore put a row of a bulk delete back by hand and
left the entry, so the record was lost when the window ended. `_claim` therefore takes
the wanted ids OUT of the entry first (a part of it becomes an entry of its own) and
Baserow restores that part itself, with formulas, search and live events.
"""
import json
import logging
import os
from datetime import datetime, timezone

from fastapi import HTTPException

from . import sql_ident as _sid
from .audit import _actor
from .baserow_admin import _br_j
from .baserow_rows_common import _display_label, _link_display_col
from .observability.swallow import swallow
from .permissions import blocked_cols_for_request
from .permissions_common import can_build, refuse_unreadable
from .pg import PgError, pg_connect
from .schema_lookup import field_catalog, link_meta_many

_log = logging.getLogger(__name__)

MAX_PAGE = 200
_RESTORE_TIMEOUT = 150   # s: a wide table recalculates its formulas inside this call
_OWN_WINDOW = "24 hours"
_LOCKED = 423            # maintenance: nothing is written, not by hand either

try:   # same reading as router_rawdata_fields: never promise more than Baserow keeps
    TRASH_HOURS = int(os.getenv("BASEROW_TRASH_HOURS") or 72)
except (TypeError, ValueError):
    TRASH_HOURS = 72


# ── the rule ────────────────────────────────────────────────────────────────
def rule(cur, current, table_id):
    """-> (own_sql, own_params, inside_sql, inside_params), two conditions over the
    table aliased `t`. Raises 403 (no way to the table, or no Delete there any more)
    and 503 (a rule that cannot be read refuses, T1422)."""
    if can_build(current):
        return "true", [], "true", []
    from . import op_reach, row_scope
    from .row_access import _require_table_reach
    _require_table_reach(current, table_id)
    try:
        offered = op_reach.may_delete_rows(current, table_id)
        may = offered or op_reach.may_delete_rows(current, table_id, offered=False)
        frag, params = row_scope.row_scope_where(cur, table_id, current)
    except HTTPException:
        raise
    except Exception:
        refuse_unreadable("deleted_rows.rule", tid=table_id)
    if not may:
        raise HTTPException(403, "Your role may no longer delete rows of this table, so it cannot restore them")
    me = (_actor(current) or "").strip().lower()
    if not me or frag == row_scope.DENY_SQL:
        return ("true" if me else "false"), [], "false", []
    own = ("COALESCE((SELECT lower(d.actor) = %s AND d.ts > now() - interval '" + _OWN_WINDOW + "' "
           "FROM panel.audit_log d WHERE d.tenant_id = %s AND d.action = 'delete' "
           "AND d.table_id = %s AND d.row_id = t.id ORDER BY d.id DESC LIMIT 1), false)")
    own_params = [me, str(current["tenant_id"]), int(table_id)]
    if not offered:   # T2706: no list offers Delete, so only what they added themselves (Redo of an add)
        own = f"({own} AND {op_reach.OWN_NEW.format(row='t.id')})"
        own_params += [str(current["tenant_id"]), int(table_id), me]
    if not frag:
        return own, own_params, "true", []
    # its own SELECT: the fragment is written for a query that knows only the table `t`
    inside = f't.id IN (SELECT t.id FROM "{_sid.tbl(table_id)}" t WHERE t.trashed{frag})'
    return own, own_params, inside, list(params)


def judge(current, table_id, ids):
    """{row id: (own, inside)} for the named rows that exist. A row that is missing
    here is one the caller has no claim to."""
    conn = pg_connect()
    try:
        with conn.cursor() as cur:
            own, own_p, inside, inside_p = rule(cur, current, table_id)
            cur.execute(f'SELECT t.id, {own}, {inside} FROM "{_sid.tbl(table_id)}" t WHERE t.id = ANY(%s)',
                        [*own_p, *inside_p, [int(i) for i in ids]])
            return {r[0]: (bool(r[1]), bool(r[2])) for r in cur.fetchall()}
    finally:
        conn.close()


# ── the list ────────────────────────────────────────────────────────────────
_ENTRIES = (
    "SELECT e.trash_item_id AS row_id, e.trashed_at, e.user_who_trashed_id AS uid FROM core_trashentry e "
    "WHERE e.trash_item_type = 'row' AND e.parent_trash_item_id = %s AND NOT e.should_be_permanently_deleted "
    "UNION ALL "
    "SELECT x.id::int, e.trashed_at, e.user_who_trashed_id FROM core_trashentry e "
    "JOIN database_trashedrows r ON r.id = e.trash_item_id AND r.table_id = e.parent_trash_item_id "
    "CROSS JOIN LATERAL jsonb_array_elements_text(r.row_ids) AS x(id) "
    "WHERE e.trash_item_type = 'rows' AND e.parent_trash_item_id = %s AND NOT e.should_be_permanently_deleted")


def _name_column(cur, current, table_id):
    """The column that names a record, or None when the caller may not see it. No other
    column takes its place: a name from elsewhere would hide that one is withheld."""
    col, _ = _link_display_col(cur, table_id, 0, {})
    return None if not col or col in set(blocked_cols_for_request(current, table_id) or ()) else col


def who_deleted(actor, source, origin, outside_name, people):
    """{kind, name}: a person in the panel, a token, an AI proposal, an automation, or
    somebody who wrote to the database past the panel. Pure apart from `people`."""
    from .row_history import is_automation
    if actor or source:
        kind = "ai" if source == "ai" else "token" if source == "token" else "person"
        out = {"kind": kind, "name": people.name(actor) or None}
        if kind == "ai" and isinstance(origin, dict):
            out["via"] = origin.get("instance") or None
        return out
    if not outside_name:
        return {"kind": "unknown", "name": None}
    return {"kind": "automation" if is_automation(outside_name) else "outside", "name": people.label(outside_name)}


def list_deleted(current, table_id, limit=50, offset=0):
    """Deleted records that can still be restored, newest first."""
    from .person_keys import People
    tid = int(table_id)
    conn = pg_connect()
    try:
        with conn.cursor() as cur:
            own, own_p, inside, inside_p = rule(cur, current, tid)
            col = _name_column(cur, current, tid)
            cur.execute(
                f"WITH z AS (SELECT row_id, max(trashed_at) AS last_at, min(trashed_at) AS first_at, "
                f"(array_agg(uid ORDER BY trashed_at DESC))[1] AS uid FROM ({_ENTRIES}) q GROUP BY row_id) "
                f"SELECT t.id, z.last_at, z.first_at + make_interval(hours => %s), "
                + (f't."{col}"' if col else "NULL") +
                f", u.first_name, a.actor, a.source, a.origin, count(*) OVER () "
                f'FROM z JOIN "{_sid.tbl(tid)}" t ON t.id = z.row_id AND t.trashed '
                f"LEFT JOIN auth_user u ON u.id = z.uid "
                # the entry of THIS delete: an older one would name whoever deleted it last time
                f"LEFT JOIN LATERAL (SELECT d.actor, d.source, d.changes->'__origin__' AS origin "
                f"FROM panel.audit_log d WHERE d.tenant_id = %s AND d.action = 'delete' AND d.table_id = %s "
                f"AND d.row_id = t.id AND d.ts BETWEEN z.last_at - interval '5 seconds' "
                f"AND z.last_at + interval '10 minutes' ORDER BY d.id DESC LIMIT 1) a ON true "
                f"WHERE {own} AND {inside} ORDER BY z.last_at DESC, t.id DESC LIMIT %s OFFSET %s",
                [tid, tid, TRASH_HOURS, str(current["tenant_id"]), tid, *own_p, *inside_p, int(limit), int(offset)])
            rows = cur.fetchall()
    finally:
        conn.close()
    now, people = datetime.now(timezone.utc), People(current)
    out = []
    for rid, last_at, purge_at, value, outside, actor, source, origin, _n in rows:
        name = _display_label(value)
        out.append({
            "id": rid,
            "name": str(name)[:200] if name not in (None, "") else None,
            "deleted_at": last_at.isoformat(),
            "deleted_by": who_deleted(actor, source, origin, outside, people),
            "purge_at": purge_at.isoformat(),
            "hours_left": max(0, int((purge_at - now).total_seconds() // 3600)),
        })
    return {"list": out, "total": int(rows[0][8]) if rows else int(offset),
            "name_hidden": col is None, "window_hours": TRASH_HOURS}


# ── the restore ─────────────────────────────────────────────────────────────
def split_ids(row_ids, wanted, taken):
    """(mine, rest) of one bulk entry. An id somebody already `taken` from a newer
    entry is dropped from this one: left here, it would be deleted with it. Pure."""
    mine = [i for i in row_ids if i in wanted and i not in taken]
    return mine, [i for i in row_ids if i not in wanted]


def _part(names, row_ids, keep):
    """The names of a part of the rows; an entry whose names do not match its ids has none."""
    if not names or len(names) != len(row_ids):
        return None
    keep = set(keep)
    return [n for n, i in zip(names, row_ids) if i in keep]


def _own_entry(cur, entry_id, table_id, mine, names):
    """A bulk entry of its own for `mine`, a copy of `entry_id` in everything else (who,
    when, workspace). Baserow names a bulk entry ' ' and keeps the row names in `names`."""
    cur.execute("INSERT INTO database_trashedrows (table_id, row_ids) VALUES (%s, %s::jsonb) RETURNING id",
                (table_id, json.dumps(mine)))
    new_id = cur.fetchone()[0]
    cur.execute("SELECT attname FROM pg_attribute WHERE attrelid = 'core_trashentry'::regclass "
                "AND attnum > 0 AND NOT attisdropped AND attname NOT IN "
                "('id', 'trash_item_id', 'names', 'name', 'trash_item_type')")
    cols = ", ".join('"%s"' % r[0] for r in cur.fetchall())
    cur.execute(f"INSERT INTO core_trashentry (trash_item_id, names, name, trash_item_type, {cols}) "
                f"SELECT %s, %s::text[], ' ', 'rows', {cols} FROM core_trashentry WHERE id = %s", (new_id, names, entry_id))
    return new_id


def _claim(cur, table_id, ids, keep=True):
    """Make the trash entries of `ids` name ONLY them. -> (ids with a 'row' entry,
    {database_trashedrows id: its ids}). keep=False removes them from every entry
    instead: for rows that were put back by hand."""
    wanted, taken, groups = set(ids), set(), {}
    cur.execute("SELECT id, trash_item_id, name FROM core_trashentry WHERE trash_item_type = 'row' "
                "AND parent_trash_item_id = %s AND trash_item_id = ANY(%s) FOR UPDATE", (table_id, list(wanted)))
    found = {r[1]: (r[0], r[2]) for r in cur.fetchall()}
    singles = {i: e for i, (e, _name) in found.items()}
    if keep:
        taken |= set(singles)
    else:
        taken |= wanted
        cur.execute("DELETE FROM core_trashentry WHERE id = ANY(%s)", (list(singles.values()),))
    cur.execute(
        "SELECT e.id, e.names, r.id, r.row_ids FROM core_trashentry e JOIN database_trashedrows r "
        "ON r.id = e.trash_item_id AND r.table_id = e.parent_trash_item_id "
        "WHERE e.trash_item_type = 'rows' AND e.parent_trash_item_id = %s AND EXISTS "
        "(SELECT 1 FROM jsonb_array_elements_text(r.row_ids) AS x(id) WHERE x.id::int = ANY(%s)) "
        "ORDER BY e.trashed_at DESC, e.id DESC FOR UPDATE OF r, e", (table_id, list(wanted)))
    for entry_id, names, group_id, row_ids in cur.fetchall():
        row_ids = [int(i) for i in row_ids]
        mine, rest = split_ids(row_ids, wanted, taken)
        taken |= set(mine)
        if mine and len(mine) == len(row_ids):
            groups[group_id] = mine                      # the whole entry is wanted
            continue
        if mine:
            groups[_own_entry(cur, entry_id, table_id, mine, _part(names, row_ids, mine))] = mine
        if rest:
            cur.execute("UPDATE database_trashedrows SET row_ids = %s::jsonb WHERE id = %s", (json.dumps(rest), group_id))
            cur.execute("UPDATE core_trashentry SET names = %s::text[] WHERE id = %s", (_part(names, row_ids, rest), entry_id))
        else:
            cur.execute("DELETE FROM core_trashentry WHERE id = %s", (entry_id,))
            cur.execute("DELETE FROM database_trashedrows WHERE id = %s", (group_id,))
    if keep and len(singles) > 1:
        # Deleted one by one, brought back together: ONE entry, so Baserow recalculates the
        # formulas once and not once per record (seconds each on a wide table, T1000). Made
        # LAST: the loop above would read it as an older entry that names the same rows.
        mine = sorted(singles)
        groups[_own_entry(cur, max(singles.values()), table_id, mine, [str(found[i][1] or "") for i in mine])] = mine
        cur.execute("DELETE FROM core_trashentry WHERE id = ANY(%s)", (list(singles.values()),))
        singles = {}
    return sorted(singles) if keep else [], groups


def _ask_baserow(item_type, item_id, table_id):
    try:
        _br_j("/api/trash/restore/", method="PATCH", timeout=_RESTORE_TIMEOUT,
              body={"trash_item_type": item_type, "trash_item_id": item_id, "parent_trash_item_id": table_id})
        return True
    except HTTPException as exc:
        if exc.status_code == _LOCKED:
            raise
        _log.warning("[trash] Baserow did not restore %s %s of table %s: %s", item_type, item_id, table_id, exc.status_code)
        return False


def restore(table_id, ids):
    """{row id: 'baserow_trash' | 'direct_pg'} for every row that came back. The caller
    has asked `judge` first; nothing here decides who may."""
    tid, ids = int(table_id), sorted({int(i) for i in ids})
    conn = pg_connect()
    try:
        with conn, conn.cursor() as cur:
            singles, groups = _claim(cur, tid, ids)
    finally:
        conn.close()
    done = {i: "baserow_trash" for i in singles if _ask_baserow("row", i, tid)}
    for group_id, mine in groups.items():
        if _ask_baserow("rows", group_id, tid):
            done.update({i: "baserow_trash" for i in mine})
    left = [i for i in ids if i not in done]
    if left:                       # no entry, or Baserow refused: the row itself is still there
        conn = pg_connect()
        try:
            with conn, conn.cursor() as cur:
                cur.execute(f'UPDATE "{_sid.tbl(tid)}" SET trashed = false '
                            f"WHERE id = ANY(%s) AND trashed RETURNING id", (left,))
                back = [r[0] for r in cur.fetchall()]
                if back:
                    _claim(cur, tid, back, keep=False)
        finally:
            conn.close()
        done.update({i: "direct_pg" for i in back})
    return done


def dead_links(current, table_id, ids):
    """[{field, links}]: links of these records that lead to a record which is itself
    deleted or gone. None when it could not be read: the records ARE back, so this
    never fails the restore."""
    tid, ids, out = int(table_id), [int(i) for i in ids], []
    if not ids:
        return out
    try:
        hidden = set(blocked_cols_for_request(current, tid) or ())
        conn = pg_connect()
        try:
            with conn.cursor() as cur:
                names = {f: n for f, n, model in field_catalog(cur, tid)
                         if model == "linkrowfield" and f"field_{f}" not in hidden}
                for fid, (target, relation, twin, _multi) in sorted(link_meta_many(cur, list(names)).items()):
                    src, dst = _sid.link_relation_cols(tid, target, fid, twin)
                    cur.execute(f'SELECT count(*) FROM "{_sid.rel(relation)}" r WHERE r."{src}" = ANY(%s) AND NOT EXISTS '
                                f'(SELECT 1 FROM "{_sid.tbl(target)}" c WHERE c.id = r."{dst}" AND NOT c.trashed)', (ids,))
                    n = cur.fetchone()[0]
                    if n:
                        out.append({"field": names[fid], "links": int(n)})
        finally:
            conn.close()
    except PgError:
        swallow("deleted_rows.dead_links", table_id=tid)
        return None
    return out
