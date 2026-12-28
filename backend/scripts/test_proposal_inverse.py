#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_proposal_inverse.py -- T2097: reported inverse_ops are
# checked against the stored proposal, never trusted. No database: the probe is
# a fake answering the few questions the checker asks.
#   python3 backend/scripts/test_proposal_inverse.py
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from backend import ai_proposals as ap  # noqa: E402
from backend import proposal_inverse as pi  # noqa: E402

FAILS = []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        FAILS.append(name)


def refused(fn):
    try:
        fn()
    except ValueError:
        return True
    return False


class Probe:
    """Tenant has tables 10 (rows 1..5), 20 and the new table 101 (2 seed rows).
    Fields: 500 (old, table 10), 701 (new, table 10), 702 (new, table 20)."""
    tables = {10, 20, 101}
    rows = {10: {1, 2, 3, 4, 5, 9}, 101: {1, 2}}
    fields = {500: 10, 701: 10, 702: 20}

    def table_in_tenant(self, tid):
        return int(tid) in self.tables

    def max_table_id(self):
        return 100

    def field_ids(self, tid):
        return [fid for fid, t in self.fields.items() if t == int(tid)] or ([901, 902] if int(tid) == 101 else [])

    def max_field_id(self):
        return 700

    def max_row_id(self, tid):
        return 5 if int(tid) == 10 else 0

    def row_exists(self, tid, rid):
        return rid in self.rows.get(int(tid), set())

    def row_count(self, tid):
        return len(self.rows.get(int(tid), set()))

    def field_table(self, fid):
        return self.fields.get(int(fid))


P = Probe()
# T2676: what the server recorded as created for the apply (proposal_run)
MADE_F = [{"kind": "field", "id": 701, "tableId": 10, "name": "Note", "type": "text"}]
MADE_T = [{"kind": "table", "id": 101, "name": "Orders", "seeded": 2, "fields": [901, 902]}]


def op(kind, target, payload=None):
    return {"kind": kind, "target": target, "payload": payload}


FIELD_CREATE = {"ops": [op("field.create", {"tableId": 10}, {"name": "Note", "type": "text"})]}
FLOOR_FC = pi.capture_floor(FIELD_CREATE, P)

print("[1] the ticket's attack: harmless field.create, inverse row.delete on a foreign table")
check("row.delete with no row op in the proposal -> refused",
      refused(lambda: pi.check_against([{"kind": "row.delete", "tableId": 20, "rowId": 3}],
                                       FIELD_CREATE, P, FLOOR_FC)))
check("row.patch with no row op -> refused",
      refused(lambda: pi.check_against([{"kind": "row.patch", "tableId": 10, "rowId": 1,
                                         "restore": {"Name": ""}}], FIELD_CREATE, P, FLOOR_FC)))
check("the legal inverse alongside a smuggled one -> the whole list refused",
      refused(lambda: pi.check_against([{"kind": "field.delete_if_empty", "tableId": 10, "fieldId": 701},
                                        {"kind": "table.delete_if_seed", "tableId": 20, "seeded": 0}],
                                       FIELD_CREATE, P, FLOOR_FC)))

print("[2] field.create -> field.delete_if_empty")
check("floor records the highest field id at the lock", FLOOR_FC == {"field": 700})
good = pi.check_against([{"kind": "field.delete_if_empty", "tableId": 10, "fieldId": 701,
                          "name": "Note", "type": "text", "extra": "x"}], FIELD_CREATE, P, FLOOR_FC, made=MADE_F)
check("the field this apply created passes", len(good) == 1 and good[0]["fieldId"] == 701)
check("stored shape keeps kind/tableId/fieldId (pat_inverse_guard reads them), drops unknown keys",
      set(good[0]) == {"kind", "tableId", "fieldId", "name", "type"})
check("an OLD field (below the floor) is refused",
      refused(lambda: pi.check_against([{"kind": "field.delete_if_empty", "tableId": 10, "fieldId": 500}],
                                       FIELD_CREATE, P, FLOOR_FC, made=MADE_F)))
check("a new field of ANOTHER table is refused",
      refused(lambda: pi.check_against([{"kind": "field.delete_if_empty", "tableId": 20, "fieldId": 702}],
                                       FIELD_CREATE, P, FLOOR_FC, made=MADE_F)))
check("tableId swapped to match the foreign field is refused",
      refused(lambda: pi.check_against([{"kind": "field.delete_if_empty", "tableId": 10, "fieldId": 702}],
                                       FIELD_CREATE, P, FLOOR_FC, made=MADE_F)))
check("no floor (lock taken before T2097) -> a new id cannot be proven, refused",
      refused(lambda: pi.check_against([{"kind": "field.delete_if_empty", "tableId": 10, "fieldId": 701}],
                                       FIELD_CREATE, P, None, made=MADE_F)))
check("empty list stays legal (less undo is never a risk)",
      pi.check_against([], FIELD_CREATE, P, FLOOR_FC, made=MADE_F) == [])

print("[3] table.create -> table.delete_if_seed")
TC = {"ops": [op("table.create", {"new": True}, {"name": "Orders"})]}
fl = pi.capture_floor(TC, P)
r = pi.check_against([{"kind": "table.delete_if_seed", "tableId": 101, "seeded": 2, "name": "Orders"}], TC, P, fl, made=MADE_T)
check("the new table passes", r[0]["tableId"] == 101 and r[0]["seeded"] == 2)
r = pi.check_against([{"kind": "table.delete_if_seed", "tableId": 101, "seeded": 9999}], TC, P, fl, made=MADE_T)
check("`seeded` is the recorded number, not the reported one", r[0]["seeded"] == 2)
check("T2102: the seed FIELDS are the recorded ones, never the claim",
      r[0]["fields"] == [901, 902])
r = pi.check_against([{"kind": "table.delete_if_seed", "tableId": 101, "seeded": 2, "fields": [1, 2, 3, 500]}], TC, P, fl, made=MADE_T)
check("a claimed field list (somebody else's 500) is overwritten", r[0]["fields"] == [901, 902])
check("an existing table (below the floor) is refused",
      refused(lambda: pi.check_against([{"kind": "table.delete_if_seed", "tableId": 20, "seeded": 0}], TC, P, fl, made=MADE_T)))
check("a table outside the tenant is refused",
      refused(lambda: pi.check_against([{"kind": "table.delete_if_seed", "tableId": 999, "seeded": 0}], TC, P, fl, made=MADE_T)))

print("[4] row ops")
RC = {"ops": [op("row.create", {"tableId": 10}, {"Name": "x"})]}
fl = pi.capture_floor(RC, P)
check("floor records the row table's highest id", fl == {"rows": {"10": 5}})
check("the created row (above the floor) passes",
      pi.check_against([{"kind": "row.delete", "tableId": 10, "rowId": 9}], RC, P, fl)[0]["rowId"] == 9)
RD = {"ops": [op("row.duplicate", {"tableId": 10, "rowId": 3})]}   # T2577
check("T2577 the copy passes, the record it was made from is refused", pi.capture_floor(RD, P) == {"rows": {"10": 5}}
      and pi.check_against([{"kind": "row.delete", "tableId": 10, "rowId": 9}], RD, P, fl)[0]["rowId"] == 9
      and refused(lambda: pi.check_against([{"kind": "row.delete", "tableId": 10, "rowId": 3}], RD, P, fl)))
RT = {"ops": [op("row.trash", {"tableId": 10, "rowId": 3, "record": "Saw"})]}
check("T2577 row.restore: the deleted record, under the name the card showed",
      pi.check_against([{"kind": "row.restore", "tableId": 10, "rowId": 3, "record": "other"}], RT, P, {})[0]["record"] == "Saw")
check("T2577 row.restore of another record or table, or a delete, is refused", all(
    refused(lambda b=b: pi.check_against([b], RT, P, {})) for b in (
        {"kind": "row.restore", "tableId": 10, "rowId": 4}, {"kind": "row.restore", "tableId": 20, "rowId": 3},
        {"kind": "row.restore", "tableId": 10}, {"kind": "row.delete", "tableId": 10, "rowId": 3})))
check("an old row is refused",
      refused(lambda: pi.check_against([{"kind": "row.delete", "tableId": 10, "rowId": 3}], RC, P, fl)))
check("rowId null (no id came back) is accepted: runInverse refuses it itself",
      pi.check_against([{"kind": "row.delete", "tableId": 10, "rowId": None}], RC, P, fl)[0]["rowId"] is None)
check("T2452 row.delete keeps `applied` (the record after the create) for Undo's touched-since check",
      pi.check_against([{"kind": "row.delete", "tableId": 10, "rowId": 9, "applied": {"Name": "x"}}], RC, P, fl)[0].get("applied") == {"Name": "x"})
check("T2452 row.delete `applied` that is not an object refused",
      refused(lambda: pi.check_against([{"kind": "row.delete", "tableId": 10, "rowId": 9, "applied": "x"}], RC, P, fl)))
RU = {"ops": [op("row.update", {"tableId": 10, "rowId": 4, "before": {"Name": "a"}}, {"Name": "b"})]}
# T2468: the values a partial undo writes back are the server's too, read at the lock
VAL = {"values": {"row:10:4": {"Name": "a"}, "field:10:500": {"name": "Old"},
                  "fm:10:500": {"location": None, "required": False}}}
check("row.patch of the updated row, restore within the payload, passes",
      len(pi.check_against([{"kind": "row.patch", "tableId": 10, "rowId": 4, "restore": {"Name": "a"},
                             "pageId": None, "widgetId": None}], RU, P, VAL)) == 1)
check("row.patch of ANOTHER row refused",
      refused(lambda: pi.check_against([{"kind": "row.patch", "tableId": 10, "rowId": 1,
                                         "restore": {"Name": "a"}}], RU, P, VAL)))
check("row.patch restoring a field the op never touched refused",
      refused(lambda: pi.check_against([{"kind": "row.patch", "tableId": 10, "rowId": 4,
                                         "restore": {"Price": 0}}], RU, P, VAL)))

_kept = pi.check_against([{"kind": "row.patch", "tableId": 10, "rowId": 4, "restore": {"Name": "a"},
                           "applied": {"Name": "b"}}], RU, P, VAL)
check("T2141 row.patch keeps `applied` (what the op wrote) for Undo's hand-edit check",
      len(_kept) == 1 and _kept[0].get("applied") == {"Name": "b"})
check("T2141 `applied` naming a field the op never touched refused",
      refused(lambda: pi.check_against([{"kind": "row.patch", "tableId": 10, "rowId": 4,
                                         "applied": {"Price": 0}}], RU, P, VAL)))

print("[5] field.update -> field.patch")
FU = {"ops": [op("field.update", {"tableId": 10, "fieldId": "field_500"}, {"name": "New"})]}
check("same field (field_N vs N) with restore of the changed key passes",
      len(pi.check_against([{"kind": "field.patch", "tableId": 10, "fieldId": 500,
                             "restore": {"name": "Old"}}], FU, P, VAL)) == 1)
check("restore carrying `type` refused (a conversion, not an undo)",
      refused(lambda: pi.check_against([{"kind": "field.patch", "tableId": 10, "fieldId": 500,
                                         "restore": {"name": "Old", "type": "number"}}], FU, P, {})))
check("another field refused",
      refused(lambda: pi.check_against([{"kind": "field.patch", "tableId": 10, "fieldId": 501,
                                         "restore": {"name": "Old"}}], FU, P, {})))

print("[6] page / sidebar / collections")
PG = {"ops": [op("page.create", {"pageId": "x_new"}, {}), op("page.save", {"pageId": "home"}, {}),
              op("sidebar.save", {"menu": True}, {}), op("record_form.save", {"tableId": 10}, {})]}
full = [{"kind": "page.delete_orphan", "pageId": "x_new", "rev": 1},
        {"kind": "page.restore", "pageId": "home", "before": {"widgets": []}, "rev": 4},
        {"kind": "sidebar.restore", "before": {"sections": []}, "rev": 2},
        {"kind": "collection.restore", "resource": "record-forms", "tableId": 10, "before": [], "rev": 3}]
# T2434: the documents the undo writes back are the SERVER's, read under the lock
SRV = {"before": {"page:home": {"widgets": ["server"]}, "sidebar": {"sections": ["server"]},
                  "coll:record-forms:10": {"forms": ["server"]}}}
check("one inverse per op, in execution order, passes", len(pi.check_against(full, PG, P, SRV)) == 4)
stored = pi.check_against(full, PG, P, SRV)
check("T2434: page.restore stores the server's before, not the reported one",
      stored[1]["before"] == {"widgets": ["server"]})
check("T2434: sidebar.restore stores the server's before", stored[2]["before"] == {"sections": ["server"]})
check("T2434: collection.restore stores the server's before", stored[3]["before"] == {"forms": ["server"]})
POISON = [dict(full[1], before={"widgets": [{"fileName": "foreign"}], "visibleTo": []})]
check("T2434: a forged `before` never reaches the store",
      pi.check_against(POISON, PG, P, SRV)[0]["before"] == {"widgets": ["server"]})
check("T2434: no server before (locked before the fix) -> the document inverse is dropped",
      [d["kind"] for d in pi.check_against(full, PG, P, {})] == ["page.delete_orphan"])
check("page.delete_orphan of a page the proposal did not create refused",
      refused(lambda: pi.check_against([{"kind": "page.delete_orphan", "pageId": "home"}], PG, P, {})))
check("collection.restore with the wrong resource refused",
      refused(lambda: pi.check_against([{"kind": "collection.restore", "resource": "record-layouts",
                                         "tableId": 10}], PG, P, {})))
check("each op is consumed once: two restores of one page refused",
      refused(lambda: pi.check_against([{"kind": "page.restore", "pageId": "home"},
                                        {"kind": "page.restore", "pageId": "home"}], PG, P, {})))
check("out of execution order refused",
      refused(lambda: pi.check_against([full[1], full[0]], PG, P, {})))
check("a subset (skipping an op) is legal", len(pi.check_against([full[0], full[3]], PG, P, SRV)) == 2)

print("[6b] T2113: the high-risk inverses name exactly the object the op acted on")
TC = {"id": "prp_hr", "ops": [op("field.type_change", {"tableId": 10, "fieldId": 500}, {"type": "text"})]}
good = pi.check_against([{"kind": "field.restore_type", "tableId": 10, "fieldId": 500,
                          "before": {"type": "number", "name": "Qty"}, "afterType": "text",
                          "proposalId": "prp_evil"}], TC, P, {}, proposal_id="prp_hr",
                        backup_field={"type": "number", "name": "Qty", "id": 500})
check("field.restore_type accepted and the proposalId is the SERVER's, not the client's",
      good[0]["proposalId"] == "prp_hr" and good[0]["before"]["type"] == "number")
check("T2434: field.restore_type `before` = the backup's field definition",
      good[0]["before"] == {"type": "number", "name": "Qty", "id": 500})
check("T2434: no backup field -> no restore_type inverse (never the client's)",
      pi.check_against([{"kind": "field.restore_type", "tableId": 10, "fieldId": 500,
                         "before": {"type": "boolean"}, "afterType": "text"}], TC, P, {}) == [])
check("field.restore_type on another field refused",
      refused(lambda: pi.check_against([{"kind": "field.restore_type", "tableId": 10, "fieldId": 701,
                                         "before": {}, "afterType": "text"}], TC, P, {})))
check("field.restore_type without `before` refused",
      refused(lambda: pi.check_against([{"kind": "field.restore_type", "tableId": 10, "fieldId": 500,
                                         "afterType": "text"}], TC, P, {})))
check("a delete inverse against a type-change op refused",
      refused(lambda: pi.check_against([{"kind": "field.restore_trashed", "tableId": 10, "fieldId": 500}], TC, P, {})))
FD = {"ops": [op("field.delete", {"tableId": 10, "fieldId": 500})]}
check("field.restore_trashed accepted for its field",
      pi.check_against([{"kind": "field.restore_trashed", "tableId": 10, "fieldId": 500, "name": "Qty",
                         "type": "number"}], FD, P, {})[0]["name"] == "Qty")
check("field.restore_trashed on the wrong table refused",
      refused(lambda: pi.check_against([{"kind": "field.restore_trashed", "tableId": 20, "fieldId": 500}], FD, P, {})))
TD = {"ops": [op("table.delete", {"tableId": 10})]}
check("table.restore_trashed accepted for its table",
      pi.check_against([{"kind": "table.restore_trashed", "tableId": 10, "name": "T"}], TD, P, {})[0]["tableId"] == 10)
check("table.restore_trashed on another table refused",
      refused(lambda: pi.check_against([{"kind": "table.restore_trashed", "tableId": 20}], TD, P, {})))
check("the seed-only delete is NOT the inverse of table.delete (different undo, different kind)",
      refused(lambda: pi.check_against([{"kind": "table.delete_if_seed", "tableId": 10, "seeded": 0}], TD, P, {})))

print("[6c] T2116: field_meta.restore names the field and only the settings the op set")
FMP = {"ops": [op("field_meta.save", {"tableId": 10, "fieldId": 500}, {"location": True, "required": True})]}
good = pi.check_against([{"kind": "field_meta.restore", "tableId": 10, "fieldId": 500,
                          "restore": {"location": None, "required": False}, "junk": 1}], FMP, P, VAL)
check("field_meta.restore accepted, stored with its keys only",
      good == [{"kind": "field_meta.restore", "tableId": 10, "fieldId": 500,
                "restore": {"location": None, "required": False},
                "applied": {"location": True, "required": True}}])
check("field_meta.restore smuggling roleAccess refused (the owner's undo would fire it)",
      refused(lambda: pi.check_against([{"kind": "field_meta.restore", "tableId": 10, "fieldId": 500,
                                         "restore": {"location": None, "roleAccess": ["r1"]}}], FMP, P, {})))
check("field_meta.restore on another field refused",
      refused(lambda: pi.check_against([{"kind": "field_meta.restore", "tableId": 10, "fieldId": 501,
                                         "restore": {"location": None}}], FMP, P, {})))
check("field_meta.restore on another table refused",
      refused(lambda: pi.check_against([{"kind": "field_meta.restore", "tableId": 11, "fieldId": 500,
                                         "restore": {"location": None}}], FMP, P, {})))
check("field_meta.restore without `restore` refused",
      refused(lambda: pi.check_against([{"kind": "field_meta.restore", "tableId": 10, "fieldId": 500}], FMP, P, {})))

check("T2452 field_meta.restore keeps `applied` (what the op wrote) for Undo's changed-since check",
      pi.check_against([{"kind": "field_meta.restore", "tableId": 10, "fieldId": 500,
                         "restore": {"location": None}, "applied": {"location": True}}], FMP, P, VAL)[0].get("applied")
      == {"location": True, "required": True})
check("T2452 field_meta.restore `applied` naming a setting the op never set refused",
      refused(lambda: pi.check_against([{"kind": "field_meta.restore", "tableId": 10, "fieldId": 500,
                                         "restore": {"location": None}, "applied": {"roleAccess": ["r1"]}}], FMP, P, {})))

print("[7] wiring: transition runs the check before any write")
calls = []
ap._stored = lambda t, p: ("applying", FIELD_CREATE, FLOOR_FC)
ap._conn = lambda: (_ for _ in ()).throw(AssertionError("SQL reached"))
pi.proposal_run.made_of = lambda t, p: MADE_F
check("a smuggled inverse dies in transition with ValueError, before the UPDATE",
      refused(lambda: ap.transition("t", "prp_0", "applied", by="x", probe=P,
                                    inverse_ops=[{"kind": "row.delete", "tableId": 20, "rowId": 3}])))

print()
if FAILS:
    print(f"{len(FAILS)} FAILED")
    sys.exit(1)
print("all passed")
