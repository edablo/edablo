# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_section_layout.py -- T2306 (tester #49).

A page section on paper must follow the preview in two ways that broke:

  * STACKING. Cells used to be placed by column only and left to CSS
    auto-placement in (y, x) order, whose cursor never moves back: a widget
    stacked under a tall one on the left went below whatever had been placed to
    its right meanwhile. Now every cell carries `grid-row: y-y0+1 / span h`.
  * TITLES. The `.wg-t` line printed at a fixed 11px, left. It now takes the
    screen's `headingSize` (S/M/L/XL, Table defaults to L, the rest to S) and
    `align`; and a Text widget -- which prints its title inside its own body --
    no longer gets it a second time above.

Pure-python: text widgets and state-less pivot/data placeholders need no Baserow.
Self-skips when the import chain is unavailable (CI without backend deps).

    python3 backend/scripts/test_pdf_section_layout.py
"""

import os
import re
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend import pdf_render as P
    from backend import pdf_common as C
except Exception as e:                                  # noqa: BLE001
    skip_import("test_pdf_section_layout", e)

CUR = {"tenant_id": "sandbox", "user_id": 1, "roles": []}
FAILS = []


def check(name, cond, detail=""):
    print(("  ok   " if cond else "  FAIL ") + name + ("" if cond else " " + str(detail)))
    if not cond:
        FAILS.append(name)


def cell(html, marker):
    """The opening tag of the .wg cell that contains `marker`."""
    i = html.index(marker)
    j = html.rindex('<div class="wg"', 0, i)
    return html[j:html.index('>', j) + 1]


# The tester's own geometry (fabrikam x_mvgj6m9706w): tall pivot left,
# two widgets right of it on row 0, an alert-like box starting at y=24 to the
# right, and a box stacked UNDER the pivot at y=30.
PIV = {"id": "piv", "type": "pivot", "x": 0, "y": 10, "w": 6, "h": 30,
       "config": {"title": "Pivot T", "headingSize": "xl", "align": "center"}}
TXT_A = {"id": "ta", "type": "text", "x": 6, "y": 10, "w": 8, "h": 16,
         "config": {"title": "Text A", "align": "right", "description": "body a"}}
TXT_B = {"id": "tb", "type": "text", "x": 6, "y": 34, "w": 17, "h": 18,
         "config": {"title": "Text B", "description": "body b"}}
UNDER = {"id": "under", "type": "text", "x": 0, "y": 40, "w": 6, "h": 22,
         "config": {"title": "Under pivot", "description": "body u"}}
DATA = {"id": "dt", "type": "data", "x": 0, "y": 62, "w": 24, "h": 16, "_v": 2,
        "shared": {"tableId": "1"}, "config": {},
        "views": [{"viewId": "v", "type": "table", "typeConfig": {"title": "Data T", "align": "right"}}]}
SEC = {"id": "s1", "header": {}, "body": {"kind": "composer", "layout": [UNDER, DATA, TXT_B, PIV, TXT_A]}}

_gate, _vis = P._perm_is_widget_accessible, P._page_widget_visible
try:
    P._perm_is_widget_accessible = lambda *a, **k: True
    P._page_widget_visible = lambda *a, **k: True
    html = P._render_section(SEC, {}, CUR, "pg_t2306")
finally:
    P._perm_is_widget_accessible, P._page_widget_visible = _gate, _vis

check("section grid is row-placed", '<div class="grid24 rows">' in html, html[:200])
# rows are relative to the section's first y (10)
check("pivot spans rows 1..30", "grid-row:1 / span 30;" in cell(html, "Pivot T"), cell(html, "Pivot T"))
check("box under the pivot starts right after it (row 31), column 1",
      "grid-column:1 / span 6;grid-row:31 / span 22;" in cell(html, "Under pivot"), cell(html, "Under pivot"))
check("box to the right starts at row 25", "grid-row:25 / span 18;" in cell(html, "Text B"), cell(html, "Text B"))
check("full-width table after both (row 53)", "grid-row:53 / span 16;" in cell(html, "Data T"), cell(html, "Data T"))

# titles
m = re.search(r'<div class="wg-t" style="([^"]*)">Pivot T</div>', html)
check("pivot title: XL size + center", bool(m) and "font-size:%dpx" % C._TEXT_TITLE_PX["xl"] in m.group(1)
      and "text-align:center" in m.group(1), m and m.group(1))
m = re.search(r'<div class="wg-t" style="([^"]*)">Data T</div>', html)
check("table title: default L + align from the view", bool(m) and "font-size:%dpx" % C._TEXT_TITLE_PX["lg"] in m.group(1)
      and "text-align:right" in m.group(1), m and m.group(1))
check("text title printed once (inside its body, no .wg-t)",
      html.count(">Text A<") == 1 and '">Text A</div>' not in html, html.count(">Text A<"))

ALR = {"id": "a", "type": "alerts", "config": {"title": "Alerts", "titleMode": "visible"}}
px, _w, al = C._widget_title_style(ALR)
check("alert board default: S, left", px == C._TEXT_TITLE_PX["sm"] and al == "left", (px, al))
check("title off -> no line", C._widget_title_html({"type": "pivot", "config": {"title": "x", "titleMode": "off"}}) == "")
check("stat keeps its in-tile title", C._widget_title_html({"type": "stat", "config": {"title": "x"}}) == "")

# flat cells (record header etc.) are untouched: no grid-row without y0
plain = P._widget_box(TXT_A, {}, CUR, "pg_t2306")
check("no y0 -> no grid-row", "grid-row" not in plain, plain[:120])

if FAILS:
    print("\nFAILED (%d): %s" % (len(FAILS), ", ".join(FAILS)))
    sys.exit(1)
print("\ntest_pdf_section_layout: all checks passed")
