#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2692: a row rule that names what no longer resolves matches no row.

"Is none of <option>" after the option was renamed or deleted (on a select, a
multi-select or a lookup of one), and "is exactly <name>" for a name that is no
account. Stub cursor, no database.

    python3 backend/scripts/test_t2692_row_rules.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from backend import row_scope as RS                     # noqa: E402
from backend.row_scope_options import gone_options      # noqa: E402
from backend.filters_user import _user_exactly          # noqa: E402

FAILED = []


def check(name, cond, detail=""):
    print(("PASS  " if cond else "FAIL  ") + name + (("  => " + str(detail)) if detail and not cond else ""))
    if not cond:
        FAILED.append(name)


OPTIONS = {1: ["Open", "Done"], 2: ["a", "b"], 30: ["VIP"], 40: []}
LOOKUPS = {3: 30, 4: 40}
FIELDS = [(1, "Status", "singleselectfield"), (2, "Tags", "multipleselectfield"),
          (3, "Category", "lookupfield"), (4, "Note", "lookupfield")]


class Cur:
    def execute(self, sql, params):
        fid = int(params[0])
        if "database_lookupfield" in sql:
            self.rows = [(LOOKUPS.get(fid),)]
        else:
            self.rows = [(v,) for v in OPTIONS.get(fid, [])]

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return self.rows


def gone(field, op, value):
    return gone_options(Cur(), [{"field": field, "operator": op, "value": value}], FIELDS)


check("select: 'is none of' a live option is fine", gone("field_1", "single_select_is_none_of", "Done") == [])
check("...of a gone one is named", gone("field_1", "single_select_is_none_of", "Open,Old") == ["field_1=Old"])
check("...'is not' too, keyed by title", gone("Status", "neq", "Old") == ["field_1=Old"])
check("multi-select: 'has none of' a gone one", gone("field_2", "multiple_select_has_not", "a,z") == ["field_2=z"])
check("lookup of a select", gone("field_3", "nanyof", "Regular") == ["field_3=Regular"])
check("lookup of anything else is not judged", gone("field_4", "neq", "free text") == [])
check("a positive condition is not judged: it narrows", gone("field_1", "single_select_is_any_of", "Old") == [])

RS.unknown_field_ids = lambda *a: []
RS.resolve_identity_leaves = lambda cur, tid, tree, current, rows: (tree, [])
RS.inexact_token_leaves = lambda *a: []
RS._utok.substitute_tree = lambda tree, ident: (tree, True)
RS._utok.identity_of = lambda current: None
RS._build_where_from_br_filters = lambda *a: (" AND true", [])
rule = lambda v: {"logicalOperator": "and", "conditions": [
    {"field": "field_1", "operator": "single_select_is_none_of", "value": v}]}
check("boundary: a live rule compiles", RS._compile(Cur(), 5, rule("Done"), {"tenant_id": "t"}, FIELDS) is not None)
check("boundary: a rule naming a gone option denies", RS._compile(Cur(), 5, rule("Old"), {"tenant_id": "t"}, FIELDS) is None)


class Cond:
    fmodel, col, fid, tid = "multiplecollaboratorsfield", 't."field_7"', 7, 5

    def __init__(self, names, ids):
        self.csv, self._ids = names, ids

    def user_ids(self):
        return self._ids


import backend.filters_user as FU                       # noqa: E402
FU._mc = lambda c: True
FU._mc_exists = lambda c, extra="", negate=False: "NOT EXISTS(x)" if negate else "EXISTS(x)"
check("'is exactly' a name that is no account: no row", _user_exactly(Cond(["Nobody"], [])) == ("false", []))
check("'is exactly' nothing keeps meaning nobody assigned", _user_exactly(Cond([], [])) == ("NOT EXISTS(x)", []))

print("FAILED: %s" % FAILED if FAILED else "ALL PASS")
sys.exit(1 if FAILED else 0)
