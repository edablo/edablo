#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_t2456_create_bound.py -- T2456 (Gemini re-audit R2-26).
#
# While a proposal with ONE table.create / field.create sat in `applying`, its
# designer token could POST /api/raw/tables and POST .../fields any number of
# times with any definition: the guard asked only "is there such an op".
#   A. table: the approved payload passes once per op; a second one, another
#      name, another base, extra fields, no body -> 403
#   B. field: the approved payload on the approved table passes once per op;
#      another definition, another table, a second one -> 403
#   C. two identical ops = two creates, not three
#   D. a cookie session is not guarded; not `applying` -> 403
#
#   python3 backend/scripts/test_t2456_create_bound.py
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


def put(pid, *, status, ops):
    _ATTEMPT[0] += 1
    _PROV["pid"] = pid
    _STORE[("sandbox", pid)] = {"id": pid, "status": status, "token_id": "abc123",
                                "status_at": "t%d" % _ATTEMPT[0], "inverse_ops": [],
                                "page_ids": [], "proposal": {"ops": ops}}


PAT = {"session": {"login": "d@x", "pat": "abc123", "pat_scope": "designer"}, "tenant_id": "sandbox"}
COOKIE = {"session": {"login": "d@x"}, "tenant_id": "sandbox"}


def tcreate(body, who=PAT):
    try:
        return status_of(lambda: g.guard_table_create(who, body))
    except TypeError:          # the code before T2456 took no body
        return status_of(lambda: g.guard_table_create(who))


def fcreate(table_id, body, who=PAT):
    try:
        return status_of(lambda: g.guard_field_create(who, table_id, body))
    except TypeError:
        return status_of(lambda: g.guard_field_create(who, table_id))


print("[A] table.create")
T_PAY = {"name": "Orders"}
put("prp_t", status="applying", ops=[{"kind": "table.create", "target": {}, "payload": T_PAY}])
check("NEG R2-26: another name -> 403", tcreate({"name": "Spam 1"}) == 403)
check("NEG R2-26: the approved name in ANOTHER base -> 403", tcreate({"name": "Orders", "app_id": 999}) == 403)
check("NEG R2-26: the approved name with 200 unapproved fields -> 403",
      tcreate({"name": "Orders", "fields": [{"name": "f%d" % i, "type": "text"} for i in range(200)]}) == 403)
check("NEG no body at all -> 403", tcreate(None) == 403)
check("the approved payload passes", tcreate({"name": "Orders"}) == 200)
check("NEG R2-26: the approved payload a SECOND time -> 403", tcreate({"name": "Orders"}) == 403)

print("[B] field.create")
F_PAY = {"name": "Qty", "type": "number", "number_decimal_places": 0}
put("prp_f", status="applying", ops=[{"kind": "field.create", "target": {"tableId": 42}, "payload": F_PAY}])
check("NEG R2-26: another definition (a formula) -> 403",
      fcreate(42, {"name": "Qty", "type": "formula", "formula": "1"}) == 403)
check("NEG R2-26: another name -> 403", fcreate(42, dict(F_PAY, name="Spam")) == 403)
check("NEG the approved field on ANOTHER table -> 403", fcreate(43, dict(F_PAY)) == 403)
check("the approved payload passes (key order does not matter)",
      fcreate(42, {"type": "number", "number_decimal_places": 0, "name": "Qty"}) == 200)
check("NEG R2-26: the approved payload a SECOND time -> 403", fcreate(42, dict(F_PAY)) == 403)

print("[C] two identical ops")
put("prp_c", status="applying", ops=[{"kind": "field.create", "target": {"tableId": 42}, "payload": F_PAY},
                                     {"kind": "field.create", "target": {"table_id": "42"}, "payload": F_PAY},
                                     {"kind": "field.create", "target": {"tableId": 43}, "payload": F_PAY}])
check("first passes", fcreate(42, dict(F_PAY)) == 200)
check("second passes", fcreate(42, dict(F_PAY)) == 200)
check("NEG third -> 403 (the op on table 43 is not this table's)", fcreate(42, dict(F_PAY)) == 403)
check("table 43 has its own one", fcreate(43, dict(F_PAY)) == 200)

print("[D] who and when")
check("a person in Raw Data is not guarded", tcreate({"name": "Anything"}, COOKIE) == 200
      and fcreate(42, {"name": "x", "type": "text"}, COOKIE) == 200)
put("prp_t", status="applied", ops=[{"kind": "table.create", "target": {}, "payload": T_PAY}])
check("NEG applied (not applying): the approved payload -> 403", tcreate({"name": "Orders"}) == 403)
put("prp_t", status="applying", ops=[{"kind": "page.save", "target": {"pageId": "p"}, "payload": {}}])
check("NEG a proposal with no table.create -> 403", tcreate({"name": "Orders"}) == 403)

print()
if FAILS:
    print("FAILED: %d" % len(FAILS))
    for f in FAILS:
        print("  - " + f)
    sys.exit(1)
print("OK")
