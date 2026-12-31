#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_row_level_events.py -- regression guard for T1984.

Live updates go row-level (the Airtable model): the Baserow WebSocket listener
forwards the ids of the rows a frame changed, and sse.broadcast() puts them on
the event as `changed` / `deleted`. A client then re-reads only those rows
instead of the whole table -- an n8n backfill of BOM took LIVE past its 4 GB
cgroup limit when every write meant a whole-table read per open widget (T1981).

Asserts:
  * every Baserow row frame shape yields the right (changed, deleted) ids;
  * a frame that does not name its rows yields (None, None) -> table-only event,
    i.e. a full reload: unknown never means "nothing changed";
  * broadcast() adds the ids, keeps the table-only shape without them, and
    falls back to table-only past ROW_EVENT_MAX_IDS.

Pure stdlib. Self-skips when the import chain is unavailable, never red.

    python3 backend/scripts/test_row_level_events.py
"""

import asyncio
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend.baserow_ws import _row_ids
    from backend import sse
except Exception as e:                                  # noqa: BLE001
    skip_import("test_row_level_events", e)

FAILS = []


def check(label, cond, extra=""):
    print(("PASS  " if cond else "FAIL  ") + label + ("" if cond else f"  => {extra}"))
    if not cond:
        FAILS.append(label)


# -- frame parsing ---------------------------------------------------------
r = _row_ids({"rows": [{"id": 4014}, {"id": 4015}]}, "rows_updated")
check("rows_updated -> changed ids", r == ([4014, 4015], []), r)
r = _row_ids({"rows": [{"id": 7}]}, "rows_created")
check("rows_created -> changed (client upserts)", r == ([7], []), r)
r = _row_ids({"row_ids": [3, 4]}, "rows_deleted")
check("rows_deleted with row_ids -> deleted", r == ([], [3, 4]), r)
r = _row_ids({"rows": [{"id": 5}]}, "rows_deleted")
check("rows_deleted with rows only -> deleted", r == ([], [5]), r)
r = _row_ids({"row": {"id": 9}}, "row_updated")
check("legacy row_updated -> changed", r == ([9], []), r)
r = _row_ids({"row_id": 9}, "row_deleted")
check("legacy row_deleted -> deleted", r == ([], [9]), r)
r = _row_ids({"rows": [{"name": "no id"}]}, "rows_updated")
check("a frame without ids -> (None, None) = full reload", r == (None, None), r)
r = _row_ids({}, "row_updated")
check("an empty legacy frame -> (None, None)", r == (None, None), r)


# -- broadcast shape ------------------------------------------------------
class _Q:
    def __init__(self):
        self.got = []

    def put_nowait(self, e):
        self.got.append(e)


def _wire(table):
    # Through register(), the way the route subscribes a client -- writing the two
    # dicts by hand skipped the per-queue table list T2147 delivers by.
    return sse.register("p_t1984", [table], "t_ev", q=_Q())


q = _wire("860")
asyncio.run(sse.broadcast("860", changed=[1, 2], deleted=[3]))
e = q.got[-1]
check("row event carries changed/deleted", e.get("changed") == [1, 2] and e.get("deleted") == [3], e)
check("...and still the table (every .table reader keeps working)", e.get("table") == "860", e)

asyncio.run(sse.broadcast("860"))
e = q.got[-1]
check("no ids -> table-only shape (full reload)", "changed" not in e and "deleted" not in e, e)

asyncio.run(sse.broadcast("860", changed=list(range(sse.ROW_EVENT_MAX_IDS + 1))))
e = q.got[-1]
check("too many ids -> table-only (full reload)", "changed" not in e, len(e.get("changed") or []))

asyncio.run(sse.broadcast("860", changed=None, deleted=None))
e = q.got[-1]
check("an unparsed frame (None, None) -> table-only", "changed" not in e, e)

sse.unregister("p_t1984", ["860"], q, "t_ev")

# -- T2147 (audit 2026-11-04, S-17): who an event reaches ------------------
# Fan-out used to be "every queue of every page that has SOME subscriber for the
# table", keyed by the bare page id. Each NEG below received the event before.
print("\nT2147 S-17 -- an event reaches the clients subscribed to THAT table, in THAT tenant")


def got(qs):
    return [len(x.got) for x in qs]


a_home = sse.register("home", ["860"], "tenant_a", q=_Q())     # tenant A, sees 860
b_home = sse.register("home", ["900"], "tenant_b", q=_Q())     # tenant B, the SAME page id
a_role = sse.register("home", [], "tenant_a", q=_Q())          # tenant A, a role that may NOT see 860
a_both = sse.register("home", ["860", "861"], "tenant_a", q=_Q())
asyncio.run(sse.broadcast("860", changed=[5], deleted=[]))
check("the subscriber of the table gets the event", got([a_home, a_both]) == [1, 1], got([a_home, a_both]))
check("NEG another TENANT's stream on the same page id gets nothing (was: woken, with row ids)",
      got([b_home]) == [0], got([b_home]))
check("NEG a client on the same page NOT subscribed to the table gets nothing "
      "(was: every queue of the page)", got([a_role]) == [0], got([a_role]))
asyncio.run(sse.broadcast("861"))
check("a second table reaches only its own subscriber", got([a_home, a_both, a_role, b_home]) == [1, 2, 0, 0],
      got([a_home, a_both, a_role, b_home]))
asyncio.run(sse.broadcast("900"))
check("CONTROL tenant B's own table reaches tenant B", got([b_home, a_home]) == [1, 1], got([b_home, a_home]))

# the named event of the AI fill job (T1963) travels the same road
sse._offer_table_event("860", {"type": "aifill", "table": "860", "row": 7, "fields": ["field_1"],
                               "error": "x" * 10})
check("aifill: the table's subscribers only",
      [e.get("type") for e in a_home.got[-1:]] == ["aifill"] and got([a_role, b_home]) == [0, 1],
      got([a_home, a_role, b_home]))

sse.unregister("home", ["860"], a_home, "tenant_a")
asyncio.run(sse.broadcast("860"))
check("unregister: the queue stops receiving, the others on the page keep going",
      got([a_home, a_both]) == [2, 4], got([a_home, a_both]))
for qq, tabs, ten in ((b_home, ["900"], "tenant_b"), (a_role, [], "tenant_a"), (a_both, ["860", "861"], "tenant_a")):
    sse.unregister("home", tabs, qq, ten)
check("nothing is left behind after the last unregister",
      not sse._queue_tables and not any(sse._subscribers.values())
      and not any(sse._table_pages.get(t) for t in ("860", "861", "900")),
      (dict(sse._queue_tables), {k: v for k, v in sse._subscribers.items() if v}))

# -- the subscription itself: tenant filter, then what the ROLE may see ----
print("\nT2147 S-17 -- the route subscribes a role only to tables it may see")
try:
    from fastapi import HTTPException
    from backend import router_webhook as RW
except Exception as e:                                  # noqa: BLE001
    skip_import("test_row_level_events", e)

STATE = {"reach": {860, 861}, "hidden": set(), "raises": False}


def _reach(current):
    if STATE["raises"]:
        raise OSError("full_config.json unreadable")
    return STATE["reach"]


RW.reachable_tables = _reach
RW.hidden_for = lambda current: set(STATE["hidden"])
U = {"tenant_id": "tenant_a", "user": {"roles": ["role1"]}}


def vis(ids):
    try:
        return RW._visible_table_ids(U, ids)
    except HTTPException as exc:
        return exc.status_code


check("reachable tables stay", vis(["860", "861"]) == ["860", "861"], vis(["860", "861"]))
check("NEG a table no page of the role shows is dropped (T1953)", vis(["860", "999"]) == ["860"], vis(["860", "999"]))
STATE["hidden"] = {861}
check("NEG a table hidden for the role is dropped (T2139)", vis(["860", "861"]) == ["860"], vis(["860", "861"]))
STATE.update(reach=None, hidden=set())
check("CONTROL unrestricted (owner / designer / token): everything in the tenant stays",
      vis(["860", "999"]) == ["860", "999"], vis(["860", "999"]))
STATE["hidden"] = {999}
check("...except what the table-level setting hides from a designer's roles", vis(["860", "999"]) == ["860"])
STATE.update(reach={860}, hidden=set())
check("a non-numeric id is dropped, not an error", vis(["860", "abc"]) == ["860"], vis(["860", "abc"]))
STATE["raises"] = True
check("NEG fail-closed: rules that will not read refuse the stream (503), never subscribe unfiltered",
      vis(["860"]) == 503, vis(["860"]))
STATE["raises"] = False

import ast  # noqa: E402
_src = open(os.path.join(_ROOT, "backend", "router_webhook.py"), encoding="utf-8").read()
_fn = next(n for n in ast.walk(ast.parse(_src)) if isinstance(n, ast.AsyncFunctionDef) and n.name == "sse_stream")
_calls = [ast.unparse(c.args[0] if ast.unparse(c.func) == "asyncio.to_thread" else c.func)   # what runs in the thread
          for c in ast.walk(_fn) if isinstance(c, ast.Call)]
check("the route filters by tenant, then by role, then registers WITH the tenant",
      "filter_table_ids_in_tenant" in _calls and "_visible_table_ids" in _calls
      and "_visible_table_ids" in _src[_fn.col_offset:] and "sse_manager.register(page_id, table_ids, tenant_id)" in _src,
      _calls)

print(f"\n{'FAIL' if FAILS else 'OK'}: {len(FAILS)} failure(s)")
sys.exit(1 if FAILS else 0)
