#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_link_children_count.py -- T1157 regression suite.

The Levels tree counts a node's children off the parent's own link cell, which
holds ids and labels: with a filter on the level, that cell cannot say how many
children SURVIVE, so T1114 answered `null` and both the badge and
hideEmptyBranches switched themselves off. This endpoint is the missing number,
and the three things worth pinning are the three that would rot quietly:

  1. The filter subquery is built by link_dim_filter (the module the T1109
     ratchet exists to protect), and it accepts the caller's ID EXPRESSION --
     the junction column here, `<alias>.id` for a grouping dimension. If someone
     "simplifies" the helper back to a hardcoded `.id`, the counter starts
     filtering on the WRONG id and the tree hides the wrong parents.
  2. link_dim_filter_sql keeps emitting exactly what it emitted before the
     extraction: same string, same params. The refactor must be invisible to it.
  3. The gates: an unusable request is 422 and a role that may not read the
     filtered field is 403 -- never a quietly wrong zero, which is the one
     failure mode a COUNT can hide better than a list can.

Pure unit test: no HTTP, no database. The SQL compiler and the permission reads
are stubbed, because what is under test is the shape of what gets built and who
is refused, not Postgres.

    python3 backend/scripts/test_link_children_count.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from fastapi import HTTPException                       # noqa: E402
from backend import link_dim_filter as ldf              # noqa: E402
from backend import router_links as rl                  # noqa: E402
# T1953: the reachable-tables gate has its own suite (test_table_reach.py) and
# needs the sidebar/page files and the DB; this suite tests what lies BEHIND it.
rl.require_table_reachable = lambda *a, **k: None
# T2444: the same for the workspace gate and the row boundary (test_permission_core_closed.py).
ldf.require_table_in_tenant, ldf.row_scope_where = (lambda *a: 1), (lambda *a, **k: ("", []))
ldf._outside_reach = lambda *a: False   # T2692: test_t2692_reach.py

FAILED = []


def check(name, cond, detail=""):
    print(("PASS  " if cond else "FAIL  ") + name + (("  => " + str(detail)) if detail and not cond else ""))
    if not cond:
        FAILED.append(name)


class _Cur:
    """Just enough cursor for the field-list read the helper does."""
    def __init__(self, rows=None):
        self.rows = rows or [(1, "Name", "textfield")]
    def execute(self, *a, **k):
        pass
    def fetchall(self):
        return self.rows
    def fetchone(self):
        return self.rows[0] if self.rows else None


def with_stubs(fn):
    """Stub the compiler + the blocked-columns read for one call."""
    real_build, real_blocked = ldf._build_where_from_br_filters, ldf._blocked_cols
    ldf._build_where_from_br_filters = lambda cur, tid, frag, fields, tenant: (' AND "field_9" = %s', ["x"])
    ldf._blocked_cols = lambda current, tid: set()
    try:
        return fn()
    finally:
        ldf._build_where_from_br_filters, ldf._blocked_cols = real_build, real_blocked


# 1. the id EXPRESSION is the caller's, and the conditions stay contained
sql, params = with_stubs(lambda: ldf.link_target_filter_sql(
    _Cur(), {"tenant_id": "t"}, 1099, '{"conditions":[{"field":"field_9","operator":"eq","value":"x"}]}', 'j."table1099model_id"', "t"))
check("counter: the junction COLUMN is what gets tested, not <alias>.id",
      sql.startswith(' AND j."table1099model_id" IN (SELECT t.id FROM "database_table_1099" t'), sql)
check("counter: the conditions live INSIDE the subquery over the linked table",
      sql.rstrip().endswith('WHERE NOT t.trashed AND "field_9" = %s)'), sql)
check("counter: parameters are passed through in order", params == ["x"], params)

# 2. the grouping dimension is untouched by the extraction
sql2, params2 = with_stubs(lambda: ldf.link_dim_filter_sql(
    _Cur(), {"tenant_id": "t"}, 1099, '{"conditions":[{"field":"field_9","operator":"eq","value":"x"}]}', "lt0", "t"))
check("dimension: still emits <alias>.id IN (...) exactly as before",
      sql2 == ' AND lt0.id IN (SELECT t.id FROM "database_table_1099" t WHERE NOT t.trashed AND "field_9" = %s)', sql2)
check("dimension: parameters unchanged", params2 == ["x"], params2)

# 3. an empty filter is not a filter -- both entry points stay silent
check("empty filter -> no fragment (counter)",
      ldf.link_target_filter_sql(_Cur(), {}, 1099, "", 'j."c"', "t") == ("", []))
check("empty filter -> no fragment (dimension)",
      ldf.link_dim_filter_sql(_Cur(), {}, 1099, "", "lt0", "t") == ("", []))

# 4. a filter on something that is not a link is refused, not ignored
try:
    ldf.link_target_filter_sql(_Cur(), {}, None, '{"conditions":[{"field":"field_9","operator":"eq","value":"x"}]}', 'j."c"', "t")
    check("non-link target -> 400", False, "no exception")
except HTTPException as e:
    check("non-link target -> 400 with a readable reason",
          e.status_code == 400 and "requires a link dimension" in str(e.detail), e.detail)

# 5. a role that cannot read the filtered field gets 403 from the counter path
real_blocked = ldf._blocked_cols
ldf._blocked_cols = lambda current, tid: {"field_9"}
try:
    ldf.link_target_filter_sql(_Cur(), {}, 1099, '{"field":"field_9"}', 'j."c"', "t")
    check("blocked field in the filter -> 403", False, "no exception")
except HTTPException as e:
    check("blocked field in the filter -> 403", e.status_code == 403, e.detail)
finally:
    ldf._blocked_cols = real_blocked

# 6. the endpoint's own argument gates (no DB touched: they run before _pg())
_perm_real = rl._perm_field_blocked
rl._perm_field_blocked = lambda current, tid: set()
cur_user = {"tenant_id": "sandbox"}
_req_real = rl.require_table_in_tenant
rl.require_table_in_tenant = lambda tid, tenant: None
rl.require_field_in_table = lambda fid, tid, cur=None: int(fid)   # T2443: own test, test_tenant_ids.py
try:
    for body, code, why in [
        ({"rowIds": [1]}, 422, "linkFieldId required"),
        ({"linkFieldId": "field_1"}, 422, "rowIds must be a non-empty list"),
        ({"linkFieldId": "field_1", "rowIds": []}, 422, "empty rowIds"),
        ({"linkFieldId": "field_1", "rowIds": list(range(rl._COUNT_MAX_PARENTS + 1))}, 422, "over the cap"),
        ({"linkFieldId": "field_1", "rowIds": ["not-an-id"]}, 422, "non-integer rowIds"),
    ]:
        try:
            rl.link_children_count("1098", body=body, current=cur_user)
            check("gate: " + why + " -> 422", False, "no exception")
        except HTTPException as e:
            check("gate: " + why + " -> 422", e.status_code == code, e.status_code)
    # the link field itself is role-gated, before anything is read
    rl._perm_field_blocked = lambda current, tid: {"field_1"}
    try:
        rl.link_children_count("1098", body={"linkFieldId": "field_1", "rowIds": [1]}, current=cur_user)
        check("gate: blocked LINK field -> 403", False, "no exception")
    except HTTPException as e:
        check("gate: blocked LINK field -> 403", e.status_code == 403, e.detail)
finally:
    rl._perm_field_blocked = _perm_real
    rl.require_table_in_tenant = _req_real

print()
if FAILED:
    print("FAILED: " + ", ".join(FAILED))
    sys.exit(1)
print("test_link_children_count: OK")
