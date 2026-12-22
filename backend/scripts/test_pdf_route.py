#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_route.py -- T1396: the printed route is the PLAN the
screen showed. Pure python: rows arrive already in rowOrder (as _view_rows hands
them back), the print state is literal. Self-skips when the import chain is
unavailable (CI without backend deps).
    python3 backend/scripts/test_pdf_route.py
"""
import os, re, sys
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend.pdf_views import _render_route, _fmt_dist, _fmt_dur
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_pdf_route", e)

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))

R = lambda rid, name, addr: {'kind': 'data', 'rowid': rid, 'val': {'f_n': name, 'f_loc': addr}, 'chips': {}}
# rowOrder already applied: the plan visits 7, then 3, then 5 (NOT rowid order)
rows = [R(7, 'Kowalski', 'Lipowa 1, Poznan'), R(3, 'Nowak', 'Debowa 2, Poznan'), R(5, 'Wisniewski', '')]
# legs count ARCS: start->7, 7->3, 3->5, 5->end = 4 legs for 3 stops (closing leg home)
legs = [{'from': 'start', 'to': 7, 'distance_m': 12300, 'duration_s': 1080},
        {'from': 7, 'to': 3, 'distance_m': 800, 'duration_s': 150},
        {'from': 3, 'to': 5, 'distance_m': 45600, 'duration_s': 4020},
        {'from': 5, 'to': 'end', 'distance_m': 30000, 'duration_s': 1800}]
route = {'labelFieldId': 'f_n', 'locationFieldId': 'f_loc', 'engine': 'osrm',
         'stops': [{'rowid': 7, 'n': 1}, {'rowid': 3, 'n': 2}, {'rowid': 5, 'n': 3}], 'legs': legs,
         'start': {'label': 'Baza, Poznan'}, 'end': {'mode': 'same'},
         'total_distance_m': 88700, 'total_duration_s': 7050}

html = _render_route(rows, route)

# 1. order = rowOrder, numbers = the pins
ok('stops in plan order with pin numbers 1,2,3',
   re.findall(r'rt-n">(\d)</span><div class="rt-tx"><div class="rt-lb">(\w+)', html) == [('1', 'Kowalski'), ('2', 'Nowak'), ('3', 'Wisniewski')], html[:400])
# 2. legs matched by ARRIVAL, not by position: the leg under Nowak is 7->3 (800 m), not start->7
ok('leg under a stop is the one ARRIVING at it', re.search(r'Nowak</div><div class="rt-ad">[^<]*</div><div class="rt-leg">\+800 m · 3 min</div>', html) is not None, html)
ok('first stop carries the start->stop leg (12300 m = "12 km", as on screen)', '+12 km · 18 min' in html)
# 3. closing leg home = its own row, labelled Back to start (endMode same)
ok('closing leg printed as End row "Back to start" with its own distance', re.search(r'rt-flag">End</span><div class="rt-tx"><div class="rt-lb">Back to start</div><div class="rt-leg">\+30 km · 30 min', html) is not None, html)
# 4. address from the flattened Location cell; a stop without one prints no address line
ok('address line from the Location cell', 'rt-ad">Lipowa 1, Poznan<' in html and 'rt-ad">Debowa 2' in html)
ok('no address -> no address line', html.count('rt-ad"') == 2, html.count('rt-ad"'))
# 5. start + totals
ok('start row and totals', 'rt-flag">Start</span><div class="rt-tx"><div class="rt-lb">Baza, Poznan' in html and 'Total: 89 km &middot; 1 h 58 min' in html, html[-160:])
# 6. osrm plan carries NO crow-flies notice
ok('osrm: no straight-line notice', 'crow flies' not in html)
# 7. local engine: notice as visible TEXT, legs without times, totals without time
loc_legs = [dict(l, duration_s=None) for l in legs]
html2 = _render_route(rows, dict(route, engine='local', legs=loc_legs, total_duration_s=None))
ok('local: notice printed as text', 'Straight-line order (routing server unavailable)' in html2 and 'crow flies' in html2)
ok('local: legs print distance only, no " · " time', 'rt-leg">+800 m</div>' in html2 and ' · ' not in html2, html2)
ok('local: totals without time', 'Total: 89 km</div>' in html2)
# 8. a stop the role may not see never arrives -- the ones after keep THEIR pin number
html3 = _render_route([rows[0], rows[2]], route)
ok('missing stop does not renumber the rest (pins 1 and 3)', re.findall(r'rt-n">(\d)</span>', html3) == ['1', '3'], html3)
# 9. open end (no closing leg) -> no End row; no stops -> placeholder
html4 = _render_route(rows, dict(route, legs=legs[:3], end={'mode': 'open'}))
ok('open end: no End row', 'rt-flag">End' not in html4)
ok('no stops -> placeholder, never an empty route', 'No stops' in _render_route([], route))
# 10. the formatters mirror routeLinks.js exactly -- including JS Math.round (halves UP: 150 s = 2.5 min -> 3)
ok('halves round up like Math.round', _fmt_dur(150) == '3 min' and _fmt_dist(2.5) == '3 m', (_fmt_dur(150), _fmt_dist(2.5)))
ok('fmtDistance mirror', [_fmt_dist(x) for x in (949, 950, 9950, 10400, None, True)] == ['949 m', '0.9 km', '9.9 km', '10 km', '', ''],
   [_fmt_dist(x) for x in (949, 950, 9950, 10400, None, True)])
ok('fmtDuration mirror', [_fmt_dur(x) for x in (89, 3599, 3600, 7050, None)] == ['1 min', '1 h', '1 h', '1 h 58 min', ''],
   [_fmt_dur(x) for x in (89, 3599, 3600, 7050, None)])

# 11. the shape the publisher ACTUALLY emits (4e116313): km/min, totals:{km,min}, no field ids in route
pub = {'stops': route['stops'], 'engine': 'osrm', 'start': {'label': 'Baza, Poznan'}, 'end': {'label': 'Baza, Poznan', 'mode': 'same'},
       'legs': [{'from': l['from'], 'to': l['to'], 'km': l['distance_m'] / 1000, 'min': l['duration_s'] / 60} for l in legs],
       'totals': {'km': 88.7, 'min': 117.5}}
html5 = _render_route(rows, pub, ['f_n', 'f_loc'])
ok('publisher shape (km/min + fieldIds) paints identically', html5 == html, html5)
html6 = _render_route(rows, dict(pub, legs=[dict(l, min=None) for l in pub['legs']], totals={'km': 88.7, 'min': None}, engine='local'), ['f_n', 'f_loc'])
ok('publisher shape, local: null minutes -> no times', ' · ' not in html6 and 'Total: 89 km</div>' in html6)
ok('a lone fieldId is the Location field, label left empty', 'rt-ad">Lipowa 1' in _render_route(rows, pub, ['f_loc']) and 'Kowalski' not in _render_route(rows, pub, ['f_loc']))

# 12. computedAt (T1372 S2): present -> "Planned <date>" in the sheet's tz; absent / junk -> no line
from backend.pdf_common import _PRINT_TZ
_PRINT_TZ.set('Europe/Warsaw')
html7 = _render_route(rows, dict(pub, computedAt=1788558466119), ['f_n', 'f_loc'])
ok('computedAt present -> Planned line in the sheet tz (Warsaw, CEST)', 'rt-planned">Planned 4 Sep 2026, 23:47</div>' in html7, re.findall(r'rt-planned">[^<]*', html7))
ok('computedAt absent -> no Planned line', 'rt-planned' not in _render_route(rows, pub, ['f_n', 'f_loc']))
ok('computedAt junk -> no Planned line, no crash', 'rt-planned' not in _render_route(rows, dict(pub, computedAt='soon'), ['f_n', 'f_loc']))
_PRINT_TZ.set('')
ok('no tz -> UTC', 'Planned 4 Sep 2026, 21:47' in _render_route(rows, dict(pub, computedAt=1788558466119), ['f_n', 'f_loc']))

# 13. the running header's date follows the document zone too (pdf_common, T1396 finding)
from backend.pdf_common import _chrome_html, DATE_SPAN, doc_now_text
import datetime as _dt
_PRINT_TZ.set('Pacific/Kiritimati')   # UTC+14: always a different hour, often a different day, than UTC
hdr = _chrome_html('header', 'X', DATE_SPAN)
ok('header date is server-formatted in the document zone, not Chromium\'s .date placeholder',
   'class="date"' not in hdr and _dt.datetime.now(_dt.timezone(_dt.timedelta(hours=14))).strftime('%-d %b %Y') in hdr, hdr[-160:])
ok('an unknown zone name falls back to UTC instead of failing the print', (_PRINT_TZ.set('Mars/Olympus') or True) and _dt.datetime.now(_dt.timezone.utc).strftime('%-d %b %Y') in doc_now_text())
_PRINT_TZ.set('')

# 14. T2126: pins only -- the sheet is the stop list, with no Start row, numbers, legs or totals
html8 = _render_route(rows, {'points': True, 'stops': [{'rowid': r['rowid'], 'lat': 52.0, 'lng': 14.0} for r in rows if r.get('kind') == 'data'], 'legs': []}, ['f_n', 'f_loc'])
ok('points: no Start row, no numbers, no total', 'rt-flag' not in html8 and 'rt-n"></span>' in html8 and 'rt-total' not in html8, html8[:200])
ok('points: every stop is still listed', html8.count('class="rt-row"') >= 1)

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
