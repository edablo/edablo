#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_pat_batch_routes.py -- T2315.
#
# Personal API tokens reach rows/bulk-create, bulk-patch and bulk-delete. What
# this test pins down:
#   A. _pat_batch_guard: a token may not use {"mode":"async"} (the job-status
#      route is not on its allowlist) nor send more than _BR_BATCH_MAX items; a
#      cookie session is untouched by both limits;
#   B. every batch route CALLS the guard, and calls the same permission gates as
#      its single-row twin (AST, the call not the import) -- a token gets through
#      a batch route exactly what it gets through the single route, no more;
#   C. bulk-create reports created_index; bulk-patch names every rejected row.
#
# Run: python3 backend/scripts/test_pat_batch_routes.py   (from the repo root)
import ast
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

from fastapi import HTTPException  # noqa: E402
from backend.scripts.skip_policy import skip_import  # noqa: E402

FAILS = []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        FAILS.append(name)


def status_of(fn):
    try:
        fn()
    except HTTPException as exc:
        return exc.status_code
    return 200


try:
    from backend.router_baserow_write import _BR_BATCH_MAX   # T2402: the handlers call the wrapper
    from backend.personal_tokens import batch_guard as _pat_batch_guard
except Exception as e:  # pragma: no cover
    skip_import("test_pat_batch_routes", e)

PAT = {"session": {"login": "jan@x", "pat": "abc123def456", "pat_scope": "data"},
       "tenant_id": "northwind"}
COOKIE = {"session": {"login": "jan@x"}, "tenant_id": "northwind"}

print("[A] guard")
check("token, sync, 200 rows -> allowed",
      status_of(lambda: _pat_batch_guard(PAT, {}, _BR_BATCH_MAX)) == 200)
check("token, 201 rows -> 422",
      status_of(lambda: _pat_batch_guard(PAT, {}, _BR_BATCH_MAX + 1)) == 422)
check("token, async -> 422",
      status_of(lambda: _pat_batch_guard(PAT, {"mode": "async"}, 5)) == 422)
check("cookie session, async 5000 rows -> untouched",
      status_of(lambda: _pat_batch_guard(COOKIE, {"mode": "async"}, 5000)) == 200)
check("no current -> untouched", status_of(lambda: _pat_batch_guard(None, None, 9999)) == 200)

print("[B] gate calls per route")
with open(os.path.join(ROOT, "backend", "router_baserow_write.py"), encoding="utf-8") as f:
    SRC = f.read()
TREE = ast.parse(SRC)


def calls_of(fname):
    for node in ast.walk(TREE):
        if isinstance(node, ast.FunctionDef) and node.name == fname:
            return {c.func.id for c in ast.walk(node)
                    if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)}
    return None


PAIRS = (
    # batch route              single twin              gates both must call
    ("bulk_create_table_rows", "create_table_row",
     {"require_table_in_tenant", "_require_widget_access"}),
    ("bulk_patch_table_rows",  "patch_table_record",
     {"require_table_in_tenant", "_require_widget_access", "_require_rows_in_scope"}),
    ("bulk_delete_table_rows", "delete_table_row",
     {"require_table_for_row_delete", "_require_widget_access", "_require_widget_op",
      "_require_rows_in_scope"}),
)
for batch, single, gates in PAIRS:
    b, s = calls_of(batch), calls_of(single)
    check(f"{batch} exists", b is not None)
    check(f"{single} exists", s is not None)
    if b is None or s is None:
        continue
    check(f"{batch} calls _bulk_guard (token guard + session cap)", "_bulk_guard" in b)
    for g in sorted(gates):
        check(f"{single} calls {g}", g in s)
        check(f"{batch} calls {g}", g in b)
# the per-row field and workflow gates
check("bulk-patch runs _reject_hidden_write + validate_write per row",
      {"_reject_hidden_write", "validate_write"} <= calls_of("bulk_patch_table_rows"))
check("bulk-create runs _reject_hidden_write", "_reject_hidden_write" in calls_of("bulk_create_table_rows"))
check("bulk-create rows run validate_write", "validate_write" in calls_of("_run_bulk_create"))

print("[C] response shape")
check("bulk-create returns created_index", '"created_index": created_index' in SRC)
check("bulk-patch 422 names every rejected row", '"rows": _rejected' in SRC)
check("bulk-patch reports failed chunks", '"errors": errors' in SRC)
from backend import personal_tokens as _pt  # noqa: E402
check("token cap == Baserow batch cap", _pt.BATCH_MAX == _BR_BATCH_MAX)
from backend import bulk_guard as _bg  # noqa: E402
check("bulk_guard wraps the personal_tokens guard", _bg._pat_batch_guard is _pt.batch_guard)

# negative control: the AST helper sees a missing call
TREE_BAK, TREE = TREE, ast.parse("def bulk_x():\n    import _pat_batch_guard\n")
check("negative control: an import is not a call", "_pat_batch_guard" not in calls_of("bulk_x"))
TREE = TREE_BAK

print()
if FAILS:
    print(f"{len(FAILS)} FAILED")
    sys.exit(1)
print("all passed")
