#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_select_options_plan.py -- T2302.
#
# Incident 30.11.2026: field.update named the options by text only and Baserow
# emptied Status on 117 records. The PATCH route a proposal uses is driven here
# with a fake Baserow that behaves like it: an option without its id is a new
# one, and cells of a vanished option are emptied.
import copy
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from fastapi import HTTPException                    # noqa: E402
from backend import proposal as P                    # noqa: E402
from backend import router_rawdata_fields as R       # noqa: E402
from backend import option_history as OH            # noqa: E402
from backend import select_options_plan as SO        # noqa: E402

FAILS = []


def check(name, got, want):
    if got == want:
        print("  ok   %s" % name)
    else:
        print("  FAIL %s -- got %r, want %r" % (name, got, want))
        FAILS.append(name)


OPTIONS = [{"id": 1, "value": "Sent", "color": "blue"}, {"id": 2, "value": "Lost", "color": "red"},
           {"id": 3, "value": "Spare", "color": "gray"}]
STATE = {}


def reset():
    STATE["field"] = {"id": 7, "table_id": 5, "name": "Status", "type": "single_select",
                      "select_options": copy.deepcopy(OPTIONS)}
    STATE["cells"] = [1] * 7 + [2] * 3


def br(path, method="GET", body=None, **kw):
    f = STATE["field"]
    if method == "PATCH" and "select_options" in body:
        nid, new = 100, []
        ids = {o["id"] for o in f["select_options"]}
        for o in body["select_options"]:
            if o.get("id") not in ids:
                nid += 1
                o = dict(o, id=nid)
            new.append(dict(o))
        f["select_options"] = new
        live = {o["id"] for o in new}
        STATE["cells"] = [c if c in live else None for c in STATE["cells"]]
    return copy.deepcopy(f)


class Conn:
    """The recorder's connection; the cells come from STATE (row ids 1..10)."""
    def cursor(self):
        return self

    def close(self):
        pass


LOG = []
OH.pg_connect = lambda *a, **k: Conn()
OH.read_cells = lambda cur, t, f, ft, option_ids=None, row_ids=None: {
    i: [c] for i, c in enumerate(STATE["cells"], 1) if c in option_ids}
OH.log_changes_bulk = lambda action, t, rows, changes, current=None, source="panel": LOG.append(
    (action, t, sorted(rows), changes, current["tenant_id"], source))
PROV = {"v": None}
R._br_j = br
for name in ("_require_schema_edit", "require_table_for_schema_edit", "_require_field_in_table",
             "_refuse_blocked_field", "guard_field_update", "set_undo_session", "invalidate_schema_cache",
             "_schema_audit"):
    setattr(R, name, lambda *a, **k: None)
R._clean_field_body = lambda body, user: copy.deepcopy(body)
SO.get_provenance = lambda: PROV["v"]
SO.in_use = lambda t, f, ft, removed: ['"%s"' % o["value"] for o in removed if o["id"] in STATE["cells"]]


def patch(options):
    try:
        R.update_raw_field(5, 7, {"select_options": options}, _user={"tenant_id": "sandbox"}, x_edablo_session=None)
        return 200
    except HTTPException as e:
        return e.status_code


def names(*v):
    return [{"value": x} for x in v]


print("PATCH route")
reset()
patch(names("Sent", "Lost", "Spare", "On hold"))
check("names only + a new one: no value lost", STATE["cells"], [1] * 7 + [2] * 3)
check("the new option is added", [o["value"] for o in STATE["field"]["select_options"]],
      ["Sent", "Lost", "Spare", "On hold"])
reset()
patch(names("sent", "LOST", "Spare"))
check("letter case differs: still the same option", STATE["cells"], [1] * 7 + [2] * 3)
reset()
PROV["v"] = {"feature": "assistant"}
check("AI apply dropping a used option: 409", patch(names("Sent", "Spare")), 409)
check("...and nothing was emptied", STATE["cells"], [1] * 7 + [2] * 3)
check("AI apply dropping an unused option: allowed", patch(names("Sent", "Lost")), 200)
reset()
PROV["v"] = None
LOG.clear()
check("a person may delete an option", patch(names("Sent", "Spare")), 200)
print("T2475: the record history")
check("one entry per emptied record, none for the others", [e[2] for e in LOG if e[2]], [[8, 9, 10]])
check("...field, old value, empty, reason", LOG and LOG[0][3][8],
      {"field_7": {"old": {"id": 2, "value": "Lost"}, "new": None, "reason": "option_removed"}})
check("...as an update written by the person", LOG and (LOG[0][0], LOG[0][4], LOG[0][5]),
      ("update", "sandbox", "field_settings"))
reset()
LOG.clear()
patch(names("Sent", "Lost"))
patch([{"id": 1, "value": "Sent now"}, {"id": 2, "value": "Lost"}])
check("unused option deleted, another renamed: no entry", [e for e in LOG if e[2]], [])
reset()
LOG.clear()
real = R._br_j


def refuse(path, method="GET", body=None, **kw):
    if method == "PATCH":
        raise HTTPException(422, "no")
    return br(path, method, body, **kw)


R._br_j = refuse
check("a refused save...", patch(names("Sent")), 422)
R._br_j = real
check("...leaves no entry", LOG, [])
check("multiple select: the other options stay in the new value",
      OH.cell_value("multiple_select", [1, 3], {1: "Sent", 3: "Spare"}),
      [{"id": 1, "value": "Sent"}, {"id": 3, "value": "Spare"}])
SO.rows_per_option = lambda t, f, ft, ids: {i: STATE["cells"].count(i) for i in ids if i in STATE["cells"]}
check("impact: count per deleted option, unused = 0",
      SO.removal_impact(5, 7, STATE["field"], names("Sent")),
      [{"id": 2, "value": "Lost", "records": 3}, {"id": 3, "value": "Spare", "records": 0}])

print("T2475: undo of the deletion")
SNAPS = []
OH._recent_rows = lambda cur, t, current: {7: {8, 9}}
OH._snapshot = lambda cur, t, rows: SNAPS.pop(0)
L = {2: "Lost"}
SNAPS[:] = [{7: ("single_select", {}, {8: [], 9: []})}, {7: ("single_select", L, {8: [2], 9: []})}]
LOG.clear()
OH.watch(5, {"tenant_id": "sandbox"})()
check("only the cell that came back is recorded", LOG[0][3],
      {8: {"field_7": {"old": None, "new": {"id": 2, "value": "Lost"}, "reason": "option_restored"}}})


def broken(*a, **k):
    raise OH.PgError("down")


OH.pg_connect = broken
check("a failed read never blocks the undo", OH.watch(5, {"tenant_id": "sandbox"})(), 0)


class Ctx:
    current = {"tenant_id": "sandbox"}

    def visible_fields(self, tid):
        return {7: {"id": 7, "name": "Status"}}

    def field_def(self, tid, fid):
        return dict(type="single_select", select_options=OPTIONS)

    def options_in_use(self, tid, fid, ftype, removed):
        return ['"%s" (3 records)' % o["value"] for o in removed if o["id"] == 2]


def reasons(options):
    o = P.SimpleNamespace(where="ops[0]", tid=5, fields={7: {}}, target={"fieldId": 7},
                          payload={"select_options": options})
    return P._field_update_reasons(Ctx(), o)


print("proposal validation")
check("names only is accepted", reasons(names("Sent", "Lost", "Spare")), [])
r = reasons(names("Sent", "Spare"))
check("removing a used option is refused with the count", bool(r) and '"Lost" (3 records)' in r[0], True)
check("removing an unused option is accepted", reasons(names("Sent", "Lost")), [])
r = reasons([{"id": 99, "value": "Sent"}])
check("unknown id is refused", bool(r) and "unknown" in r[0], True)

print("\n%d failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
