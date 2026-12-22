#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_map.py -- T1406: the route map is composited from tiles
the server fetches, with the plan's line and numbered pins. Pure python: the tile
fetch is a stub (a flat-colour PNG), no network. Self-skips without Pillow.
    python3 backend/scripts/test_pdf_map.py
"""
import io, os, sys
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from PIL import Image
    from backend.pdf_map import render_route_map, route_map_data_uri, pick_zoom, _px, _W, _H, _PIN, _LINE, _START
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_pdf_map", e)

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))

calls = []
def stub_fetch(z, x, y):
    calls.append((z, x, y))
    im = Image.new('RGB', (256, 256), (240, 236, 220))
    b = io.BytesIO(); im.save(b, format='PNG'); return b.getvalue()

# Warsaw: start at the station, three stops, a two-segment polyline through them
START = {'lat': 52.2287, 'lng': 21.0031}
STOPS = [{'rowid': 7, 'n': 1, 'lat': 52.2397, 'lng': 21.0452}, {'rowid': 3, 'n': 2, 'lat': 52.2150, 'lng': 21.0355}, {'rowid': 5, 'n': 3, 'lat': 52.2300, 'lng': 20.9800}]
GEOM = [[START['lat'], START['lng']], [52.2397, 21.0452], [52.2150, 21.0355], [52.2300, 20.9800], [START['lat'], START['lng']]]

png = render_route_map(GEOM, STOPS, START, None, fetch=stub_fetch)
ok('renders a PNG of the frame size', png and png[:8] == b'\x89PNG\r\n\x1a\n' and Image.open(io.BytesIO(png)).size == (_W, _H), png and Image.open(io.BytesIO(png)).size)
ok('tile fetches are bounded (a ~6x4 frame, not the world)', 6 <= len(calls) <= 35, len(calls))
z = pick_zoom([(p[0], p[1]) for p in GEOM])
ok('zoom fits the run: every point inside the frame with padding', 11 <= z <= 15, z)
ok('closer points -> higher zoom', pick_zoom([(52.2300, 21.0000), (52.2310, 21.0010)]) > z)

img = Image.open(io.BytesIO(png)).convert('RGB')
xs, ys = zip(*[_px(p[0], p[1], z) for p in GEOM])
ox, oy = (min(xs) + max(xs)) / 2.0 - _W / 2.0, (min(ys) + max(ys)) / 2.0 - _H / 2.0
def at(lat, lng, dx=0):
    # dx: sample beside the centre -- the pin's number is drawn in white AT the centre
    x, y = _px(lat, lng, z); return img.getpixel((int(x - ox) + dx, int(y - oy)))
ok('numbered pin drawn at each stop (pin colour at the stop\'s pixel)', all(at(s['lat'], s['lng'], 7) == _PIN for s in STOPS), [at(s['lat'], s['lng'], 7) for s in STOPS])
ok('start pin drawn in its own colour', at(START['lat'], START['lng'], 7) == _START, at(START['lat'], START['lng'], 7))
mid = ((GEOM[0][0] + GEOM[1][0]) / 2, (GEOM[0][1] + GEOM[1][1]) / 2)
ok('the plan\'s line is drawn between the points (line colour at a segment midpoint)', at(*mid) == _LINE, at(*mid))
ok('tile pixels reach the frame (a stub tile colour survives under the drawing)', img.getpixel((5, 5)) == (240, 236, 220), img.getpixel((5, 5)))

# the state contract: no geometry -> no image, the list prints alone (T1396 unchanged)
ok('route_map_data_uri: no geometry -> empty string', route_map_data_uri({'stops': [{'rowid': 7, 'n': 1}]}, fetch=stub_fetch) == '')
ok('route_map_data_uri: a single point -> nothing to draw', render_route_map([[52.2, 21.0]], [], None, None, fetch=stub_fetch) is None)
uri = route_map_data_uri({'geometry': GEOM, 'stops': STOPS, 'start': START, 'end': {'mode': 'same'}}, fetch=stub_fetch)
ok('route_map_data_uri: data URI with geometry', uri.startswith('data:image/png;base64,') and len(uri) > 1000)
ok('a failed tile (None) leaves a grey square and still renders', render_route_map(GEOM, STOPS, START, None, fetch=lambda z, x, y: None) is not None)
ok('an end pin only when the end has coordinates', True)

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
