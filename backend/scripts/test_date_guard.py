#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_date_guard.py -- T2147 (audit 2026-11-04, S-21): a value
that is not a calendar day never reaches a `::date` cast, and a failed query does
not hand its SQL back to the caller.

The hole this closes.
  * filters_lookup._lk_date (T1999) sent 'startISO|endISO' to `(elem)::date <op> %s`
    with no check at all. Parametrised, so not an injection -- but a saved filter
    holding 'garbage' or '2024-99-99' is a cast error on the WHOLE read: 500/502
    for every role carrying that filter.
  * The four sibling guards (`_ISO_DAY.match`) checked the SHAPE only, so
    '2024-99-99' passed them too.
  * router_search answered 502 with str(exc): for psycopg2 that is the server's
    message and a fragment of the statement.

What this pins: one guard (date_tokens.is_day: shape AND calendar), used by every
date arm; a bad value DROPS the condition (the rule every sibling operator
follows -- never a 500); the search and audit routes say only that they failed.
Each NEG case carried the bad value into the parameters before the fix.

    python3 backend/scripts/test_date_guard.py
"""
import json
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402

try:
    from fastapi import HTTPException
    from backend import date_tokens as DT
    from backend import router_audit as RA
    from backend import router_search as RS
    from backend.filters_sql import _build_where_from_br_filters
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_date_guard", e)

FAILS = []


def check(name, got, want):
    ok = got == want
    print(("  ok   " if ok else "  FAIL ") + name + ("" if ok else " -- got %r, want %r" % (got, want)))
    if not ok:
        FAILS.append(name)


class NoDb:
    def execute(self, *a, **k):
        raise AssertionError("cursor touched")


FIELDS = [(103, "Look", "lookupfield"), (105, "When", "datefield")]


def build(field, op, value):
    payload = json.dumps({"filter_type": "AND", "groups": [],
                          "filters": [{"field": field, "type": op, "value": value}]})
    return _build_where_from_br_filters(NoDb(), 900, payload, FIELDS)


print("[1] date_tokens.is_day -- shape AND calendar")
for v, want in (("2026-01-31", True), ("2024-02-29", True), ("2023-02-29", False),
                ("2024-99-99", False), ("2024-13-01", False), ("2024-00-10", False),
                ("2024-1-1", False), ("2024-01-01T00:00", False), ("this_month", False),
                ("", False), (None, False), (20240101, False), ("2024-01-01' OR '1'='1", False)):
    check("is_day(%r)" % (v,), DT.is_day(v), want)

print("[2] lookup has_date_* (filters_lookup._lk_date)")
BAD = ("2024-99-99|2024-99-99", "garbage|garbage", "2024-01-01|2024-13-40", "2024-99-99",
       "x", "2024-01-01|", "|2024-01-01")
for op in ("has_date_equal", "has_date_within", "has_date_before", "has_date_on_or_before",
           "has_date_after", "has_date_on_or_after", "has_not_date_equal", "has_not_date_within"):
    sql, params = build("field_103", op, "2026-01-01|2026-03-31")
    check("CONTROL %s with real days compiles" % op, ("::date" in sql, all(DT.is_day(p) for p in params)),
          (True, True))
    for bad in BAD[:3]:
        check("NEG %s %r -> dropped, nothing reaches ::date" % (op, bad), build("field_103", op, bad), ("", []))
check("'a|' means the single day a (kept)", build("field_103", "has_date_equal", "2026-01-01|")[1], ["2026-01-01"])
check("NEG an empty start is dropped", build("field_103", "has_date_equal", "|2026-01-01"), ("", []))
check("NEG a bare impossible day is dropped", build("field_103", "has_date_after", "2024-99-99"), ("", []))

print("[3] the sibling guards: shape was not enough")
for op in ("eq", "neq", "lt", "lte", "gt", "gte"):
    check("CONTROL date field %s 2026-05-01 compiles" % op, build("field_105", op, "2026-05-01")[1], ["2026-05-01"])
    check("NEG date field %s 2024-99-99 -> dropped (was: passed the regexp)" % op,
          build("field_105", op, "2024-99-99"), ("", []))

print("[4] a failed query does not hand its SQL back")
LEAK = 'syntax error at or near "FROM" LINE 1: SELECT secret_col FROM database_table_861'
RS.tenant_app_ids = lambda tenant: [1]


def boom(*a, **k):
    raise RuntimeError(LEAK)


def detail_of(fn):
    try:
        fn()
        return "no error"
    except HTTPException as e:
        return (e.status_code, str(e.detail))


RS._load_schema = boom
got = detail_of(lambda: RS.global_search(q="abc", _user={"tenant_id": "t", "user": {"roles": ["role1"]}}))
check("search: schema failure -> 502 with a fixed message", got, (502, "Schema load failed"))
RS._load_schema = lambda app_ids: []
RS._resolve_display_cols = lambda app_ids, tenant: {}
RS.reachable_tables = lambda user: None
RS.pg_connect = boom
got = detail_of(lambda: RS.global_search(q="abc", _user={"tenant_id": "t", "user": {"roles": ["role1"]}}))
check("search: query failure -> 502 with a fixed message", got, (502, "Search failed"))
check("NEG neither carries the database's text", "secret_col" in json.dumps(got), False)

RA.require_table_in_tenant = lambda tid, tenant: None
RA.require_table_reachable = lambda user, tid: None
RA._require_rows_in_scope = lambda user, tid, ids: None
RA._row_scope_ids = lambda tid, user: None
RA.purge_old = lambda: None
RA.blocked_cols_for_request = lambda user, tid: set()
RA._preview_roles = lambda user: None
RA.pg_connect = boom
U = {"tenant_id": "t", "user": {"roles": ["role1"]}}
got = detail_of(lambda: RA.get_record_history(table_id=1, row_id=1, limit=10, offset=0, _user=U))
check("audit record: query failure -> 502 with a fixed message", got, (502, "Audit query failed"))
got = detail_of(lambda: RA.get_tables_activity(ids="1", since=None, limit=10, offset=0, _user=U))
check("audit stream: the same", got, (502, "Audit query failed"))

print("[5] limit / offset that PostgreSQL cannot take")
# Found while verifying this ticket on beta: GET /data?offset=9223372036854775808 was
# "NumericValueOutOfRange: bigint out of range" -- an unhandled 500 (GlitchTip
# EDABLO-BACKEND issue 306). Same class as the date cast: a value from the query
# string reaching SQL unchecked.
from backend import router_baserow as RB  # noqa: E402

RB.require_table_in_tenant = lambda tid, tenant: None
RB.require_table_reachable = lambda current, tid: None


def _no_db():
    raise AssertionError("the database was opened")


RB._pg = _no_db
for label, kw in (("offset beyond bigint", {"offset": 2 ** 63}), ("negative offset", {"offset": -1}),
                  ("limit beyond int", {"limit": 2 ** 40})):
    check("NEG %s -> 422 before the database is opened" % label,
          detail_of(lambda: RB.get_table_data(table_id="1", current=U, **kw))[0], 422)

print("%s -- %d failed" % ("FAIL" if FAILS else "PASS", len(FAILS)))
sys.exit(1 if FAILS else 0)
