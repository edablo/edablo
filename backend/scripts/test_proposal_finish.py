#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_proposal_finish.py -- T2574: a proposal whose every step ran but
# whose tab closed before the last report is closed by the server, with the Undo the
# client would have sent. Pins: which steps count as confirmed, that anything missing or
# unreadable leaves the row alone, and that the inverses pass the check of every report.
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from backend import ai_proposals as ap  # noqa: E402
from backend import proposal_finish as fin  # noqa: E402
from backend import proposal_freshness as pf  # noqa: E402
from backend import proposal_inverse as pi  # noqa: E402

FAILS = []


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or detail is None else "  -> %r" % (detail,)))
    if not cond:
        FAILS.append(name)


class Fake:
    def __init__(self, fail=False):
        self.fail = fail
        self.flds = {10: {101: {"name": "Color", "model": "textfield", "description": None},
                          5: {"name": "Name", "model": "textfield", "description": "new text"}},
                     20: {201: {"name": "Name", "model": "textfield", "description": None}}}
        self.roles = {10: [], 20: ["role1"]}
        self.meta = {(10, 5): {"unique": True}}
        self.cfg = {"page.save": ({"layout": [], "_rev": 7}, 7)}
        self.made = (20, 2, set())

    def _f(self):
        if self.fail:
            raise pf.ReadError("pool exhausted")

    def table(self, tid):
        self._f()
        return "live" if tid in (10, 20) else "gone"

    def table_names(self):
        return {"parts"}

    def fields(self, tid):
        self._f()
        return self.flds.get(tid, {})

    def link_table(self, fid):
        return None

    def field_meta(self, tid, fid):
        return self.meta.get((tid, fid), {})

    def table_access(self, tid):
        self._f()
        return self.roles[tid]

    def page_exists(self, pid):
        return True

    def page_in_draft_menu(self, pid):
        return False

    def config(self, kind, target):
        return self.cfg.get(kind, (None, None))

    def new_table(self, name, floor):
        self._f()
        return self.made if name == "Parts" and self.made and self.made[0] > floor else None

    def related_field(self, fid):
        return None

    def new_record(self, target, rid, pid, since, by=None, payload=None):
        return {"Name": "n", "Status": 7, "read": rid}

    def field_def(self, fid):
        self._f()
        return {"id": fid, "name": "Name", "description": "new text",
                "select_options": [{"id": 1, "value": "a", "color": "red"}]}


def op(kind, target, payload=None):
    return {"kind": kind, "target": target, "payload": payload if payload is not None else {}}


def inv(ops, floor=None, s=None, writes=()):
    return fin.inverses_if_finished({"ops": ops}, floor or {}, s or Fake(), list(writes))


print("[1] table access: the case of the ticket")
acc = [op("table_access.save", {"tableId": 10}, {"roles": []}), op("table_access.save", {"tableId": 20}, {"roles": ["role1"]})]
got = inv(acc)
check("both in the data: two inverses, in order", [i["tableId"] for i in got or []] == [10, 20], got)
s = Fake()
s.roles[20] = ["role1", "role2"]
check("one step missing: not finished", inv(acc, s=s) is None)
check("a read that fails: not finished", inv(acc, s=Fake(fail=True)) is None)
check("no steps at all: not finished", inv([]) is None)

print("[2] records: by the audit log, never by the value")
T = {"tableId": 10, "rowId": 3, "pageId": "p", "widgetId": "w"}
up = op("row.update", T, {"field_5": "x"})
check("no write of this proposal: not finished", inv([up]) is None)
got = inv([up], writes=[("update", 10, 3)])
check("one write: finished", got and got[0]["kind"] == "row.patch" and got[0]["applied"] == {"field_5": "x"}, got)
check("written and rolled back: not finished", inv([up], writes=[("update", 10, 3)] * 2) is None)
check("two steps on one record, two writes: finished", len(inv([up, up], writes=[("update", 10, 3)] * 2) or []) == 2)
new = op("row.create", {"tableId": 10}, {"field_5": "n"})
new2 = op("row.create", {"tableId": 10}, {"field_5": "m"})
got = inv([new, new2], writes=[("create", 10, 50), ("create", 10, 51)])
check("two creates: each its own record", [i["rowId"] for i in got or []] == [50, 51], got)
check("...with the record as it READS (an option by its id), not the payload", got and got[0]["applied"] == {"Name": "n", "Status": 7, "read": 50}, got)
check("one of two creates: not finished", inv([new, new2], writes=[("create", 10, 50)]) is None)
check("created and rolled back: not finished", inv([new], writes=[("create", 10, 50), ("delete", 10, 50)]) is None)

cp = op("row.duplicate", {"tableId": 10, "rowId": 3})   # T2577
check("a copy: the new record", [i["rowId"] for i in inv([cp], writes=[("create", 10, 50)]) or []] == [50])
tr = op("row.trash", {"tableId": 10, "rowId": 3, "record": "Saw"})
check("deleted: finished, the Undo restores that record",
      inv([tr], writes=[("delete", 10, 3)]) == [{"kind": "row.restore", "tableId": 10, "rowId": 3}])
check("deleted and restored, or another record: not finished", inv([tr], writes=[("delete", 10, 3), ("restore", 10, 3)]) is None
      and inv([tr], writes=[("delete", 10, 4)]) is None)

mvd = op("row.move", {"tableId": 10, "rowId": 4, "pageId": "p", "widgetId": "w", "record": "D", "place": {"at": "before", "id": 2, "record": "B"},
                      "was": {"prev": 3, "next": 5}, "to": {"prev": 1, "next": 2}})   # T2580
s = Fake()
NOW = {}
s.stands = lambda tid, rid: NOW.get((tid, rid))
NOW[(10, 4)] = {"prev": 1, "next": 2}
got = inv([mvd], s=s)
check("a move: it stands where the step put it: finished", got == [{"kind": "row.move_back", "tableId": 10, "rowId": 4, "pageId": "p", "widgetId": "w"}], got)
check("...and the check of every report takes that inverse", got and pi._matches(got[0], mvd, None, {}) is None)
for now in ({"prev": 3, "next": 5}, {"prev": 1, "next": 9}, None):
    NOW[(10, 4)] = now
    check("a move that stands at %s: not finished" % now, inv([mvd], s=s) is None)
from backend import ai_row_move as _mv  # noqa: E402
from backend.pg import PgError as _PgError  # noqa: E402
_real, _mv._ordered = _mv._ordered, lambda c, t: (_ for _ in ()).throw(_PgError("away"))
try:
    fin.Live("sandbox", {"tenant_id": "sandbox"}).stands(10, 4)
    check("T2584: a refused read of the order is 'not confirmed', not an end of the whole round", False)
except fin.pf.ReadError:
    check("T2584: a refused read of the order is 'not confirmed', not an end of the whole round", True)
_mv._ordered = _real
check("nobody to read the order as: not finished", fin.Live("sandbox").stands(10, 4) is None)

cm = op("comment.create", {"tableId": 10, "rowId": 3, "record": "Saw", "notify": []}, {"table_id": 10, "row_id": 3, "body": "hi"})   # T2578
rs = op("comment.resolve", {"tableId": 10, "rowId": 3, "record": "Saw", "commentId": 7}, {"resolved": True})
s = Fake()
s.comments_made = lambda tid, rid, body, floor, by: [31] if (tid, rid, body, floor) == (10, 3, "hi", 30) else []
s.comment_state = lambda cid: {7: True}.get(cid)
check("a comment above the floor: finished", inv([cm], {"comment": 30}, s=s) == [{"kind": "comment.delete", "tableId": 10, "rowId": 3, "commentId": 31}])
check("no such comment, or no floor: not finished", inv([cm], {"comment": 31}, s=s) is None and inv([cm], s=s) is None)
check("resolved: finished; in the other state: not", (inv([rs], s=s) or [{}])[0].get("commentId") == 7
      and inv([dict(rs, payload={"resolved": False})], s=s) is None)

print("[3] structure: made by THIS apply (above the id floor)")
f = op("field.create", {"tableId": 10}, {"name": "Color", "type": "text"})
check("field above the floor", (inv([f], {"field": 100}) or [{}])[0].get("fieldId") == 101)
check("the same field from before the lock: not finished", inv([f], {"field": 101}) is None)
check("no floor: not finished", inv([f]) is None)
t = op("table.create", {}, {"name": "Parts"})
got = inv([t], {"table": 19})
check("table above the floor, with its seed rows", got and got[0]["tableId"] == 20 and got[0]["seeded"] == 2, got)
check("the same table from before: not finished", inv([t], {"table": 20}) is None)
s = Fake()
s.made = (20, 2, {999})
check("somebody added a field to the new table: a person decides", inv([t], {"table": 19}, s) is None)
u = op("field.update", {"tableId": 10, "fieldId": "field_5"}, {"description": "new text"})
check("field.update in the data", (inv([u]) or [{}])[0].get("kind") == "field.patch")
check("field.update not in the data", inv([op("field.update", {"tableId": 10, "fieldId": 5}, {"description": "other"})]) is None)
check("select options are compared without their new ids",
      inv([op("field.update", {"tableId": 10, "fieldId": 5}, {"select_options": [{"value": "a", "color": "red"}]})]) is not None)
check("one option missing: not finished",
      inv([op("field.update", {"tableId": 10, "fieldId": 5}, {"select_options": [{"value": "a"}, {"value": "b"}]})]) is None)
check("deleted field: finished", (inv([op("field.delete", {"tableId": 10, "fieldId": 77})]) or [{}])[0].get("kind") == "field.restore_trashed")
check("field still there: not finished", inv([op("field.delete", {"tableId": 10, "fieldId": 5})]) is None)

print("[4] never closed by the server")
for kind in ("field.type_change", "template.save", "automation.save"):
    check(kind, inv([op(kind, {"tableId": 10, "fieldId": 5}, {"type": "text"})]) is None)
check("a package step that still names a $ref", inv([op("field.create", {"tableId": "$t"}, {"name": "x", "type": "text"})]) is None)

print("[5] a page saved twice by one proposal")
first, last = op("page.save", {"pageId": "p1"}, {"layout": [1]}), op("page.save", {"pageId": "p1"}, {"layout": []})
got = inv([first, last])
check("the last save is what the data shows; both get an Undo", len(got or []) == 2 and got[1]["rev"] == 7, got)
check("the last save is not there: not finished", inv([last, first]) is None)

print("[6] the inverses pass the check of a normal report")


class Probe:
    tenant_id = None

    def row_exists(self, tid, rid):
        return True

    def field_table(self, fid):
        return 10

    def table_in_tenant(self, tid):
        return True

    def row_count(self, tid):
        return 2

    def field_ids(self, tid):
        return [201]

    def link_related(self, fid):
        return None


ops = [f, new, up] + acc[:1]
floor = {"field": 100, "rows": {"10": 49}}
got = inv(ops, floor, writes=[("create", 10, 50), ("update", 10, 3)])
ap.validate_inverse_ops(got)
made = [{"kind": "field", "id": got[0]["fieldId"], "tableId": 10, "name": got[0]["name"], "type": got[0]["type"]}]
stored = pi.check_against(got, {"ops": ops}, Probe(), floor, made=made)
check("structure and new records are accepted", [i["kind"] for i in stored][:2] == ["field.delete_if_empty", "row.delete"], stored)

print("[7] settle: closes through the compare-and-set, and never raises")
moved = []
real = (fin._applying, fin.Live, ap.transition)


class Live(Fake):
    def __init__(self, tenant, current=None):
        super().__init__()

    def row_writes(self, pid, since):
        return []


def transition(tenant, pid, to, **kw):
    if pid == "prp_gone":
        raise ap.TransitionError("already reported")
    moved.append((pid, to, kw["by"], len(kw["inverse_ops"])))
    return {"id": pid, "status": to}


fin.Live, ap.transition = Live, transition
fin._applying = lambda tenant, pid=None: [("prp_gone", "a@x", None, {"ops": acc}, None),
                                          ("prp_half", "a@x", None, {"ops": [up]}, "{}"),
                                          ("prp_done", "a@x", None, {"ops": acc}, "{}")]
rows = fin.settle("t")
check("only the finished one is closed, as the person who applied it",
      moved == [("prp_done", "applied", "a@x", 2)] and [r["id"] for r in rows] == ["prp_done"], moved)


def broken(tenant, pid=None):
    raise RuntimeError("database away")


fin._applying = broken
check("a database that is away: nothing closed, no error", fin.settle("t") == [])
fin._applying, fin.Live, ap.transition = real

print("[8] a created record as Undo compares it")
from fastapi import HTTPException  # noqa: E402
from backend import audit, router_ai_builder as rb, router_baserow  # noqa: E402

READ = {"id": 50, "order": "1.0", "created_on": "x", "_edablo": 1, "Name": "n", "Status": {"id": 7, "value": "Open", "color": "red"},
        "Links": [{"id": 4, "value": "Order 4"}], "People": [{"id": 1, "name": "Ann"}], "Price": "12.50", "Done": False,
        "Empty": None, "None": [], "Docs": [{"name": "a_1.pdf", "visible_name": "plan.pdf", "size": 3, "sig": "s"}]}
asked = []


class Db(real[1]):
    touched = False

    def _q(self, sql, args):
        asked.append((sql, args))
        if "database_field" in sql:
            return [(5, "Name", "textfield", ""), (6, "Secret", "textfield", "")]
        return [(1,)] if self.touched else []


def record(table_id, row_id, pageId=None, widgetId=None, exact=0, current=None):
    if row_id == 404:
        raise HTTPException(404, "Row not found")
    if row_id == 503:
        raise HTTPException(503, "pool")
    asked.append((table_id, row_id, pageId, widgetId, current))
    return dict(READ)


router_baserow.get_table_record = record
me = {"tenant_id": "t", "session": {"login": "viewer@x"}}
got = Db("t", me).new_record(T, 50, "prp_1", "2026-12-24", "viewer@x", {"Name": "n"})
check("values in the shape Undo compares: option id, [{id}], files by name; no bookkeeping fields",
      got == {"Name": "n", "Status": 7, "Links": [{"id": 4}], "People": [{"id": 1}], "Price": "12.50", "Done": False,
              "Empty": None, "None": [], "Docs": [{"name": "a_1.pdf", "visible_name": "plan.pdf"}]}, got)
check("read through the step's own widget, as the person asking", asked[-1] == ("10", 50, "p", "w", me), asked[-1])
check("the audit question is about this record, writes of others only",
      asked[0][1] == (10, 50, "2026-12-24", "t", "prp_1") and "IS DISTINCT FROM" in asked[0][0], asked[0])
seen = Db("t", me).new_record(T, 50, "prp_1", None, "worker@x", {"field_5": "n", "Status": "Open"})
check("closed by somebody else's visit: only the fields the proposal wrote, no name of another field",
      seen == {"Name": "n", "Status": 7}, seen)
Db.touched = True
check("somebody edited it meanwhile: the Undo keeps it", Db("t", me).new_record(T, 50, "prp_1", None) == fin.EDITED)
Db.touched = False
check("cannot be read as this person: the Undo keeps it", Db("t", me).new_record(T, 404, "prp_1", None) == fin.EDITED
      and Db("t").new_record(T, 50, "prp_1", None) == fin.EDITED)
try:
    Db("t", me).new_record(T, 503, "prp_1", None)
    check("a read that fails: not finished", False)
except pf.ReadError:
    check("a read that fails: not finished", True)

print("[9] the audit line of a proposal closed by the server")
lines, pushed = [], []
audit.log_change = lambda action, t, r, detail, current=None, source="panel": lines.append((action, audit._actor(current), detail, source))
rb.sse_manager.push_tenant_event = lambda *a: pushed.append(a)
rb.proposal_finish.settle = lambda tenant, pid=None, current=None: [
    {"id": "prp_1", "status": "applied", "status_by": "worker@x", "source": "assistant"}]
rb._finish({"tenant_id": "t", "session": {"login": "viewer@x", "pat": "tok"}})
check("names the person who applied it, not the one who opened the list", lines and lines[0][1] == "worker@x", lines)
check("...and says the server closed it", lines and lines[0][2].get("by", "").startswith("system:")
      and lines[0][2]["token"] is None and lines[0][3] == "panel", lines)
rb._audit(me, "prp_2", "applied", {"status": "applied"})
check("CONTROL a normal report has no such note", lines[1][1] == "viewer@x" and "by" not in lines[1][2], lines[1:])

if FAILS:
    print("\n%d FAILED" % len(FAILS))
    sys.exit(1)
print("\nALL PASS")
