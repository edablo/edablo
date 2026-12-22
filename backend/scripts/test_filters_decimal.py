#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_filters_decimal.py -- T2298 (GlitchTip #341): the six
comparison operators on a Decimal (Baserow numberfield) compile, and a leaf that
does NOT compile says WHY.

The event that opened the ticket read
  filters_sql.condition_dropped why='unknown operator' operator='eq' uidt='Decimal'
and sent the reader hunting for a missing `eq` handler. There was none missing:
`_num_cmp` compiles `eq` on a numberfield. The leaf dropped because its OPERAND
was not a number (`_num_cmp` -> None), and the caller labelled every None
"unknown operator". Reproduced on sandbox beta 2026-11-30 (table 1099, Decimal
`Amount`, 21 rows): `eq 100` -> 0 rows, `eq 1,000` / `eq abc` / `gt abc` -> 21.

What this pins:
  * eq/neq/lt/lte/gt/gte on a Decimal compile to a NUMERIC comparison with a
    float operand (so 0 == 0.00), and neq brackets itself;
  * the FilterControl spellings (equal / higher_than ...) reach the same SQL;
  * a genuinely unknown operator is still called "unknown operator";
  * the maintainer's decision 2026-11-30 (second half of T2298), pinned in BOTH paths --
    filters_sql (the list) and router_stat._eval_cond (tiles / tab counts):
      - comma and dot are the decimal separator: "1,5" == "1.5" == 1.5;
      - an operand with a space ("1 000") is TEXT -- no thousands separators;
      - a TEXT operand follows Baserow: eq/lt/lte/gt/gte match NO row, neq
        EVERY row; nothing is dropped, so nothing widens;
      - a BLANK operand is still dropped (Baserow ignores an empty value) and
        the reason names the operand.

Pure python, no database:
    python3 backend/scripts/test_filters_decimal.py
"""
import logging
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402

try:
    from backend import filters_sql as FS
    from backend import router_stat as RS
    from backend.filter_ops import split_named_operand
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_filters_decimal", e)

passed = failed = 0


def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond)
    failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))


COL = '"field_13798"'


def cond(oper, val="100"):
    return FS._Cond(helpers={}, cur=None, tid=1099, tenant_id="sandbox", raw={},
                    oper=oper, val=val, uidt="Decimal", fid=13798, fmodel="numberfield",
                    col=COL, style=None)


# ── the six comparisons ─────────────────────────────────────────────────────
for oper, sym in (("eq", "="), ("lt", "<"), ("lte", "<="), ("gt", ">"), ("gte", ">=")):
    built, why = FS.compile_condition_why(cond(oper, "12.5"))
    ok("%-3s on Decimal compiles" % oper, built is not None and why is None, why)
    if built:
        s, p = built
        ok("%-3s is a numeric `%s` with a float operand" % (oper, sym),
           s == '%s::numeric %s %%s' % (COL, sym) and p == [12.5], (s, p))

built, why = FS.compile_condition_why(cond("neq", "12.5"))
ok("neq on Decimal compiles", built is not None and why is None, why)
s, p = built
ok("neq brackets itself and keeps NULL rows (`is not 12.5` includes empty)",
   s == '(%s IS NULL OR %s::numeric != %%s)' % (COL, COL) and p == [12.5], (s, p))

s, p = FS.compile_condition(cond("eq", "0"))
ok("eq 0 compares numerically (0 == 0.00 in the column)", p == [0.0] and "::numeric =" in s, (s, p))
s, p = FS.compile_condition(cond("eq", " 7 "))
ok("surrounding whitespace in the operand is tolerated", p == [7.0], p)
s, p = FS.compile_condition(cond("gt", "-3"))
ok("a negative operand compiles", p == [-3.0], p)

# The vocabulary FilterControl saves (equal / higher_than ...) must land on the
# same arm -- KL-194/KL-428: three dictionaries, one compiler.
for ui, legacy in (("equal", "eq"), ("not_equal", "neq"), ("higher_than", "gt"),
                   ("lower_than", "lt"), ("higher_than_or_equal", "gte"),
                   ("lower_than_or_equal", "lte")):
    op, _v = split_named_operand(ui, "5")
    a = FS.compile_condition(cond(op, "5"))
    b = FS.compile_condition(cond(legacy, "5"))
    ok("UI spelling %-20s == legacy %s" % (ui, legacy), a is not None and a == b, (op, a, b))


# ── T2298 decision: one truth table, both paths ─────────────────────────────
# Rows as the in-memory path sees them (psycopg2 hands a numeric column back as
# Decimal or float; an empty cell is None). The SQL half is evaluated by a tiny
# interpreter of exactly the shapes _num_cmp emits, so "the list" and "the tab
# count" are compared row by row, not each against its own expectation (KL-364).
import decimal as _dec   # noqa: E402
ROWS = [None, 1.5, _dec.Decimal("1.50"), 1000, _dec.Decimal("13600.00"), -2]
_PY = {"=": lambda a, b: a == b, "!=": lambda a, b: a != b, "<": lambda a, b: a < b,
       "<=": lambda a, b: a <= b, ">": lambda a, b: a > b, ">=": lambda a, b: a >= b}


def sql_hit(built, cell):
    sql, params = built
    if sql in ("TRUE", "FALSE"):
        return sql == "TRUE"
    if sql.startswith("(%s IS NULL OR" % COL):          # the neq arm
        return cell is None or float(cell) != params[0]
    sym = sql.split("::numeric ")[1].split(" ")[0]
    return cell is not None and _PY[sym](float(cell), params[0])


def mem_hit(oper, val, cell):
    seen = set()
    hit = RS._eval_cond({"Amount": cell}, {"field": "Amount", "operator": oper, "value": val,
                                           "fieldUidt": "Decimal"}, {}, seen)
    return hit, seen


#  operand  -> expected per op over ROWS (None, 1.5, 1.50, 1000, 13600, -2)
F, T = False, True
EXPECT = {
    "abc":   {"eq": [F] * 6, "neq": [T] * 6, "lt": [F] * 6, "gt": [F] * 6},
    "1 000": {"eq": [F] * 6, "neq": [T] * 6, "lt": [F] * 6, "gt": [F] * 6},
    "1,5":   {"eq": [F, T, T, F, F, F], "neq": [T, F, F, T, T, T],
              "lt": [F, F, F, F, F, T], "gt": [F, F, F, T, T, F]},
    "1.5":   {"eq": [F, T, T, F, F, F], "neq": [T, F, F, T, T, T],
              "lt": [F, F, F, F, F, T], "gt": [F, F, F, T, T, F]},
}
for operand, per_op in EXPECT.items():
    for oper, want in per_op.items():
        built, why = FS.compile_condition_why(cond(oper, operand))
        ok("SQL  %-3s %-7r compiles (nothing dropped)" % (oper, operand), built is not None, why)
        if built is None:
            continue
        got_sql = [sql_hit(built, r) for r in ROWS]
        ok("SQL  %-3s %-7r answers the decided truth table" % (oper, operand), got_sql == want, (built, got_sql))
        got_mem, seens = zip(*(mem_hit(oper, operand, r) for r in ROWS))
        ok("MEM  %-3s %-7r answers the decided truth table" % (oper, operand), list(got_mem) == want, got_mem)
        ok("MEM  %-3s %-7r drops nothing (no widening, no warning)" % (oper, operand),
           not any(seens), seens)
        ok("SQL == MEM for %-3s %-7r row by row" % (oper, operand), got_sql == list(got_mem))

# lte/gte with a text operand: the same Baserow answer, no row.
for oper in ("lte", "gte"):
    ok("SQL  %s 'abc' -> FALSE" % oper, FS.compile_condition(cond(oper, "abc")) == ("FALSE", []))
    ok("MEM  %s 'abc' -> no row" % oper, not any(mem_hit(oper, "abc", r)[0] for r in ROWS))
# The FilterControl spelling reaches the same answer (equal / not_equal).
for ui, want in (("equal", "FALSE"), ("not_equal", "TRUE")):
    op, _v = split_named_operand(ui, "abc")
    ok("UI %-9s 'abc' -> %s" % (ui, want), FS.compile_condition(cond(op, "abc")) == (want, []))

# A BLANK operand is still "no filter": dropped, out loud, in both paths.
for blank in ("", "  "):
    built, why = FS.compile_condition_why(cond("eq", blank))
    ok("SQL  eq %r drops (Baserow ignores an empty value)" % blank, built is None, built)
    ok("...and the reason names the OPERAND, not 'unknown operator'",
       why and why != "unknown operator" and "operand" in why, why)
    hit, seen = mem_hit("eq", blank, 5)
    ok("MEM  eq %r drops WIDER, out loud" % blank, hit is True and len(seen) == 1, (hit, seen))

built, why = FS.compile_condition_why(cond("no_such_op", "1"))
ok("a genuinely unknown operator is still called 'unknown operator'",
   built is None and why == "unknown operator", why)


# ── end to end through the tree builder: the log line and the API reason ────
class _Cap(logging.Handler):
    def __init__(self):
        super().__init__()
        self.msgs = []

    def emit(self, record):
        self.msgs.append(record.getMessage())


cap = _Cap()
FS._log.addHandler(cap)
FS._log.setLevel(logging.WARNING)
tree = '{"filter_type":"AND","filters":[{"field":"field_13798","type":"eq","value":" ","fieldUidt":"Decimal"}]}'
dropped = []
try:
    FS._build_where_from_br_filters(None, 1099, tree, [(13798, "Amount", "numberfield")],
                                    tenant_id="sandbox", dropped=dropped)
except Exception as e:   # noqa: BLE001 -- the assertion below reports it
    dropped.append({"error": repr(e)})
ok("tree build reports exactly one dropped leaf", len(dropped) == 1, dropped)
ok("...whose API reason (T1999 422) names the operand",
   dropped and "operand" in str(dropped[0].get("reason")), dropped)
line = " ".join(m for m in cap.msgs if "condition dropped" in m)
# T2423: a blank operand is a condition still waiting for its value -- editing,
# not a defect -- so it no longer reaches the journal as a WARNING (nor GlitchTip).
# The API reason above still names the operand; nothing calls it "unknown operator".
ok("the journal never says 'unknown operator' for this leaf",
   "unknown operator" not in line, cap.msgs)
ok("...and a blank operand is not journaled as a dropped-condition warning (T2423)",
   not line, cap.msgs)

for v in ("100", "abc", "1 000", "1,5"):
    tree_ok = ('{"filter_type":"AND","filters":[{"field":"field_13798","type":"equal","value":"%s",'
               '"fieldUidt":"Decimal"}]}' % v)
    dropped = []
    w = FS._build_where_from_br_filters(None, 1099, tree_ok, [(13798, "Amount", "numberfield")],
                                        tenant_id="sandbox", dropped=dropped)
    ok("`equal %s` on Decimal through the tree builder drops nothing" % v, dropped == [], (dropped, w))

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
