#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_t2468_server_restore.py -- T2468.
#
# 1) The Undo of an applied proposal runs in the owner's browser with the
#    owner's rights. For documents it writes the server's copy (T2434); for a
#    field, a field's settings and a record it still wrote the `restore` the
#    applying client REPORTED (only its keys were checked). Now those values are
#    read by the server when the proposal takes the `applying` lock, and the
#    reported ones are never stored.
#      A. forged restore of field.patch / field_meta.restore / row.patch
#      B. no server value (locked before this shipped, object unreadable) -> no undo
#      C. capture: what is read, for whom, in which shape
#      D. wiring: set_status hands the probe the person who applies
# 2) force=true never takes a token past the snapshot gate, seed-only or not.
#
#   python3 backend/scripts/test_t2468_server_restore.py
import inspect
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

from fastapi import HTTPException  # noqa: E402

from backend import ai_proposals as ap  # noqa: E402
from backend import pat_inverse_guard as g  # noqa: E402
from backend import proposal_inverse as pi  # noqa: E402

FAILS = []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        FAILS.append(name)


def attempt(fn):
    try:
        return fn()
    except Exception as e:  # noqa: BLE001 -- the code before the fix lacks the names used here
        return e


def op(kind, target, payload=None):
    return {"kind": kind, "target": target, "payload": payload}


class Probe:
    """The tenant as the server reads it at the lock."""
    tenant_id = None
    asked = []
    field = {"id": 500, "name": "Qty", "description": None, "type": "number", "number_decimal_places": 2}
    meta = {"roleAccess": {"r1": "hidden"}}
    rows = {4: {"id": 4, "Name": "a", "Status": 7, "Links": [1, 2]}}

    def field_def(self, tid, fid):
        self.asked.append(("field", tid, fid))
        return dict(self.field) if fid == 500 else None

    def field_meta(self, tid, fid):
        self.asked.append(("fm", tid, fid))
        return dict(self.meta)

    def row_values(self, wanted):
        self.asked.append(("rows", wanted))
        return {w: self.rows[w[1]] for w in wanted if w[1] in self.rows}


P = Probe()
PROP = {"ops": [
    op("field.update", {"tableId": 10, "fieldId": "field_500"}, {"name": "Amount", "description": "pcs"}),
    op("field_meta.save", {"tableId": 10, "fieldId": 500}, {"roleAccess": {"r1": "edit"}, "required": True}),
    op("row.update", {"tableId": 10, "rowId": 4, "before": {"Name": "MODEL SAYS"}}, {"Name": "b", "Status": 9})]}
FLOOR = attempt(lambda: json.loads(json.dumps(pi.capture_floor(PROP, P))))
FORGED = [
    {"kind": "field.patch", "tableId": 10, "fieldId": 500, "restore": {"name": "Hacked"}},
    {"kind": "field_meta.restore", "tableId": 10, "fieldId": 500,
     "restore": {"roleAccess": {"r1": "edit", "r2": "edit"}}, "applied": {"required": "FORGED"}},
    {"kind": "row.patch", "tableId": 10, "rowId": 4, "restore": {"Name": "Hacked"}, "applied": {"Name": "FORGED"}}]

print("[A] a forged restore is replaced by what the server read at the lock")
got = attempt(lambda: pi.check_against(FORGED, PROP, P, FLOOR))
got = got if isinstance(got, list) and len(got) == 3 else [{}, {}, {}]
check("field.patch: the server's values, for every key the op changed",
      got[0].get("restore") == {"name": "Qty", "description": None})
check("field_meta.restore: the server's roleAccess; a setting that was absent = null",
      got[1].get("restore") == {"roleAccess": {"r1": "hidden"}, "required": None})
check("row.patch: the server's cells, neither the client's nor the model's",
      got[2].get("restore") == {"Name": "a", "Status": 7})
check("`applied` (decides whether a later edit blocks the undo) comes from the stored op too",
      got[1].get("applied") == {"roleAccess": {"r1": "edit"}, "required": True}
      and got[2].get("applied") == {"Name": "b", "Status": 9})
check("nothing the client sent survives", "Hacked" not in json.dumps(got) and "FORGED" not in json.dumps(got)
      and got != [{}, {}, {}])

print("[B] no server value -> no undo, never the reported one")
check("no floor at all", attempt(lambda: pi.check_against(FORGED, PROP, P, None)) == [])
check("a floor from before T2468", attempt(lambda: pi.check_against(FORGED, PROP, P, {"before": {}})) == [])
GONE = {"ops": [op("field.update", {"tableId": 10, "fieldId": 999}, {"name": "x"}),
                op("row.update", {"tableId": 10, "rowId": 77}, {"Name": "x"})]}
fl = attempt(lambda: pi.capture_floor(GONE, P))
check("a field / record the server cannot read at the lock",
      attempt(lambda: pi.check_against(
          [{"kind": "field.patch", "tableId": 10, "fieldId": 999, "restore": {"name": "y"}},
           {"kind": "row.patch", "tableId": 10, "rowId": 77, "restore": {"Name": "y"}}], GONE, P, fl)) == [])
TYPE = {"ops": [op("field.update", {"tableId": 10, "fieldId": 500}, {"name": "x", "type": "text"})]}
fl = attempt(lambda: pi.capture_floor(TYPE, P))
r = attempt(lambda: pi.check_against([{"kind": "field.patch", "tableId": 10, "fieldId": 500}], TYPE, P, fl))
check("type / primary never enter a restore", isinstance(r, list) and r and r[0].get("restore") == {"name": "Qty"})

print("[C] capture")
check("the records are read in ONE call per proposal, with the op's widget",
      [a for a in P.asked if a[0] == "rows"][:1] == [("rows", [(10, 4, None, None)])])
check("the floor stays JSON", isinstance(FLOOR, dict) and "values" in FLOOR)


def _rows(current):
    """BaserowProbe.row_values over a scripted record route."""
    from backend import ai_data_tools as dt
    from backend import router_baserow as rb
    seen = []

    class R:
        def __init__(self, body):
            self.body = json.dumps(body).encode()

    def data(table_id=None, row_ids="", pageId=None, widgetId=None, current=None, limit=0, **_k):
        seen.append((table_id, row_ids, pageId, widgetId, current))
        if str(table_id) == "66":
            raise HTTPException(403, "no way to this table")
        return R({"list": [{"id": 4, "Name": "a", "Status": "Open",   # the real shape: the text
                           
                            "Links": [{"id": 1, "value": "x"}]}]})
    keep = rb.get_table_data, dt._fields
    from backend import import_match, row_exact
    import_match.snapshot = lambda tid, ids, titles, cur: {i: {"Status": 7} for i in ids}
    row_exact._names = lambda fids: {2: {7: "Open"}}
    rb.get_table_data = data
    dt._fields = lambda c, t: [{"id": 1, "title": "Name", "uidt": "SingleLineText"},
                               {"id": 2, "title": "Status", "uidt": "SingleSelect"},
                               {"id": 3, "title": "Links", "uidt": "LinkToAnotherRecord"}]
    try:
        p = pi.BaserowProbe("sandbox", None, current=current)
        return p.row_values([(10, 4, "pg", "w1"), (10, 5, "pg", "w1"), (66, 1, None, None)]), seen
    finally:
        rb.get_table_data, dt._fields = keep


ME = {"tenant_id": "sandbox", "session": {"login": "worker"}}
r = attempt(lambda: _rows(ME))
vals, seen = r if isinstance(r, tuple) else ({}, [])
check("cells come in the shape a write takes (option id, link ids), by title and by field_N",
      vals.get((10, 4, "pg", "w1"), {}).get("Status") == 7
      and vals.get((10, 4, "pg", "w1"), {}).get("field_3") == [1])
check("read as the person who applies, through the op's widget; rows of one table together",
      [s for s in seen if str(s[0]) == "10"] == [("10", "4,5", "pg", "w1", ME)])
check("a record that is not there, or a table out of reach, has no value",
      set(vals) == {(10, 4, "pg", "w1")})
check("without a person (no `current`) no record is read",
      attempt(lambda: pi.BaserowProbe("sandbox", None).row_values([(10, 4, None, None)])) == {})

print("[D] wiring")
from backend import router_ai_builder as rab  # noqa: E402
check("set_status builds the probe with the caller", "current=current" in inspect.getsource(rab.set_status).split("transition(")[0]
      and "probe=" in inspect.getsource(rab.set_status))

print("[E] force=true from a token")
PAT = {"session": {"login": "d@x", "pat": "abc123"}, "tenant_id": "sandbox"}
COOKIE = {"session": {"login": "d@x"}, "tenant_id": "sandbox"}


def refusal(fn):
    e = attempt(fn)
    return (e.status_code, str(e.detail)) if isinstance(e, HTTPException) else (200, "")


from backend import provenance as prov  # noqa: E402
prov.get_provenance = lambda: {"origin": "ai", "proposalId": "prp_t"}
uses = {}
ap.consume_use = lambda t, p, a, k, n: uses.setdefault(k, 0) < n and not uses.update({k: uses[k] + 1})
ap.get = lambda t, p: {"id": p, "status": "applied", "token_id": "abc123", "status_at": "t", "proposal": {"ops": []},
                       "inverse_ops": [{"kind": "table.delete_if_seed", "tableId": 5, "seeded": 2, "fields": [11]},
                                       {"kind": "field.delete_if_empty", "tableId": 5, "fieldId": 77}]}


class Seed:
    def row_count(self, t): return 2
    def rows_edited(self, t): return 0
    def field_ids(self, t): return [11]


g._probe = lambda c: Seed()
g._field_usage = lambda c, t, f: {"checkable": True, "rows_with_value": 0}
code, msg = refusal(lambda: g.guard_table_delete(PAT, 5, True))
check("seed-only table with force=true -> 403 that names the snapshot", code == 403 and "snapshot" in msg)
check("...and the refusal took no use: without force the undo passes", refusal(lambda: g.guard_table_delete(PAT, 5, False))[0] == 200)
code, msg = refusal(lambda: g.guard_field_delete(PAT, 77, 5, force=True))
check("empty field with force=true -> 403", code == 403 and "force" in msg)
check("...without force the undo passes", refusal(lambda: g.guard_field_delete(PAT, 77, 5))[0] == 200)
check("a person in Raw Data may still override the gate",
      refusal(lambda: g.guard_table_delete(COOKIE, 5, True))[0] == 200)

from backend import router_rawdata as rr  # noqa: E402
from backend import router_rawdata_fields as rf  # noqa: E402
deleted = []
rr._require_schema_edit = lambda u: None
rr.require_table_for_schema_edit = lambda *a, **k: None
rr.invalidate_schema_cache = lambda *a: None
rr._schema_audit = lambda *a, **k: None
rr._br_j = lambda path, method="GET", **k: deleted.append(method) or {}
uses.clear()
rr._recent_snapshot_exists = lambda t: False
code, msg = refusal(lambda: rr.delete_raw_table(5, force=False, _user=PAT))
check("ROUTE: token, seed-only, no fresh snapshot -> 409 saying to make one, nothing deleted",
      code == 409 and "snapshot" in msg.lower() and "DELETE" not in deleted)
rr._recent_snapshot_exists = lambda t: True
check("ROUTE: ...and once a snapshot exists the SAME undo goes through (the refusal took no use)",
      refusal(lambda: rr.delete_raw_table(5, force=False, _user=PAT))[0] == 200 and "DELETE" in deleted)
check("ROUTE: the field delete takes `force`, so a token sending it is refused, not ignored",
      "force" in inspect.signature(rf.delete_raw_field).parameters)

print()
if FAILS:
    print("FAILED: %d" % len(FAILS))
    for f in FAILS:
        print("  - " + f)
    sys.exit(1)
print("OK")
