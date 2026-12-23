#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_t2456_rollback_bound.py -- T2456 (Gemini re-audit R2-24).
#
# T2438 bound every write of a designer token to the CONTENT of its approved
# proposal -- except the rollback of a failed apply: after one forward write on
# an object, ONE more write on it passed with any body. So an approved, harmless
# menu / page / field-settings change bought one arbitrary write on that object.
# Now a rollback passes only with what the SERVER saw before the forward write:
#   A. menu:  approved body, then a foreign body        -> 403; the true before -> 200
#   B. page:  same; file tokens the GET stamped on the before do not break it;
#             a page the proposal CREATED has no before  -> its "rollback" save is 403
#   C. record cards: same
#   D. field settings (roleAccess): rollback only to the value read before
#   E. field PATCH: rollback only to the value Baserow held before
#   F. undo of D/E: the stored restore is the client's report -- a value the
#      server never read before the forward write is refused; a proposal applied
#      in the panel by a person (no note) still undoes with its stored restore.
#
#   python3 backend/scripts/test_t2456_rollback_bound.py
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

from fastapi import HTTPException  # noqa: E402

from backend import pat_inverse_guard as g  # noqa: E402
from backend import provenance as prov  # noqa: E402
from backend import ai_proposals as aip  # noqa: E402
from backend import proposal_field_access as _pfa   # noqa: E402
_pfa.refuse_switched_off = lambda *a: None   # T2562: owner + switch have their own test (test_table_access_proposal [6c])

FAILS = []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        FAILS.append(name)


def status_of(fn):
    try:
        fn()
    except HTTPException as exc:
        return exc.status_code
    return 200


_PROV = {"pid": None}
_STORE, _USES, _BEFORES = {}, {}, {}
prov.get_provenance = lambda: ({"origin": "ai", "proposalId": _PROV["pid"]} if _PROV["pid"] else None)
aip.get = lambda tenant_id, pid: _STORE.get((tenant_id, pid))
aip.befores = lambda tenant_id, pid: _BEFORES.get((tenant_id, pid), {})


def _consume_use(tenant_id, pid, attempt, key, limit):
    k = (tenant_id, pid, str(attempt), key)
    if _USES.get(k, 0) >= limit:
        return False
    _USES[k] = _USES.get(k, 0) + 1
    return True


aip.consume_use = _consume_use
aip.use_count = lambda tenant_id, pid, attempt, prefix: sum(
    n for (t, p, a, key), n in _USES.items()
    if (t, p, a) == (tenant_id, pid, str(attempt)) and key.startswith(prefix))
_ATTEMPT = [0]


def put(pid, *, status, ops, inverse_ops=None, page_ids=None, befores=None):
    _ATTEMPT[0] += 1
    _PROV["pid"] = pid
    _STORE[("sandbox", pid)] = {"id": pid, "status": status, "token_id": "abc123",
                                "status_at": "t%d" % _ATTEMPT[0], "inverse_ops": inverse_ops or [],
                                "page_ids": page_ids or [], "proposal": {"ops": ops}}
    if befores is not None:
        _BEFORES[("sandbox", pid)] = befores


PAT = {"session": {"login": "d@x", "pat": "abc123", "pat_scope": "designer"}, "tenant_id": "sandbox"}

MENU_OLD = {"sections": [{"id": "s0", "label": "Old", "ownerOnly": True}]}
MENU_NEW = {"sections": [{"id": "s0", "label": "Renamed", "ownerOnly": True}]}
MENU_EVIL = {"sections": [{"id": "s0", "label": "Old"}]}          # ownerOnly gone
PAGE_OLD = {"pageId": "pg", "widgets": [{"id": "w", "type": "image", "visibleTo": ["r1"], "fileName": "a.png"}]}
PAGE_NEW = {"pageId": "pg", "widgets": [{"id": "w", "type": "image", "visibleTo": ["r1"], "fileName": "b.png"}]}
PAGE_EVIL = {"pageId": "pg", "widgets": [{"id": "w", "type": "image", "fileName": "a.png"}]}
CARDS_OLD, CARDS_NEW, CARDS_EVIL = {"layouts": [{"id": "a"}]}, {"layouts": [{"id": "b"}]}, {"layouts": []}

print("[A] menu")
OPS = [{"kind": "sidebar.save", "target": {}, "payload": MENU_NEW}]
put("prp_a", status="applying", ops=OPS, befores={"sidebar": dict(MENU_OLD, _rev=3)})
check("approved menu passes", status_of(lambda: g.guard_sidebar_save(PAT, [], dict(MENU_NEW, _rev=3))) == 200)
check("NEG R2-24: a foreign menu as 'rollback' -> 403",
      status_of(lambda: g.guard_sidebar_save(PAT, [], dict(MENU_EVIL, _rev=4))) == 403)
check("rollback to the menu the server read at the lock passes",
      status_of(lambda: g.guard_sidebar_save(PAT, [], dict(MENU_OLD, _rev=4))) == 200)
check("NEG a second rollback -> 403", status_of(lambda: g.guard_sidebar_save(PAT, [], dict(MENU_OLD, _rev=5))) == 403)
put("prp_a2", status="applying", ops=OPS, befores={})
g.guard_sidebar_save(PAT, [], dict(MENU_NEW))
check("NEG no server before for the menu (locked before T2434): rollback -> 403",
      status_of(lambda: g.guard_sidebar_save(PAT, [], dict(MENU_OLD))) == 403)

print("[B] page")
OPS = [{"kind": "page.save", "target": {"pageId": "pg"}, "payload": PAGE_NEW}]
put("prp_b", status="applying", ops=OPS, page_ids=["pg"], befores={"page:pg": dict(PAGE_OLD, _rev=1)})
check("approved page passes", status_of(lambda: g.guard_page_save(PAT, "pg", dict(PAGE_NEW, _rev=1))) == 200)
check("NEG R2-24: page with visibleTo removed as 'rollback' -> 403",
      status_of(lambda: g.guard_page_save(PAT, "pg", dict(PAGE_EVIL, _rev=2))) == 403)
signed = {"pageId": "pg", "_rev": 2, "widgets": [dict(PAGE_OLD["widgets"][0], fileSig="x", fileExp=9)]}
check("rollback to the before passes (file tokens the GET stamped do not count)",
      status_of(lambda: g.guard_page_save(PAT, "pg", signed)) == 200)
check("...and the guard left the caller's body alone", signed["widgets"][0].get("fileSig") == "x")
OPS = [{"kind": "page.create", "target": {"pageId": "pg_new"}, "payload": PAGE_NEW}]
put("prp_b2", status="applying", ops=OPS, page_ids=["pg_new"], befores={})
g.guard_page_save(PAT, "pg_new", dict(PAGE_NEW))
check("NEG a page the proposal created has no before: a second save -> 403",
      status_of(lambda: g.guard_page_save(PAT, "pg_new", dict(PAGE_EVIL))) == 403)
put("prp_b3", status="applying", ops=[{"kind": "page.save", "target": {"pageId": "pg"}, "payload": PAGE_NEW}],
    page_ids=["pg"], befores={"page:pg": {"_missing": True}})
g.guard_page_save(PAT, "pg", dict(PAGE_NEW))
check("NEG a page with no draft before: nothing to roll back to -> 403",
      status_of(lambda: g.guard_page_save(PAT, "pg", {"_missing": True})) == 403)

print("[C] record cards")
OPS = [{"kind": "record_layout.save", "target": {"tableId": 42}, "payload": CARDS_NEW}]
put("prp_c", status="applying", ops=OPS, befores={"coll:record-layouts:42": CARDS_OLD})
check("approved cards pass", status_of(lambda: g.guard_record_layout_put(PAT, 42, dict(CARDS_NEW))) == 200)
check("NEG R2-24: foreign cards as 'rollback' -> 403",
      status_of(lambda: g.guard_record_layout_put(PAT, 42, dict(CARDS_EVIL))) == 403)
check("rollback to the before passes", status_of(lambda: g.guard_record_layout_put(PAT, 42, dict(CARDS_OLD))) == 200)
put("prp_c2", status="applying", ops=OPS, befores={"coll:record-forms:42": CARDS_OLD})
g.guard_record_layout_put(PAT, 42, dict(CARDS_NEW))
check("NEG the before of ANOTHER resource does not count -> 403",
      status_of(lambda: g.guard_record_layout_put(PAT, 42, dict(CARDS_OLD))) == 403)

print("[D] field settings")
FM_OPS = [{"kind": "field_meta.save", "target": {"tableId": 42, "fieldId": 7},
           "payload": {"roleAccess": {"r1": "edit"}}}]
OLD = {"field_7": {"roleAccess": {"r1": "hidden"}}, "field_8": {}}
NEW = {"field_7": {"roleAccess": {"r1": "edit"}}, "field_8": {}}
EVIL = {"field_7": {"roleAccess": {"r1": "edit", "r2": "edit"}}, "field_8": {}}
put("prp_d", status="applying", ops=FM_OPS)
check("approved setting passes", status_of(lambda: g.guard_field_meta_put(PAT, 42, NEW, OLD)) == 200)
check("NEG R2-24: a wider roleAccess as 'rollback' -> 403",
      status_of(lambda: g.guard_field_meta_put(PAT, 42, EVIL, NEW)) == 403)
check("NEG removing the key (it was there before) as 'rollback' -> 403",
      status_of(lambda: g.guard_field_meta_put(PAT, 42, {"field_7": {}, "field_8": {}}, NEW)) == 403)
check("rollback to the value read before passes", status_of(lambda: g.guard_field_meta_put(PAT, 42, OLD, NEW)) == 200)
put("prp_d2", status="applying", ops=FM_OPS)
g.guard_field_meta_put(PAT, 42, NEW, {"field_7": {}})
check("the key was absent before: rollback that removes it passes",
      status_of(lambda: g.guard_field_meta_put(PAT, 42, {"field_7": {}}, NEW)) == 200)

print("[E] field PATCH")
F_OPS = [{"kind": "field.update", "target": {"tableId": 42, "fieldId": 7},
          "payload": {"name": "Qty", "description": "pieces"}}]
LIVE = {"id": 7, "name": "Amount", "description": None, "type": "number"}
put("prp_e", status="applying", ops=F_OPS)
check("approved values pass",
      status_of(lambda: g.guard_field_update(PAT, 42, 7, {"name": "Qty", "description": "pieces"}, before=lambda: LIVE)) == 200)
check("NEG R2-24: another name as 'rollback' -> 403",
      status_of(lambda: g.guard_field_update(PAT, 42, 7, {"name": "Hacked"}, before=lambda: LIVE)) == 403)
check("rollback to what Baserow held passes",
      status_of(lambda: g.guard_field_update(PAT, 42, 7, {"name": "Amount", "description": None})) == 200)

print("[F] undo of a partial write: the stored restore is the client's report")
put("prp_e", status="applied", ops=F_OPS,
    inverse_ops=[{"kind": "field.patch", "tableId": 42, "fieldId": 7, "restore": {"name": "Hacked"}}])
check("NEG a reported restore the server never read before -> 403",
      status_of(lambda: g.guard_field_update(PAT, 42, 7, {"name": "Hacked"})) == 403)
put("prp_e", status="applied", ops=F_OPS,
    inverse_ops=[{"kind": "field.patch", "tableId": 42, "fieldId": 7, "restore": {"name": "Amount"}}])
check("the true restore passes", status_of(lambda: g.guard_field_update(PAT, 42, 7, {"name": "Amount"})) == 200)
put("prp_d", status="applied", ops=FM_OPS,
    inverse_ops=[{"kind": "field_meta.restore", "tableId": 42, "fieldId": 7,
                  "restore": {"roleAccess": {"r1": "edit", "r2": "edit"}}}])
check("NEG field settings: a reported restore the server never read -> 403",
      status_of(lambda: g.guard_field_meta_put(PAT, 42, EVIL, NEW)) == 403)
put("prp_f", status="applied", ops=FM_OPS,
    inverse_ops=[{"kind": "field_meta.restore", "tableId": 42, "fieldId": 7,
                  "restore": {"roleAccess": {"r1": "hidden"}}}])
check("applied in the panel by a person (no note): the stored restore still undoes",
      status_of(lambda: g.guard_field_meta_put(PAT, 42, OLD, NEW)) == 200)

print()
if FAILS:
    print("FAILED: %d" % len(FAILS))
    for f in FAILS:
        print("  - " + f)
    sys.exit(1)
print("OK")
