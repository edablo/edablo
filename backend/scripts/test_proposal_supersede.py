#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_proposal_supersede.py -- T2247: a newer proposal replaces an
# older one. Pins the state machine around `superseded`, what "the same change" means
# (op_key), and the three ways in (explicit, automatic, by hand) on a scripted table.
# The SQL itself was run on a throwaway Postgres 15 (ticket T2247, Verify).
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from backend import ai_proposals as ap  # noqa: E402
from backend import proposal_run  # noqa: E402
from backend import proposal_supersede as ps  # noqa: E402

FAILS = []


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or detail is None else "  -> %r" % (detail,)))
    if not cond:
        FAILS.append(name)


def raises(fn, exc=ValueError):
    try:
        fn()
    except exc:
        return True
    return False


print("[1] state machine")
check("superseded is a status with a row", "superseded" in ap.STATUSES and "superseded" in ap.TRANSITIONS)
check("reachable from proposed ONLY (an apply in flight is T2146's, never superseded)",
      [s for s, t in ap.TRANSITIONS.items() if "superseded" in t] == ["proposed"])
check("terminal", ap.TRANSITIONS["superseded"] == ())
check("no guard of its own: the compare-and-set on status is the whole condition", "superseded" not in ap._GUARD)
check("a superseded row never counts as a dependent",
      not ap.counts_as_dependent("superseded", None, False))
check("the list carries superseded_by", "superseded_by" in ap._LIST_COLS)

print("[2] op_key: the same kind on the same target")
SEC = {"kind": "page.save", "target": {"pageId": "x_real", "baseRev": 4,
                                        "partial": {"kind": "page.section.save", "id": "sec_tab", "path": "a"}},
       "payload": {"views": []}}
SEC_OTHER = {"kind": "page.save", "target": {"pageId": "x_real",
                                              "partial": {"kind": "page.section.save", "id": "sec_det"}},
             "payload": {}}
WHOLE = {"kind": "page.save", "target": {"pageId": "x_real"}, "payload": {}}
FLD = {"kind": "field.create", "target": {"tableId": 938}, "payload": {"name": "Tabliczka - status", "type": "single_select"}}
check("payload and baseRev do not matter (a revision is the same change again)",
      ps.op_key(SEC) == ps.op_key(dict(SEC, payload={"x": 1}, target=dict(SEC["target"], baseRev=9))))
check("another section of the same page is another change", ps.op_key(SEC) != ps.op_key(SEC_OTHER))
check("a whole-page save does not cover a one-section save (in doubt: no)", ps.op_key(SEC) != ps.op_key(WHOLE))
check("removing a section is not saving it",
      ps.op_key(SEC) != ps.op_key(dict(SEC, target=dict(SEC["target"], partial=dict(SEC["target"]["partial"], remove=True)))))
check("field.create: table + name, case-insensitive",
      ps.op_key(FLD) == ps.op_key(dict(FLD, payload={"name": "TABLICZKA - STATUS", "type": "text"})))
check("field.create in another table differs",
      ps.op_key(FLD) != ps.op_key(dict(FLD, target={"tableId": 939})))
check("field.update: field_N and N are one field",
      ps.op_key({"kind": "field.update", "target": {"tableId": 1, "fieldId": "field_7"}, "payload": {}})
      == ps.op_key({"kind": "field.update", "target": {"tableId": "1", "fieldId": 7}, "payload": {}}))
check("row.update: same row AND same set of fields",
      ps.op_key({"kind": "row.update", "target": {"tableId": 1, "rowId": 5}, "payload": {"A": 1}})
      == ps.op_key({"kind": "row.update", "target": {"tableId": 1, "rowId": 5}, "payload": {"A": 2}})
      and ps.op_key({"kind": "row.update", "target": {"tableId": 1, "rowId": 5}, "payload": {"A": 1}})
      != ps.op_key({"kind": "row.update", "target": {"tableId": 1, "rowId": 5}, "payload": {"B": 1}}))
check("row.create: only the identical record",
      ps.op_key({"kind": "row.create", "target": {"tableId": 1}, "payload": {"A": 1}})
      != ps.op_key({"kind": "row.create", "target": {"tableId": 1}, "payload": {"A": 2}}))
check("kinds without an identity have no key",
      ps.op_key({"kind": "template.apply", "target": {}, "payload": {}}) is None
      and ps.op_key({"kind": "automation.node", "target": {"wf_id": 1}, "payload": {}}) is None)
check("T2578 one comment resolved twice is one change, two comments are two",
      ps.op_key({"kind": "comment.resolve", "target": {"tableId": 1, "commentId": 5}, "payload": {"resolved": True}}) == ("comment.resolve", "5")
      and ps.op_key({"kind": "comment.create", "target": {"tableId": 1, "rowId": 2}, "payload": {"body": "x"}}) is None)
def _cm(body, rid=2, who=("a@x",), **p):
    return {"kind": "comment.create", "target": {"tableId": 1, "rowId": rid, "notify": [{"login": w, "name": w} for w in who]}, "payload": dict(p, body=body)}


check("T2578 a reworded comment to the same people on the same record replaces the open card", ps.op_key(_cm("x")) == ps.op_key(_cm("y")) is not None)
check("...another record, person or thread does not", len({ps.op_key(o) for o in (_cm("x"), _cm("x", 3), _cm("x", who=("b@x",)), _cm("x", parent_comment_id=4))}) == 4)
check("every kind the contract accepts is either keyed or deliberately un-keyed",
      set(__import__("backend.proposal", fromlist=["KINDS"]).KINDS)
      == {"row.update", "row.update_many", "row.shift", "row.move", "row.create", "row.duplicate", "row.trash", "comment.create", "comment.resolve", "page.save", "template.apply", "automation.node", "automation.create",
          "table.create", "field.create", "field.update", "page.create", "sidebar.save",
          "record_layout.save", "record_form.save", "field.type_change", "field.delete", "table.delete",
          "field_meta.save", "page.delete", "table_access.save"})

print("[3] covering")
ka, kb = ps.op_key(SEC), ps.op_key(FLD)
check("both ops in one newer proposal", ps.covering([ka, kb], [("n", {ka, kb})]) == ["n"])
check("split across two", ps.covering([ka, kb], [("p4", {ka}), ("p5", {kb})]) == ["p4", "p5"])
check("one op missing -> not covered", ps.covering([ka, kb], [("p7", {ka})]) is None)
check("an op without a key makes the proposal un-coverable", ps.covering([ka, None], [("n", {ka})]) is None)
check("no ops -> nothing to cover", ps.covering([], [("n", {ka})]) is None)
check("a pool member that shares nothing is not named",
      ps.covering([ka], [("x", {kb}), ("n", {ka})]) == ["n"])

print("[4] supersedes: shape")
check("None -> []", ps.validate_ids(None) == [])
check("duplicates dropped, order kept",
      ps.validate_ids(["prp_aaaaaaaaaaaa", "prp_bbbbbbbbbbbb", "prp_aaaaaaaaaaaa"]) == ["prp_aaaaaaaaaaaa", "prp_bbbbbbbbbbbb"])
check("not a list refused", raises(lambda: ps.validate_ids("prp_aaaaaaaaaaaa")))
check("not an id refused", raises(lambda: ps.validate_ids(["42"])))
check("more than the ceiling refused",
      raises(lambda: ps.validate_ids(["prp_%012x" % i for i in range(ps.MAX_SUPERSEDES + 1)])))


# ── a scripted table: just enough SQL for close_on_create ────────────────────
class Table:
    def __init__(self):
        self.rows = []   # dicts in creation order
        self.res = []

    def add(self, pid, ops, token="T", login="a@x", status="proposed"):
        self.rows.append({"id": pid, "status": status, "token_id": token, "created_by": login,
                          "proposal": {"ops": ops}, "superseded_by": None})
        return pid

    def row(self, pid):
        return next(r for r in self.rows if r["id"] == pid)

    def execute(self, sql, args=()):
        sql = " ".join(sql.split())
        if sql.startswith("SELECT pg_advisory_xact_lock"):
            self.res = [(None,)]
        elif sql.startswith("SELECT id, status, token_id, created_by"):
            self.res = [(r["id"], r["status"], r["token_id"], r["created_by"])
                        for r in self.rows if r["id"] in args[1]]
        elif sql.startswith("SELECT id, status, proposal"):
            _, token, new_id, statuses = args
            self.res = [(r["id"], r["status"], r["proposal"]) for r in self.rows
                        if r["token_id"] == token and r["id"] != new_id and r["status"] in statuses]
        elif sql.startswith("UPDATE"):
            assert "status='proposed'" in sql and "status='superseded'" in sql, sql
            login, by, _, pid = args
            r = self.row(pid)
            if r["status"] == "proposed":
                r.update(status="superseded", superseded_by=__import__("json").loads(by), status_by=login)
                self.res = [(pid,)]
            else:
                self.res = []
        else:
            raise AssertionError("unexpected SQL: " + sql)

    def fetchone(self):
        return self.res[0] if self.res else None

    def fetchall(self):
        return list(self.res)

    def propose(self, pid, ops, token="T", login="a@x", supersedes=()):
        self.add(pid, ops, token, login)
        return ps.close_on_create(self, tenant_id="sandbox", new_id=pid, proposal={"ops": ops},
                                  token_id=token, created_by=login, explicit=supersedes)


OP_A, OP_B = SEC, FLD

print("[5] explicit: supersedes=[...] (Verify 1)")
t = Table()
t.propose("p1", [OP_A, OP_B])
out = t.propose("p2", [SEC_OTHER], supersedes=["p1"])
check("P1 closed by P2 although P2 covers none of it (the issuer said so)",
      out["superseded"] == ["p1"] and t.row("p1")["status"] == "superseded"
      and t.row("p1")["superseded_by"] == ["p2"], out)
t = Table()
t.propose("p1", [OP_A], token="T")
out = t.propose("p2", [OP_B], token="U", login="b@x", supersedes=["p1", "p_none"])
check("another token's proposal is NOT closed, and the answer says why",
      out["superseded"] == [] and t.row("p1")["status"] == "proposed"
      and [x["id"] for x in out["notSuperseded"]] == ["p1", "p_none"]
      and "another connector" in out["notSuperseded"][0]["reason"], out)
t = Table()
t.add("p1", [OP_A], status="applied")
out = t.propose("p2", [OP_B], supersedes=["p1"])
check("an applied proposal is not superseded (only a waiting one)",
      out["superseded"] == [] and "applied" in out["notSuperseded"][0]["reason"]
      and t.row("p1")["status"] == "applied", out)
t = Table()
t.add("p1", [OP_A], token=None, login="h@x")
out = ps.close_on_create(t, tenant_id="s", new_id="p2", proposal={"ops": [OP_B]}, token_id=None,
                         created_by="h@x", explicit=["p1"])
check("panel/assistant: the same LOGIN closes its own", out["superseded"] == ["p1"], out)
t = Table()
t.add("p1", [OP_A], token=None, login="h@x")
out = ps.close_on_create(t, tenant_id="s", new_id="p2", proposal={"ops": [OP_B]}, token_id=None,
                         created_by="other@x", explicit=["p1"])
check("panel/assistant: another login does not", out["superseded"] == [] and t.row("p1")["status"] == "proposed", out)
t = Table()
t.add("p1", [OP_A], token=None, login="a@x")
out = t.propose("p2", [OP_B], token="T", login="a@x", supersedes=["p1"])
check("a token does not close a token-less row of the same login", out["superseded"] == [], out)

print("[6] automatic: same token, fully covered (Verify 2-4)")
t = Table()
t.propose("p3", [OP_A, OP_B])
o4 = t.propose("p4", [OP_A])
check("after P4 (half) P3 still waits", o4["superseded"] == [] and t.row("p3")["status"] == "proposed", o4)
o5 = t.propose("p5", [OP_B])
check("after P5 (the other half) P3 is superseded by both",
      o5["superseded"] == ["p3"] and t.row("p3")["superseded_by"] == ["p4", "p5"], (o5, t.row("p3")))
check("P4 and P5 themselves still wait", t.row("p4")["status"] == t.row("p5")["status"] == "proposed")
t = Table()
t.propose("p3", [OP_A, OP_B])
t.propose("p4", [OP_A])
t.row("p4")["status"] = "applied"
o5 = t.propose("p5", [OP_B])
check("the measured case: the first half already APPLIED, the second arrives -> closed",
      o5["superseded"] == ["p3"], o5)
t = Table()
t.propose("p6", [OP_A, OP_B])
o7 = t.propose("p7", [OP_A])
check("partial overlap closes nothing (Verify 3)", o7["superseded"] == [] and t.row("p6")["status"] == "proposed")
t = Table()
t.propose("p8", [OP_A], token="T")
o9 = t.propose("p9", [OP_A], token="U", login="b@x")
check("another token covering it closes nothing (Verify 4)",
      o9["superseded"] == [] and t.row("p8")["status"] == "proposed")
t = Table()
t.propose("p1", [OP_A, {"kind": "template.apply", "target": {}, "payload": {}}])
o2 = t.propose("p2", [OP_A, {"kind": "template.apply", "target": {}, "payload": {}}])
check("an op without a key is never auto-covered", o2["superseded"] == [], o2)
t = Table()
t.propose("r1", [OP_A])
t.propose("r2", [OP_A])
o3 = t.propose("r3", [OP_A])
check("three revisions: each older one ends superseded by the NEWEST carrier, not by a closed one",
      t.row("r1")["status"] == "superseded" and t.row("r1")["superseded_by"] == ["r2"]
      and o3["superseded"] == ["r2"] and t.row("r2")["superseded_by"] == ["r3"], [t.row(x) for x in ("r1", "r2")])
t = Table()
t.add("old", [OP_A], status="rejected")
o = t.propose("new", [OP_A])
check("a rejected / undone row is left alone", o["superseded"] == [] and t.row("old")["status"] == "rejected")
t = Table()
t.add("p1", [OP_A], token=None, login="a@x")
o = ps.close_on_create(t, tenant_id="s", new_id="p2", proposal={"ops": [OP_A]}, token_id=None,
                       created_by="a@x", explicit=[])
check("no automatic close without a token (panel/assistant close only by name)", o["superseded"] == [], o)
t = Table()
t.propose("a1", [OP_A])
t.propose("b1", [OP_B])
o = t.propose("c1", [OP_A], supersedes=["b1"])
check("explicit and automatic in one call", sorted(o["superseded"]) == ["a1", "b1"], o)

print("[7] the route (Verify 5 and the hand-made close)")
try:
    from fastapi import HTTPException
    from backend import router_ai_builder as rab
except Exception as e:  # pragma: no cover
    from backend.scripts.skip_policy import skip_import
    skip_import("test_proposal_supersede", e)

HUMAN = {"session": {"login": "h@x"}, "tenant_id": "sandbox", "role": "owner"}
TOK_B = {"session": {"login": "b@x", "pat": "patB"}, "tenant_id": "sandbox", "role": "owner"}
STORE = {"prp_aaaaaaaaaaaa": {"id": "prp_aaaaaaaaaaaa", "token_id": "patA", "status": "proposed", "risk": "low"},
         "prp_bbbbbbbbbbbb": {"id": "prp_bbbbbbbbbbbb", "token_id": "patA", "status": "applied", "risk": "low"}}
moved = []
rab._require = lambda current: current
rab._require_row = lambda current, pid: STORE.get(pid)
rab.ai_proposals.get = lambda tid, pid: STORE.get(pid)
rab._audit = lambda *a, **k: None
rab.sse_manager.push_tenant_event = lambda *a, **k: None


def _fake_transition(tid, pid, to, **kw):
    moved.append((pid, to, kw.get("superseded_by")))
    return dict(STORE[pid], status=to)


rab.ai_proposals.transition = _fake_transition


def code(fn):
    try:
        fn()
    except HTTPException as e:
        return e.status_code
    return 200


A, B = "prp_aaaaaaaaaaaa", "prp_bbbbbbbbbbbb"
check("a designer closes it by hand, naming what replaced it",
      code(lambda: rab.set_status(A, {"to": "superseded", "superseded_by": [B]}, HUMAN)) == 200
      and moved[-1] == (A, "superseded", [B]), moved)
check("...or naming nothing (the changes are in place by other means)",
      code(lambda: rab.set_status(A, {"to": "superseded"}, HUMAN)) == 200 and moved[-1] == (A, "superseded", []))
n = len(moved)
check("cannot supersede itself -> 400",
      code(lambda: rab.set_status(A, {"to": "superseded", "superseded_by": [A]}, HUMAN)) == 400)
check("an unknown superseding id -> 400",
      code(lambda: rab.set_status(A, {"to": "superseded", "superseded_by": ["prp_cccccccccccc"]}, HUMAN)) == 400)
check("a foreign token cannot close it -> 403 (T2098 holds for the new status)",
      code(lambda: rab.set_status(A, {"to": "superseded"}, TOK_B)) == 403)
check("nothing moved by the refused calls", len(moved) == n)
check("applying a superseded proposal is refused in words (-> 409 in the route)",
      "superseded" in proposal_run.refusal(A, "applying", ["proposed", "failed"], ("superseded", None, "x", False, 0), False))

print()
if FAILS:
    print("%d FAILED" % len(FAILS))
    sys.exit(1)
print("proposal supersede OK")
