#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
T1486: the schema canon answers the shapes people actually ask for, and the one
shape that kept being re-typed cannot come back unnoticed.

Two halves, and they fail differently on purpose.

RUNS the canon against a fake cursor. `select_options_many` is new, and the way
it would go wrong is not a crash: group by the wrong column and every field gets
another field's options, which reads as a data problem in five different routers.
`select_options` now DELEGATES to it, so its old 3-tuple contract is checked here
too -- that is the part a careless edit to the new function would silently break.

RATCHETS the shape. `FROM database_selectoption` outside schema_lookup was the
thing T1347 left behind: five call sites wrote their own because the canon had no
"options for several fields" and so was routed around. A canon that people route
around grows copies faster than it removes them, so the copies are now countable.
Deliberately NOT extended to `django_content_type`: several of those reads want
extra columns, which the audit called out as legitimate, and a gate that fires on
correct code teaches people to ignore it.

Stdlib only; run: python3 backend/scripts/test_schema_lookup_canon.py
"""
import ast
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

from backend import schema_lookup as sl   # noqa: E402  (leaf module, imports nothing)

_pass = _fail = 0


def ok(label, cond, extra=""):
    global _pass, _fail
    if cond:
        _pass += 1
        print("PASS  " + label)
    else:
        _fail += 1
        print("FAIL  " + label + ("  => " + str(extra)[:300] if extra else ""))


class FakeCur:
    """Records the SQL it is handed and replays canned rows."""

    def __init__(self, rows):
        self.rows, self.sql, self.args = rows, None, None

    def execute(self, sql, args=None):
        self.sql, self.args = sql, args

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None


def main():
    # ── select_options_many: grouping is the whole job
    cur = FakeCur([
        (10, 1, "New", "blue", 0),
        (10, 2, "Done", None, 1),
        (11, 3, "Low", "gray", 0),
    ])
    got = sl.select_options_many(cur, [10, 11])
    ok("options are grouped by their OWN field", sorted(got) == [10, 11], sorted(got))
    ok("each field keeps only its own options",
       [o[0] for o in got[10]] == [1, 2] and [o[0] for o in got[11]] == [3], got)
    ok("a null colour becomes '' rather than None (every caller concatenates it)",
       got[10][1][2] == "", got[10][1])
    ok("the fourth element is the stored order -- the reason this returns 4-tuples",
       got[10][0][3] == 0 and got[10][1][3] == 1, got[10])
    ok("the query asks for every field in ONE statement",
       "ANY(%s)" in cur.sql and cur.args == ([10, 11],), (cur.sql, cur.args))
    ok("no ids -> no query at all", sl.select_options_many(FakeCur([]), []) == {})
    ok("None ids are dropped, not passed to SQL",
       sl.select_options_many(FakeCur([]), [None]) == {})

    # ── select_options keeps its own statement; the two must order alike
    cur = FakeCur([(1, "New", "blue"), (2, "Done", None)])
    three = sl.select_options(cur, 10)
    ok("select_options still returns 3-tuples", all(len(t) == 3 for t in three), three)
    ok("...with (id, value, colour) in that order", three[0] == (1, "New", "blue"), three[0])
    ok("...and a NULL colour is '' here too", three[1][2] == "", three[1])
    ok("...and it asks for ONE field, not a list",
       "field_id = %s" in cur.sql and cur.args == (10,), (cur.sql, cur.args))
    # The two statements are separate on purpose (see select_options' docstring);
    # what must NOT differ is the order they return options in, because one is the
    # single-field view of the other.
    order = 'ORDER BY'
    ok("both option statements order by \"order\" then id",
       cur.sql.split(order)[1].strip() == '"order" ASC, id ASC'
       and sl._SELECT_OPTIONS_SQL.split(order)[1].strip() == 'field_id, "order" ASC, id ASC',
       (cur.sql.split(order)[-1], sl._SELECT_OPTIONS_SQL.split(order)[-1]))

    # ── field_type: the difference that used to be a third copy
    cur = FakeCur([(7, "textfield")])
    ok("field_type returns (table_id, model)", sl.field_type(cur, 3) == (7, "textfield"))
    ok("...and filters trashed fields by default", "trashed = false" in cur.sql, cur.sql)
    cur2 = FakeCur([(7, "textfield")])
    sl.field_type(cur2, 3, include_trashed=True)
    ok("...while include_trashed=True says so in the SQL, not by omission",
       "trashed" not in cur2.sql, cur2.sql)
    ok("a missing field is None, not an exception", sl.field_type(FakeCur([]), 3) is None)

    # ── the two catalogue statements cannot drift in WHERE or ORDER BY
    tail = sl._CATALOG_TAIL
    ok("both catalogue statements are built from one tail",
       sl.FIELD_CATALOG_SQL.endswith(tail) and sl._FIELD_CATALOG_DESC_SQL.endswith(tail))
    ok("the description variant differs ONLY in its columns",
       sl._FIELD_CATALOG_DESC_SQL.replace(", f.description", "") == sl.FIELD_CATALOG_SQL,
       sl._FIELD_CATALOG_DESC_SQL)

    # ── the ratchet: who else reads database_selectoption
    # filters_sql writes SUBQUERIES (an EXISTS inside a WHERE) and one value->id
    # lookup. Those are not this canon's shape and the audit said so; they are
    # named here so the count is a decision rather than an accident.
    ALLOWED = {"filters_sql.py": 3, "row_scope_options.py": 1}   # T2692: the bare set of live names
    strays = {}
    be = os.path.join(ROOT, "backend")
    for name in sorted(os.listdir(be)):
        if not name.endswith(".py") or name == "schema_lookup.py":
            continue
        with open(os.path.join(be, name), encoding="utf-8") as fh:
            n = len(re.findall(r"FROM database_selectoption", fh.read()))
        if n:
            strays[name] = n
    ok("nobody outside the canon reads database_selectoption except the documented "
       "subqueries in filters_sql", strays == ALLOWED,
       f"found {strays}, allowed {ALLOWED} -- add a call to schema_lookup, or, if this "
       f"really is a different SHAPE, widen ALLOWED here with the reason")

    # ── and the canon is a leaf: it must import nothing from the app
    tree = ast.parse(open(os.path.join(be, "schema_lookup.py"), encoding="utf-8").read())
    rel = [n for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and (n.level or 0) > 0]
    ok("schema_lookup imports nothing from the package (its whole premise)",
       not rel, [n.module for n in rel])

    print(f"\n{_pass} passed, {_fail} failed")
    return 1 if _fail else 0


if __name__ == "__main__":
    sys.exit(main())
