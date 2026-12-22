#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_t2456_delete_if_seed.py -- T2456 (Gemini re-audit R2-25).
#
# table.delete_if_seed / field.delete_if_empty: the condition was checked by the
# CLIENT only. An `applied` proposal stays applied, so its designer token could
# delete the table / field it once created long after people filled it -- with
# force=true past the 48 h snapshot gate, and again after every restore.
#   A. table: seed only -> passes, once; with force=true -> 403 (T2468: never for a token);
#      rows added / seed rows edited / fields added -> 403, force or not
#   B. field: empty -> passes, once; holds values / not checkable -> 403
#   C. high-risk forward delete: force refused; each delete once
#   D. a cookie session is not guarded
#
#   python3 backend/scripts/test_t2456_delete_if_seed.py
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

from fastapi import HTTPException  # noqa: E402

from backend import pat_inverse_guard as g  # noqa: E402
from backend import provenance as prov  # noqa: E402
from backend import ai_proposals as aip  # noqa: E402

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
_STORE, _USES = {}, {}
prov.get_provenance = lambda: ({"origin": "ai", "proposalId": _PROV["pid"]} if _PROV["pid"] else None)
aip.get = lambda tenant_id, pid: _STORE.get((tenant_id, pid))


def _consume_use(tenant_id, pid, attempt, key, limit):
    k = (tenant_id, pid, str(attempt), key)
    if _USES.get(k, 0) >= limit:
        return False
    _USES[k] = _USES.get(k, 0) + 1
    return True


aip.consume_use = _consume_use
aip.use_count = lambda *a: 0
_ATTEMPT = [0]


def put(pid, *, status, inverse_ops=None, ops=None, risk=None, backup=None):
    _ATTEMPT[0] += 1
    _PROV["pid"] = pid
    _STORE[("sandbox", pid)] = {"id": pid, "status": status, "token_id": "abc123", "risk": risk,
                                "backup": backup, "status_at": "t%d" % _ATTEMPT[0],
                                "inverse_ops": inverse_ops or [], "page_ids": [],
                                "proposal": {"ops": ops or []}}


class Probe:
    """The table as the database holds it NOW (proposal_inverse.BaserowProbe)."""
    rows, edited, fields = 2, 0, [11, 12]

    def row_count(self, tid):
        return self.rows

    def rows_edited(self, tid):
        return self.edited

    def field_ids(self, tid):
        return list(self.fields)


PROBE = Probe()
USAGE = {"checkable": True, "rows_with_value": 0}
try:
    g._probe = lambda current: PROBE
    g._field_usage = lambda current, table_id, field_id: dict(USAGE)
except AttributeError:
    pass

PAT = {"session": {"login": "d@x", "pat": "abc123", "pat_scope": "designer"}, "tenant_id": "sandbox"}
COOKIE = {"session": {"login": "d@x"}, "tenant_id": "sandbox"}
T_INV = [{"kind": "table.delete_if_seed", "tableId": 5, "seeded": 2, "name": "Orders", "fields": [11, 12]}]
F_INV = [{"kind": "field.delete_if_empty", "tableId": 5, "fieldId": 77, "name": "Note", "type": "text"}]


def tdel(force=False):
    try:
        return status_of(lambda: g.guard_table_delete(PAT, 5, force))
    except TypeError:          # the code before T2456 took no `force`
        return status_of(lambda: g.guard_table_delete(PAT, 5))


def fdel():
    try:
        return status_of(lambda: g.guard_field_delete(PAT, 77, 5))
    except TypeError:
        return status_of(lambda: g.guard_field_delete(PAT, 77))


print("[A] table.delete_if_seed")
put("prp_t", status="applied", inverse_ops=T_INV)
check("NEG T2468: force=true on a seed-only table -> 403", tdel(force=True) == 403)
check("seed only: the undo's delete passes", tdel() == 200)
check("NEG R2-25: the same delete again (after a restore) -> 403", tdel() == 403)
put("prp_t", status="applied", inverse_ops=T_INV)
PROBE.rows = 40
check("NEG R2-25: the table now holds 38 more rows -> 403", tdel() == 403)
check("NEG R2-25: ...and force=true does not change that -> 403", tdel(force=True) == 403)
PROBE.rows, PROBE.edited = 2, 1
check("NEG a seed row was typed into (count unchanged) -> 403", tdel() == 403)
PROBE.edited, PROBE.fields = 0, [11, 12, 13]
check("NEG a field was added after the create -> 403", tdel() == 403)
PROBE.fields = [11, 12]
check("back to seed only: passes (the refusals took no use)", tdel() == 200)
put("prp_t", status="failed", inverse_ops=T_INV)
check("undo of a stopped apply (failed + stored inverse) passes", tdel() == 200)
put("prp_t", status="applying", inverse_ops=T_INV)
check("NEG still applying: no table delete through the inverse -> 403", tdel() == 403)

print("[B] field.delete_if_empty")
put("prp_f", status="applied", inverse_ops=F_INV)
check("empty column: the undo's delete passes", fdel() == 200)
check("NEG R2-25: the same delete again -> 403", fdel() == 403)
put("prp_f", status="applied", inverse_ops=F_INV)
USAGE["rows_with_value"] = 311
check("NEG R2-25: the column holds values in 311 rows -> 403", fdel() == 403)
USAGE.update(rows_with_value=None, checkable=False)
check("NEG emptiness cannot be proven -> 403", fdel() == 403)
USAGE.update(rows_with_value=0, checkable=True)
check("empty again: passes", fdel() == 200)

print("[C] the high-risk forward delete")
OP_T = [{"kind": "table.delete", "target": {"tableId": 5}, "payload": {}}]
put("prp_h", status="applying", ops=OP_T, risk="high", backup={"x": 1})
check("NEG force=true on the locked table.delete -> 403", tdel(force=True) == 403)
check("the locked table.delete passes without force", tdel() == 200)
check("NEG a second delete under the same lock -> 403", tdel() == 403)
OP_F = [{"kind": "field.delete", "target": {"tableId": 5, "fieldId": 77}, "payload": {}}]
put("prp_h", status="applying", ops=OP_F, risk="high", backup={"x": 1})
check("the locked field.delete passes", fdel() == 200)
check("NEG a second delete under the same lock -> 403", fdel() == 403)

print("[D] cookie session")
PROBE.rows = 999
check("a person in Raw Data is not guarded", status_of(lambda: g.guard_table_delete(COOKIE, 5, True)) == 200)

print()
if FAILS:
    print("FAILED: %d" % len(FAILS))
    for f in FAILS:
        print("  - " + f)
    sys.exit(1)
print("OK")
