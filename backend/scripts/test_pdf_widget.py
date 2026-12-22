#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_widget.py -- T1415: the per-type dispatch moved out of
pdf_render.py behaves exactly as the old _render_widget did. Painters are stubbed on
pdf_widget -- T1481: it imports them at module scope (pdf_views, pdf_chart, pdf_stat,
pdf_pivot, pdf_images) instead of reaching back into the hub inside the function, so
the module that DISPATCHES is the seam. Patching the hub's attributes would now bind
names nobody reads and every assertion below would pass without testing anything.
Self-skips when the import chain is unavailable.
    python3 backend/scripts/test_pdf_widget.py
"""
import os, sys
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    import backend.pdf_render as R
    import backend.pdf_widget as W
    import backend.pdf_instruments as I
    from backend.pdf_widget import render_widget
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_pdf_widget", e)

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))

calls = []
def stub(name):
    def f(*a, **k):
        calls.append(name); return '<%s/>' % name
    return f
for n in ('_render_view', '_render_chart', '_render_pivot', '_render_stat', '_render_image'):
    setattr(W, n, stub(n))          # T1481: on the DISPATCHER, which is where render_widget reads them
I.render_instrument = stub('instrument')
W.render_instrument = I.render_instrument          # the module bound the name at import; rebind for the stub
W._render_text = stub('text')
Wd = lambda wid, t, **c: {'id': wid, 'type': t, 'config': c}
# T2493: a state is painted only as a view the widget has, so the routing cases use a widget with all of them.
Wall = {'id': 'w', 'type': 'data', 'config': {},
        'views': [{'viewId': t, 'type': t} for t in ('table', 'chart', 'scheduler', 'matrix', 'tree', 'timer')]}

# 1. the hub's old name still answers, through the new module
ok('pdf_render._render_widget delegates to pdf_widget.render_widget', R._render_widget(Wd('w', 'text'), {}, None, 'p') == '<text/>')
# 2. beta gate answers BEFORE the type dispatch, for a view AND an instrument, with its own wording
b = render_widget(Wd('w', 'map'), {'w': {'kind': 'beta', 'label': 'Route map'}}, None, 'p'); calls.clear()
bi = render_widget(Wd('w', 'timer'), {'w': {'kind': 'beta', 'label': 'Timer'}}, None, 'p')
ok('beta: a view prints the beta placeholder, not the no-state one', 'is in beta' in b and 'was not open' not in b and 'no route' not in b, b)
ok('beta: an instrument prints the same beta placeholder and never reaches its painter', 'is in beta' in bi and calls == [], (bi, calls))
# 3. the two no-state messages stay distinct
m = render_widget(Wd('w', 'map'), {}, None, 'p'); d = render_widget(Wd('w', 'data'), {}, None, 'p')
ok('map without state: "no route was planned", not the generic view message', 'no route was planned' in m and 'was not open' not in m, m)
ok('data widget without state: the generic view message', 'was not open' in d, d)
# 4. a chart-shaped state inside a data widget goes to the chart painter, not the view painter
calls.clear(); render_widget(Wall, {'w': {'kind': 'chart'}}, None, 'p'); c1 = list(calls)
calls.clear(); render_widget(Wall, {'w': {'viewType': 'chart'}}, None, 'p'); c2 = list(calls)
ok('data widget with kind=chart -> _render_chart', c1 == ['_render_chart'], c1)
ok('data widget with viewType=chart -> _render_chart', c2 == ['_render_chart'], c2)
calls.clear(); out = render_widget(Wd('w', 'tree'), {'w': {'kind': 'view', 'viewType': 'tree'}}, None, 'p')
ok('a view state -> _render_view (with the ctx line prefix)', calls == ['_render_view'] and out.endswith('<_render_view/>'), (calls, out))
# 5. standalone pivot / chart / stat: their own no-state messages and painters
ok('pivot no state', 'pivot state unavailable' in render_widget(Wd('w', 'pivot'), {}, None, 'p'))
calls.clear(); render_widget(Wd('w', 'pivot'), {'w': {'viewType': 'pivot'}}, None, 'p'); ok('pivot -> _render_pivot', calls == ['_render_pivot'], calls)
ok('chart no state', 'chart state unavailable' in render_widget(Wd('w', 'chart'), {}, None, 'p'))
ok('stat no state', 'tile state unavailable' in render_widget(Wd('w', 'stat'), {}, None, 'p'))
calls.clear(); render_widget(Wd('w', 'stat'), {'w': {'x': 1}}, None, 'p'); ok('stat -> _render_stat', calls == ['_render_stat'], calls)
# 6. text / image / everything else
calls.clear(); render_widget(Wd('w', 'image'), {}, None, 'p'); ok('image -> _render_image', calls == ['_render_image'], calls)
calls.clear(); render_widget(Wd('w', 'wizard'), {'w': {'kind': 'wizard'}}, None, 'p'); ok('unknown/instrument type -> render_instrument', calls == ['instrument'], calls)
ok('type is case-insensitive', render_widget(Wd('w', 'TEXT'), {}, None, 'p') == '<text/>')
# 7. T1373 S2: a DATA widget whose active view is an instrument-backed view type prints through the registry
calls.clear(); render_widget(Wall, {'w': {'kind': 'scheduler', 'scheduler': {}}}, None, 'p')
ok('data widget with a scheduler-kind state -> render_instrument, not the view path', calls == ['instrument'], calls)
calls.clear(); render_widget(Wall, {'w': {'kind': 'matrix', 'matrix': {}}}, None, 'p')
ok('data widget with a matrix-kind state -> render_instrument (T1373 S3)', calls == ['instrument'], calls)
calls.clear(); render_widget(Wall, {'w': {'kind': 'view', 'viewType': 'tree'}}, None, 'p')
ok('data widget with a view-kind state still takes the view path', calls == ['_render_view'], calls)

# 8. T1373 S4: with NO state, the wording follows the widget's DEFAULT VIEW TYPE, not its
# widget type -- once instruments are also view types, 'data' alone no longer says what the
# reader was looking at, and the generic sentence names the wrong culprit (the T1414 class).
Wv = lambda wid, vt: {'id': wid, 'type': 'data', 'config': {}, 'views': [{'type': vt}]}
calls.clear()
m_view = render_widget(Wv('w', 'route'), {}, None, 'p')
ok('route map AS A VIEW, no state: the map\'s own wording, not the generic one',
   'no route was planned' in m_view and 'was not open' not in m_view, m_view)
ok('...and it does not reach the instrument registry', calls == [], calls)
calls.clear(); render_widget(Wv('w', 'scheduler'), {}, None, 'p')
ok('scheduler AS A VIEW, no state: the registry answers with its own no_state', calls == ['instrument'], calls)
calls.clear(); render_widget(Wv('w', 'matrix'), {}, None, 'p')
ok('matrix AS A VIEW, no state: the registry answers too', calls == ['instrument'], calls)
calls.clear()
t_view = render_widget(Wv('w', 'table'), {}, None, 'p')
ok('a plain table view, no state: still the generic message', 'was not open' in t_view and calls == [], (t_view, calls))
# the default view can also come from the flat config, for a widget with no views[] yet
r_flat = render_widget(Wd('w', 'data', _initViewType='route'), {}, None, 'p')
ok('_initViewType is read when views[] is absent', 'no route was planned' in r_flat, r_flat)
# and a STANDALONE map keeps the behaviour it had before S4
ok('standalone map widget unchanged', 'no route was planned' in render_widget(Wd('w', 'map'), {}, None, 'p'))

# T1444: the dispatcher asks the STATE what it is, not the widget's type.
# A data widget whose active view is an instrument publishes that in its state
# (Timer already does: kind 'view', viewType 'timer'), and routing on the widget
# type meant such a view fell through to the table renderer -- KL-700's shape,
# one step away the moment timer joins the view types.
calls.clear()
r_inst = render_widget(Wall, {'w': {'kind': 'timer', 'entries': []}}, None, 'p')
ok('a data widget whose STATE names an instrument goes to the instrument painter',
   'instrument' in calls and '_render_view' not in calls, str(calls) + ' -> ' + r_inst)
calls.clear()
r_vt = render_widget(Wall, {'w': {'kind': 'view', 'viewType': 'timer'}}, None, 'p')
ok('...and viewType answers the same question when kind does not',
   'instrument' in calls and '_render_view' not in calls, str(calls) + ' -> ' + r_vt)
calls.clear()
r_tab = render_widget(Wall, {'w': {'kind': 'view', 'viewType': 'table'}}, None, 'p')
ok('an ordinary view still goes to the view renderer',
   '_render_view' in calls and 'instrument' not in calls, str(calls))

# T1444: the placeholder names the DEFAULT view, not views[0]. A Table added
# after a Scheduler and made default used to make the sentence name the wrong one.
w_def = {'id': 'w', 'type': 'data', 'config': {},
         'views': [{'viewId': 'v1', 'type': 'scheduler'}, {'viewId': 'v2', 'type': 'route'}],
         'viewAccess': {'defaultViewId': 'v2'}}
ok('with no state, the placeholder names the DEFAULT view, not the first',
   'no route was planned' in render_widget(w_def, {}, None, 'p'),
   render_widget(w_def, {}, None, 'p'))

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
