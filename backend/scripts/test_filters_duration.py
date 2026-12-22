#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_filters_duration.py -- T1565: numeric filters on a
Duration field must COMPILE, not crash the query.

A Duration field is a PG `interval` column, and until this ticket the compiler
had no notion of `interval` at all -- no matcher claimed the kind, so a
`higher_than` leaf fell through to the text fallback, which emits
`col::numeric`. Postgres refuses that cast and the whole request answered 502
with the SQL and the table name inside the message:

  502 {"detail":"cannot cast type interval to numeric\\nLINE 1: ...table_1216\\" t
       WHERE NOT trash..."}

It is reachable from the UI, not only from a hand-built request: FilterControl's
getFieldKind() maps Duration onto the 'number' operator set, so the picker offers
"higher than" and a designer can click it.

Pure python: _Cond is a plain object and compile_condition returns a string, so
none of this needs a database.
    python3 backend/scripts/test_filters_duration.py
"""
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402

try:
    from backend import filters_sql as FS
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_filters_duration", e)

passed = failed = 0


def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond)
    failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))


def cond(oper, val="0", fmodel="durationfield", uidt="Duration", col='"field_15325"'):
    return FS._Cond(helpers={}, cur=None, tid=1216, tenant_id="sandbox", raw={},
                    oper=oper, val=val, uidt=uidt, fid=15325, fmodel=fmodel,
                    col=col, style=None)


def compiled(oper, val="0", **kw):
    out = FS.compile_condition(cond(oper, val, **kw))
    return out if out is None else (out[0], out[1])


# ── the crash itself ────────────────────────────────────────────────────────
sql, params = compiled("gt", "0")
ok("`higher than` on a Duration compiles at all", sql is not None)
ok("...through EXTRACT(EPOCH FROM ...), so the operand is seconds",
   "EXTRACT(EPOCH FROM" in sql, sql)
ok("...and NEVER through ::numeric, which is the cast Postgres refuses",
   "::numeric" not in sql, sql)
ok("...comparing with the value that was asked for", params == [0.0], params)

for oper, sym in (("gt", ">"), ("gte", ">="), ("lt", "<"), ("lte", "<="), ("eq", "=")):
    s, p = compiled(oper, "60")
    ok("%-4s compiles to `%s` over the epoch" % (oper, sym),
       s and "EXTRACT(EPOCH FROM" in s and (" %s %%s" % sym) in s and p == [60.0], s)

# neq has to bracket itself: the caller joins parts with AND, so a bare
# `x IS NULL OR y != z` would re-bind a whole filter tree around itself.
s, _p = compiled("neq", "60")
ok("neq brackets itself (a bare OR would re-bind the tree)",
   s.startswith("(") and s.endswith(")") and " IS NULL OR " in s, s)

ok("a non-numeric operand is dropped, not compiled into nonsense",
   compiled("gt", "not-a-number") is None)


# ── nothing that worked before may stop working ─────────────────────────────
s, _ = compiled("not_empty")
ok("not_empty still compiles (it was the operator that already worked)",
   s == '("field_15325" IS NOT NULL)', s)
s, _ = compiled("empty")
ok("empty still compiles", s == '("field_15325" IS NULL)', s)
s, p = compiled("like", "01:00")
ok("`contains` still goes through text, as it did before the claim",
   s and "::text ILIKE" in s, s)

# ── an operator this registry does NOT implement is dropped, not crashed ────
# The matcher claims the kind (ops=None in _MATCHERS), which is the whole point:
# without it these fall into the text branch and compile `interval::numeric`
# again -- the same 502, reached by a different operator.
for oper in ("is_even_and_whole", "length_lt", "day_of_month"):
    ok("%s on a Duration is DROPPED, not compiled" % oper, compiled(oper, "2") is None)


# ── the fix is about the TYPE, not about one field ──────────────────────────
s, _ = compiled("gt", "5", fmodel="durationfield", uidt=None, col='"field_99"')
ok("any durationfield qualifies, whatever its id or uidt", s and "EXTRACT(EPOCH FROM" in s, s)
s, _ = compiled("gt", "5", fmodel=None, uidt="Duration", col='"field_77"')
ok("...and so does a field the schema labels Duration", s and "EXTRACT(EPOCH FROM" in s, s)

# CONTROL: a real number field must NOT be rerouted through EXTRACT -- the
# duration matcher has to claim durations and nothing else.
s, _ = compiled("gt", "5", fmodel="numberfield", uidt="Number", col='"field_10"')
ok("CONTROL: a plain number field still compiles with ::numeric",
   s and "::numeric" in s and "EXTRACT" not in s, s)
s, _ = compiled("gt", "5", fmodel="ratingfield", uidt="Rating", col='"field_11"')
ok("CONTROL: a rating field is untouched too", s and "::numeric" in s, s)


# ── the other half of T1565: the refusal must not carry the query ───────────
# The 502 that started this ticket answered with the driver's message, and
# psycopg2 quotes the statement: `cannot cast type interval to numeric / LINE 1:
# ...FROM "database_table_1216" t WHERE NOT trash...`. Same division of labour as
# permissions_common.refuse_unreadable: the server keeps everything, the client
# is told the one thing it can act on.
from fastapi import HTTPException                       # noqa: E402
from backend import pg as PG                            # noqa: E402
from backend.observability import swallow as _sw_mod    # noqa: E402

PG_ERROR_TEXT = ('cannot cast type interval to numeric\n'
                 'LINE 1: ...FROM "database_table_1216" t WHERE NOT trash AND '
                 '"field_15325"::numeric > 0')

recorded = []
_real_swallow = _sw_mod.swallow
_sw_mod.swallow = lambda where, **ctx: recorded.append((where, ctx))
try:
    try:
        PG.refuse_db("test.where", RuntimeError(PG_ERROR_TEXT), table_id=1216)
        raised = None
    except HTTPException as e:
        raised = e
finally:
    _sw_mod.swallow = _real_swallow

ok("a database failure is refused as 502", getattr(raised, "status_code", None) == 502)
detail = getattr(raised, "detail", "")
ok("...and the answer carries NO fragment of the query",
   "LINE 1" not in detail and "::numeric" not in detail and "SELECT" not in detail.upper(), detail)
ok("...NO table name", "database_table_1216" not in detail and "1216" not in detail, detail)
ok("...and NO driver text", "cannot cast type interval" not in detail, detail)
ok("the answer names the cause and what to look at",
   "database" in detail.lower() and "filter" in detail.lower(), detail)
ok("the SERVER still gets all of it (swallow keeps the driver text and the table)",
   recorded and "cannot cast type interval" in recorded[0][1].get("error", "")
   and recorded[0][1].get("table_id") == 1216, recorded)

# A refusal from a deeper gate is an answer about THIS caller and must survive:
# relabelling a 403 or a 429 as "database refused" would lie about what happened.
gate = HTTPException(status_code=403, detail="Access rules are temporarily unreadable")
try:
    PG.refuse_db("test.where", gate)
    passthrough = None
except HTTPException as e:
    passthrough = e
ok("an HTTPException on its way out is re-raised untouched",
   passthrough is gate and passthrough.status_code == 403, passthrough)

src = open(os.path.join(_ROOT, "backend", "router_stat.py")).read()
ok("the three database paths in router_stat no longer hand str(e) to the client",
   src.count("refuse_db(") == 3 and "raise HTTPException(502, str(e))" in src, src.count("refuse_db("))
ok("...and the multi-source wrapper stopped embedding the driver text too",
   "failed: {e}'" not in src, "failed: {e}")

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
