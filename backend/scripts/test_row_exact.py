#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_row_exact.py -- T2579: what a change keeps as "before" can be written
# back, for EVERY type of field a person writes. PLAIN is the answer of the real route
# (GET /api/baserow/tables/{t}/data/{id}, beta 2026-12-24, one field of each type), not a
# made-up shape; HELD is what import_match.snapshot reads of the same record.
import copy
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402

from backend import ai_data_tools as dt  # noqa: E402
from backend import ai_data_write as dw  # noqa: E402
from backend import ai_row_many as rm  # noqa: E402
from backend import (import_match, link_targets, permissions, router_baserow, row_exact, validate)  # noqa: E402

FAILS = []


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or detail is None else "  -> %r" % (detail,)))
    if not cond:
        FAILS.append(name)


TYPES = [("Name", "SingleLineText"), ("Notes", "LongText"), ("Active", "Checkbox"), ("Status", "SingleSelect"), ("Tags", "MultiSelect"),
         ("Link", "LinkToAnotherRecord"), ("People", "MultipleCollaborators"), ("Price", "Decimal"), ("Day", "Date"), ("When", "DateTime"),
         ("Time", "Duration"), ("Rating", "Rating"), ("Url", "URL"), ("Mail", "Email"), ("Phone", "PhoneNumber"), ("Secret", "Password")]
FIELDS = [{"id": "field_%d" % (i + 1), "title": t, "uidt": u, "primary": i == 0} for i, (t, u) in enumerate(TYPES)]
OPTIONS = {4: {10576: "Open", 10577: "Done", 10578: "Hold"}, 5: {10579: "A", 10580: "B", 10581: "C"}}
for _f in FIELDS:   # as the fields route lists them
    _f["options"] = [{"id": o, "title": n} for o, n in OPTIONS.get(int(_f["id"][6:]), {}).items()]
PLAIN = {"Id": 6, "id": 6, "_lmb": {"id": 16, "name": "x"}, "Name": "shape", "Notes": None, "Active": True, "Status": "Open", "Price": 12.5,
         "Day": "2026-12-24", "When": "2026-12-24T10:30:00+00:00", "Time": 5400, "Rating": 3, "Url": "https://example.com/a",
         "Mail": "a@example.com", "Phone": "+48 123", "Secret": None, "Link": [{"id": 1, "value": "Unnamed row"}, {"id": 2, "value": "Unnamed row"}],
         "People": [{"id": 33, "name": "Ann", "email": "ann@example.com"}],
         "Tags": [{"value": "A", "color": "blue"}, {"value": "C", "color": "red"}]}
HELD = {"Status": 10576, "Tags": [10581, 10579], "People": [33], "Price": "12.50"}
NOW, DB, BROKEN = {}, {}, []


def reset():
    for store, src in ((NOW, PLAIN), (DB, HELD)):
        store.clear()
        store.update(copy.deepcopy(src))
    BROKEN.clear()


def snapshot(tid, ids, titles, current):
    if BROKEN:
        raise BROKEN[0]
    return {i: {t: copy.deepcopy(DB[t]) for t in titles} for i in ids}


import_match.snapshot = snapshot
row_exact._names = lambda fids: {f: OPTIONS[f] for f in fids}
router_baserow.get_table_data = lambda **k: {"list": [copy.deepcopy(NOW)]}
router_baserow.get_table_record = lambda **k: copy.deepcopy(NOW)
dt._table, dt._fields = lambda c, t: (10, "Parts"), lambda c, t: FIELDS
dt._json = lambda r: r
dt.record_link = lambda c, t, r: "/r"
permissions.edit_blocked_cols_for_request = lambda c, t: set()
validate.validate_write = lambda *a, **k: {}
link_targets.LinkCheck.errors = lambda *a, **k: {}   # T2673: its own test is test_link_check.py
rm._place = lambda *a: ("p", "w1")
rm._unique_reason = lambda *a: None
ME = {"tenant_id": "t", "role": "role1", "session": {"login": "w@x"}}

# field -> (new value, what `before` must be, a third value: plain cell, database value)
CASES = {
    "Name": ("n2", "shape", "other", None), "Notes": ("text", None, "other", None), "Active": (False, True, None, None),
    "Status": ("Done", 10576, "Hold", 10578), "Tags": (["B"], [10579, 10581], [{"value": "A", "color": "blue"}, {"value": "B", "color": "green"}], [10579, 10580]),
    "Link": ([3], [1, 2], [{"id": 1, "value": "x"}, {"id": 9, "value": "y"}], None), "People": ([{"id": 7}], [{"id": 33}], [{"id": 8, "name": "Bo", "email": ""}], [8]),
    "Price": (3, "12.50", 99.0, "99.00"), "Day": ("2027-01-01", "2026-12-24", "2025-05-05", None),
    "When": ("2027-01-01T08:00:00Z", "2026-12-24T10:30:00+00:00", "2025-05-05T08:00:00+00:00", None), "Time": ("2:00", 5400, 60, None),
    "Rating": (5, 3, 1, None), "Url": ("https://example.com/b", "https://example.com/a", "https://x.y", None),
    "Mail": ("b@example.com", "a@example.com", "c@example.com", None), "Phone": ("1", "+48 123", "2", None)}
# what the record reads after Apply: (plain cell, database value)
AFTER = {"Status": ("Done", 10577), "Tags": ([{"value": "B", "color": "green"}], [10580]), "Link": ([{"id": 3, "value": "z"}], None),
         "People": ([{"id": 7, "name": "Cy", "email": ""}], [7]), "Price": (3.0, "3.00"), "When": ("2027-01-01T08:00:00+00:00", None), "Time": (7200, None)}


def put(k, plain, db):
    NOW[k] = plain
    if db is not None:
        DB[k] = db


def propose(k, v, action="update_many"):
    c = {"action": action, "table": "Parts", "values": {k: v}}
    c.update({"ids": [6]} if action == "update_many" else {"id": 6})
    try:
        ops, lines = dw.build(ME, {"changes": [c]})
        return ops[0], lines[0]
    except dt.ToolError as e:
        return None, str(e)


print("[1] every type: before, a change noticed, Undo")
check("every type a person writes is here, but files (their own actions) and passwords", set(CASES) == {t for t, u in TYPES} - {"Secret"})
for k, (new, before, third, third_db) in CASES.items():
    reset()
    op, line = propose(k, new)
    got = op and op["target"]["rows"][0]["before"][k]
    check("%s: the earlier value, as a write takes it" % k, op and got == before and type(got) is type(before), line if op is None else got)
    if not op:
        continue
    one, _l = propose(k, new, "update")
    check("%s: the same for one record" % k, one and one["target"]["before"][k] == before, one)
    check("%s: untouched = not stale" % k, rm.stale(ME, op) == [], rm.stale(ME, op))
    if third is not None:
        put(k, third, third_db)
        check("%s: somebody changed it = Apply is refused" % k, rm.stale(ME, op) != [])
        p = rm.plan(ME, op)
        check("%s: and Undo leaves it, by name" % k, not p["back"] and len(p["left"]) == 1, p)
    reset()
    put(k, *AFTER.get(k, (new, None)))
    p = rm.plan(ME, op)
    check("%s: Undo writes the earlier value back" % k, p["held"] == 1 and p["back"] == [{k: before, "id": 6}], p)
    reset()
    check("%s: and then knows it is back" % k, rm.plan(ME, op)["already"] == 1, rm.plan(ME, op))

print("[2] an option by its number")
for k, sent, same, name in (("Status", 10577, 10576, "Done"), ("Tags", [10580], ["A", 10581], "B")):
    reset()
    op, line = propose(k, sent)
    check("%s: the card says its name" % k, op and line["fields"][0]["will"] == name, line)
    put(k, *AFTER[k])
    check("%s: after Apply Undo recognises it" % k, rm.plan(ME, op)["held"] == 1, rm.plan(ME, op))
    reset()
    check("%s: a record that holds it already is nothing to change" % k, "nothing to change" in propose(k, same)[1], propose(k, same))
reset()
check("CONTROL another option by number is a change", propose("Status", 10578)[0] is not None)

print("[3] what cannot be read for sure is refused, not guessed")
for action in ("update_many", "update"):
    reset()
    check("a password (%s)" % action, "cannot be read for sure" in propose("Secret", "x", action)[1], propose("Secret", "x", action))
    NOW["Link"] = [{"value": "No access"}]
    check("a link without the number of its record (%s)" % action, "cannot be read for sure" in propose("Link", [3], action)[1])
    reset()
    BROKEN.append(RuntimeError("database away"))
    NOW["Tags"], NOW["People"] = [], []   # what the plain route answers when its read fails
    try:
        propose("Tags", ["B"], action)
        code = None
    except HTTPException as e:
        code = e.status_code
    check("a read that failed is a 503, not 'it was empty' (%s)" % action, code == 503, code)
reset()
real = {"option_ids": {10579, 10580}, "option_values": {"A", "B"}}
check("[null] is no value of a multi-select (it is what the lost ids became)", not validate._select_ok([None, None], real, multi=True)
      and validate._select_ok([], real, multi=True) and validate._select_ok([10579, "B"], real, multi=True) and validate._select_ok(None, real))

print("[4] the audit log holds the old values")
olds = {6: {"id": 6, "field_4": 10576}}
row_exact.with_junctions(10, [(6, {"Tags": [10580], "People": [{"id": 7}], "Status": 10577})], olds, {"Tags": "field_5", "People": "field_7", "Status": "field_4"}, ME)
check("multi-select and people are added, the columns stay", olds == {6: {"id": 6, "field_4": 10576, "field_5": [10581, 10579], "field_7": [33]}}, olds)
BROKEN.append(RuntimeError("away"))
olds = {6: {"id": 6}}
row_exact.with_junctions(10, [(6, {"Tags": []})], olds, {"Tags": "field_5"}, ME)
check("a failed read never stops the write", olds == {6: {"id": 6}})

print("\nFAILED %d: %s" % (len(FAILS), FAILS) if FAILS else "\nALL PASS")
sys.exit(1 if FAILS else 0)
