#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_progress.py -- T2169: the progress bar on paper.
    python3 backend/scripts/test_pdf_progress.py

backend/pdf_progress.py mirrors frontend/src/widgets/Chart/progressModel.js. The
fixtures and the expected numbers below are THE SAME as in
frontend/scripts/test_chart_progress.cjs, so a change to one side's arithmetic
that the other does not get fails one of the two -- that pair of files is the
only place the screen and the paper can disagree (both draw from one aggregate).
"""
import os, sys
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend.pdf_progress import build_progress, progress_label, role_of, role_for, render_progress, bar_tone
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_pdf_progress", e)

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))

SINGLE = {
    'categories': ['Nowe', 'Ofertowanie', 'Zamowione', 'Zrealizowane', 'Anulowane'],
    'categoryKeys': [1, 2, 3, 4, 5],
    'categoryColors': ['#aaaaaa', '#ffbb00', '#3366ff', '#22aa55', '#999999'],
    'series': [{'name': 'Count', 'key': None, 'axis': 'left', 'data': [2, 1, 4, 40, 3]}],
    'meta': {'grouped': False},
}
ROLES = {'Zrealizowane': 'done', 'Anulowane': 'skip'}

print("== single bar ==")
g, bars, legend = build_progress(SINGLE, {'roles': ROLES})
ok("one bar", len(bars) == 1 and g is False)
ok("A = 40, B = 47", bars[0]['done'] == 40 and bars[0]['total'] == 47, bars[0])
ok('label "40 of 47"', progress_label(40, 47, 'count') == '40 of 47', progress_label(40, 47, 'count'))
ok("percent rounds", progress_label(40, 47, 'percent') == '85%')
ok("none is empty", progress_label(40, 47, 'none') == '')
ok("0 of 0", progress_label(0, 0, 'percent') == '0%' and progress_label(0, 0, 'count') == '0 of 0')
ok("skipped: no segment", not any(s['name'] == 'Anulowane' for s in bars[0]['segments']))
ok("skipped: no legend entry", not any(s['name'] == 'Anulowane' for s in legend))
ok("option order kept", [s['name'] for s in bars[0]['segments']] == ['Nowe', 'Ofertowanie', 'Zamowione', 'Zrealizowane'])
ok("chip colour", bars[0]['segments'][3]['color'] == '#22aa55')
ok("designer colour wins", build_progress(SINGLE, {'roles': ROLES}, {'Nowe': '#000000'})[1][0]['segments'][0]['color'] == '#000000')

print("\n== Verify step 3 ==")
_g, b2, _l = build_progress(SINGLE, {'roles': {'Anulowane': 'skip'}})
ok("A drops by exactly 40", bars[0]['done'] - b2[0]['done'] == 40)
ok("B unchanged", b2[0]['total'] == bars[0]['total'])
ok("unknown role reads as total", role_of({'X': 'nonsense'}, 'X') == 'total')

print("\n== number status field (T2217): same fixture and numbers as test_chart_progress.cjs ==")
NUM = {
    'categories': ['0', '50', '100', '100.0'], 'categoryKeys': [1, 2, 3, 4],
    'series': [{'name': 'Count', 'key': None, 'axis': 'left', 'data': [5, 3, 700, 72]}],
    'meta': {'grouped': False},
}
NUMP = {'doneValue': 100, 'doneColor': '#00aa00', 'otherColor': '#cccccc'}
_g, nb, _l = build_progress(NUM, NUMP)
ok("100 and 100.0 both read as done: 772 of 780", nb[0]['done'] == 772 and nb[0]['total'] == 780, nb[0])
ok("done segments take the done colour", all(s['color'] == '#00aa00' for s in nb[0]['segments'] if s['role'] == 'done'))
ok("other segments take the other colour", all(s['color'] == '#cccccc' for s in nb[0]['segments'] if s['role'] != 'done'))
ok("no done value: 100, as the empty box of the setup says (T2556)", build_progress(NUM, {})[1][0]['done'] == 772)
ok("an option of a select called 100 is not done by its name", build_progress({**NUM, 'categoryColors': ['#aaaaaa'] * 4}, {})[1][0]['done'] == 0)
ok("no done value, one bar per group: the same", build_progress({'categories': ['A'], 'series': [{'name': '100', 'data': [4]}, {'name': '20', 'data': [6]}], 'meta': {'grouped': True}}, {})[1][0]['done'] == 4)
ok("blank done value matches nothing", role_for(None, '0', '') == 'total' and role_for(None, '0', None) == 'total')
ok("done value 0 is a real threshold", role_for(None, '0', 0) == 'done')
ok("non-numeric name never matches", role_for(None, 'Gotowe', 100) == 'total' and role_for(None, '', 0) == 'total')
ok("explicit role wins", role_for({'100': 'skip'}, '100', 100) == 'skip')
ok("old roles workaround still works", build_progress(NUM, {'roles': {'100': 'done'}})[1][0]['done'] == 700)
ok("a colour picked for one status wins", [s for s in build_progress(NUM, NUMP, {'100': '#111111'})[1][0]['segments'] if s['name'] == '100'][0]['color'] == '#111111')

print("\n== list ==")
LIST = {
    'categories': ['Alfa', 'Beta', 'Gamma'],
    'categoryKeys': [10, 20, 30],
    'series': [
        {'name': 'Nowe', 'key': 1, 'axis': 'left', 'color': '#aaaaaa', 'data': [5, 0, 1]},
        {'name': 'Zrealizowane', 'key': 4, 'axis': 'left', 'color': '#22aa55', 'data': [1, 6, 0]},
        {'name': 'Anulowane', 'key': 5, 'axis': 'left', 'color': '#999999', 'data': [9, 9, 9]},
    ],
    'meta': {'grouped': True},
}
g, bars, legend = build_progress(LIST, {'roles': ROLES})
ok("one bar per category", len(bars) == 3 and g is True)
ok("Alfa 1 of 6", (bars[0]['done'], bars[0]['total']) == (1, 6), bars[0])
ok("Beta 6 of 6", (bars[1]['done'], bars[1]['total']) == (6, 6))
ok("Gamma 0 of 1", (bars[2]['done'], bars[2]['total']) == (0, 1))
ok("done first in a row", bars[0]['segments'][0]['name'] == 'Zrealizowane')
ok("sum of B", sum(b['total'] for b in bars) == 13)
ok("legend sums a series", [l['value'] for l in legend if l['name'] == 'Nowe'] == [6])
_g, r, _l = build_progress(LIST, {'roles': ROLES, 'sort': 'remaining'})
ok('"most left to do" first', [b['label'] for b in r] == ['Alfa', 'Gamma', 'Beta'], [b['label'] for b in r])

print("\n== bar tone (same table as test_chart_progress.cjs) ==")
ok('bar_tone #d0f6dc -> #32d866', bar_tone('#d0f6dc') == '#32d866', bar_tone('#d0f6dc'))
ok('bar_tone #f5f5f5 -> #adadad', bar_tone('#f5f5f5') == '#adadad', bar_tone('#f5f5f5'))
ok('bar_tone #fffbf0 -> #ffbe0a', bar_tone('#fffbf0') == '#ffbe0a', bar_tone('#fffbf0'))
ok('bar_tone #f0f4fc -> #3369d6', bar_tone('#f0f4fc') == '#3369d6', bar_tone('#f0f4fc'))
ok('bar_tone #22aa55 -> #22aa55', bar_tone('#22aa55') == '#22aa55', bar_tone('#22aa55'))

print("\n== markup ==")
html = render_progress(SINGLE, {'progress': {'roles': ROLES, 'label': 'count'}, 'legend': 'bottom'}, 'w1')
ok("label on paper", '40 of 47' in html)
ok("pill ends (clip with rx)", 'clipPath' in html and 'rx=' in html)
ok("one rect per drawn segment + track + clip", html.count('<rect') == 4 + 2, html.count('<rect'))
ok("legend with counts", 'Zrealizowane 40' in html)
ok("legend hidden", 'class="legend"' not in render_progress(SINGLE, {'progress': {'roles': ROLES}, 'legend': 'hidden'}))
ok("percent on paper", '85%' in render_progress(SINGLE, {'progress': {'roles': ROLES, 'label': 'percent'}}))
lst = render_progress(LIST, {'progress': {'roles': ROLES}}, 'w2')
ok("list: a row label per bar", all(c in lst for c in ('Alfa', 'Beta', 'Gamma')))
import re as _re
ok("names and counts are page text, not scaled with the drawing (T2556)",
   all('<text' not in h and '<b>' in _re.sub(r'<svg.*?</svg>', '', h) for h in (html, lst)))
ok("list: 6 of 6 on paper", '6 of 6' in lst)
tiny = render_progress({'categories': ['a', 'b'], 'series': [{'name': 'c', 'data': [1, 999]}], 'meta': {}}, {'progress': {}})
ok("a 1-in-1000 segment keeps a visible width", 'width="6.0"' in tiny, tiny[:300])
ok("empty data does not throw", 'chart' in render_progress({'categories': [], 'series': [], 'meta': {}}, {}))

print("\n== thickness on paper (S5/S6: progress.thickness, not the widget height) ==")
import re
from backend.pdf_progress import THICKNESS, THICKNESS_DEFAULT
_js = open(os.path.join(_ROOT, 'frontend/src/widgets/Chart/progressModel.js'), encoding='utf-8').read()
_m = re.search(r"PROGRESS_THICKNESS\s*=\s*\{([^}]*)\}", _js)
_js_th = {k: int(v) for k, v in re.findall(r"(\w+)\s*:\s*(\d+)", _m.group(1))} if _m else {}
ok("THICKNESS mirrors progressModel.PROGRESS_THICKNESS", _js_th == THICKNESS, (_js_th, THICKNESS))
_jd = re.search(r"PROGRESS_THICKNESS_DEFAULT\s*=\s*'(\w+)'", _js)
ok("default mirrors PROGRESS_THICKNESS_DEFAULT", bool(_jd) and _jd.group(1) == THICKNESS_DEFAULT)
def _track_h(html):
    m = re.search(r'fill="#eef0f3"', html)
    t = re.findall(r'<rect x="[\d.]+" y="[\d.]+" width="[\d.]+" height="([\d.]+)" rx="[\d.]+" fill="#eef0f3"/>', html)
    return [float(h) for h in t] if m else []
for name, px in THICKNESS.items():
    got = _track_h(render_progress(SINGLE, {'progress': {'roles': ROLES, 'thickness': name}}))
    ok("single bar %s = %d px" % (name, px), got == [float(px)], got)
    got = _track_h(render_progress(LIST, {'progress': {'roles': ROLES, 'thickness': name}}, 'w3'))
    ok("list bars %s = %d px each" % (name, px), got and all(h == px for h in got), got)
ok("unset / unknown -> medium", _track_h(render_progress(SINGLE, {'progress': {'thickness': 'huge'}})) == [16.0])
ok("widget height does not drive it", _track_h(render_progress(SINGLE, {'progress': {'thickness': 'thin'}, 'heightPx': 400})) == [8.0])

print("\n== server: X categories in the option order (router_chart._sort_categories) ==")
try:
    from backend.router_chart import _sort_categories, _EMPTY
    seen = ['Zrealizowane', _EMPTY, 'Nowe', 'Zamowione']
    order = {'Nowe': 0, 'Ofertowanie': 1, 'Zamowione': 2, 'Zrealizowane': 3}
    got = _sort_categories(seen, {}, 'options', False, order, 'pl', '')
    ok("options order, (empty) last", got == ['Nowe', 'Zamowione', 'Zrealizowane', _EMPTY], got)
    got = _sort_categories(['b', 'a'], {}, 'options', False, {}, 'pl', '')
    ok("no option order -> label order", got == ['a', 'b'], got)
    got = _sort_categories(['a', 'b'], {'a': 1, 'b': 5}, 'value', True, {}, 'pl', '')
    ok("value order unchanged", got == ['b', 'a'], got)
except ImportError as e:   # the router needs fastapi; the paper half above does not
    print("SKIP  server sort (%s)" % e)

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
