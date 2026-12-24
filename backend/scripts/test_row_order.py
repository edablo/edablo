#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_row_order.py -- T2584: a record dropped between two records that share
# one position lands there. The two routes are the real ones with Baserow scripted; with
# ROW_ORDER_DSN set (a throwaway PostgreSQL) the statements run for real, two at a time too.
import os
import sys
import threading
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402

from backend import router_baserow_write as rw, row_order as ro, row_sort  # noqa: E402

FAILS = []


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or detail is None else "  -> %r" % (detail,)))
    if not cond:
        FAILS.append(name)


print("-- the routes")
SAID, USER = [], {"tenant_id": "sandbox", "role": "role1", "session": {"login": "w@x"}}
ok = lambda *a, **k: None  # noqa: E731
for name in ("require_table_in_tenant", "_require_table_reach", "_require_widget_access", "_require_move", "_require_rows_in_scope", "_refuse_unknown_keys",
             "_apply_create_defaults", "validate_write", "log_change", "_reject_hidden_write"):
    setattr(rw, name, ok)
rw._make_room = lambda *a: SAID.append(("room",) + a)
rw._br_as_user = lambda c, url, *a: SAID.append(("baserow", url)) or {"id": 9, "order": "2.5"}
rw._schema_maps, rw._field_title_to_col, rw._strip_blocked_row = lambda t: ({}, {}), lambda t: {}, lambda c, t, r, *a: r
rw.move_table_row("10", 4, {"beforeId": 2}, None, None, None, USER)
check("a drag: room first, then the move", SAID == [("room", 10, 2, 4), ("baserow", "/api/database/rows/table/10/4/move/?before_id=2")], SAID)
del SAID[:]
create = next(f for f in vars(rw).values() if callable(f) and "write_gate" in getattr(getattr(f, "__code__", None), "co_varnames", ()) and "before_id" in f.__code__.co_varnames)
create(tid=10, body={"Name": "N", "__before_id": 2}, current=USER, pageId=None, widgetId=None)
check("a new record at a place: the same", [x[0] for x in SAID] == ["room", "baserow"] and SAID[0][1:3] == (10, 2) and "&before=2" in SAID[1][1], SAID)


def refuse(*a):
    raise HTTPException(403, "no")


del SAID[:]
rw._require_move = refuse
try:
    rw.move_table_row("10", 4, {"beforeId": 2}, None, None, None, USER)
except HTTPException:
    pass
check("no right to move: the positions are not touched either", SAID == [], SAID)
check("the list is read in Baserow's own order", row_sort.DEFAULT.endswith('t."order" ASC, t.id ASC'))
check("to the end: nothing to do, nothing asked", [ro.make_room(10, x) for x in (None, "", 0, "0")] == [0] * 4)


def away():
    raise ro.PgError("away")


real_pg, ro._pg = ro._pg, away
try:
    ro.make_room(10, 2)
    check("the database refuses: 503, nothing moved", False)
except HTTPException as e:
    check("the database refuses: 503, nothing moved", e.status_code == 503)

DSN = os.environ.get("ROW_ORDER_DSN")
if DSN:
    print("-- real statements")
    import psycopg2
    ro._pg = lambda: psycopg2.connect(DSN)
    T = '"database_table_77"'

    def q(sql, args=()):
        c = psycopg2.connect(DSN)
        try:
            with c, c.cursor() as cur:
                cur.execute(sql, args)
                return cur.fetchall() if cur.description else cur.rowcount
        finally:
            c.close()

    def table(orders, trashed=()):
        q("DROP TABLE IF EXISTS %s" % T)
        q("CREATE TABLE %s (id serial PRIMARY KEY, \"order\" numeric(40,20) NOT NULL, trashed boolean NOT NULL DEFAULT false, updated_on timestamptz DEFAULT 'epoch')" % T)
        q('INSERT INTO %s ("order", trashed) SELECT o, k = ANY(%%s) FROM unnest(%%s::numeric[]) WITH ORDINALITY x(o, k) ORDER BY k' % T, (list(trashed), list(orders)))
        q('CREATE INDEX ON %s ("order", id)' % T)

    def ids(live=True):
        return [r[0] for r in q('SELECT id FROM %s %s ORDER BY "order", id' % (T, "WHERE NOT trashed" if live else ""))]

    def baserow(rid, before):
        """get_unique_orders_before_item: between the value of `before` and the largest one below it."""
        v = q('SELECT "order" FROM %s WHERE id=%%s' % T, (before,))[0][0]
        low = q('SELECT COALESCE(MAX("order"), 0) FROM %s WHERE "order" < %%s AND NOT trashed' % T, (v,))[0][0]
        q('UPDATE %s SET "order"=%%s WHERE id=%%s' % T, ((low + v) / 2, rid))

    bad, control = [], 0
    for orders in ([1, 2, 2, 2, 3, 4], [5, 5, 5, 5, 5, 5], [1, 1, 2, 2, 3, 3], [1, 2, 3, 4, 4, 4], ["1.5", "1.5", "1.50001", 2, 2, 7]):
        for rid in range(1, 7):
            for before in range(1, 7):
                if rid == before:
                    continue
                for fix in (False, True):
                    table(orders)
                    rest = [i for i in ids() if i != rid]
                    want = rest[:rest.index(before)] + [rid] + rest[rest.index(before):]
                    was = ids()
                    if fix:
                        ro.make_room(77, before, rid)
                        if ids() != was:
                            bad.append(("order changed", orders, rid, before, ids()))
                    baserow(rid, before)
                    if fix and ids() != want:
                        bad.append((orders, rid, before, ids(), want))
                    control += not fix and ids() != want
    check("150 drags land exactly where they were dropped", not bad, bad[:3])
    check("CONTROL without it many do not", control > 30, control)
    table([1, 2, 2, 2, 3], trashed=[3])
    n = ro.make_room(77, 4)
    check("only the records that share the position, the one in the trash keeps its place", ids(False) == [1, 2, 3, 4, 5] and n == 2 and
          q('SELECT count(*) FROM %s WHERE id IN (1,2,5) AND "order" IN (1,2,3)' % T)[0][0] == 3, (n, ids(False)))
    check("`last modified` does not move", q("SELECT count(*) FROM %s WHERE updated_on <> 'epoch'" % T)[0][0] == 0)
    check("room is there: nothing is written again", ro.make_room(77, 4) == 0)
    table(["1", "1.0000001", "1.0000001", "1.0000002"])
    ro.make_room(77, 3)
    check("no room beside them: whole numbers, the same order", ids() == [1, 2, 3, 4] and q('SELECT array_agg("order" ORDER BY id) FROM %s' % T)[0][0] == [1, 2, 3, 4])
    table([1] + [2] * 6 + [3])
    got = []
    ts = [threading.Thread(target=lambda b=b: got.append(ro.make_room(77, b))) for b in (3, 4, 5, 6, 7, 3, 5, 7)]
    [t.start() for t in ts], [t.join() for t in ts]
    check("eight people at once: made once, the order stays", sorted(got) == [0] * 7 + [5] and ids() == list(range(1, 9)), (got, ids()))
    c = psycopg2.connect(DSN)
    table([1, 2, 2, 3])
    c.cursor().execute('UPDATE %s SET trashed=false WHERE id=2' % T)
    t0 = time.time()
    try:
        ro.make_room(77, 3)
        check("somebody holds the record for long: said, not waited for ever", False)
    except HTTPException as e:
        check("somebody holds the record for long: said, not waited for ever", e.status_code == 503 and time.time() - t0 < 5)
    c.rollback(), c.close()
    for name, orders, before in (("100 000 records, 3 share a position", list(range(1, 100001)) + [100001] * 3, 100002),
                                 ("100 000 records that ALL share one", [1] * 100000, 50000)):
        table(orders)
        t0 = time.time()
        n = ro.make_room(77, before)
        t1 = time.time()
        ro.make_room(77, before)
        print("   %s: %d written in %.0f ms; the next drag %.0f ms" % (name, n, (t1 - t0) * 1000, (time.time() - t1) * 1000))
    q("DROP TABLE %s" % T)

print("\n%s" % ("ALL PASS" if not FAILS else "FAILED: " + "; ".join(FAILS)))
sys.exit(1 if FAILS else 0)
