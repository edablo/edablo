#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_action_selected.py -- T2035 part 2: a table "Set field values"
button acting on the SELECTED rows resolves values PER ROW (each row its own next
Friday), refuses above the cap, and names a dead field. DB reads are stubbed.

    python3 backend/scripts/test_action_selected.py
"""
import datetime as _d
import json
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from backend.scripts.skip_policy import skip_import  # noqa: E402

try:
    from fastapi import HTTPException
    from backend import action_selected as AS
    from backend import router_baserow as RB
    from backend.action_dynamic_values import _next_weekday_after
except Exception as exc:                                  # pragma: no cover
    skip_import("test_action_selected", exc)

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS  " if cond else "FAIL  ") + name + ("" if cond else "  " + str(detail)))


class _Conn:
    def cursor(self): return None
    def close(self): pass


today = _d.date.today()
far = today + _d.timedelta(days=30)
DATA = {1: {"Dostawa do": None}, 2: {"Dostawa do": far.isoformat()}, 3: {"Dostawa do": (today - _d.timedelta(days=5)).isoformat()}}
reads = []


class _Resp:
    def __init__(self, body): self.body = json.dumps(body).encode()


AS.pg_connect = lambda: _Conn()
AS.field_catalog = lambda cur, tid: [(501, "Dostawa do", None)]
AS.require_table_in_tenant = lambda tid, ten: None
RB.get_table_record = lambda table_id, row_id, pageId, widgetId, current: (reads.append((row_id, pageId, widgetId)), _Resp(DATA[row_id]))[1]

VALS = {"field_501": {"mode": "dynamic", "src": "nextFridayAfterValue"}}
CTX = {"tenant_id": 1}
out = AS.resolve_selected(VALS, {"tableId": "900", "rowIds": [1, 2, 3, 2]}, CTX, "pg_x", "w_tbl")
by = {r["rowId"]: r["values"]["Dostawa do"] for r in out["rows"]}
fri = lambda d: _next_weekday_after(d, 4).strftime("%Y-%m-%d")
check("each row gets ITS OWN next Friday (empty / future / past)",
      by == {1: fri(today), 2: fri(far), 3: fri(today)}, by)
check("duplicate row ids are collapsed (3 rows, not 4)", len(out["rows"]) == 3, out["rows"])
check("rows read with the PAGE widget as context (the scoped read)", all(p == "pg_x" and w == "w_tbl" for _, p, w in reads), reads)
two = AS.resolve_selected({"field_501": {"mode": "dynamic", "src": "twoWeeksAfterValue"}}, {"tableId": "900", "rowIds": [1, 2, 3]}, CTX, "pg_x", "w_tbl")
wk2 = lambda d: (d + _d.timedelta(days=14)).isoformat()
check("extend by two weeks: each row from its own date (T2607)",
      {r["rowId"]: r["values"]["Dostawa do"] for r in two["rows"]} == {1: wk2(today), 2: wk2(far), 3: wk2(today)}, two["rows"])
check("answer names scope + table", out["scope"] == "selected" and out["tableId"] == "900")


def code_of(fn):
    try:
        fn()
    except HTTPException as e:
        return e.status_code
    return None


check("above the cap -> 422", code_of(lambda: AS.resolve_selected(VALS, {"tableId": 900, "rowIds": list(range(1, AS.SELECTED_CAP + 2))}, CTX, "p", "w")) == 422)
check("no rows -> 400", code_of(lambda: AS.resolve_selected(VALS, {"tableId": 900, "rowIds": []}, CTX, "p", "w")) == 400)
check("a field no longer in the table -> 422", code_of(lambda: AS.resolve_selected({"field_999": "x"}, {"tableId": 900, "rowIds": [1]}, CTX, "p", "w")) == 422)
reads.clear()
lit = AS.resolve_selected({"field_501": "2026-12-24"}, {"tableId": 900, "rowIds": [1, 2]}, CTX, "p", "w")
check("a literal value reads no rows and goes to every row", not reads and all(r["values"]["Dostawa do"] == "2026-12-24" for r in lit["rows"]))
_ra = open(os.path.join(_ROOT, "backend", "router_actions.py")).read()
check("router: page button with scope 'selected' goes to resolve_selected BEFORE the record-only refusal",
      _ra.index("resolve_selected(values, body.get('context')") < _ra.index("Set-values action is only available on a record button"))

print("\n%d passed, %d failed" % (len(PASS), len(FAIL)))
sys.exit(1 if FAIL else 0)
