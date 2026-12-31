# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2700 -- who may press a button may do all that it does, and nothing more.

The press, the condition, the right, the form right, the undo and the mark, against real
saved pages and cards in a temporary data folder. The database is a small stand-in.
Run: python3 backend/scripts/test_t2700_press.py
"""
import asyncio
import atexit
import contextlib
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
os.environ["PANEL_DATA_DIR"] = tempfile.mkdtemp(prefix="t2700-")
atexit.register(shutil.rmtree, os.environ["PANEL_DATA_DIR"], ignore_errors=True)

from backend.scripts.skip_policy import skip_import   # noqa: E402

try:
    from fastapi import HTTPException
    from fastapi.responses import JSONResponse
    from backend import (baserow_rows_common as C, button_press as B, button_rights as R, button_write, import_match, permissions as P,
                         permissions_fields as PF, pg, router_actions as A, router_baserow as RB, router_baserow_write as W, schema_lookup,
                         tenant_context, tenant_paths as TP, validate, widget_context as WC)
except ImportError as e:
    skip_import("test_t2700_press", e)

FAILS, N = [], [0]


def check(name, ok, got=""):
    N[0] += 1
    if not ok:
        FAILS.append(name)
        print("  FAIL", name, str(got)[:400])


def code(fn):
    try:
        return 200, fn()
    except HTTPException as e:
        return e.status_code, e.detail


# ── the stand-in: orders (1) link to parts (2) ───────────────────────────────
T = "tst"
FIELDS = {1: [(11, "Status", "singleselectfield"), (12, "Note", "textfield"), (13, "Secret", "textfield"), (14, "Parts", "linkrowfield"), (16, "Main part", "linkrowfield"),
              (15, "Ready", "booleanfield")],
          2: [(21, "State", "textfield"), (22, "Name", "textfield")]}
START = {(1, 5): {"id": 5, "Status": "Open", "Note": "n", "Secret": "s3cret", "Parts": [{"id": 7}, {"id": 8}], "Ready": True},
         (1, 6): {"id": 6, "Status": "Open", "Note": "n", "Secret": "s3cret", "Parts": [], "Ready": False},
         (2, 7): {"id": 7, "State": "a", "Name": "p7"}, (2, 8): {"id": 8, "State": "a", "Name": "p8"}}
ROWS, HIDDEN_ROWS, WRITES, KEPT = {}, set(), [], {}
LOCKED = {1: {"field_11", "field_13"}, 2: {"field_21"}}        # role1 may edit none of these
UNSEEN = {1: {"field_13"}, 2: set()}                           # and does not see this one


class Conn:
    def cursor(self): return None
    def close(self): pass


def scope(ctx, tid, ids):
    if any((int(tid), int(i)) in HIDDEN_ROWS for i in ids):
        raise HTTPException(status_code=404, detail="Row not found")


def owner(ctx):
    return "owner" in (ctx["user"].get("roles") or [])


pg.pg_connect = A.pg_connect = lambda *a, **k: Conn()
schema_lookup.field_catalog = A.field_catalog = lambda cur, tid: FIELDS[int(tid)]
schema_lookup.link_meta = lambda cur, fid: (2, 1, 2, True) if int(fid) in (14, 16) else None
tenant_context.require_table_in_tenant = A.require_table_in_tenant = lambda tid, ten: None
C._require_table_reach = lambda ctx, tid: None
C._require_rows_in_scope = scope
C._perm_hidden_cols = lambda *a: set()
C._perm_field_blocked = lambda ctx, tid: set() if owner(ctx) else UNSEEN[int(tid)]
C._perm_edit_blocked = lambda ctx, tid: set() if owner(ctx) else LOCKED[int(tid)]
C._pg = pg.pg_connect
C.field_name_map = lambda cur, tid: {n: "field_%d" % f for f, n, _m in FIELDS[int(tid)]}
PF.blocked_cols_for_request = lambda ctx, tid: set() if owner(ctx) else UNSEEN[int(tid)]
PF.field_edit_blocked_cols = lambda tid, roles, ten=None: LOCKED[int(tid)] if "role1" in roles else set()
PF.field_role_blocked_cols = lambda tid, roles, ten=None: UNSEEN[int(tid)] if "role1" in roles else set()
P.is_widget_accessible = lambda ctx, page, wid: ctx.get("page_open", True)
WC.require_record_block_open = lambda ctx, *a: None if ctx.get("page_open", True) else (_ for _ in ()).throw(HTTPException(403, "shut"))
STEPS = [{"role": "role9", "from": "Open", "to": "Picked"}, {"role": "role9", "from": "Picked", "to": "Open"}]


def judge(tid, body, tenant, row_id=None, roles=None, current=None):
    if int(tid) == 1 and "Status" in body:
        now = ROWS[(1, int(row_id))]["Status"] if row_id else "__create__"
        if now != body["Status"] and not validate._transition_allowed(STEPS, roles, now, body["Status"]):
            return {"Status": {"code": "transition_denied"}}
    if body.get("Secret") == "taken":
        return {"Secret": {"code": "unique", "params": {"value": "taken"}}}
    return {}


validate.validate_write = W.validate_write = judge
RB.get_table_record = lambda table_id, row_id, current, **k: (scope(current, table_id, [row_id]) if not owner(current) else None) or JSONResponse(
    {k: v for k, v in ROWS[(int(table_id), int(row_id))].items() if owner(current) or k != "Secret"})
RB.get_table_data = lambda table_id, row_ids, current, **k: JSONResponse(
    {"list": [ROWS[(int(table_id), int(i))] for i in row_ids.split(",") if (int(table_id), int(i)) in ROWS]})
import_match.snapshot = lambda tid, ids, titles, ctx: {i: {t: B.json.loads(json.dumps(ROWS[(tid, i)].get(t))) for t in titles} for i in ids}
BREAK = set()


def core(tid, rid, body, ctx, page=None, wid=None, skip_edit_roles=False, links=None, press=None):
    press.require(tid, rid, body) if press else C._reject_hidden_write(ctx, page, wid, tid, list(body))
    if (tid, rid) in BREAK:
        raise RuntimeError("gone")
    ROWS[(tid, rid)].update(body)
    WRITES.append((tid, rid, dict(body), press.via if press else {}))
    return ROWS[(tid, rid)]


W.update_row_core = core
CALLS, LOG, UNIQUE, LATE = [], [], set(), []


def upstream(ctx, path, method="GET", body=None, **k):
    """Baserow's batch route: all rows or none."""
    tid = int(path.split("/table/")[1].split("/")[0])
    CALLS.append((method, len(body["items"])))
    if any((tid, i["id"]) in BREAK for i in body["items"]) and not LATE:
        raise HTTPException(status_code=502, detail="gone")
    for i in body["items"]:
        vals = {k: v for k, v in i.items() if k != "id"}
        ROWS[(tid, i["id"])].update(vals)
        WRITES.append((tid, i["id"], vals, {"__button__": "batch"}))
    if LATE:                      # written, but the answer never came
        raise HTTPException(status_code=LATE[0], detail="no answer")
    return {"items": [dict(ROWS[(tid, i["id"])]) for i in body["items"]]}


W._br_as_user = upstream
button_write.PAUSE_S = 0
W.heavy_write_slot = lambda *a: contextlib.nullcontext()
W._pg_rows_raw = lambda tid, ids: {i: {"field_%d" % f: ROWS[(tid, i)].get(n) for f, n, _m in FIELDS[tid]} for i in ids}
W._field_title_to_col = lambda tid: {n: "field_%d" % f for f, n, _m in FIELDS[int(tid)]}
W._bulk_patch_after_hooks = lambda *a: None
W.log_change = lambda kind, tid, rid, chg, ctx: LOG.append((tid, rid, chg))
validate._load_schema = lambda cur, tid, ten=None: {n: {"unique": n in UNIQUE} for _f, n, _m in FIELDS[int(tid)]}


class Store:
    """panel.button_presses: the rules of _claim in memory."""
    @staticmethod
    def keep(ctx, label, cells):
        KEPT["p%d" % len(KEPT)] = [B._person(ctx), ctx["tenant_id"], label, json.loads(json.dumps(cells)), False]
        return "p%d" % (len(KEPT) - 1)

    @staticmethod
    def claim(ctx, pid):
        k = KEPT.get(pid)
        if not k or k[4] or k[:2] != [B._person(ctx), ctx["tenant_id"]]:
            return None
        k[4] = True
        return k[2], k[3]

    @staticmethod
    def release(pid):
        KEPT[pid][4] = False


B._keep, B._claim, B._release = Store.keep, Store.claim, Store.release


def who(role="role1", login="ann@example.com", **more):
    return {"tenant_id": T, "role": role, "user": {"roles": [role], "role": role}, "session": {"login": login, **more.pop("session", {})}, **more}


def button(bid, action, **more):
    return {"buttonId": bid, "label": bid, "roles": ["role1"], "action": action, **more}


SET = {"kind": "setValues", "values": {"field_11": "Picked"}}
READY = {"logic": "and", "conditions": [{"field": "field_15", "operator": "boolean", "value": "true"}]}
BUTTONS = [button("picked", SET), button("wide", SET, roles=[]),
           button("others", SET, roles=["role2"]), button("ready", SET, visibleWhen=READY),
           button("secret", {"kind": "setValues", "values": {"field_13": "new"}}), button("taken", {"kind": "setValues", "values": {"field_13": "taken"}}),
           button("nostep", {"kind": "setValues", "values": {"field_11": "Closed"}}),
           button("copy", {"kind": "setValues", "values": {"field_12": {"mode": "dynamic", "src": "otherField", "field": "field_13"}}}),
           button("linked", {**SET, "alsoSet": {"field_14": {"field_21": "done"}}}),
           button("form", {"kind": "form", "tableId": "1", "formId": "f1"}), button("wideform", {"kind": "form", "tableId": "1", "formId": "f1"}, roles=[])]


def put(ns, bs):
    d = TP.record_layouts_dir(T, ns)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "1.json"), "w", encoding="utf-8") as f:
        json.dump({"layouts": [{"layoutId": "L", "name": "Card", "sections": [
            {"id": "s1", "header": {"title": "S", "buttons": bs}, "body": {"widgets": {}, "layout": []}},
            {"id": "s2", "header": {"title": "H", "visibleWhen": READY, "buttons": [button("insection", SET)]}, "body": {"widgets": {}, "layout": []}}]}]}, f)


put(TP.NS_LIVE, BUTTONS)
put(TP.NS_DRAFT, BUTTONS + [button("draftonly", SET)])


def fresh():
    ROWS.clear(); ROWS.update(json.loads(json.dumps([[list(k), v] for k, v in START.items()])) and {k: json.loads(json.dumps(v)) for k, v in START.items()})
    LATE.clear(); CALLS.clear(); LOG.clear(); UNIQUE.clear(); WRITES.clear(); HIDDEN_ROWS.clear(); BREAK.clear(); KEPT.clear()


def press(bid, ctx=None, row=5, block="s1", **body):
    return code(lambda: json.loads(A.run_action({"recordLayout": {"tableId": 1, "layoutId": "L", "widgetId": block, **body.pop("rl", {})}, "buttonId": bid,
                                                 "context": {"tableId": 1, "rowId": row}, **body}, ctx or who()).body))


# ── the press ────────────────────────────────────────────────────────────────
fresh()
c, _ = code(lambda: core(1, 5, {"Status": "Picked"}, who()))
check("by hand the field stays locked", c == 403 and not WRITES, c)
c, out = press("picked")
check("the button changes it", c == 200 and ROWS[(1, 5)]["Status"] == "Picked" and out["written"], (c, out))
check("the answer carries no value", "Picked" not in json.dumps(out) and "Open" not in json.dumps(out), out)
check("the history names the button", WRITES[0][3] == {"__button__": "picked"}, WRITES)
check("only what the button says", WRITES == [(1, 5, {"Status": "Picked"}, {"__button__": "picked"})], WRITES)
fresh()
c, out = press("picked", values={"field_13": "x"}, action={"values": {"field_13": "x"}})
check("values sent by the browser are ignored", c == 200 and ROWS[(1, 5)]["Secret"] == "s3cret", (c, out))
fresh(); HIDDEN_ROWS.add((1, 6))
check("a record the person does not see", press("picked", row=6)[0] == 404 and not WRITES)
check("a button that stands in another block", press("picked", block="s2")[0] == 404 and not WRITES)
check("a button nobody published", press("draftonly")[0] == 404 and not WRITES)
check("draft:true does not help a person who may not design", press("draftonly", rl={"draft": True})[0] == 404 and not WRITES)
check("a button of other roles", press("others")[0] == 403 and not WRITES)
check("a page or block that is shut", press("picked", who(page_open=False))[0] == 403 and not WRITES)
fresh()
check("condition true", press("ready")[0] == 200 and len(WRITES) == 1)
fresh()
check("condition false", press("ready", row=6)[0] == 403 and not WRITES)
check("the section hidden for this record", press("insection", row=6, block="s2")[0] == 403 and not WRITES)
for bad in (0, False, "nope", ["L"], {}):      # T2715: only None and "" mean "no layout given"
    check("a layout id that is no id is refused: %r" % (bad,), press("insection", row=6, block="s2", rl={"layoutId": bad})[0] == 404
          and press("picked", rl={"layoutId": bad})[0] == 404 and not WRITES, WRITES)
for none in (None, ""):
    check("no layout given: the section is judged all the same, %r" % (none,), press("insection", row=6, block="s2", rl={"layoutId": none})[0] == 403 and not WRITES)
real_place, B._place = B._place, lambda *a: (None, None)
check("a place that is not found is no permission", press("picked")[0] == 404 and not WRITES)
B._place = real_place
check("the section shown for this record", press("insection", row=5, block="s2")[0] == 200)
fresh()
c, out = press("nostep")
check("a step that does not exist stays impossible", c == 422 and not WRITES, (c, out))
c, out = press("secret")
check("a field the role does not see is written, its value is not told", c == 200 and ROWS[(1, 5)]["Secret"] == "new" and "s3cret" not in json.dumps(out), out)
fresh()
c, out = press("taken")
check("a refusal about a hidden field names neither field nor value", c == 422 and "Secret" not in str(out) and "taken" not in str(out), out)

# ── one rule for every button: chosen roles, or everybody who sees it ────────
fresh()
c, out = press("wide")
check("a button for all roles writes the locked field too", c == 200 and len(WRITES) == 1 and ROWS[(1, 5)]["Status"] == "Picked" and "values" not in out, (c, out))
fresh(); HIDDEN_ROWS.add((1, 5))
check("...not on a record the person does not see", press("wide")[0] == 404 and not WRITES)
fresh()
check("...not where the page or card is closed to the person", press("wide", {**who(), "page_open": False})[0] == 403 and not WRITES)
for bid in ("picked", "wide"):
    fresh()
    c, out = press(bid, who(session={"pat": {"id": 1}}))
    check(bid + " with a personal token: the server writes nothing, the row edit judges", c == 200 and not WRITES and "written" not in out and out.get("values") == {"Status": "Picked"}, (c, out))

# ── linked records ───────────────────────────────────────────────────────────
fresh()
c, out = press("linked")
check("the linked records too", c == 200 and [ROWS[(2, r)]["State"] for r in (7, 8)] == ["done"] * 2 and len(out["touched"]) == 3, (c, out))
fresh(); HIDDEN_ROWS.add((2, 8))
check("one linked record the person does not see refuses all", press("linked")[0] == 404 and not WRITES, WRITES)
fresh(); BREAK.add((2, 7))
c, out = press("linked")
check("a write that breaks half way is told", c == 200 and out["failed"] and len(out["touched"]) == 1, (c, out))

from backend import also_set   # noqa: E402

BOTH = {"field_14": {"field_21": "done"}, "field_16": {"field_22": "main"}}
new = {"Status": "Open", "Parts": [7, 8], "Main part": [7]}
for name, ctx in (("the owner", who("owner")), ("a role the field is locked for", who())):
    fresh()
    c, out = code(lambda: also_set.resolve(BOTH, 1, new, ctx, right=True))   # noqa: B023
    check("a form, two links to the same record, %s" % name, c == 200 and {(t["rowId"], tuple(sorted(t["values"].items()))) for t in out} == {
        (7, (("Name", "main"), ("State", "done"))), (8, (("State", "done"),))}, (c, out))
    check("...written once, with both values, %s" % name, c == 200 and also_set.write(out, ctx, "form") and len(WRITES) == 2
          and ROWS[(2, 7)]["State"] == "done" and ROWS[(2, 7)]["Name"] == "main", WRITES)
fresh(); HIDDEN_ROWS.add((2, 7))
check("...still refused when the person does not see that record", code(lambda: also_set.resolve(BOTH, 1, new, who(), right=True))[0] == 404 and not WRITES)
fresh()
c, out = code(lambda: also_set.resolve({"field_16": {"field_22": "main"}, "field_14": {"field_22": "x"}}, 1, new, who("owner")))
check("without a button too; the later link wins, as before", c == 200 and [t["values"] for t in out if t["rowId"] == 7] == [{"Name": "x"}], (c, out))

# ── undo ─────────────────────────────────────────────────────────────────────
def pressed(bid):
    fresh()
    return press(bid)[1]["pressId"]


pid = pressed("linked")
check("another person", code(lambda: B.undo(who(login="bob@example.com"), pid))[0] == 404)
check("another company", code(lambda: B.undo({**who(), "tenant_id": "x"}, pid))[0] == 404)
c, out = code(lambda: B.undo(who(), pid))
check("the same person takes all of it back", c == 200 and ROWS[(1, 5)]["Status"] == "Open" and ROWS[(2, 8)]["State"] == "a" and "Open" not in json.dumps(out), (c, out))
check("once", code(lambda: B.undo(who(), pid))[0] == 404)
pid = pressed("linked"); ROWS[(2, 8)]["State"] = "z"; WRITES.clear()
check("a value somebody changed since: nothing is undone", code(lambda: B.undo(who(), pid))[0] == 409 and not WRITES)
ROWS[(2, 8)]["State"] = "done"
check("a refused undo may be tried again", code(lambda: B.undo(who(), pid))[0] == 200)
pid = pressed("picked"); HIDDEN_ROWS.add((1, 5)); WRITES.clear()
check("a record the person no longer sees", code(lambda: B.undo(who(), pid))[0] == 404 and not WRITES)
check("the undo has the right for those fields only", code(lambda: B.Right({(1, 5): {"Status": 1}}).require(1, 5, ["Status", "Note"]))[0] == 403
      and code(lambda: B.Right({(1, 5): {"Status": 1}}).require(1, 6, ["Status"]))[0] == 403)

# ── many rows of a list ──────────────────────────────────────────────────────
def many(n, values, ctx=None, have=None):
    for i in range(100, 100 + n):
        ROWS[(1, i)] = {"id": i, "Status": "Open", "Note": "n%d" % i, "Secret": "s", "Parts": [], "Ready": True, **(have or {}).get(i, {})}
    return code(lambda: B.press_selected(ctx or who(), button("list", {"kind": "setValues", "scope": "selected", "values": values}),
                                         {"tableId": 1, "rowIds": list(range(100, 100 + n))}))


fresh()
c, out = many(200, {"field_11": "Picked"})
check("200 rows: one call to the database server, every row written", c == 200 and CALLS == [("PATCH", 200)] and len(out["touched"]) == 200 and not out["failed"], (c, CALLS))
check("...the history names the button and the old value", len(LOG) == 200 and LOG[0][2] == {"field_11": {"old": "Open", "new": "Picked"}, "__button__": "list"}, LOG[:1])
check("...one Undo for all of them, in one call too", code(lambda: B.undo(who(), out["pressId"]))[0] == 200 and CALLS == [("PATCH", 200)] * 2
      and {ROWS[(1, i)]["Status"] for i in range(100, 300)} == {"Open"}, CALLS)
fresh()
c, out = many(3, {"field_12": {"mode": "dynamic", "src": "otherField", "field": "field_11"}})
check("a value read from each row", c == 200 and ROWS[(1, 101)]["Note"] == "Open", (c, out))
fresh(); HIDDEN_ROWS.add((1, 102))
check("one row the person does not see refuses all", many(3, {"field_11": "Picked"})[0] == 404 and not WRITES)
fresh(); BREAK.add((1, 102))
check("a batch the database server refuses changes nothing and is no success", many(3, {"field_11": "Picked"})[0] == 502 and not WRITES and not KEPT)
check("...and leaves no entry in the history", not LOG, LOG)
for status in (504, 502):      # T2715: the result is unknown, so it is read back
    fresh(); LATE.append(status)
    c, out = many(3, {"field_11": "Picked"})
    check("written without an answer (%d): a success with history and Undo" % status, c == 200 and not out["failed"] and len(out["touched"]) == 3 and len(LOG) == 3
          and LOG[0][2] == {"field_11": {"old": "Open", "new": "Picked"}, "__button__": "list"} and out.get("pressId"), (c, out, LOG))
    LATE.clear()
    check("...the Undo works", c == 200 and code(lambda: B.undo(who(), out["pressId"]))[0] == 200 and ROWS[(1, 100)]["Status"] == "Open")      # noqa: B023
    LATE.append(status); c, out = many(3, {"field_11": "Picked"}); c2, _o = code(lambda: B.undo(who(), out["pressId"]))      # noqa: B023
    check("...an Undo without an answer is a success too", c2 == 200 and ROWS[(1, 102)]["Status"] == "Open", (c2, _o))
# T2716: a row that already held the value, and the notices, after a lost answer
fresh(); LATE.append(504)
c, out = many(3, {"field_11": "Picked"}, have={101: {"Status": "Picked"}})
check("a row that already held the value counts as written", c == 200 and not out["failed"] and len(out["touched"]) == 3 and len(LOG) == 3, (c, out, LOG))
fresh(); BREAK.add((1, 102))
c, out = many(3, {"field_11": "Picked"}, have={101: {"Status": "Picked"}})
check("...but not when nothing was written at all", c == 502 and not LOG and not KEPT, (c, out))
held = button_write._held   # a choice is written by its name and stored as its number
two = [(1, {"Status": "Picked"}), (2, {"Status": "Picked"}), (3, {"Status": "Picked"})]
was = {1: {"f": 10}, 2: {"f": 11}, 3: {"f": 12}}
check("...judged by the stored form of a row that did change", held(two, was, {1: {"f": 11}, 2: {"f": 11}, 3: {"f": 12}}, {"Status": "f"}, {1}) == {2})
import backend.notify_assignee as NA
TOLD, real_tell = [], NA.notify_assignment_changes
NA.notify_assignment_changes = lambda tid, rid, was, row, ctx: TOLD.append((rid, was, row["Main part"]))
for status in (None, 504):
    fresh(); TOLD.clear(); LATE.extend([status] if status else [])
    c, out = many(3, {"field_16": [7]}, have={i: {"Main part": []} for i in range(100, 103)})
    check("people newly put on a record hear of it, answer %s" % ("lost" if status else "given"),
          c == 200 and TOLD == [(i, {"Main part": []}, [7]) for i in range(100, 103)], (c, out, TOLD))
NA.notify_assignment_changes = real_tell
fresh(); LATE.append(422)
check("a plain refusal is not asked again", many(3, {"field_11": "Picked"})[0] == 422 and not LOG)
fresh(); UNIQUE.add("Note")
c, out = many(2, {"field_12": "x"})
check("a field with unique values goes row by row, so the second is judged after the first", c == 200 and not CALLS and len(WRITES) == 2, (c, CALLS))
fresh()
c, out = many(3, {"field_11": "Picked"})
ROWS[(1, 101)]["Status"] = "Closed"; WRITES.clear()
check("one of many rows changed since: nothing is undone", code(lambda: B.undo(who(), out["pressId"]))[0] == 409 and not WRITES)

# ── old values go by themselves ──────────────────────────────────────────────
class Cur:
    rowcount, there, sql = 3, True, []
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def execute(self, q, a=()): Cur.sql.append((q, a))
    def fetchone(self): return ["panel.button_presses" if Cur.there else None]


class SweepConn(Cur):
    def cursor(self): return Cur()
    def close(self): pass


B._conn = SweepConn
check("nobody presses: values older than 24 hours go", B.sweep() == 3 and Cur.sql[-1][0].startswith("DELETE FROM panel.button_presses WHERE at <") and Cur.sql[-1][1] == (24,), Cur.sql)
Cur.there, Cur.sql = False, []
check("no press ever: nothing is made or deleted", B.sweep() == 0 and len(Cur.sql) == 1, Cur.sql)
ticks = []


async def nap(_s):
    ticks.append(_s)
    if len(ticks) == 2:
        raise asyncio.CancelledError


def broken():
    raise RuntimeError("no database")


real_sleep, asyncio.sleep, real_sweep, B.sweep = asyncio.sleep, nap, B.sweep, broken
try:
    asyncio.run(B.loop())
except asyncio.CancelledError:
    pass
asyncio.sleep, B.sweep = real_sleep, real_sweep
check("a broken pass does not end the loop", ticks == [B.SWEEP_S] * 2, ticks)
with open(os.path.join(os.path.dirname(B.__file__), "main.py"), encoding="utf-8") as f:
    check("the panel starts it", "asyncio.create_task(button_press.loop())" in f.read())

# ── a form opened by a button ────────────────────────────────────────────────
def widget(fid, **cfg):
    return {"type": "field", "config": {"fieldId": "field_%d" % fid, **cfg}}


FORM = {"formId": "f1", "sections": [{"body": {"widgets": {"a": widget(11), "b": widget(13), "c": widget(12)}}}]}


def right(bid, form=FORM, ctx=None, row=5, table=1, published=True):
    named = {"buttonId": bid, "recordLayout": {"tableId": 1, "layoutId": "L", "widgetId": "s1"}, "context": {"rowId": row}}
    return code(lambda: B.form_right(named, ctx or who(), table, form, 2, published))


fresh()
c, fr = right("form")
check("the fields of the form", c == 200 and code(lambda: fr.require(1, None, ["Status", "Note"]))[0] == 200, fr)
check("a field that is not on the form", code(lambda: fr.require(1, None, ["Status", "Ready"]))[0] == 403)
check("a field of the form the person does not see", code(lambda: fr.require(1, None, ["Secret"]))[0] == 403)
own = {"formId": "f1", "sections": [{"body": {"widgets": {"b": widget(13, locked=True)}}}]}
check("unless the form fills it itself", code(lambda: right("form", own)[1].require(1, None, ["Secret"]))[0] == 200)
old = {"formId": "f1", "sections": [{"body": {"widgets": {"p": {"type": "linked", "config": {"fieldId": "field_14"}}, "x": {"type": "text", "config": {"fieldId": "field_15"}}}}}]}
c, fr = right("form", old)
check("an old widget of the type linked is a field of the form", c == 200 and code(lambda: fr.require(1, None, ["Parts"]))[0] == 200
      and code(lambda: fr.require(1, None, ["Ready"]))[0] == 403, fr)
hid = {"formId": "f1", "sections": [{"body": {"widgets": {"p": {"type": "linked", "config": {"fieldId": "field_13", "locked": True}}}}}]}
check("...the server does not fill it, so a hidden one stays closed", code(lambda: right("form", hid)[1].require(1, None, ["Secret"]))[0] == 403)
check("no button named", B.form_right(None, who(), 1, FORM, 1, True) is None)
check("another form", right("form", {**FORM, "formId": "f2"}) == (200, None))
check("another table", right("form", table=2) == (200, None))
check("a button that opens no form", right("picked") == (200, None))
c, fr = right("wideform")
check("a form button for all roles too", c == 200 and code(lambda: fr.require(1, None, ["Status"]))[0] == 200 and code(lambda: fr.require(1, None, ["Ready"]))[0] == 403, fr)
check("a token", right("form", ctx=who(session={"pat": {"id": 1}})) == (200, None))
check("a form that is not published", right("form", published=False) == (200, None))
HIDDEN_ROWS.add((1, 6))
check("from a record the person does not see", right("form", row=6)[0] == 404)
check("a button of other roles opens nothing", right("others")[0] == 403)

# ── delete through a button with a condition ─────────────────────────────────
put(TP.NS_LIVE, [button("del", {"kind": "delete"}, visibleWhen=READY)])
fresh()
check("delete: shown", code(lambda: B.require_delete_shown(who(), 1, 5, "s1", 1))[0] == 200)
check("delete: hidden for this record", code(lambda: B.require_delete_shown(who(), 1, 6, "s1", 1))[0] == 403)

# ── what a role gains ────────────────────────────────────────────────────────
ALL = button("b", SET, roles=[])
hop = lambda fid: 2 if fid == 14 else None   # noqa: E731
got = R.extra(BUTTONS[8], 1, T, link_target=hop, slots=("role1", "role2"))
check("what a role gains: locked fields here and in the linked table", got == [("role1", 1, 11), ("role1", 2, 21)], got)
got = R.extra(BUTTONS[9], None, T, link_target=hop, form=FORM, slots=("role1",))
check("through a form: not the field it does not see", got == [("role1", 1, 11)], got)
got = R.extra(BUTTONS[2], 1, T, link_target=hop, slots=("role1", "role2"))
check("roles that may edit by hand gain nothing", got == [], got)

# ── the sentence, and who may save ───────────────────────────────────────────
from backend import button_notes as BN, permissions_common as PC, tenant_settings, tenant_context as TC   # noqa: E402

TC.filter_table_ids_in_tenant = lambda ids, ten: [i for i in ids if int(i) in (1, 2)]
_cfg = tenant_settings.load_tenant_roles(T)
_cfg = {**_cfg, "role1": {**_cfg.get("role1", {}), "label": "Stores", "active": True}, "role2": {**_cfg.get("role2", {}), "label": "Office", "active": True}}
tenant_settings.load_tenant_roles = lambda ten: _cfg
said = BN.told([(1, BUTTONS[0])], T)
check("the sentence names button, field and role", said == ['Everybody who sees the button "picked" can change Status with it, although the field is locked for Stores.'], said)
check("no sentence when nobody gains", BN.told([(1, BUTTONS[2])], T) == [])
card = {"layouts": [{"sections": [{"header": {"buttons": [dict(ALL)]}}]}]}
check("a list gives its own table to the button", [h for h, _b in BN.placed({"w": {"shared": {"tableId": "2"}, "views": [{"buttons": [ALL]}]}})] == [2])
check("an unchanged button is no news", BN.news(card, card, 1) == [])
broken = {"layouts": [{"sections": [{"header": {"buttons": [button("odd", {"kind": "setValues", "values": 5}), button("odder", SET, roles=7)]}}]}]}
check("a malformed button gives no sentence and no error", BN.of_save(broken, card, T, 1) == [])
check("...and silences only itself: beside it, or saved before it, a good button still says its sentence",
      len(BN.of_save(card, broken, T, 1) or []) == 1 and len(BN.of_save([broken, card], None, T, 1) or []) == 1)
check("...a good one still does", len(BN.of_save(card, None, T, 1) or []) == 1)
check("...in a proposal too", BN.of_proposal([{"kind": "record_layout.save", "target": {"tableId": 1}, "payload": broken}], {}, T) == [])
got = BN.of_proposal([{"kind": "record_layout.save", "target": {"tableId": 1}, "payload": card}], {}, T)
check("a proposal says it before it is applied", len(got) == 1 and "Status" in got[0], got)
check("nothing about the rule is stored in a button", not hasattr(R, "mark") and "forEveryone" not in json.dumps(card))
wide = {**card, "layouts": [{"sections": [{"header": {"buttons": [dict(BUTTONS[0])]}}]}]}
check("more roles are news, the same roles are not", len(BN.news({"b": [dict(BUTTONS[0], roles=["role1", "role2"])]}, {"b": [BUTTONS[0]]}, 1)) == 1 and BN.news(wide, wide, 1) == [])
check("a person who may not design is not told", code(lambda: A.button_gives({"button": BUTTONS[0], "tableId": 1}, who()))[0] == 403)
designer = {**who(), "designer": True, "user": {"roles": ["role1"], "role": "role1", "designer": True}}
check("whoever may save a button may edit every field by hand", PC.can_design(designer) and "owner" in PC.gate_roles(designer), PC.gate_roles(designer))

for name in ("router_pageconfig.py", "router_recordlayout.py"):
    with open(os.path.join(os.path.dirname(B.__file__), name), encoding="utf-8") as f:
        check("a save asks through of_save: " + name, "button_notes.of_save(" in (src := f.read()) and "button_notes.news(" not in src)

# ── the list before a release: read-only, one readable line per button ────────
import io           # noqa: E402

from backend import dependencies, table_reach   # noqa: E402
from backend import button_list as LIST   # noqa: E402

dependencies.tenant_table_names = lambda ten: {1: "Orders", 2: "Parts"}
dependencies.sidebar_page_map = lambda ten: {"pg": {"section": "Sales", "subsection": "Open orders"}}
table_reach.nav_page_blocked = lambda me, page, **k: page == "shut"
table_reach.reachable_tables = lambda me: OPEN
OPEN = {1, 2}


def store(folder, name, cfg):
    d = folder(T, TP.NS_LIVE)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, name + ".json"), "w", encoding="utf-8") as f:
        json.dump(cfg, f)


def run_list(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        got = LIST.main(list(argv))
    return got, out.getvalue()


put(TP.NS_LIVE, [BUTTONS[0], button("wide", SET, roles=[]), button("off", SET, visibility="hidden"), BUTTONS[2], BUTTONS[8], BUTTONS[9]])
store(TP.record_forms_dir, "1", {"forms": [{**FORM, "name": "Report"}]})
today = {"kind": "setValues", "scope": "selected", "values": {"field_11": {"mode": "dynamic", "src": "today"}}}
store(TP.page_configs_dir, "pg", {"_v": 3, "views": [{"id": "v", "sections": [
    {"id": "h", "header": {"buttons": [button("inheader", {"kind": "form", "tableId": "1", "formId": "f1"})]}, "body": {"layout": [
        {"id": "w", "type": "data", "shared": {"tableId": 1}, "views": [{"type": "list", "typeConfig": {
            "buttons": [button("dated", today)], "cardActions": {"left": {"type": "set"}, "right": None, "buttons": True}}}]}]}}]}]})
files = lambda: {os.path.join(d, f): open(os.path.join(d, f), "rb").read() for d, _s, fs in os.walk(os.environ["PANEL_DATA_DIR"]) for f in fs}   # noqa: E731
held = files()
got, text = run_list(T)
lines = [x for x in text.splitlines() if x.startswith(T + " | ")]
lines = [x for x in text.splitlines() if x.startswith(T + " | ")]
check("the list: workspace, card, button, role name, field, what it writes", got == 0 and lines[2:3] == [
    'tst | card "Card" of Orders | button "picked" | Stores (locked: Orders.Status) | sets Orders.Status = "Picked"'], text)
check("...linked records", any('"linked"' in x and 'sets Orders.Status = "Picked", Parts.State = "done"' in x for x in lines), text)
check("...a form in a page header", any(x.startswith('tst | page "Sales / Open orders" | button "inheader" | Stores')
                                        and 'opens the form "Report" with Orders.Status' in x for x in lines), text)
check("...a day, on the rows of a list", any('"dated"' in x and "sets Orders.Status = today" in x for x in lines), text)
check("...a button for all roles stands in the same list and says so", 'tst | card "Card" of Orders | button "wide", for all roles | Stores (locked: Orders.Status) | sets Orders.Status = "Picked"' in lines, text)
check("...one line for each button", len(lines) == 7, text)
check("...and counts what it leaves out", all(x in text for x in (
    "switched off: 1", "quick actions of cards, not touched by this rule: 1", "buttons read: 9")), text)
check("...and writes nothing", files() == held)
wide_b = button("olda", SET, roles=[])
shut = {"visibleTo": ["role2"]}
sec = lambda sid, hdr, *bs, **more: {"id": sid, "header": {"title": sid, "buttons": list(bs), **hdr}, "body": {"layout": [], **more}}   # noqa: E731
wid = {"id": "w2", "type": "data", "shared": {"tableId": 1}, "views": [{"type": "list", "typeConfig": {"buttons": [dict(wide_b, buttonId="in", label="inblock")]}}]}
for where, cfg, want in (("a page of the menu", {"views": [{"id": "v", "sections": [sec("a", {}, layout=[wid])]}]}, 1),
                         ("a section closed to the role", {"views": [{"id": "v", "sections": [sec("a", shut, layout=[wid])]}]}, 0),
                         ("a block closed to the role", {"views": [{"id": "v", "sections": [sec("a", {}, layout=[{**wid, **shut, "config": shut}])]}]}, 0)):
    store(TP.page_configs_dir, "pg", {"_v": 3, **cfg})
    check("the list, %s: %d line(s)" % (where, want), run_list(T)[1].count('"inblock"') == want, run_list(T)[1])
store(TP.page_configs_dir, "shut", {"_v": 3, "views": [{"id": "v", "sections": [sec("a", {}, layout=[wid])]}]})
check("the list: not for a page the role cannot open", run_list(T)[1].count('"inblock"') == 0)
OPEN.discard(1)
got, text = run_list(T)
check("the list: not for a card the role cannot open", 'card "Card"' not in text and "no such role sees the button" in text, text)
OPEN.add(1)
got, text = run_list(T, "nosuch")
check("a workspace where nothing was read is not an empty list", got == 2 and "NOTHING WAS READ for nosuch" in text, text)
import backend.tenant_manager as TM   # noqa: E402

TM.list_all_tenants = lambda: [{"tenant_id": T}, {"tenant_id": "nosuch"}]
got, text = run_list("--all")
check("--all reads every workspace, and one without buttons is no error", got == 0 and "== tst: " in text and "== nosuch: 0" in text, text)
TM.list_all_tenants = lambda: []
check("--all without any workspace is an error", run_list("--all")[0] == 2)
print("%d passed, %d failed" % (N[0] - len(FAILS), len(FAILS)))
sys.exit(1 if FAILS else 0)
