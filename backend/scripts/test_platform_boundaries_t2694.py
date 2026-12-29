#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2694: what belongs to the operator stays with the operator, without a database.

  1. a Baserow key reads the customer registry and the usage history, never writes them
  2. a restore of rows or tables never writes those two
  3. Baserow's older key for a link target is checked like the current one

Run: python3 backend/scripts/test_platform_boundaries_t2694.py
"""
import os
import sys
import time

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

_STRICT = os.environ.get("EDABLO_STRICT_IMPORTS") == "1"
try:
    from fastapi import HTTPException
    from backend import platform_tables as PT
    from backend import router_rawdata_fields as RF
    from backend import router_tokens as RT
    from backend import tenant_context as TC
    from backend import tenant_manager as TM
except Exception as e:                                  # noqa: BLE001
    print(f"{'FAIL' if _STRICT else 'SKIP'} test_platform_boundaries_t2694: backend import unavailable ({e})")
    sys.exit(1 if _STRICT else 0)

FAILS = []


def check(name, cond, detail=""):
    print(("  ok   " if cond else "  FAIL ") + name + ("" if cond else " " + str(detail)))
    if not cond:
        FAILS.append(name)


def status(fn, *a):
    try:
        fn(*a)
        return None
    except HTTPException as e:
        return e.status_code


TM.is_management_tenant = lambda t: t == "edablo"
PT._CACHE["edablo"] = (time.monotonic() + 3600, {"tenants": 935, "Plans": 1282, "Tenant usage": 1283})

print("[1] Baserow keys")
RT._tenant_table_ids = lambda t: {10, 935, 1282, 1283}
everything = {op: True for op in RT._PERM_OPS}
got = RT._safe_scopes("edablo", everything, None)
check("All tables: read reaches the registry and the usage history", got["read"] == [10, 935, 1282, 1283], got)
check("All tables: no write reaches them; Plans stays editable",
      all(got[op] == [10, 1282] for op in ("create", "update", "delete")), got)
check("a key narrowed to the registry cannot be given a write on it",
      status(RT._safe_scopes, "edablo", {"update": True}, {"update": [935]}) == 422)
ro = PT.machine_row_table_ids("edablo")
row = {"id": 1, "name": "n8n", "baserow_token_id": 7}
shown = RT._serialize(row, {7: everything}, {7: got}, {10, 935, 1282, 1283}, ro)
check("such a key is still drawn as All tables, not as mixed",
      shown["tables"] is None and not shown.get("mixed"), shown)
only_write = {"create": True, "read": False, "update": False, "delete": False}
shown = RT._serialize(row, {7: only_write}, {7: {"create": [10, 1282]}}, {10, 935, 1282, 1283}, ro)
check("a write-only All tables key is drawn as All tables", shown["tables"] is None, shown)
check("another company's tables are not touched", PT.machine_row_table_ids("acme") == set())

print("[2] restores")
TC.require_table_in_tenant = lambda tid, t: None
for tid, want in ((935, 403), (1283, 403), (1282, None), (10, None)):
    check(f"restore of table {tid} -> {want}", status(TC.require_table_for_restore, tid, "edablo") == want)

print("[3] link targets")
RF.require_definition_refs = lambda body, t: None


def only_own(tid, tenant):
    if tid != 10:
        raise HTTPException(404, "Table not found")


RF.require_table_in_tenant = only_own
me = {"tenant_id": "acme"}
base = {"type": "link_row", "name": "x"}
check("the older key is checked", status(RF._clean_field_body, {**base, "link_row_table": 99}, me) == 404)
out = RF._clean_field_body({**base, "link_row_table": 10, "link_row_related_field": 5}, me)
check("...and goes on under the current name", out == {**base, "link_row_table_id": 10}, out)
out = RF._clean_field_body({**base, "link_row_table_id": 10, "link_row_table": 99}, me)
check("next to the current key the older one is dropped", out == {**base, "link_row_table_id": 10}, out)

print(f"\n{'FAILED: ' + str(FAILS) if FAILS else 'all passed'}")
sys.exit(1 if FAILS else 0)
