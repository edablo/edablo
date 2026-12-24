#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_ai_proposals.py -- T2072: the proposal store's pure parts.
# The SQL compare-and-set is measured live (ticket Verify 4-5); this pins the
# state machine, the inverse-op contract shared with the panel (T2073) and the
# page_ids the panel's "changed by AI" strip reads.
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from backend import ai_proposals as ap  # noqa: E402

FAILS = []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        FAILS.append(name)


def raises(fn, exc=ValueError):
    try:
        fn()
    except exc:
        return True
    return False


print("[1] state machine")
check("every status has a row", set(ap.TRANSITIONS) == set(ap.STATUSES))
check("applying is the only way into applied",
      [s for s, t in ap.TRANSITIONS.items() if "applied" in t] == ["applying"])
check("proposed cannot jump to applied (the lock is mandatory)",
      "applied" not in ap.TRANSITIONS["proposed"])
check("undo from applied, and from failed (T2146: only with stored inverses -- test_ai_proposals_failed.py)",
      [s for s, t in ap.TRANSITIONS.items() if "undone" in t] == ["applied", "failed"])
check("terminal states are terminal",
      all(not ap.TRANSITIONS[s] for s in ("undone", "rejected")))
check("T2146: failed is no longer a dead end -- undo what was recorded, or apply again when nothing was",
      set(ap.TRANSITIONS["failed"]) == {"applying", "undone"})
check("T2146: both ways out of failed are conditional in the compare-and-set",
      set(ap._GUARD) == {"applying", "undone"})
check("an applied proposal cannot be rejected", "rejected" not in ap.TRANSITIONS["applied"])
check("T2102: applied -> failed exists for the cascade (objects removed by another undo)",
      "failed" in ap.TRANSITIONS["applied"])

print("[1b] T2102: dependents -- what a proposal created vs what a later one touches")
created = ap.created_objects([
    {"kind": "table.delete_if_seed", "tableId": 1350, "seeded": 2, "fields": [1, 2]},
    {"kind": "field.delete_if_empty", "tableId": 10, "fieldId": "field_77"},
    {"kind": "page.delete_orphan", "pageId": "x_zgl"},
    {"kind": "sidebar.restore", "before": {}, "rev": 1},
])
check("created: tables/fields/pages from the delete inverses only",
      created == {"tables": {"1350"}, "fields": {"77"}, "pages": {"x_zgl"}})
p2 = {"ops": [{"kind": "field.create", "target": {"tableId": 1350}, "payload": {}}]}
p3 = {"ops": [{"kind": "page.save", "target": {"pageId": "x_zgl"}, "payload": {}}]}
p4 = {"ops": [{"kind": "field.update", "target": {"tableId": 10, "fieldId": "field_77"}, "payload": {}}]}
p5 = {"ops": [{"kind": "field.create", "target": {"tableId": 20}, "payload": {}},
              {"kind": "page.save", "target": {"pageId": "home"}, "payload": {}}]}
check("a later field.create in the created table depends", ap.depends_on(created, p2))
check("a later page.save on the created page depends", ap.depends_on(created, p3))
check("a later field.update of the created field depends (field_N spelling)", ap.depends_on(created, p4))
check("a proposal touching other objects does not", not ap.depends_on(created, p5))
check("a proposal that created nothing has no dependents",
      not ap.depends_on(ap.created_objects([{"kind": "sidebar.restore"}]), p2))

print("[2] inverse ops contract (shared with state/proposalApply.js, T2073)")
check("the twenty kinds (T2580 row.move_back, T2579 row.patch_many, T2578 two of comments, T2577 row.restore, T2562 table_access.restore, nine of T2073 + three high-risk restores of T2113 + field_meta.restore of T2116"
      " + page.restore_menu of T2228)",
      set(ap.INVERSE_KINDS) == {
    "row.delete", "row.patch", "row.patch_many", "row.move_back", "row.restore", "table.delete_if_seed", "field.delete_if_empty", "field.patch",
    "page.delete_orphan", "page.restore", "sidebar.restore", "collection.restore",
    "field.restore_type", "field.restore_trashed", "table.restore_trashed", "field_meta.restore",
    "page.restore_menu", "table_access.restore", "comment.delete", "comment.set_resolved"})
# T2116: the panel's list and this one are the same set -- a kind the client
# produces and the server refuses would make every such apply fail at `applied`.
import re as _re  # noqa: E402
# T2146: the list moved with the read-only half to state/proposalProbe.js
# (proposalApply.js re-exports it); the file that DECLARES it is the one read.
_js = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "frontend/src/state/proposalProbe.js"), encoding="utf-8").read()
_m = _re.search(r"export const INVERSE_KINDS = \[(.*?)\];", _js, _re.S)
check("INVERSE_KINDS == state/proposalProbe.js INVERSE_KINDS",
      _m is not None and set(_re.findall(r"'([a-z_.]+)'", _m.group(1))) == set(ap.INVERSE_KINDS))
check("T2113: the restores create nothing (undoing a delete is not 'creating' for dependents)",
      ap.created_objects([{"kind": "field.restore_trashed", "tableId": 1, "fieldId": 2},
                          {"kind": "table.restore_trashed", "tableId": 1}]) ==
      {"tables": set(), "fields": set(), "pages": set()})
check("a list of known kinds passes",
      ap.validate_inverse_ops([{"kind": "page.restore", "pageId": "x", "before": {}, "rev": 3}]))
check("empty list passes (nothing to undo is a legal answer)", ap.validate_inverse_ops([]) == [])
check("unknown kind refused", raises(lambda: ap.validate_inverse_ops([{"kind": "table.drop"}])))
check("not a list refused", raises(lambda: ap.validate_inverse_ops({"kind": "row.delete"})))
check("applied without inverse_ops refused before any SQL",
      raises(lambda: ap.transition("t", "prp_0", "applied", by="x")))
check("unknown status refused before any SQL",
      raises(lambda: ap.transition("t", "prp_0", "published", by="x")))

print("[3] page_ids")
prop = {"ops": [
    {"kind": "table.create", "target": {"new": True}},
    {"kind": "page.create", "target": {"pageId": "x_orders"}},
    {"kind": "page.save", "target": {"pageId": "home"}},
    {"kind": "page.save", "target": {"pageId": "x_orders"}},
    {"kind": "sidebar.save", "target": {"menu": True}}]}
check("page.save/page.create targets, in order, unique", ap.page_ids_of(prop) == ["x_orders", "home"])
check("id shape matches the token allowlist", len(ap.new_id()) == 16 and ap.new_id().startswith("prp_"))

print("[4] whole-config writes are pinned to the revision the human reviews (T2073 finding)")
try:
    from backend import router_ai_builder as rab
except Exception as e:  # pragma: no cover
    from backend.scripts.skip_policy import skip_import
    skip_import("test_ai_proposals", e)
revs = {("page.save", "home"): 7, ("sidebar.save", None): 32, ("record_layout.save", 12): None}
rab._current_rev = lambda kind, t, tenant: revs.get((kind, t.get("pageId") or t.get("tableId")))
norm = {"ops": [
    {"kind": "page.save", "target": {"pageId": "home"}},
    {"kind": "sidebar.save", "target": {"menu": True}},
    {"kind": "record_layout.save", "target": {"tableId": 12}},
    {"kind": "page.save", "target": {"pageId": "home", "baseRev": 3}},
    {"kind": "table.create", "target": {"new": True}}]}
rab._stamp_base_revs(norm, "sandbox")
t = [op["target"] for op in norm["ops"]]
check("page.save pinned to the stored rev", t[0].get("baseRev") == 7)
check("sidebar.save pinned", t[1].get("baseRev") == 32)
check("no stored rev -> left unpinned (guard's 'cannot prove stale')", "baseRev" not in t[2])
check("an issuer's own baseRev wins", t[3]["baseRev"] == 3)
check("non-config kinds untouched", t[4] == {"new": True})

print("[5] T2098: a token moves only the proposals it created")
from fastapi import HTTPException  # noqa: E402

TOK_A = {"session": {"login": "a@x", "pat": "patA"}, "tenant_id": "sandbox", "role": "owner"}
TOK_B = {"session": {"login": "b@x", "pat": "patB"}, "tenant_id": "sandbox", "role": "owner"}
HUMAN = {"session": {"login": "h@x"}, "tenant_id": "sandbox", "role": "owner"}
STORE = {"prp_aaaaaaaaaaaa": {"id": "prp_aaaaaaaaaaaa", "token_id": "patA", "status": "applied", "risk": "low"},
         "prp_pppppppppppp": {"id": "prp_pppppppppppp", "token_id": None, "status": "proposed", "risk": "low"}}
moved = []
rab._require = lambda current: current
ap.get = lambda tid, pid: STORE.get(pid)
rab.ai_proposals.get = ap.get
rab._count_usage = lambda current, what: None
rab._audit = lambda *a, **k: None


def _fake_transition(tid, pid, to, **kw):
    moved.append((pid, to))
    return dict(STORE[pid], status=to)


rab.ai_proposals.transition = _fake_transition


def code(fn):
    try:
        fn()
    except HTTPException as e:
        return e.status_code
    return 200


check("token_may_drive: cookie drives any", ap.token_may_drive({"token_id": "patA"}, None))
check("token_may_drive: own token", ap.token_may_drive({"token_id": "patA"}, "patA"))
check("token_may_drive: other token refused", not ap.token_may_drive({"token_id": "patA"}, "patB"))
check("token_may_drive: panel row refused for any token", not ap.token_may_drive({"token_id": None}, "patA"))
check("token B undo of A's proposal -> 403",
      code(lambda: rab.set_status("prp_aaaaaaaaaaaa", {"to": "undone"}, TOK_B)) == 403)
check("token B apply of A's proposal -> 403 (before confirm/risk)",
      code(lambda: rab.set_status("prp_aaaaaaaaaaaa", {"to": "applying", "confirm": True}, TOK_B)) == 403)
check("token A undo of a PANEL proposal -> 403",
      code(lambda: rab.set_status("prp_pppppppppppp", {"to": "rejected"}, TOK_A)) == 403)
check("nothing moved by a refused token", moved == [])
check("token A undo of its OWN proposal passes",
      code(lambda: rab.set_status("prp_aaaaaaaaaaaa", {"to": "undone"}, TOK_A)) == 200)
check("human in the panel rejects the panel proposal (T2073 unchanged)",
      code(lambda: rab.set_status("prp_pppppppppppp", {"to": "rejected"}, HUMAN)) == 200)
check("unknown id from a token -> 404, not 403",
      code(lambda: rab.set_status("prp_zzzzzzzzzzzz", {"to": "undone"}, TOK_A)) == 404)
check("GET says ownedByCaller=False to token B",
      rab.get_proposal("prp_aaaaaaaaaaaa", TOK_B)["ownedByCaller"] is False)
check("GET says ownedByCaller=True to token A and to a human",
      rab.get_proposal("prp_aaaaaaaaaaaa", TOK_A)["ownedByCaller"] is True
      and rab.get_proposal("prp_aaaaaaaaaaaa", HUMAN)["ownedByCaller"] is True)

print()
if FAILS:
    print(f"{len(FAILS)} FAILED")
    sys.exit(1)
print("all passed")
