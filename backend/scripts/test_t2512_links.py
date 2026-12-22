#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2512 (R3-02-02, R3-02-03) -- row ids in an address, and the delete warning.

R3-02-02: row_ids, keep and ids took any number of ids. Now 500, 422 above.
R3-02-03: link-usage counted links of tables and fields the role may not see.
Now they are out of the counts and `hidden_links` says that there are some.
Run: python3 backend/scripts/test_t2512_links.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

PASS, FAIL = 0, []


def check(label, cond, detail=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(label + ("" if detail is None else f"  [{detail}]"))


def attempt(name, fn):
    """Run one block; an exception in it is a FAIL of that block, not of the file."""
    try:
        fn()
    except Exception as e:   # noqa: BLE001
        FAIL.append(f"{name}: {type(e).__name__}: {str(e)[:200]}")

import json   # noqa: E402

from fastapi import HTTPException   # noqa: E402
from backend import router_links as RL   # noqa: E402

OWNER = {"tenant_id": "t", "user": {"roles": ["owner"], "role": "owner"}}
TECH = {"tenant_id": "t", "user": {"roles": ["role1"], "role": "role1"}}
HELD = [0]          # connections open right now
MAX_HELD_IN_RULES = [0]

# rel 1: field 71 here <-> 81 in table 20 (no way to it); rel 2: 72 <-> 91 in table 30; rel 3: only 101 in table 20.
FIELDS = [(1, 71, 10), (1, 81, 20), (2, 72, 10), (2, 91, 30), (3, 101, 20)]
HITS = {1: 4, 2: 2, 3: 5}
BLOCKED = {}
REACH = {10, 30}


class Cur:
    def execute(self, sql, params=None):
        self.rows = []
        if "database_linkrowfield" in sql:
            old = "df.table_id" not in sql.split("FROM")[0]      # the old SELECT asked for relation ids only
            self.rows = [(r,) for r in sorted({f[0] for f in FIELDS})] if old else list(FIELDS)
        elif "information_schema" in sql:
            self.rows = [("table10model_id",), ("table20model_id",)]
        elif "COUNT(*)" in sql:
            self.rows = [(HITS[int(sql.split("database_relation_")[1].split('"')[0])],)]

    def fetchall(self): return self.rows
    def fetchone(self): return self.rows[0]


class Conn:
    def __init__(self): HELD[0] += 1
    def cursor(self): return Cur()
    def close(self): HELD[0] -= 1
    def rollback(self): pass


def owner(cur): return "owner" in cur["user"]["roles"]


def blocked(cur, tid):
    MAX_HELD_IN_RULES[0] = max(MAX_HELD_IN_RULES[0], HELD[0])
    return set() if owner(cur) else set(BLOCKED.get(int(tid), ()))


RL._pg = Conn
RL.require_table_in_tenant = lambda *a, **k: None
RL.require_table_reachable = lambda *a, **k: None
RL._require_rows_in_scope = lambda *a, **k: None
RL._perm_field_blocked = blocked
RL.reachable_tables = lambda cur: None if owner(cur) else set(REACH)


def usage(cur, ids="1,2"):
    try:
        return 200, json.loads(RL.link_usage("10", row_ids=ids, current=cur).body)
    except HTTPException as e:
        return e.status_code, e.detail


code, out = usage(OWNER)
check("the owner's counts hold every link", code == 200 and (out["links"], out["fields"]) == (11, 3) and out.get("hidden_links") is False, out)
code, out = usage(TECH)
check("links of a table the role has no way to are not counted", (out["links"], out["fields"]) == (6, 2), out)
check("...the answer says that there are some, without a number", out.get("hidden_links") is True, out)
BLOCKED.update({10: {"field_72"}, 30: {"field_91"}})
code, out = usage(TECH)
check("a link field hidden on both ends is not counted", (out["links"], out["fields"]) == (4, 1), out)
BLOCKED.update({30: set()})
code, out = usage(TECH)
check("CONTROL a link the role sees from the other end is counted", (out["links"], out["fields"]) == (6, 2), out)
HITS.update({3: 0, 1: 0})
code, out = usage(TECH)
check("CONTROL a hidden field without links is not announced", out.get("hidden_links") is False and out["links"] == 2, out)
check("the rules are read with no database connection held", MAX_HELD_IN_RULES[0] == 0 and HELD[0] == 0, (MAX_HELD_IN_RULES, HELD))

many = ",".join(map(str, range(1, 502)))
check("link-usage: 501 ids -> 422", usage(OWNER, many)[0] == 422)
check("link-usage: CONTROL 500 ids pass", usage(OWNER, ",".join(map(str, range(1, 501))))[0] == 200)


class Reached(Exception):
    pass


def _stop(*a, **k):
    raise Reached()


# keep / ids: the limit answers before any row is read.
import inspect   # noqa: E402
src = inspect.getsource(RL)
check("no comma list of ids is split without the limit", ' in keep.split(",")' not in src and ' in ids.split(",")' not in src)
if hasattr(RL, "_csv_ids"):
    check("an id list keeps the ids and drops the rest", RL._csv_ids("3, x,,4", "keep") == [3, 4] and RL._csv_ids(None, "keep") == [])
if hasattr(RL, "_csv"):
    for name in ("keep", "ids"):
        try:
            RL._csv(many, name); code = 200
        except HTTPException as e:
            code = e.status_code
        check(f"{name}: 501 ids -> 422", code == 422, code)
    check("CONTROL a short list passes unchanged", RL._csv("3, 4,", "ids") == ["3", " 4", ""])


print(f"{PASS} passed, {len(FAIL)} failed")
for f in FAIL:
    print("FAIL  " + f)
sys.exit(1 if FAIL else 0)
