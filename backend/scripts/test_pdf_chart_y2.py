#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_chart_y2.py -- T1363: a combo chart's SECOND Y axis
survives the print. Pure python: the SVG helpers take numbers and return markup,
so the whole failure is reproducible without a browser, a tenant or Gotenberg.
Self-skips when the import chain is unavailable (CI without backend deps).
    python3 backend/scripts/test_pdf_chart_y2.py

The two bugs this guards are both SILENT -- the old code printed a chart that
looked plausible and was wrong:
  * one vmax across every series, so a y2 series on another order of magnitude
    either drew itself flat along the axis or squashed the bars to nothing;
  * under `stacked`, y2 was added INTO the stack totals, so every bar was too
    tall. On screen T1190 keeps y2 out of the stack; paper disagreed.
"""
import os, re, sys
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend.pdf_svg import _svg_bar, _svg_line, _split_axes
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_pdf_chart_y2", e)

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))

CATS = ['2024', '2025', '2026']
L1 = {'name': 'Sztuk', 'axis': 'left', 'data': [3, 6, 9]}
L2 = {'name': 'Braki', 'axis': 'left', 'data': [1, 2, 3]}
# the shape that broke it: the second axis is three orders of magnitude larger
R1 = {'name': 'Obrot', 'axis': 'right', 'data': [250000, 500000, 1000000]}

rects = lambda svg: [(float(m[0]), float(m[1])) for m in re.findall(r'<rect x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)"', svg)]
heights = lambda svg: [float(m) for m in re.findall(r'<rect [^>]*height="([\d.]+)"', svg)]

# --- the split itself --------------------------------------------------------
left, lf, right, rf = _split_axes([L1, R1, L2], ['#a', '#b', '#c'])
ok('right-axis series is separated', [s['name'] for s in right] == ['Obrot'], right)
ok('left keeps its order', [s['name'] for s in left] == ['Sztuk', 'Braki'], left)
ok('fills follow their series, not the index', (lf, rf) == (['#a', '#c'], ['#b']), (lf, rf))
ok('a series with no axis key counts as left', _split_axes([{'name': 'x', 'data': [1]}], None)[0] != [], 'dropped')

# --- the left scale ignores the right series --------------------------------
bars_only = _svg_bar(CATS, [L1, L2], 640, 260, fills=['#a', '#c'])
with_y2   = _svg_bar(CATS, [L1, L2, R1], 640, 260, fills=['#a', '#c', '#b'], y2type='line')
h_only, h_y2 = heights(bars_only), heights(with_y2)[:len(heights(bars_only))]
ok('bars keep their size when a huge y2 series joins', h_only == h_y2, (h_only[:4], h_y2[:4]))
ok('the y2 series is drawn (polyline appears)', '<polyline' in with_y2 and '<polyline' not in bars_only)

# --- stacking: y2 must not enter the stack ----------------------------------
st_only = _svg_bar(CATS, [L1, L2], 640, 260, stacked=True, fills=['#a', '#c'])
st_y2   = _svg_bar(CATS, [L1, L2, R1], 640, 260, stacked=True, fills=['#a', '#c', '#b'], y2type='line')
ok('stack totals exclude the second axis', heights(st_only) == heights(st_y2)[:len(heights(st_only))],
   (heights(st_only)[:3], heights(st_y2)[:3]))

# --- the y2 series type decides its mark ------------------------------------
ok("y2type 'line' draws a polyline", '<polyline' in _svg_bar(CATS, [L1, R1], 640, 260, y2type='line'))
ok("y2type 'scatter' draws circles", '<circle' in _svg_bar(CATS, [L1, R1], 640, 260, y2type='scatter'))
ok("y2type 'bar' draws narrow rects", len(rects(_svg_bar(CATS, [L1, R1], 640, 260, y2type='bar'))) > len(rects(_svg_bar(CATS, [L1], 640, 260))))
ok('an unset y2type still draws the series', '<polyline' in _svg_bar(CATS, [L1, R1], 640, 260))

# --- the second scale is labelled, on the side the orientation implies -------
vert = _svg_bar(CATS, [L1, R1], 640, 260, y2type='line')
ok('the second scale prints its own ticks', '1 000 000' in vert or '1000000' in vert, vert[-400:])
# Sideways the second scale belongs on the TOP edge -- once the chart is on its
# side "right" has stopped meaning anything (the same call the screen makes in
# T1362). Asserted geometrically: its labels sit above every bar, while the
# primary value scale stays below them.
horiz = _svg_bar(CATS, [L1, R1], 640, 260, horizontal=True, y2type='line')
ticks = sorted(float(m) for m in re.findall(r'<text x="[\d.]+" y="([-\d.]+)" class="tk" text-anchor="middle"', horiz))
bar_tops = [y for _, y in rects(horiz)]
ok('sideways, the second scale is above every bar', ticks and bar_tops and ticks[0] < min(bar_tops), (ticks[:2], min(bar_tops) if bar_tops else None))
ok('sideways, the primary value scale stays below', ticks and ticks[-1] > max(bar_tops), (ticks[-1:], max(bar_tops) if bar_tops else None))

# --- a chart with no second axis is untouched -------------------------------
ok('no right series -> byte-identical output', _svg_bar(CATS, [L1, L2], 640, 260, fills=['#a', '#c'], y2type='line') == bars_only)
ok('line chart without y2 unchanged', _svg_line(CATS, [L1, L2], 640, 260, fills=['#a', '#c'], y2type='bar')
   == _svg_line(CATS, [L1, L2], 640, 260, fills=['#a', '#c']))
ok('line chart draws its y2 series too', '<circle' in _svg_line(CATS, [L1, R1], 640, 260, y2type='scatter'))

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
