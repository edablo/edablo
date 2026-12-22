#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_proposal_freshness.py -- T2259: can a waiting proposal still
# be applied? Pins the verdict per op kind (done / applicable / conflict / unknown),
# the combination rules, and the sweep (only DONE closes, as `system`, a failed
# compare-and-set is skipped) on a scripted structure -- no database, no files.
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from backend import ai_proposals as ap  # noqa: E402
from backend import proposal_freshness as pf  # noqa: E402

FAILS = []


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or detail is None else "  -> %r" % (detail,)))
    if not cond:
        FAILS.append(name)


class Fake:
    """Table 10 live with fields 1 'Name' (text) and 2 'Status' (single select);
    table 11 gone; table 12 another tenant's. Page p1 in the menu, p2 not, p3 absent."""

    def __init__(self, fail=False):
        self.fail = fail
        self.tables = {10: "live", 11: "gone", 12: "foreign"}
        self.flds = {10: {1: {"name": "Name", "model": "textfield", "description": None},
                          2: {"name": "Status", "model": "singleselectfield", "description": "s"}}}
        self.meta = {(10, 2): {"unique": True}}
        self.pages = {"p1": True, "p2": False}
        self.configs = {}

    def _f(self):
        if self.fail:
            raise pf.ReadError("pool exhausted")

    def table(self, tid):
        self._f()
        return self.tables.get(tid, "gone")

    def table_names(self):
        self._f()
        return {"orders"}

    def fields(self, tid):
        self._f()
        return self.flds.get(tid, {})

    def link_table(self, fid):
        return 10

    def field_meta(self, tid, fid):
        self._f()
        return self.meta.get((tid, fid), {})

    def page_exists(self, pid):
        self._f()
        return pid in self.pages

    def page_in_draft_menu(self, pid):
        return bool(self.pages.get(pid))

    def config(self, kind, target):
        self._f()
        key = (kind, str(target.get("pageId") or target.get("tableId") or ""))
        cfg = self.configs.get(key)
        return (cfg, cfg.get("_rev")) if cfg is not None else (None, None)


def op(kind, target, payload=None, **kw):
    return dict(kind=kind, target=target, payload=payload if payload is not None else {}, **kw)


def st(o, s=None):
    return pf.assess_op(o, s or Fake())["state"]


D, A, C, U = pf.DONE, pf.APPLICABLE, pf.CONFLICT, pf.UNKNOWN

print("[1] field.create")
check("a new name is applicable", st(op("field.create", {"tableId": 10}, {"name": "t-stale X", "type": "text"})) == A)
check("the same name and type is done",
      st(op("field.create", {"tableId": 10}, {"name": "Name", "type": "text"})) == D)
check("the same name, another type is a conflict",
      st(op("field.create", {"tableId": 10}, {"name": "Name", "type": "long_text"})) == C)
check("the same name in another letter case is a conflict",
      st(op("field.create", {"tableId": 10}, {"name": "name", "type": "text"})) == C)
check("in a table that is gone: conflict", st(op("field.create", {"tableId": 11}, {"name": "x", "type": "text"})) == C)
check("in another tenant's table: unknown, never a verdict",
      st(op("field.create", {"tableId": 12}, {"name": "x", "type": "text"})) == U)
check("a table made by this proposal ($ref): unknown",
      st(op("field.create", {"tableId": "$t0"}, {"name": "x", "type": "text"})) == U)
check("type model mapping (single_select -> singleselectfield)",
      st(op("field.create", {"tableId": 10}, {"name": "Status", "type": "single_select"})) == D)
check("a link to another table than the existing field's: conflict",
      st(op("field.create", {"tableId": 10}, {"name": "Name", "type": "text", "link_row_table_id": 99})) == C)

print("[2] field.update / type_change / meta")
check("update of a missing field: conflict", st(op("field.update", {"tableId": 10, "fieldId": 9}, {"name": "Y"})) == C)
check("rename to what it is called: done", st(op("field.update", {"tableId": 10, "fieldId": "field_1"}, {"name": "Name"})) == D)
check("rename to a free name: applicable", st(op("field.update", {"tableId": 10, "fieldId": 1}, {"name": "Title"})) == A)
check("rename onto another field's name: conflict",
      st(op("field.update", {"tableId": 10, "fieldId": 1}, {"name": "Status"})) == C)
check("select options are never judged done (cannot compare): applicable",
      st(op("field.update", {"tableId": 10, "fieldId": 2}, {"select_options": []})) == A)
check("type change to the type it has, nothing else: done",
      st(op("field.type_change", {"tableId": 10, "fieldId": 1}, {"type": "text"})) == D)
check("type change to its type with options: unknown (not compared)",
      st(op("field.type_change", {"tableId": 10, "fieldId": 2}, {"type": "single_select", "select_options": []})) == U)
check("type change to another type: applicable",
      st(op("field.type_change", {"tableId": 10, "fieldId": 1}, {"type": "long_text"})) == A)
check("field_meta already in place: done", st(op("field_meta.save", {"tableId": 10, "fieldId": 2}, {"unique": True})) == D)
check("field_meta removing a key that is there: applicable",
      st(op("field_meta.save", {"tableId": 10, "fieldId": 2}, {"unique": None})) == A)
check("field_meta removing a key that is absent: done",
      st(op("field_meta.save", {"tableId": 10, "fieldId": 1}, {"unique": None})) == D)

print("[3] deletes")
check("field.delete of an existing field: applicable", st(op("field.delete", {"tableId": 10, "fieldId": 1})) == A)
check("field.delete of a field that is gone: done", st(op("field.delete", {"tableId": 10, "fieldId": 9})) == D)
check("field.delete in a table that is gone: done", st(op("field.delete", {"tableId": 11, "fieldId": 9})) == D)
check("field.delete in another tenant's table: unknown", st(op("field.delete", {"tableId": 12, "fieldId": 9})) == U)
check("table.delete of a gone table: done", st(op("table.delete", {"tableId": 11})) == D)
check("table.delete of a live table: applicable", st(op("table.delete", {"tableId": 10})) == A)
check("page.delete of a page in the menu: applicable", st(op("page.delete", {"pageId": "p1"})) == A)
check("page.delete of a page out of the menu: done", st(op("page.delete", {"pageId": "p2"})) == D)
check("page.delete of a page that is gone: done", st(op("page.delete", {"pageId": "p3"})) == D)
check("table.create of an existing name: conflict", st(op("table.create", {}, {"name": "Orders"})) == C)
check("table.create of a new name: applicable", st(op("table.create", {}, {"name": "Invoices"})) == A)

print("[4] whole-config saves (record card / page)")
SEC_A = {"id": "s1", "title": "A"}
SEC_B = {"id": "s1", "title": "B"}


def card(sec, rev):
    return {"_rev": rev, "layouts": [{"id": "l1", "sections": [sec, {"id": "s2", "title": "other"}]}]}


def card_op(sec, base, remove=False):
    return op("record_layout.save", {"tableId": 10, "baseRev": base,
                                      "partial": {"kind": "record_layout.section.save", "id": "s1", "remove": remove}},
              card(sec, base))


s = Fake()
s.configs[("record_layout.save", "10")] = card(SEC_B, 5)
check("same revision, different section: applicable", st(card_op(SEC_A, 5), s) == A)
check("newer revision, the section differs: conflict", st(card_op(SEC_A, 4), s) == C)
v = pf.assess_op(card_op(SEC_A, 4), s)
check("the conflict names the revisions", "revision 4, now 5" in v["reason"], v)
check("newer revision, the section already equals the proposal: done", st(card_op(SEC_B, 4), s) == D)
s2 = Fake()
s2.configs[("record_layout.save", "10")] = {"_rev": 7, "layouts": [{"id": "l1", "sections": [{"id": "s2"}]}]}
check("remove of a section no longer there: done", st(card_op(SEC_A, 4, remove=True), s2) == D)
check("remove of a section still there, revision moved: conflict", st(card_op(SEC_A, 4, remove=True), s) == C)
check("revision moved, the section is gone and the proposal edits it: conflict", st(card_op(SEC_A, 4), s2) == C)
check("the volatile _rev never makes two configs differ", pf._same({"a": 1, "_rev": 2}, {"a": 1, "_rev": 9}))
whole = op("page.save", {"pageId": "p1", "baseRev": 3}, {"title": "X", "views": []})
s3 = Fake()
s3.configs[("page.save", "p1")] = {"_rev": 3, "title": "Y", "views": []}
check("page.save, same revision: applicable", st(whole, s3) == A)
s3.configs[("page.save", "p1")] = {"_rev": 4, "title": "Y", "views": []}
check("page.save, revision moved: conflict", st(whole, s3) == C)
s3.configs[("page.save", "p1")] = {"_rev": 4, "title": "X", "views": []}
check("page.save, content already there: done", st(whole, s3) == D)
check("page.save of a page that is gone: conflict", st(op("page.save", {"pageId": "p3"}, {"a": 1})) == C)
check("page.create of a page that exists with other content: conflict",
      st(op("page.create", {"pageId": "p1"}, {"title": "Z"}), s3) == C)
check("page.create of a new page: applicable", st(op("page.create", {"pageId": "p9"}, {"title": "Z"})) == A)

print("[5] caution: a failed read is never 'gone'")
bad = Fake(fail=True)
check("field.delete with the database down: unknown", st(op("field.delete", {"tableId": 10, "fieldId": 9}), bad) == U)
check("page.delete with the read failing: unknown", st(op("page.delete", {"pageId": "p3"}), bad) == U)
check("an unknown kind: unknown", st(op("template.apply", {"templateId": "x"})) == U)
check("a non-dict op: unknown", pf.assess_op("x", Fake())["state"] == U)

print("[6] the proposal's combined verdict")


def whole_state(*ops):
    return pf.assess({"ops": list(ops)}, Fake())


DONE_OP = op("field.create", {"tableId": 10}, {"name": "Name", "type": "text"})
NEW_OP = op("field.create", {"tableId": 10}, {"name": "New", "type": "text"})
check("every op done: done", whole_state(DONE_OP, op("field.delete", {"tableId": 10, "fieldId": 9}))["state"] == D)
check("a done CREATE next to a new one: conflict (the apply would stop half-way)",
      whole_state(DONE_OP, NEW_OP)["state"] == C)
check("a done rename next to a new field: applicable (re-running a rename is harmless)",
      whole_state(op("field.update", {"tableId": 10, "fieldId": 1}, {"name": "Name"}), NEW_OP)["state"] == A)
check("a conflict anywhere: conflict", whole_state(NEW_OP, op("field.update", {"tableId": 10, "fieldId": 9}, {}))["state"] == C)
check("unknown next to applicable: unknown (stays in Waiting)",
      whole_state(NEW_OP, op("template.apply", {}))["state"] == U)
check("no ops: unknown, never done", pf.assess({"ops": []}, Fake())["state"] == U)
check("conflict carries its reason", whole_state(NEW_OP, op("field.update", {"tableId": 10, "fieldId": 9}, {}))
      ["reasons"] == ["field 9 no longer exists"])

print("[7] sweep")
calls = []


def move(tid, pid, to, **kw):
    calls.append((pid, to, kw.get("by"), kw.get("reason"), kw.get("superseded_by")))
    if pid == "prp_race":
        raise ap.TransitionError("it moved")
    return {}


rows = [{"id": "prp_done", "proposal": {"ops": [DONE_OP]}},
        {"id": "prp_new", "proposal": {"ops": [NEW_OP]}},
        {"id": "prp_race", "proposal": {"ops": [DONE_OP]}},
        {"id": "prp_bad", "proposal": {"ops": [DONE_OP, NEW_OP]}}]
verdicts, closed = pf.sweep("sandbox", rows=rows, structure=Fake(), transition=move)
check("only the done row is closed", closed == ["prp_done"], closed)
check("closed as superseded by system, with the reason, by nobody's proposal",
      calls[0] == ("prp_done", "superseded", "system", pf.DONE_REASON, []), calls[0])
check("a row that moved meanwhile is skipped, not reported", "prp_race" not in verdicts and "prp_race" not in closed)
check("the others carry their verdict",
      verdicts.get("prp_new", {}).get("state") == A and verdicts.get("prp_bad", {}).get("state") == C, verdicts)
check("conflict and applicable rows are never moved", [c[0] for c in calls] == ["prp_done", "prp_race"])
calls.clear()
verdicts, closed = pf.sweep("sandbox", rows=rows[:1], structure=Fake(fail=True), transition=move)
check("with the structure unreadable nothing is closed", closed == [] and calls == [] and
      verdicts["prp_done"]["state"] == U)

print("[8] store: the reason of a system close is kept")
src = open(os.path.join(os.path.dirname(__file__), "..", "ai_proposals.py")).read()
check("transition writes reject_reason for superseded when given",
      'if to == "superseded":' in src and "T2259: a system close says why" in src)

print("[9] listing: Waiting, Needs attention, All")
STORE = [{"id": "prp_ok", "status": "proposed", "created_at": "3"},
         {"id": "prp_cf", "status": "proposed", "created_at": "2"},
         {"id": "prp_fail", "status": "failed", "created_at": "1"}]


def fake_list(tid, status=None, source=None, token_id=None, limit=50):
    if status == ap.ATTENTION:
        return [dict(r) for r in STORE if r["status"] in ap.ATTENTION_STATUSES]
    return [dict(r) for r in STORE if status is None or r["status"] == status]


VERD = {"prp_ok": {"state": A, "reasons": []}, "prp_cf": {"state": C, "reasons": ["field 9 no longer exists"]}}
real_list, real_sweep = ap.list_for, pf.safe_sweep
ap.list_for = fake_list
pf.safe_sweep = lambda tid, rows=None, on_closed=None: (dict(VERD), [])
try:
    w = pf.listing("sandbox", "proposed", None, None, 50)
    check("Waiting: the applicable row only, tagged", [r["id"] for r in w] == ["prp_ok"] and w[0]["freshness"]["state"] == A, w)
    att = pf.listing("sandbox", "attention", None, None, 50)
    check("Needs attention: failed + the waiting row in conflict, newest first",
          [r["id"] for r in att] == ["prp_cf", "prp_fail"], att)
    check("the conflict row carries its reason", att[0]["freshness"]["reasons"] == ["field 9 no longer exists"])
    allr = pf.listing("sandbox", "", None, None, 50)
    check("All: every row, waiting ones tagged", len(allr) == 3 and "freshness" in allr[1] and "freshness" not in allr[2])
    pf.safe_sweep = lambda *a, **k: (_ for _ in ()).throw(AssertionError("history must not be checked"))
    check("history (applied) is not checked", pf.listing("sandbox", "applied", None, None, 50) == [])
finally:
    ap.list_for, pf.safe_sweep = real_list, real_sweep

if FAILS:
    print("\n%d FAILED: %s" % (len(FAILS), ", ".join(FAILS)))
    sys.exit(1)
print("\nproposal freshness OK")
