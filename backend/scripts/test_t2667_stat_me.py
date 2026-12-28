#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2667 -- "me" on a stat tile counts the rows of the TABLE beside it.

A tile filtered "Assignee = {{currentUser}}" on a link to the people table resolved
"me" as text only, the condition was dropped, and the tile counted everybody. Every
case below asks the tile and the table (row_scope.scoped_where, the read behind the
grid) the SAME saved filter and compares the row sets.

The database is a stub over six rows: it reads the ids a compiled link condition
asks for out of the SQL parameters, so the numbers are those of the real compiler.

Run: python3 backend/scripts/test_t2667_stat_me.py
"""
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
DATA = tempfile.mkdtemp(prefix="t2667-")
os.environ["PANEL_DATA_DIR"] = DATA

from backend import link_dim_filter as LDF                      # noqa: E402
from backend import people_map as PM                            # noqa: E402
from backend import router_pivot as RP                          # noqa: E402
from backend import router_stat as ST                           # noqa: E402
from backend import row_access as RA                            # noqa: E402
from backend import row_scope as RS                             # noqa: E402
from backend import row_scope_store as STORE                    # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print("  %s %s %s" % ("ok  " if cond else "FAIL", name, "" if cond else detail))
    if not cond:
        FAILS.append(name)


TASKS, PEOPLE, STAFF = 990100, 990200, 990300      # STAFF: a second list of people
FIELDS = {TASKS: [(501, "Assignee", "linkrowfield", False), (502, "Crew", "linkrowfield", False),
                  (503, "Hours", "numberfield", False), (504, "Mail", "textfield", True)],
          PEOPLE: [(601, "Email", "emailfield", True)], STAFF: [(701, "E-mail", "emailfield", True)]}
LINKS = [(501, PEOPLE, 777, 900, True), (502, STAFF, 778, 901, True)]
# row id -> (person linked, hours, mail)
ROWS = {1: (3, 10, "jan@x"), 2: (3, 20, "a@x"), 3: (4, 40, "b@x"), 4: (4, 80, "c@x"), 5: (5, 160, "d@x"), 6: (None, 320, "jan@x")}
PERSON_ROW = {"jan@x": 3, "eva@x": 4}


class Cur:
    """Answers the schema reads, the people lookup and the compiled row query."""
    asked = []

    def execute(self, q, params=None):
        self.q, self.p = q, list(params or [])
        if "SELECT id FROM \"database_table_%d\" t" % TASKS in q:
            Cur.asked.append((q, self.p))

    def fetchall(self):
        q, p = self.q, self.p
        if 'f."primary"' in q:
            return FIELDS[p[0]]
        if "database_linkrowfield" in q:
            return LINKS
        if "database_table_%d" % PEOPLE in q and "lower(" in q:
            return [(PERSON_ROW[p[0]],)] if p[0] in PERSON_ROW else []
        if "SELECT id FROM" in q:
            return [(i,) for i in sorted(self.rows(q, p))]
        raise AssertionError("unexpected query: " + q[:120])

    def fetchone(self):
        r = self.fetchall()
        return r[0] if r else None

    @staticmethod
    def rows(q, p):
        out = set(ROWS)
        if "database_relation_777" in q:                      # the only link condition of these cases
            out &= {i for i, r in ROWS.items() if r[0] in p}
        if "false" in q.split("WHERE", 1)[1]:
            out = set()
        if '"field_504"' in q:
            mail = {i for i, r in ROWS.items() if r[2] in p}
            out = (out | mail) if " OR " in q and "database_relation" in q else mail if " OR " in q else out & mail
        return out

    def cursor(self):
        return self

    def close(self):
        pass


def user(login, name="Jan Kowalski"):
    return {"tenant_id": "t2667", "user": {"name": name, "roles": ["owner"], "role": "owner"}, "session": {"login": login}}


def cond(field, op, value):
    return {"id": "c", "type": "condition", "field": field, "operator": op, "value": value}


def tree(*conds, op="and"):
    return {"logicalOperator": op, "conditions": list(conds)}


def envelope(t):
    """What toWhereString sends: the same tree in the compiler's own spelling."""
    return json.dumps({"filter_type": t["logicalOperator"].upper(), "groups": [],
                       "filters": [{"field": c["field"], "type": c["operator"], "value": c["value"]} for c in t["conditions"] if c["field"]]})


ME = "{{currentUser}}"
MINE = tree(cond("field_501", "link_row_has", ME))

STORE.tenant_settings_dir = lambda tenant_id=None: DATA
with open(os.path.join(DATA, STORE.FILENAME), "w", encoding="utf-8") as fh:
    json.dump({"version": 1, "tables": {}, "identity": {"tableId": PEOPLE, "emailField": "field_601"}}, fh)
ST.pg_connect = RP.pg_connect = lambda *a, **k: Cur()
ST._get_meta = lambda tid: {"cols": {n: "field_%d" % f for f, n, _m, _p in FIELDS[TASKS]}, "ltar": {"Assignee": {}, "Crew": {}}}
ST._fetch_all = lambda *a, **k: [{"Id": i, "Assignee": [{"id": r[0], "value": "P%s" % r[0]}] if r[0] else [], "Crew": [],
                                  "Hours": r[1], "Mail": r[2]} for i, r in ROWS.items()]
ST._fetch_number_field_meta = lambda fid: None
ST.narrow_ids = lambda ids, tid, cur: ids
for _m in (ST, RA):
    _m.require_table_in_tenant = _m.require_table_reachable = lambda *a: None
RA.is_widget_accessible = ST._perm_is_widget_accessible = lambda *a: True
ST.require_host_row = lambda *a: None
ST._perm_field_blocked = RP._perm_field_blocked = lambda *a: set()
LDF.require_table_in_tenant = lambda *a: None
LDF._blocked_cols = lambda *a: set()


def table_ids(t, who):
    PM.clear_cache()
    cur = Cur()
    sql, params = RS.scoped_where(cur, TASKS, envelope(t), [f[:3] for f in FIELDS[TASKS]], who)
    return Cur.rows("WHERE " + sql, params)


def single(t, who, agg, where=True):
    PM.clear_cache()
    r = ST.get_stat(tableId=str(TASKS), aggregation=agg, field="" if agg == "count_records" else "field_503",
                    where=envelope(t) if where else "", filters=json.dumps(t), pageId="pg", widgetId="w",
                    hostTable=None, hostRow=None, linkField=None, current=who)
    return json.loads(r.body)["value"]


def multi(t, who, fn, where=True):
    PM.clear_cache()
    r = ST.get_stat_multi(current=who, body={"formula": "A", "pageId": "pg", "widgetId": "w", "sources": {
        "A": {"tableId": TASKS, "field": "field_503", "fn": fn, "filters": t, "where": envelope(t) if where else ""}}})
    return json.loads(r.body)["value"]


AGGS = {"sum": sum, "max": max, "min": min, "count_filled": len}
try:
    CASES = [
        ("a linked person", MINE, user("jan@x"), {1, 2}),
        ("another linked person, another number", MINE, user("eva@x", "Eva"), {3, 4}),
        ("a person without a row in the people list", MINE, user("boss@x", "Boss"), set(ROWS)),
        ("a link to the workspace's OWN people list", tree(cond("field_502", "link_row_has", ME)), user("jan@x"), set(ROWS)),
        ("me OR my e-mail, linked", tree(MINE["conditions"][0], cond("field_504", "eq", "{{currentUser.email}}"), op="or"),
         user("jan@x"), {1, 2, 6}),
        ("me OR my e-mail, without a row", tree(MINE["conditions"][0], cond("field_504", "eq", "{{currentUser.email}}"), op="or"),
         user("a@x", "A"), {2}),
        ("a condition nobody finished yet is skipped", tree(MINE["conditions"][0], cond(None, "eq", "")), user("jan@x"), {1, 2}),
    ]
    for name, t, who, want in CASES:
        got = table_ids(t, who)
        check("%s: the table" % name, got == want, "%s != %s" % (got, want))
        hours = [ROWS[i][1] for i in want]
        for where in (True, False):
            path = "SQL path" if where else "in-memory path (no `where`)"
            n = single(t, who, "count_records", where)
            check("%s: tile count, %s" % (name, path), n == len(want), "%s != %s" % (n, len(want)))
            for agg, fn in AGGS.items():
                n = single(t, who, agg, where)
                check("%s: tile %s, %s" % (name, agg, path), n == fn(hours), "%s != %s" % (n, fn(hours)))
            for fn_name, fn in (("count", len), ("sum", sum)):
                n = multi(t, who, fn_name, where)
                check("%s: formula tile %s, %s" % (name, fn_name, path), n == fn(hours), "%s != %s" % (n, fn(hours)))

    # A value taken from the host record: `where` is skipped, "me" still means me.
    ST._dyn_source_values = lambda cur, tid, row, refs: {r: "a@x" for r in refs}
    dyn = tree(MINE["conditions"][0], cond("field_504", "eq", {"kind": "field", "fieldId": "field_9"}))
    PM.clear_cache()
    r = ST.get_stat(tableId=str(TASKS), aggregation="count_records", field="", where="", filters=json.dumps(dyn), pageId="pg",
                    widgetId="w", hostTable="990400", hostRow="7", linkField=None, current=user("jan@x"))
    check("me AND a value of the host record", json.loads(r.body)["value"] == 1, r.body)

    # The dropped condition is still named, as the table names it.
    PM.clear_cache()
    r = json.loads(ST.get_stat(tableId=str(TASKS), aggregation="count_records", field="", where=envelope(MINE), filters=json.dumps(MINE),
                               pageId="pg", widgetId="w", hostTable=None, hostRow=None, linkField=None, current=user("boss@x")).body)
    check("no people row: the tile still says which condition was skipped", len(r.get("dropped_conditions") or []) == 1, r)

    # The other two readers that call the compiler themselves.
    PM.clear_cache()
    sql, params = LDF.link_target_filter_sql(Cur(), user("jan@x"), TASKS, envelope(MINE), "x.id", "t2667")
    check("the filter of a linked dimension (chart, pivot, levels)", "database_relation_777" in sql and params == [3], (sql, params))

    class Stop(Exception):
        pass

    seen = []

    def _metric(agg, q, fclause):
        seen.append(fclause)
        raise Stop()

    RP._agg_filtered = _metric
    RP.require_table_read = lambda *a: TASKS
    RP._perm_hidden_cols = lambda *a: set()
    RP.widget_config_filter_keys = lambda *a: set()
    RP._dim_sql = lambda *a: ("t.x", "text", "", None)
    PM.clear_cache()
    try:
        RP._pivot_aggregate(str(TASKS), {"rows": {"fieldId": "field_504"}, "metrics": [{"agg": "count", "filter": envelope(MINE)}]}, user("jan@x"), None)
    except Exception as e:   # noqa: BLE001 -- the stub stops the query on purpose; what counts is what it saw
        print("       (pivot stopped after its metric: %s)" % type(e).__name__)
    check("the filter of one pivot metric", len(seen) == 1 and "database_relation_777" in seen[0], seen)
finally:
    shutil.rmtree(DATA, ignore_errors=True)

print("FAILED (%d): %s" % (len(FAILS), FAILS) if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
