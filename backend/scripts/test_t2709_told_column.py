#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2709 -- the column of the code wait notice is added once per process, not at every ask.

  python3 backend/scripts/test_t2709_told_column.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend import twofa   # noqa: E402

SQL, FAIL_NEXT = [], [True]


class Conn:
    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, args=None):
        SQL.append(sql)

    def fetchone(self):
        return (1,)

    def commit(self):
        if FAIL_NEXT[0]:
            FAIL_NEXT[0] = False
            raise RuntimeError("lost")

    def close(self):
        pass


twofa.pg_connect = lambda **kw: Conn()
results = [twofa.code_wait_began("t", 1) for _ in range(4)]
alters = sum(s.startswith("ALTER TABLE") for s in SQL)
failed = []
if results != [False, True, True, True]:
    failed.append(f"answers {results}")
if alters != 2:   # the one that was rolled back, and the one that stayed
    failed.append(f"ALTER TABLE ran {alters} times")
if "told         timestamptz" not in twofa._CODE_DDL:
    failed.append("a new table lacks the column")
print(f"{3 - len(failed)} passed, {len(failed)} failed")
for f in failed:
    print("FAIL: " + f)
sys.exit(1 if failed else 0)
