#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2675: a lookup with a condition looks like the field it shows. That field is a field of
the linked table, in this workspace: checked when the fields are read and when the lookup is
saved. A lookup whose field was deleted stays, shown as broken. No database, no Baserow."""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from skip_policy import skip_env  # noqa: E402
try:
    from backend import platform_tables, rollup_schema as rs, router_baserow_schema as rb  # noqa: E402
    from backend import router_rawdata_fields as rt, tenant_manager  # noqa: E402
except ImportError as e:
    skip_env("backend not importable: %s" % e)

FAILS = []


def check(name, ok, got=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  -> %r" % (got,)))
    if not ok:
        FAILS.append(name)


HOST, LINKED, SIBLING, USERS, ELSEWHERE = 10, 20, 30, 40, 90
BASE = {HOST: 1, LINKED: 1, SIBLING: 2, USERS: 1, ELSEWHERE: 9}      # table -> database; 1 and 2 are ours
# field -> (table, model, in the trash)
FIELDS = {1: (HOST, "linkrowfield", False), 2: (LINKED, "singleselectfield", False), 3: (LINKED, "numberfield", False),
          4: (LINKED, "singleselectfield", True), 5: (SIBLING, "singleselectfield", False), 6: (USERS, "singleselectfield", False),
          7: (ELSEWHERE, "singleselectfield", False), 8: (ELSEWHERE, "singleselectfield", True), 9: (HOST, "formulafield", False),
          11: (ELSEWHERE, "numberfield", False), 12: (ELSEWHERE, "linkrowfield", False)}
GONE = 77
REFUSED = "The field to show is not a field of the linked table. Pick it again."
RESULT = {"array_formula_type": "single_select"}


class Cur:
    def execute(self, sql, args=()):
        self.rows = []
        if "JOIN database_table t ON t.id = f.table_id" in sql:
            self.rows = [(f, FIELDS[f][0], BASE[FIELDS[f][0]]) for f in args[0] if f in FIELDS]
        elif "FROM database_formulafield" in sql:
            self.rows = [("array", RESULT["array_formula_type"], None, "", "", "", None, None, None, None, None)]
        elif "FROM database_numberfield" in sql:
            self.rows = [(2, "", "", "pcs %d" % args[0])]

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return self.rows


class Conn:
    def cursor(self):
        return Cur()

    def close(self):
        pass


tmp = tempfile.mkdtemp()
PATH = os.path.join(tmp, "%d.json" % HOST)
ME = {"tenant_id": "t", "role": "owner"}
rs.pg_connect = rb._pg = lambda *a, **k: Conn()
tenant_manager.tenant_app_ids = lambda t: [1, 2] if t == "t" else []
platform_tables.hidden_table_ids = lambda t: {USERS}
for m in (rb, rt):
    m.conditional_rollups_dir = lambda tenant=None: tmp
    m.require_table_in_tenant = lambda *a: None
rb.field_meta_dir = lambda tenant=None: os.path.join(tmp, "none")
rb._require_table_reach = lambda *a: None
rb._perm_hidden_cols = lambda *a: set()
rb._perm_masked_links = lambda *a: set()
rb._perm_field_blocked = lambda *a: set()
rb.canonical_field_order = lambda *a, **k: []
rb._field_catalog_with_description = lambda cur, tid: [(9, "Look", "formulafield", False, None)]
rb._select_options = lambda cur, fid: [(1, "option of %d" % fid, "red")]
rb._field_type = lambda cur, fid, include_trashed=False: FIELDS.get(fid, (None,))[:2] if fid in FIELDS else None
rb._link_meta = lambda cur, fid: (555, 1, None, True)


def entry(target, **kw):
    return {"rollupId": "cr_1", "fieldId": "field_9", "name": "Look", "kind": "lookup", "agg": "sum",
            "linkFieldId": "field_1", "targetFieldId": target and "field_%d" % target,
            "filter": {"logicalOperator": "and", "conditions": []}, **kw}


def store(*entries):
    with open(PATH, "w", encoding="utf-8") as f:
        json.dump({"_v": 1, "tableId": HOST, "rollups": list(entries)}, f)


def stored():
    with open(PATH, encoding="utf-8") as f:
        return json.load(f)["rollups"]


# ── reading ──
def read(target, result="single_select"):
    RESULT["array_formula_type"] = result
    store(entry(target))
    rb._FIELD_CACHE._data.clear()
    return json.loads(rb.list_fields(str(HOST), current=ME).body)["fields"][0]


got = read(2)
check("read: options and colours of the source field", got["options"] == [{"title": "option of 2", "color": "red"}] and got["select_lookup"], got)
check("read: number format of the source field", read(3, "number")["number_suffix"] == "pcs 3")
check("read: a source field in the trash still describes its lookup", read(4)["options"] != [])
check("read: a source in another database of the workspace", read(5)["options"] != [])
for fid, what in ((7, "select"), (8, "select in the trash"), (12, "link"), (6, "the accounts table"), (GONE, "no such field")):
    got = read(fid)
    check("read: outside the workspace, %s: a plain lookup" % what, got["options"] == [] and "select_lookup" not in got
          and "link_lookup" not in got and "lookup_link_target_table_id" not in got and got["base_uidt"] == "Lookup", got)
got = read(11, "number")
check("read: outside the workspace, number: no format", got["number_suffix"] == "", got)

# ── saving ──
CALLS = []
NAMES = {1: "Things", 2: "Stage", 3: "Price", 9: "Look"}


def baserow(path, method="GET", body=None, **kw):
    if method != "GET":
        CALLS.append((method, path, body))
        return {"id": 9, "type": "formula", "formula_type": "text", **(body or {})}
    table = int(path.split("/table/")[1].split("/")[0])
    return [{"id": f, "table_id": t, "name": NAMES[f], "type": "link_row" if m == "linkrowfield" else "text",
             **({"link_row_table_id": LINKED} if m == "linkrowfield" else {})}
            for f, (t, m, trashed) in FIELDS.items() if t == table and not trashed]


rs._br_j = rt._br_j = baserow
rt._require_schema_edit = lambda u: None
rt._require_field_in_table = lambda *a: None
rt.refuse_registry_schema_change = lambda *a: None   # T2688, tested in test_t2688_workspace_bounds
rt._schema_audit = lambda *a: None
rt.invalidate_schema_cache = lambda *a, **k: None
rt._cr.target_outside = lambda *a: False


def put(*entries):
    CALLS.clear()
    return json.loads(rt.put_conditional_rollups(HOST, {"rollups": list(entries)}, ME).body)["status"]


store()
st = put(entry(2))
check("save: an ordinary lookup", st[0]["error"] is None and len(CALLS) == 1 and stored()[0]["targetFieldId"] == "field_2", st)
for fid, what in ((7, "another workspace"), (5, "another table of ours"), (9, "the table itself"), (GONE, "no such field")):
    store()
    st = put(entry(fid), entry(3, rollupId="cr_2", name="Second"))
    check("save: a field of %s is refused and not stored" % what, st[0]["error"] == REFUSED
          and [r["rollupId"] for r in stored()] == ["cr_2"], (st, stored()))
    check("save: ... the other entry goes through", st[1]["error"] is None and len(CALLS) == 1, st)
store(entry(2))
st = put(entry(7))
check("save: a refused change leaves the lookup as it was", st[0]["error"] == REFUSED and stored()[0]["targetFieldId"] == "field_2"
      and not CALLS, (st, stored()))
for fid, what in ((GONE, "gone for good"), (4, "in the trash")):
    store(entry(fid))
    st = put(entry(fid, name="Renamed"))
    check("save: a stored lookup whose field is %s stays and is broken" % what, st[0]["broken"] and st[0]["error"] is None
          and st[0]["missingFields"] == ["field_%d" % fid] and stored()[0]["name"] == "Renamed", (st, stored()))
store(entry(2, linkFieldId="field_70"))
st = put(entry(2, linkFieldId="field_70"))
check("save: a stored lookup whose link was deleted stays and is broken", st[0]["broken"] and len(stored()) == 1, st)
for fid in (7, 8):
    store(entry(fid))
    st = put(entry(fid))
    check("save: a stored entry is kept only for a field of this workspace (%d)" % fid, st[0]["error"] == REFUSED and stored() == [], (st, stored()))
store()
st = put(entry(7, kind="count"), entry(None, kind="count", rollupId="cr_2", fieldId=None, name="n"))
check("save: a count shows no field, so it is saved without one", [s["error"] for s in st] == [None, None]
      and [r["targetFieldId"] for r in stored()] == [None, None], (st, stored()))

print("\n%s" % ("ALL PASS" if not FAILS else "%d FAILED" % len(FAILS)))
sys.exit(1 if FAILS else 0)
