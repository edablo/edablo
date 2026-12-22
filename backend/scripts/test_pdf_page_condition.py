#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1342: the PAGE pdf honours visibleWhen, and a widget it cannot print says so.

Second half of the pair KL-653 names: the screen hides, the record PDF hides
(T1334), and the page PDF printed everything. Exercises the real functions --
a test that reimplemented the rule would pass while the document stayed wrong.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ok  %s" % name)
    else:
        FAIL += 1
        print("FAIL  %s%s" % (name, ("\n      " + detail) if detail else ""))


# The import guard distinguishes two things the usual `except Exception -> skip`
# collapses into one. A missing third-party package is an ENVIRONMENT fact and
# skipping is right; a SyntaxError or a NameError is OUR file being broken, and
# skipping that turns the guard into a green light for exactly the breakage it
# exists to catch. Measured while writing this test: a control run that mangled
# pdf_render.py made the whole suite exit 0 with a "skip" nobody reads.
# T1507: this guard already split the two causes by hand, and correctly -- but its
# lenient arm ("third-party dependency missing") stayed exit 0 even under
# EDABLO_STRICT_IMPORTS=1, where the caller has asserted that every dependency IS
# installed. skip_policy makes the same split AND honours that assertion, so the
# hand-rolled version is now the weaker copy of a shared rule.
from backend.scripts.skip_policy import skip_import  # noqa: E402  -- T1507

try:
    from backend import pdf_render, pdf_record  # noqa: F401
except Exception as e:                       # pragma: no cover - env-dependent
    skip_import("test_pdf_page_condition", e)

print("T1342 page-PDF conditional visibility")

W = lambda cfg: {'id': 'w1', 'type': 'text', 'config': cfg}          # noqa: E731

# ---- widget arm ----------------------------------------------------------
check("no rule -> prints", pdf_render._page_widget_visible(W({}), None, 'pg') is True)
check("rule that is not a dict -> prints",
      pdf_render._page_widget_visible(W({'visibleWhen': []}), None, 'pg') is True)

# A RECORD-arm rule cannot be answered on a page (no mounted row). It must print,
# not vanish -- the same answer the screen gives, and T1081 rule (b): fail-open is
# implemented, never assumed.
rec_rule = {'visibleWhen': {'conditions': [{'field': 'field_1', 'operator': 'equal', 'value': 'x'}]}}
check("record-arm rule on a page -> prints (fail-open, no row to ask)",
      pdf_render._page_widget_visible(W(rec_rule), None, 'pg') is True)

# The stat arm is the one a page CAN answer; it must delegate, not re-implement.
# Patched on pdf_record, not pdf_render: _page_widget_visible lives in
# pdf_conditions and resolves the name through a DEFERRED import from pdf_record
# (the cycle-avoiding pattern), so the source module is what a stub must replace.
calls = []
_orig = pdf_record._stat_section_condition
try:
    pdf_record._stat_section_condition = lambda vw, ctx, pid, sid: (calls.append((pid, sid)), False)[1]
    stat_rule = {'visibleWhen': {'source': 'stat', 'conditions': [{'operator': 'higher_than', 'value': 5}]}}
    got = pdf_render._page_widget_visible(W(stat_rule), None, 'pg')
    check("stat rule delegates to _stat_section_condition", len(calls) == 1)
    check("stat rule that answers False -> widget does NOT print", got is False)
    pdf_record._stat_section_condition = lambda vw, ctx, pid, sid: True
    check("stat rule that answers True -> prints",
          pdf_render._page_widget_visible(W(stat_rule), None, 'pg') is True)
finally:
    pdf_record._stat_section_condition = _orig

# ---- section arm ---------------------------------------------------------
import inspect                                                        # noqa: E402
sec_src = inspect.getsource(pdf_render._render_section)
check("section render gates on the condition",
      "_page_section_visible(" in sec_src)
from backend import pdf_conditions                                    # noqa: E402
check("only 'hide' drops the section (collapse still prints its heading)",
      "!= 'hide'" in inspect.getsource(pdf_conditions._page_section_visible),
      "a section set to collapse must keep its heading, as it does on screen")
w_src = sec_src
check("widget loop gates on the condition too", "_page_widget_visible(" in w_src)

# ---- widgets that cannot be printed --------------------------------------
from backend import pdf_common                                        # noqa: E402
check("known type gets its registry label",
      'Alert board' in pdf_common._unsupported_placeholder({}, 'alerts'))
check("unknown type still yields a readable word",
      'Scanner' in pdf_common._unsupported_placeholder({}, 'scanner'))
check("section_header and buttons are chrome, not content -- announced nowhere",
      pdf_common._unsupported_placeholder({}, 'section_header') == ''
      and pdf_common._unsupported_placeholder({}, 'buttons') == '')


class _Ctx:
    states = {}
    current = {'tenant_id': 'x'}


unknown = pdf_record._render_record_widget({'id': 'w', 'type': 'scanner', 'config': {}}, _Ctx(), 'pg')
check("an unprintable widget leaves a placeholder, not a hole",
      'Not printed' in unknown and 'Scanner' in unknown, unknown[:120])
check("buttons stay silent (a control is not content)",
      pdf_record._render_record_widget({'id': 'w', 'type': 'buttons', 'config': {}}, _Ctx(), 'pg') == '')

from backend import pdf_stat                                          # noqa: E402
rec_src = inspect.getsource(pdf_record._render_record_widget)
check("record stat widget prints through the page renderer, not a copy",
      "_render_record_stat(" in rec_src and "_render_stat(" in inspect.getsource(pdf_stat._render_record_stat))

print("\n%s: %d passed, %d failed" % ('PASS' if not FAIL else 'FAIL', PASS, FAIL))
sys.exit(1 if FAIL else 0)
