#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2688: "What this role sees" describes the tables of its own workspace only, and the
routes that rewrite a column (conditional rollups, the two conversions) keep the columns
the panel itself relies on. No database, no Baserow: both are stubbed."""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from skip_policy import skip_env  # noqa: E402
try:
    from backend import (card_scope, pg, platform_tables as pt, rollup_schema as rs, row_scope,  # noqa: E402
                         router_rawdata_convert as conv, router_rawdata_fields as rt, schema_lookup,
                         table_reach as tr, tenant_context as tc, widget_scope as ws,
                         widget_scope_preview as wsp)
except ImportError as e:
    skip_env("backend not importable: %s" % e)

FAILS = []


def check(name, ok, got=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  -> %r" % (got,)))
    if not ok:
        FAILS.append(name)


# ── the preview: tables 10/11 are ours (app 1), 50/51 belong to app 2 ──
DB_OF, SQL = {10: 1, 11: 1, 50: 2, 51: 2}, []


class Cur:
    rows = []

    def execute(self, sql, params=()):
        SQL.append(sql)
        if sql.startswith("SELECT id FROM database_table"):
            self.rows = [(t,) for t in params[0] if DB_OF.get(t) in params[1]]
        elif sql.startswith("SELECT id, name"):
            self.rows = [(t, "T%d" % t) for t in params[0] if t in DB_OF]
        else:
            self.rows = [(3,)]

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0]


class Conn:
    def cursor(self):
        return Cur()

    def close(self):
        pass

    def rollback(self):
        pass


pg.pg_connect = tc.pg_connect = lambda *a, **k: Conn()
tc.tenant_app_ids = lambda t: [1]
tc.tenant_identity_table_id = lambda t: None
tc.private_table_ids = lambda t: set()
ws.role_unrestricted = lambda c: False
ws.panel_boundary = lambda c, t: ("open", [])
ws.widget_scope_where = lambda *a, **k: ("", [])
wsp._catalog = lambda t, r: [{"tableId": t_, "page": "p", "widget": str(t_), "type": "stat", "title": "w",
                              "tree": None, "rows": False} for t_ in (10, 50)]
wsp._page_labels = lambda t: {}
wsp._tenant_tables = lambda cur, t: {10, 11}
tr._base_tables = lambda c: {10, 50}
tr._hop_tables = lambda c, b: {51}
tr.hidden_for = lambda c: set()
card_scope.entries = lambda c: {}
row_scope._rules_where = lambda *a: ("", [])
schema_lookup.field_catalog = lambda cur, t: []

out = wsp.measure({"tenant_id": "a", "user": {"roles": ["role1"]}})
check("preview: own tables are listed", sorted(r["tableId"] for r in out) == [10, 11], out)
check("preview: nothing is counted or named elsewhere",
      not [s for s in SQL if "database_table_5" in s] and "T50" not in json.dumps(out), SQL)
check("preview: the own tile is still measured",
      [n["total"] for r in out if r["tableId"] == 10 for n in r["numbers"]] == [3], out)

# ── the rewrites: table 10 is the customer registry, field 9 is read by the panel ──
HOST_FIELDS = [{"id": 1, "table_id": 10, "name": "Plan", "type": "link_row", "link_row_table_id": 20}]
TARGET = [{"id": 2, "table_id": 20, "name": "Title", "type": "text"}]
CALLS = []


def baserow(path, method="GET", body=None, **kw):
    CALLS.append((method, path, body))
    if method == "GET":
        return HOST_FIELDS if "/table/10/" in path else TARGET
    return {"id": 99, "table_id": 10, "type": "formula", "formula_type": "text", **(body or {})}


rs._br_j = rt._br_j = conv._br_j = baserow
tmp = tempfile.mkdtemp()
rt.conditional_rollups_dir = lambda tenant=None: tmp
rt._require_schema_edit = lambda u: None
rt.require_table_in_tenant = tc.require_table_in_tenant = conv.require_table_in_tenant = lambda *a: None
rt._require_field_in_table = lambda *a: None
rt._schema_audit = lambda *a: None
rt.invalidate_schema_cache = lambda *a, **k: None
rt._cr.target_outside = lambda *a: False
rt.blocked_cols_for_request = lambda u, t: {"field_7"} if u["role"] == "designer" else set()
rs.pg_connect = lambda *a, **k: Conn()
rs._homes = lambda cur, ids: {f["id"]: (f["table_id"], 1) for f in HOST_FIELDS + TARGET if f["id"] in ids}
pt._management_tables = lambda t: {"tenants": 10} if t == "mgmt" else {}
pt.code_read_field_ids = lambda: {9}
PATH = os.path.join(tmp, "10.json")


def put(field, tenant="mgmt", role="designer"):
    CALLS.clear()
    if os.path.exists(PATH):
        os.remove(PATH)
    e = {"rollupId": "cr_1", "fieldId": "field_%d" % field, "name": "X", "kind": "lookup",
         "linkFieldId": "field_1", "targetFieldId": "field_2"}
    res = json.loads(rt.put_conditional_rollups(10, {"rollups": [e]}, {"role": role, "tenant_id": tenant}).body)
    return res, [c for c in CALLS if c[0] != "GET"]


res, wrote = put(9)
check("rollup: a column the panel reads is not rewritten", not wrote and res["status"][0]["error"], (res, wrote))
check("rollup: ... and the refused entry is not stored", res["rollups"] == [], res)
res, wrote = put(7)
check("rollup: a hidden column is not rewritten", not wrote and res["status"][0]["error"], (res, wrote))
for label, args in (("an ordinary column of the registry", (8,)), ("another workspace's own field 9", (9, "a"))):
    res, wrote = put(*args)
    check("rollup: %s is saved as before" % label, res["status"][0]["error"] is None and len(wrote) == 1, (res, wrote))

conv._require_schema_edit = lambda u: None
conv._require_field_in_table = lambda *a: None
for fn in (conv.convert_relational_to_select, conv.convert_select_to_link):
    CALLS.clear()
    try:
        fn(10, 9, {"target_type": "text", "link_row_table_id": 20}, {"role": "designer", "tenant_id": "mgmt"}, None)
        code = None
    except Exception as exc:
        code = getattr(exc, "status_code", type(exc).__name__)
    check("%s: a column the panel reads is refused first" % fn.__name__, code == 403 and not CALLS, (code, CALLS))

print("ALL PASS" if not FAILS else "FAILED: %d" % len(FAILS))
sys.exit(1 if FAILS else 0)
