#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_ai_undo_cells.py -- T2450.

AN AI BUILDER UNDO MUST NEVER LOSE LATER EDITS. Real SQL against a THROWAWAY
Postgres (never a tenant database): it drops and recreates the public schema.
  * `applied` records what the type change left, per row (also 0 rows)
  * the plan writes back only rows still holding that value; edited ones are kept
  * a field changed again, a proposal never recorded: nothing is written
  * a second report keeps the FIRST record
  * a multi-select field compares by its sorted option ids

Run (SKIP without a DSN):
  docker run -d --rm --name t2450pg -e POSTGRES_PASSWORD=x -p 127.0.0.1:55433:5432 postgres:15
  EDABLO_TEST_PG_DSN="host=127.0.0.1 port=55433 user=postgres password=x dbname=postgres" \
    python3 backend/scripts/test_ai_undo_cells.py
"""
import os, sys
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, _ROOT)
DSN = os.environ.get("EDABLO_TEST_PG_DSN")
if not DSN or "dbname=postgres" not in DSN:
    print("SKIP test_ai_undo_cells: set EDABLO_TEST_PG_DSN to a throwaway Postgres (dbname=postgres)")
    sys.exit(0)
import psycopg2
from backend import ai_undo_cells as au
from backend.schema_restore import FIELD_TYPE_BY_MODEL
inv = {v: k for k, v in FIELD_TYPE_BY_MODEL.items()}
c = psycopg2.connect(DSN)
cur = c.cursor()
cur.execute("DROP SCHEMA IF EXISTS panel CASCADE; DROP SCHEMA public CASCADE; CREATE SCHEMA public")
cur.execute("CREATE TABLE public.django_content_type (id int, model text)")
for i, t in enumerate(["text", "number", "multiple_select", "link_row"]):
    cur.execute("INSERT INTO public.django_content_type VALUES (%s,%s)", (i + 1, inv[t]))
cur.execute('CREATE TABLE public.database_field (id int, name text, table_id int, "primary" bool, '
            'description text, content_type_id int, trashed bool, "order" int)')
# Qty: number -> text by the AI (live type text); Tags multi-select (an AI option change);
# Ref link_row (values are not cells)
cur.execute("INSERT INTO public.database_field VALUES (8,'Qty',5,false,'',1,false,1),"
            "(9,'Tags',5,false,'',3,false,2),(11,'Ref',5,false,'',4,false,3)")
cur.execute("CREATE TABLE public.database_multipleselect_9 (id serial, table5model_id int, "
            "multipleselectfield9selectoption_id int)")
cur.execute("CREATE TABLE public.database_table_5 (id int primary key, trashed bool default false, field_8 text)")
cur.execute("INSERT INTO public.database_table_5 VALUES (1,false,'1.5'),(2,false,'2.25'),(3,false,NULL),(4,false,'9')")
cur.execute("INSERT INTO public.database_multipleselect_9 (table5model_id, multipleselectfield9selectoption_id) "
            "VALUES (1,20),(1,21),(2,20)")
F = []


def check(n, ok, d=""):
    print(("ok   " if ok else "FAIL ") + n, "" if ok else d)
    if not ok:
        F.append(n)


INV = [{"kind": "field.restore_type", "tableId": 5, "fieldId": "8", "afterType": "text"}]
BACKUP = {"1": "1.50", "2": "2.25", "3": "abc"}   # row 3 held 'abc', the change emptied it
r = au.record(cur, "prp_a", INV)
check("applied records every row of the field (4)", r == {8: 4}, r)
r2 = au.record(cur, "prp_a", INV)
check("a second report keeps the first record", r2 == {}, r2)
# edits after the AI change: row 1 by hand, row 4 too (not in the backup)
cur.execute("UPDATE public.database_table_5 SET field_8='7.77' WHERE id=1")
cur.execute("UPDATE public.database_table_5 SET field_8='10' WHERE id=4")
p = au.plan(cur, "prp_a", INV, BACKUP)[0]
check("plan: rows 2 and 3 go back (untouched; empty counts as what the change left)",
      p["putBack"] == [2, 3], p)
check("plan: row 1 kept as edited", p["keptEdited"] == 1 and "keptReason" not in p, p)
check("plan names the field", p["name"] == "Qty", p)
# a deleted row is not written back
cur.execute("UPDATE public.database_table_5 SET trashed=true WHERE id=3")
p = au.plan(cur, "prp_a", INV, BACKUP)[0]
check("a row deleted since is not written back", p["putBack"] == [2] and p["keptEdited"] == 2, p)
cur.execute("UPDATE public.database_table_5 SET trashed=false WHERE id=3")
# never recorded
p = au.plan(cur, "prp_old", INV, BACKUP)[0]
check("a proposal applied before the recording writes nothing", p["putBack"] == [] and p["keptReason"] == "not_recorded", p)
# changed again since: the field is now a number
cur.execute("UPDATE public.database_field SET content_type_id=2 WHERE id=8")
p = au.plan(cur, "prp_a", INV, BACKUP)[0]
check("field changed again -> nothing written, named", p["putBack"] == [] and p["keptReason"] == "changed_again", p)
cur.execute("UPDATE public.database_field SET content_type_id=1 WHERE id=8")
# multi-select: sorted option ids
INV9 = [{"kind": "field.restore_type", "tableId": 5, "fieldId": 9, "afterType": "multiple_select"}]
check("multi-select recorded", au.record(cur, "prp_m", INV9) == {9: 4})
cur.execute("INSERT INTO public.database_multipleselect_9 (table5model_id, multipleselectfield9selectoption_id) VALUES (2,22)")
p = au.plan(cur, "prp_m", INV9, {"1": ["x"], "2": ["y"]})[0]
check("multi-select: row 2 got an option since -> kept, row 1 goes back", p["putBack"] == [1] and p["keptEdited"] == 1, p)
# link: not cells
INV11 = [{"kind": "field.restore_type", "tableId": 5, "fieldId": 11, "afterType": "link_row"}]
au.record(cur, "prp_l", INV11)
p = au.plan(cur, "prp_l", INV11, {"1": [1]})[0]
check("a link field is named, never written", p["putBack"] == [] and p["keptReason"] == "not_cells", p)
check("no restore_type -> nothing recorded", au.record(cur, "prp_n", [{"kind": "row.patch"}]) == {})
c.rollback()
c.close()
print("test_ai_undo_cells:", "FAILED %d" % len(F) if F else "OK")
sys.exit(1 if F else 0)
