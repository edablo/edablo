#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_name_tokens.py -- regression suite for T763 S0.

Pure-python, no DB, no framework -- the same shape as the other backend/scripts/
test_*.py that CI runs. Imports the REAL resolver, never a copy of it.

    python3 backend/scripts/test_pdf_name_tokens.py
"""

import os
import sys
import datetime as _dt

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from backend.pdf_name_tokens import resolve_name_template, has_tokens   # noqa: E402

NOW = _dt.datetime(2026, 7, 31, 16, 9, 4)
# A get_table_data row: keyed by field NAME (this is what tripped T763 up --
# the resolver looked for "field_100" and found nothing), plus the schema map
# that turns the template's stored id into that name.
ROW = {
    "OfferNumber": "20251210-0005",                     # text
    "Customer": [{"visible_name": "Naturstein Muster"}],  # link row
    "Date": "2025-12-10",                               # date
    "Notes": "",                                        # empty
    "Price": 111660.0,                                  # number
    "MachineType": ["Robot", "SPM"],                    # multi-select
}
FMAP = {
    100: ("OfferNumber", "text"), 101: ("Customer", "link_row"),
    102: ("Date", "date"), 103: ("Notes", "text"),
    104: ("Price", "number"), 105: ("MachineType", "multiple_select"),
}
NAMES = {"record": "20251210-0005", "section": "Details", "view": "Offers"}

FAILS = []


def check(label, got, want):
    if got != want:
        FAILS.append("%s\n    got:  %r\n    want: %r" % (label, got, want))


def r(tpl, row=ROW, fmap=FMAP):
    return resolve_name_template(tpl, row=row, fmap=fmap, names=NAMES, now=NOW)


# ── fields ───────────────────────────────────────────────────────────────────
check("plain field", r("Oferta_{field_100}"), "Oferta_20251210-0005")
check("link row flattens like the CSV export", r("{field_101}"), "Naturstein Muster")
check("multi-select joins", r("{field_105}"), "Robot, SPM")
check("number loses its .0", r("{field_104}"), "111660")

# ── partial dates: the point of the ticket ───────────────────────────────────
check("year only", r("{today:YYYY}"), "2026")
check("month only", r("{today:MM}"), "07")
check("year-month", r("{today:YYYY-MM}"), "2026-07")
check("bare today", r("{today}"), "2026-07-31")
check("now carries time", r("{now}"), "2026-07-31 16-09")
check("now formatted", r("{now:HH-mm}"), "16-09")
check("date FIELD formatted, not today", r("{field_102:YYYY}"), "2025")
check("date field, bare", r("{field_102}"), "2025-12-10")

# ── inherited names as tokens ────────────────────────────────────────────────
check("record name", r("Oferta_{record}_{today:YYYY}"), "Oferta_20251210-0005_2026")
check("section name", r("{section}"), "Details")

# ── holes: empty / unknown / role-stripped ───────────────────────────────────
check("empty field takes one separator", r("Oferta_{field_103}_2026"), "Oferta_2026")
check("hole keeps the separator BEFORE it", r("A_{field_103}-B"), "A_B")
check("hole at the start disappears", r("{field_103}_Oferta"), "Oferta")
check("hole at the end disappears", r("Oferta_{field_103}"), "Oferta")
check("field the role cannot read behaves as empty",
      r("Oferta_{field_100}", row={}), "Oferta")
check("no field map -> no field values (the T763 regression)",
      r("Oferta_{field_100}", fmap=None), "Oferta")
check("id-keyed row still works (defensive fallback)",
      r("{field_100}", row={"field_100": "X-1"}, fmap=None), "X-1")
check("two holes in a row", r("A_{field_103}_{field_103}_B"), "A_B")
check("unknown field id is empty, never literal", r("X_{field_999}"), "X")
check("everything empty -> '' (caller inherits)", r("{field_103}"), "")

# ── things that must be left alone ───────────────────────────────────────────
check("no tokens at all", r("Raport miesieczny"), "Raport miesieczny")
check("unknown brace text is not a token", r("Raport {draft}"), "Raport {draft}")
check("unknown format yields nothing, not garbage", r("A_{today:ZZZZ}"), "A")
check("empty template", r(""), "")
check("None template", resolve_name_template(None), "")

# ── has_tokens ───────────────────────────────────────────────────────────────
check("has_tokens: yes", has_tokens("a{today}b"), True)
check("has_tokens: no", has_tokens("a{draft}b"), False)
check("has_tokens: None", has_tokens(None), False)

# -- T2687: length limits ----------------------------------------------------
check("a template is cut", len(resolve_name_template("a" * 5000)), 1000)
check("a token value is cut",
      len(resolve_name_template("{view}", names={"view": "v" * 5000})), 1000)
check("two empty tokens, the last at the end", r("A_{field_103}_B_{field_103}"), "A_B_")

if FAILS:
    print("FAIL (%d)" % len(FAILS))
    for f in FAILS:
        print("  " + f)
    sys.exit(1)
print("test_pdf_name_tokens: OK")
