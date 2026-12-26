#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_t2634_recovery_trash.py -- T2634: deleted rows in Recovery.

  A. (no database) counts of a restore and of its Undo; which rows the SQL asks for.
  B. (real Postgres, EDABLO_TEST_PG_DSN) every restore path and its Undo, with rows deleted
     one by one, deleted together, emptied from the trash, deleted at the point:
     picked rows, whole table, whole workspace, snapshot with data. After each step:
       * what is lost / changed / added
       * a visible row has NO trash entry, a deleted row has exactly ONE, with the time and
         the person of the delete
       * Baserow's clean-up of every entry deletes no visible row

B needs a THROWAWAY database (it drops the public schema):
  docker run -d --rm --name t2634pg -e POSTGRES_PASSWORD=x -p 127.0.0.1:55634:5432 postgres:15
  EDABLO_TEST_PG_DSN="host=127.0.0.1 port=55634 user=postgres password=x dbname=postgres" \
    python3 backend/scripts/test_t2634_recovery_trash.py
"""
import json
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

_STRICT = os.environ.get("EDABLO_STRICT_IMPORTS") == "1"
try:
    from backend import recovery_manager as rm, recovery_restore as rr, recovery_trash as rt
    from backend import recovery_common, restore_undo as ru, schema_restore as sr, undo_progress as up
except Exception as e:                                  # noqa: BLE001
    print(f"{'FAIL' if _STRICT else 'SKIP'} test_t2634_recovery_trash: backend import unavailable ({e})")
    sys.exit(1 if _STRICT else 0)

FAILS = []


def check(name, got, want=True):
    print(("  ok   " if got == want else "  FAIL ") + name + ("" if got == want else f": got {got!r}, want {want!r}"))
    if got != want:
        FAILS.append(name)


print("A. counts")
ST = {"revived": [1, 2], "to_trash": [9], "entries": []}
check("Undo: edited / deleted again / back from the trash", rt.undo_counts([1, 2, 3, 4, 9], ST), (2, 2, 1))
check("a restore made before T2634 has no state: all count as edited", rt.undo_counts([1, 2], None), (2, 0, 0))
check("the audit of an Undo says the same", {k: v for k, v in ru.undo_counts("table", [], 0, [7], [1, 2, 3, 9], [8], 0, None, ST).items()
                                             if k in ("deleted", "reverted", "reinserted")}, {"deleted": 3, "reverted": 1, "reinserted": 2})
for _mode in ("tenant", "schema+rows"):     # these two pass only HOW MANY rows, as a list of zeros
    check(f"the Undo of 500 changed rows says 500, not 1 ({_mode})",
          {k: v for k, v in ru.undo_counts(_mode, [], 0, [0] * 7, [0] * 500, [0] * 2, 0, None, {"entries": []}).items()
           if k in ("deleted", "reverted", "reinserted")}, {"deleted": 7, "reverted": 500, "reinserted": 2})
check("lost = visible at the point AND missing or deleted in live", rt.LOST.string, "NOT s.trashed AND (l.id IS NULL OR l.trashed)")
check("a deleted live row is never added", rt.ADDED.string.startswith("NOT l.trashed"))

DSN = os.environ.get("EDABLO_TEST_PG_DSN")
if not DSN or "dbname=postgres" not in DSN:
    print("SKIP B: EDABLO_TEST_PG_DSN is not set")
    print(f"FAIL: {len(FAILS)}" if FAILS else "PASS test_t2634_recovery_trash (A)")
    sys.exit(1 if FAILS else 0)

import psycopg2                                          # noqa: E402
from backend import pg                                   # noqa: E402

ADMIN = psycopg2.connect(DSN)
ADMIN.autocommit = True
Q = ADMIN.cursor()


def ask(q, p=None):
    Q.execute(q, p)
    return Q.fetchall()


def _connect(*a, **k):
    return psycopg2.connect(DSN)


for mod in (rr, rm, recovery_common, up, sr):
    if hasattr(mod, "_conn"):
        mod._conn = _connect
pg.pg_connect = _connect
SNAP = {"n": 0}
TABLES = ("database_table_5", "database_table_6", "database_relation_1", "database_multipleselect_53",
          "database_table", "database_field", "database_linkrowfield", "database_selectoption")


def freeze(schema):
    Q.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE; CREATE SCHEMA {schema}")
    for t in TABLES:
        Q.execute(f"CREATE TABLE {schema}.{t} AS TABLE public.{t}")


def create_snapshot(tenant, label, actor, *a, **k):
    SNAP["n"] += 1
    freeze(f"snap_u{SNAP['n']}")
    return {"id": SNAP["n"], "schema_name": f"snap_u{SNAP['n']}"}


rr.sm.create_snapshot = create_snapshot
for mod in (rr, rm, sr):
    for name, fn in (("require_table_in_tenant", lambda *a, **k: None), ("tenant_app_ids", lambda t: [50]),
                     ("_tables_changed", lambda t: None)):
        if hasattr(mod, name):
            setattr(mod, name, fn)
from backend import tenant_context                       # noqa: E402
tenant_context.require_table_in_tenant = lambda *a, **k: None
AUDIT = []
rr.audit.log_change = lambda *a, **k: AUDIT.append(a)
ME = {"tenant_id": "demo", "user": {"username": "o@example.com"}}


def world():
    """Live as at the point: rows 1-12 visible, 13 and 14 already deleted. Then 1, 2 deleted
    one by one, 3-5 together with 6 (6 stays out of every restore of picked rows), 7 deleted
    and emptied from the trash, 8 and 9 edited, 14 put back from the trash, 20 created, 21
    created and deleted."""
    Q.execute("""
        DROP SCHEMA IF EXISTS panel CASCADE; DROP SCHEMA public CASCADE; CREATE SCHEMA public;
        CREATE TABLE auth_user (id int PRIMARY KEY); INSERT INTO auth_user VALUES (1), (2);
        CREATE TABLE core_application (id int PRIMARY KEY, workspace_id int); INSERT INTO core_application VALUES (50, 60);
        CREATE TABLE django_content_type (id int, model text);
        INSERT INTO django_content_type VALUES (1,'textfield'), (2,'linkrowfield'), (3,'multipleselectfield');
        CREATE TABLE database_table (id int, name text, database_id int, trashed bool DEFAULT false);
        INSERT INTO database_table VALUES (5,'Bookings',50), (6,'Customers',50);
        CREATE TABLE database_field (id int, name text, table_id int, content_type_id int, "primary" bool, "order" int, trashed bool DEFAULT false);
        INSERT INTO database_field VALUES (51,'Number',5,1,true,1), (52,'Customer',5,2,false,2), (53,'Tags',5,3,false,3), (61,'Name',6,1,true,1);
        CREATE TABLE database_linkrowfield (field_ptr_id int, link_row_relation_id int, link_row_table_id int, link_row_related_field_id int);
        INSERT INTO database_linkrowfield VALUES (52,1,6,62);
        CREATE TABLE database_selectoption (id int PRIMARY KEY, field_id int, value text); INSERT INTO database_selectoption VALUES (531,53,'x');
        CREATE TABLE database_table_5 (id serial PRIMARY KEY, field_51 text, trashed bool NOT NULL DEFAULT false, updated_on timestamptz DEFAULT now());
        CREATE TABLE database_table_6 (id serial PRIMARY KEY, field_61 text, trashed bool NOT NULL DEFAULT false, updated_on timestamptz DEFAULT now());
        INSERT INTO database_table_5 (field_51) SELECT 'B' || g FROM generate_series(1,14) g;
        INSERT INTO database_table_6 (field_61) VALUES ('C1'), ('C2');
        CREATE TABLE database_trashedrows (id serial PRIMARY KEY, table_id int, row_ids jsonb);
        CREATE TABLE core_trashentry (id serial PRIMARY KEY, trash_item_type text NOT NULL, parent_trash_item_id int, trash_item_id int NOT NULL,
          trash_item_owner_id int REFERENCES auth_user DEFERRABLE INITIALLY DEFERRED,
          user_who_trashed_id int REFERENCES auth_user DEFERRABLE INITIALLY DEFERRED,
          workspace_id int NOT NULL, application_id int, should_be_permanently_deleted bool NOT NULL, trashed_at timestamptz NOT NULL,
          name text NOT NULL, names text[], parent_name text, extra_description text, related_items jsonb,
          UNIQUE (trash_item_type, parent_trash_item_id, trash_item_id));
    """)
    ids = [r[0] for r in ask("SELECT id FROM database_table_5 ORDER BY id")]
    if ids[0] != 1:
        raise SystemExit("ids")
    link, tag = rr._sid.link_relation_cols(5, 6, 52, 62), rr._sid.mselect_cols(53, 5)
    Q.execute(f'CREATE TABLE database_relation_1 (id serial, "{link[0]}" int REFERENCES database_table_5 ON DELETE CASCADE, "{link[1]}" int)')
    Q.execute(f'CREATE TABLE database_multipleselect_53 (id serial, "{tag[0]}" int REFERENCES database_table_5 ON DELETE CASCADE, "{tag[1]}" int)')
    Q.execute("INSERT INTO database_relation_1 SELECT g, g, 1 FROM generate_series(1,14) g; "
              "SELECT setval('database_relation_1_id_seq', 100); "
              "INSERT INTO database_multipleselect_53 SELECT g, g, 531 FROM generate_series(1,14) g; "
              "SELECT setval('database_multipleselect_53_id_seq', 100)")
    c = _connect()
    with c, c.cursor() as cur:
        rr._ensure_registry(cur)
        ru.ensure_cells(cur)
    c.close()
    trash_one(13)
    trash_one(14)
    freeze("snap_p")
    Q.execute("INSERT INTO panel.recovery_jobs (tenant_id, snap_schema, status) VALUES ('demo','snap_p','ready')")
    trash_one(1)
    trash_one(2)
    trash_many([3, 4, 5, 6])
    Q.execute("DELETE FROM database_table_5 WHERE id = 7; UPDATE database_table_5 SET field_51 = 'spoiled' WHERE id IN (8, 9); "
              "UPDATE database_table_5 SET trashed = false WHERE id = 14; DELETE FROM core_trashentry WHERE trash_item_type = 'row' AND trash_item_id = 14; "
              "INSERT INTO database_table_5 (id, field_51) VALUES (20, 'new'), (21, 'new, gone'); SELECT setval('database_table_5_id_seq', 21)")
    trash_one(21)


_ENTRY = ("INSERT INTO core_trashentry (trash_item_type, parent_trash_item_id, trash_item_id, user_who_trashed_id, workspace_id, "
          "application_id, should_be_permanently_deleted, trashed_at, name, names) VALUES (%s,5,%s,1,60,50,false,"
          "date_trunc('second', now()) - interval '2 hours',%s,%s)")


def trash_one(i):
    """What Baserow does for DELETE of one row; its own refusal of a row already in the trash."""
    if ask("SELECT 1 FROM core_trashentry WHERE trash_item_type='row' AND parent_trash_item_id=5 AND trash_item_id=%s", (i,)):
        raise RuntimeError("ERROR_CANNOT_DELETE_ALREADY_DELETED_ITEM")
    Q.execute("UPDATE database_table_5 SET trashed = true WHERE id = %s AND NOT trashed", (i,))
    if Q.rowcount != 1:
        raise RuntimeError("no visible row %s" % i)
    Q.execute(_ENTRY, ("row", i, str(i), [f"B{i}"]))


def trash_many(ids):
    Q.execute("UPDATE database_table_5 SET trashed = true WHERE id = ANY(%s)", (ids,))
    Q.execute("INSERT INTO database_trashedrows (table_id, row_ids) VALUES (5, %s::jsonb) RETURNING id", (json.dumps(ids),))
    Q.execute(_ENTRY, ("rows", Q.fetchone()[0], " ", [f"B{i}" for i in ids]))


def listed():
    """{row id: [(age in hours, user, name)]} over every entry, both shapes."""
    out = {}
    for typ, item, rows, uid, hours, names in ask(
            "SELECT e.trash_item_type, e.trash_item_id, r.row_ids, e.user_who_trashed_id, "
            "round(extract(epoch FROM now() - e.trashed_at) / 3600), e.names FROM core_trashentry e "
            "LEFT JOIN database_trashedrows r ON e.trash_item_type = 'rows' AND r.id = e.trash_item_id"):
        ids = rows if typ == "rows" else [item]
        for n, i in enumerate(ids):
            out.setdefault(i, []).append((int(hours), uid, names[n] if names else None))
    return out


def rows(schema="public"):
    return {r[0]: (r[1], r[2]) for r in ask(f"SELECT id, field_51, trashed FROM {schema}.database_table_5")}


def visible():
    return {i for i, (_v, t) in rows().items() if not t}


def links():
    return {r[0] for r in ask(f'SELECT "{rr._sid.link_relation_cols(5, 6, 52, 62)[0]}" FROM database_relation_1')}


def in_line(what):
    """The rule: visible -> no entry, deleted -> exactly one; and what the clean-up may take."""
    trashed = {i for i, (_v, t) in rows().items() if t}
    entries = listed()
    check(f"{what}: deleted rows are listed once, visible ones never", {i: len(e) for i, e in entries.items()}, {i: 1 for i in trashed})
    check(f"{what}: emptying the trash would delete no visible row", sorted(set(entries) & visible()), [])


def diff():
    d = rr.diff_table("demo", "snap_p", 5)
    return d["lost"], d["changed"], d["added"]


def last():
    return ask("SELECT max(id) FROM panel.recovery_restores")[0][0]


def shown(only=None):
    r = rm.recovery_rows("demo", "snap_p", 5, only=only)
    return {x["id"]: x["status"] for x in r["rows"]}, r["total"]


BEFORE_ENTRY = (2, 1)


def undo_gives_back(what, before, entries):
    p = ru.plan("demo", last())
    out = rr.undo_restore("demo", last(), ME)
    check(f"{what}, Undo: every row as before the restore", rows(), before)
    in_line(f"{what}, Undo")
    check(f"{what}, Undo: the entries are the old ones (when, who, name)", listed(), entries)
    return p, out


print("B1. the screen")
world()
check("lost 7 (6 in the trash, 1 emptied), changed 2, added 2 (one new, one put back since)", diff(), (7, 2, 2))
got, total = shown("lost")
check("filter lost: exactly these, marked lost", (got, total), ({i: "lost" for i in range(1, 8)}, 7))
check("filter changed", shown("changed")[0], {8: "changed", 9: "changed"})
got, total = shown()
check("rows deleted at the point are not listed", (sorted(got), total), (list(range(1, 13)), 12))
check("the row count of the table does not count them", [t["row_count"] for t in rm.recovery_tables("demo", "snap_p") if t["id"] == 5], [12])
check("a table without deletions keeps its numbers", rr.diff_table("demo", "snap_p", 6),
      {"table_id": 6, "lost": 0, "changed": 0, "added": 0, "snap_total": 2, "live_total": 2})

print("B2. picked rows")
before, entries = rows(), listed()
r = rr.restore_rows("demo", "snap_p", 5, [1, 2, 3, 4, 7, 8, 13], ME)
check("answer: 5 back, 1 updated; the row deleted at the point is not touched", (r["restored"], r["inserted"], r["updated"]), (6, 5, 1))
check("they are visible, with their links", ({1, 2, 3, 4, 7} <= visible(), {1, 2, 3, 4, 7} <= links()), (True, True))
in_line("picked rows")
check("the rest of the bulk delete stays in the trash", {5, 6} <= set(listed()))
check("lost is smaller by five", diff(), (2, 1, 2))
one = rr.list_restores("demo")[0]
check("Recent restores: the name of the table, 5 back, 1 updated", (one["table_name"], one["inserted"], one["updated"]), ("Bookings", 5, 1))
for i in (1, 2, 3, 4):
    trash_one(i)
in_line("picked rows, deleted again")
check("deleted again: 1-4 kept as they are by the Undo", ru.plan("demo", last())["rows"]["kept_edited"], 4)
rr.undo_restore("demo", last(), ME)
in_line("picked rows, deleted again, Undo")
check("...they stay deleted, 7 is gone again", ({1, 2, 3, 4} & visible(), 7 in rows()), (set(), False))
world()
before, entries = rows(), listed()
rr.restore_rows("demo", "snap_p", 5, [1, 2, 3, 4, 7, 8], ME)
p, out = undo_gives_back("picked rows", before, entries)
check("the preview: 1 goes back, 5 removed, nothing kept", (p["rows"]["reverted"], p["rows"]["removed"], p["rows"]["kept_edited"]), (1, 5, 0))
check("the answer of the Undo says the same", (out["reverted"], out["deleted"]), (1, 5))
check("and after the Undo the screen says 7 lost again", diff(), (7, 2, 2))

print("B3. whole table")
world()
before, entries = rows(), listed()
r = rr.restore_table("demo", "snap_p", 5, ME)
check("answer: 7 back, 2 updated, 2 removed", (r["inserted"], r["updated"], r["deleted"]), (7, 2, 2))
check("live = the point", {i for i in visible()}, set(range(1, 13)))
check("nothing left to do", diff(), (0, 0, 0))
in_line("whole table")
check("14 was deleted at the point: in the trash again, with a new entry", listed()[14][0][:2], (0, None))
check("21, created and deleted since, stays in the trash", listed()[21], entries[21])
one = rr.list_restores("demo")[0]
check("Recent restores: 7 back, 2 updated, 2 removed", (one["table_name"], one["inserted"], one["updated"], one["deleted"]), ("Bookings", 7, 2, 2))
p, out = undo_gives_back("whole table", before, entries)
check("the preview: 2 go back, 7 removed, 2 come back", (p["rows"]["reverted"], p["rows"]["removed"], p["rows"]["reinserted"]), (2, 7, 2))
check("links of the new row are back? it had none; of the others yes", {8, 9} <= links())
rr.restore_table("demo", "snap_p", 5, ME)
for i in (1, 3, 7):
    trash_one(i)
in_line("whole table, deleted again")
try:
    rr.restore_table("demo", "snap_p", 5, ME)
    again = "ran"
except ValueError as e:
    again = str(e)
check("a second restore brings those three back", (again, visible()), ("ran", set(range(1, 13))))
in_line("whole table, second restore")

print("B4. whole workspace")
world()
before, entries = rows(), listed()
r = rr.restore_tenant("demo", "snap_p", "demo", ME)
check("answer: 7 back, 2 updated, 2 removed, one table touched", (r["inserted"], r["updated"], r["deleted"], r["touched"]), (7, 2, 2, 1))
in_line("workspace")
trash_one(3)
in_line("workspace, deleted again")
Q.execute("UPDATE database_table_5 SET trashed = false WHERE id = 3; DELETE FROM core_trashentry WHERE trash_item_type='row' AND trash_item_id = 3")
_, out = undo_gives_back("workspace", before, entries)
check("workspace, Undo: the answer says 2 reverted, 7 deleted, 2 back", (out["reverted"], out["deleted"], out["reinserted"]), (2, 7, 2))

print("B5. a snapshot with data")
from backend import restore_preview as rp               # noqa: E402
sr.schema_diff = lambda *a, **k: {"partial": False, "fields": []}      # no field changed since
rp.may_rewind_data, rp.name_matches = (lambda c: (True, "")), (lambda t, n: True)
sr.invalidate_schema_cache = sr.invalidate_tenant_cache = lambda *a: None


world()
before, entries = rows(), listed()
seen = rp.table_row_changes(Q, "snap_p", 5)
check("the dialog before it counts the same as Recovery", (seen["back"], seen["revert"], seen["remove"]), diff())
r = sr.restore_schema("demo", "snap_p", [], ME, with_data=True, confirm_name="demo")
check("answer: 7 back, 2 updated, 2 removed", (r["inserted"], r["updated"], r["deleted"]), (7, 2, 2))
in_line("snapshot")
for i in (1, 3):
    trash_one(i)
in_line("snapshot, deleted again")
rr.undo_restore("demo", last(), ME)
in_line("snapshot, deleted again, Undo")
check("snapshot, deleted again, Undo: every row as before the restore", rows(), before)
world()
before, entries = rows(), listed()
sr.restore_schema("demo", "snap_p", [], ME, with_data=True, confirm_name="demo")
_, out = undo_gives_back("snapshot", before, entries)
check("snapshot, Undo: the answer says 2 reverted, 7 deleted, 2 back", (out["reverted"], out["deleted"], out["reinserted"]), (2, 7, 2))

print("B6. the edges")
world()
rr.restore_rows("demo", "snap_p", 5, [1, 3], ME)
Q.execute("UPDATE panel.recovery_restores SET trash_state = replace(trash_state::text, "
          "'\"user_who_trashed_id\": 1', '\"user_who_trashed_id\": 77')::jsonb")
rr.undo_restore("demo", last(), ME)
check("the person who deleted it was removed since: the Undo still runs, nobody is named",
      ({1, 3} & visible(), [listed()[i][0][1] for i in (1, 3)]), (set(), [None, None]))
world()
Q.execute("UPDATE core_trashentry SET trashed_at = now() - interval '80 hours' WHERE trash_item_id = 1")
rr.restore_rows("demo", "snap_p", 5, [1], ME)
rr.undo_restore("demo", last(), ME)
check("its time ran out while it was back: a fresh window, not deleted a minute later", listed()[1][0][0], 0)
world()
rr.restore_rows("demo", "snap_p", 5, [1, 3], ME)
Q.execute("UPDATE panel.recovery_restores SET trash_state = NULL")
rr.undo_restore("demo", last(), ME)
in_line("an Undo without a kept entry")
world()
Q.execute("UPDATE database_table_5 SET trashed = false WHERE id IN (1, 3, 4)")   # what a restore before T2634 left
Q.execute("INSERT INTO panel.recovery_restores (tenant_id, snap_schema, table_id, undo_schema, updated_ids, mode) "
          "VALUES ('demo','snap_p',5,%s,'{1,3,4}','rows')", (create_snapshot("", "", "")["schema_name"],))
Q.execute(f"UPDATE snap_u{SNAP['n']}.database_table_5 SET trashed = true WHERE id IN (1, 3, 4)")
rr.undo_restore("demo", last(), ME)
in_line("Undo of a restore made before T2634")
world()
_real = rt._put_entry


def refuse(cur, table_id, ids, names, entry):
    if not entry:
        cur.execute("SELECT 1 FROM no_such_table")
    return _real(cur, table_id, ids, names, entry)


rt._put_entry = refuse
rr.restore_table("demo", "snap_p", 5, ME)
rt._put_entry = _real
check("a new entry that Baserow's table refuses does not stop the restore", visible(), set(range(1, 13)))
world()
n = ask("SELECT count(*) FROM core_trashentry")[0][0]
try:
    rr.restore_rows("demo", "snap_p", 5, [13], ME)
    said = "ran"
except ValueError as e:
    said = str(e)
check("only a row deleted at the point: refused, nothing written",
      (said, ask("SELECT count(*) FROM core_trashentry")[0][0]), ("Selected rows are not present in this recovery point", n))

world()
Q.execute("DELETE FROM database_table_5 WHERE id = 13; DELETE FROM core_trashentry WHERE trash_item_id = 13")
c = _connect()
with c, c.cursor() as cur:
    rr._replace_from_schema(cur, "snap_p", "database_table_5", table_id=5, mselect_fixups={53: (None, {})})
c.close()
check("a rebuilt multi-select field: a row deleted at the point and emptied since does not break the restore",
      visible(), set(range(1, 13)))

print(f"FAIL test_t2634_recovery_trash: {len(FAILS)}" if FAILS else "PASS test_t2634_recovery_trash")
sys.exit(1 if FAILS else 0)
