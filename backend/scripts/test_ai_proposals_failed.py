#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_ai_proposals_failed.py -- T2146 (audit 2026-11-04, K-1 / S-4 / S-13):
# what `failed` and a stuck `applying` mean in panel.ai_proposals.
#
# Before: transition(..., "failed") stored only `error` -- the inverses a client
# reported with it were THROWN AWAY; `applying` had no age, so a closed tab left a
# row nobody could move, which dependents() counted for ever; and the lock was per
# proposal, so two structure applies in one tenant collided inside Baserow
# (GlitchTip #301-#303).
#
# No database: the connection is a recorder that answers each statement from a
# script, and the assertions read the SQL and the arguments transition() sends.
# What the SQL DOES was measured against a real Postgres 15 (ticket T2146, Verify 2:
# the guards, the TTL release and the tenant serialization, statement by statement);
# this file pins that those statements keep being sent.
#
#   python3 backend/scripts/test_ai_proposals_failed.py
import json
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from backend import ai_proposals as ap  # noqa: E402

FAILS = []


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + ((" -- %r" % (detail,)) if (detail is not None and not cond) else ""))
    if not cond:
        FAILS.append(name)


def raised(fn, exc):
    try:
        fn()
    except exc as e:
        return str(e) or True
    return False


NOW = datetime.now(timezone.utc)
FRESH = NOW - timedelta(minutes=1)
STALE = NOW - timedelta(minutes=ap.APPLYING_STALE_MINUTES + 1)


class Cur:
    def __init__(self, db):
        self.db = db
        self.res = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, args=()):
        self.db.log.append((" ".join(sql.split()), list(args)))
        self.res = list(self.db.answer(" ".join(sql.split()), list(args)) or [])

    def fetchone(self):
        return self.res[0] if self.res else None

    def fetchall(self):
        return self.res


class Db:
    """One scripted database. `stored` = what _stored() reads; `others` = the
    tenant's other `applying` rows; `hit` = does the compare-and-set match;
    `state` = what the refusal SELECT reads when it does not."""

    def __init__(self, stored=None, others=(), hit=True, state=None, deps=None):
        self.stored, self.others, self.hit, self.state, self.deps = stored, list(others), hit, state, deps
        self.borne = None
        self.log = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def cursor(self):
        return Cur(self)

    def close(self):
        pass

    def answer(self, sql, args):
        if sql.startswith("SELECT status, status_by, backup IS NOT NULL"):   # T2578
            return [self.borne] if self.borne else []
        if sql.startswith("SELECT status, proposal, id_floor"):
            return [self.stored] if self.stored else []
        if sql.startswith("SELECT pg_advisory_xact_lock"):
            return [(None,)]
        if sql.startswith("SELECT id, summary, status_by, status_at, proposal"):
            return self.others
        if sql.startswith("SELECT inverse_ops, status_at"):
            return [self.deps[0]] if self.deps else []
        if sql.startswith("SELECT id, summary, status, status_at, created_by, instance, proposal"):
            return self.deps[1] if self.deps else []
        if sql.startswith("UPDATE"):
            return [("prp_x",)] if self.hit else []
        if sql.startswith("SELECT status, status_at, status_by"):
            return [self.state] if self.state else []
        return []

    def updates(self):
        return [(s, a) for s, a in self.log if s.startswith("UPDATE")]


def use(db):
    ap._conn = lambda: db
    return db


ap._DDL_DONE = True
ap.get = lambda tid, pid: {"id": pid}


class Probe:
    def row_exists(self, tid, rid):
        return True

    def max_row_id(self, tid):
        return 100

    def max_table_id(self):
        return 900

    def max_field_id(self):
        return 9000

    def row_values(self, wanted):   # T2468: what the server reads at the lock
        return {w: {"Notes": "old"} for w in wanted}

    def field_def(self, tid, fid):
        return {"id": fid, "name": "F", "description": "was"}


ROW_OP = {"kind": "row.update", "target": {"tableId": 7, "rowId": 21}, "payload": {"Notes": "new"}}
ROW_OP2 = {"kind": "row.update", "target": {"tableId": 7, "rowId": 22}, "payload": {"Notes": "new"}}
DATA = {"ops": [ROW_OP, ROW_OP2]}
BUILD = {"ops": [{"kind": "field.update", "target": {"tableId": 7, "fieldId": 5}, "payload": {"description": "x"}}]}
INV1 = {"kind": "row.patch", "tableId": 7, "rowId": 21, "restore": {"Notes": "old"}, "applied": {"Notes": "new"}}
FLOOR = {"values": {"row:7:21": {"Notes": "old"}, "row:7:22": {"Notes": "old"}}}   # T2468

print("[1] failed carries the inverses of what is still applied")
db = use(Db(stored=("applying", DATA, FLOOR)))
ap.transition("t", "prp_x", "failed", by="u", error="step 2 may have completed", inverse_ops=[INV1], probe=Probe())
sql, args = db.updates()[0]
check("failed + inverse_ops writes the inverse_ops column",
      "inverse_ops = CASE WHEN status='applying' THEN %s::jsonb ELSE inverse_ops END" in sql, sql)
check("...the stored value is the CHECKED descriptor of the first op",
      any(isinstance(a, str) and a.startswith("[") and json.loads(a) == [INV1] for a in args), args)
check("...and the error still travels", "error=%s" in sql and "step 2 may have completed" in args)
check("...from the state that was read", ["applying"] in args, args)

db = use(Db(stored=("applying", DATA, {})))
bad = raised(lambda: ap.transition("t", "prp_x", "failed", by="u",
                                   inverse_ops=[dict(INV1, rowId=999)], probe=Probe()), ValueError)
check("an inverse no op of the proposal accounts for is refused with failed too (same check_against)",
      bad and "refused" in str(bad), bad)
check("...before any UPDATE", not db.updates())

bad = raised(lambda: ap.transition("t", "prp_x", "failed", by="u", inverse_ops=[{"kind": "table.drop"}]), ValueError)
check("an unknown inverse kind is refused with failed", bool(bad))

db = use(Db(stored=("applying", DATA, FLOOR)))
ap.transition("t", "prp_x", "failed", by="u", error="boom")
check("failed WITHOUT inverse_ops leaves the column alone (an older client, the connector)",
      "inverse_ops" not in db.updates()[0][0], db.updates()[0][0])
check("...and reads no stored row for it", not any(s.startswith("SELECT status, proposal") for s, _ in db.log))

db = use(Db(stored=("applied", DATA, {})))
ap.transition("t", "prp_x", "failed", by="u", inverse_ops=[INV1], probe=Probe())
check("failed reported on an APPLIED row (T2102 cascade) never rewrites its stored inverses",
      "inverse_ops" not in db.updates()[0][0], db.updates()[0][0])

db = use(Db(stored=("applying", DATA, {})))
ap.transition("t", "prp_x", "applied", by="u", inverse_ops=[INV1], probe=Probe())
check("applied is unchanged: inverse_ops set, error cleared",
      "inverse_ops=%s::jsonb" in db.updates()[0][0] and "error=NULL" in db.updates()[0][0])

print("[1b] T2693: the write applies to the state the list was checked against")
for read in ("proposed", "applied"):
    db = use(Db(stored=(read, DATA, {}), hit=False, state=("applying", FRESH, "u", False, 0)))
    bad = raised(lambda: ap.transition("t", "prp_x", "applied", by="u", inverse_ops=[INV1], probe=Probe()),
                 ap.TransitionError)
    args = db.updates()[0][1]
    check("read %r: the write matches no state, whatever the row is by then" % read,
          [] in args and bool(bad), args)

print("[2] the two ways out of failed are conditional")
db = use(Db(stored=("failed", DATA, {})))
ap.transition("t", "prp_x", "applying", by="u", probe=Probe())
sql, args = db.updates()[0]
check("applying: from the state that was read", ["failed"] in args or ["proposed"] in args, args)
check("applying from failed needs NO backup and NO inverse_ops",
      "(status <> 'failed' OR (backup IS NULL AND NOT (inverse_ops IS NOT NULL AND inverse_ops <> '[]'::jsonb)))" in sql, sql)
db = use(Db(stored=None))
ap.transition("t", "prp_x", "undone", by="u")
sql, args = db.updates()[0]
check("undone: from applied or failed", ["applied", "failed"] in args, args)
check("undone from failed needs stored inverse_ops",
      "(status <> 'failed' OR (inverse_ops IS NOT NULL AND inverse_ops <> '[]'::jsonb))" in sql, sql)

from backend import proposal_run  # noqa: E402
R = proposal_run.refusal
check("refusal: failed with a backup -> would replace the backup",
      "replace that backup" in R("prp_x", "applying", ["proposed", "failed"], ("failed", NOW, "u", True, 0), False))
check("refusal: failed with steps recorded -> undo it first",
      "2 step(s) still applied; undo it first" in R("prp_x", "applying", ["proposed", "failed"], ("failed", NOW, "u", False, 2), False))
check("refusal: a second applying says whose lock it is and when it can be released",
      all(w in R("prp_x", "applying", ["proposed", "failed"], ("applying", NOW, "ed", False, 0), False)
          for w in ("already being applied", "by ed", "released after %d min" % ap.APPLYING_STALE_MINUTES)))
check("refusal: undo of a failed row with nothing stored",
      "no recorded undo" in R("prp_x", "undone", ["applied", "failed"], ("failed", NOW, "u", False, 0), False))
check("refusal: everything else keeps the old sentence",
      R("prp_x", "rejected", ["proposed"], ("applied", NOW, "u", False, 0), False)
      == "proposal prp_x is applied; rejected is allowed only from proposed")
db = use(Db(stored=("failed", DATA, {}), hit=False, state=("failed", NOW, "u", True, 0)))
msg = raised(lambda: ap.transition("t", "prp_x", "applying", by="u", probe=Probe()), ap.TransitionError)
check("the refused compare-and-set raises that sentence", msg and "replace that backup" in msg, msg)
db = use(Db(stored=None, hit=False, state=None))
check("an absent row is still KeyError", raised(lambda: ap.transition("t", "prp_x", "undone", by="u"), KeyError))

# T2576: steps with no stored inverse, taken back by the tab that ran them
db = use(Db(stored=None))
ap.transition("t", "prp_x", "undone", by="ann", taken_back=True)
sql, args = db.updates()[0]
check("taken_back: failed needs no backup AND the same person who reported the failure",
      "(status <> 'failed' OR (inverse_ops IS NOT NULL AND inverse_ops <> '[]'::jsonb) OR (backup IS NULL AND status_by=%s))" in sql
      and args[-1] == "ann", (sql, args))
check("...as many values as places", sql.count("%s") == len(args), (sql.count("%s"), len(args)))
db = use(Db(stored=("failed", DATA, {})))
ap.transition("t", "prp_x", "applying", by="ann", taken_back=True, probe=Probe())
check("taken_back changes nothing for another move", "status_by=%s))" not in db.updates()[0][0])

# T2578: the audit line rests on the locked row, never on the request alone
for name, row, by, want in (
        ("failed, nothing recorded, the same person", ("failed", "ann", False, 0, [ROW_OP]), "ann", True),
        ("applied, fewer inverses than steps", ("applied", "ann", False, 1, [ROW_OP, ROW_OP2]), "ann", True),
        ("NEG another person", ("failed", "ann", False, 0, [ROW_OP]), "bob", False),
        ("NEG failed with inverses recorded", ("failed", "ann", False, 1, [ROW_OP]), "ann", False),
        ("NEG applied with every inverse", ("applied", "ann", False, 1, [ROW_OP]), "ann", False),
        ("NEG a backup was made", ("failed", "ann", True, 0, [ROW_OP]), "ann", False),
        ("NEG no such row", None, "ann", False)):
    db = use(Db(stored=None))
    db.borne = row
    got = ap.transition("t", "prp_x", "undone", by=by, taken_back=True)
    check("taken_back is said: " + name, got.get("taken_back", False) is want, got)
    check("...read under a lock, before the update", [s.endswith("FOR UPDATE") for s, _ in db.log if s.startswith("SELECT status, status_by, backup IS")] == [True])
db = use(Db(stored=None))
db.borne = ("failed", "ann", False, 0, [ROW_OP])
check("NEG nobody claimed it: not said", "taken_back" not in ap.transition("t", "prp_x", "undone", by="ann"))

from backend import audit, router_ai_builder as rb  # noqa: E402
LINES = []
real_log, audit.log_change = audit.log_change, lambda *a, **k: LINES.append(repr(a) + repr(k))
rb._audit({"tenant_id": "t"}, "prp_x", "undone", {"id": "prp_x", "taken_back": True})
rb._audit({"tenant_id": "t"}, "prp_x", "undone", {"id": "prp_x"})
audit.log_change = real_log
check("the audit line follows the row", len(LINES) == 2 and "took the steps back" in LINES[0] and "took the steps back" not in LINES[1], LINES)

print("[3] a lock has an age: stale, release")
check("is_stale: applying older than the TTL", ap.is_stale("applying", STALE, NOW))
check("is_stale: a fresh lock is not", not ap.is_stale("applying", FRESH, NOW))
check("is_stale: only `applying` can be stale", not ap.is_stale("applied", STALE, NOW) and not ap.is_stale("failed", STALE, NOW))
check("is_stale: a naive timestamp is read as UTC", ap.is_stale("applying", STALE.replace(tzinfo=None), NOW))
row = ap._row(("id", "status", "status_at"), ("prp_x", "applying", STALE))
check("rows carry stale=True for a lock past the TTL", row["stale"] is True and isinstance(row["status_at"], str))
check("...and stale=False otherwise",
      ap._row(("id", "status", "status_at"), ("prp_x", "applying", FRESH))["stale"] is False
      and ap._row(("id", "status", "status_at"), ("prp_x", "applied", STALE))["stale"] is False)

db = use(Db(stored=None))
ap.transition("t", "prp_x", "failed", by="ed", release=True, error="ignored", inverse_ops=[INV1])
sql, args = db.updates()[0]
check("release: only a row that is applying AND older than the TTL",
      "status='applying' AND status_at < now() - make_interval(mins => %s)" in sql and args[-1] == ap.APPLYING_STALE_MINUTES, (sql, args))
err = [a for a in args if isinstance(a, str) and a.startswith("Released by")]
check("release: the server writes the error -- who released it and what that means",
      err and "Released by ed" in err[0] and "may have completed on the server" in err[0]
      and "check before applying again" in err[0], args)
check("release: a client-supplied error / inverse_ops is not taken", "ignored" not in args and "inverse_ops" not in sql)
check("release goes with to=failed only", raised(lambda: ap.transition("t", "prp_x", "proposed", by="u", release=True), ValueError))
db = use(Db(stored=None, hit=False, state=("applying", FRESH, "ed", False, 0)))
msg = raised(lambda: ap.transition("t", "prp_x", "failed", by="u", release=True), ap.TransitionError)
check("release of a FRESH lock is refused: the tab may still be working",
      msg and "may still be working" in msg and "%d min" % ap.APPLYING_STALE_MINUTES in msg, msg)
db = use(Db(stored=None, hit=False, state=("applied", FRESH, "ed", False, 0)))
msg = raised(lambda: ap.transition("t", "prp_x", "failed", by="u", release=True), ap.TransitionError)
check("release of a row that is not applying is refused", msg and "only a proposal stuck in applying" in msg, msg)

print("[4] dependents: what still holds work in the data")
C = ap.counts_as_dependent
check("applied counts", C("applied", STALE, False, NOW))
check("a FRESH applying counts", C("applying", FRESH, False, NOW))
check("a STALE applying does NOT (it blocked the parent's undo for ever)", not C("applying", STALE, False, NOW))
check("failed with recorded steps counts (they are still in the table)", C("failed", STALE, True, NOW))
check("failed with nothing recorded does not", not C("failed", STALE, False, NOW))
check("undone / rejected / proposed never count",
      not any(C(s, FRESH, True, NOW) for s in ("undone", "rejected", "proposed")))
created_by_parent = [{"kind": "table.delete_if_seed", "tableId": 7, "seeded": 2, "fields": []}]
child = {"ops": [{"kind": "field.create", "target": {"tableId": 7}, "payload": {}}]}
later = [
    ("prp_stale", "s", "applying", STALE, "u", None, child, False),
    ("prp_fresh", "s", "applying", FRESH, "u", None, child, False),
    ("prp_applied", "s", "applied", FRESH, "u", None, child, True),
    ("prp_failed_kept", "s", "failed", FRESH, "u", None, child, True),
    ("prp_failed_clean", "s", "failed", FRESH, "u", None, child, False),
]
db = use(Db(deps=((created_by_parent, STALE - timedelta(hours=1)), later)))
got = [d["id"] for d in ap.dependents("t", "prp_parent")]
check("dependents(): the stale applying row is not counted, the other three holders are",
      got == ["prp_fresh", "prp_applied", "prp_failed_kept"], got)
check("...and the query asks for failed rows too",
      any("status IN ('applied', 'applying', 'failed')" in s for s, _ in db.log))

print("[5] one structure apply per tenant")
check("schema_ops: table.* and field.* write Baserow structure",
      ap.schema_ops(BUILD) and ap.schema_ops({"ops": [{"kind": "table.create"}]})
      and ap.schema_ops({"ops": [{"kind": "field.delete"}]}))
check("schema_ops: rows, pages, the menu and field_meta do not",
      not ap.schema_ops(DATA) and not ap.schema_ops({"ops": [{"kind": "page.save"}, {"kind": "sidebar.save"},
                                                             {"kind": "field_meta.save"}, {"kind": "row.create"}]}))
db = use(Db(stored=("proposed", BUILD, None), others=[("prp_other", "Add fields", "ed", FRESH, BUILD)]))
msg = raised(lambda: ap.transition("t", "prp_x", "applying", by="u", probe=Probe()), ap.TransitionError)
check("a second STRUCTURE apply is refused while another holds a fresh lock, and names it",
      msg and "prp_other" in msg and "Add fields" in msg and "by ed" in msg, msg)
check("...under the tenant's advisory lock, before any UPDATE",
      any(s.startswith("SELECT pg_advisory_xact_lock") and a == ["ai_proposals.apply:t"] for s, a in db.log)
      and not db.updates(), db.log)
db = use(Db(stored=("proposed", BUILD, None), others=[("prp_other", "Add fields", "ed", STALE, BUILD)]))
ap.transition("t", "prp_x", "applying", by="u", probe=Probe())
check("a STALE lock does not block the tenant", len(db.updates()) == 1)
db = use(Db(stored=("proposed", BUILD, None), others=[("prp_other", "Edit a record", "ed", FRESH, DATA)]))
ap.transition("t", "prp_x", "applying", by="u", probe=Probe())
check("a record-only apply in flight does not block a structure apply", len(db.updates()) == 1)
db = use(Db(stored=("proposed", DATA, None), others=[("prp_other", "Add fields", "ed", FRESH, BUILD)]))
ap.transition("t", "prp_x", "applying", by="u", probe=Probe())
check("a record-only proposal is never serialized (a worker's one-cell change does not wait)",
      len(db.updates()) == 1 and not any(s.startswith("SELECT pg_advisory_xact_lock") for s, _ in db.log))

print("[6] the backup goes UNDER the lock; the list finds what needs attention")
db = use(Db())
ap.store_backup("t", "prp_x", {"kind": "field.delete", "exported": 4})
sql, args = db.updates()[0]
check("store_backup writes only to a row that still holds the lock",
      "SET backup=%s::jsonb" in sql and "AND status='applying'" in sql, sql)
db = use(Db(hit=False))
check("store_backup on a released row stores nothing and says so", ap.store_backup("t", "prp_x", {"kind": "x"}) is None)
check("transition() no longer takes a backup (it cannot be made before the lock)",
      raised(lambda: ap.transition("t", "prp_x", "applying", by="u", backup={}), TypeError))
db = use(Db())
ap.list_for("t", status=ap.ATTENTION)
sql, args = db.log[-1]
check("status=attention lists applying + failed", "status = ANY(%s)" in sql and ["applying", "failed"] in args, (sql, args))
db = use(Db())
ap.list_for("t", status="applied")
check("a plain status filter is unchanged", "status=%s" in db.log[-1][0] and "applied" in db.log[-1][1])

print("[7] T2728: only the first steps were saved, the others never sent")
from fastapi import HTTPException  # noqa: E402
from backend import ai_record_ops, proposal_rest as pr  # noqa: E402


def val(sql, args, col):
    """The argument that goes into `col` of the UPDATE."""
    return args[sql[:sql.index(col + "=%s")].count("%s")]


db = use(Db(stored=("applying", DATA, FLOOR)))
ap.transition("t", "prp_x", "failed", by="u", error="e", inverse_ops=[INV1], kept=1, probe=Probe())
sql, args = db.updates()[0]
check("failed with kept: how many steps are saved is stored", val(sql, args, "kept") == 1, (sql, args))
check("...as many values as places", sql.count("%s") == len(args))
for name, more in (("every step", {"kept": 2}), ("more than have an Undo", {"kept": 3}), ("not a number", {"kept": True}), ("nothing said", {})):
    db = use(Db(stored=("applying", DATA, FLOOR)))
    ap.transition("t", "prp_x", "failed", by="u", inverse_ops=[INV1], probe=Probe(), **more)
    check("NEG kept, %s: a plain failed" % name, val(*db.updates()[0], "kept") is None, db.updates()[0])
check("NEG a package is all or nothing", pr.kept_steps({"ops": [dict(ROW_OP, **{"as": "a"}), ROW_OP2]}, [INV1], 1) is None)
check("NEG the inverses must be those of the first steps",
      pr.kept_steps({"ops": [{"kind": "row.create"}, ROW_OP, ROW_OP2]}, [INV1], 1) is None)

NEWER = type("Newer", (Probe,), {"row_values": lambda self, wanted: {w: {"Notes": "newer"} for w in wanted}})
db = use(Db(stored=("failed", DATA, FLOOR)))
ap.transition("t", "prp_x", "applying", by="u", rest=1, probe=NEWER())
sql, args = db.updates()[0]
check("the rest: only from failed, without a backup, with the number the tab saw",
      sql.count("status='failed' AND backup IS NULL AND kept=%s") == 1 and args[-1] == 1 and sql.count("%s") == len(args), (sql, args))
check("...the number is cleared with the lock, and what was made stays", val(sql, args, "kept") is None and "made=NULL" not in sql, sql)
floor = json.loads(args[sql[:sql.index("id_floor=%s")].count("%s")])
check("...the saved step keeps the value it replaced, the other takes the value of now",
      floor["values"] == {"row:7:21": {"Notes": "old"}, "row:7:22": {"Notes": "newer"}}, floor)
db = use(Db(stored=("failed", DATA, FLOOR), hit=False, state=("failed", NOW, "u", False, 1)))
check("NEG another number, or none stored: refused, undo it first",
      "undo it first" in str(raised(lambda: ap.transition("t", "prp_x", "applying", by="u", rest=2, probe=Probe()), ap.TransitionError)))
check("a whole apply of such a row is still refused by the same guard", "rest" not in ap._GUARD["applying"] and "kept" not in ap._GUARD["applying"])
check("the request: a person asks with the number", pr.asked({"rest": 1}, "applying", None) == 1 and pr.asked({}, "applying", None) is None
      and pr.asked({"rest": 1}, "failed", None) is None)
check("NEG a token, or no number", raised(lambda: pr.asked({"rest": 1}, "applying", "tok"), HTTPException)
      and raised(lambda: pr.asked({"rest": True}, "applying", None), HTTPException) and raised(lambda: pr.asked({"rest": 0}, "applying", None), HTTPException))
real, seen = ai_record_ops.refresh, []
ai_record_ops.refresh = lambda cur, p: seen.append(p["ops"]) or dict(p, ops=[dict(o, fresh=1) for o in p["ops"]])
got = pr.refresh({}, DATA, 1)["ops"]
ai_record_ops.refresh = real
check("the checks at the lock look only at the steps still to run", seen == [[ROW_OP2]] and got == [ROW_OP, dict(ROW_OP2, fresh=1)], (seen, got))

print()
if FAILS:
    print("FAILED %d: %s" % (len(FAILS), FAILS))
    sys.exit(1)
print("ai proposals: failed / stale / release / serialization OK")
