#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_schema_lookup.py -- T1347: the schema reads that used to be ~55 copies.

Pure-Python (a recording cursor, no PG). What it guards:
  1. primary_field selects by the "primary" FLAG, never by "order" -- the copy
     router_stat carried relabelled every link chip after a column reorder.
  2. junction_cols is the sql_ident rule, self-link included: from_/to_ on a
     self-referential relation, table<A>/table<B> across tables. The hand-built
     `"table" + tid + "model_id"` router_aggregate used raised UndefinedColumn
     on every self-link (BOM 860, rel 1045) and the footer showed blank.
  3. field_catalog keeps the (id, name, model) shape every former loop unpacks,
     and orders by "order" then id.
  4. link_meta / select_options / option_labels return the documented shapes
     and hit the documented tables, so a caller cannot drift back to its own SQL
     without the difference showing here.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))

from backend import schema_lookup as sl   # noqa: E402
from backend import sql_ident as _sid     # noqa: E402
from backend.link_dim_filter import junction_cols   # noqa: E402


class Cur:
    """Records every execute(); answers fetch* from a canned queue."""
    def __init__(self, rows=None):
        self.calls = []
        self.rows = list(rows or [])
    def execute(self, sql, params=None):
        self.calls.append((" ".join(sql.split()), params))
    def fetchone(self):
        return self.rows.pop(0) if self.rows else None
    def fetchall(self):
        out, self.rows = list(self.rows), []
        return out


passed = failed = 0
def check(cond, msg):
    global passed, failed
    if cond:
        passed += 1
    else:
        failed += 1
        print("FAIL:", msg)


# 1. primary is a flag
cur = Cur([(11, "Nazwa")])
check(sl.primary_field(cur, "938") == (11, "Nazwa"), "primary_field returns (id, name)")
sql, params = cur.calls[0]
check('"primary" = true' in sql and "trashed = false" in sql, "primary_field filters on the primary flag")
check('ORDER BY "order"' not in sql, "primary_field must not rely on column order")
check(params == (938,), "primary_field coerces the table id to int")
check("pg_attribute" in sql and "attisdropped" in sql, "T2204: primary_field requires the primary to have a physical column")
check(sl.primary_field(Cur([]), 1) == (None, None), "no primary -> (None, None), not an exception")

# 2. junction columns: one rule, self-link included
check(junction_cols(860, 860) == ("from_table860model_id", "to_table860model_id"),
      "self-link junction is from_/to_ (the router_aggregate class)")
check(junction_cols(938, 860) == ("table938model_id", "table860model_id"),
      "cross-table junction is table<A>/table<B>")
check(junction_cols(860, 860, 100, 50) == ("to_table860model_id", "from_table860model_id"),
      "self-link with a twin orients by field id (same rule as sql_ident)")
check(junction_cols(860, 860) == _sid.link_relation_cols(860, 860), "junction_cols IS link_relation_cols")
check(_sid.rel(1045) == "database_relation_1045", "sql_ident.rel names the junction table")

# 3. catalogue shape and order
cur = Cur([(1, "A", "textfield", True), (2, "B", "linkrowfield", False)])
rows = sl.field_catalog(cur, "5")
check(rows == [(1, "A", "textfield"), (2, "B", "linkrowfield")], "field_catalog yields (id, name, model)")
sql, params = cur.calls[0]
check("django_content_type" in sql and 'ORDER BY f."order" ASC, f.id ASC' in sql, "field_catalog joins the type and orders by order, id")
check(params == (5,), "field_catalog coerces the table id")
cur = Cur([(1, "A", "textfield", True)])
check(sl.field_catalog_with_primary(cur, 5) == [(1, "A", "textfield", True)], "with_primary keeps the flag as bool")
cur = Cur([(7, "Name"), (8, "Qty")])
check(sl.field_name_map(cur, 5) == {"Name": "field_7", "Qty": "field_8"}, "field_name_map is title -> field_<id>")

# 4. link meta and options
cur = Cur([(30, 860, 1045, 31, True), (32, 938, 1046, None, None)])
lm = sl.link_meta_many(cur, ["30", 32])
check(lm[30] == (860, 1045, 31, True) and lm[32] == (938, 1046, None, True), "link_meta_many: (target, rel, twin, multiple); NULL multiple reads as True")
check(cur.calls[0][1] == ([30, 32],), "link_meta_many passes an int list to ANY(%s)")
check(sl.link_meta_many(Cur(), []) == {}, "empty id list -> {} without a query")
check(sl.link_meta(Cur([(30, 860, 1045, 31, False)]), 30) == (860, 1045, 31, False), "link_meta is the one-id form")
check(sl.link_meta(Cur([]), 99) is None, "unknown link field -> None")
cur = Cur([(1, "Red", "red"), (2, "Blue", None)])
check(sl.select_options(cur, 4) == [(1, "Red", "red"), (2, "Blue", "")], "select_options: (id, value, color), NULL colour -> ''")
check('ORDER BY "order" ASC, id ASC' in cur.calls[0][0], "select_options keeps option order")
cur = Cur([(1, "Red"), (2, "Blue")])
check(sl.option_labels(cur, [1, None, "2"]) == {1: "Red", 2: "Blue"}, "option_labels drops None and coerces ids")
check(sl.option_labels(Cur(), []) == {}, "option_labels with no ids -> {} without a query")

# T2201: a link chip's label column must be a COLUMN. A link-field primary has
# none (trial1 "Lista usług": primary "Cena" -> 1465), and reading it as the
# label 500'd the whole source-table read.
SCALARS = {"textfield", "numberfield"}
cur = Cur([(17583, False)])
check(sl.label_field(cur, "1462", SCALARS) == (17583, False), "label_field: non-primary scalar when the primary is not one")
sql, params = cur.calls[0]
check("ct.model = ANY(%s)" in sql and "trashed = false" in sql, "label_field filters by model and drops trashed fields")
check('ORDER BY COALESCE(f."primary", false) DESC, f."order", f.id' in sql, "label_field prefers the primary, then column order")
check(params == (1462, ["numberfield", "textfield"]), "label_field coerces the table id and passes a stable model list")
check(sl.label_field(Cur([(11, True)]), 938, SCALARS) == (11, True), "label_field: scalar primary wins")
check(sl.label_field(Cur([]), 1, SCALARS) == (None, False), "no scalar field -> (None, False), not an exception")

from backend.baserow_rows_common import _link_display_col, _SCALAR_DISPLAY_MODELS   # noqa: E402
cur = Cur([(17583, False)])
check(_link_display_col(cur, 1462, 17644, {}) == ("field_17583", False), "_link_display_col: link-type primary falls back to a scalar column")
check(cur.calls[0][1][1] == sorted(_SCALAR_DISPLAY_MODELS), "_link_display_col asks only for scalar display models")
check(_link_display_col(Cur([]), 1462, 17644, {}) == (None, False), "_link_display_col: no scalar field -> None (chips show the row id)")

print(f"RESULT: {passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
