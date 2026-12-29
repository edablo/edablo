#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2717: a pivot column "Visible to" other roles answers without its numbers.

  python3 backend/scripts/test_pivot_column_roles.py
"""
import json, os, sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
os.environ.setdefault("JWT_SECRET", "x" * 40)
from fastapi.responses import JSONResponse  # noqa: E402
from backend import pivot_roles as R  # noqa: E402

FAIL = []


def ok(label, cond):
    print(("PASS  " if cond else "FAIL  ") + label)
    if not cond:
        FAIL.append(label)


METRICS = [{"agg": "count"}, {"agg": "sum", "fieldId": 7, "visibleTo": ["role1"]}]
R.resolve_op_context = lambda *a, **k: ("widget", {"config": {"metrics": METRICS}})
R.can_design = lambda c: False
body = {"widgetId": "w", "pageId": "p", "metrics": [{"agg": "count"}, {"agg": "sum", "fieldId": "7"}]}
answer = {"metrics": [{"data": [1]}, {"data": [9]}], "totals": [1, 9],
          "groups": [{"metrics": [{"data": [1]}, {"data": [9]}], "subtotals": [1, 9]}]}


def ask(role):
    return json.loads(R.narrow({"role": role, "roles": [role]}, body, JSONResponse(answer)).body)


got = ask("role2")
ok("another role: no numbers of the column", got["metrics"][1]["data"] == [None] and got["totals"] == [1, None])
ok("grouped too", got["groups"][0]["metrics"][1]["data"] == [None] and got["groups"][0]["subtotals"] == [1, None])
ok("a listed role: all of it", ask("role1") == answer)
sys.exit(1 if FAIL else 0)
