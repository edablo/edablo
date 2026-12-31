#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2728 -- many row edits in one write are the same edits, only faster.

The real update_row_core, row_batch, route, import update and timeline run against a small
stand-in of the database and of Baserow. Pinned: every row is judged on its own, keeps its own
history entry and notification, and has its own answer; a refused batch loses nothing in
silence; a batch without an answer is looked up and never sent twice.
Run: python3 backend/scripts/test_row_batch.py
"""
import contextlib
import copy
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from backend.scripts.skip_policy import skip_import   # noqa: E402

try:
    from fastapi import HTTPException
    from fastapi.responses import JSONResponse
    from backend import (also_set, automation_watch as AW, button_press, button_write, import_match, notify_assignee, router_ai_fill, router_baserow as RB,
                         router_baserow_write as W, router_row_batch as R, router_timeline as TL, row_batch as B)
    from backend.pg import PgError
except ImportError as e:
    skip_import("test_row_batch", e)

FAILS, N = [], [0]


def check(name, ok, got=""):
    N[0] += 1
    if not ok:
        FAILS.append(name)
        print("  FAIL", name, str(got)[:600])


FIELDS = {11: "Name", 12: "Qty", 13: "Locked", 14: "Who", 15: "Code"}
COLS = {n: "field_%d" % f for f, n in FIELDS.items()}
ROWS, SENT, LOG, TOLD, HOOKS, SLOTS = {}, [], [], [], [], []
HIDDEN, UNIQUE, BAD, MODE = set(), set(), set(), {}
WAITS, ASKED, AUTO = [], [], {}     # time limits given to Baserow; automation lookups; what they answer
ME = {"tenant_id": "t", "session": {"login": "a@x"}, "user": {"roles": ["role1"]}}


def reset(n=4):
    ROWS.clear()
    ROWS.update({i: {"id": i, "Name": f"n{i}", "Qty": i, "Locked": "x", "Who": [], "Code": f"c{i}"} for i in range(1, n + 1)})
    for x in (SENT, LOG, TOLD, HOOKS, SLOTS, HIDDEN, UNIQUE, BAD, MODE, WAITS, ASKED, AUTO):
        x.clear()
    AW._cache.clear()


def gate(ctx, page, wid, tid, titles, **k):
    if "Locked" in titles:
        raise HTTPException(status_code=403, detail="No access to one or more fields")


def judge(tid, body, tenant=None, row_id=None, roles=None, current=None):
    if body.get("Qty") == -row_id if row_id else False:
        return {"Qty": {"code": "min", "params": {}}}
    for t in UNIQUE & set(body):
        if any(r[t] == body[t] for i, r in ROWS.items() if i != row_id):
            return {t: {"code": "not_unique"}}
    return {}


def store(rid, vals):
    ROWS[rid].update({k: ([{"id": i, "value": f"p{i}"} for i in v] if k == "Who" else v) for k, v in vals.items()})


def baserow(ctx, path, method="GET", body=None, timeout=None):
    """One row or a whole batch; a batch is stored whole or not at all."""
    batch = "/batch/" in path
    items = body["items"] if batch else [{**body, "id": int(path.split("/")[-2])}]
    SENT.append([i["id"] for i in items] if batch else items[0]["id"])
    WAITS.append(timeout)
    if len(items) > 200:
        raise HTTPException(status_code=422, detail="too many")
    if any(i["id"] in BAD for i in items):
        raise HTTPException(status_code=422, detail={"Name": "Baserow does not want it"})
    if any(i["id"] not in ROWS for i in items):
        raise HTTPException(status_code=404, detail="Row not found")
    if MODE.get("dead"):
        raise HTTPException(status_code=504, detail="no answer")
    for i in items:
        store(i["id"], {k: v for k, v in i.items() if k != "id"})
    if MODE.get("lost"):
        raise HTTPException(status_code=504, detail="no answer")
    out = [copy.deepcopy(ROWS[i["id"]]) for i in items]
    return {"items": out} if batch else out[0]


@contextlib.contextmanager
def slot(tenant, what=""):
    SLOTS.append(what)
    yield


def scope(ctx, tid, ids):
    if any(int(i) in HIDDEN for i in ids):
        raise HTTPException(status_code=404, detail="Row not found")


def table_data(table_id, row_ids="", row_id=None, **k):
    ids = [int(i) for i in row_ids.split(",") if i] or ([row_id] if row_id else list(ROWS))
    return JSONResponse({"list": [ROWS[i] for i in ids if i in ROWS]})


class Links:
    def errors(self, body, row_id=None, only=None): return {}


class Db:
    """The database as automation_watch asks it."""
    def cursor(self): return self
    def close(self): pass
    def fetchone(self): return (AUTO.get("on", False),)

    def execute(self, sql, args):
        ASKED.append((sql, args))
        if AUTO.get("broken"):
            raise PgError("no such table")


AW.pg_connect = Db
W._br_as_user = baserow
W._reject_hidden_write = TL._reject_hidden_write = gate
W.validate_write = TL.validate_write = judge
W._field_title_to_col = lambda tid: dict(COLS)
_real_keys = W._refuse_unknown_keys
W._refuse_unknown_keys = lambda tid, keys, known=None: _real_keys(tid, keys, dict(COLS))
W._write_roles = lambda ctx, press=None: {"role1"}
W._strip_blocked_row = lambda ctx, tid, row, p, w: row
W._ai_prov_clear = lambda *a: None
W._pg_rows_raw = lambda tid, ids: {i: {COLS[k]: ([x["id"] for x in v] if k == "Who" else v) for k, v in ROWS[i].items() if k in COLS} for i in ids if i in ROWS}
W._exact.with_junctions = lambda tid, norm, olds, t2c, ctx: olds
W._bulk_patch_after_hooks = lambda tid, norm, cols, ctx: HOOKS.extend(r for r, _v in norm)
W.heavy_write_slot = slot
W.log_change = lambda kind, tid, rid, chg, ctx: LOG.append((kind, rid, copy.deepcopy(chg)))
router_ai_fill.spawn_recompute = lambda ctx, tid, rid, titles: HOOKS.append(rid)
notify_assignee.notify_assignment_changes = lambda tid, rid, old, new, ctx: TOLD.append(
    (rid, sorted({x["id"] for x in new.get("Who") or []} - {x["id"] for x in old.get("Who") or []})))
button_write.unique_titles = lambda tid, titles, ctx: set(titles) & UNIQUE
button_write.PAUSE_S = 0
button_press.whole_rows = lambda tid, ids, ctx: {i: ROWS[i] for i in ids}
RB.get_table_data = table_data
R.require_table_in_tenant = R._require_table_reach = lambda *a: None
R._require_widget_access = lambda *a: None
R._require_rows_in_scope = scope
import backend.link_targets as LT   # noqa: E402
LT.LinkCheck = W.LinkCheck = R.LinkCheck = lambda *a, **k: Links()


def run(items, **k):
    rows, stopped = B.write_rows(1, items, ME, **k)
    return [r["status"] for r in rows], stopped, rows


def post(rows, **k):
    try:
        return 200, R.patch_each_table_row("1", {"rows": rows, **k}, None, None, None, ME)
    except HTTPException as e:
        return e.status_code, e.detail


print("== the same edit, one by one and together ==")
CHANGES = [(1, {"Name": "A", "Who": [5]}), (2, {"Qty": 20}), (3, {"Name": "C"})]
reset()
for rid, v in CHANGES:
    W.update_row_core(1, rid, dict(v), ME, links=Links())
single = (copy.deepcopy(ROWS), list(LOG), list(TOLD), sorted(HOOKS))
check("CONTROL one by one is one request per row", SENT == [1, 2, 3], SENT)
reset()
st, stopped, _ = run(CHANGES)
check("one request for all of them", SENT == [[1, 2, 3]] and SLOTS == ["row-batch"], (SENT, SLOTS))
check("every row says it is stored", st == ["ok"] * 3 and stopped is None, (st, stopped))
check("the data is the same", ROWS == single[0])
check("the history is the same, one entry per row", LOG == single[1] and len(LOG) == 3, (LOG, single[1]))
check("people are told the same", TOLD == single[2] and (1, [5]) in TOLD, (TOLD, single[2]))
check("the AI hooks see the same rows", sorted(HOOKS) == single[3], (HOOKS, single[3]))

print("== size ==")
reset(450)
st, stopped, _ = run([(i, {"Name": "z"}) for i in range(1, 451)])
check("at most 50 rows in one write", [len(s) for s in SENT] == [50] * 9 and set(st) == {"ok"}, [len(s) for s in SENT])
check("every row once, in its order", [i for s in SENT for i in s] == list(range(1, 451)))
check("the automations are asked for once, not per write", len(ASKED) == 1, len(ASKED))
reset(200)
code, out = post([{"id": i, "values": {"Name": "z"}} for i in range(1, 201)])
check("a request still takes 200 rows, in 4 writes", code == 200 and [len(s) for s in SENT] == [50] * 4 and {r["status"] for r in out["rows"]} == {"ok"}, (code, SENT))
check("no write may outlast the request of the browser", all(t <= 170 for t in WAITS) and WAITS[0] == W._BR_WRITE_TIMEOUT, WAITS)
reset(120)
BAD.add(60)
st, stopped, _ = run([(i, {"Name": "z"}) for i in range(1, 121)])
check("a refused row sends only its own 50 again one by one", [len(s) if isinstance(s, list) else 1 for s in SENT] == [50, 50] + [1] * 50 + [20]
      and [i + 1 for i, s in enumerate(st) if s != "ok"] == [60], (len(SENT), st[59]))
reset(3)
st, stopped, _ = run([(i, {"Name": "z"}) for i in (1, 2)], budget=30)
check("late in a request a write gets less time", 85 < WAITS[0] <= 90, WAITS)
reset(3)


@contextlib.contextmanager
def slow_slot(tenant, what=""):
    time.sleep(0.3)
    yield


W.heavy_write_slot = slow_slot
st, stopped, _ = run([(i, {"Name": "z"}) for i in (1, 2)], budget=0.2)
W.heavy_write_slot = slot
check("the wait for a slot took the time: nothing is sent, and it says so", st == ["skipped"] * 2 and stopped == "time" and not SENT, (st, stopped, SENT))

print("== a table with a switched-on automation ==")
reset()
AUTO["on"] = True
st, stopped, _ = run(CHANGES)
check("row by row, so the automation runs for every row", SENT == [1, 2, 3] and st == ["ok"] * 3 and stopped is None, (SENT, st))
check("the data, history and people are as one by one", ROWS == single[0] and LOG == single[1] and TOLD == single[2], (LOG, single[1]))
sql, args = ASKED[0]
check("changed rows, changed fields and new rows are asked for, live ones only", args == {"t": 1} and "w.state = 'live'" in sql and
      all("integrations_localbaserow" + x in sql for x in ("rowsupdated", "fieldsupdated", "rowscreated")), sql)
run(CHANGES)
check("the answer is kept for a moment", len(ASKED) == 1, len(ASKED))
AW._cache.clear()
AUTO["on"] = False
SENT.clear()
run(CHANGES)
check("CONTROL without the automation: one write", SENT == [[1, 2, 3]], SENT)
reset()
AUTO["on"] = True
st, stopped, _ = run([(1, {"Name": "A"}), (2, {"Qty": -2})], whole=True)
check("whole: one refused value and nothing is written, as in a batch", st == ["skipped", "refused"] and not SENT, (st, SENT))
reset()
AUTO["on"] = True
BAD.add(2)
st, stopped, _ = run([(i, {"Name": "A"}) for i in (1, 2, 3)])
check("a refused row does not sink the others", SENT == [1, 2, 3] and st == ["ok", "refused", "ok"], (SENT, st))
reset()
AUTO["on"] = True
st, stopped, _ = run([(1, {"Name": "A"})])
check("one row needs no question", SENT == [1] and not ASKED, ASKED)
reset()
AUTO["broken"] = True
st, stopped, _ = run(CHANGES)
check("nobody can tell: row by row", SENT == [1, 2, 3] and st == ["ok"] * 3, (SENT, st))
AUTO.clear()
SENT.clear()
run(CHANGES)
check("... and that answer is not kept", SENT == [[1, 2, 3]] and len(ASKED) == 2, (SENT, len(ASKED)))

print("== rights and rules, per row ==")
reset()
HIDDEN.add(4)
code, out = post([{"id": 1, "values": {"Name": "A"}}, {"id": 2, "values": {"Locked": "A"}},
                  {"id": 3, "values": {"Qty": -3}}, {"id": 4, "values": {"Name": "A"}}])
got = [(r["id"], r["status"], r.get("code")) for r in out["rows"]]
check("a locked field, a bad value and a hidden record are refused, the good row is stored",
      got == [(1, "ok", None), (2, "refused", 403), (3, "refused", 422), (4, "refused", 404)], got)
check("a refused row is not sent and has no history", SENT == [[1]] and [x[1] for x in LOG] == [1], (SENT, LOG))
check("the reason names the field", out["rows"][2]["detail"]["Qty"]["code"] == "min", out)
reset()
HIDDEN.add(4)
code, out = post([{"id": 1, "values": {"Name": "A"}}, {"id": 4, "values": {"Name": "A"}}], whole=True)
check("whole: one hidden record and nothing is written", [r["status"] for r in out["rows"]] == ["skipped", "refused"] and not SENT and not LOG, out)
reset()
st, stopped, _ = run([(1, {"Name": "A"}), (2, {"Qty": -2})], whole=True)
check("whole: one refused value and nothing is written", st == ["skipped", "refused"] and stopped == "refused" and not SENT, st)

print("== the server refuses the batch ==")
reset()
BAD.add(2)
st, stopped, rows = run([(i, {"Name": "A"}) for i in (1, 2, 3)])
check("the rows are sent again one by one and only the bad one is refused", SENT == [[1, 2, 3], 1, 2, 3] and st == ["ok", "refused", "ok"], (SENT, st))
check("... with its reason", rows[1]["code"] == 422 and rows[1]["detail"] == {"Name": "Baserow does not want it"}, rows)
check("... and history for the two that are stored", [x[1] for x in LOG] == [1, 3], LOG)
reset()
BAD.add(2)
st, stopped, _ = run([(i, {"Name": "A"}) for i in (1, 2, 3)], whole=True)
check("whole: the run ends at the bad row", st == ["ok", "refused", "skipped"] and stopped == "refused", st)
reset()
del ROWS[2]
st, _s, rows = run([(1, {"Name": "A"}), (2, {"Name": "A"}), (3, {"Name": "A"})])
check("a record deleted meanwhile does not sink the others", st == ["ok", "refused", "ok"] and rows[1]["code"] == 404, rows)

print("== no answer ==")
reset()
MODE["lost"] = 1
st, stopped, _ = run([(i, {"Name": "A"}) for i in (1, 2, 3)])
check("stored, only the answer was lost: ok, sent once", st == ["ok"] * 3 and SENT == [[1, 2, 3]], (st, SENT))
check("... and the history is made up for", sorted(x[1] for x in LOG) == [1, 2, 3], LOG)
reset(250)
MODE["dead"] = 1
st, stopped, rows = run([(i, {"Name": "A"}) for i in range(1, 251)])
check("not stored: unknown, never sent again, the rest is not sent", len(SENT) == 1 and st == ["unknown"] * 50 + ["skipped"] * 200 and stopped == "unknown",
      (len(SENT), stopped))
check("... with the status of the lost answer, and no history", rows[0]["code"] == 504 and not LOG, rows[0])
reset()
W.heavy_write_slot = lambda *a: (_ for _ in ()).throw(HTTPException(status_code=503, detail="busy"))
st, stopped, rows = run([(1, {"Name": "A"}), (2, {"Name": "A"})])
W.heavy_write_slot = slot
check("no free slot: nothing was sent, so it is a refusal and not an unknown", st == ["refused"] * 2 and rows[0]["code"] == 503 and not SENT, rows)

print("== unique fields ==")
reset()
UNIQUE.add("Code")
st, _s, _r = run([(1, {"Code": "a"}), (2, {"Code": "b"})])
check("different new values: together", st == ["ok"] * 2 and SENT == [[1, 2]], SENT)
reset()
UNIQUE.add("Code")
st, _s, _r = run([(1, {"Code": "Same"}), (2, {"Code": "Same"})])
check("one value twice: the second is refused", st == ["ok", "refused"] and ROWS[2]["Code"] == "c2", (st, SENT))
reset()
UNIQUE.add("Code")
st, _s, _r = run([(1, {"Code": "new"}), (2, {"Code": "c1"})])
check("a value given up by an earlier row may be taken", st == ["ok", "ok"] and SENT == [1, 2], (st, SENT))
reset()
UNIQUE.add("Code")
st, _s, _r = run([(1, {"Code": "new"}), (2, {"Code": "c1"})], whole=True)
check("... also with whole", st == ["ok", "ok"], (st, SENT))

print("== shape ==")
reset()
st, _s, _r = run([(1, {"Name": "A"}), (1, {"Name": "B"}), (2, {"Name": "C"})])
check("a record named twice: in order, never twice in one write", st == ["ok"] * 3 and SENT == [1, [1, 2]] and ROWS[1]["Name"] == "B", SENT)
reset()
st, _s, _r = run([(1, {"Name": "A", "id": 3}), (2, {"Name": "A"})])
check("an id among the values never redirects the write", ROWS[3]["Name"] == "n3" and SENT == [[1, 2]] and st == ["ok"] * 2, SENT)
for bad in ([], [{"id": 1}], [{"id": "x", "values": {}}], [{"id": True, "values": {}}], [{"id": 1, "values": {}}] * 2,
            [{"id": i, "values": {}} for i in range(1, 202)]):
    check("refused as a whole: " + str(bad)[:50], post(bad)[0] == 422)
reset()
st, stopped, _ = run([(1, {"Name": "A"}), (2, {"Name": "A"})], budget=-1)
check("out of time: nothing sent, and it says so", st == ["skipped"] * 2 and stopped == "time" and not SENT, (st, stopped))

print("== import: rows that exist ==")
reset()
BAD.add(2)
updated, failures = [], []
ended = import_match.write_matched(ME, 1, [(0, 1, {"Name": "A"}), (4, 2, {"Name": "A"}), (7, 3, {"Name": "A"})], Links(), updated, failures)
check("the failure keeps the number of its row in the file", updated == [1, 3] and [f["index"] for f in failures] == [4] and not ended, (updated, failures))
check("the slot of the import is not taken twice", not SLOTS, SLOTS)
reset(51)
MODE["dead"] = 1
updated, failures = [], []
ended = import_match.write_matched(ME, 1, [(i, i + 1, {"Name": "A"}) for i in range(51)], Links(), updated, failures)
check("no answer: said per row, the rest not sent, the run ends", ended and not updated and sum(1 for f in failures if f.get("unknown")) == 50
      and [f["index"] for f in failures if f.get("not_sent")] == [50], len(failures))

print("== linked records of a form or button ==")
reset()
T = [{"tableId": "1", "rowId": i, "values": {"Name": "A"}} for i in (1, 2)]
check("written together", also_set.write(T, ME) is True and SENT == [[1, 2]], SENT)
reset()
BAD.add(2)
check("one failure is reported, the other record is stored", also_set.write(T, ME) is False and ROWS[1]["Name"] == "A")

print("== timeline ==")


def shift():
    ROWS.clear()
    ROWS.update({i: {"id": i, "Start": f"2026-01-0{i}", "End": f"2026-01-0{i + 1}", "Dep": [{"id": i - 1}] if i > 1 else []} for i in (1, 2, 3)})
    try:
        r = TL.timeline_shift("1", {"rowId": 1, "days": 2, "mode": "push", "startField": "Start", "endField": "End", "dependsField": "Dep",
                                    "rootPatch": {"Start": "2026-01-03", "End": "2026-01-04"}}, ME)
        return 200, json.loads(r.body)
    except HTTPException as e:
        return e.status_code, e.detail


COLS.update(Start="field_21", End="field_22", Dep="field_23")
TL.require_table_read = lambda ctx, t, p, w: 1
TL._perm_gate_roles = lambda ctx: {"role1"}
reset()
code, out = shift()
check("the bar and its chain in one write", code == 200 and SENT == [[1, 2, 3]] and ROWS[3]["Start"] == "2026-01-05" and out["dependents"] == 2, (code, out, SENT))
reset()
BAD.add(3)
code, out = shift()
check("a refused step: everything is put back and the message says so", code == 422 and "reverted" in out and ROWS[1]["Start"] == "2026-01-01"
      and ROWS[2]["Start"] == "2026-01-02", (code, out, ROWS))
reset()
MODE["dead"] = 1
code, out = shift()
check("no answer: the message names the records to check", code == 504 and "MAY have moved" in out and "1, 2, 3" in out, (code, out))

print(f"\n{N[0] - len(FAILS)} passed, {len(FAILS)} failed")
sys.exit(1 if FAILS else 0)
