#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_recovery_mselect_remap.py -- T1771.

A MULTIPLE-SELECT FIELD THAT A STRUCTURAL RESTORE HAD TO REBUILD CAME BACK EMPTY.
T1748 made the snapshot freeze multi-select junctions and made the restore carry
them, and that is enough for every field that still EXISTS. It is not enough for
a field the restore had to re-create, and there were two reasons, one behind the
other:

  1. THE NAME. A re-created field gets a NEW id, and the id is in the junction's
     table name AND in its option column. The values sit in the point under the
     OLD name, where nothing was looking -- so the restore reported "not in this
     recovery point", which is true of the name and false of the data. Nothing
     else covers it: `_fill_created` copies a COLUMN, and a multiple-select has
     none.
  2. THE OPTION IDS. database_selectoption has no `trashed` column, so a deleted
     option cannot be handed its id back -- Baserow allocates a new one. The
     point's pairs carry the old ids, and the far-side guard drops them:
     correctly (the FK would refuse) and uselessly.

No database. The cursor is a fake that records what was executed, because the
assertions are about WHICH statement is sent and with WHAT parameters -- the ids
must arrive as parameters, never interpolated -- and a live database would make
that harder to see, not easier.

Run: python3 backend/scripts/test_recovery_mselect_remap.py
"""
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

_STRICT = os.environ.get("EDABLO_STRICT_IMPORTS") == "1"
try:
    from psycopg2 import sql
    from backend import recovery_junctions as rr
    from backend import schema_restore as sr
except Exception as e:                                  # noqa: BLE001
    print(f"{'FAIL' if _STRICT else 'SKIP'} test_recovery_mselect_remap: "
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
    """Flatten a psycopg2 Composed into text. Same helper as
    test_recovery_junctions.py: as_string() insists on a real connection, and
    the whole value of this harness is not needing one."""
    if isinstance(q, str):
        return q
    parts = getattr(q, "seq", None)
    if parts is None:
        parts = [q]
    out = []
    for part in parts:
        if isinstance(part, sql.SQL):
            out.append(part.string)
        elif isinstance(part, sql.Identifier):
            out.append('"' + '"."'.join(part.strings) + '"')
        else:
            out.append(render(part))
    return "".join(out)


class FakeCur:
    """Answers the two existence probes from `present`, counts `skipped`, and
    records every statement with its parameters."""

    def __init__(self, present, skipped=0):
        self.present = set(present)
        self.skipped = skipped
        self.log = []
        self._last = None
        self.rowcount = 2

    def execute(self, q, params=None):
        text = render(q)
        self.log.append((text, params))
        if "information_schema" in text:
            schema, table = params[0], params[1]
            self._last = [(1,)] if (schema, table) in self.present else []
        elif text.startswith("SELECT count(*)"):
            self._last = [(self.skipped,)]
        else:
            self._last = []

    def fetchone(self):
        return self._last[0] if self._last else None

    def fetchall(self):
        return self._last


def statements(cur):
    return [(t, p) for t, p in cur.log if "information_schema" not in t]


print("1. the point is read under the OLD name when the field was re-created")
cur = FakeCur(present=[("snap_x", "database_multipleselect_11"),      # the POINT: old id
                       ("public", "database_multipleselect_77")])     # live: new id
moved, skipped, reason = rr._restore_one_junction(
    cur, "snap_x", "database_multipleselect_77",
    "table9model_id", "multipleselectfield77selectoption_id", "database_selectoption",
    [1, 2], option_map={5790: 5794},
    snap_junction="database_multipleselect_11",
    snap_tgt="multipleselectfield11selectoption_id")
sts = statements(cur)
check("it did not report the field as missing from the point", reason == "", reason)
check("the count and the insert READ the old junction",
      all('"snap_x"."database_multipleselect_11"' in t for t, _ in sts if not t.startswith("DELETE")),
      [t[:90] for t, _ in sts])
check("...and WRITE the live one",
      any('INSERT INTO public."database_multipleselect_77"' in t for t, _ in sts),
      [t[:90] for t, _ in sts])
check("the DELETE clears the LIVE junction, never the point",
      any(t.startswith('DELETE FROM public."database_multipleselect_77"') for t, _ in sts)
      and not any(t.startswith("DELETE") and "snap_x" in t for t, _ in sts),
      [t[:90] for t, _ in sts])
check("the option column read is the OLD one, the column written is the live one",
      any('"multipleselectfield11selectoption_id"' in t and
          '("table9model_id", "multipleselectfield77selectoption_id")' in t
          for t, _ in sts), [t[:160] for t, _ in sts])

print()
print("2. the option ids are remapped, and as PARAMETERS")
ins = [(t, p) for t, p in sts if t.startswith("INSERT")][0]
check("the insert coalesces the mapped id over the stored one",
      "COALESCE(m.new_id" in ins[0], ins[0][:200])
check("the map travels as two int arrays for unnest, not in the text",
      ins[1] == ([5790], [5794], [1, 2]), ins[1])
check("5790 and 5794 appear NOWHERE in the statement text",
      "5790" not in ins[0] and "5794" not in ins[0], ins[0][:200])
cnt = [(t, p) for t, p in sts if t.startswith("SELECT count(*)")][0]
check("the SKIP count applies the same map, or it would count survivors as losses",
      "COALESCE(m.new_id" in cnt[0] and cnt[1] == ([5790], [5794], [1, 2]), cnt)
check("the insert de-duplicates, since two point ids may map to one live id",
      "SELECT DISTINCT" in ins[0], ins[0][:120])

print()
print("3. CONTROL: with no map and no rename, the statements are the old ones")
cur = FakeCur(present=[("snap_x", "database_relation_7"), ("public", "database_relation_7")])
rr._restore_one_junction(cur, "snap_x", "database_relation_7", "a_id", "b_id",
                         "database_table_9", [1, 2])
sts = statements(cur)
ins = [(t, p) for t, p in sts if t.startswith("INSERT")][0]
check("it reads and writes the SAME junction", ins[0].count('"database_relation_7"') == 2, ins[0])
check("the arrays are empty, so COALESCE falls through to the stored id",
      ins[1] == ([], [], [1, 2]), ins[1])

print()
print("4. what schema_restore hands down, per table")
actions = [
    {"op": "created", "field_id": 77, "old_field_id": 11, "table_id": 9,
     "point_type": "multiple_select", "option_map": {"5790": "5794"}},
    {"op": "created", "field_id": 78, "old_field_id": 12, "table_id": 9,
     "point_type": "single_select", "option_map": {"1": "2"}},
    {"op": "patched", "field_id": 55, "table_id": 9, "option_map": {"600": "601"}},
    {"op": "created", "field_id": 90, "old_field_id": 13, "table_id": 4,
     "point_type": "multiple_select", "option_map": {}},
    {"op": "trashed", "field_id": 99, "table_id": 9},
]
fix = sr._mselect_fixups(actions, 9)
check("a re-created multi-select brings its OLD id and its map", fix.get(77) == (11, {5790: 5794}), fix)
check("a patched field brings the map and no rename", fix.get(55) == (None, {600: 601}), fix)
check("a re-created SINGLE-select is NOT here -- its value is a column, and "
      "_remap_options owns it", 78 not in fix, fix)
check("a trashed field contributes nothing", 99 not in fix, fix)
check("another table's field is not in this table's map", 90 not in fix, fix)
check("string ids from the stored JSON come back as ints",
      all(isinstance(k, int) for k in fix[77][1]) and isinstance(fix[77][0], int), fix)
# Asked for the OTHER table, the same action list answers about THAT table --
# and field 90 is there with an EMPTY option map, which is the point: a
# re-created field needs the rename even when none of its options moved. The
# first version of this check expected {} and was simply wrong about the feature.
check("CONTROL: asked for the other table, it answers about that one",
      sr._mselect_fixups(actions, 4) == {90: (13, {})}, sr._mselect_fixups(actions, 4))

print()
print("5. the map reaches the junction layer through the normal call")


class FieldCur(FakeCur):
    """Also answers the two field-listing queries _restore_junctions makes."""
    def execute(self, q, params=None):
        text = render(q)
        if "database_linkrowfield" in text:
            self.log.append((text, params)); self._last = []; return
        if "multipleselectfield" in text and "django_content_type" in text:
            self.log.append((text, params)); self._last = [(77, "Tagi")]; return
        super().execute(q, params)


cur = FieldCur(present=[("snap_x", "database_multipleselect_11"),
                        ("public", "database_multipleselect_77")])
rep = rr._restore_junctions(cur, "snap_x", 9, [1, 2],
                            mselect_fixups={77: (11, {5790: 5794})})
sts = [t for t, _ in cur.log if t.startswith("INSERT")]
check("_restore_junctions passed the rename down", sts and '"database_multipleselect_11"' in sts[0],
      sts[:1])
check("...and the field is no longer reported as missing from the point",
      not any("not in this recovery point" in n for n in rep["notes"]), rep["notes"])

print()
print("6. a REBUILT field has no row changes to ride on")
# The junction restore inside _replace_from_schema is gated on rows having been
# inserted or changed, which is right for a link and wrong for a re-created
# multiple-select: its junction IS the value, and no row changed. Measured on the
# sandbox with the rest of this ticket in place -- recreated_fields 1, rows
# unchanged, tags still empty. This pins the second pass that fixes it.
from backend import recovery_restore as rrs   # noqa: E402


# T2634: only the point's rows that live still has; a purged one has no row to point at
ROWS_BOTH_HAVE = 'SELECT s.id FROM "snap_x"."database_table_9" s JOIN public."database_table_9" l ON l.id = s.id'


class ReplaceCur(FakeCur):
    """Answers _replace_from_schema's queries by shape: nothing inserted, nothing
    changed, nothing deleted -- and two rows in the source table."""
    def __init__(self):
        super().__init__(present=[("snap_x", "database_multipleselect_11"),
                                  ("public", "database_multipleselect_77")])
        self.junction_calls = []

    def execute(self, q, params=None):
        text = render(q)
        self.log.append((text, params))
        if "information_schema.columns" in text:
            self._last = [("id",), ("field_1",)]
        elif "information_schema" in text:
            schema, table = params[0], params[1]
            self._last = [(1,)] if (schema, table) in self.present else []
        elif "database_linkrowfield" in text:
            self._last = []
        elif "multipleselectfield" in text and "django_content_type" in text:
            self._last = [(77, "Tagi")]
        elif text.startswith(ROWS_BOTH_HAVE) and "WHERE" not in text:
            self._last = [(1,), (2,)]            # the point has two rows, live has them too
        elif text.startswith("SELECT s.id") or text.startswith("SELECT l.id"):
            self._last = []                      # nothing inserted/changed/deleted
        elif text.startswith("SELECT count(*)"):
            self._last = [(0,)]
        else:
            self._last = []


cur = ReplaceCur()
rep = {"moved": 0, "skipped": 0, "notes": []}
ins, chg, dele = rrs._replace_from_schema(
    cur, "snap_x", "database_table_9", table_id=9, junctions=rep,
    mselect_fixups={77: (11, {5790: 5794})})
check("the replace itself reports no row changes -- that is the whole trap",
      (ins, chg, dele) == (0, 0, 0), (ins, chg, dele))
inserts = [t for t, _ in cur.log if t.startswith("INSERT INTO public.\"database_multipleselect")]
check("the junction is restored ANYWAY, for the rows the first pass never saw",
      len(inserts) == 1, [t[:80] for t, _ in cur.log if t.startswith("INSERT")])
rows_param = [p for t, p in cur.log
              if t.startswith("INSERT INTO public.\"database_multipleselect")][0]
check("...over the rows of the POINT, not over an empty upsert list",
      rows_param == ([5790], [5794], [1, 2]), rows_param)
check("...reading the OLD junction, since the field was re-created",
      '"snap_x"."database_multipleselect_11"' in inserts[0], inserts[0][:120])

# CONTROL: no fixups -> no second pass. Otherwise every whole-table replace would
# quietly re-lay every link of every unchanged row.
cur2 = ReplaceCur()
rrs._replace_from_schema(cur2, "snap_x", "database_table_9", table_id=9,
                         junctions={"moved": 0, "skipped": 0, "notes": []})
check("CONTROL: with no rebuilt field there is NO second pass at all",
      not any(t.startswith("INSERT INTO public.\"database_multipleselect") for t, _ in cur2.log),
      [t[:70] for t, _ in cur2.log if t.startswith("INSERT")])
check("CONTROL: and it does not even ask the point for its row ids",
      not any(t.startswith(ROWS_BOTH_HAVE) and "WHERE" not in t for t, _ in cur2.log),
      [t[:70] for t, _ in cur2.log])

print()
print("7. the second pass touches ONLY the rebuilt field")
cur3 = FieldCur(present=[("snap_x", "database_multipleselect_11"),
                         ("public", "database_multipleselect_77"),
                         ("snap_x", "database_relation_7"),
                         ("public", "database_relation_7")])
rr._restore_junctions(cur3, "snap_x", 9, [1, 2],
                      mselect_fixups={77: (11, {})}, only_fields=[77])
touched = [t for t, _ in cur3.log if t.startswith(("INSERT", "DELETE"))]
check("a link junction is left alone when only_fields names the multi-select",
      not any("database_relation_7" in t for t in touched), touched)

print()
if FAILS:
    print(f"FAIL test_recovery_mselect_remap: {len(FAILS)} check(s) failed: {', '.join(FAILS)}")
    sys.exit(1)
print("PASS test_recovery_mselect_remap")
