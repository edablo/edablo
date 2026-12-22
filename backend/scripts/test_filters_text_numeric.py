#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_filters_text_numeric.py -- T1566: a numeric comparison
against a TEXT column must not blow the query up on the data.

The text fallback compiled `col::numeric <op> %s`. That cast is fine on a column
of digits and fatal on the first word in it -- measured on beta while verifying
T1565: `invalid input syntax for type numeric: "Survey B"`, HTTP 502 for the
whole request. The failure depends on what somebody typed into a cell, so the
same saved filter works for one table and dies on the next.

It is reachable without a hand-made request even though the picker never offers
it: FilterControl's `text` operator set has no `higher_than` (utils.js:11-22),
but a filter saved while the field was a Number SURVIVES the field being
converted to Text, and the config keeps the operator the UI would no longer
propose.

Two things are pinned here, and the second is why this is not a one-line drop:
  * a row whose text is not a number no longer breaks the query -- it simply
    fails the comparison;
  * a row whose text IS a number still answers, because that case works today
    and dropping the condition would take an answer away from people it serves.

The pure-python half checks the SQL that is built. The second half runs it
against PostgreSQL, because "does this cast still raise?" is a question only the
database can answer; it self-skips where there is no server.
    python3 backend/scripts/test_filters_text_numeric.py
"""
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_env, skip_import  # noqa: E402

try:
    from backend import filters_sql as FS
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_filters_text_numeric", e)

passed = failed = 0


def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond)
    failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))


def compiled(oper, val="5", fmodel="textfield", uidt="SingleLineText", col='"field_1"'):
    c = FS._Cond(helpers={}, cur=None, tid=1, tenant_id="t", raw={}, oper=oper, val=val,
                 uidt=uidt, fid=1, fmodel=fmodel, col=col, style=None)
    return FS.compile_condition(c)


# ── the SQL that gets built ─────────────────────────────────────────────────
sql, params = compiled("gt")
ok("a numeric operator on a text column still compiles", sql is not None)
ok("...through a CASE guard, not a bare cast", "CASE WHEN" in sql, sql)
ok("...testing the text BEFORE casting it", "::text ~" in sql and sql.index("::text ~") < sql.index("::numeric"), sql)
ok("...and the operand is a number, not the raw string", params == [5.0], params)

# CASE and not `col ~ '...' AND col::numeric`: Postgres does not promise the
# order of AND operands, so the cast could still be evaluated first and raise.
ok("the guard is a CASE, so the cast cannot be reordered ahead of it",
   " AND " not in sql.split("THEN")[0], sql)

for oper, sym in (("gt", ">"), ("gte", ">="), ("lt", "<"), ("lte", "<=")):
    s, p = compiled(oper, "12.5")
    ok("%-4s compiles guarded, as `%s`" % (oper, sym),
       s and "CASE WHEN" in s and (" %s %%s" % sym) in s and p == [12.5], s)

ok("a non-numeric operand is dropped rather than compiled",
   compiled("gt", "not-a-number") is None)

s, _ = compiled("is_even_and_whole", "")
ok("is_even_and_whole is guarded too (the same mine, one function over)",
   s and "CASE WHEN" in s and "::text ~" in s, s)

# CONTROL: a real number column must keep the direct cast -- the guard is for
# columns that might not hold a number, and paying for a regex on every row of a
# numeric column would be a cost with nothing behind it.
s, _ = compiled("gt", "5", fmodel="numberfield", uidt="Number", col='"field_2"')
ok("CONTROL: a real number field still compiles to a plain ::numeric",
   s and "::numeric" in s and "CASE WHEN" not in s, s)


# ── does it actually stop raising? only the database can say ────────────────
try:
    import psycopg2
    from backend.pg import pg_conf
    _c = psycopg2.connect(**pg_conf(connect_timeout=3))
except Exception as e:   # noqa: BLE001
    skip_env("test_filters_text_numeric",
             "needs PostgreSQL for the half that proves the cast no longer raises; "
             "runs under edablo-build-ok on the VPS. [%s]" % type(e).__name__)

ROWS = [("42", True), ("7.5", True), ("-3", True), ("  8  ", True),
        ("Survey B", False), ("", False), ("12abc", False), (None, False)]
expr = FS._numeric_of("v")
with _c, _c.cursor() as cur:
    # The exact shape the compiler emits, over a column that holds words.
    cur.execute("SELECT v, (%s) FROM (VALUES %s) AS t(v)"
                % (expr, ",".join(["(%s)"] * len(ROWS))), [r[0] for r in ROWS])
    got = dict(cur.fetchall())
ok("the query RUNS over a column holding words (this is the 502 that was)", True)
for raw, numeric in ROWS:
    val = got.get(raw)
    ok("  %-10r -> %s" % (raw, "a number" if numeric else "NULL"),
       (val is not None) if numeric else (val is None), val)

with _c, _c.cursor() as cur:
    cur.execute("SELECT count(*) FROM (VALUES %s) AS t(v) WHERE (%s) > 5"
                % (",".join(["(%s)"] * len(ROWS)), expr), [r[0] for r in ROWS])
    n = cur.fetchone()[0]
ok("`higher than 5` over that column answers, and answers 3 (42, 7.5 and '  8  ')",
   n == 3, n)

with _c, _c.cursor() as cur:
    cur.execute("SELECT count(*) FROM (VALUES %s) AS t(v) WHERE (%s) < 5"
                % (",".join(["(%s)"] * len(ROWS)), expr), [r[0] for r in ROWS])
    n = cur.fetchone()[0]
ok("...and `lower than 5` answers 1 (-3), not counting the words", n == 1, n)

# CONTROL, the run with the guard taken away: the same data, the old shape.
with _c, _c.cursor() as cur:
    try:
        cur.execute("SELECT count(*) FROM (VALUES %s) AS t(v) WHERE v::numeric > 5"
                    % ",".join(["(%s)"] * len(ROWS)), [r[0] for r in ROWS])
        cur.fetchone()
        raised = None
    except Exception as e:   # noqa: BLE001
        raised = type(e).__name__ + ": " + str(e).splitlines()[0]
ok("CONTROL: the OLD shape still raises on the same rows -- the guard is what fixed it",
   raised is not None and "numeric" in (raised or ""), raised)
_c.close()

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
