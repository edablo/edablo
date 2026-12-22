#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_colors_safe.py -- T2493 (R2-63, R2-66, R2-74): a colour in a
print state is TEXT the browser wrote. Whatever it says, it cannot leave the attribute
or the style it lands in, and it cannot carry a url(); a real #rrggbb still prints.
    python3 backend/scripts/test_pdf_colors_safe.py
"""
import os, sys
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend import (pdf_common, pdf_paint, pdf_progress, pdf_special_days, pdf_stat, pdf_svg, pdf_views,
                         pdf_prodtree, router_stat)
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_pdf_colors_safe", e)

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))

EVIL = ['red"/><script>zz(1)</script><rect fill="', '#fff"onload="zz(1)', 'url(http://zz/)', '#12345', 'var(--zz)',
        '#aabbcc;background:url(http://zz/)', '#aabbcc\n', {'zz': 1}, ['zz'], 5]
def clean(html): return 'zz' not in html and '\n"' not in html

hx = getattr(pdf_common, 'hex_color', lambda v, f='': v)
ok("hex_color: only #rrggbb passes", all(hx(v, 'F') == 'F' for v in EVIL + ['', None]) and hx('#A1b2C3') == '#A1b2C3')

SER = [{'name': 'A', 'data': [1, 2]}, {'name': 'B', 'data': [3, 4]}, {'name': 'R', 'data': [3, 4], 'axis': 'right'}]
def charts(state, series=SER, grouped=True):
    f = pdf_svg._series_fills(series, state, grouped)
    out = ''.join(fn(['x', 'y'], series, 640, 260, fills=f) for fn in
                  (pdf_svg._svg_bar, pdf_svg._svg_line, pdf_svg._svg_area, pdf_svg._svg_scatter, pdf_svg._svg_funnel))
    return out + pdf_svg._chart_legend(series, f)
for bad in EVIL:
    n = repr(bad)[:26]
    h = charts({'colors': {'A': bad, 'B': bad, 'R': bad}, 'barColor': bad, 'accent': bad})
    h += charts({'barColor': bad}, grouped=False) + charts({'accent': bad}, grouped=False)
    h += charts({}, [dict(s, color=bad) for s in SER])
    ok("chart: %s" % n, clean(h), h[:300])
    data = {'categories': ['done', 'open'], 'categoryColors': [bad, bad], 'series': [{'data': [3, 4]}]}
    h = pdf_progress.render_progress(data, {'colors': {'done': bad}, 'progress': {'otherColor': bad, 'doneColor': bad}})
    g = {'meta': {'grouped': True}, 'categories': ['p'], 'series': [{'name': 'done', 'data': [3], 'color': bad}]}
    h += pdf_progress.render_progress(g, {}) + pdf_progress.render_progress(data, {})
    ok("progress bar: %s" % n, clean(h), h[:300])
    css = pdf_paint._paint_css((bad, bad, bad))
    ok("row / card / event paint: %s" % n, 'zz' not in css and css.count(';') <= 3 and '\n' not in css, css)
    ok("special day: %s" % n, clean(pdf_special_days._special_day_css(pdf_special_days._color(bad))))
    rows = [{'kind': 'data', 'rowid': 1, 'val': {'t': 'T', 's': '2026-01-02', 'e': '2026-01-05'}, 'chips': {}}]
    st = {'startFieldId': 's', 'endFieldId': 'e', 'titleFieldId': 't', 'window': {'start': '2026-01-01', 'days': 30},
          'groups': [{'label': 'G', 'rowIds': [1]}], 'bars': [{'rowid': 1, 'bg': bad}]}
    ok("timeline bar: %s" % n, clean(pdf_views._render_timeline(rows, st, paint=lambda r, c=None: (bad, bad, bad))))
    ok("prodtree chip: %s" % n, clean(pdf_prodtree._hex(bad)))
for sh in (dict(colors='zz'), dict(colors=['zz'])):
    ok("chart: colors of a wrong shape does not raise", clean(charts(sh)))

ok("a real colour prints: chart", '#a1b2c3' in charts({'colors': {'A': '#a1b2c3'}}))
ok("a real colour prints: progress", '#a1b2c3' in pdf_progress.render_progress(data, {'colors': {'done': '#a1b2c3'}}))
ok("a real colour prints: paint", pdf_paint._paint_css(('#a1b2c3', '#ffffff', '#010203')) == 'background:#a1b2c3;color:#ffffff;border-left:3px solid #010203;')

# the stat tile: value colour, tile tint and frame
class R:
    body = b'{"value": 5}'
router_stat.get_stat = lambda **k: R()
def stat(color):
    pdf_common._REFLECT_COLORS.set(True); pdf_common._STAT_STYLES.set({})
    h = pdf_stat._render_stat({'id': 'w', 'type': 'stat', 'config': {'tableId': 1, 'frameStyle': 'card',
        'colorRules': [{'operator': 'otherwise', 'color': color}]}}, {'query': {'tableId': 1}}, {}, 'p')
    return h + str(pdf_common._STAT_STYLES.get())
for bad in EVIL:
    ok("stat tile: %s" % repr(bad)[:26], clean(stat(bad)), stat(bad)[:300])
ok("a real colour prints: stat", '#a1b2c3' in stat('#a1b2c3'))

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
