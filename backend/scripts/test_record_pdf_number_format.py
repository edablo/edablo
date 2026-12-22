#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_record_pdf_number_format.py -- T1240.
#
# A field widget on a record PDF must print a number the way the grid shows it.
# Before T1240 it printed the raw value: a price the screen shows as
# "2 287 434,00 EUR" reached paper as "2287434". The table widget on the SAME
# sheet was already correct, because it goes through router_export._build_export,
# where formatting is a separate step -- and a record field never goes there.
#
# Pure logic, no DB and no Chromium: a stub context supplies the field map, the
# row and the number formats that _RecordCtx would have read once per document.
# The asymmetry is the point: format when there IS a format and ONE number,
# leave everything else exactly as it was.
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from backend import pdf_record  # noqa: E402

PASS = 0
FAIL = 0


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok  {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}")


PRICE = (  # (prefix, suffix, decimals, separator) -- Baserow field 8824 "Price"
    "", "EUR", 2, "SPACE_COMMA",
)


class Ctx:
    def __init__(self, value, fmts=None, model="numberfield"):
        self.fmap = {8824: ("Price", model)}
        self.record = {"Price": value}
        self._fmts = {} if fmts is None else fmts

    def colors(self, fid):
        return {}

    # T1326: the record ctx grew two more lazy readers next to number_formats();
    # this stub models a table with no date and no duration fields.
    def date_opts(self):
        return {}

    def duration_formats(self):
        return {}

    def select_style(self, fid):
        return None

    def display_labels(self):
        return {}

    def number_formats(self):
        return self._fmts


def render(value, fmts=None, model="numberfield"):
    w = {"type": "field", "config": {"fieldId": "field_8824"}}
    return pdf_record._render_record_field(w, Ctx(value, fmts, model))


print("T1240 -- number format on a record PDF field")

# The reported case, from both directions.
html = render("2287434.00", {8824: PRICE})
check("a formatted field prints like the grid (2 287 434,00 EUR)", "2 287 434,00 EUR" in html)
check("  and the raw digits are gone", ">2287434<" not in html)

# The value arrives as a string on this path and as a number on others.
check("an int value formats too", "2 287 434,00 EUR" in render(2287434, {8824: PRICE}))
check("a float value formats too", "2 287 434,00 EUR" in render(2287434.0, {8824: PRICE}))

# No format -> nothing to apply. A plain count must not gain decimals.
check("a field with no number format is untouched", ">180<" in render("180"))
check("  not widened to 180,00", "180,00" not in render("180"))

# Empty stays a dash: "0,00 EUR" would state a price that is not there.
# Only the two shapes a number field can actually hold -- NULL and "". A
# whitespace-only value prints as whitespace, which is what it did before T1240
# too; asserting a dash for it would invent a requirement, not guard one.
for empty in (None, ""):
    check(f"an empty value keeps the dash, not a zero price ({empty!r})",
          "—" in render(empty, {8824: PRICE}) and "EUR" not in render(empty, {8824: PRICE}))

# Not one number -> old path, unchanged.
check("text is left alone even under a format",
      "n/a" in render("n/a", {8824: PRICE}))
check("a bool is not a quantity",
      "EUR" not in render(True, {8824: PRICE}))

# _as_number is the gate; assert it directly so the reason survives a refactor.
check("_as_number: numeric string", pdf_record._as_number(" 12.5 ") == 12.5)
check("_as_number: bool is not a number", pdf_record._as_number(True) is None)
check("_as_number: empty is not a number", pdf_record._as_number("") is None)
check("_as_number: list is not a number", pdf_record._as_number([1, 2]) is None)

print(f"\n{'FAIL' if FAIL else 'PASS'}: {PASS} passed, {FAIL} failed")
sys.exit(1 if FAIL else 0)
