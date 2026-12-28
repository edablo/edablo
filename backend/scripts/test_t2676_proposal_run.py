#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_t2676_proposal_run.py -- T2676: the server's own record of an apply.
#   A. the create routes note the table / field with the proposal the request names
#   B. the Undo of a create is built from that note
#   C. `applied` and the note agree
#   D. a package step's name stands for a noted table
#   E. a lock nobody uses ends; one in use stays
# No database: scripted cursors.
#   python3 backend/scripts/test_t2676_proposal_run.py
import json
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402

from backend import ai_proposals as ap, proposal_inverse as pi, provenance  # noqa: E402
from backend import pat_inverse_guard as g  # noqa: E402

try:
    from backend import proposal_run as run
except ImportError:
    run = None

FAILS = []


def check(name, cond, extra=None):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or extra is None else "  -> %r" % (extra,)))
    if not cond:
        FAILS.append(name)


def outcome(fn):
    try:
        return fn()
    except (ValueError, HTTPException, TypeError, ap.TransitionError) as e:
        return e


class Probe:
    """Tables 101, 102 and fields 701, 702 (table 10) are all newer than the lock."""
    tenant_id = None

    def __init__(self, *a, **k):
        pass

    def max_table_id(self):
        return 100

    def max_field_id(self):
        return 700

    def table_in_tenant(self, tid):
        return int(tid) in (10, 101, 102)

    def field_table(self, fid):
        return {701: 10, 702: 10}.get(int(fid))

    def row_count(self, tid):
        return 7

    def field_ids(self, tid):
        return [903, 901, 902]

    def link_related(self, fid):
        return 55 if int(fid) == 701 else None


def accept(inv, prop, floor, made):
    """check_against with the record where the code takes one."""
    try:
        return pi.check_against(inv, prop, Probe(), floor, made=made)
    except TypeError:
        return pi.check_against(inv, prop, Probe(), floor)


TC = {"ops": [{"kind": "table.create", "target": {}, "payload": {"name": "Orders"}}]}
FC = {"ops": [{"kind": "field.create", "target": {"tableId": 10}, "payload": {"name": "Note", "type": "text"}}]}
FT, FF = {"table": 100}, {"field": 700}
MT = [{"kind": "table", "id": 101, "name": "Orders", "seeded": 2, "fields": [901, 902]}]
MF = [{"kind": "field", "id": 701, "tableId": 10, "name": "Note", "type": "text", "relatedFieldId": 55}]


def t_inv(tid, **k):
    return dict({"kind": "table.delete_if_seed", "tableId": tid, "seeded": 2}, **k)


def f_inv(fid, **k):
    return dict({"kind": "field.delete_if_empty", "tableId": 10, "fieldId": fid}, **k)


print("[B] the Undo of a create names a recorded object and carries its facts")
r = outcome(lambda: accept([t_inv(101)], TC, FT, MT))
check("the recorded table passes", isinstance(r, list) and r[0]["tableId"] == 101, r)
check("another table is refused", isinstance(outcome(lambda: accept([t_inv(102)], TC, FT, MT)), ValueError))
r = outcome(lambda: accept([t_inv(101, seeded=7, fields=[1], name="x")], TC, FT, MT))
check("rows, fields and name are the recorded ones", isinstance(r, list)
      and (r[0]["seeded"], r[0]["fields"], r[0]["name"]) == (2, [901, 902], "Orders"), r)
r = outcome(lambda: accept([f_inv(701)], FC, FF, MF))
check("the recorded field passes, with the way back of its link",
      isinstance(r, list) and r[0]["fieldId"] == 701 and r[0].get("relatedFieldId") == 55, r)
check("another field of the same table is refused",
      isinstance(outcome(lambda: accept([f_inv(702)], FC, FF, MF)), ValueError))
two = {"ops": TC["ops"] * 2}
check("one entry serves one step",
      isinstance(outcome(lambda: accept([t_inv(101), t_inv(101)], two, FT, MT)), ValueError))
check("fewer inverses than steps stay legal", outcome(lambda: accept([], TC, FT, MT)) == [])


class Cur:
    def __init__(self, db):
        self.db, self.res = db, []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, args=()):
        sql = " ".join(sql.split())
        self.db.log.append((sql, list(args)))
        self.res = self.db.answer(sql)

    def fetchone(self):
        return self.res[0] if self.res else None

    def fetchall(self):
        return self.res


class Db:
    def __init__(self, prop=None, made=None, ended=(), broken=False):
        self.prop, self.made, self.ended_ids, self.broken, self.log = prop, made, ended, broken, []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def cursor(self):
        return Cur(self)

    def close(self):
        pass

    def answer(self, sql):
        if self.broken:
            raise RuntimeError("no database")
        if sql.startswith("SELECT status, proposal, id_floor"):
            return [("applying", self.prop, dict(FT, **FF))]
        if sql.startswith("SELECT made"):
            return [(self.made,)]
        if sql.startswith("UPDATE") and "NOT EXISTS" in sql:
            return [(i,) for i in self.ended_ids]
        return [("prp_1",)] if sql.startswith("UPDATE") else []

    def updates(self):
        return [(s, a) for s, a in self.log if s.startswith("UPDATE")]


ap._DDL_DONE = ap._USES_DDL_DONE = True
ap.get = lambda t, pid: {"id": pid}


def use(db):
    ap._conn = lambda: db
    return db


print("[C] the report `applied`")


def report(prop, made, inv, to="applied"):
    db = use(Db(prop, made))
    return outcome(lambda: ap.transition("t", "prp_1", to, by="u", inverse_ops=inv, probe=Probe())), db


r, db = report(TC, MT, [t_inv(101)])
check("with its table recorded -> stored", r == {"id": "prp_1"} and len(db.updates()) == 1, r)
r, db = report(TC, None, [])
check("without a recorded table -> refused, nothing written", isinstance(r, ValueError) and not db.updates(), r)
r, db = report({"ops": FC["ops"] * 2}, MF, [f_inv(701)])
check("one of two fields recorded -> refused", isinstance(r, ValueError) and not db.updates(), r)
r, db = report({"ops": TC["ops"] + FC["ops"]}, MT, [t_inv(101)], to="failed")
check("`failed` halfway keeps the recorded step", r == {"id": "prp_1"} and len(db.updates()) == 1, r)
ROW = {"ops": [{"kind": "page.create", "target": {"pageId": "p"}, "payload": {}}]}
r, db = report(ROW, None, [{"kind": "page.delete_orphan", "pageId": "p"}])
check("a proposal that creates no table or field needs no record", r == {"id": "prp_1"}, r)
db = use(Db(TC))
ap._stored = lambda t, p: ("proposed", TC, None)
outcome(lambda: ap.transition("t", "prp_1", "applying", by="u", probe=Probe()))
check("a new apply starts with an empty record", any("made=NULL" in s for s, _ in db.updates()), db.log)

if run is None:
    check("proposal_run exists", False)
    print("%d FAILED" % len(FAILS))
    sys.exit(1)

print("[A] the create routes note what they made")
ME = {"tenant_id": "t", "session": {"login": "d@x", "pat": "tok"}}
pi.BaserowProbe = Probe
prov = {"v": {"origin": "ai", "proposalId": "prp_1"}}
provenance.get_provenance = lambda: prov["v"]
dropped = []
db = use(Db())
run.note_table(ME, {"id": 101, "name": "Orders"}, lambda: dropped.append(1))
sql, args = db.updates()[0]
check("table: id, name, rows and fields as the database has them now", json.loads(args[0]) ==
      [{"kind": "table", "id": 101, "name": "Orders", "seeded": 7, "fields": [901, 902, 903]}], args)
check("only on this tenant's proposal, only while it is applied",
      "status='applying'" in sql and args[1:] == ["prp_1", "t"], (sql, args))
db = use(Db())
run.note_field(ME, 10, {"id": 701, "name": "Note", "type": "link_row", "link_row_related_field_id": 55}, None)
check("field: id, table, type and the way back of a link", json.loads(db.updates()[0][1][0]) ==
      [{"kind": "field", "id": 701, "tableId": 10, "name": "Note", "type": "link_row", "relatedFieldId": 55}])
prov["v"] = None
db = use(Db())
run.note_table(ME, {"id": 101}, None)
check("a person working in Databases: nothing to note", not db.log and not dropped)
prov["v"] = {"proposalId": "prp_1"}
use(Db(broken=True))
r = outcome(lambda: run.note_table(ME, {"id": 101}, lambda: dropped.append(1)))
check("cannot be noted -> the table is taken back, 503", getattr(r, "status_code", 0) == 503 and dropped == [1], r)
src = {f: open(os.path.join(os.path.dirname(pi.__file__), f), encoding="utf-8").read()
       for f in ("router_rawdata.py", "router_rawdata_fields.py")}
check("both create routes call it", "note_table(_user, created" in src["router_rawdata.py"]
      and "note_field(_user, table_id, created" in src["router_rawdata_fields.py"])

print("[D] the name of a package step")
from backend import router_ai_package as RP  # noqa: E402
PKG = {"ops": [{"kind": "table.create", "as": "orders", "target": {}, "payload": {"name": "Orders"}},
               {"kind": "field.create", "target": {"tableId": "$table:orders"}, "payload": {"name": "N", "type": "text"}}]}
RP._require_row = lambda c, p: {}
RP._token_id = lambda c: None
RP._table_name = lambda t: "Orders"
RP.proposal_package_store.store_resolution = lambda *a: {"id": "prp_1"}
Probe.max_row_id = lambda self, t: 2
ap._stored = lambda t, p: ("applying", PKG, {"table": 100})
use(Db(PKG, MT))
r = outcome(lambda: RP.resolve_proposal("prp_1", {"bindings": {"orders": 101}}, ME))
check("the recorded table gets the name", isinstance(r, dict) and r["bindings"] == {"orders": 101}, r)
r = outcome(lambda: RP.resolve_proposal("prp_1", {"bindings": {"orders": 102}}, ME))
check("another table with the same name does not", getattr(r, "status_code", 0) == 400, r)

print("[E] a lock nobody uses")
NOW = datetime.now(timezone.utc)


def row(minutes, status="applying"):
    return {"id": "prp_1", "status": status, "token_id": "tok",
            "status_at": (NOW - timedelta(minutes=minutes)).isoformat()}


db = use(Db(ended=["prp_1"]))
check("fresh: not even asked", run.ended("t", row(run.IDLE_MINUTES - 1)) is False and not db.log)
check("not applying: not asked", run.ended("t", row(9999, "applied")) is False and not db.log)
check("old and unused: ended", run.ended("t", row(run.IDLE_MINUTES + 1)) is True)
sql, args = db.updates()[0]
check("by a compare-and-set that spares a lock with recent writes", "status='applying'" in sql and "NOT EXISTS" in sql
      and args[1:] == ["t", run.IDLE_MINUTES, run.IDLE_MINUTES, "prp_1"], (sql, args))
use(Db(ended=[]))
check("old but in use: stays", run.ended("t", row(run.IDLE_MINUTES + 1)) is False)
ap.get = lambda t, pid: row(run.IDLE_MINUTES + 1)
use(Db(ended=["prp_1"]))
r = outcome(lambda: g._proposal_row(ME))
check("a connector writes nothing more under an ended lock", getattr(r, "status_code", 0) == 403, r)
use(Db(ended=[]))
check("...and goes on while it is in use", outcome(lambda: g._proposal_row(ME)).get("id") == "prp_1")
use(Db(broken=True))
check("a read of proposals never fails over it", run.close_idle("t", None, None) == [])
use(Db(ended=["prp_1"]))
seen = []
run.close_idle("t", None, lambda i, r: seen.append((i, r["status"])))
check("a closed one is written to the audit log", seen == [("prp_1", "failed")], seen)

print()
if FAILS:
    print("%d FAILED" % len(FAILS))
    sys.exit(1)
print("all passed")
