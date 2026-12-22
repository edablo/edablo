#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1076: the PDF's stat-arm section condition must ANSWER, not fail open.

What this pins. `_stat_section_condition` calls `router_stat.get_stat`, a
DECORATED FastAPI endpoint, in-process. An argument left out of such a call does
not arrive as None -- it arrives as the `Query(None)` default OBJECT, and
`require_table_in_tenant(hostTable, ...)` raises 404 on it. The surrounding
`except Exception: return True` then turned that crash into fail-open, so EVERY
page section with a stat rule printed unconditionally while the screen hid it,
and nothing anywhere said a word. Measured on sandbox 2026-08-25: a section whose
count is 0 was present in the PDF and absent on screen.

Fail-open is right for a real failure and wrong as a cover for a call the code
gets to make correctly, so this test asserts the CALL SHAPE rather than the
verdict -- no database needed, and it fails for the original reason.

Run: python3 backend/scripts/test_pdf_section_stat_condition.py
"""
import inspect
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ok  {}".format(name))
    else:
        FAIL += 1
        print("FAIL  {}{}".format(name, ("\n      " + detail) if detail else ""))


from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend import pdf_render
    from backend.router_stat import get_stat
except Exception as e:                       # pragma: no cover - env-dependent
    # T1343 follow-up: this guard's message did not match the family's wording,
    # so the sweep that converted the other ten missed it -- which is its own
    # small lesson about scripted migrations keyed on a phrase.
    skip_import("test_pdf_section_stat_condition", e)

src = inspect.getsource(pdf_render._stat_section_condition)

# The assertion is about the INITIAL kw literal, not the whole function body:
# the link-scoped branch further down mentions hostTable/hostRow/linkField too,
# so a substring search over the function would pass on the buggy source as well
# (it did, on the first draft of this test). Only the dict that is built BEFORE
# the branch decides what an unscoped call sends.
_start = src.index("kw = {")
_kw_literal = src[_start:src.index("}", _start)]

required = [n for n, prm in inspect.signature(get_stat).parameters.items()
            if n != "current" and type(prm.default).__name__ != "NoneType"]
missing = [n for n in required if "'{}'".format(n) not in _kw_literal]
check("every get_stat query parameter is in the base kw dict", not missing,
      "absent from the unscoped call: {} -- these arrive as FastAPI Query "
      "objects, not None, and require_table_in_tenant raises 404 on one".format(missing))

for prm in ("hostTable", "hostRow", "linkField"):
    check("{} is sent on an UNSCOPED call".format(prm), "'{}'".format(prm) in _kw_literal)

check("the fail-open catch is still there",
      "except Exception" in src and "return True" in src)


# 4. T1076 verify: the PAGE path must ASK. S3 wired the condition into
#    record_sections only, so a page section -- the case this ticket is about --
#    was filtered by ROLE alone and printed whatever its rule said. Asserted on
#    the source of the page renderer, so it needs no browser and no database.
page_src = inspect.getsource(pdf_render)
_pg = page_src[page_src.index("def _page_body_html") if "def _page_body_html" in page_src else 0:]
try:
    _start = page_src.index("Page has no view to print")
    _end = page_src.index("body_parts = [p for p in", _start)
    _page_walk = page_src[_start:_end]
except ValueError:
    _page_walk = ""
check("the page renderer asks _section_condition", "_section_condition(" in _page_walk,
      "the page section walk filters by role only -- a stat rule would be ignored in the document")
check("the page renderer honours 'collapse'", "'collapse'" in _page_walk)
check("the page renderer drops 'hide'", "'hide'" in _page_walk)

print("\n{} passed, {} failed".format(PASS, FAIL))
sys.exit(1 if FAIL else 0)
