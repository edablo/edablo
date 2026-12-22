#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_map_satellite.py -- T2282 part 2: the printed route map
on Google satellite imagery. Offline: Google is a fake, no key, no network.

What it pins down:
  1. route.base satellite/hybrid -> the imagery provider's tiles are used, OSM's
     fetch is never called; any other base (or none) -> OSM, as before;
  2. no provider (no key / brake) -> the sheet still has a map, on OSM;
  3. satellite zoom may go past OSM's 17, but never past Google's ceiling for the
     printed frame (viewport maxZoom);
  4. attribution: the official Google Maps logo bottom left, Google's copyright
     line bottom right -- not the OSM credit;
  5. satellite_imagery(): off without a key or for an unknown variant, the daily
     brake, the per-sheet request cap (hole fills charged), a Google failure is a
     grey tile and never an exception, and nothing is written to the tile cache.
    python3 backend/scripts/test_pdf_map_satellite.py
"""
import io
import os
import sys
import tempfile

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from PIL import Image
    from backend import pdf_map as P
    from backend import router_map_tiles as MT
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_pdf_map_satellite", e)

passed = failed = 0


def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond)
    failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))


def png(rgb):
    b = io.BytesIO()
    Image.new('RGB', (256, 256), rgb).save(b, format='PNG')
    return b.getvalue()


SAT = (30, 70, 40)       # dark green "imagery"
OSM = (240, 236, 220)    # OSM paper colour
osm_calls, sat_calls, vp_calls = [], [], []


def osm_fetch(z, x, y):
    osm_calls.append((z, x, y))
    return png(OSM)


def make_imagery(max_zoom_here=None, copyright='Imagery ©2026 Airbus'):
    def fetch(z, x, y):
        sat_calls.append((z, x, y))
        return png(SAT)

    def viewport(z, n, s, e, w):
        vp_calls.append((z, n, s, e, w))
        return {'copyright': copyright, 'maxZoom': max_zoom_here}
    return {'fetch': fetch, 'viewport': viewport, 'max_zoom': P._SAT_MAX_ZOOM}


def reset():
    osm_calls.clear()
    sat_calls.clear()
    vp_calls.clear()


# A small route: three graves in one cemetery (Frankfurt (Oder) Hauptfriedhof),
# a few dozen metres apart -- small enough that zoom is decided by the ceiling.
route = {
    'geometry': [[52.32800, 14.52990], [52.32820, 14.53010], [52.32840, 14.53030]],
    'stops': [{'lat': 52.32800, 'lng': 14.52990, 'n': 1},
              {'lat': 52.32840, 'lng': 14.53030, 'n': 2}],
}
pts = [tuple(p) for p in route['geometry']]

print('[1] base selects the tile source')
for base in ('satellite', 'hybrid'):
    reset()
    seen = []
    uri = P.route_map_data_uri(dict(route, base=base), fetch=osm_fetch,
                               imagery_for=lambda b: (seen.append(b), make_imagery())[1])
    ok(base + ': provider asked for this variant', seen == [base], seen)
    ok(base + ': imagery tiles used, OSM never fetched', sat_calls and not osm_calls, (len(sat_calls), len(osm_calls)))
    ok(base + ': an image came out', uri.startswith('data:image/png;base64,'))
for base in (None, 'map', 'bogus', 7):
    reset()
    asked = []
    r = dict(route) if base is None else dict(route, base=base)
    P.route_map_data_uri(r, fetch=osm_fetch, imagery_for=lambda b: asked.append(b))
    ok('base=%r: OSM, provider not even asked' % (base,), osm_calls and not sat_calls and not asked)

print('[2] no provider (no key, brake) -> OSM, still a map')
reset()
uri = P.route_map_data_uri(dict(route, base='satellite'), fetch=osm_fetch, imagery_for=lambda b: None)
ok('falls back to OSM tiles', osm_calls and not sat_calls)
ok('the sheet still has a map', uri.startswith('data:image/png;base64,'))

print('[3] zoom')
osm_z = P.pick_zoom(pts)
ok('OSM stops at its own ceiling (17)', osm_z == P._MAX_ZOOM, osm_z)
reset()
P.render_route_map(route['geometry'], route['stops'], fetch=osm_fetch, imagery=make_imagery())
zs = {c[0] for c in sat_calls}
ok('satellite goes deeper than OSM (19)', zs == {P._SAT_MAX_ZOOM}, zs)
ok('tile count per sheet bounded by the frame (<= 5x4)', len(sat_calls) <= 20, len(sat_calls))
reset()
P.render_route_map(route['geometry'], route['stops'], fetch=osm_fetch, imagery=make_imagery(max_zoom_here=18))
zs = {c[0] for c in sat_calls}
ok("Google's ceiling for the frame wins (18)", zs == {18}, zs)
ok('copyright asked again at the zoom actually printed', [c[0] for c in vp_calls] == [19, 18], [c[0] for c in vp_calls])
n_, s_, e_, w_ = vp_calls[-1][1:]
ok('viewport bounds are a real box around the route', s_ < 52.328 < 52.3284 < n_ and w_ < 14.5299 < 14.5303 < e_, vp_calls[-1])

print('[4] attribution on the image')


def render(imagery):
    b = P.render_route_map(route['geometry'], route['stops'], fetch=osm_fetch, imagery=imagery)
    return Image.open(io.BytesIO(b)).convert('RGB')


sat_img = render(make_imagery())
W, H = sat_img.size
logo = Image.open(P._GOOGLE_LOGO).convert('RGBA')
lw = round(logo.width * P._LOGO_H / logo.height)
box = sat_img.crop((10, H - P._LOGO_H - 5, 10 + lw, H - 5))
colours = box.getcolors(100000) or []
ok('logo pasted bottom left (pixels other than the imagery there)',
   sum(c for c, rgb in colours if rgb != SAT) > lw * P._LOGO_H * 0.2, len(colours))
ok('logo keeps its aspect ratio (official 105x22)', abs(lw / P._LOGO_H - 105 / 22) < 0.05, lw)
ok('logo has clear space: 10 px left of it is imagery', sat_img.getpixel((4, H - 15)) == SAT, sat_img.getpixel((4, H - 15)))
ok('copyright box bottom right (white)', sat_img.getpixel((W - 3, H - 3)) == (255, 255, 255), sat_img.getpixel((W - 3, H - 3)))
no_copy = render(make_imagery(copyright=''))
ok('empty copyright -> no white box, logo still there', no_copy.getpixel((W - 3, H - 3)) == SAT
   and no_copy.crop((10, H - P._LOGO_H - 5, 10 + lw, H - 5)).getcolors(100000) != [(lw * P._LOGO_H, SAT)])
osm_img = Image.open(io.BytesIO(P.render_route_map(route['geometry'], route['stops'], fetch=osm_fetch))).convert('RGB')
ok('OSM sheet has no Google logo', osm_img.crop((10, H - P._LOGO_H - 5, 10 + lw, H - 5)).getcolors(100000) == [(lw * P._LOGO_H, OSM)])

print('[5] satellite_imagery()')
saved = (MT.api_key, MT.fetch_tile, MT.viewport_info, MT.tiles_today, P._CACHE_DIR)
try:
    MT.api_key = lambda: ''
    ok('no key -> None', P.satellite_imagery('satellite') is None)
    MT.api_key = lambda: 'K'
    ok('unknown variant -> None', P.satellite_imagery('roadmap') is None)
    today = [0]
    MT.tiles_today = lambda: today[0]
    today[0] = P._SAT_DAILY_BRAKE
    ok('daily brake reached -> None (prints on OSM)', P.satellite_imagery('satellite') is None)
    today[0] = 0
    got = []

    def fake_fetch(variant, z, x, y, tenant=None):
        got.append((variant, z, x, y, tenant))
        today[0] += 4 if x == 99 else 1        # x=99 plays a hole filled from 3 parents
        return png(SAT), 'image/jpeg', 'private'
    MT.fetch_tile = fake_fetch
    MT.viewport_info = lambda *a: {'copyright': 'c', 'maxZoom': 19}
    P._CACHE_DIR = tempfile.mkdtemp(prefix='t2282_tilecache_')
    im = P.satellite_imagery('hybrid')
    ok('provider for hybrid', im is not None and im['max_zoom'] == P._SAT_MAX_ZOOM)
    ok('fetch passes the variant and counts under "print"', im['fetch'](5, 1, 2) and got[-1] == ('hybrid', 5, 1, 2, 'print'), got[-1:])
    ok('x wraps around the world, y outside is no request', im['fetch'](2, 5, 0) and got[-1][2] == 1 and im['fetch'](2, 0, 9) is None)
    im = P.satellite_imagery('satellite')
    got.clear()
    n = 0
    while im['fetch'](10, 99, 1) is not None:
        n += 1
        if n > 100:
            break
    ok('per-sheet cap charges hole fills (40 / 4 = 10 tiles)', n == P._SAT_TILE_CAP // 4, n)
    ok('after the cap, no request reaches Google', len(got) == n, len(got))
    ok('viewport passes through', im['viewport'](10, 1, 0, 1, 0) == {'copyright': 'c', 'maxZoom': 19})

    def boom(*a, **k):
        raise MT.ImageryUnavailable('status 500')
    MT.fetch_tile = boom
    MT.viewport_info = boom
    im = P.satellite_imagery('satellite')
    ok('Google failing -> grey tile (None), no exception', im['fetch'](10, 1, 1) is None)
    calls = []
    MT.fetch_tile = lambda *a, **k: (calls.append(a), boom())[1]
    ok('after one failure the sheet asks Google no more', im['fetch'](10, 1, 2) is None and calls == [], calls)
    MT.fetch_tile = boom
    im = P.satellite_imagery('satellite')
    ok('viewport failing -> None, no exception', im['viewport'](10, 1, 0, 1, 0) is None)
    b = P.render_route_map(route['geometry'], route['stops'], fetch=osm_fetch, imagery=im)
    ok('the sheet still renders with every Google call failing', b and b[:4] == b'\x89PNG')
    reset()
    uri = P.route_map_data_uri(dict(route, base='satellite'), fetch=osm_fetch, imagery_for=lambda b: P.satellite_imagery(b))
    ok('not one satellite tile -> the sheet is reprinted on OSM', osm_calls and uri.startswith('data:image/png'), len(osm_calls))
    ok('nothing written to the tile cache (Google tiles are never stored)', not any(files for _d, _s, files in os.walk(P._CACHE_DIR)))
finally:
    MT.api_key, MT.fetch_tile, MT.viewport_info, MT.tiles_today, P._CACHE_DIR = saved

print('\n%d passed, %d failed' % (passed, failed))
sys.exit(1 if failed else 0)
