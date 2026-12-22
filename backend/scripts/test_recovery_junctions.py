#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_recovery_junctions.py -- T1748.

A ROW IS NOT ONLY ITS COLUMNS. Its links live in database_relation_<rid> and
its multi-select choices in database_multipleselect_<fid>, so the column-wise
upsert that "restores a row" put back a row with both emptied -- while
help/admin/recovery.md promised a cherry-pick with no caveats. The audit found
the promise false; this pins the repair.

THE PROPERTY THAT MATTERS MOST IS THE REFUSAL, not the restore. Restoring a
junction means clearing the live side for those rows first (a restore replaces,
it does not merge -- same semantics the column upsert already has). So a point
that does NOT carry the junction must issue NO WRITES AT ALL: deleting the live
links and then having nothing to insert would turn "this backup is missing
something" into "your links are gone now". That case is real, not theoretical --
panel snapshots made before this ticket froze relations but never multi-select
junctions (measured on production: 0 multi-select junctions in a snapshot
schema against 82 in live).

No database. The cursor is a fake that records what was executed, which is the
point: the assertions are about WHICH statements run and in WHAT ORDER, and a
live database would make that harder to see, not easier.

Run: python3 backend/scripts/test_recovery_junctions.py
"""
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

_STRICT = os.environ.get("EDABLO_STRICT_IMPORTS") == "1"

try:
    from psycopg2 import sql
    from backend import sql_ident as _sid
    from backend import recovery_junctions as rr
except Exception as e:                                  # noqa: BLE001
    print(f"{'FAIL' if _STRICT else 'SKIP'} test_recovery_junctions: "
          f"backend import unavailable ({e})")
    sys.exit(1 if _STRICT else 0)

FAILS = []


def check(name, cond, detail=""):
    if cond:
        print(f"  ok   {name}")
    else:
        print(f"  FAIL {name} {detail}")
        FAILS.append(name)


def render(q):
    """Flatten a psycopg2 Composed into text. as_string() insists on a real
    connection, and the whole value of this harness is not needing one."""
    if isinstance(q, str):
        return q
    parts = getattr(q, "seq", None)
    if parts is None:
        parts = [q]
    out = []
    for p in parts:
        if isinstance(p, sql.SQL):
            out.append(p.string)
        elif isinstance(p, sql.Identifier):
            out.append('"' + '"."'.join(p.strings) + '"')
        else:
            out.append(render(p))
    return "".join(out)


class FakeCur:
    """Records every statement. `present` is the set of (schema, table) pairs
    information_schema should claim exist; `counts` feeds the skipped-pair
    count query."""

    def __init__(self, present=(), skipped=0, fields=None):
        self.present = set(present)
        self.skipped = skipped
        self.fields = fields or []
        self.log = []
        self._next = None
        self.rowcount = 0

    def execute(self, q, params=None):
        text = render(q)
        self.log.append((text, params))
        if "information_schema.tables" in text:
            self._next = (1,) if (params[0], params[1]) in self.present else None
        elif text.startswith("SELECT count(*)"):
            self._next = (self.skipped,)
        elif "database_linkrowfield" in text or "multipleselectfield" in text:
            self._rows = list(self.fields)
        elif text.startswith("INSERT"):
            self.rowcount = 2
        elif text.startswith("DELETE"):
            self.rowcount = 0

    def fetchone(self):
        return self._next

    def fetchall(self):
        return getattr(self, "_rows", [])

    def kinds(self):
        out = []
        for text, _ in self.log:
            for k in ("SELECT count(*)", "DELETE", "INSERT"):
                if text.startswith(k):
                    out.append(k)
        return out


print("identifiers: one spelling, built from an id (never rebuilt at a call site)")
check("mselect junction name", _sid.mselect(1104) == "database_multipleselect_1104")
check("mselect columns match the live shape",
      _sid.mselect_cols(1104, 115) == ("table115model_id", "multipleselectfield1104selectoption_id"))
check("cross-table link columns", _sid.link_relation_cols(1241, 1240) == ("table1241model_id", "table1240model_id"))
check("a SELF link cannot name both sides after the table, and does not try",
      _sid.link_relation_cols(938, 938, 1, 2) == ("from_table938model_id", "to_table938model_id"))

print()
print("a point that does not carry the junction: REPORT, and TOUCH NOTHING")
cur = FakeCur(present=[("public", "database_relation_7")])     # live has it, the point does not
moved, skipped, reason = rr._restore_one_junction(
    cur, "snap_x", "database_relation_7", "a_id", "b_id", "database_table_9", [1, 2])
check("nothing moved", moved == 0 and skipped == 0)
check("and it says why, in words the caller can show", reason == "not in this recovery point")
check("NO DELETE was issued -- this is the whole point",
      "DELETE" not in cur.kinds(), cur.kinds())
check("and no INSERT either", "INSERT" not in cur.kinds(), cur.kinds())

print()
print("a field deleted from live since the point: same refusal, other side")
cur = FakeCur(present=[("snap_x", "database_relation_7")])     # the point has it, live does not
moved, skipped, reason = rr._restore_one_junction(
    cur, "snap_x", "database_relation_7", "a_id", "b_id", "database_table_9", [1, 2])
check("reported, nothing written",
      moved == 0 and reason == "the field no longer exists in live" and cur.kinds() == [])

print()
print("the happy path: count what cannot come back, clear, refill -- in that order")
cur = FakeCur(present=[("snap_x", "database_relation_7"), ("public", "database_relation_7")],
              skipped=3)
moved, skipped, reason = rr._restore_one_junction(
    cur, "snap_x", "database_relation_7", "a_id", "b_id", "database_table_9", [1, 2])
check("order is count -> delete -> insert",
      cur.kinds() == ["SELECT count(*)", "DELETE", "INSERT"], cur.kinds())
check("the skipped pairs are counted BEFORE the delete, or they could not be counted at all",
      cur.kinds()[0] == "SELECT count(*)" and skipped == 3)
check("moved comes from rowcount, not from a guess", moved == 2)
sel, dele, ins = (t for t, _ in cur.log if not t.startswith("SELECT 1"))
check("the count asks for pairs whose far end is GONE",
      "NOT IN (SELECT id FROM public." in sel, sel)
check("the delete is scoped to the restored rows only, never the whole junction",
      'DELETE FROM public."database_relation_7" WHERE "a_id" = ANY(%s)' == dele, dele)
check("the insert guards the far end IS present",
      "IN (SELECT id FROM public." in ins and "NOT IN" not in ins, ins)
check("the insert carries the PAIR and not the junction's own id",
      '("a_id", "b_id")' in ins and '"id"' not in ins.split("SELECT")[0], ins)
# T1771 widened these statements: the count and the insert now also carry the
# option map, as two int arrays for `unnest`. The property being pinned is
# unchanged and is the one that matters -- every id reaches the database as a
# PARAMETER, never interpolated into the text -- so the check follows the shape
# instead of being deleted.
check("every write is parameterised: the row ids, and the option map as arrays",
      all(p == ([1, 2],) or p == ([], [], [1, 2])
          for _, p in cur.log if p is not None and "information_schema" not in _),
      [p for _, p in cur.log if p is not None])
check("with no option map the arrays are EMPTY, so COALESCE falls through to the stored id",
      all(p[0] == [] and p[1] == [] for _, p in cur.log
          if p is not None and len(p) == 3), )

print()
print("the report names the FIELD, because that is what the person recognises")


class FieldCur(FakeCur):
    def execute(self, q, params=None):
        text = render(q)
        if "database_linkrowfield" in text:
            self.log.append((text, params))
            self._rows = [(51, "Projekt", 7, 9, None)]
            return
        if "multipleselectfield" in text and "information_schema" not in text:
            self.log.append((text, params))
            self._rows = [(52, "Tagi")]
            return
        super().execute(q, params)


cur = FieldCur(present=[("public", "database_relation_7"), ("snap_x", "database_relation_7")],
               skipped=4)
rep = rr._restore_junctions(cur, "snap_x", 9, [1, 2])
check("a skipped link is reported against its field name",
      any(n.startswith("Projekt: 4 link(s) point at rows that are gone") for n in rep["notes"]),
      rep["notes"])
check("a multi-select the point does not carry is reported too, separately",
      any(n == "Tagi: not in this recovery point" for n in rep["notes"]), rep["notes"])
check("and the counts add up across both", rep["skipped"] == 4 and rep["moved"] == 2, rep)

print()
if FAILS:
    print(f"FAIL test_recovery_junctions: {len(FAILS)} check(s) failed: {', '.join(FAILS)}")
    sys.exit(1)
print("PASS test_recovery_junctions")
