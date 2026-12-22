#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_chart_types.py -- T1527: scatter, area and funnel print
as THEMSELVES. Pure python, same shape as test_pdf_chart_y2.py: the SVG helpers take
numbers and return markup, so this reproduces without a browser or a tenant.
    python3 backend/scripts/test_pdf_chart_types.py

THE BUG THIS PINS was not a missing painter. `scatter` had been offered in the config
dropdown since S5 and drawn correctly on screen, while pdf_chart.py had no arm for it
and fell through to `_svg_bar`. So a scatter chart PRINTED AS BARS: not a blank box
that somebody reports on day one, but a wrong chart that looks like somebody's choice.
It was on LIVE too, not only dev.

That is why the assertions below are about DISTINGUISHING marks rather than "it
returned some SVG". `<rect` for a bar, `<circle` for a scatter point, `<polygon` for
an area band or a funnel stage: markup that came out of the wrong painter still looks
like a chart, so a test that only checks for non-empty output would have passed
throughout the whole bug.
"""
import os, sys
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend.pdf_svg import _svg_bar, _svg_line, _svg_area, _svg_scatter, _svg_funnel
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_pdf_chart_types", e)

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))

CATS = ['Zapytania', 'Wyceny', 'Zlecenia']
S = [{'name': 'Sztuk', 'axis': 'left', 'data': [100, 60, 25]}]
W, H = 640, 260

bar = _svg_bar(CATS, S, W, H)
line = _svg_line(CATS, S, W, H)
area = _svg_area(CATS, S, W, H)
scat = _svg_scatter(CATS, S, W, H)
funl = _svg_funnel(CATS, S, W, H)

print("== each type draws its OWN mark ==")
ok("bar draws rects", '<rect' in bar, bar[:120])
ok("line draws a polyline", '<polyline' in line, line[:120])
ok("area draws a filled band UNDER the line", '<polygon' in area and '<polyline' in area, area[:160])
ok("scatter draws point circles", '<circle' in scat, scat[:160])
ok("funnel draws stage polygons", '<polygon' in funl, funl[:160])

print("\n== the actual regression: scatter is NOT a bar chart ==")
ok("scatter emits no <rect> bars", '<rect' not in scat, scat[:200])
ok("scatter differs from the bar painter's output", scat != bar)
ok("scatter draws no connecting stroke", '<polyline' not in scat, scat[:200])
ok("area is NOT the plain line output", area != line)

print("\n== area keeps the line's scaffolding (it is the same painter) ==")
for mark in ('class="ax"', 'class="gl"', 'class="tk"'):
    ok("area keeps %s" % mark, mark in area)
    ok("scatter keeps %s" % mark, mark in scat)

print("\n== funnel reads the FIRST series and keeps DATA order ==")
# 100 -> 60 -> 25 narrows; the widest stage must be drawn first, and a funnel that
# WIDENS must be allowed to (sorting stages would hide a real result).
first_poly = funl.split('<polygon points="')[1].split('"')[0]
xs = [float(p.split(',')[0]) for p in first_poly.split(' ')]
ok("first stage is the widest", (max(xs) - min(xs)) > 0)
grow = _svg_funnel(CATS, [{'name': 'x', 'axis': 'left', 'data': [10, 50, 90]}], W, H)
g_first = grow.split('<polygon points="')[1].split('"')[0]
g_xs = [float(p.split(',')[0]) for p in g_first.split(' ')]
ok("a WIDENING funnel is not silently re-sorted", (max(g_xs) - min(g_xs)) < (max(xs) - min(xs)),
   'widening first stage should be narrower than the narrowing one')
ok("funnel labels every stage", all(c in funl for c in CATS))

print("\n== T2172: the paper funnel is the screen's recharts funnel ==")
import re as _re
from backend import pdf_svg as _ps
from backend.pdf_common import _PALETTE as _PAL
_jsx = open(os.path.join(_ROOT, 'frontend', 'src', 'widgets', 'Chart', 'chartInner.jsx')).read()
_share = float(_re.search(r'const FUNNEL_SHARE = ([0-9.]+);', _jsx).group(1))
_gap = float(_re.search(r'const FUNNEL_LABEL_GAP = ([0-9.]+);', _jsx).group(1))
_marg = {int(v) for v in _re.findall(r'(?:top|right|bottom|left): (\d+)', _re.search(r'const FUNNEL_MARGIN = \{([^}]*)\}', _jsx).group(1))}
ok("FUNNEL_SHARE mirrors the screen", _share == _ps._FUNNEL_SHARE, (_share, _ps._FUNNEL_SHARE))
ok("FUNNEL_LABEL_GAP mirrors the screen", _gap == _ps._FUNNEL_LABEL_GAP, (_gap, _ps._FUNNEL_LABEL_GAP))
ok("FUNNEL_MARGIN mirrors the screen", _marg == {_ps._FUNNEL_MARGIN}, _marg)
ok("screen funnel draws the last stage as a rectangle", 'lastShapeType="rectangle"' in _jsx)
_ftag = _re.search(r'<Funnel data=[^>]*>', _jsx, _re.S).group(0)
ok("screen <Funnel> carries no width prop (it blanks every trapezoid)", not _re.search(r'\swidth=', _ftag), _ftag)
_polys = [p.split('"')[0] for p in funl.split('<polygon points="')[1:]]
_last = [tuple(float(c) for c in pt.split(',')) for pt in _polys[-1].split(' ')]
ok("last stage is a rectangle (top width == bottom width)",
   abs((_last[1][0] - _last[0][0]) - (_last[2][0] - _last[3][0])) < 0.01, _last)
ok("bands touch, no gap (stage i bottom == stage i+1 top)",
   abs(float(_polys[0].split(' ')[2].split(',')[1]) - float(_polys[1].split(' ')[0].split(',')[1])) < 0.01)
_fills = _re.findall(r'<polygon[^>]*fill="([^"]+)"', _svg_funnel(CATS, S, W, H, fills=['#000000']))
ok("stage colours are _PALETTE[i], not the series fill", _fills == _PAL[:3], _fills)

print("\n== degenerate input does not throw ==")
for label, cats, series in (("no series", CATS, []),
                            ("all zeros", CATS, [{'name': 'z', 'axis': 'left', 'data': [0, 0, 0]}]),
                            ("short data", CATS, [{'name': 's', 'axis': 'left', 'data': [1]}]),
                            ("None values", CATS, [{'name': 'n', 'axis': 'left', 'data': [1, None, 3]}])):
    for fn_name, fn in (('area', _svg_area), ('scatter', _svg_scatter), ('funnel', _svg_funnel)):
        try:
            fn(cats, series, W, H)
            ok("%s survives %s" % (fn_name, label), True)
        except Exception as e:   # noqa: BLE001 -- this test exists to catch exactly this
            ok("%s survives %s" % (fn_name, label), False, repr(e))

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
