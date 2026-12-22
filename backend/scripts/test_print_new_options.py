#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_print_new_options.py -- T2151 (audit S-28 b, c, d). check_print_parity
counts TYPES, so three options reached the screen and stopped there: a calendar's special
days, the colours and the legend of a route map's pins, the multi-select's display modes.
This asserts the paper for each, including the path with no configuration, which must print
what it printed before.
    python3 backend/scripts/test_print_new_options.py
"""
import io
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from fastapi import HTTPException
    from PIL import Image
    from backend import pdf_common as C
    from backend import pdf_map as M
    from backend import pdf_route as R
    from backend import pdf_special_days as S
    from backend import pdf_views as V
    from backend.pdf_select_modes import multi_select_html
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_print_new_options", e)

fails = 0
def ok(name, cond, extra=None):
    global fails
    print(('PASS  ' if cond else 'FAIL  ') + name + ('' if cond or extra is None else '  => %r' % (extra,)))
    fails += 0 if cond else 1

# ---- special days ------------------------------------------------------------------
rows = [{'D': '2026-11-11', 'E': None, 'L': 'Holiday'},
        {'D': '2026-11-20', 'E': '2026-11-22', 'L': 'Closed'},
        {'D': '2026-11-11', 'E': None, 'L': 'Inventory'},
        {'D': 'not a date', 'E': None, 'L': 'x'},
        {'D': '2026-12-25', 'E': None, 'L': 'Outside'}]
marks = S.build_marks(rows, 'D', 'E', 'L', '2026-11-01', '2026-11-30')
ok('two marks on one day keep both labels, in row order', marks['2026-11-11'] == ['Holiday', 'Inventory'], marks)
ok('a span marks every day it crosses', all(marks.get('2026-11-%d' % d) == ['Closed'] for d in (20, 21, 22)), marks)
ok('outside the printed window: nothing', '2026-12-25' not in marks, marks)
ok('an unreadable date is skipped', not any('x' in v for v in marks.values()), marks)

cal = {'dateFieldId': 'field_1', 'titleFieldId': 'field_2', 'cursor': {'y': 2026, 'm': 10}}
row = {'kind': 'data', 'rowid': 1, 'val': {'field_1': '2026-11-03', 'field_2': 'Delivery'}, 'chips': {}}
special = lambda a, b: ({'2026-11-11': ['Holiday <b>'], '2026-11-12': ['']}, '#ef4444')
colors_on = C._REFLECT_COLORS.set(True)
plain = V._render_calendar([row], cal)
marked = V._render_calendar([row], cal, special=special)
ok('no special days: the sheet is what it was', 'color-mix' not in plain and 'cal-s' not in plain)
ok('a special day is the cell background', 'background:color-mix(in srgb,#ef4444 16%,#ffffff)' in marked, marked[:300])
ok('its label prints, escaped', 'Holiday &lt;b&gt;' in marked, marked[:300])
ok('a day with no label is still tinted', marked.count('color-mix') == 2, marked.count('color-mix'))
ok('a special day is not an event', marked.count('class="cal-e') == plain.count('class="cal-e'))
token = C._REFLECT_COLORS.set(False)
try:
    bw = V._render_calendar([row], cal, special=special)
finally:
    C._REFLECT_COLORS.reset(token)
ok('Colors off: the label stays, the tint goes', 'color-mix' not in bw and 'Holiday' in bw)
strip = dict(cal, scale='week', days=['2026-11-%02d' % d for d in range(9, 16)])
s_html = V._render_calendar([row], strip, special=special)
ok('the day strip draws them too', 'color-mix' in s_html and 'Holiday' in s_html, s_html[:300])
C._REFLECT_COLORS.reset(colors_on)

real_get, real_fm = S.get_table_data, S._field_map
class Resp:
    body = '{"list":[{"Date":"2026-11-02","Name":"Off"}]}'
seen = {}
def fake_get(**kw):
    seen.update(kw)
    return Resp()
S.get_table_data, S._field_map = fake_get, (lambda _t: {1: ('Date', 'date'), 2: ('Name', 'text')})
S.require_table_in_tenant = lambda *_a: None      # T2493: the tenant check now runs first; test_pdf_state_scope covers it
try:
    cfg = {'tableId': '9', 'dateFieldId': 'field_1', 'labelFieldId': 'field_2', 'color': 'var(--danger);x:y'}
    m, col = S.special_day_marks(cfg, '2026-11-01', '2026-11-30', {'tenant_id': 't'}, 'p', 'w')
    ok('the marks come through the widget context', seen.get('pageId') == 'p' and seen.get('widgetId') == 'w', seen)
    ok('only the columns it reads', seen.get('fields') == 'field_1,field_2', seen.get('fields'))
    ok('marks resolved', m == {'2026-11-02': ['Off']}, m)
    ok('a colour that is not a hex never reaches a style attribute', col == S.DEFAULT_COLOR, col)
    def refuse(**kw):
        raise HTTPException(status_code=403, detail='no')
    S.get_table_data = refuse
    ok('a role that cannot read the table gets no marks, and still a sheet',
       S.special_day_marks(cfg, '2026-11-01', '2026-11-30', {}, 'p', 'w')[0] == {})
    def boom(**kw):
        raise HTTPException(status_code=500, detail='db')
    S.get_table_data = boom
    try:
        S.special_day_marks(cfg, '2026-11-01', '2026-11-30', {}, 'p', 'w')
        ok('a server fault is not dressed up as an empty calendar', False)
    except HTTPException:
        ok('a server fault is not dressed up as an empty calendar', True)
    S.get_table_data = fake_get
    ok('a field that is gone: no marks', S.special_day_marks({'tableId': 9, 'dateFieldId': 'field_99'}, 'a', 'b', {}, 'p', 'w')[0] == {})
finally:
    S.get_table_data, S._field_map = real_get, real_fm

# ---- pins ----------------------------------------------------------------------------
stops = [{'lat': 52.0, 'lng': 14.0, 'n': 1, 'fill': '#dc2626', 'ring': '#0000ff', 'ink': '#ffffff'},
         {'lat': 52.5, 'lng': 15.0, 'n': 2},
         {'lat': 52.2, 'lng': 14.5, 'n': 3, 'fill': 'var(--accent)'}]
png = M.render_route_map(None, stops, fetch=lambda z, x, y: None)
img = Image.open(io.BytesIO(png)).convert('RGB')
pixels = {c for _n, c in img.getcolors(1 << 24)}
ok('a pin wears its fill', (220, 38, 38) in pixels)
ok('and its outline', (0, 0, 255) in pixels)
ok('a stop with no colour keeps the default pin', M._PIN in pixels)
ok('a colour PIL cannot read costs the pin, not the map', M._rgb('var(--accent)') is None)
ok('_rgb reads a hex', M._rgb('#102030') == (16, 32, 48))

legend = [{'kind': 'fill', 'title': 'Status', 'opts': [{'title': 'Late <1>', 'color': '#dc2626'}, {'title': 'Bad', 'color': 'red;x:y'}]},
          {'kind': 'ring', 'title': 'Driver', 'opts': [{'title': 'Ann', 'color': '#0000ff'}]}]
lh = R._legend_html(legend)
ok('the legend names both channels', 'Pin colour: Status' in lh and 'Pin outline: Driver' in lh, lh)
ok('it escapes titles', 'Late &lt;1&gt;' in lh, lh)
ok('a colour that is not a hex never reaches a style', 'red;x:y' not in lh and 'Bad' not in lh, lh)
ok('a ring is drawn as a ring', 'border:2px solid #0000ff' in lh, lh)
one = R._legend_html(legend[:1])
ok('one channel is simply "Pin colour"', 'Pin colour: Status' in one and 'Pin outline' not in one)
ok('no legend, no markup', R._legend_html(None) == '' and R._legend_html([]) == '')

rt_rows = [{'kind': 'data', 'rowid': 7, 'val': {'f1': 'Stop'}, 'chips': {}}]
rt = R._render_route(rt_rows, {'points': True, 'stops': [{'rowid': 7, 'fill': '#dc2626'}, {'rowid': 8, 'fill': 'x;y:z'}], 'legs': [], 'legend': legend}, ['f1', 'f2'])
ok('the stop list dot matches its pin', 'class="rt-n" style="background:#dc2626"' in rt, rt[:400])
ok('and the sheet carries the legend', 'Pin colour: Status' in rt)

# ---- multi-select modes -----------------------------------------------------------------
chips = [('A', '#111111', '#ffffff'), ('C', '#333333', '#ffffff')]
options = {'A': 'red', 'B': 'blue', 'C': 'green'}
ok('dropdown inline: the default drawing', multi_select_html(chips, options, {}) is None)
ok('dropdown explicitly: the default drawing', multi_select_html(chips, options, {'selectMode': 'dropdown'}) is None)
lst = multi_select_html(chips, options, {'selectMode': 'list'})
ok('list: every option, the selected ones ticked',
   lst.count('&#9745;') == 2 and lst.count('&#9744;') == 1 and all(t in lst for t in 'ABC'), lst)
ch = multi_select_html(chips, options, {'selectMode': 'chips'})
ok('chips: selected in colour, the rest muted', ch.count('background:#111111') == 1 and ch.count('background:none') == 1, ch)
ok('stacked: one under another', multi_select_html(chips, options, {'valueLayout': 'stacked'}).count('<div>') == 2)
ok('list with no known options falls back to the chips', multi_select_html(chips, {}, {'selectMode': 'list'}) is None)

print('\n%s' % ('%d failed' % fails if fails else 'all passed'))
sys.exit(1 if fails else 0)
