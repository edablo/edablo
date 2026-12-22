#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_schema_restore_option_chain.py -- T2432 point 1.

A STRUCTURAL RESTORE COULD MERGE TWO SINGLE-SELECT OPTIONS INTO ONE.
`_option_map` maps a point option id to the live id that carries the same value,
and that map can CHAIN: point 10 'A' / 11 'B', live renamed 11 to 'A' and 'B'
had to be re-created as 12 -> {10: 11, 11: 12}. The old code sent one UPDATE per
pair, so the second statement also caught the cells the first had just moved:
every 'A' ended up 'B'. `_remap_options` sends ONE statement whose CASE reads each
cell's original value.

No database: a fake cursor records the statement, and a tiny evaluator applies
the CASE it carries to a column of values -- the assertion is about what the rows
hold afterwards, not about the SQL's spelling.

Run: python3 backend/scripts/test_schema_restore_option_chain.py
"""
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

_STRICT = os.environ.get("EDABLO_STRICT_IMPORTS") == "1"
try:
    from psycopg2 import sql
    from backend import schema_restore as sr
except Exception as e:                                  # noqa: BLE001
    print(f"{'FAIL' if _STRICT else 'SKIP'} test_schema_restore_option_chain: "
          f"backend import unavailable ({e})")
    sys.exit(1 if _STRICT else 0)

FAILS = []


def check(name, cond, detail=""):
    print(f"  {'ok  ' if cond else 'FAIL'} {name} {'' if cond else detail}")
    if not cond:
        FAILS.append(name)


def render(q):
    if isinstance(q, str):
        return q
    parts = getattr(q, "seq", None)
    if parts is None:
        parts = [q]
    out = []
    for part in parts:
        if isinstance(part, sql.SQL):
            out.append(part.string)
        elif isinstance(part, sql.Identifier):
            out.append('"' + '"."'.join(part.strings) + '"')
        else:
            out.append(render(part))
    return "".join(out)


class FakeCur:
    """Holds one column of cell values and applies the remap statement to it."""

    def __init__(self, cells, column_exists=True):
        self.cells, self.column_exists = list(cells), column_exists
        self.updates, self.rowcount, self._one = [], 0, None

    def execute(self, q, params=None):
        text = render(q)
        if "information_schema.columns" in text:
            self._one = (1,) if self.column_exists else None
            return
        assert text.startswith("UPDATE"), text
        self.updates.append((text, params))
        *flat, olds = params
        whens = dict(zip(flat[0::2], flat[1::2]))
        n = 0
        for i, v in enumerate(self.cells):
            if v in olds:                       # WHERE c = ANY(olds)
                self.cells[i] = whens.get(v, v)  # CASE c WHEN .. ELSE c END
                n += 1
        self.rowcount = n

    def fetchone(self):
        return self._one


print("test_schema_restore_option_chain")

# The chain from the docstring: 10 'A' must land on 11, 11 'B' on 12.
cur = FakeCur([10, 11, 10, None, 11, 7])
n = sr._remap_options(cur, 9, 55, {"10": 11, "11": 12})
check("chained map: each cell moves exactly once (A stays A, B stays B)",
      cur.cells == [11, 12, 11, None, 12, 7], cur.cells)
check("one statement for the whole map, not one per pair", len(cur.updates) == 1, cur.updates)
check("rows touched counts each moved cell once", n == 4, n)
check("ids travel as parameters, never in the SQL text",
      "10" not in cur.updates[0][0] and "12" not in cur.updates[0][0], cur.updates[0][0])

# A swap is the hardest chain: 1 <-> 2.
cur = FakeCur([1, 2, 2, 3])
sr._remap_options(cur, 9, 55, {1: 2, 2: 1})
check("a swap keeps both options apart", cur.cells == [2, 1, 1, 3], cur.cells)

# Identity pairs and an empty map send nothing.
cur = FakeCur([5])
check("empty map: no statement", sr._remap_options(cur, 9, 55, {}) == 0 and not cur.updates)
check("identity pair: no statement",
      sr._remap_options(cur, 9, 55, {"5": 5}) == 0 and not cur.updates)

# A column that is not there is skipped before any UPDATE.
cur = FakeCur([10], column_exists=False)
check("missing column: nothing updated",
      sr._remap_options(cur, 9, 55, {10: 11}) == 0 and not cur.updates and cur.cells == [10])

if FAILS:
    print(f"FAIL test_schema_restore_option_chain: {len(FAILS)} failed")
    sys.exit(1)
print("PASS test_schema_restore_option_chain")
