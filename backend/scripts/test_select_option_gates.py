#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2441 point 2 + audit part 29 addition: select option routes and the live
account check of sessions.

Calls the REAL route functions of router_baserow_schema with Baserow, the
permission overlay and the audit writer replaced by in-memory fakes, so the test
needs no database. Payloads are the ones from the audit: role1 renames
"W toku" -> "Zatwierdzone" on a field whose editRoles exclude role1.
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
os.environ.setdefault("SESSION_FILE", os.path.join(os.path.dirname(__file__), "_t2441_never_written.json"))

from fastapi import HTTPException  # noqa: E402

from backend import router_baserow_schema as R  # noqa: E402
from backend import permissions_fields as PF  # noqa: E402
from backend import permissions as P  # noqa: E402
from backend import permissions_common as PC  # noqa: E402
from backend import rawdata_common as RC  # noqa: E402

FAILED = []


def check(name, got, want):
    if got == want:
        print(f"  ok  {name}")
    else:
        print(f"  FAIL {name}: got {got!r}, want {want!r}")
        FAILED.append(name)


FIELD = {"id": 501, "table_id": 77, "type": "single_select",
         "select_options": [{"id": 1, "value": "W toku", "color": "blue"},
                            {"id": 2, "value": "Gotowe", "color": "green"}]}
META = {}            # field_col -> {"editRoles": [...], "addRoles": [...]}
WRITES, AUDIT, INVAL = [], [], []
DESIGNER = {"v": False}


def fake_br_j(path, method="GET", body=None, **kw):
    if method == "GET":
        return dict(FIELD, select_options=[dict(o) for o in FIELD["select_options"]])
    WRITES.append(body)
    opts, nid = [], 100
    for o in body["select_options"]:
        o = dict(o)
        if "id" not in o:
            nid += 1
            o["id"] = nid
        opts.append(o)
    return {"select_options": opts}


R._br_j = fake_br_j
R.set_undo_session = lambda *_a, **_k: None
R.require_field_in_tenant = lambda *_a, **_k: FIELD["table_id"]
R._require_option_field = lambda *_a, **_k: None          # visibility: T2371's own gate
PF._field_meta_fields = lambda tid, tenant=None: META
P.field_add_roles = PF.field_add_roles
PC.can_design = lambda current: DESIGNER["v"]
RC.invalidate_schema_cache = lambda tid, fid=None: INVAL.append((tid, fid))
RC._schema_audit = lambda action, tid, fid, detail, current: AUDIT.append((action, detail))

ROLE1 = {"user": {"role": "role1", "roles": ["role1"]}, "role": "role1",
         "tenant_id": "sandbox", "session": {}}
OWNER = {"user": {"role": "owner", "roles": ["owner"]}, "role": "owner",
         "tenant_id": "sandbox", "session": {}}


def call(fn, *a, **k):
    try:
        return 200, fn(*a, **k)
    except HTTPException as e:
        return e.status_code, e.detail


rename = {"options": [{"id": 1, "value": "Zatwierdzone", "color": "blue"},
                      {"id": 2, "value": "Gotowe", "color": "green"}]}

print("1. read-only field (editRoles excludes role1)")
META.clear(); META["field_501"] = {"editRoles": ["role2"]}
code, _ = call(R.manage_select_options, 501, rename, current=ROLE1)
check("role1 rename on edit-blocked field -> 403", code, 403)
code, _ = call(R.add_select_option, 501, {"value": "Nowa"}, current=ROLE1)
check("role1 add on edit-blocked field -> 403", code, 403)
check("nothing written", WRITES, [])

print("2. writable field, addRoles open, role1 is not a designer")
META.clear()
check("adding is off by default -> 403", call(R.add_select_option, 501, {"value": "Inna"}, current=ROLE1)[0], 403)
check("...canAdd says so", call(R.list_select_options, 501, current=ROLE1)[1].get("canAdd"), False)
META["field_501"] = {"allowAddOptions": True}
code, det = call(R.manage_select_options, 501, rename, current=ROLE1)
check("role1 rename -> 403 (schema change)", code, 403)
check("readable message", "ask a designer" in str(det), True)
recolor = {"options": [{"id": 1, "value": "W toku", "color": "red"}, {"id": 2, "value": "Gotowe", "color": "green"}]}
check("role1 recolor -> 403", call(R.manage_select_options, 501, recolor, current=ROLE1)[0], 403)
reorder = {"options": [{"id": 2, "value": "Gotowe", "color": "green"}, {"id": 1, "value": "W toku", "color": "blue"}]}
check("role1 reorder -> 403", call(R.manage_select_options, 501, reorder, current=ROLE1)[0], 403)
add_one = {"options": [{"id": 1, "value": "W toku", "color": "blue"}, {"id": 2, "value": "Gotowe", "color": "green"},
                       {"value": "Nowa", "color": "blue"}]}
code, _ = call(R.manage_select_options, 501, add_one, current=ROLE1)
check("role1 append a new option via PATCH -> 200", code, 200)
code, res = call(R.add_select_option, 501, {"value": "Inna"}, current=ROLE1)
check("role1 POST add -> 200", code, 200)
check("audit rows written", [a for a, _ in AUDIT], ["manage_select_options", "add_select_option"])
check("audit carries before/after", set(AUDIT[0][1]), {"before", "after"})
check("schema cache dropped per write", INVAL, [(77, 501), (77, 501)])

print("3. designer / owner may restructure")
DESIGNER["v"] = True
check("designer rename -> 200", call(R.manage_select_options, 501, rename, current=ROLE1)[0], 200)
DESIGNER["v"] = False
check("owner rename -> 200", call(R.manage_select_options, 501, rename, current=OWNER)[0], 200)

print("4. caps and malformed ids")
check("value > 255 chars -> 400", call(R.add_select_option, 501, {"value": "x" * 256}, current=ROLE1)[0], 400)
many = {"options": FIELD["select_options"] + [{"value": f"n{i}"} for i in range(51)]}
check("51 new options at once -> 400", call(R.manage_select_options, 501, many, current=ROLE1)[0], 400)
huge = {"options": [{"value": f"n{i}"} for i in range(501)]}
check("501 options -> 400", call(R.manage_select_options, 501, huge, current=OWNER)[0], 400)
foreign = {"options": FIELD["select_options"] + [{"id": 999, "value": "x"}]}
check("foreign option id -> 400", call(R.manage_select_options, 501, foreign, current=OWNER)[0], 400)
dropped = {"options": [{"value": "W toku", "color": "blue"}, {"id": 2, "value": "Gotowe", "color": "green"}]}
check("existing option re-sent without id (T2302 shape) -> 403", call(R.manage_select_options, 501, dropped, current=OWNER)[0], 403)

print("5. GET tells the client what it may do")
META.clear(); META["field_501"] = {"editRoles": ["role2"]}
code, res = call(R.list_select_options, 501, current=ROLE1)
check("read-only field: canAdd False", (code, res.get("canAdd"), res.get("canEdit")), (200, False, False))
META.clear(); META["field_501"] = {"allowAddOptions": True}
code, res = call(R.list_select_options, 501, current=ROLE1)
check("writable, not designer: canAdd True, canEdit False", (res.get("canAdd"), res.get("canEdit")), (True, False))

print("6. live account check (deps._check_live_account)")
from backend import deps  # noqa: E402
from backend import session_liveness as SL  # noqa: E402
import auth  # noqa: E402

answers = {}
# T2465: an "ok" answer comes with the account's current rights; without them it is 503.
_RIGHTS = {"role": "role1", "roles": ["role1"], "designer": False, "developer": False}
SL._read = lambda login, tenant: ("ok", _RIGHTS) if answers.get(login) == "ok" else answers.get(login)
revoked = []
auth.revoke_sessions = lambda login, tenant_id=None, except_token=None: revoked.append(login) or 0
for who, ans, want in (("ok@x", "ok", None), ("gone@x", "gone", 401), ("off@x", "inactive", 401),
                       ("reset@x", "must_reset", 401), ("err@x", None, 503)):
    answers[who] = ans
    SL.invalidate()
    try:
        deps._check_live_account({"login": who}, "sandbox")
        got = None
    except HTTPException as e:
        got = e.status_code
    check(f"{ans} -> {want}", got, want)
check("gone and inactive revoke their sessions", revoked, ["gone@x", "off@x"])
answers["stale@x"] = "ok"
SL.invalidate()
SL.status("stale@x", "sandbox")
answers["stale@x"] = None          # lookup fails now, last answer is fresh enough
SL._CACHE[("sandbox", "stale@x")] = (SL._CACHE[("sandbox", "stale@x")][0] - SL.TTL_S - 1, "ok", _RIGHTS)
check("failed lookup reuses a recent answer", SL.status("stale@x", "sandbox"), "ok")
SL.invalidate()
check("invalidate drops it -> unknown", SL.status("stale@x", "sandbox"), None)

if FAILED:
    print(f"\n{len(FAILED)} FAILED: {FAILED}")
    sys.exit(1)
print("\nall assertions passed")
