# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pdf_map.py -- T1406: the route's MAP on paper (the maintainer, 2026-09-04:
# "moze byc mapa" -- the sheet is not only the numbered list).
#
# Server-side compositing, deliberately: the print server fetches the OSM
# tiles itself (cached on disk, paced and UA'd through geo_common -- the same
# leaf the geocoding proxy uses, so there is one policy and not a copy of one),
# stitches them, and draws the plan's polyline plus numbered pins with Pillow.
# No rendered VALUE crosses from the browser -- the alternative, a Leaflet
# snapshot as a data-URL inside the print state, would put a picture into the
# registry whose whole point is "query, not values", and a named exception
# there is a door that stays open. What the publisher sends is geometry the
# server cannot re-derive: the plan's polyline (result.geometry), each stop's
# lat/lng next to its rowid and pin number, the start and a custom end. Stops
# are already scoped by rowid (a row the role may not see never arrives), so
# a coordinate here reveals nothing the list below it does not.
#
# Absent geometry = no image, the list prints as before (T1396). A tile that
# cannot be fetched is painted grey and the map still prints -- a route sheet
# with one blank tile beats a route sheet with no map, and T1426 extends that
# same rule to a coordinate the browser sent that cannot mean anything.
#
# EVERY cost here is bounded, because the print state is client input (T1426,
# audit 2026-09-06). Four bounds, each with a measurement behind it:
#   * geometry is thinned to _MAX_GEOM points -- 300 000 points cost 9.02 s of
#     CPU and 171 MB per sheet, and a logged-in user chose that number;
#   * a coordinate outside the world is dropped, not projected -- lng=1e308
#     reached math.floor as infinity and answered 500;
#   * the zoom search projects each point ONCE instead of once per zoom, which
#     is where most of those 9 s went;
#   * the tile loop has a wall-clock budget -- a black-holing tile server costs
#     8 s per tile and 24 of those is three minutes of a pooled thread.
# On top of that the frame is at most ~6x4 tiles, fetches are paced and cached
# on disk (the cache has a quota of its own), so a re-print costs no network.
# Attribution is drawn on the image, as OSM's tile policy requires.
#
# T2282 part 2 (the maintainer, 2026-11-25: "PDF should use satellite when the widget/user
# is on satellite"): the print state may carry route.base = 'satellite' | 'hybrid'
# -- the layer on screen. Those tiles come through router_map_tiles.fetch_tile,
# the SAME function behind the browser's proxy (same key, same session, same hole
# filling), and are NEVER written to the disk cache: Google's terms allow passing
# tiles through, not storing them. Three brakes, because a print is a burst:
#   * at most _SAT_TILE_CAP Google requests per sheet, hole fills included (the
#     frame itself is <= 5x4 = 20 tiles, so a normal sheet never meets it);
#   * no satellite at all once this process has pulled _SAT_DAILY_BRAKE tiles
#     today (the project quota is 5000/day) -- the sheet prints on OSM instead;
#   * zoom stops at _SAT_MAX_ZOOM and, where Google says it has less, at that.
# No key, an unknown variant, the brake, or Google failing outright -> the OSM map,
# never a sheet without one. The Google Maps logo (the official outlined asset,
# backend/assets/google_maps_logo.png) goes bottom left and Google's copyright
# line for the printed frame bottom right, as on screen.
import base64
import functools
import io
import logging
import math
import os
import tempfile
import time

from .geo_common import CACHE_ROOT, UA, pace, sweep_periodically
from .observability.swallow import swallowed
from .outbound_http import read_capped
from .pdf_limits import MAX_STOPS, as_list, dicts

_TILE = 256
_TILE_URL = os.environ.get('OSM_TILE_URL') or 'https://tile.openstreetmap.org/{z}/{x}/{y}.png'
_CACHE_DIR = os.environ.get('EDABLO_TILE_CACHE') or os.path.join(CACHE_ROOT, '_tilecache')
_MAX_ZOOM, _MIN_ZOOM = 17, 3
_W, _H, _PAD = 1000, 560, 48                             # frame in px, margin for pins
# The frame is 1000 px wide, so 5000 points is still five per pixel column: the
# drawn line is identical and the cost stops depending on what the browser sent.
_MAX_GEOM = 5000
_TILE_BUDGET = 20.0                                      # seconds for the whole tile loop
_CACHE_MAX_FILES, _CACHE_MAX_BYTES = 20000, 256 * 1024 * 1024
# OSM's tile policy asks caches to honour a lifetime rather than keep imagery for
# ever; a month also means a road that was redrawn upstream eventually shows up
# on paper. The quota is what bounds the disk -- this is about being current.
_TILE_TTL = 30 * 24 * 3600
_TILE_MAX_BYTES, _TILE_MAX_PX = 2 * 1024 * 1024, 1024    # a tile is 256 or 512 px, tens of KB
_LINE = (37, 99, 235)
_PIN, _PIN_TXT = (17, 24, 39), (255, 255, 255)
_START, _END = (22, 163, 74), (220, 38, 38)
_SAT_MAX_ZOOM = 19
_SAT_TILE_CAP = 40
_SAT_DAILY_BRAKE = int(os.environ.get('EDABLO_SAT_PRINT_BRAKE') or 3500)
_GOOGLE_LOGO = os.path.join(os.path.dirname(__file__), 'assets', 'google_maps_logo.png')
_LOGO_H = 22                                             # px on the 1000 px frame
log = logging.getLogger('edablo.pdf_map')
_FONT_PATHS = ('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
               '/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf')


def _world(lat, lng):
    """Web Mercator on a unit square: (u, v) in [0, 1]. A zoom is nothing but a
    scale over this, which is what lets pick_zoom project each point once.
    Clamped on both axes so the function is TOTAL -- a painter that can raise on
    its input is a 500 waiting for someone to send 1e308."""
    lat = max(-85.05, min(85.05, lat))
    lng = max(-180.0, min(180.0, lng))
    r = math.radians(lat)
    return ((lng + 180.0) / 360.0,
            (1.0 - math.log(math.tan(r) + 1.0 / math.cos(r)) / math.pi) / 2.0)


def _px(lat, lng, z):
    """Web Mercator: (lat, lng) -> world pixel at zoom z."""
    n = _TILE * (2 ** z)
    u, v = _world(float(lat), float(lng))
    return u * n, v * n


def _latlng(v):
    """(lat, lng) as finite floats inside the world, or None.

    These are CLIENT numbers: the print state is published by the browser and
    re-sent verbatim, so 'abc' arrives and so does 1e308 -- which used to reach
    math.floor as infinity and answer 500 (audit 2026-09-06). A point that fails
    here is DROPPED, not refused, which is the rule this file already applies to
    a tile that will not load: a sheet missing one vertex beats no sheet."""
    try:
        la, ln = float(v[0]), float(v[1])
    except (TypeError, ValueError, IndexError, KeyError):
        return None
    # NaN and +-inf fail this too: every comparison against them is False.
    if not (-90.0 <= la <= 90.0 and -180.0 <= ln <= 180.0):
        return None
    return la, ln


def _thin(pts, cap=_MAX_GEOM):
    """At most `cap` points, evenly sampled, first and last kept.

    Uniform sampling rather than Douglas-Peucker: at five points per pixel
    column the two are visually the same, and this one has no recursion, no
    tolerance to tune, and a bound that holds for every input."""
    n = len(pts)
    if n <= cap or cap < 2:
        return pts
    step = n / float(cap - 1)
    out = [pts[int(i * step)] for i in range(cap - 1)]
    out.append(pts[-1])
    return out


def _unpx(px, py, z):
    """World pixel at zoom z -> (lat, lng); the inverse of _px."""
    n = _TILE * (2 ** z)
    lng = px / n * 360.0 - 180.0
    lat = math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * py / n))))
    return max(-90.0, min(90.0, lat)), max(-180.0, min(180.0, lng))


def pick_zoom(points, w=_W, h=_H, pad=_PAD, max_zoom=_MAX_ZOOM):
    """Largest zoom at which every point fits the frame with `pad` to spare.

    The projection runs once per POINT, not once per point per zoom: every zoom
    is the same unit projection scaled, so one bounding box answers all fifteen
    candidates. The old shape repeated it 15 times and that is where most of the
    measured 9.02 s per 300 000-point sheet went."""
    if not points:
        return _MIN_ZOOM
    us, vs = zip(*[_world(float(la), float(lo)) for la, lo in points])
    du, dv = max(us) - min(us), max(vs) - min(vs)
    for z in range(max_zoom, _MIN_ZOOM - 1, -1):
        n = _TILE * (2 ** z)
        if du * n <= (w - 2 * pad) and dv * n <= (h - 2 * pad):
            return z
    return _MIN_ZOOM


def _fetch_tile(z, x, y):
    """Tile bytes from the disk cache, else the network (paced and UA'd through
    geo_common, into a cache with a quota); None on failure."""
    n = 2 ** z
    x %= n
    if y < 0 or y >= n:
        return None
    path = os.path.join(_CACHE_DIR, str(z), str(x), '%d.png' % y)
    try:
        if (time.time() - os.stat(path).st_mtime) < _TILE_TTL:
            with open(path, 'rb') as fh:
                return fh.read()
    except OSError:
        pass        # not cached, or unreadable -> fetch below
    try:
        import requests
        # T1425: the pacing the header has promised since T1406 now exists. Its
        # own gap ('osm_tile', 0.1 s), not the geocoder's 1.05 s: OSM's policy
        # forbids bulk download, but one sheet is up to 24 tiles and a full
        # second between them would add 25 s to every cold print. Refusal when
        # the queue is long lands in the same place a dead tile server does --
        # a grey square, and the sheet still prints.
        pace('osm_tile')
        with requests.get(_TILE_URL.format(z=z, x=x, y=y), timeout=8, stream=True,
                          headers={'User-Agent': UA, 'Accept-Encoding': 'identity'}) as r:
            r.raise_for_status()
            data = read_capped(r, _TILE_MAX_BYTES, 8)       # T2493 (R2-68)
    except Exception:   # noqa: BLE001 -- network/HTTP/timeout/pacing alike: the tile stays grey, the sheet still prints (T1300: named substitution)
        return swallowed('pdf_map._fetch_tile', None, z=z, x=x, y=y)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        # T1426: the temp name carries the pid. It used to be a single shared
        # '<tile>.tmp', so two prints of the same route wrote to one file and
        # os.replace could publish a half-written tile (a grey square, but an
        # unexplained one).
        # T2493: ...and two THREADS of one process share the pid, so the name is unique.
        fd, tmp = tempfile.mkstemp(prefix='%d.' % y, suffix='.tmp', dir=os.path.dirname(path))
        try:
            with os.fdopen(fd, 'wb') as fh:
                fh.write(data)
            os.replace(tmp, path)
        except OSError:
            os.unlink(tmp)
            raise
    # silent-ok: the cache is an optimisation; a full disk must not fail the print
    except OSError:
        pass
    sweep_periodically(_CACHE_DIR, _CACHE_MAX_FILES, _CACHE_MAX_BYTES)
    return data


@functools.lru_cache(maxsize=8)
def _font(size):
    from PIL import ImageFont
    for p in _FONT_PATHS:
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _pin(draw, x, y, text, fill, r=11, ring=None, ink=_PIN_TXT):
    # T2151: `ring` = the outline a second colour channel wears on screen (T2123);
    # without one, the white ring every pin has always had.
    draw.ellipse((x - r, y - r, x + r, y + r), fill=fill, outline=ring or (255, 255, 255), width=3 if ring else 2)
    f = _font(13 if len(text) < 3 else 10)
    tw = draw.textlength(text, font=f)
    draw.text((x - tw / 2, y - 8), text, fill=ink, font=f)


def _rgb(value):
    """'#rrggbb' -> (r, g, b), else None. The colours come from the print state, and
    a value PIL cannot read must cost the pin its colour, not the sheet its map."""
    if isinstance(value, str) and len(value) == 7 and value[0] == '#':
        try:
            return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))
        except ValueError:
            return None
    return None


def satellite_imagery(variant, tenant=None):
    """The Google imagery provider for a printed map, or None (-> OSM).

    {'fetch': (z, x, y) -> bytes|None, 'viewport': (z, n, s, e, w) -> dict|None,
     'max_zoom': int}. None when there is no key, the variant is unknown, or the
    daily brake is reached. `fetch` stops after _SAT_TILE_CAP Google requests."""
    from . import router_map_tiles as mt
    from .pdf_images import _DOC_TENANT
    # T2493 (R2-68): counted on the workspace that prints. All prints shared one counter
    # called 'print', so the per-workspace daily ceiling never saw them.
    tenant = tenant or _DOC_TENANT.get() or 'print'
    if not mt.satellite_enabled(variant, _DOC_TENANT.get()):   # T2461: not for a public demo
        return None
    if not mt.day_open(tenant):     # T2739: the map of the screen, which is the street map by now
        return None
    used = mt.tiles_today()
    # The brake is Google's quota for all. Esri has a day pool with a share per company.
    if used >= _SAT_DAILY_BRAKE and mt.provider()[0] == 'google':
        log.warning('pdf_map satellite brake: %d tiles today >= %d, printing on OSM', used, _SAT_DAILY_BRAKE)
        return None
    left = [_SAT_TILE_CAP]
    served = [0]
    cut = []

    def fetch(z, x, y):
        n = 2 ** z
        x %= n
        if y < 0 or y >= n or left[0] <= 0:
            return None
        before = mt.tiles_today()
        try:
            data, _ct, _cc = mt.fetch_tile(variant, z, x, y, tenant=tenant)
        except mt.DayUsedUp:
            left[0] = 0
            cut.append(1)
            return None
        except mt.ImageryUnavailable:
            # Google is down or refusing: one report, and no more requests for this
            # sheet -- the remaining tiles would only fail the same way.
            left[0] = 0
            return swallowed('pdf_map.satellite_fetch', None, z=z, x=x, y=y)
        finally:
            # A filled hole costs up to four requests; charge what was really spent.
            left[0] -= max(1, mt.tiles_today() - before)
        served[0] += 1
        return data

    def viewport(z, north, south, east, west):
        try:
            return mt.viewport_info(variant, z, north, south, east, west, tenant)
        except mt.ImageryUnavailable:
            return swallowed('pdf_map.satellite_viewport', None, z=z)

    return {'fetch': fetch, 'viewport': viewport, 'max_zoom': _SAT_MAX_ZOOM,
            'google': mt.provider()[0] == 'google',     # T2470: Esri is credited in the line of text
            'served': lambda: 0 if cut else served[0]}     # half a picture is no picture


def _google_logo():
    """The official logo at _LOGO_H px, aspect kept; None if the asset is missing."""
    from PIL import Image
    try:
        im = Image.open(_GOOGLE_LOGO).convert('RGBA')
    except OSError:
        return swallowed('pdf_map._google_logo', None)
    return im.resize((round(im.width * _LOGO_H / im.height), _LOGO_H), Image.LANCZOS)


def render_route_map(geometry, stops, start=None, end=None, fetch=_fetch_tile, w=_W, h=_H,
                     budget=_TILE_BUDGET, imagery=None):
    """-> PNG bytes, or None when there is nothing to draw.
    geometry: [[lat, lng], ...]; stops: [{lat, lng, n, fill?, ring?, ink?}]; start/end: {lat, lng} or None.

    Every coordinate is validated once, here, and the polyline is thinned once:
    the old shape rebuilt the same list twice (for the bounding box and again
    for the line) and validated nothing."""
    from PIL import Image, ImageDraw
    line_pts = _thin([q for q in (_latlng(g) for g in _thin(as_list(geometry), _MAX_GEOM * 10)) if q])
    pins = []
    for st in dicts(stops)[:MAX_STOPS]:          # the list below the map says what was cut
        q = _latlng((st.get('lat'), st.get('lng')))
        if q:
            pins.append((q, str(st.get('n') or '')[:6], _rgb(st.get('fill')) or _PIN, _rgb(st.get('ring')), _rgb(st.get('ink')) or _PIN_TXT))
    ends = []
    for e, label, colour in ((start, 'S', _START), (end, 'E', _END)):
        q = _latlng((e.get('lat'), e.get('lng'))) if isinstance(e, dict) else None
        if q:
            ends.append((q, label, colour))
    pts = line_pts + [p[0] for p in pins] + [q for q, _l, _c in ends]
    if len(pts) < 2:
        return None
    def frame(z):
        xs, ys = zip(*[_px(la, lo, z) for la, lo in pts])
        cx, cy = (min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0
        return cx - w / 2.0, cy - h / 2.0                  # world px of the frame's top-left

    copyright_line = ''
    if imagery:
        fetch = imagery['fetch']
        z = pick_zoom(pts, w, h, max_zoom=imagery['max_zoom'])
        ox, oy = frame(z)

        def ask(z, ox, oy):
            n_, w_ = _unpx(ox, oy, z)
            s_, e_ = _unpx(ox + w, oy + h, z)
            return imagery['viewport'](z, n_, s_, e_, w_) or {}

        vp = ask(z, ox, oy)
        # Past Google's ceiling here the tiles are holes filled from a parent:
        # print at the ceiling instead (a wider frame, real imagery).
        mz = vp.get('maxZoom')
        if isinstance(mz, int) and _MIN_ZOOM <= mz < z:
            z = mz
            ox, oy = frame(z)
            vp = ask(z, ox, oy)
        copyright_line = str(vp.get('copyright') or '')
    else:
        z = pick_zoom(pts, w, h)
        ox, oy = frame(z)
    img = Image.new('RGB', (w, h), (229, 231, 235))
    tx0, ty0 = int(math.floor(ox / _TILE)), int(math.floor(oy / _TILE))
    tx1, ty1 = int(math.floor((ox + w) / _TILE)), int(math.floor((oy + h) / _TILE))
    # T1426: one wall-clock budget for the whole loop. A tile server that
    # black-holes answers costs 8 s per tile, and 24 of those is ~3 minutes of a
    # pooled thread for one sheet; past the budget the rest stay grey, which is
    # exactly where a dead tile already lands.
    deadline = time.monotonic() + budget
    for tx in range(tx0, tx1 + 1):
        for ty in range(ty0, ty1 + 1):
            data = fetch(z, tx, ty) if time.monotonic() < deadline else None
            if not data:
                continue
            try:
                tile = Image.open(io.BytesIO(data))
                if max(tile.size) > _TILE_MAX_PX:      # T2493: the header is read, the pixels are not yet
                    continue
                tile = tile.convert('RGB')
            # silent-ok: a corrupt cached/served tile is a grey square, not a failed sheet
            except Exception:   # noqa: BLE001
                continue
            img.paste(tile, (int(tx * _TILE - ox), int(ty * _TILE - oy)))
    draw = ImageDraw.Draw(img)
    line = [(x - ox, y - oy) for x, y in (_px(la, lo, z) for la, lo in line_pts)]
    if len(line) >= 2:
        draw.line(line, fill=_LINE, width=4, joint='curve')
    for (la, lo), label, colour in ends:
        x, y = _px(la, lo, z)
        _pin(draw, x - ox, y - oy, label, colour)
    for (la, lo), label, fill, ring, ink in pins:
        x, y = _px(la, lo, z)
        _pin(draw, x - ox, y - oy, label, fill, ring=ring, ink=ink)
    f = _font(11)
    attribution = copyright_line if imagery else '© OpenStreetMap contributors'
    if attribution:
        tw = draw.textlength(attribution, font=f)
        draw.rectangle((w - tw - 10, h - 18, w, h), fill=(255, 255, 255))
        draw.text((w - tw - 5, h - 16), attribution, fill=(75, 85, 99), font=f)
    if imagery and imagery.get('google', True):
        logo = _google_logo()
        if logo is not None:
            # Google's clear space: 10 px left, 5 px below.
            img.paste(logo, (10, h - _LOGO_H - 5), logo)
    out = io.BytesIO()
    img.save(out, format='PNG', optimize=True)
    return out.getvalue()


def route_map_data_uri(route, fetch=_fetch_tile, imagery_for=satellite_imagery):
    """The <img src> for pdf_views: '' when the state carries no geometry.
    route.base 'satellite' | 'hybrid' prints Google imagery when this server can
    (see satellite_imagery); anything else, or no imagery, prints the OSM map."""
    route = route if isinstance(route, dict) else {}
    base = route.get('base')
    imagery = imagery_for(base) if base in ('satellite', 'hybrid') else None
    png = render_route_map(route.get('geometry'), route.get('stops'), route.get('start'), route.get('end'),
                           fetch=fetch, imagery=imagery)
    if png and imagery and 'served' in imagery and not imagery['served']():
        # Not one satellite tile arrived, or the day ended in the middle (T2739): a grey frame under a Google logo is worse
        # than the map the sheet always had.
        png = render_route_map(route.get('geometry'), route.get('stops'), route.get('start'), route.get('end'),
                               fetch=fetch)
    if not png:
        return ''
    return 'data:image/png;base64,' + base64.b64encode(png).decode('ascii')
