#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_map_limits.py -- T1426: what bounds the printed map.

test_pdf_map.py proves the picture is DRAWN correctly. This one proves it cannot
be made expensive or fatal by what the browser puts in the print state, which is
where the 2026-09-06 audit found it:

  * 300 000 geometry points cost 9.02 s of CPU and 171 MB for one sheet;
  * lng=1e308 reached math.floor as infinity and answered 500, not 400;
  * the tile loop had no deadline -- 24 tiles x an 8 s timeout is ~3 minutes of
    a pooled thread when the tile server black-holes;
  * every print wrote its tile through one shared '<tile>.tmp'.

Pure python: the tile fetch is a stub, `requests` is a fake module, and the
cache is a tmpdir. Self-skips without Pillow.
    python3 backend/scripts/test_pdf_map_limits.py
"""
import io
import os
import sys
import tempfile
import time
import types

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402

try:
    from PIL import Image
    from backend import geo_common as gc
    from backend import pdf_map as pm
    from backend.pdf_map import (_MAX_GEOM, _MIN_ZOOM, _TILE, _W, _H, _latlng, _px, _thin,
                                 _world, pick_zoom, render_route_map, route_map_data_uri)
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_pdf_map_limits", e)

passed = failed = 0


def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond)
    failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))


def stub_tile(z, x, y):
    im = Image.new('RGB', (_TILE, _TILE), (240, 236, 220))
    b = io.BytesIO()
    im.save(b, format='PNG')
    return b.getvalue()


# ── a coordinate the browser sent that cannot mean anything ─────────────────
ok("a finite point in the world survives", _latlng((52.23, 21.01)) == (52.23, 21.01))
ok("strings that are numbers still work (the state is JSON, not typed)",
   _latlng(("52.23", "21.01")) == (52.23, 21.01))
for bad, why in ((None, "None"), ("abc", "a string"), ((52.0,), "a one-element point"),
                 ((52.0, 1e308), "1e308 -- the 500"), ((52.0, float('inf')), "infinity"),
                 ((float('nan'), 21.0), "NaN"), ((91.0, 21.0), "off the poles"),
                 ((52.0, 181.0), "past the antimeridian"), ({}, "an empty dict")):
    ok("dropped: %s" % why, _latlng(bad) is None, _latlng(bad))

# _world must be TOTAL -- a painter that raises on its input is a 500 in waiting.
raised = None
try:
    for la, ln in ((1e308, 1e308), (-1e308, -1e308), (90.0, 180.0), (-90.0, -180.0)):
        _world(la, ln)
        _px(la, ln, 17)
except Exception as e:   # noqa: BLE001
    raised = e
ok("the projection never raises, however wild the number", raised is None, raised)

GOOD = [[52.2287, 21.0031], [52.2397, 21.0452], [52.2150, 21.0355]]
mixed = [[52.2287, 21.0031], [52.0, 1e308], ['abc', 'def'], [52.2397, 21.0452], None]
png = render_route_map(mixed, [], None, None, fetch=stub_tile)
ok("a sheet with one impossible coordinate still prints (dropped, not refused)",
   png and png[:8] == b'\x89PNG\r\n\x1a\n')
ok("...and nothing but valid points reaches the drawing",
   render_route_map([[52.0, 1e308], ['abc', 'def']], [], None, None, fetch=stub_tile) is None)
ok("a stop with a wild coordinate is dropped, the run still draws",
   render_route_map(GOOD, [{'n': 1, 'lat': 52.23, 'lng': 1e308},
                           {'n': 2, 'lat': 52.2397, 'lng': 21.0452}],
                    None, None, fetch=stub_tile) is not None)
ok("a start/end with a wild coordinate is dropped, not projected",
   render_route_map(GOOD, [], {'lat': 1e308, 'lng': 1e308}, None, fetch=stub_tile) is not None)
ok("route_map_data_uri survives a print state of pure rubbish",
   route_map_data_uri({'geometry': [[None, None], ['x', 'y']], 'stops': 'not a list'},
                      fetch=stub_tile) == '')


# ── the geometry cap ────────────────────────────────────────────────────────
ok("under the cap nothing is touched (same list object semantics)",
   _thin([(1.0, 1.0), (2.0, 2.0)], 5) == [(1.0, 1.0), (2.0, 2.0)])
big = [(52.0 + i * 1e-6, 21.0 + i * 1e-6) for i in range(300000)]
thin = _thin(big)
ok("300 000 points thin to the cap", len(thin) == _MAX_GEOM, len(thin))
ok("...keeping the first and the last (the run still starts and ends where it did)",
   thin[0] == big[0] and thin[-1] == big[-1])
ok("...and staying in order", all(thin[i][0] <= thin[i + 1][0] for i in range(len(thin) - 1)))

t0 = time.monotonic()
png_big = render_route_map([[la, ln] for la, ln in big], [], None, None, fetch=stub_tile)
big_elapsed = time.monotonic() - t0
ok("a 300 000-point sheet still renders", png_big and Image.open(io.BytesIO(png_big)).size == (_W, _H))
ok("...in a second or two, not the measured 9.02 s", big_elapsed < 4.0, round(big_elapsed, 2))


# ── pick_zoom: the O(N) rewrite must answer exactly as the old one did ──────
def pick_zoom_bruteforce(points, w=_W, h=_H, pad=48):
    """The shape T1426 replaced: project every point at every zoom."""
    if not points:
        return _MIN_ZOOM
    for z in range(17, _MIN_ZOOM - 1, -1):
        xs, ys = zip(*[_px(la, lo, z) for la, lo in points])
        if (max(xs) - min(xs)) <= (w - 2 * pad) and (max(ys) - min(ys)) <= (h - 2 * pad):
            return z
    return _MIN_ZOOM


cases = [
    [(52.2287, 21.0031), (52.2397, 21.0452)],                 # a city run
    [(52.2300, 21.0000), (52.2301, 21.0001)],                 # two doors apart
    [(52.2287, 21.0031), (50.0647, 19.9450)],                 # Warsaw to Krakow
    [(52.0, 21.0), (-33.9, 151.2)],                           # opposite ends of the world
    [(85.0, -179.9), (-85.0, 179.9)],                         # the whole projection
    [(52.2287, 21.0031)],                                     # one point
]
ok("the fast zoom search agrees with the old one on every shape of run",
   all(pick_zoom(c) == pick_zoom_bruteforce(c) for c in cases),
   [(pick_zoom(c), pick_zoom_bruteforce(c)) for c in cases])
ok("no points -> the widest zoom, as before", pick_zoom([]) == _MIN_ZOOM)


# ── the tile budget ─────────────────────────────────────────────────────────
calls = []


def counting_tile(z, x, y):
    calls.append((z, x, y))
    return stub_tile(z, x, y)


del calls[:]
render_route_map(GOOD, [], None, None, fetch=counting_tile, budget=60.0)
full = len(calls)
ok("with a budget in hand, every tile of the frame is fetched", full >= 6, full)

del calls[:]
png_grey = render_route_map(GOOD, [], None, None, fetch=counting_tile, budget=0.0)
ok("an exhausted budget fetches nothing at all", calls == [], len(calls))
ok("...and the sheet STILL prints, all grey", png_grey and png_grey[:8] == b'\x89PNG\r\n\x1a\n')
ok("...at the frame size, so the layout does not move",
   Image.open(io.BytesIO(png_grey)).size == (_W, _H))


def slow_tile(z, x, y):
    calls.append((z, x, y))
    time.sleep(0.05)
    return stub_tile(z, x, y)


del calls[:]
t0 = time.monotonic()
render_route_map(GOOD, [], None, None, fetch=slow_tile, budget=0.12)
slow_elapsed = time.monotonic() - t0
ok("a slow tile server stops costing time once the budget is spent",
   len(calls) < full and slow_elapsed < 0.12 + 0.15, (len(calls), full, round(slow_elapsed, 2)))


# ── the tile cache: a private temp name, and a quota ────────────────────────
class _FakeResp:
    content = b'not-a-real-png-but-bytes'
    headers = {}

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False

    def iter_content(self, _n):       # T2493: the body is read under a ceiling
        yield self.content

    def raise_for_status(self):
        return None


hits = []
fake_requests = types.ModuleType('requests')


def _fake_get(url, timeout=None, headers=None, stream=False):
    hits.append(url)
    return _FakeResp()


fake_requests.get = _fake_get
sys.modules['requests'] = fake_requests

cache = tempfile.mkdtemp(prefix='tilecache_')
real_dir, real_cap = pm._CACHE_DIR, pm._CACHE_MAX_FILES
seen_tmp = []
real_replace = os.replace


def spy_replace(src, dst):
    seen_tmp.append(src)
    return real_replace(src, dst)


try:
    pm._CACHE_DIR = cache
    os.replace = spy_replace
    data = pm._fetch_tile(10, 5, 5)
    os.replace = real_replace
    ok("a fetched tile lands in the cache", data == _FakeResp.content
       and os.path.exists(os.path.join(cache, '10', '5', '5.png')))
    os.replace = spy_replace
    pm._fetch_tile(10, 5, 6), os.remove(os.path.join(cache, '10', '5', '6.png')), pm._fetch_tile(10, 5, 6)
    ok("the temp name is unique (two prints, or two threads, cannot share one .tmp)",
       len(seen_tmp) >= 3 and len(set(seen_tmp)) == len(seen_tmp), seen_tmp)
    os.replace = real_replace
    os.remove(os.path.join(cache, '10', '5', '6.png'))
    ok("no temp file is left behind",
       not [f for r, _d, fs in os.walk(cache) for f in fs if f.endswith('.tmp')])
    n_before = len(hits)
    ok("a second call is served from disk, not the network",
       pm._fetch_tile(10, 5, 5) == _FakeResp.content and len(hits) == n_before)

    # A cached tile is not kept for ever: OSM asks caches to honour a lifetime,
    # and a road redrawn upstream has to reach paper eventually.
    tile_path = os.path.join(cache, '10', '5', '5.png')
    old = time.time() - pm._TILE_TTL - 60
    os.utime(tile_path, (old, old))
    n_before = len(hits)
    ok("a tile older than its TTL is refetched",
       pm._fetch_tile(10, 5, 5) == _FakeResp.content and len(hits) == n_before + 1,
       (n_before, len(hits)))

    # The quota is wired into the tile cache too. Two halves, because they can
    # break independently: that _fetch_tile ASKS for the caps, and that asking
    # actually trims. The sweep itself runs on the first write into a directory
    # and every SWEEP_EVERY after (geo_common), so the bound it holds is
    # `cap + SWEEP_EVERY` -- clearing the counter here is how a fresh process
    # sees that directory, not a shortcut around the rule.
    asked = []
    real_sweep = pm.sweep_periodically
    pm.sweep_periodically = lambda root, mf, mb: asked.append((root, mf, mb))
    pm._fetch_tile(12, 1, 1)
    pm.sweep_periodically = real_sweep
    ok("a tile write asks for the tile cache's own caps",
       asked == [(cache, real_cap, pm._CACHE_MAX_BYTES)], asked)

    pm._CACHE_MAX_FILES = 2
    gc._writes.pop(cache, None)          # as a freshly started process would see it
    pm._fetch_tile(11, 7, 3)
    n_files = sum(len(fs) for _r, _d, fs in os.walk(cache))
    ok("...and the sweep really trims the tile cache to them", n_files <= 2, n_files)
finally:
    os.replace = real_replace
    pm._CACHE_DIR, pm._CACHE_MAX_FILES = real_dir, real_cap
    sys.modules.pop('requests', None)

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
