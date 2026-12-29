#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_t2718_cells.py -- an unusual cell value does not stop an export or a read.

Run: python3 backend/scripts/test_t2718_cells.py
"""
import io
import os
import re
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from openpyxl import load_workbook                       # noqa: E402
from backend import filters_sql as F                     # noqa: E402
from backend import router_export as E                   # noqa: E402
from backend import router_pivot as P                    # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(f"  {'ok  ' if cond else 'FAIL'} {name} {'' if cond else detail}")
    if not cond:
        FAILS.append(name)


def tried(fn):
    try:
        return fn()
    except Exception as e:                               # noqa: BLE001
        return "raised " + type(e).__name__


for raw in ("[" * 200000, '{"a":' + "[" * 200000):
    check("a deeply nested text is exported as typed", tried(lambda: E._flatten_cell(raw)) == raw)

rows = [{"kind": "data", "cells": ["a\x0bb\x01"]}]
got = tried(lambda: load_workbook(io.BytesIO(E._write_xlsx(["H\x02"], rows, ["longtextfield"], "T\x03"))).active)
check("xlsx: control characters are left out",
      not isinstance(got, str) and [got["A1"].value, got["A2"].value, got.title] == ["H", "ab", "T"], got)
data = {"categories": ["c\x01"], "metrics": [{"label": "m\x02", "data": [1]}], "totals": ["t\x03"]}
got = tried(lambda: load_workbook(io.BytesIO(P._pivot_xlsx(data, {"rowsLabel": "r\x04"}))).active)
check("pivot xlsx: the same", not isinstance(got, str) and [got["A1"].value, got["A2"].value, got["B3"].value] == ["r", "c", "t"], got)

for v, want in (("Acme;=HYPERLINK(1)", "Acme;'=HYPERLINK(1)"), ("a\n=1+1", "a\n'=1+1"), ("a;\t@x", "a;\t'@x"),
                ("a; -2+SUM(A1)", "a; '-2+SUM(A1)"), ("=x;=y", "'=x;'=y"),
                ("Notes\n- buy milk (two)", "Notes\n- buy milk (two)"), ("a;-5", "a;-5"), ("x; +48 600", "x; +48 600"),
                ("a = b; c", "a = b; c"), ("-5", "-5")):
    check("csv %r" % v, E._csv_safe(v) == want, repr(E._csv_safe(v)))


class Cond:
    col = "c"

    def num(self, kind=float):
        return kind(1)


sql = F._txt_day_of_month(Cond())[0]
check("day of month casts no text to a date", "timestamp" not in sql, sql)
day = re.compile(getattr(F._pat, "ISO_DAY", "$^"))
for v, want in (("2026-01-01", "01"), ("2026-03-09 10:00:00+00", "09"), ("2026-03-09T10:00", "09"),
                ("n/a", None), ("", None), ("2026-13-40", None)):
    m = day.match(v)
    check("day of %r" % v, (m.group(1) if m else None) == want)
check("a number is compared only up to a length the database can hold", "length(c::text) <= " in F._numeric_of("c"))

if FAILS:
    print(f"FAIL test_t2718_cells: {len(FAILS)} failed")
    sys.exit(1)
print("PASS test_t2718_cells")
