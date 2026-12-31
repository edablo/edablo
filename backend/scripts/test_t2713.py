#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2713: a link field's filter from the other side of the link, and no notices to people
who have never signed in.
    python3 backend/scripts/test_t2713.py
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from backend.scripts.skip_policy import skip_import   # noqa: E402

try:
    from backend import link_reverse as LR, link_scope as LS, link_targets as LT
    from backend import notif_email as NE, tenant_users as TU
except ImportError as e:
    skip_import("test_t2713", e)

FAILS = []


def check(name, got, want=True):
    print(("  ok   " if got == want else "  FAIL ") + name + ("" if got == want else " -- got %r, want %r" % (got, want)))
    if got != want:
        FAILS.append(name)


# Orders (10) . Machine (field 100) -> Machines (20); its other side is Machines . Orders (200).
# The filter is on Orders.Machine: state is ready (field 201 of Machines).
ME = {"tenant_id": "t", "session": {"login": "a@example.org"}, "user": {"roles": ["role1"], "role": "role1"}}
META = {200: (10, 7, 100, True), 100: (20, 7, 200, True), 300: (30, 8, None, True)}
STATE = {1: "ready", 2: "broken"}                       # machines
CUSTOMER = {1: "Acme", 2: "Acme"}                       # machines, field 202
ORDERS = {50: "Acme", 51: "Other", 52: None}            # orders, field 101 = customer


def leaf(field, value):
    return {"type": "condition", "field": field, "operator": "equal", "value": value}


def tree(*leaves):
    return {"logicalOperator": "and", "conditions": list(leaves)}


FILTERS = {}
LR._field_link_filter = lambda table, col, tenant=None: FILTERS.get((int(table), col))
LR.link_meta = lambda cur, fid: META.get(int(fid))
LR.link_meta_many = lambda cur, fids: {f: META[f] for f in fids if f in META}
LR.select_options_many = lambda cur, fids: {}
LR.field_catalog = lambda cur, tid: {10: [(100, "Machine", "linkrowfield"), (101, "Customer", "textfield")],
                                     20: [(200, "Orders", "linkrowfield"), (201, "State", "textfield"), (202, "Customer", "textfield")]}[int(tid)]
LR.settle_me = lambda cur, tid, text, current, rows: text


def build(cur, tid, text, rows, tenant):
    """The compiler, for "field equals value": the fake cursor reads the params back."""
    conds = json.loads(text)["conditions"]
    return "".join(" AND t.%s = %%s" % c["field"] for c in conds), [c["value"] for c in conds]


LR._build_where_from_br_filters = build
COLS = {"field_201": STATE, "field_202": CUSTOMER}


class Cur:
    asked = 0

    def execute(self, sql, params=()):
        if sql.startswith("SELECT EXISTS"):
            Cur.asked += 1
            self.rows = [(holds(sql, params),)]
        else:
            ids = params[0] if params else list(ORDERS)
            self.rows = [(i, ORDERS[i]) if "field_101" in sql else (i,) for i in ids if i in ORDERS]

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0]


def holds(sql, params):
    row = params[0]
    named = [w.split(" ")[0] for w in sql.split(" AND t.")[1:] if w.startswith("field_")]
    return all(COLS[c].get(row) == v for c, v in zip(named, params[1:]))


def allowed(machine, only=None):
    """The orders that machine `machine` may take, as the clause says it."""
    sql, params, by_row = LR.reverse_clause(Cur(), ME, 20, 200, machine, only)
    ids = sorted(only or ORDERS)
    if not sql:
        return ids, by_row
    if "ANY" in sql:
        return [i for i in ids if i in params[0]], by_row
    return (ids if holds(sql, params) else []), by_row


print("the filter of a link field, from the linked record")
check("without a filter nothing changes", allowed(2), ([50, 51, 52], False))
FILTERS[(10, "field_100")] = tree(leaf("field_201", "ready"))
check("a machine that passes takes any order", allowed(1), ([50, 51, 52], True))
check("a machine that does not pass takes none", allowed(2), ([], True))
check("a record that is not saved yet is not judged", LR.reverse_clause(Cur(), ME, 20, 200, None), ("", [], True))
check("a link without another side has nothing to ask", LR.reverse_clause(Cur(), ME, 10, 300, 1), ("", [], False))
check("the forward field is not touched by its own filter", LR.reverse_clause(Cur(), ME, 10, 100, 50), ("", [], False))
FILTERS[(10, "field_100")] = tree(leaf("field_202", {"kind": "field", "fieldId": "field_101"}))
check('"the same customer": only orders of that customer, and those without one (skip)', allowed(1), ([50, 52], True))
check("...for the ids of a write too", allowed(1, only=[51, 52]), ([52], True))
FILTERS[(10, "field_100")] = tree(leaf("field_202", {"kind": "field", "fieldId": "field_101", "onEmpty": "skip"}), leaf("field_201", "ready"))
check("both kinds together", (allowed(1)[0], allowed(2)[0]), ([50, 52], []))
FILTERS[(10, "field_100")] = tree(leaf("field_201", {"kind": "field", "fieldId": "field_999"}))
check("a compared field that is gone counts as empty", allowed(2), ([50, 51, 52], True))
ORDERS_WAS, LR.MAX_ASKED = dict(ORDERS), 1
FILTERS[(10, "field_100")] = tree(leaf("field_202", {"kind": "field", "fieldId": "field_101"}))
Cur.asked = 0
check("a list with too many different values is not narrowed", (allowed(1)[0], Cur.asked), ([50, 51, 52], 0))
check("...the write still is", allowed(1, only=[50, 51]), ([50], True))
LR.MAX_ASKED = 500

print("the picker and the write ask the same clause")
seen = []
LS.reverse_clause = lambda cur, cu, t, f, row, only=None: seen.append((row, only)) or (" AND REV", [9], True)
LS.require_field_in_table = lambda *a: None
LS._perm_field_blocked = LS._perm_edit_blocked = lambda *a, **k: set()
LS._perm_link_filter = lambda *a, **k: None
LS._link_display_col = lambda *a: ("field_5", None)
sys.modules["backend.permissions"]._field_meta_fields = lambda *a, **k: {}


class One:
    def execute(self, *a): pass
    def fetchone(self): return (10, None)


info = {}
check("the scope carries it", LS.link_candidate_scope(One(), ME, 20, 200, rowId="1", scope_out=info)[2:], (" AND REV", [9]))
check("...and says that the list depends on the record", info["row_scoped"])
LS.link_candidate_scope(One(), ME, 20, 200, scope_out=info)
check("also when the list was asked for without a record", info["row_scoped"])
LS.link_candidate_scope(One(), ME, 20, 200, writing=True, scope_out=info)
check("a new record's write is remembered for the next one", info["row_scoped"], False)
seen.clear()
check("a dropdown that filters a list is not narrowed", (LS.link_candidate_scope(One(), ME, 20, 200, dropId="d")[2], seen), ("", []))
asked = []
LT._picker_scope = lambda cur, cu, t, f, **kw: asked.append(kw.get("only")) or (10, 5, "", [])
LT._rows = lambda cur, t, ids, *a: set(ids)
LT.row_scope_id_clause = lambda *a: ("", [])
LT.pg_connect = lambda: type("C", (), {"cursor": lambda s: None, "close": lambda s: None})()
LT.check_added(ME, 20, 1, 200, [50, 51], None, None)
check("a link route names the ids it adds", asked, [[50, 51]])

print("one import that creates and updates")


def imported(order):
    """T2741: the filter of the other side binds stored records only. Rows of one LinkCheck, in
    this order (None = a new record); record 1 may link 50, not 51."""
    LT._picker_scope = lambda cur, cu, t, f, rowId=None, scope_out=None, **kw: (
        scope_out.update(row_scoped=rowId is not None) or (10, 5, "" if rowId is None else " AND REV", []))
    LT._rows = lambda cur, t, ids, clause="", params=(): {i for i in ids if "REV" not in clause or i == 50}
    LT.unrestricted = lambda cu: False
    LT.LinkCheck._load = lambda self, cur: self.__dict__.update(
        _catalog={"Orders": (200, "linkrowfield")}, _links={"Orders": (200, 10, 1, 2)})
    LT.LinkCheck._stored = lambda self, cur, link, row_id: set()
    one = LT.LinkCheck(ME, 20)
    return [bool(one.errors({"Orders": [51]}, row_id=r)) for r in order]


check("a new record first, then a stored one", imported([None, 1, None]), [False, True, False])
check("the other way round", imported([1, None, 1]), [True, False, True])

print("notices wait for the first sign-in")
FMAP = {"email": "field_1", "active": "field_2", "last_login": "field_3", "must_reset": "field_4"}
TU.tenant_users_table = lambda t: (900, dict(FMAP))
SQL = []


class Users:
    rows = [(1, "in@example.org", "In", "role1", True, None, 5, None, False, False, False),
            (2, "new@example.org", "New", "role1", True, None, None, None, False, False, True)]

    def __enter__(self): return self
    def __exit__(self, *a): return False
    def execute(self, sql, params=()): SQL.append(sql)
    def fetchall(self): return self.rows


TU._pg_cursor = lambda *a, **k: Users()
NE._MEMBERS.clear()
check("a person who has signed in", NE.is_member("t", "In@example.org"))
check("an invited one who never has", NE.is_member("t", "new@example.org"), False)
check("the question: invited and no sign-in, so a password reset does not count", "(field_4 IS TRUE AND field_3 IS NULL)" in SQL[-1])
del FMAP["must_reset"]
TU.list_tenant_users("t")
check("a user table that cannot tell them apart keeps its mails", "IS TRUE AND" not in SQL[-1])

print("FAILED: %s" % FAILS if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
