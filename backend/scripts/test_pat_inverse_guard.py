#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_pat_inverse_guard.py -- T2095 / T2096.
#
# The guard that stops a designer PAT from using the raw DELETE routes and the
# field type-change as BARE calls (outside a proposal). Pure: provenance and the
# proposal store are stubbed, so the state machine is exercised with no DB.
#
#   A. a cookie session (no pat) is never guarded -- every guard is a no-op;
#   B. a PAT with no proposal in its provenance is refused on every delete (403);
#   C. a PAT naming a proposal from another workspace is refused (get -> None);
#   D. table/field delete: allowed only when an APPLIED proposal's inverse_ops
#      name THIS object; refused for the wrong id and while merely `applying`;
#   E. unlinked-page delete: allowed when the page is in the proposal's page_ids
#      and the proposal is applied/applying; refused otherwise -- and this leg
#      does NOT consult inverse_ops (page_ids comes from the validated ops);
#   F. field PATCH: a PAT is refused type/primary UNCONDITIONALLY (no provenance
#      needed), while name/options pass and a cookie session is never touched;
#   G. T2098: a PAT naming ANOTHER token's (or a panel) proposal is refused every
#      delete, even when that proposal's inverse names the object.
#   H. T2116: field-meta PUT -- a PAT writes only the settings its proposal's
#      field_meta.save ops name, only while applying/undoing; a bare PUT (no
#      proposal) and a smuggled roleAccess are refused; a cookie is untouched.
#
#   python3 backend/scripts/test_pat_inverse_guard.py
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
    """The HTTP status a guard raises, or 200 when it allows (returns None)."""
    try:
        fn()
    except HTTPException as exc:
        return exc.status_code
    return 200


# ── stubs: provenance (the proposal id on the request) + the proposal store ──
_PROV = {"pid": None}
_STORE = {}   # pid -> row dict

prov.get_provenance = lambda: ({"origin": "ai", "proposalId": _PROV["pid"]} if _PROV["pid"] else None)
aip.get = lambda tenant_id, pid: _STORE.get((tenant_id, pid))

# T2438: the one-write-per-approved-op ledger, in memory (ai_proposals.consume_use).
_USES = {}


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
# T2456: what the server read at the `applying` lock (ai_proposals.befores) -- a
# rollback of a document is held to it. The scenarios live in test_t2456_rollback_bound.py.
_BEFORES = {}
aip.befores = lambda tenant_id, pid: _BEFORES.get(pid, {})


# T2456: the table / column as the database holds it now. Here always "only the
# seed" and "empty"; the refusals are in test_t2456_delete_if_seed.py.
class _SeedOnly:
    def row_count(self, tid):
        return 0

    def rows_edited(self, tid):
        return 0

    def field_ids(self, tid):
        return []


g._probe = lambda current: _SeedOnly()
g._field_usage = lambda current, table_id, field_id: {"checkable": True, "rows_with_value": 0}


def set_prov(pid):
    _PROV["pid"] = pid


def put_proposal(tenant_id, pid, *, status, inverse_ops=None, page_ids=None, token_id="abc123",
                 ops=None):
    _ATTEMPT[0] += 1   # T2438: every put = a new attempt (status_at), a fresh use budget
    _STORE[(tenant_id, pid)] = {"id": pid, "status": status, "token_id": token_id,
                                "status_at": "t%d" % _ATTEMPT[0],
                                "inverse_ops": inverse_ops or [], "page_ids": page_ids or [],
                                "proposal": {"ops": ops or []}}


PAT = {"session": {"login": "jan@x", "pat": "abc123", "pat_scope": "designer"}, "tenant_id": "northwind"}
COOKIE = {"session": {"login": "jan@x"}, "tenant_id": "northwind"}


# ── A. cookie session is never guarded ───────────────────────────────────────
print("[A] cookie session -> no-op")
set_prov(None)
check("table delete allowed for cookie", status_of(lambda: g.guard_table_delete(COOKIE, 5)) == 200)
check("field delete allowed for cookie", status_of(lambda: g.guard_field_delete(COOKIE, 9)) == 200)
check("unlinked-page delete allowed for cookie", status_of(lambda: g.guard_unlinked_page_delete(COOKIE, "x_t1")) == 200)
check("type change allowed for cookie", status_of(lambda: g.guard_field_update_body(COOKIE, {"type": "single_select"})) == 200)

# ── B. PAT, no proposal in provenance ────────────────────────────────────────
print("[B] PAT with no proposal -> 403 on every delete")
set_prov(None)
check("table delete refused", status_of(lambda: g.guard_table_delete(PAT, 5)) == 403)
check("field delete refused", status_of(lambda: g.guard_field_delete(PAT, 9)) == 403)
check("unlinked-page delete refused", status_of(lambda: g.guard_unlinked_page_delete(PAT, "x_t1")) == 403)

# ── C. PAT naming a proposal not in this workspace ───────────────────────────
print("[C] PAT with an unknown/foreign proposal -> 403")
set_prov("prp_ffffffffffff")   # never put in the store
check("table delete refused (no such proposal)", status_of(lambda: g.guard_table_delete(PAT, 5)) == 403)

# ── D. table / field delete: inverse_ops must name the object, status applied ─
print("[D] table/field delete gated on applied inverse_ops")
put_proposal("northwind", "prp_table01", status="applied",
             inverse_ops=[{"kind": "table.delete_if_seed", "tableId": 5, "seeded": 2}])
set_prov("prp_table01")
check("table 5 allowed (matches inverse)", status_of(lambda: g.guard_table_delete(PAT, 5)) == 200)
check("table 6 refused (not in inverse)", status_of(lambda: g.guard_table_delete(PAT, 6)) == 403)
put_proposal("northwind", "prp_table01", status="applied",   # T2456: one delete per undo -> a fresh attempt
             inverse_ops=[{"kind": "table.delete_if_seed", "tableId": 5, "seeded": 2}])
check("id compares across int/str", status_of(lambda: g.guard_table_delete(PAT, "5")) == 200)

put_proposal("northwind", "prp_applying", status="applying",
             inverse_ops=[])   # rollback window: nothing stored yet
set_prov("prp_applying")
check("table delete refused while applying (no inverse yet)",
      status_of(lambda: g.guard_table_delete(PAT, 5)) == 403)

put_proposal("northwind", "prp_field01", status="applied",
             inverse_ops=[{"kind": "field.delete_if_empty", "tableId": 5, "fieldId": 9077}])
set_prov("prp_field01")
check("field 9077 allowed (matches inverse)", status_of(lambda: g.guard_field_delete(PAT, 9077)) == 200)
check("field 9078 refused", status_of(lambda: g.guard_field_delete(PAT, 9078)) == 403)
check("field delete refused when proposal only `applied` row carries a TABLE inverse",
      status_of(lambda: g.guard_field_delete(PAT, 5)) == 403)

# a proposal already undone keeps its inverse_ops, but status is not `applied`
put_proposal("northwind", "prp_undone", status="undone",
             inverse_ops=[{"kind": "table.delete_if_seed", "tableId": 5}])
set_prov("prp_undone")
check("table delete refused on an already-undone proposal",
      status_of(lambda: g.guard_table_delete(PAT, 5)) == 403)

# T2255: `failed` with the descriptor stored = the undo of a stopped apply
put_proposal("northwind", "prp_failed01", status="failed",
             inverse_ops=[{"kind": "table.delete_if_seed", "tableId": 5, "seeded": 0}])
set_prov("prp_failed01")
check("T2255 table delete allowed on `failed` whose inverse names it",
      status_of(lambda: g.guard_table_delete(PAT, 5)) == 200)
check("T2255 NEG `failed`: table 6 (not in inverse) refused",
      status_of(lambda: g.guard_table_delete(PAT, 6)) == 403)
put_proposal("northwind", "prp_failed02", status="failed", inverse_ops=[])
set_prov("prp_failed02")
check("T2255 NEG `failed` with NO inverse_ops: table delete refused",
      status_of(lambda: g.guard_table_delete(PAT, 5)) == 403)
put_proposal("northwind", "prp_failed03", status="proposed",
             inverse_ops=[{"kind": "table.delete_if_seed", "tableId": 5}])
set_prov("prp_failed03")
check("T2255 NEG `proposed` carrying a descriptor: still refused",
      status_of(lambda: g.guard_table_delete(PAT, 5)) == 403)

# ── E. unlinked-page delete: page_ids, not inverse_ops ───────────────────────
print("[E] unlinked-page delete: only a page the proposal CREATED (T2438 2b)")
put_proposal("northwind", "prp_page01", status="applied", page_ids=["x_t2095a", "x_t2095b"],
             inverse_ops=[{"kind": "page.delete_orphan", "pageId": "x_t2095a", "rev": 3}])
set_prov("prp_page01")
check("page with a stored page.delete_orphan allowed", status_of(lambda: g.guard_unlinked_page_delete(PAT, "x_t2095a")) == 200)
check("T2438 NEG the same delete again -> 403 (once)", status_of(lambda: g.guard_unlinked_page_delete(PAT, "x_t2095a")) == 403)
check("T2438 NEG page only EDITED (in page_ids, no delete_orphan) -> 403",
      status_of(lambda: g.guard_unlinked_page_delete(PAT, "x_t2095b")) == 403)
check("page NOT in page_ids refused", status_of(lambda: g.guard_unlinked_page_delete(PAT, "x_other")) == 403)

import json  # noqa: E402
import tempfile  # noqa: E402
from backend import tenant_paths as _tp  # noqa: E402

_PAGES = tempfile.mkdtemp()
_real_dir, _tp.page_configs_dir = _tp.page_configs_dir, lambda *a: _PAGES
for _pid, _rev in (("x_t2681a", 5), ("x_t2681b", 3)):
    with open(os.path.join(_PAGES, _pid + ".json"), "w") as _fh:
        json.dump({"_rev": _rev}, _fh)
put_proposal("northwind", "prp_page02", status="applied", page_ids=["x_t2681a", "x_t2681b"],
             inverse_ops=[{"kind": "page.delete_orphan", "pageId": p, "rev": 3} for p in ("x_t2681a", "x_t2681b")])
set_prov("prp_page02")
check("T2681 NEG a created page edited since (rev 5, applied at 3) -> 403",
      status_of(lambda: g.guard_unlinked_page_delete(PAT, "x_t2681a")) == 403)
check("T2681 the unchanged page is deleted", status_of(lambda: g.guard_unlinked_page_delete(PAT, "x_t2681b")) == 200)
_tp.page_configs_dir = _real_dir

put_proposal("northwind", "prp_page_applying", status="applying", page_ids=["x_t2095c", "x_t2095e"],
             ops=[{"kind": "page.create", "target": {"pageId": "x_t2095c"}, "payload": {}},
                  {"kind": "page.save", "target": {"pageId": "x_t2095e"}, "payload": {}}])
set_prov("prp_page_applying")
check("page delete allowed while applying (rollback of page.create)",
      status_of(lambda: g.guard_unlinked_page_delete(PAT, "x_t2095c")) == 200)
check("T2438 NEG applying: delete of a page.save page -> 403",
      status_of(lambda: g.guard_unlinked_page_delete(PAT, "x_t2095e")) == 403)

put_proposal("northwind", "prp_page_proposed", status="proposed", page_ids=["x_t2095d"])
set_prov("prp_page_proposed")
check("page delete refused while only proposed",
      status_of(lambda: g.guard_unlinked_page_delete(PAT, "x_t2095d")) == 403)

# ── F. field PATCH type/primary: unconditional for a PAT ─────────────────────
print("[F] field PATCH forbidden keys for a PAT, unconditional")
set_prov(None)   # no proposal context at all
check("PAT + type -> 422", status_of(lambda: g.guard_field_update_body(PAT, {"type": "single_select"})) == 422)
check("PAT + primary -> 422", status_of(lambda: g.guard_field_update_body(PAT, {"primary": True})) == 422)
check("PAT + name -> allowed", status_of(lambda: g.guard_field_update_body(PAT, {"name": "Renamed"})) == 200)
check("PAT + type among other keys -> 422",
      status_of(lambda: g.guard_field_update_body(PAT, {"name": "x", "type": "text"})) == 422)
check("cookie + type -> allowed (Raw Data keeps full edit)",
      status_of(lambda: g.guard_field_update_body(COOKIE, {"type": "single_select"})) == 200)

# ── G. T2098: a PAT runs the inverses of its OWN proposal only ──────────────
print("[G] inverses of another token's / the panel's proposal -> 403")
put_proposal("northwind", "prp_otherTok", status="applied", token_id="zzz999",
             inverse_ops=[{"kind": "table.delete_if_seed", "tableId": 5},
                          {"kind": "field.delete_if_empty", "tableId": 5, "fieldId": 9077}],
             page_ids=["x_t2098a"])
set_prov("prp_otherTok")
check("table delete refused (proposal of token zzz999)", status_of(lambda: g.guard_table_delete(PAT, 5)) == 403)
check("field delete refused (proposal of token zzz999)", status_of(lambda: g.guard_field_delete(PAT, 9077)) == 403)
check("page delete refused (proposal of token zzz999)",
      status_of(lambda: g.guard_unlinked_page_delete(PAT, "x_t2098a")) == 403)
check("cookie still runs it (human in the panel)", status_of(lambda: g.guard_table_delete(COOKIE, 5)) == 200)
put_proposal("northwind", "prp_panel01", status="applied", token_id=None,
             inverse_ops=[{"kind": "table.delete_if_seed", "tableId": 5}])
set_prov("prp_panel01")
check("table delete refused (panel proposal, no token_id)", status_of(lambda: g.guard_table_delete(PAT, 5)) == 403)

# ── H. T2116: field-meta PUT ────────────────────────────────────────────────
print("[H] field-meta PUT held to the proposal's field_meta.save ops")
OLD = {"field_7": {"displayLabel": "Addr"}, "field_8": {"unique": True}}
LOC = {"field_7": {"displayLabel": "Addr", "location": True}, "field_8": {"unique": True}}
SMUGGLE = {"field_7": {"displayLabel": "Addr", "location": True, "roleAccess": ["r1"]},
           "field_8": {"unique": True}}
FM_OP = {"kind": "field_meta.save", "target": {"tableId": 42, "fieldId": 7}, "payload": {"location": True}}
set_prov(None)
check("cookie: any field-meta write passes the guard", status_of(lambda: g.guard_field_meta_put(COOKIE, 42, SMUGGLE, OLD)) == 200)
check("PAT with no proposal: refused", status_of(lambda: g.guard_field_meta_put(PAT, 42, LOC, OLD)) == 403)
put_proposal("northwind", "prp_fm000001", status="applying", ops=[FM_OP])
set_prov("prp_fm000001")
check("PAT applying field_meta.save: the named setting passes", status_of(lambda: g.guard_field_meta_put(PAT, 42, LOC, OLD)) == 200)
put_proposal("northwind", "prp_fm000001", status="applying", ops=[dict(FM_OP, target={"table_id": 42, "field_id": 7})])
check("T2570: target.table_id / field_id is the same table and field",
      status_of(lambda: g.guard_field_meta_put(PAT, 42, LOC, OLD)) == 200)
check("T2570 NEG: ... and still not another table", status_of(lambda: g.guard_field_meta_put(PAT, 43, LOC, OLD)) == 403)
put_proposal("northwind", "prp_fm000001", status="applying", ops=[FM_OP])
check("PAT: an echoed, unchanged envelope passes", status_of(lambda: g.guard_field_meta_put(PAT, 42, OLD, OLD)) == 200)
check("PAT: a smuggled roleAccess is refused", status_of(lambda: g.guard_field_meta_put(PAT, 42, SMUGGLE, OLD)) == 403)
check("PAT: the same setting on ANOTHER field is refused",
      status_of(lambda: g.guard_field_meta_put(PAT, 42, {**OLD, "field_8": {"unique": True, "location": True}}, OLD)) == 403)
check("PAT: the same setting on ANOTHER table is refused", status_of(lambda: g.guard_field_meta_put(PAT, 43, LOC, OLD)) == 403)
put_proposal("northwind", "prp_fm000001", status="applied", ops=[FM_OP], inverse_ops=[
    {"kind": "field_meta.restore", "tableId": 42, "fieldId": 7, "restore": {"location": None}}])
check("PAT undoing (applied): restoring the setting passes", status_of(lambda: g.guard_field_meta_put(PAT, 42, OLD, LOC)) == 200)
put_proposal("northwind", "prp_fm000001", status="undone", ops=[FM_OP])
check("PAT after undo: refused", status_of(lambda: g.guard_field_meta_put(PAT, 42, LOC, OLD)) == 403)
put_proposal("northwind", "prp_fm000002", status="applying", ops=[FM_OP], token_id="zzz999")
set_prov("prp_fm000002")
check("PAT driving another token's proposal: refused", status_of(lambda: g.guard_field_meta_put(PAT, 42, LOC, OLD)) == 403)

# ── I. T2147 (audit 2026-11-04, S-20): the BUILDING routes ───────────────────
# The allowlist admitted these because "a Proposal op names" them -- and nothing
# checked that one did. Every 403 below was a 200 before: a designer token could
# create tables and fields, rewrite a field's select options, save any page, the
# menu, record cards and forms with bare calls.
print("[I] building routes: bound to the proposal the token drives")
BUILD = [
    ("table create",   lambda u: g.guard_table_create(u, {"name": "T"})),   # T2456: the op's payload
    ("field create",   lambda u: g.guard_field_create(u, 42, {"name": "F", "type": "text"})),
    ("field update",   lambda u: g.guard_field_update(u, 42, 7, {"name": "X"})),
    ("page save",      lambda u: g.guard_page_save(u, "pg_a", {})),
    ("sidebar save",   lambda u: g.guard_sidebar_save(u, None, {})),
    ("record layouts", lambda u: g.guard_record_layout_put(u, 42, {})),
    ("record forms",   lambda u: g.guard_record_form_put(u, 42, {})),
]
ALL_OPS = [
    {"kind": "table.create", "target": {}, "payload": {"name": "T"}},
    {"kind": "field.create", "target": {"tableId": 42}, "payload": {"name": "F", "type": "text"}},
    {"kind": "field.update", "target": {"tableId": 42, "fieldId": "field_7"},
     "payload": {"name": "X", "select_options": [{"value": "a"}]}},
    {"kind": "page.save", "target": {"pageId": "pg_a"}, "payload": {}},
    {"kind": "sidebar.save", "target": {}, "payload": {}},
    {"kind": "record_layout.save", "target": {"tableId": 42}, "payload": {}},
    {"kind": "record_form.save", "target": {"table_id": "42"}, "payload": {}},
]
set_prov(None)
for label, fn in BUILD:
    check("cookie session: %s untouched" % label, status_of(lambda: fn(COOKIE)) == 200)
    check("NEG PAT, bare call (no proposal): %s -> 403" % label, status_of(lambda: fn(PAT)) == 403)

put_proposal("northwind", "prp_build0001", status="applying", ops=ALL_OPS, page_ids=["pg_a"])
set_prov("prp_build0001")
for label, fn in BUILD:
    check("CONTROL PAT applying its own proposal: %s passes" % label, status_of(lambda: fn(PAT)) == 200)

# T2438: the undo of each is the STORED inverse, sent back as it is.
UNDO_ALL = [{"kind": "field.patch", "tableId": 42, "fieldId": 7, "restore": {"name": "X"}},
            {"kind": "page.restore", "pageId": "pg_a", "before": {}, "rev": 2},
            {"kind": "sidebar.restore", "before": {}, "rev": 2},
            {"kind": "collection.restore", "resource": "record-layouts", "tableId": 42, "before": {}},
            {"kind": "collection.restore", "resource": "record-forms", "tableId": 42, "before": {}}]
put_proposal("northwind", "prp_build0001", status="applied", ops=ALL_OPS, page_ids=["pg_a"], inverse_ops=UNDO_ALL)
for label, fn in BUILD:
    want = 403 if label in ("table create", "field create") else 200
    check("applied (undo window): %s -> %d (a create's undo is a DELETE, not a POST)" % (label, want),
          status_of(lambda: fn(PAT)) == want)

for st in ("proposed", "rejected", "undone", "failed"):
    put_proposal("northwind", "prp_build0001", status=st, ops=ALL_OPS, page_ids=["pg_a"])
    check("NEG status %s: every building route refused" % st,
          all(status_of(lambda: fn(PAT)) == 403 for _l, fn in BUILD))

# T2255 (connector repository #22): a proposal that stopped mid-apply is `failed` WITH the
# inverse_ops of the steps still in the data; undoing it runs the same writes as an
# undo of `applied`. Without inverse_ops (the loop above) nothing opens.
put_proposal("northwind", "prp_build0001", status="failed", ops=ALL_OPS, page_ids=["pg_a"],
             inverse_ops=UNDO_ALL)
for label, fn in BUILD:
    want = 403 if label in ("table create", "field create") else 200
    check("T2255 failed WITH inverse_ops (undo window): %s -> %d" % (label, want),
          status_of(lambda: fn(PAT)) == want)

put_proposal("northwind", "prp_build0001", status="applying", ops=ALL_OPS, page_ids=["pg_a"], token_id="zzz999")
check("NEG another token's proposal (T2098): every building route refused",
      all(status_of(lambda: fn(PAT)) == 403 for _l, fn in BUILD))

put_proposal("northwind", "prp_build0001", status="applying", ops=[], page_ids=[])
check("NEG a proposal with NO such op: every building route refused",
      all(status_of(lambda: fn(PAT)) == 403 for _l, fn in BUILD))

put_proposal("northwind", "prp_build0001", status="applying", ops=ALL_OPS, page_ids=["pg_a"])
check("NEG field create on ANOTHER table", status_of(lambda: g.guard_field_create(PAT, 43)) == 403)
check("NEG field update on ANOTHER field", status_of(lambda: g.guard_field_update(PAT, 42, 8, {"name": "X"})) == 403)
check("NEG field update on ANOTHER table", status_of(lambda: g.guard_field_update(PAT, 43, 7, {"name": "X"})) == 403)
check("NEG page save of ANOTHER page", status_of(lambda: g.guard_page_save(PAT, "pg_b", {})) == 403)
check("NEG record layouts of ANOTHER table", status_of(lambda: g.guard_record_layout_put(PAT, 43, {})) == 403)
check("NEG record forms of ANOTHER table", status_of(lambda: g.guard_record_form_put(PAT, 43, {})) == 403)
check("field update: a key the op names passes (select_options)",
      status_of(lambda: g.guard_field_update(PAT, 42, 7, {"select_options": [{"value": "a"}]})) == 200)
put_proposal("northwind", "prp_build0001", status="applying", ops=ALL_OPS, page_ids=["pg_a"])
check("field update: ids and colours of the options are the connector's",
      status_of(lambda: g.guard_field_update(PAT, 42, 7, {"select_options": [{"id": 9, "value": "a", "color": "red"}]})) == 200)
put_proposal("northwind", "prp_build0001", status="applying", ops=ALL_OPS, page_ids=["pg_a"])
check("NEG field update: other option names than the approved ones",
      status_of(lambda: g.guard_field_update(PAT, 42, 7, {"select_options": [{"value": "a"}, {"value": "b"}]})) == 403)
check("NEG field update: a key the op does NOT name is refused",
      status_of(lambda: g.guard_field_update(PAT, 42, 7, {"name": "X", "description": "smuggled"})) == 403)
check("NEG field update: type stays 422 whatever the proposal says (T2096)",
      status_of(lambda: g.guard_field_update(PAT, 42, 7, {"type": "text"})) == 422)
put_proposal("northwind", "prp_build0001", status="applying", page_ids=["pg_a"], ops=[
    {"kind": "field.update", "target": {"tableId": 42, "fieldId": 7}, "payload": {"name": "X"}}])
check("NEG select_options without an op naming it -> 403 (the audit's minimum)",
      status_of(lambda: g.guard_field_update(PAT, 42, 7, {"select_options": []})) == 403)

# ── J. T2227: the high-risk routes of an owner's connector ───────────────────
# router_ai_builder hands a token the `applying` lock of a high-risk proposal only
# for an owner under both tenant switches (test_ai_builder_high_risk_gate). Here:
# with that lock, exactly the object its op names -- and nothing else, never bare.
print("[J] T2227 high-risk routes bound to the locked proposal")
DEL_F = {"kind": "field.delete", "target": {"tableId": 42, "fieldId": "field_7"}, "payload": None}
DEL_T = {"kind": "table.delete", "target": {"tableId": 42}, "payload": None}
TYPE = {"kind": "field.type_change", "target": {"tableId": 42, "fieldId": 7},
        "payload": {"type": "single_select", "select_options": [{"value": "a"}]}}


def put_hr(pid, *, status, op, risk="high", inverse_ops=None, token_id="abc123", backup="stored"):
    put_proposal("northwind", pid, status=status, ops=[op], inverse_ops=inverse_ops, token_id=token_id)
    _STORE[("northwind", pid)]["risk"] = risk
    # T2434: the row carries the backup SUMMARY once _backup_under_lock stored it
    _STORE[("northwind", pid)]["backup"] = {"kind": op.get("kind")} if backup == "stored" else None


set_prov(None)
check("NEG bare PAT: field delete -> 403", status_of(lambda: g.guard_field_delete(PAT, 7)) == 403)
check("NEG bare PAT: convert -> 403", status_of(lambda: g.guard_field_convert(PAT, 42, 7, {})) == 403)
check("NEG bare PAT: field restore -> 403", status_of(lambda: g.guard_field_restore(PAT, 42, 7)) == 403)
check("NEG bare PAT: table restore -> 403", status_of(lambda: g.guard_table_restore(PAT, 42)) == 403)
check("bare PAT: type in a field PATCH stays 422 (T2096)",
      status_of(lambda: g.guard_field_update(PAT, 42, 7, {"type": "text"})) == 422)
check("cookie: restore / convert untouched",
      status_of(lambda: g.guard_field_restore(COOKIE, 42, 7)) == 200
      and status_of(lambda: g.guard_table_restore(COOKIE, 42)) == 200
      and status_of(lambda: g.guard_field_convert(COOKIE, 42, 7, {})) == 200)

put_hr("prp_hr0000001", status="applying", op=DEL_F)
set_prov("prp_hr0000001")
check("locked field.delete: DELETE of exactly that field passes", status_of(lambda: g.guard_field_delete(PAT, 7)) == 200)
check("NEG ...another field -> 403", status_of(lambda: g.guard_field_delete(PAT, 8)) == 403)
check("NEG ...a table delete under a field.delete lock -> 403", status_of(lambda: g.guard_table_delete(PAT, 42)) == 403)
check("rollback mid-apply: restore of that field passes", status_of(lambda: g.guard_field_restore(PAT, 42, 7)) == 200)
# T2434: `applying` is taken BEFORE the export; until the backup is stored the
# destructive call of the locked op is refused (409, retry), never let through.
put_hr("prp_hr0000001", status="applying", op=DEL_F, backup=None)
check("NEG locked field.delete BEFORE the backup is stored -> 409",
      status_of(lambda: g.guard_field_delete(PAT, 7)) == 409)
put_hr("prp_hr0000002", status="applying", op=DEL_T, backup=None)
set_prov("prp_hr0000002")
check("NEG locked table.delete BEFORE the backup is stored -> 409",
      status_of(lambda: g.guard_table_delete(PAT, 42)) == 409)
put_hr("prp_hr0000003", status="applying", op=TYPE, backup=None)
set_prov("prp_hr0000003")
check("NEG locked type change BEFORE the backup is stored -> 409",
      status_of(lambda: g.guard_field_update(PAT, 42, 7, dict(TYPE["payload"]))) == 409)
set_prov("prp_hr0000001")
put_hr("prp_hr0000001", status="applying", op=DEL_F, risk="medium")
check("NEG same op, risk not high (never passed the gate) -> 403", status_of(lambda: g.guard_field_delete(PAT, 7)) == 403)
for st in ("proposed", "failed", "undone", "rejected"):
    put_hr("prp_hr0000001", status=st, op=DEL_F)
    check("NEG status %s: field delete -> 403" % st, status_of(lambda: g.guard_field_delete(PAT, 7)) == 403)
put_hr("prp_hr0000001", status="applying", op=DEL_F, token_id="zzz999")
check("NEG another token's locked proposal (T2098) -> 403", status_of(lambda: g.guard_field_delete(PAT, 7)) == 403)
put_hr("prp_hr0000001", status="applied", op=DEL_F, inverse_ops=[
    {"kind": "field.restore_trashed", "tableId": 42, "fieldId": 7, "name": "Qty", "type": "number"}])
check("undo (applied, inverse names it): field restore passes", status_of(lambda: g.guard_field_restore(PAT, 42, 7)) == 200)
check("NEG undo window: restore of ANOTHER field -> 403", status_of(lambda: g.guard_field_restore(PAT, 42, 8)) == 403)
check("NEG undo window: DELETE again -> 403 (applied is not the lock)", status_of(lambda: g.guard_field_delete(PAT, 7)) == 403)

put_hr("prp_hr0000002", status="applying", op=DEL_T)
set_prov("prp_hr0000002")
check("locked table.delete: DELETE of exactly that table passes", status_of(lambda: g.guard_table_delete(PAT, 42)) == 200)
check("NEG ...another table -> 403", status_of(lambda: g.guard_table_delete(PAT, 43)) == 403)
put_hr("prp_hr0000002", status="applied", op=DEL_T,
       inverse_ops=[{"kind": "table.restore_trashed", "tableId": 42, "name": "T"}])
check("undo: table restore passes", status_of(lambda: g.guard_table_restore(PAT, 42)) == 200)
check("NEG undo: restore of ANOTHER table -> 403", status_of(lambda: g.guard_table_restore(PAT, 43)) == 403)

put_hr("prp_hr0000003", status="applying", op=TYPE)
set_prov("prp_hr0000003")
check("locked type change: PATCH with exactly the op's payload passes",
      status_of(lambda: g.guard_field_update(PAT, 42, 7, dict(TYPE["payload"]))) == 200)
check("NEG locked type change: a smuggled `primary` -> refused",
      status_of(lambda: g.guard_field_update(PAT, 42, 7, {"type": "single_select", "primary": True})) in (403, 422))
check("NEG locked type change on ANOTHER field -> 422",
      status_of(lambda: g.guard_field_update(PAT, 42, 8, {"type": "single_select"})) == 422)
CONV = {"kind": "field.type_change", "target": {"tableId": 42, "fieldId": 7},
        "payload": {"target_type": "single_select", "select_options": [{"value": "a"}]}}
put_hr("prp_hr0000004", status="applying", op=CONV)
set_prov("prp_hr0000004")
check("locked type change: the converter on that field passes",
      status_of(lambda: g.guard_field_convert(PAT, 42, 7, dict(CONV["payload"]))) == 200)
check("NEG converter on ANOTHER field -> 403",
      status_of(lambda: g.guard_field_convert(PAT, 42, 8, dict(CONV["payload"]))) == 403)
set_prov("prp_hr0000003")
put_hr("prp_hr0000003", status="applied", op=TYPE)
check("NEG type PATCH after the lock (applied) -> 422",
      status_of(lambda: g.guard_field_update(PAT, 42, 7, dict(TYPE["payload"]))) == 422)

# ── K. T2438 (Gemini audit part 23, point 2): content bound, once ────────────
# Before: after ONE applied proposal its token could send the same proposal id
# for ever with ANY body -- the menu, any page of it, roleAccess, select options.
print("[K] T2438: forward = the approved payload while applying; undo = the stored inverse; once")
MENU_NEW = {"sections": [{"id": "s1", "label": "Sales"}]}
MENU_OLD = {"sections": [{"id": "s0", "label": "Old"}]}
PAGE_NEW = {"widgets": [{"id": "w1", "type": "table"}]}
PAGE_OLD = {"widgets": []}
OPS_K = [{"kind": "sidebar.save", "target": {}, "payload": MENU_NEW},
         {"kind": "page.save", "target": {"pageId": "pg_k"}, "payload": PAGE_NEW},
         {"kind": "field.update", "target": {"tableId": 42, "fieldId": 7}, "payload": {"name": "Qty"}},
         {"kind": "field_meta.save", "target": {"tableId": 42, "fieldId": 7}, "payload": {"roleAccess": {"r1": "edit"}}}]
put_proposal("northwind", "prp_k00000001", status="applying", ops=OPS_K, page_ids=["pg_k"])
set_prov("prp_k00000001")
_BEFORES["prp_k00000001"] = {"sidebar": dict(MENU_OLD, _rev=3), "page:pg_k": dict(PAGE_OLD, _rev=0)}
check("applying: menu = approved payload (+ _rev) passes",
      status_of(lambda: g.guard_sidebar_save(PAT, [], dict(MENU_NEW, _rev=4))) == 200)
check("applying: a second menu write is the rollback of the first -- the menu from before, once (T2456)",
      status_of(lambda: g.guard_sidebar_save(PAT, [], dict(MENU_OLD, _rev=5))) == 200)
check("NEG applying: a third menu write -> 403",
      status_of(lambda: g.guard_sidebar_save(PAT, [], dict(MENU_NEW, _rev=6))) == 403)
put_proposal("northwind", "prp_k00000001", status="applying", ops=OPS_K, page_ids=["pg_k"])
check("NEG applying: a DIFFERENT menu (nothing written yet) -> 403",
      status_of(lambda: g.guard_sidebar_save(PAT, [], {"sections": [{"id": "evil"}]})) == 403)
check("NEG applying: a different page body -> 403",
      status_of(lambda: g.guard_page_save(PAT, "pg_k", {"widgets": [{"id": "evil"}]})) == 403)
check("applying: the approved page body passes", status_of(lambda: g.guard_page_save(PAT, "pg_k", dict(PAGE_NEW, _rev=1))) == 200)
check("applying rollback: the page from before, on a page this attempt wrote, passes (T2456)",
      status_of(lambda: g.guard_page_save(PAT, "pg_k", dict(PAGE_OLD, _rev=2))) == 200)
check("NEG applying: a second unbound write on it -> 403",
      status_of(lambda: g.guard_page_save(PAT, "pg_k", {"widgets": [{"id": "evil"}]})) == 403)
check("NEG field update with a DIFFERENT value (2c) -> 403",
      status_of(lambda: g.guard_field_update(PAT, 42, 7, {"name": "Hacked"})) == 403)
check("field update with the approved value passes", status_of(lambda: g.guard_field_update(PAT, 42, 7, {"name": "Qty"})) == 200)
OLD_K = {"field_7": {}}
check("NEG field-meta: the named key with ANOTHER value -> 403",
      status_of(lambda: g.guard_field_meta_put(PAT, 42, {"field_7": {"roleAccess": {"r1": "hidden", "r2": "edit"}}}, OLD_K)) == 403)
check("field-meta: the approved value passes",
      status_of(lambda: g.guard_field_meta_put(PAT, 42, {"field_7": {"roleAccess": {"r1": "edit"}}}, OLD_K)) == 200)

UNDO_K = [{"kind": "sidebar.restore", "before": dict(MENU_OLD, _rev=3), "rev": 4},
          {"kind": "page.restore", "pageId": "pg_k", "before": dict(PAGE_OLD, _rev=0), "rev": 1},
          {"kind": "field.patch", "tableId": 42, "fieldId": 7, "restore": {"name": "Amount"}}]
put_proposal("northwind", "prp_k00000001", status="applied", ops=OPS_K, page_ids=["pg_k"], inverse_ops=UNDO_K)
check("NEG applied: re-sending the APPROVED menu (the audit's replay) -> 403",
      status_of(lambda: g.guard_sidebar_save(PAT, [], dict(MENU_NEW, _rev=9))) == 403)
check("NEG applied: an arbitrary menu -> 403",
      status_of(lambda: g.guard_sidebar_save(PAT, [], {"sections": []})) == 403)
check("undo: the stored menu (rev from the inverse) passes",
      status_of(lambda: g.guard_sidebar_save(PAT, [], dict(MENU_OLD, _rev=4))) == 200)
check("NEG undo: the same restore a second time -> 403 (once)",
      status_of(lambda: g.guard_sidebar_save(PAT, [], dict(MENU_OLD, _rev=4))) == 403)
check("undo: the stored page passes", status_of(lambda: g.guard_page_save(PAT, "pg_k", dict(PAGE_OLD, _rev=1))) == 200)
check("NEG undo: field restore with ANOTHER value -> 403",
      status_of(lambda: g.guard_field_update(PAT, 42, 7, {"name": "Qty"})) == 403)
check("undo: field restore with the stored value passes",
      status_of(lambda: g.guard_field_update(PAT, 42, 7, {"name": "Amount"})) == 200)

print("[K] 2c: high-risk type change and converter bound to the approved VALUES")
put_hr("prp_k00000002", status="applying", op={"kind": "field.type_change", "target": {"tableId": 42, "fieldId": 7},
                                                 "payload": {"type": "number"}})
set_prov("prp_k00000002")
check("NEG approved text->number sent as boolean -> refused",
      status_of(lambda: g.guard_field_update(PAT, 42, 7, {"type": "boolean"})) in (403, 422))
check("approved type passes", status_of(lambda: g.guard_field_update(PAT, 42, 7, {"type": "number"})) == 200)
check("NEG approved type a second time -> refused",
      status_of(lambda: g.guard_field_update(PAT, 42, 7, {"type": "number"})) in (403, 422))
put_hr("prp_k00000003", status="applying", op={"kind": "field.type_change", "target": {"tableId": 42, "fieldId": 7},
                                                 "payload": {"target_type": "single_select"}})
set_prov("prp_k00000003")
check("NEG converter with another target_type -> 403",
      status_of(lambda: g.guard_field_convert(PAT, 42, 7, {"target_type": "text"})) == 403)
check("NEG converter without target_type -> 403", status_of(lambda: g.guard_field_convert(PAT, 42, 7, {})) == 403)
check("converter with the approved target passes",
      status_of(lambda: g.guard_field_convert(PAT, 42, 7, {"target_type": "single_select"})) == 200)

# Wiring: each building route calls its guard. A guard nobody calls is the state
# this section exists to end, so it is read from the route's own source.
print("[I] wiring")
import ast  # noqa: E402


def calls(path, func, name):
    tree = ast.parse(open(os.path.join(ROOT, "backend", path), encoding="utf-8").read())
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == func:
            return any(isinstance(c, ast.Call) and getattr(c.func, "id", "") == name for c in ast.walk(n))
    return None


for path, func, name in (
    ("router_rawdata.py", "create_raw_table", "guard_table_create"),
    ("router_rawdata_fields.py", "create_raw_field", "guard_field_create"),
    ("router_rawdata_fields.py", "update_raw_field", "guard_field_update"),
    ("router_pageconfig.py", "save_page_config", "guard_page_save"),
    ("router_sidebar.py", "save_full_config", "guard_sidebar_save"),
    ("router_recordlayout.py", "put_record_layouts", "guard_record_layout_put"),
    ("router_recordform.py", "put_record_forms", "guard_record_form_put"),
    ("router_rawdata_fields.py", "restore_raw_field", "guard_field_restore"),            # T2227
    ("router_rawdata_fields.py", "restore_raw_table", "guard_table_restore"),            # T2227
    ("router_rawdata_convert.py", "convert_relational_to_select", "guard_field_convert"),  # T2227
):
    check("%s::%s calls %s" % (path, func, name), calls(path, func, name) is True)

print()
if FAILS:
    print(f"{len(FAILS)} FAILED")
    sys.exit(1)
print("all passed")
