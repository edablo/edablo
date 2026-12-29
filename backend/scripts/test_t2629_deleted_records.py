#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2629: the deleted records of a table. No database: fakes in memory.

  1. one rule for the list and the restore (deleted_rows.rule), who gets what
  2. a hidden name column is never sent, and no other column stands in for it
  3. a bulk entry of the trash is split, so emptying the trash cannot delete a record
     that was brought back
  4. who deleted: a person, a token, an AI proposal, an automation

Run: python3 backend/scripts/test_t2629_deleted_records.py
"""
import asyncio
import json
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
os.environ.setdefault("SESSION_FILE", os.path.join(os.path.dirname(__file__), "_t2629_never_written.json"))

from fastapi import HTTPException  # noqa: E402
from backend import audit, deleted_rows as D, op_reach, row_access, row_scope  # noqa: E402
from backend import router_trash_api as T  # noqa: E402

FAILED = []


def check(name, got, want=True):
    print(("  ok  " if got == want else "  FAIL ") + name + ("" if got == want else ": got %r, want %r" % (got, want)))
    if got != want:
        FAILED.append(name)


def code(fn, *a, **k):
    try:
        res = fn(*a, **k)
        if asyncio.iscoroutine(res):
            res = asyncio.run(res)
        return 200, res
    except HTTPException as e:
        return e.status_code, e.detail


def person(role, login, **user):
    return {"user": {"role": role, "roles": [role], **user}, "role": role, "tenant_id": "sandbox", "session": {"login": login}}


OWNER = person("owner", "o@example.com")
DESIGNER = person("role1", "d@example.com", designer=True)
WORKER = person("role1", "W@example.com")


class Conn:
    def __init__(self, cur):
        self.cur = cur

    def cursor(self):
        return self.cur

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Cur:
    """Answers with `rows` and keeps what was asked."""
    def __init__(self, rows=()):
        self.rows, self.sql = list(rows), []

    def execute(self, sql, params=()):
        self.sql.append((sql, list(params or ())))

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


print("1. the rule")
STATE = {"may": True, "frag": (' AND ("field_1" = %s)', ["x"])}
row_access._require_table_reach = lambda *a, **k: None
op_reach.may_delete_rows = lambda current, tid, offered=True: STATE["may"] if offered else STATE.get("roles", STATE["may"])
row_scope.row_scope_where = lambda cur, tid, current, field_rows=None: STATE["frag"]
check("owner: every deleted record", D.rule(Cur(), OWNER, 7), ("true", [], "true", []))
check("designer: the same", D.rule(Cur(), DESIGNER, 7), ("true", [], "true", []))
own, own_p, inside, inside_p = D.rule(Cur(), WORKER, 7)
check("others: only their own LATEST delete", "ORDER BY d.id DESC LIMIT 1" in own and own_p[0] == "w@example.com")
check("...of the last 24 hours, in their own company", "24 hours" in own and own_p[1:] == ["sandbox", 7])
check("...and inside their row rule", ('"field_1" = %s' in inside and "t.trashed" in inside, inside_p), (True, ["x"]))
STATE["frag"] = (row_scope.DENY_SQL, [])
check("a table closed by the row rule: nothing", D.rule(Cur(), WORKER, 7)[2], "false")
STATE["frag"] = ("", [])
check("no row rule: their own deletes", D.rule(Cur(), WORKER, 7)[2], "true")
STATE["may"] = False
check("no Delete there any more -> 403", code(D.rule, Cur(), WORKER, 7)[0], 403)
STATE["roles"] = True   # T2706: Delete is not switched on, but the roles do not close it
own, own_p, *_ = D.rule(Cur(), WORKER, 7)
check("T2706: only a record they added themselves (Redo of an add)", "c.action = 'create'" in own and "24 hours" in own
      and own.count("%s") == len(own_p) == 6)
del STATE["roles"]
STATE["may"] = True


def no_way(*a, **k):
    raise HTTPException(403, "no way to the table")


row_access._require_table_reach = no_way
check("no way to the table -> 403 for the list as well", code(D.rule, Cur(), WORKER, 7)[0], 403)
row_access._require_table_reach = lambda *a, **k: None
check("nobody signed in under a login: nothing", D.rule(Cur(), {**WORKER, "session": {}}, 7)[::2], ("false", "false"))

SEEN = []
REAL_RULE = D.rule
D.rule = lambda cur, current, tid: SEEN.append(tid) or REAL_RULE(cur, current, tid)
D.pg_connect = lambda *a, **k: Conn(Cur([(5, True, True)]))
D.judge(WORKER, 7, [5])
D._link_display_col = lambda cur, tid, fid, fm: ("field_9", False)
HIDDEN = set()
D.blocked_cols_for_request = lambda current, tid: HIDDEN
NOW = datetime.now(timezone.utc)
ROW = (5, NOW - timedelta(hours=2), NOW + timedelta(hours=70, minutes=5), "Boiler 7", "Anna", None, None, None, 1)
LIST = Cur([ROW])
D.pg_connect = lambda *a, **k: Conn(LIST)
got = D.list_deleted(OWNER, 7)
check("the list and the restore ask the SAME function", SEEN, [7, 7])

print("2. the list")
check("name, number and time left", (got["list"][0]["name"], got["list"][0]["id"], got["list"][0]["hours_left"]), ("Boiler 7", 5, 70))
check("total", (got["total"], got["name_hidden"]), (1, False))
HIDDEN.add("field_9")
LIST.sql.clear()
LIST.rows = [ROW[:3] + (None,) + ROW[4:]]
got = D.list_deleted(OWNER, 7)
check("a hidden name column is not even read", "field_9" in LIST.sql[-1][0], False)
check("...and the list says so", (got["list"][0]["name"], got["name_hidden"]), (None, True))
HIDDEN.clear()

print("3. the restore")
check("split: the wanted part and the rest", D.split_ids([1, 2, 3, 4], {2, 4}, set()), ([2, 4], [1, 3]))
check("split: an id of a newer entry leaves the old one", D.split_ids([1, 2], {2}, {2}), ([], [1]))
check("names follow their ids", D._part(["a", "b", "c"], [1, 2, 3], [1, 3]), ["a", "c"])
check("names that do not match are dropped", D._part(["a"], [1, 2], [1]), None)


class Trash:
    """core_trashentry + database_trashedrows, just enough of them."""
    def __init__(self):
        self.entries = {10: ("row", 1), 11: ("rows", 90), 12: ("rows", 91)}
        self.groups = {90: [2, 3, 4], 91: [5, 6]}
        self.live, self.out = set(), []

    def execute(self, sql, params=()):
        p = list(params or ())
        if "FROM core_trashentry WHERE trash_item_type = 'row'" in sql:
            self.out = [(e, i, f"n{i}") for e, (k, i) in self.entries.items() if k == "row" and i in p[1]]
        elif sql.startswith("SELECT e.id, e.names"):
            self.out = [(e, [f"n{x}" for x in self.groups[g]], g, list(self.groups[g]))
                        for e, (k, g) in sorted(self.entries.items(), reverse=True) if k == "rows" and set(self.groups[g]) & set(p[1])]
        elif sql.startswith("INSERT INTO database_trashedrows"):
            new = max(self.groups) + 1
            self.groups[new] = json.loads(p[1])
            self.out = [(new,)]
        elif sql.startswith("SELECT attname"):
            self.out = [("trash_item_type",), ("parent_trash_item_id",)]
        elif sql.startswith("INSERT INTO core_trashentry"):
            self.names = p[1]
            self.entries[max(self.entries) + 1] = ("rows", p[0])
        elif sql.startswith("UPDATE database_trashedrows"):
            self.groups[p[1]] = json.loads(p[0])
        elif sql.startswith("DELETE FROM core_trashentry WHERE id = ANY"):
            for e in p[0]:
                self.entries.pop(e)
        elif sql.startswith("DELETE FROM core_trashentry"):
            self.entries.pop(p[0])
        elif sql.startswith("DELETE FROM database_trashedrows"):
            self.groups.pop(p[0])
        elif "SET trashed = false" in sql:
            self.out = [(i,) for i in p[0]]
            self.live |= set(p[0])

    def fetchall(self):
        return self.out

    def fetchone(self):
        return self.out[0]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


ASKED = []


def baserow(trash, refuse=()):
    def _br(path, method="GET", body=None, **k):
        ASKED.append((body["trash_item_type"], body["trash_item_id"]))
        if body["trash_item_type"] in refuse:
            raise HTTPException(502, "no")
        for e, v in list(trash.entries.items()):
            if v == (body["trash_item_type"], body["trash_item_id"]):
                trash.entries.pop(e)
                if v[0] == "rows":
                    trash.live |= set(trash.groups.pop(v[1]))
                else:
                    trash.live.add(v[1])
    return _br


def still_named(trash):
    return {i for k, g in trash.entries.values() for i in (trash.groups[g] if k == "rows" else [g])}


t = Trash()
D.pg_connect = lambda *a, **k: Conn(t)
D._br_j = baserow(t)
got = D.restore(7, [1, 3, 5, 6])
check("all four are back, each through Baserow", got, {i: "baserow_trash" for i in (1, 3, 5, 6)})
check("a whole bulk entry is restored as it is, a part as its own", sorted(ASKED), [("row", 1), ("rows", 91), ("rows", 92)])
check("what stays in the trash names no record that is back", (still_named(t), t.live & still_named(t)), ({2, 4}, set()))
t = Trash()
t.entries.update({14: ("row", 7), 15: ("row", 8), 16: ("row", 9)})
D._br_j = baserow(t)
ASKED.clear()
D.restore(7, [1, 7, 8])
check("deleted one by one, brought back together: ONE call", (ASKED, t.live, t.names), ([("rows", 92)], {1, 7, 8}, ["n1", "n7", "n8"]))
check("...and the others stay as they were", still_named(t), {2, 3, 4, 5, 6, 9})
t = Trash()
D._br_j = baserow(t, refuse=("rows",))
check("Baserow refuses: put back by hand", D.restore(7, [3]), {3: "direct_pg"})
check("...and no entry names it any more", (still_named(t), 3 in t.live), ({1, 2, 4, 5, 6}, True))


def locked(*a, **k):
    raise HTTPException(423, "maintenance")


t = Trash()
D._br_j = locked
check("maintenance: refused, nothing written by hand", (code(D.restore, 7, [1])[0], t.live), (423, set()))

T.require_table_in_tenant = T.require_table_for_restore = lambda *a, **k: None
RESTORED = []
D.restore = lambda tid, ids: RESTORED.extend(ids) or {i: "baserow_trash" for i in ids}
D.dead_links = lambda current, tid, ids: []
D.judge = lambda current, tid, ids: {1: (True, True), 2: (False, True), 3: (True, False)}


async def no_after(*a):
    return None

T._after = no_after
st, res = code(T.restore_trash_rows, {"table_id": 7, "row_ids": [1, 2, 3, 4, 1]}, current=WORKER)
check("several: only the allowed one is restored", (st, RESTORED), (200, [1]))
check("...foreign, hidden and missing look the same", json.loads(res.body), {"restored": [1], "failed": [2, 3, 4], "dead_links": []})
check("a list that is not a list -> 400", code(T.restore_trash_rows, {"table_id": 7, "row_ids": "1"}, current=OWNER)[0], 400)
check("too many -> 400", code(T.restore_trash_rows, {"table_id": 7, "row_ids": list(range(1, 202))}, current=OWNER)[0], 400)


def foreign(tid, tenant):
    raise HTTPException(404, "Table not found")


T.require_table_in_tenant = T.require_table_for_restore = foreign
RESTORED.clear()
check("a table of another company -> 404 on all three", [code(T.list_trashed_rows, 7, 50, 0, current=OWNER)[0],
      code(T.restore_trash_rows, {"table_id": 7, "row_ids": [1]}, current=OWNER)[0],
      code(T.restore_trash_row, {"table_id": 7, "row_id": 1}, current=OWNER)[0]], [404, 404, 404])
check("...nothing restored", RESTORED, [])

print("4. who deleted")


class People:
    def name(self, x):
        return {"a@example.com": "Anna"}.get(x, x)

    def label(self, x):
        return x


def who(*a):
    return D.who_deleted(*a, People())


check("a person", who("a@example.com", "panel", None, "Anna K"), {"kind": "person", "name": "Anna"})
check("a token", who("a@example.com", "token", None, "Anna K")["kind"], "token")
check("an AI proposal", who("a@example.com", "ai", {"instance": "Claude"}, None), {"kind": "ai", "name": "Anna", "via": "Claude"})
check("an automation, past the panel", who(None, None, None, "n8n orders"), {"kind": "automation", "name": "n8n orders"})
check("somebody, past the panel", who(None, None, None, "Anna K")["kind"], "outside")
check("nobody known", who(None, None, None, None), {"kind": "unknown", "name": None})
check("source of a token write", audit.write_source({"session": {"login": "a", "pat": "t1"}}), "token")
check("source of a click", audit.write_source(OWNER), "panel")

print("FAILED: %d" % len(FAILED) if FAILED else "all ok")
sys.exit(1 if FAILED else 0)
