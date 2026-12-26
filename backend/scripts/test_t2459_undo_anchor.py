#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_t2459_undo_anchor.py -- T2459 (R2-37).

  A. Undo of a structure restore whose pre-restore snapshot is gone is refused
     BEFORE any field changes, and stays refusable (the claim is handed back).
  B. If the value half fails after the fields went back, that is said and
     recorded; the next click finishes the values WITHOUT changing the fields
     again, except the ones Baserow had refused. The state is cleared at the end.
  C. If the plan cannot be stored, no field is touched.
  D. DELETE /api/snapshots/{id}: a designer cannot delete a snapshot an open Undo
     needs, one a restore took itself, or a recovery copy; the owner can -- the one
     an open Undo needs only after a confirmation (T2466, 409 without it) -- and a
     designer's own snapshot is still the designer's. Nobody can under a running
     restore (409).
  E. (real Postgres, EDABLO_TEST_PG_DSN) the whole Undo in SQL: a row edited
     between the two clicks keeps its value, the preview says the same.

A-D use a fake connection. E, like test_restore_undo_cells (a THROWAWAY database;
it drops the public schema):
  docker run -d --rm --name t2459pg -e POSTGRES_PASSWORD=x -p 127.0.0.1:55459:5432 postgres:15
  EDABLO_TEST_PG_DSN="host=127.0.0.1 port=55459 user=postgres password=x dbname=postgres" \
    python3 backend/scripts/test_t2459_undo_anchor.py
"""
import json
import os
import sys
from contextlib import contextmanager

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

_STRICT = os.environ.get("EDABLO_STRICT_IMPORTS") == "1"
try:
    from fastapi import HTTPException

    from backend import recovery_restore as rr
    from backend import restore_undo as ru
    from backend import router_snapshot as rs
    from backend import schema_restore as sr
    from backend import schema_restore_values as srv
    from backend import undo_progress as up
except Exception as e:                                  # noqa: BLE001
    print(f"{'FAIL' if _STRICT else 'SKIP'} test_t2459_undo_anchor: "
          f"backend import unavailable ({e})")
    sys.exit(1 if _STRICT else 0)

FAILS = []


def check(name, cond, detail=""):
    print(f"  {'ok  ' if cond else 'FAIL'} {name} {'' if cond else detail}")
    if not cond:
        FAILS.append(name)


ACTIONS = [{"op": "patched", "field_id": 8, "table_id": 5, "after_type": "text",
            "before": {"name": "Qty", "type": "number"}},
           {"op": "untrashed", "field_id": 9, "table_id": 5}]


class DB:
    """One restore row, one snapshot row, and whether the anchor schema exists."""
    def __init__(self, anchor=True, mode="schema", snap=None):
        self.anchor, self.mode, self.undone, self.state = anchor, mode, False, None
        self.snap, self.fail_save = snap, False


class Cur:
    def __init__(self, db):
        self.db, self.r, self.rowcount = db, None, 0

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, q, params=None):
        db, q = self.db, q if isinstance(q, str) else repr(q)
        self.r = None
        if "SET undone=true" in q:
            self.r = None if db.undone else (db.mode, ACTIONS)
            db.undone = True
        elif "SET undone=false" in q:
            db.undone = False
        elif "SET undo_state=NULL" in q:
            db.state = None
        elif "SET undo_state =" in q:
            if db.fail_save:
                raise RuntimeError("no space left")
            db.state = {**json.loads(params[0]), "at": "2026-12-18 12:00:00+00"}
        elif "SELECT undo_state IS NOT NULL" in q:
            self.r = (db.state is not None,)
        elif "SELECT undo_state" in q:
            self.r = (json.loads(json.dumps(db.state)),)
        elif "schemata" in q:
            self.r = (1,) if db.anchor else None
        elif "FOR UPDATE" in q:
            self.r = (0, "snap_u", [], [], [], db.mode, "snap_p", None)
        elif "FROM panel.snapshots s" in q:
            self.r = db.snap

    def fetchone(self):
        return self.r

    def fetchall(self):
        return [(1,), (2,)]         # drop_edited: nobody edited


class Conn:
    autocommit = False

    def __init__(self, db):
        self.db = db

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def cursor(self):
        return Cur(self.db)

    def commit(self):
        pass

    rollback = close = commit


MOVED, AUDIT, VALUES = [], [], {"fail": False, "got": None}
REFUSE = {"fid": None}


def fake_actions(actions, keep_options=None):
    MOVED.append([a["field_id"] for a in actions])
    return [{"field_id": a["field_id"], "op": a["op"], "error": "busy"}
            for a in actions if a["field_id"] == REFUSE["fid"]]


def fake_values(cur, schema, actions, put_back):
    if VALUES["fail"]:
        raise RuntimeError("lock timeout")
    VALUES["got"] = put_back
    return 2, []


sr.undo_schema_actions = fake_actions
srv.undo_patched_columns = fake_values
ru.snapshot_before_undo = lambda t, r, a: {"id": 1}
ru.plan_before_undo = lambda r, a: (
    [{"field_id": 8, "table_id": 5, "op": "patched", "put_back": 2, "kept_edited": 0}], {8: [1, 2]}, {})
rr.audit.log_change = lambda action, *a, **k: AUDIT.append((action, a[2]))
rr._tables_changed = lambda t: None


def use(db):
    rr._conn = up._conn = lambda: Conn(db)
    MOVED.clear(), AUDIT.clear()
    return db


def undo():
    try:
        return rr.undo_restore("sandbox", 7, {}), ""
    except (ValueError, RuntimeError) as e:
        return None, str(e)


print("A. the anchor is gone")
for mode in ("schema", "schema+rows"):
    db = use(DB(anchor=False, mode=mode))
    out, err = undo()
    check(f"{mode}: refused, no field changed", out is None and MOVED == [] and "no longer" in err, (MOVED, err))
    out, err = undo()
    check(f"{mode}: a second click changes nothing either", MOVED == [] and db.undone is False, MOVED)

print("B. the value half fails")
db = use(DB())
VALUES["fail"], REFUSE["fid"] = True, 9
out, err = undo()
check("the owner is told it stopped halfway", "halfway" in err, err)
check("the audit log has it", AUDIT and AUDIT[-1][1].get("halfway") is True, AUDIT)
check("Undo is still offered, the finished half is remembered",
      db.undone is False and db.state and db.state["done"] is True, db.state)
VALUES["fail"], REFUSE["fid"] = False, None
out, err = undo()
check("second click: only the field Baserow had refused is sent again", MOVED == [[8, 9], [9]], MOVED)
check("second click: the values planned BEFORE the fields moved come back", VALUES["got"] == {8: [1, 2]}, VALUES)
check("finished: undone, nothing left over", db.undone and db.state is None and not err, (db.state, err))

print("C. the plan cannot be stored")
db = use(DB())
db.fail_save = True
out, err = undo()
check("no field is touched, Undo still offered", out is None and MOVED == [] and not db.undone, (MOVED, err))

print("D. deleting a snapshot")
DESIGNER = {"tenant_id": "sandbox", "user": {"roles": ["role2"], "designer": True}}
OWNER = {"tenant_id": "sandbox", "user": {"roles": ["owner"]}}
GONE, LAST = [], []
rs._require_workspace = lambda c: None
rs.sm.delete_snapshot = lambda t, i: GONE.append(i) or True


@contextmanager
def free(t):
    yield


@contextmanager
def busy(t):
    raise ValueError("Another restore or Undo is running")
    yield


def delete(snap, who, **kw):
    GONE.clear()
    LAST.clear()
    use(DB(snap=snap))
    try:
        rs.delete_snapshot(3, current=who, **kw)
        return 200, list(GONE)
    except HTTPException as e:
        LAST.append(e.detail)
        return e.status_code, list(GONE)


rs.restore_lock = free
AT = "2026-12-18T21:10:58Z"
for name, snap in (("needed by an open Undo", ("x", "snapshot", 7, AT)),
                   ("taken by a data restore", ("Before data restore", "snapshot", None, None)),
                   ("taken by a table restore", ("Before table restore · table 5", "snapshot", None, None)),
                   ("taken before an Undo", ("Before Undo of restore #7", "snapshot", None, None)),
                   ("a recovery copy", ("", "recovery", None, None))):
    check(f"designer, {name}: 403, kept", delete(snap, DESIGNER) == (403, []))
    check(f"designer, {name}: the confirm flag does not help",
          delete(snap, DESIGNER, confirm_undo_loss=True) == (403, []))
    if snap[2] is None:
        check(f"owner, {name}: deleted", delete(snap, OWNER) == (200, [3]))
    else:       # T2466
        check(f"owner, {name}: 409 first, kept", delete(snap, OWNER) == (409, []))
        d = LAST[0]
        check("the 409 has a code, the date of the restore and the reason",
              d["code"] == "snapshot_undo_needed" and d["params"]["at"] == AT
              and "no longer be possible" in d["params"]["message"], d)
        check(f"owner, {name}, confirmed: deleted", delete(snap, OWNER, confirm_undo_loss=True) == (200, [3]))
check("designer's own snapshot: deleted",
      delete(("before price import", "snapshot", None, None), DESIGNER) == (200, [3]))
check("an id that is not there reaches the delete (its 404)", delete(None, OWNER) == (200, [3]))
rs.restore_lock = busy
check("while a restore or Undo runs: 409 for the owner too", delete(("x", "snapshot", 7, AT), OWNER, confirm_undo_loss=True) == (409, []))

print("E. real Postgres")
DSN = os.environ.get("EDABLO_TEST_PG_DSN")
if not DSN or "dbname=postgres" not in DSN:
    print("  skip (EDABLO_TEST_PG_DSN not set)")
else:
    import psycopg2

    from backend import pg
    rr._conn = up._conn = lambda: psycopg2.connect(DSN)
    pg.pg_connect = lambda **k: psycopg2.connect(DSN)
    c = psycopg2.connect(DSN)
    c.autocommit = True
    cur = c.cursor()
    cur.execute("DROP SCHEMA IF EXISTS panel CASCADE; DROP SCHEMA IF EXISTS snap_u CASCADE; "
                "DROP SCHEMA public CASCADE; CREATE SCHEMA public; CREATE SCHEMA snap_u; "
                "CREATE TABLE public.database_table_5 (id int, updated_on timestamptz); "
                "INSERT INTO public.database_table_5 SELECT g, now() - interval '1 day' FROM generate_series(1,2) g")
    rr._ensure_registry(cur)
    cur.execute("INSERT INTO panel.recovery_restores (id, tenant_id, snap_schema, table_id, undo_schema, mode, schema_actions) "
                "VALUES (7,'sandbox','snap_p',0,'snap_u','schema',%s)", (json.dumps(ACTIONS),))
    MOVED.clear()
    VALUES["fail"] = True
    out, err = undo()
    check("stopped halfway", "halfway" in err, err)
    cur.execute("UPDATE public.database_table_5 SET updated_on = now() + interval '1 second' WHERE id=2")
    p = ru.plan("sandbox", 7)
    check("the preview says it continues, and counts the edited row as kept",
          p["continues"] and p["cells_put_back"] == 1 and p["cells_kept"] == 1, p)
    VALUES["fail"] = False
    out, err = undo()
    check("the edited row is left alone, the other comes back", VALUES["got"] == {8: [1]}, (VALUES, err))
    cur.execute("SELECT undone, undo_state FROM panel.recovery_restores WHERE id=7")
    check("undone, state cleared", cur.fetchone() == (True, None))
    cur.execute("CREATE TABLE IF NOT EXISTS panel.snapshots (id int, tenant_id text, label text, "
                "kind text, schema_name text)")
    cur.execute("INSERT INTO panel.snapshots (id, tenant_id, label, kind, schema_name) "
                "VALUES (3,'sandbox','x','snapshot','snap_u')")
    up.refuse_anchor_delete("sandbox", 3, OWNER)
    check("real SQL: the Undo is done, the owner needs no confirmation", True)
    cur.execute("UPDATE panel.recovery_restores SET undone=false, created_at='2026-12-18 22:10:58+01'")
    try:
        up.refuse_anchor_delete("sandbox", 3, OWNER)
        check("real SQL: an open Undo asks first", False)
    except up.AnchorNeeded as e:
        check("real SQL: an open Undo asks first, with its date in UTC", (e.restore_id, e.at) == (7, AT), e.at)
    up.refuse_anchor_delete("sandbox", 3, OWNER, confirmed=True)
    up.refuse_anchor_delete("other", 3, OWNER)
    cur.execute("DROP SCHEMA snap_u")
    n = len(MOVED)
    out, err = undo()
    check("anchor dropped: refused, no field changed", "no longer" in err and len(MOVED) == n, err)
    try:
        ru.plan("sandbox", 7)
        check("the preview says so before the click", False)
    except ValueError as e:
        check("the preview says so before the click", "no longer" in str(e), e)
    cur.execute("UPDATE panel.recovery_restores SET undo_schema=''")
    out, err = undo()
    check("a restore without an anchor name: refused, no error", "no longer" in err, err)
    c.close()

if FAILS:
    print(f"FAIL test_t2459_undo_anchor: {len(FAILS)} failed")
    sys.exit(1)
print("PASS test_t2459_undo_anchor")
