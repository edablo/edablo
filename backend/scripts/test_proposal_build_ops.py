#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_proposal_build_ops.py
# T2071 (AI Builder C) -- the BUILD ops of the Proposal contract, and the
# server-side SEMANTIC validation that rejects a proposal whole.
# Run from repo root:  python3 backend/scripts/test_proposal_build_ops.py
#
# Pure stdlib: proposal.py imports nothing at module level, and the semantic
# rules take a CONTEXT object (tenant / role / files / structure answers), so
# this suite passes a fake and checks the RULES -- which op is refused, for
# which reason, and that one bad op poisons the lot. The live answers
# (LiveContext) are exercised by the route in test_proposal_contract.py's
# routing check and by the sandbox run the ticket's Verify requires (KL-1033:
# a stub proves the caller, never the call).
#
# What is asserted as ABSENT is as important as what is present: the delete
# routes and the LIVE publish are on no list, on both sides of the mirror
# (test_proposal_mirror.py reads the JS; this file reads the Python), so the
# day one of them is wanted it arrives as its own kind with its own review.
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.proposal import (                               # noqa: E402
    ALLOWED_OPS, BUILD_KINDS, NEVER_ALLOWED, FIELD_UPDATE_FORBIDDEN_KEYS, HIGH_RISK_KINDS,
    HIGH_RISK_OFF_MSG, high_risk_op,
    OpError, endpoint_allowed, validate_op, validate_proposal,
    validate_proposal_semantic, normalise_origin,
)
from backend.provenance import from_headers, headers_for, stamp, set_provenance, reset_provenance  # noqa: E402

FAILS = []


def check(name, cond):
    print(('PASS ' if cond else 'FAIL ') + name)
    if not cond:
        FAILS.append(name)


def refused(fn, *a, **kw):
    try:
        fn(*a, **kw)
        return None
    except OpError as e:
        return str(e)


# ════════════════════════════════════════════════════════════════
# A. the kinds exist, each with ONE executable shape
# ════════════════════════════════════════════════════════════════
for k in BUILD_KINDS:
    check('kind on the allowlist: %s' % k, k in ALLOWED_OPS and len(ALLOWED_OPS[k]) >= 1)

check('every delete / publish route is on NO list (NEVER_ALLOWED)',
      not any(endpoint_allowed(k, m, p) for (m, p, _why) in NEVER_ALLOWED for k in ALLOWED_OPS))
check('row.delete is not a KIND (T2113 shipped field.delete / table.delete as high-risk kinds)',
      "row.delete" not in ALLOWED_OPS and all(k in ALLOWED_OPS for k in HIGH_RISK_KINDS))
check('high-risk kinds are NOT build kinds (a designer token never runs them)',
      not set(HIGH_RISK_KINDS) & set(BUILD_KINDS))


def op(kind, endpoint, method, target, payload):
    return {"kind": kind, "endpoint": endpoint, "method": method, "target": target, "payload": payload}


T_CREATE = op("table.create", "/api/raw/tables", "POST", {"name": "Orders"}, {"name": "Orders"})
F_CREATE = op("field.create", "/api/raw/tables/{table_id}/fields", "POST",
              {"tableId": 938}, {"name": "Delivery date", "type": "date"})
F_UPDATE = op("field.update", "/api/raw/tables/{table_id}/fields/{field_id}", "PATCH",
              {"tableId": 938, "fieldId": 7012}, {"name": "Delivery"})
P_CREATE = op("page.create", "/api/page-config/{page_id}", "POST",
              {"pageId": "x_new"}, {"_v": 3, "views": []})
P_SAVE = op("page.save", "/api/page-config/{page_id}", "POST",
            {"pageId": "x_old"}, {"_v": 3, "views": []})
S_SAVE = op("sidebar.save", "/api/sidebar/config/full", "POST", {"tenant": "sandbox"}, {"sections": []})
L_SAVE = op("record_layout.save", "/api/record-layouts/{table_id}", "PUT", {"tableId": 938}, {"_v": 1, "layouts": []})

for o in (T_CREATE, F_CREATE, F_UPDATE, P_CREATE, P_SAVE, S_SAVE, L_SAVE):
    check('well-formed %-18s passes the allowlist' % o["kind"], refused(validate_op, o) is None)

# ---- field.update: the type is the line (Verify 7) --------------------------
typed = refused(validate_op, dict(F_UPDATE, payload={"name": "x", "type": "text"}))
check('field.update with a TYPE change is refused', typed is not None)
check('...and the refusal says why (data, not policy)', typed and 'type' in typed and 'cell' in typed)
check('field.update with primary= is refused', refused(validate_op, dict(F_UPDATE, payload={"primary": True})) is not None)
check('field.update with an empty payload is refused', refused(validate_op, dict(F_UPDATE, payload={})) is not None)
check('the forbidden keys are named in one tuple the client mirrors',
      set(FIELD_UPDATE_FORBIDDEN_KEYS) == {"type", "primary"})
check('a build op with a LIST payload is refused', refused(validate_op, dict(F_CREATE, payload=[1])) is not None)

# ---- origin: a hash, never the prompt (item 8) ------------------------------
check('origin with promptHash passes',
      normalise_origin({"feature": "builder", "instance": "connector piotr",
                        "promptHash": "a" * 64, "requestedBy": "jan"})["promptHash"] == "a" * 64)
check('origin carrying the PROMPT TEXT is refused',
      refused(normalise_origin, {"prompt": "dodaj tabele zamowien dla Jana Kowalskiego"}) is not None)
check('origin with a non-hex promptHash is refused',
      refused(normalise_origin, {"promptHash": "the prompt itself"}) is not None)
check('origin of another kind is refused', refused(normalise_origin, {"kind": "human"}) is not None)
check('validate_proposal carries origin through',
      validate_proposal({"ops": [T_CREATE], "origin": {"instance": "x"}})["origin"]["instance"] == "x")
check('validate_proposal without origin -> None (a human-era proposal still validates)',
      validate_proposal({"ops": [T_CREATE]})["origin"] is None)


# ════════════════════════════════════════════════════════════════
# B. semantic validation against a FAKE tenant
# ════════════════════════════════════════════════════════════════
class Ctx:
    """Table 938 (fields 7012 Name, 7013 Secret[hidden for this role]),
    table 999 outside the tenant, page x_old exists, x_new does not."""
    def __init__(self, hidden=("7013",), structure_errors=None):
        self.hidden = set(hidden)
        self._serrs = structure_errors or {}
        self.calls = []

    def visible_fields(self, tid):
        self.calls.append(("visible_fields", tid))
        if int(tid) != 938:
            return None
        allf = {7012: {"id": "field_7012", "title": "Name"},
                7013: {"id": "field_7013", "title": "Secret"},
                7014: {"id": "field_7014", "title": "Address"}}
        return {fid: f for fid, f in allf.items() if str(fid) not in self.hidden}

    def page_exists(self, pid):
        return pid == "x_old"

    def structure_errors(self, kind, payload):
        return list(self._serrs.get(kind, []))

    # T2113
    high_risk = True

    def high_risk_enabled(self):
        return self.high_risk

    primary_ids = ()

    def field_def(self, tid, fid):
        d = {7012: {"id": 7012, "type": "number", "name": "Name"},
             7013: {"id": 7013, "type": "link_row", "name": "Secret"},
             7014: {"id": 7014, "type": "text", "name": "Address"}}.get(int(fid))
        return dict(d, primary=int(fid) in self.primary_ids) if d else None

    # T2116: the current settings of a field
    meta = {}

    def field_meta_entry(self, tid, fid):
        return dict(self.meta.get(int(fid), {}))


def sem(ops, ctx=None, **extra):
    ctx = ctx or Ctx()
    return refused(validate_proposal_semantic, {"ops": ops, **extra}, ctx)


check('a whole valid build proposal passes semantics',
      sem([T_CREATE, F_CREATE, F_UPDATE, P_CREATE, P_SAVE, S_SAVE, L_SAVE]) is None)

# Verify 4: ONE op naming a field hidden for the role -> the WHOLE proposal
# is refused with a list of reasons; nothing is "applied as far as possible".
hidden_update = dict(F_UPDATE, target={"tableId": 938, "fieldId": 7013})
r = sem([T_CREATE, hidden_update, P_CREATE])
check('one op on a hidden field rejects the WHOLE proposal', r is not None)
check('the rejection names the op index and the field', r and 'ops[1]' in r and '7013' in r)
check('the rejection is a LIST the client can show (one line per reason)', r and r.startswith('proposal rejected (1 reason'))

r = sem([dict(F_CREATE, target={"tableId": 999})])
check('a table outside the tenant is refused', r and '999' in r and 'tenant' in r)
r = sem([op("row.update", "/api/baserow/tables/{table_id}/data/{row_id}", "PATCH",
            {"tableId": 938, "rowId": 1}, {"Secret": "x"})])
check('row.update on a hidden field (by TITLE) is refused', r and 'Secret' in r)
r = sem([op("row.update", "/api/baserow/tables/{table_id}/data/{row_id}", "PATCH",
            {"tableId": 938, "rowId": 1}, {"field_7013": "x"})])
check('row.update on a hidden field (by field_N) is refused', r and 'field_7013' in r)
check('row.update on a visible field passes',
      sem([op("row.update", "/api/baserow/tables/{table_id}/data/{row_id}", "PATCH",
              {"tableId": 938, "rowId": 1}, {"Name": "x"})]) is None)

# Two different undos need two different kinds, so each refuses the other's case.
r = sem([dict(P_CREATE, target={"pageId": "x_old"})])
check('page.create on an EXISTING page is refused (that is a page.save)', r and 'already exists' in r)
r = sem([dict(P_SAVE, target={"pageId": "x_new"})])
check('page.save on a MISSING page is refused (that is a page.create)', r and 'does not exist' in r)
# T2115: a duplicated widget id is refused at PREVIEW, in the executor's 422 wording.
def _pg(*ids):
    return {"_v": 3, "views": [{"label": "Main", "sections": [{"body": {"layout": [{"id": i} for i in ids]}}]}]}
r = sem([dict(P_SAVE, payload=_pg("w1", "w1"))])
check('page.save with a duplicated widget id is refused and names the id', r and "widget id 'w1' appears 2 times" in r)
r = sem([dict(P_CREATE, payload=_pg("w1", "w1"))])
check('page.create with a duplicated widget id is refused', r and "widget id 'w1'" in r)
check('page.save with unique widget ids passes', sem([dict(P_SAVE, payload=_pg("w1", "w2"))]) is None)

dup = op("page.create", "/api/page-config/{page_id}/duplicate", "POST", {"pageId": "x_new"}, {"from": "x_old"})
check('page.create via duplicate of an existing source passes', sem([dup]) is None)
r = sem([dict(dup, payload={"from": "x_gone"})])
check('page.create via duplicate of a MISSING source is refused', r and 'from' in r)

r = sem([dict(F_CREATE, payload={"name": "x"})])
check('field.create without a type is refused', r and 'type' in r)
r = sem([dict(F_CREATE, payload={"name": "Where", "type": "location"})])
check('T2570: field.create of a type that does not exist names the known ones and the way for an address',
      r and "'location' is not a field type" in r and 'long_text' in r and 'field_meta.save' in r)
SEL = {"name": "Currency", "type": "single_select", "select_options": [{"value": "EUR", "color": "blue"}]}
r = sem([dict(F_CREATE, payload=dict(SEL, single_select_default="EUR"))])
check('T2570: a default option given by NAME is refused before the review', r and 'numeric id' in r)
check('... without a default, or with a number, it passes',
      sem([dict(F_CREATE, payload=SEL)]) is None and sem([dict(F_CREATE, payload=dict(SEL, single_select_default=3))]) is None)
r = sem([dict(F_CREATE, payload={"name": "Link", "type": "link_row", "link_row_table_id": 999})])
check('field.create linking OUTSIDE the tenant is refused', r and '999' in r)
r = sem([dict(T_CREATE, payload={"name": "  "})])
check('table.create without a name is refused', r and 'name' in r)

# The T2069 structure contract runs on every stored config, and its errors
# arrive in the same list, prefixed by the op.
r = sem([P_CREATE, S_SAVE], Ctx(structure_errors={"page": ["$.views: must be a list"]}))
check('a structure error from the schema rejects the proposal', r and '$.views' in r and 'ops[0] page.create' in r)
r = sem([P_SAVE, L_SAVE], Ctx(structure_errors={"record_layout": ["$._rev: read-only"]}))
check('...for record layouts too, on the right op', r and 'ops[1] record_layout.save' in r)
check('the duplicate route carries no config, so no structure check runs on it',
      sem([dup], Ctx(structure_errors={"page": ["would fire"]})) is None)

# Every reason, not the first: three bad ops -> three reasons.
r = sem([dict(F_CREATE, target={"tableId": 999}), hidden_update, dict(T_CREATE, payload={"name": ""})])
check('ALL reasons are listed, not just the first', r and r.startswith('proposal rejected (3 reasons') and r.count('\n- ') == 3)

# The allowlist still runs first: a bad route never reaches the semantics.
ctx = Ctx()
r = refused(validate_proposal_semantic,
            {"ops": [dict(T_CREATE, endpoint="/api/raw/tables/{table_id}")]}, ctx)
check('an off-list route is refused BEFORE any tenant lookup', r is not None and not ctx.calls)


# ════════════════════════════════════════════════════════════════
# C. provenance: headers -> stamp, hash only
# ════════════════════════════════════════════════════════════════
hdrs = [(b"host", b"x"), (b"x-edablo-origin", b"ai"), (b"x-edablo-origin-feature", b"builder"),
        (b"x-edablo-origin-instance", b"connector piotr"), (b"x-edablo-origin-prompt-hash", b"AB" * 16),
        (b"x-edablo-origin-proposal", b"p-17")]
prov = from_headers(hdrs)
check('headers parse into the stored object', prov == {
    "origin": "ai", "feature": "builder", "instance": "connector piotr",
    "promptHash": "ab" * 16, "proposalId": "p-17"})
check('no origin header -> None (a human click)', from_headers([(b"x-edablo-origin-feature", b"builder")]) is None)
check('an unknown origin value -> None, not stored', from_headers([(b"x-edablo-origin", b"human")]) is None)
check('a prompt-shaped "hash" is dropped, not stored',
      "promptHash" not in from_headers([(b"x-edablo-origin", b"ai"), (b"x-edablo-origin-prompt-hash", b"dodaj tabele")]))
check('there is NO header that carries prompt text',
      from_headers([(b"x-edablo-origin", b"ai"), (b"x-edablo-origin-prompt", b"secret text")]) == {"origin": "ai"})

tok = set_provenance(prov)
try:
    stamped = stamp({"field_1": {"old": 1, "new": 2}})
    check('stamp() folds the provenance under __origin__ beside the field keys',
          stamped["__origin__"] == prov and stamped["field_1"] == {"old": 1, "new": 2})
    check('the stamped row contains the HASH and no prompt text',
          "dodaj" not in str(stamped) and stamped["__origin__"]["promptHash"] == "ab" * 16)
finally:
    reset_provenance(tok)
check('stamp() without provenance returns the payload untouched', stamp({"a": 1}) == {"a": 1})
check('headers_for() is the inverse the connector uses',
      from_headers(headers_for({"kind": "ai", "feature": "builder", "promptHash": "ab" * 16,
                                "instance": "connector piotr", "proposalId": "p-17"})) ==
      {"origin": "ai", "feature": "builder", "instance": "connector piotr",
       "promptHash": "ab" * 16, "proposalId": "p-17"})

# ════════════════════════════════════════════════════════════════
# E. T2113: the high-risk kinds -- alone, loud, gated by the tenant switch
# ════════════════════════════════════════════════════════════════
print()
print('[E] T2113 high-risk ops')
TYPE_CHANGE = op("field.type_change", "/api/raw/tables/{table_id}/fields/{field_id}", "PATCH",
                 {"tableId": 938, "fieldId": 7012}, {"type": "text"})
F_DELETE = op("field.delete", "/api/raw/tables/{table_id}/fields/{field_id}", "DELETE",
              {"tableId": 938, "fieldId": 7012}, None)
T_DELETE = op("table.delete", "/api/raw/tables/{table_id}", "DELETE", {"tableId": 938}, None)

n = validate_proposal({"ops": [TYPE_CHANGE], "risk": "low"})
check('a high-risk op forces risk high whatever the issuer wrote', n["risk"] == "high")
check('high_risk_op finds it', high_risk_op(n)["kind"] == "field.type_change")
check('high_risk_op is None for a build proposal', high_risk_op(validate_proposal({"ops": [T_CREATE]})) is None)
r = refused(validate_proposal, {"ops": [TYPE_CHANGE, F_CREATE]})
check('a high-risk op bundled with another op is refused', r and 'ONLY op' in r)
r = refused(validate_proposal, {"ops": [F_DELETE, T_DELETE]})
check('two high-risk ops together are refused too', r and 'ONLY op' in r)
check('field.type_change without payload.type refused',
      'payload.type' in (refused(validate_op, dict(TYPE_CHANGE, payload={"name": "x"})) or ''))
check('field.type_change may not touch primary',
      'primary' in (refused(validate_op, dict(TYPE_CHANGE, payload={"type": "text", "primary": True})) or ''))
check('field.delete with a payload refused',
      'no payload' in (refused(validate_op, dict(F_DELETE, payload={"x": 1})) or ''))
check('the DELETE routes are allowed ONLY under their own kind',
      endpoint_allowed("field.delete", "DELETE", "/api/raw/tables/{table_id}/fields/{field_id}")
      and not endpoint_allowed("field.update", "DELETE", "/api/raw/tables/{table_id}/fields/{field_id}")
      and not endpoint_allowed("table.create", "DELETE", "/api/raw/tables/{table_id}"))
check('field.update still refuses type (the way to it is field.type_change)',
      'field.type_change' in (refused(validate_op, dict(F_UPDATE, payload={"type": "text"})) or ''))

check('semantic: valid type change passes with the switch on', sem([TYPE_CHANGE]) is None)
check('semantic: valid field delete passes', sem([F_DELETE]) is None)
check('semantic: valid table delete passes', sem([T_DELETE]) is None)
off = Ctx(); off.high_risk = False
r = sem([TYPE_CHANGE], ctx=off)
check('semantic: tenant switch OFF refuses with the switch named', r and 'Workspace > AI' in r and HIGH_RISK_OFF_MSG in r)
check('semantic: the switch does not touch build ops', sem([T_CREATE, F_CREATE], ctx=off) is None)
prim = Ctx(); prim.primary_ids = (7012,)
r = sem([F_DELETE], ctx=prim)
check('semantic: deleting the primary field refused', r and 'primary' in r)
r = sem([TYPE_CHANGE], ctx=prim)
check('semantic: converting the primary field refused', r and 'primary' in r)
r = sem([dict(TYPE_CHANGE, payload={"type": "number"})])
check('semantic: a type change to the SAME type refused', r and 'already has type' in r)
r = sem([dict(TYPE_CHANGE, target={"tableId": 938, "fieldId": 7013})])
check('semantic: a hidden field cannot be converted', r and '7013' in r)
r = sem([dict(T_DELETE, target={"tableId": 999})])
check('semantic: a table outside the tenant cannot be deleted', r and '999' in r)

# ════════════════════════════════════════════════════════════════
# F. T2116 field_meta.save -- EDABLO's per-field settings
# ════════════════════════════════════════════════════════════════
print('[F] T2116 field_meta.save')
FM = op("field_meta.save", "/api/field-meta/{table_id}", "PUT",
        {"tableId": 938, "fieldId": 7014}, {"location": True})
check('field_meta.save is a build kind (a designer token may carry it)', "field_meta.save" in BUILD_KINDS)
check('field_meta.save is NOT high-risk (it rewrites no cell)', "field_meta.save" not in HIGH_RISK_KINDS)
check('valid: location on a text field', refused(validate_proposal, {"ops": [FM]}) is None and sem([FM]) is None)
check('valid: bundles with build ops (not a lone op)', sem([F_CREATE, FM]) is None)
r = refused(validate_proposal, {"ops": [dict(FM, payload={})]})
check('refused: empty payload', r and 'empty' in r)
r = refused(validate_proposal, {"ops": [dict(FM, payload={"fields": {"field_7014": {"location": True}}})]})
check('refused: the whole envelope instead of one field', r and 'envelope' in r)
r = refused(validate_proposal, {"ops": [dict(FM, payload={"isMap": True})]})
check('refused: an unknown setting, named', r and 'isMap' in r)
r = refused(validate_proposal, {"ops": [dict(FM, endpoint="/api/field-meta/{table_id}", method="POST")]})
check('refused: another method on the route', r and 'allowlist' in r)
r = sem([dict(FM, target={"tableId": 938, "fieldId": 7012})])
check('semantic: location on a NUMBER field refused, with the types it fits', r and 'location' in r and 'number' in r and 'long_text' in r)
check('semantic: switching location OFF on a number field is not a type error',
      sem([dict(FM, target={"tableId": 938, "fieldId": 7012}, payload={"location": None})]) is None)
r = sem([dict(FM, target={"tableId": 938, "fieldId": 7013})])
check('semantic: a field hidden for the role refused', r and '7013' in r and 'visible' in r)
r = sem([dict(FM, target={"tableId": 938})])
check('semantic: target.fieldId missing refused', r and 'fieldId' in r)
r = sem([dict(FM, target={"tableId": 999, "fieldId": 7014})])
check('semantic: a table outside the tenant refused', r and '999' in r)
r = sem([dict(FM, payload={"location": "yes"})])
check('semantic: a value the normaliser drops is refused (no silent no-op)', r and 'not a valid value' in r)
r = sem([dict(FM, payload={"roleAccess": ["nobody_role"]})])
check('semantic: validate_field_meta / normaliser refuses unknown roles', r is not None)
ctx = Ctx(); ctx.meta = {7014: {"allowAddLinked": True}}
check('semantic: a companion key judged against the CURRENT entry (displayLabel kept)',
      sem([dict(FM, payload={"displayLabel": "Delivery address"})], ctx=ctx) is None)

print()
if FAILS:
    print('FAILED %d:' % len(FAILS))
    for f in FAILS:
        print('  - ' + f)
    sys.exit(1)
print('proposal build ops OK (%d build kinds, %d never-allowed routes)' % (len(BUILD_KINDS), len(NEVER_ALLOWED)))
