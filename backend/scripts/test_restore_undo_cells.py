#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_restore_undo_cells.py -- T2417 follow-up (review of 12935db9a).

UNDO MUST NEVER LOSE LATER EDITS. Real SQL against a THROWAWAY Postgres (never
a tenant database): it drops and recreates the public schema it connects to.
  * a restore records only the cells it changed (rename/options: none)
  * the Undo writes only those, and only where nobody edited them since
  * an option in use that the Undo's list lacks is kept
  * a field changed again / a restore without recorded cells writes nothing
  * a row Undo finds rows edited or deleted since; the remap stays in its rows

Run (SKIP without a DSN):
  docker run -d --rm --name t2417pg -e POSTGRES_PASSWORD=x -p 127.0.0.1:55432:5432 postgres:15
  EDABLO_TEST_PG_DSN="host=127.0.0.1 port=55432 user=postgres password=x dbname=postgres" \
    python3 backend/scripts/test_restore_undo_cells.py
"""
import os, sys
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, _ROOT)
DSN = os.environ.get("EDABLO_TEST_PG_DSN")
if not DSN or "dbname=postgres" not in DSN:
    print("SKIP test_restore_undo_cells: set EDABLO_TEST_PG_DSN to a throwaway Postgres (dbname=postgres)")
    sys.exit(0)
import psycopg2
from backend import restore_undo as ru, schema_restore_values as srv
from backend.schema_restore import FIELD_TYPE_BY_MODEL
inv = {v: k for k, v in FIELD_TYPE_BY_MODEL.items()}
c = psycopg2.connect(DSN)
cur = c.cursor()
cur.execute("DROP SCHEMA IF EXISTS snap_u CASCADE; DROP SCHEMA IF EXISTS panel CASCADE; DROP SCHEMA public CASCADE; CREATE SCHEMA public; CREATE SCHEMA snap_u")
cur.execute("CREATE TABLE public.django_content_type (id int, model text)")
for i, t in enumerate(["single_select", "text", "multiple_select"]):
    cur.execute("INSERT INTO public.django_content_type VALUES (%s,%s)", (i + 1, inv[t]))
cur.execute('CREATE TABLE public.database_field (id int, name text, table_id int, "primary" bool, description text, content_type_id int, trashed bool, "order" int)')
cur.execute("INSERT INTO public.database_field VALUES (7,'Status',5,false,'',1,false,1),(8,'Qty',5,false,'',2,false,2),(9,'Tags',5,false,'',3,false,3)")
for s in ("public", "snap_u"):
    cur.execute(f"CREATE TABLE {s}.database_selectoption (id int, field_id int, value text, color text, \"order\" int)")
    cur.execute(f"CREATE TABLE {s}.database_multipleselect_9 (id serial, table5model_id int, multipleselectfield9selectoption_id int)")
cur.execute("INSERT INTO snap_u.database_selectoption VALUES (10,7,'A','red',1),(20,9,'X','red',1),(21,9,'Y','red',2)")
cur.execute("INSERT INTO public.database_selectoption VALUES (10,7,'A','red',1),(12,7,'C','blue',2),(20,9,'X','red',1),(21,9,'Y','red',2)")
# pre-restore copy: Qty numeric
cur.execute("CREATE TABLE snap_u.database_table_5 (id int primary key, trashed bool default false, field_7 int, field_8 numeric(10,2))")
cur.execute("INSERT INTO snap_u.database_table_5 VALUES (1,false,10,1.50),(2,false,10,2.25),(3,false,10,3.33)")
cur.execute("INSERT INTO snap_u.database_multipleselect_9 (table5model_id, multipleselectfield9selectoption_id) VALUES (1,20)")
# live just after the restore: Qty text (point type), rename of Status, Tags rename
cur.execute("CREATE TABLE public.database_table_5 (id int primary key, trashed bool default false, field_7 int, field_8 text)")
cur.execute("INSERT INTO public.database_table_5 VALUES (1,false,10,'1.5'),(2,false,10,'2.25'),(3,false,10,'3.3'),(4,false,10,'9')")
cur.execute("INSERT INTO public.database_multipleselect_9 (table5model_id, multipleselectfield9selectoption_id) VALUES (1,20)")
actions = [
 {"op": "patched", "field_id": 7, "table_id": 5, "after_type": "single_select",
  "before": {"name": "Status old", "type": "single_select", "select_options": [{"id": 10, "value": "A", "color": "red"}]}},
 {"op": "patched", "field_id": 8, "table_id": 5, "after_type": "text", "before": {"name": "Qty", "type": "number"}},
 {"op": "patched", "field_id": 9, "table_id": 5, "after_type": "multiple_select", "before": {"name": "Tags old", "type": "multiple_select"}},
]
ru.record_changed_cells(cur, 77, "snap_u", actions)
F = []
def check(n, ok, d=""):
    print(("ok   " if ok else "FAIL ") + n, "" if ok else d)
    if not ok: F.append(n)
check("rename-only Status records 0 cells", actions[0]["cells"] == {"n": 0}, actions[0])
check("Qty records the 2 converted cells (1.50->1.5, 3.00->3)", actions[1]["cells"] == {"n": 2}, actions[1])
check("multi-select rename records 0", actions[2]["cells"] == {"n": 0}, actions[2])
# team edits since the restore
cur.execute("UPDATE public.database_table_5 SET field_8='approx 2' WHERE id=1")
cur.execute("UPDATE public.database_table_5 SET field_7=12 WHERE id=2")
cur.execute("UPDATE public.database_table_5 SET field_7=NULL WHERE id=3")
cur.execute("INSERT INTO public.database_multipleselect_9 (table5model_id, multipleselectfield9selectoption_id) VALUES (2,21)")
fields, ids, opts = ru.plan_fields(cur, 77, actions)
fq = {f["field_id"]: f for f in fields}
check("Qty: 1 put back (row 3), 1 kept edited (row 1)", ids.get(8) == [3] and fq[8]["kept_edited"] == 1, fq[8])
check("Qty type back named", fq[8].get("type_back") == {"from": "text", "to": "number"}, fq[8])
check("Status: nothing written", 7 not in ids or ids[7] == [], fq[7])
check("Status: option C in use kept", [o["value"] for o in opts.get(7, [])] == ["C"], opts)
# Undo: type goes back (lossy for the edited cell), then the planned cells only
cur.execute("ALTER TABLE public.database_table_5 ALTER COLUMN field_8 TYPE numeric(10,2) USING (CASE WHEN field_8 ~ '^[0-9.]+$' THEN field_8::numeric END)")
w, fl = srv.undo_patched_columns(cur, "snap_u", actions, ids)
cur.execute("SELECT id, field_7, field_8 FROM public.database_table_5 ORDER BY id")
rows = cur.fetchall()
check("1 cell written, no failure", w == 1 and not fl, (w, fl))
check("row 3 Qty back to 3.33", float(rows[2][2]) == 3.33, rows)
check("row 2 Status edit (12) survives", rows[1][1] == 12, rows)
check("row 3 Status edit (NULL) survives", rows[2][1] is None, rows)
check("row 4 (added after) untouched", rows[3][2] == 9, rows)
cur.execute("SELECT count(*) FROM public.database_multipleselect_9 WHERE table5model_id=2")
check("multi-select edit survives", cur.fetchone()[0] == 1)
# changed again: field type differs from after_type -> nothing written
cur.execute("UPDATE public.django_content_type SET model=%s WHERE id=2", (inv["single_select"],))
f2, ids2, _ = ru.plan_fields(cur, 77, actions)
check("Qty changed again since -> kept, named", {f["field_id"]: f for f in f2}[8].get("kept_reason") == "changed_again" and 8 not in ids2, f2)
# old restore without recorded cells -> not_recorded, nothing written
f3, ids3, _ = ru.plan_fields(cur, 78, [{"op": "patched", "field_id": 7, "table_id": 5, "before": {"type": "single_select"}}])
check("restore without recorded cells writes nothing", f3[0].get("kept_reason") == "not_recorded" and not ids3, f3)
# rows mode: edited since
cur.execute("CREATE TABLE snap_u.database_table_6 (id int, trashed bool, field_1 text, updated_on timestamptz)")
cur.execute("CREATE TABLE public.database_table_6 (id int, trashed bool, field_1 text, updated_on timestamptz)")
cur.execute("INSERT INTO snap_u.database_table_6 VALUES (1,false,'a',now()),(2,false,'b',now()),(3,false,'c',now())")
cur.execute("INSERT INTO public.database_table_6 VALUES (1,false,'a',now()),(2,false,'B!',now())")
check("rows: edited and deleted rows found", ru.rows_edited_since(cur, "snap_u", "database_table_6", [1, 2, 3]) == {2, 3})
check("rows: point gone -> None", ru.rows_edited_since(cur, "snap_gone", "database_table_6", [1]) is None)
# _remap_options limited to rows
cur.execute("UPDATE public.database_table_5 SET field_7=10")
srv._remap_options(cur, 5, 7, {10: 12}, row_ids=[1])
cur.execute("SELECT id, field_7 FROM public.database_table_5 ORDER BY id")
check("remap touches only listed rows", [r[1] for r in cur.fetchall()] == [12, 10, 10, 10])
c.commit()
# the preview reads on a READ ONLY connection: planning must not run DDL there
ru.ensure_cells(cur)
c.commit()
c.set_session(readonly=True)
try:
    ru.plan_fields(cur, 77, actions)
    check("plan_fields runs on a read-only connection", True)
except psycopg2.Error as e:
    check("plan_fields runs on a read-only connection", False, e)
c.rollback()
c.set_session(readonly=False)
cur.execute("DROP SCHEMA IF EXISTS panel CASCADE")
c.commit()
if F:
    print("FAIL test_restore_undo_cells:", F)
    sys.exit(1)
print("OK test_restore_undo_cells")
