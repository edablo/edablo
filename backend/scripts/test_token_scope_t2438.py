#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_token_scope_t2438.py -- T2438 point 1 (+ T2408 point 2).
#
# A native Baserow token minted from the panel must never reach the tenant's
# identity table (__edablo_users: role, designer, developer, active) nor the
# management tenant's control-plane tables -- a key that can PATCH the users
# table can make anyone owner. Pure: PG, Baserow and the registry are stubbed.
#
#   A. _tenant_table_ids() drops identity + private tables (hidden_table_ids);
#   B. "All tables" (tables=None) is WRITTEN as the explicit allowed list for
#      every enabled op -- never the NULL/NULL whole-workspace row;
#   C. a request naming the users table (or another tenant's table) is 403;
#   D. regenerate carries a legacy WORKSPACE scope over as the safe list, and a
#      scope that names the users table loses it;
#   E. _mint fails CLOSED: a permissions-write failure deletes the fresh token
#      and raises 502 instead of handing out a full-CRUD key (T2408 p2);
#   F. list view: the full allowed list draws as All tables, a legacy whole-
#      workspace token is flagged legacy_wide.
#
#   python3 backend/scripts/test_token_scope_t2438.py
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402

from backend import router_tokens as rt  # noqa: E402

FAILS = []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        FAILS.append(name)


USERS = 934           # identity table
TICKETS = 950         # a private control-plane table
DATA = {868, 871, 873}
ALL_IN_DB = DATA | {USERS, TICKETS}


class _Cur:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, *a):
        pass

    def fetchall(self):
        return [(t,) for t in sorted(ALL_IN_DB)]


class _Conn:
    def cursor(self):
        return _Cur()

    def close(self):
        pass


rt.tenant_app_ids = lambda tid: [266]
rt.pg_connect = lambda **k: _Conn()
rt.hidden_table_ids = lambda tid: {USERS, TICKETS}
rt._set_all_tables = lambda *a: None   # T2434: the intent flag has its own test

# ── A ──
allowed = rt._tenant_table_ids("northwind")
check("A. users + private tables excluded", allowed == DATA)

# ── B ──
full = {"create": True, "read": True, "update": True, "delete": True}
sc = rt._safe_scopes("northwind", full, None)
check("B. every op narrowed to the allowed list",
      set(sc) == set(full) and all(set(v) == DATA for v in sc.values()))
check("B. no op left whole-workspace", all(v is not None for v in sc.values()))
check("B. disabled op writes nothing",
      set(rt._safe_scopes("northwind", {"read": True}, None)) == {"read"})

# endpoint: PATCH /api/tokens/{id}/permissions
WRITES = []
rt._require_owner = lambda current: "northwind"
rt._registry_get = lambda tid, rid: {"id": rid, "name": "n8n", "baserow_token_id": 77}
rt.baserow_identity.set_token_permissions = lambda btid, perms, scopes: WRITES.append((btid, perms, scopes))
rt.audit.log_change = lambda *a, **k: None


def patch(**kw):
    body = dict(full)
    body.update(kw)
    try:
        return 200, rt.set_token_permissions(1, rt.PermsReq(**body), current={})
    except HTTPException as e:
        return e.status_code, None


WRITES.clear()
code, out = patch(tables=None)
check("B. All tables save -> 200", code == 200)
check("B. All tables save writes explicit list without users table",
      WRITES and all(set(v) == DATA for v in WRITES[-1][2].values())
      and set(WRITES[-1][2]) == set(full))

# ── C ──
WRITES.clear()
code, _ = patch(tables=[868, USERS])
check("C. naming the users table -> 403", code == 403 and not WRITES)
code, _ = patch(tables=[TICKETS])
check("C. naming a control-plane table -> 403", code == 403 and not WRITES)
code, _ = patch(tables=[99999])
check("C. foreign table -> 403", code == 403 and not WRITES)
code, _ = patch(tables=[868])
check("C. own data table -> 200, scoped to it",
      code == 200 and all(v == [868] for v in WRITES[-1][2].values()))

# ── D ──
legacy = {op: None for op in full}
sc = rt._safe_scopes("northwind", full, legacy)
check("D. legacy WORKSPACE scope -> safe list", all(set(v) == DATA for v in sc.values()))
sc = rt._safe_scopes("northwind", {"read": True, "update": True},
                     {"read": [868, USERS], "update": [USERS, 871]})
check("D. carried scope loses the users table",
      sc == {"read": [868], "update": [871]})
try:
    rt._safe_scopes("northwind", {"update": True}, {"update": [USERS]})
    check("D. scope of only hidden tables refused", False)
except HTTPException as e:
    check("D. scope of only hidden tables refused", e.status_code == 422)

# ── E ──
REVOKED = []
rt.baserow_admin.create_database_token = lambda wid, name: {"key": "k-not-printed", "id": 555}


def boom(*a, **k):
    raise RuntimeError("PG down")


rt.baserow_identity.set_token_permissions = boom
rt._revoke_baserow = lambda tid: REVOKED.append(tid)
INSERTED = []
rt._registry_insert = lambda *a, **k: INSERTED.append(a) or {"id": 1, "created_at": None}
try:
    rt._mint("northwind", "svc", 162, current={})
    check("E. mint fails closed (raises)", False)
except HTTPException as e:
    check("E. mint fails closed (502)", e.status_code == 502)
check("E. fresh full-CRUD token deleted", REVOKED == [555])
check("E. nothing registered", not INSERTED)

# ── F ──
row = {"id": 1, "name": "n8n", "baserow_token_id": 77}
perms = {77: dict(full)}
s = rt._serialize(row, perms, {77: {op: sorted(DATA) for op in full}}, DATA)
check("F. full allowed list draws as All tables", s["tables"] is None and not s["legacy_wide"])
s = rt._serialize(row, perms, {77: {op: None for op in full}}, DATA)
check("F. legacy whole-workspace token flagged", s["legacy_wide"] is True)
s = rt._serialize(row, perms, {77: {op: [868] for op in full}}, DATA)
check("F. narrowed token stays narrowed", s["tables"] == [868] and not s["legacy_wide"])

print(f"\n{'OK' if not FAILS else 'FAILED'}: {len(FAILS)} failure(s)")
sys.exit(1 if FAILS else 0)
