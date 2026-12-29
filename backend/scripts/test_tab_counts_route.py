#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2252: POST /api/baserow/tables/{tid}/tab-counts -- the row counts on a data
widget's filter tabs.

What is pinned, with no database and no network (the connection is a fake that
records every statement):
  * the refusals are gates and are ORDERED: another tenant 404, a widget the
    role may not open 403, a malformed body 422 -- all before any connection;
  * every tab goes through the SAME two calls the grid read makes, in order:
    reject_blocked_filter_fields (designer config exempt) then scoped_where
    (the client filter AND the row boundary) -- a count cannot see a row the
    grid would not;
  * COUNT only: no statement selects a column;
  * scopeRowIds restricts (and an empty list restricts to nothing);
  * the per-reader cache answers a repeat without a connection, and does NOT
    carry one reader's number to another (the row boundary is per account).

  python3 backend/scripts/test_tab_counts_route.py
"""
import os, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

PASS, FAIL = 0, []


def check(label, cond, detail=None):
    global PASS
    if cond:
        PASS += 1
        print("PASS  " + label)
    else:
        FAIL.append(label + ("" if detail is None else f"  [{detail}]"))
        print("FAIL  " + label + ("" if detail is None else f"  [{detail}]"))


from fastapi import HTTPException
from backend import router_aggregate as RA

LOG = []          # (kind, payload) in call order
CONNS = [0]


class FakeCur:
    def __init__(self):
        self._n = 0

    def execute(self, sql, params=None):
        if sql.startswith("SET LOCAL statement_timeout"):
            return                      # T2696: the time limit reads nothing
        LOG.append(("sql", sql, list(params or [])))
        self._n = 7 + len(LOG)

    def fetchone(self):
        return (self._n,)


class FakeConn:
    def cursor(self):
        return FakeCur()

    def close(self):
        LOG.append(("close",))


def fake_pg():
    CONNS[0] += 1
    return FakeConn()


STATE = {"widget_ok": True, "tenant": None, "blocked_raises": None}


def _tenant(tid, tenant_id):
    if STATE["tenant"] is not None:
        raise STATE["tenant"]


def _reject(where, field_rows, blocked, what, exempt=None):
    LOG.append(("reject", where, exempt))
    if STATE["blocked_raises"] and STATE["blocked_raises"] in (where or ""):
        raise HTTPException(status_code=403, detail="blocked field in filter")


def _scoped(cur, tid, where, field_rows, current, dropped=None):
    LOG.append(("scoped", where, (current.get("session") or {}).get("login")))
    return (" AND (w=%s)", [where])


RA._pg = fake_pg
RA.require_table_in_tenant = _tenant
RA._perm_is_widget_accessible = lambda *a, **k: STATE["widget_ok"]
RA.require_table_reachable = lambda *a, **k: None
RA.field_catalog = lambda cur, tid: [(1, "A", "textfield")]
RA._perm_field_blocked = lambda current, tid: set()
RA._perm_hidden_cols = lambda current, page_id, widget_id: set()   # T2460
RA.widget_config_filter_keys = lambda current, p, w, tid: {"EXEMPT"}
RA.reject_blocked_filter_fields = _reject
RA.scoped_where = _scoped


def user(login):
    return {"tenant_id": "t", "user": {"role": "role1"}, "session": {"login": login}}


def call(body, who="a@x"):
    import json
    try:
        r = RA.tab_counts("860", body, user(who))
        return ("OK", json.loads(r.body))
    except HTTPException as e:
        return (e.status_code, e.detail)


def reset():
    LOG.clear()
    CONNS[0] = 0
    RA._tab_count_cache.clear()
    STATE.update(widget_ok=True, tenant=None, blocked_raises=None)


BODY = {"pageId": "p1", "widgetId": "w1", "filters": {"tab_a": "WA", "all": ""}}

# -- gates, ordered, before any connection --
reset(); STATE["tenant"] = HTTPException(status_code=404, detail="no such table"); STATE["widget_ok"] = False
code, _ = call(BODY)
check("another tenant answers 404 first (even with the widget denied)", code == 404, code)
check("...without opening a connection", CONNS[0] == 0, CONNS[0])
reset(); STATE["widget_ok"] = False
code, _ = call({"pageId": "p1", "widgetId": "w1", "filters": "not-an-object"})
check("a denied widget answers 403 even for a malformed body", code == 403, code)
check("...without opening a connection", CONNS[0] == 0)
reset()
code, _ = call({"pageId": "p1", "widgetId": "w1", "filters": "nope"})
check("filters must be an object -> 422", code == 422, code)
code, _ = call({"pageId": "p1", "widgetId": "w1", "filters": {str(i): "" for i in range(RA._TAB_COUNT_MAX_TABS + 1)}})
check("too many tabs -> 422", code == 422, code)
check("...both before any connection", CONNS[0] == 0)

# -- every tab through the grid's gates, COUNT only --
reset()
code, out = call(BODY)
check("a normal batch answers 200 with one number per tab", code == "OK" and set(out["counts"]) == {"tab_a", "all"}, out)
check("ONE connection for the whole batch", CONNS[0] == 1, CONNS[0])
kinds = [e[0] for e in LOG if e[0] in ("reject", "scoped", "sql")]
check("per tab: blocked-field gate, then scoped_where, then the COUNT", kinds == ["reject", "scoped", "sql"] * 2, kinds)
check("the designer's own filter keys are exempt (T1858), as on the grid", all(e[2] == {"EXEMPT"} for e in LOG if e[0] == "reject"))
sqls = [e[1] for e in LOG if e[0] == "sql"]
check("COUNT only -- no statement selects a column", all(s.startswith("SELECT COUNT(*) FROM") for s in sqls), sqls)
check("trashed rows never count", all("NOT t.trashed" in s for s in sqls))
check("the boundary fragment rides in the WHERE", all("(w=%s)" in s for s in sqls))

# -- a blocked field refuses the batch, like the grid would --
reset(); STATE["blocked_raises"] = "WA"
code, _ = call(BODY)
check("a tab filtering on a field this role may not read -> 403", code == 403, code)

# -- scope --
reset()
call({**BODY, "scopeRowIds": [5, "6", "x"]})
s = [e for e in LOG if e[0] == "sql"]
check("scopeRowIds restricts every count", all("t.id = ANY(%s::bigint[])" in e[1] and e[2][-1] == [5, 6] for e in s), s)
reset()
call({**BODY, "scopeRowIds": []})
s = [e for e in LOG if e[0] == "sql"]
check("an EMPTY scope restricts to nothing (never back to the whole table)", all(e[2][-1] == [] for e in s), s)

# -- cache --
reset()
call(BODY, "a@x")
n1 = CONNS[0]
code, out2 = call(BODY, "a@x")
check("a repeat for the same reader is answered from the cache, no connection", CONNS[0] == n1, (n1, CONNS[0]))
check("...with the same numbers", code == "OK")
call(BODY, "b@x")
check("another reader is NOT served the first reader's numbers", CONNS[0] == n1 + 1, CONNS[0])
call({**BODY, "filters": {"tab_a": "WA", "tab_new": "WN"}}, "a@x")
newly = [e[1] for e in LOG if e[0] == "scoped"][-1:]
check("a partly cached batch counts only what is missing", newly == ["WN"], newly)
check("the TTL is in the maintainer's 30-60 s window", 30 <= RA._TAB_COUNT_TTL <= 60, RA._TAB_COUNT_TTL)

# -- T2270: a write (SSE broadcast) ends THIS table's cached counts at once --
import asyncio
from backend import sse as SSE
reset()
call(BODY, "a@x")
n1 = CONNS[0]
asyncio.run(SSE.broadcast("999"))   # another table
call(BODY, "a@x")
check("T2270: a broadcast on ANOTHER table leaves this table's cache alone", CONNS[0] == n1, (n1, CONNS[0]))
g0 = SSE.table_generation("860")
asyncio.run(SSE.broadcast("860", changed=[1]))
check("T2270: broadcast bumps the table's write generation", SSE.table_generation("860") == g0 + 1, SSE.table_generation("860"))
call(BODY, "a@x")
check("T2270: after a broadcast on this table the same request recounts", CONNS[0] == n1 + 1, (n1, CONNS[0]))
call(BODY, "a@x")
check("T2270: ...and the recount is cached again until the next write", CONNS[0] == n1 + 1, (n1, CONNS[0]))
check("T2270: generation is keyed by string (SSE ids arrive as int or str)", SSE.table_generation(860) == SSE.table_generation("860"))

print(f"\n{PASS} passed, {len(FAIL)} failed")
for f in FAIL:
    print("FAIL: " + f)
sys.exit(1 if FAIL else 0)
