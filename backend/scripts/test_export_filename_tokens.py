#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_export_filename_tokens.py -- regression for T839 S3.

The CSV/XLSX export gained the file-name template the PDF exports already had,
resolved by the SAME engine (pdf_name_tokens) rather than a second parser. This
locks the three things that make "one vocabulary" true rather than aspirational:

  * {widget} resolves -- the token added for the two exports whose scope IS one
    widget. It has to be in the regex AND survive the hole-collapsing pass.
  * {record} and {field_*} resolve to NOTHING here, and a token with no value
    disappears together with one adjacent separator. That is the whole reason
    the designer's menu narrows for this scope: offering {record} would promise a
    name the file can never carry (an export is N rows, not one).
  * A template with no tokens is returned untouched by has_tokens, which is what
    lets the router keep a literal file name working exactly as before.

Pure stdlib. Self-skips when the import chain is unavailable, never red.

    python3 backend/scripts/test_export_filename_tokens.py
"""

import datetime as _dt
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend.pdf_name_tokens import resolve_name_template, has_tokens
except Exception as e:                                  # noqa: BLE001
    skip_import("test_export_filename_tokens", e)

WHEN = _dt.datetime(2026, 8, 4, 11, 9, 4)
NAMES = {"view": "Zamowienia biezace", "widget": "Orders"}

FAILS = []


def check(name, got, want):
    if got == want:
        print(f"  ok   {name}")
    else:
        print(f"  FAIL {name}  got {got!r}  want {want!r}")
        FAILS.append(name)


def r(tpl, names=NAMES):
    return resolve_name_template(tpl, row=None, fmap=None, names=names, now=WHEN)


check("{widget} resolves", r("{widget}"), "Orders")
check("{view} resolves", r("{view}"), "Zamowienia biezace")
check("widget + date", r("{widget}_{today:YYYY-MM}"), "Orders_2026-08")
check("bare {today}", r("{today}"), "2026-08-04")
check("literal text is untouched", r("Raport {widget}"), "Raport Orders")

# The narrowing rule, stated as behaviour: tokens this scope cannot resolve do
# not survive -- and they take one adjacent separator with them, so a template
# never yields a double underscore or a dangling one.
check("{record} collapses with its separator", r("{widget}_{record}"), "Orders")
check("{record} in the middle collapses", r("{widget}_{record}_2026"), "Orders_2026")
check("a field token collapses too", r("{widget}_{field_9281}"), "Orders")
check("an unknown token is left alone", r("{nope}"), "{nope}")

# An empty name behaves like an absent one -- the router then falls back to the
# table name + date, which is the pre-T839 behaviour.
check("empty names collapse", r("{widget}", names={"widget": ""}), "")
check("empty template stays empty", r(""), "")
check("None template stays empty", r(None), "")

# has_tokens is what tells the router "this string needs resolving at all", so a
# plain literal keeps flowing through the old path untouched.
check("has_tokens: literal", has_tokens("Zamowienia"), False)
check("has_tokens: templated", has_tokens("Zamowienia_{today}"), True)
check("has_tokens: widget", has_tokens("{widget}"), True)

print()
if FAILS:
    print(f"FAILED ({len(FAILS)}): " + ", ".join(FAILS))
    sys.exit(1)
print("test_export_filename_tokens: all checks passed")
