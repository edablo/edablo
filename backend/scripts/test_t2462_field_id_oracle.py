#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2462 R2-08: option routes answer the same for a foreign and a missing field, before Baserow;
manual orders need a way to the table
(second Gemini audit, 2026-12-18). No database: fakes in memory.

Run: python3 backend/scripts/test_t2462_field_id_oracle.py
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
os.environ.setdefault("SESSION_FILE", os.path.join(os.path.dirname(__file__), "_t2462_never_written.json"))

from fastapi import HTTPException  # noqa: E402

FAILED = []


def check(name, got, want):
    print(("  ok  " if got == want else "  FAIL ") + name + ("" if got == want else ": got %r, want %r" % (got, want)))
    if got != want:
        FAILED.append(name)


def call(fn, *a, **k):
    try:
        res = fn(*a, **k)
        return 200, res
    except HTTPException as e:
        return e.status_code, e.detail


ROLE1 = {"user": {"role": "role1", "roles": ["role1"]}, "role": "role1", "tenant_id": "sandbox",
         "session": {"login": "a@example.com"}}
OWNER = {"user": {"role": "owner", "roles": ["owner"]}, "role": "owner", "tenant_id": "sandbox",
         "session": {"login": "o@example.com"}}

print("R2-08 field ids and manual orders")
from backend import router_baserow_schema as S  # noqa: E402
from backend import router_manualorder as M  # noqa: E402
from backend import tenant_ids as TI  # noqa: E402
from backend import table_reach as TR  # noqa: E402

ASKED = []
FIELDS = {501: 77, 900: 88}      # 77 is ours, 88 another company's


def fake_field(path, method="GET", body=None, **k):
    ASKED.append(path)
    fid = int(path.rstrip("/").rsplit("/", 1)[1])
    if fid not in FIELDS:
        raise HTTPException(404, "ERROR_FIELD_DOES_NOT_EXIST")
    return {"id": fid, "table_id": FIELDS[fid], "type": "text"}


def fake_tenant(tid, tenant_id):
    if int(tid) != 77:
        raise HTTPException(404, "Table not found")


S._br_j = fake_field
S.require_table_in_tenant = fake_tenant
TI.require_table_in_tenant = fake_tenant
TI._field_table = lambda fid, cur=None: FIELDS.get(fid)
S._require_option_field = lambda *a, **k: None
for label, fn, args in (("GET", S.list_select_options, ()),
                        ("POST", S.add_select_option, ({"value": "x"},)),
                        ("PATCH", S.manage_select_options, ({"options": [{"value": "x"}]},))):
    ASKED.clear()
    foreign = call(fn, 900, *args, current=OWNER)
    missing = call(fn, 901, *args, current=OWNER)
    check("%s: another company's field and a missing one answer the same" % label, foreign, missing)
    check("%s: ...404, and Baserow is not asked" % label, (foreign[0], ASKED), (404, []))
    check("%s: CONTROL our own field gets past the gate" % label, call(fn, 501, *args, current=OWNER)[0], 400)

M.require_table_in_tenant = lambda *a, **k: None
M._read = lambda path: None


def no_way(current, tid):
    raise HTTPException(403, "No access to this table")


_reach = TR.require_table_reachable
for mod in (TR, M):
    mod.require_table_reachable = no_way
check("manual orders of a table the role has no way to -> 403", call(M.get_manual_orders, "77", user=ROLE1)[0], 403)
for mod in (TR, M):
    mod.require_table_reachable = lambda current, tid: None
check("CONTROL a reachable table -> 200", call(M.get_manual_orders, "77", user=ROLE1)[0], 200)
TR.require_table_reachable = _reach

print("FAILED: %d" % len(FAILED) if FAILED else "all ok")
sys.exit(1 if FAILED else 0)
