# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_map_tiles.py -- T2282: satellite base layer.
#
# T2470: two sources. Esri World Imagery (map_esri.py) when ESRI_MAP_API_KEY is set, else
# Google Map Tiles -- which refuses satellite to EEA accounts, see imagery_ok(). What is
# written below about sessions, IPv4 and viewports is Google's half.
#
#   GET /api/map/layers                          -> {"satellite": bool, "provider", "variants": [...]}
#   GET /api/map/tiles/{variant}/{z}/{x}/{y}     -> one 256px tile, passed through
#   GET /api/map/viewport/{variant}?zoom&n&s&e&w -> {"copyright", "maxZoom"}
#
# Why a proxy and not a browser URL: the key (GOOGLE_MAP_TILES_API_KEY, .env of
# the SERVING trees) is restricted to the production host's IP, so the browser
# CANNOT call Google at all -- and even if it could, a key in a tile URL is a key
# anyone can copy, while custom tenant domains would each need a referrer entry.
# The key never leaves this module.
#
# Feature-off is a first-class state: no key -> /layers says satellite:false and
# the tile/viewport routes answer 404, so the frontend hides the option and a
# tenant without a key sees exactly the map it had before.
#
# Google's terms: tiles are passed through, never stored. We forward Google's
# own Cache-Control so the BROWSER may keep them as long as Google allows, and
# keep nothing on disk ourselves. The session token (not the tiles) is what we
# cache -- Google asks for that explicitly ("reuse a session until it expires").
#
# IPv4 forcing: the production host egresses over IPv6 too, and the key is
# restricted to the IPv4 address (measured 2026-11-25: createSession over IPv6
# -> 403 PERMISSION_DENIED, over IPv4 -> OK). Binding the outbound socket to
# 0.0.0.0 makes every IPv6 candidate fail to connect, so the connection falls
# through to the A record whatever order the resolver returns.
#
# Cost guard: every served tile bumps an in-process per-(tenant, day) counter,
# and the counter is logged at 1, then every LOG_EVERY tiles, so the journal
# answers "how much did tenant X pull today" against the 100k/month free tier.

import logging
import os
import threading
import time
from datetime import date

import requests
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import JSONResponse
from requests.adapters import HTTPAdapter

from . import map_day_pool, map_esri, public_demo
from .deps import get_current_user
from .limits import RateLimiter, caller_key   # T2410

log = logging.getLogger("edablo.map_tiles")

router = APIRouter()

_BASE = "https://tile.googleapis.com"
ENV_KEY = "GOOGLE_MAP_TILES_API_KEY"

# Variant -> createSession body. "satellite" is imagery only; "hybrid" adds the
# roadmap overlay (labels, roads) on top of the same imagery.
# T2410: the region only biases the labels of the roadmap overlay. One constant instead
# of "PL" written twice; a per-installation value would come from the company settings.
DEFAULT_REGION = "PL"
VARIANTS = {
    "satellite": {"mapType": "satellite", "language": "en-US", "region": DEFAULT_REGION},
    "hybrid": {"mapType": "satellite", "language": "en-US", "region": DEFAULT_REGION,
               "layerTypes": ["layerRoadmap"]},
}

# Renew a session this long BEFORE Google says it expires, so a tile request
# never races the expiry. Sessions live ~2 weeks; an hour of slack costs nothing.
RENEW_MARGIN = 3600
# Highest zoom Google serves anywhere for satellite. The exact ceiling per area
# comes from /viewport (maxZoomRects); this is the bound for the route parameter.
MAX_Z = 22
LOG_EVERY = 500
# T2410: what one browser tab and one workspace may pull from the paid API. A pan of a
# full-screen map is ~20-60 tiles; a person flying over a country in a minute stays
# under 600. The workspace cap sits under Google's free tier (100,000 a month = ~3,300
# a day) only for a single tenant; the real use was never measured (the counter below
# logged at INFO, which this service does not print -- T2284), so the first numbers
# arrive with this release and the cap is a constant to raise, not a guess to defend.
TILES_PER_USER_PER_MIN = 600
TILES_PER_TENANT_PER_DAY = 5000
_user_rate = RateLimiter("map tiles", TILES_PER_USER_PER_MIN, 60)
# T2461: the credit line is a Google call of its own, one per new view. A person moves
# a map a few times a minute (the browser waits 250 ms after each move); the workspace
# number is a ceiling for a loop, not a measured need -- the journal line
# "[map_tiles] usage ... viewports=" gives the first real figures.
VIEWPORTS_PER_USER_PER_MIN = 120
VIEWPORTS_PER_TENANT_PER_DAY = 2000
_viewport_rate = RateLimiter("map viewport", VIEWPORTS_PER_USER_PER_MIN, 60)
_TIMEOUT = 8


def api_key():
    """The key, or '' when the feature is off. Read per call, so a restart with a
    new .env is the only thing that changes it (no import-time caching)."""
    return (os.environ.get(ENV_KEY) or "").strip()


def provider():
    """("esri" | "google", key) -- the source of satellite pictures; the key is '' when off."""
    esri = map_esri.api_key()
    return ("esri", esri) if esri else ("google", api_key())


class _IPv4Adapter(HTTPAdapter):
    """Bind outbound sockets to 0.0.0.0: an IPv6 candidate cannot connect from an
    IPv4 source, so urllib3 moves on to the IPv4 address."""

    def init_poolmanager(self, *args, **kwargs):
        kwargs["source_address"] = ("0.0.0.0", 0)
        return super().init_poolmanager(*args, **kwargs)


_http = requests.Session()
_http.mount("https://", _IPv4Adapter(pool_connections=4, pool_maxsize=16))

# ── Session cache ────────────────────────────────────────────────────────────
_sess_lock = threading.Lock()
_sessions = {}   # variant -> {"session": str, "expiry": float}


def _create_session(variant, key):
    r = _http.post(_BASE + "/v1/createSession", params={"key": key},
                   json=VARIANTS[variant], timeout=_TIMEOUT)
    if r.status_code != 200:
        # The body names the reason (PERMISSION_DENIED, API not enabled); log it,
        # never the key -- `r.url` carries it, so it is not logged.
        log.warning("map_tiles createSession variant=%s status=%s body=%s",
                    variant, r.status_code, " ".join(r.text.split())[:300])
        _note(("google", key), False, RETRY_REFUSED if r.status_code in (400, 401, 403) else RETRY_DOWN)
        raise HTTPException(status_code=502, detail="Satellite imagery unavailable")
    data = r.json()
    try:
        expiry = float(data.get("expiry") or 0)
    except (TypeError, ValueError):
        expiry = 0.0
    if not expiry:
        expiry = time.time() + 6 * 3600   # unknown expiry: renew conservatively
    return {"session": data["session"], "expiry": expiry}


def get_session(variant, key, force=False, now=None):
    """The cached session token for `variant`, created or renewed when needed."""
    now = time.time() if now is None else now
    with _sess_lock:
        s = _sessions.get(variant)
        if not force and s and s["expiry"] - RENEW_MARGIN > now:
            return s["session"]
    # Network call outside the lock; two racing renewals are harmless (both valid).
    s = _create_session(variant, key)
    with _sess_lock:
        _sessions[variant] = s
    _note(("google", key), True, RECHECK_OK)
    return s["session"]


# ── Does the provider accept us? (T2470) ─────────────────────────────────────
# A key in .env is not imagery: Google refuses satellite to a whole account, an Esri key
# expires after a year. Until 2026-12-19 /map/layers looked only at the key, so the map
# offered a Satellite that stayed empty. The verdict is remembered, so an open map does
# not ask a refusing provider once per tile.
RECHECK_OK, RETRY_REFUSED, RETRY_DOWN = 3600, 600, 60
_verdict_lock = threading.Lock()
_ask_lock = threading.Lock()
_verdicts = {}   # (provider, key) -> (accepted, valid until)


def _note(who, accepted, ttl):
    with _verdict_lock:
        _verdicts[who] = (accepted, time.time() + ttl)


def _verdict(who):
    """True / False as last heard, None when nothing recent is known."""
    with _verdict_lock:
        v = _verdicts.get(who)
    return v[0] if v and v[1] > time.time() else None


def check_provider():
    """Ask the provider now. Raises ImageryUnavailable or requests.RequestException."""
    who = provider()
    if who[0] == "google":
        try:
            get_session("satellite", who[1], force=True)
        except HTTPException as exc:
            raise ImageryUnavailable(str(exc.detail)) from exc
    else:
        try:
            map_esri.check_key(_http, who[1])
        except map_esri.EsriError as exc:
            if exc.refused:
                _note(who, False, RETRY_REFUSED)
            raise ImageryUnavailable(str(exc)) from exc
        _esri_tile(who[1], map_esri.IMAGERY, 0, 0, 0)


def imagery_ok():
    """Is satellite really available now? Asks at most once per verdict lifetime."""
    who = provider()
    if not who[1]:
        return False
    known = _verdict(who)
    if known is not None:
        return known
    with _ask_lock:                  # one question, however many maps open at once
        known = _verdict(who)
        if known is not None:
            return known
        try:
            check_provider()
        except (ImageryUnavailable, requests.RequestException) as exc:
            log.warning("map_tiles provider=%s not available err=%s", who[0], type(exc).__name__)
            if _verdict(who) is None:
                _note(who, False, RETRY_DOWN)
            return False
        _note(who, True, RECHECK_OK)
        return True


def _esri_tile(key, service, z, x, y):
    try:
        return map_esri.get_tile(_http, key, service, z, x, y)
    except map_esri.EsriError as exc:
        if exc.refused and service == map_esri.IMAGERY:
            _note(("esri", key), False, RETRY_REFUSED)
        raise ImageryUnavailable(str(exc)) from exc


def _esri_labels(key, z, x, y):
    """The names over one tile, or None: the picture without names beats no picture. A key
    without the privilege is asked again only after RETRY_REFUSED."""
    who = ("esri-labels", key)
    if _verdict(who) is False:
        return None
    try:
        return map_esri.get_labels(_http, key, z, x, y)
    except map_esri.EsriError as exc:
        if exc.refused:
            _note(who, False, RETRY_REFUSED)
    except (requests.RequestException, OSError, ValueError) as exc:
        log.warning("map_tiles labels failed z=%d err=%s", z, type(exc).__name__)
    return None


def labels_refused():
    """For the Test button: does Esri refuse the names although it accepts the key?"""
    source, key = provider()
    if source != "esri":
        return False
    with _verdict_lock:
        _verdicts.pop(("esri-labels", key), None)
    return _esri_labels(key, 0, 0, 0) is None and _verdict(("esri-labels", key)) is False


# ── Usage counter ────────────────────────────────────────────────────────────
_count_lock = threading.Lock()
_counts = {}      # (tenant, iso day) -> int
_vp_counts = {}   # the same for viewport calls: their own count, so tiles_today stays tiles


def count_tile(tenant):
    return _bump(_counts, tenant, "tiles")


def _bump(counts, tenant, what):
    day = date.today().isoformat()
    with _count_lock:
        k = (tenant or "-", day)
        n = counts.get(k, 0) + 1
        counts[k] = n
        # Keep only today: yesterday's numbers are already in the journal.
        for old in [o for o in counts if o[1] != day]:
            del counts[old]
    if n == 1 or n % LOG_EVERY == 0:
        # T2284: print, like the rest of the backend -- log.info never reached the journal.
        print("[map_tiles] usage tenant=%s day=%s %s=%d" % (k[0], day, what, n), flush=True)
    return n


def tenant_tiles_today(tenant):
    day = date.today().isoformat()
    with _count_lock:
        return _counts.get((tenant or "-", day), 0)


def tiles_today():
    """Tiles this PROCESS has pulled from Google today, all tenants together. The
    printed map uses it as a brake (pdf_map): a print is a burst of tiles, and the
    project's quota is 5000 a day. Per process, so :8082 and :8083 each count their
    own -- a floor of the real total, which is why the brake sits well below 5000."""
    day = date.today().isoformat()
    with _count_lock:
        return sum(n for (_t, d), n in _counts.items() if d == day)


def satellite_enabled(variant, tenant=None):
    """Is there imagery for this tenant? Never for a public demo: its one account is
    shared with the whole internet, and every tile is paid (T2461)."""
    return bool(provider()[1]) and variant in VARIANTS and not public_demo.is_public(tenant)


def _variant_or_404(variant, tenant):
    if not satellite_enabled(variant, tenant):
        raise HTTPException(status_code=404, detail="Satellite layer is not enabled")


# ── Routes ───────────────────────────────────────────────────────────────────
@router.get("/map/layers")
def map_layers(current=Depends(get_current_user)):
    tenant = (current or {}).get("tenant_id")
    on = satellite_enabled("satellite", tenant) and imagery_ok()
    # T2739: a day that is used up is a day with the street map, not a map full of errors.
    capped = on and not day_open(tenant)
    on = on and not capped
    return {"satellite": on, "provider": provider()[0] if on else None, "variants": list(VARIANTS) if on else [], "maxZoom": MAX_Z, "capped": capped}


class ImageryUnavailable(Exception):
    """The provider answered something other than a tile or a hole, or the network failed."""


class DayUsedUp(ImageryUnavailable):
    """No more pictures today: this company's share, or the pool of all (map_day_pool)."""


def day_open(tenant):
    """May this company still get a satellite picture today?"""
    return (tenant_tiles_today(tenant) < TILES_PER_TENANT_PER_DAY
            and (provider()[0] != "esri" or map_day_pool.is_open(tenant)))


class ViewportCapReached(ImageryUnavailable):
    """The workspace has used today's viewport calls."""


def fetch_tile(variant, z, x, y, tenant=None):
    """One satellite tile -> (bytes, content_type, cache_control).

    The ONE implementation behind both the browser's proxy route and the printed
    route map (pdf_map, T2282 part 2), so a hole is filled the same way on screen
    and on paper. Raises ImageryUnavailable; the caller decides what that means
    (502 for the browser, a grey square on paper). Assumes the key is present and
    the variant known -- the callers check that first."""
    source, key = provider()
    if _verdict((source, key)) is False:
        raise ImageryUnavailable("refused a moment ago")

    def fetch(tz, tx, ty, force=False):
        sess = get_session(variant, key, force=force)
        return _http.get("%s/v1/2dtiles/%d/%d/%d" % (_BASE, tz, tx, ty),
                         params={"session": sess, "key": key}, timeout=_TIMEOUT)

    def get(tz, tx, ty):
        """(bytes, type, cache-control), or None for a hole."""
        if source == "esri":
            if not map_day_pool.take(tenant):     # every question to Esri counts, a hole too
                raise DayUsedUp("day limit")
            got = _esri_tile(key, map_esri.IMAGERY, tz, tx, ty)
            if got:
                count_tile(tenant)
            return got
        r = fetch(tz, tx, ty)
        # A session Google has retired early answers 400/401/403: renew once.
        if r.status_code in (400, 401, 403):
            r = fetch(tz, tx, ty, force=True)
        if r.status_code not in (200, 404):
            log.warning("map_tiles tile status=%s z=%d body=%s", r.status_code, tz, r.text[:200])
            raise ImageryUnavailable("status %s" % r.status_code)
        if r.status_code == 404:
            return None
        count_tile(tenant)
        return (r.content, r.headers.get("Content-Type") or "image/jpeg",
                r.headers.get("Cache-Control") or "private, max-age=3600")

    def finish(tile):
        # Google bakes the labels into its hybrid tiles; Esri keeps them in a service of its own.
        if source != "esri" or variant != "hybrid":
            return tile
        top = _esri_labels(key, z, x, y) if map_day_pool.take(tenant) else None
        if not top:
            return tile
        count_tile(tenant)
        try:
            return map_esri.with_labels(tile[0], [top]), "image/jpeg", tile[2]
        except (OSError, ValueError) as exc:
            log.warning("map_tiles labels not drawn err=%s", type(exc).__name__)
            return tile

    try:
        tile = get(z, x, y)
        if tile:
            return finish(tile)
        # Google has HOLES: measured on beta, 15/18295/10790 (central Warsaw) is 404
        # while its parent at z14 and its neighbours exist. A hole is a blank square
        # on the map and a console error; the parent's quarter, scaled up, is what
        # the eye expects. Up to PARENT_LEVELS up, then a transparent tile.
        for up in range(1, PARENT_LEVELS + 1):
            if z - up < 0:
                break
            pr = get(z - up, x >> up, y >> up)
            if pr:
                img = upscale_quadrant(pr[0], up, x, y)
                if img is not None:
                    return finish((img, "image/jpeg", pr[2]))
                break
    except requests.RequestException as exc:
        log.warning("map_tiles fetch failed z=%d x=%d y=%d err=%s", z, x, y, type(exc).__name__)
        raise ImageryUnavailable(type(exc).__name__) from exc
    except HTTPException as exc:      # createSession refused (get_session raises 502)
        raise ImageryUnavailable(str(exc.detail)) from exc
    # No imagery here at all: an empty tile, not an error -- the base map is simply
    # blank there, exactly as Google draws it.
    return _EMPTY_PNG, "image/png", "private, max-age=3600"


@router.get("/map/tiles/{variant}/{z}/{x}/{y}")
def map_tile(variant: str, z: int, x: int, y: int, current=Depends(get_current_user)):
    tenant = (current or {}).get("tenant_id")
    _variant_or_404(variant, tenant)
    if not (0 <= z <= MAX_Z) or not (0 <= x < 2 ** z) or not (0 <= y < 2 ** z):
        raise HTTPException(status_code=400, detail="Tile out of range")
    _user_rate.require(caller_key(current), "Too many map tiles requested. Wait a few seconds.")
    if tenant_tiles_today(tenant) >= TILES_PER_TENANT_PER_DAY:
        raise _day_used_up()   # a clear answer, never a silent blank; the map goes back to the street map
    try:
        data, ctype, cache = fetch_tile(variant, z, x, y, tenant=tenant)
    except DayUsedUp:
        raise _day_used_up() from None
    except ImageryUnavailable:
        return _imagery_down()
    return Response(content=data, media_type=ctype, headers={"Cache-Control": cache})


def _day_used_up():
    return HTTPException(status_code=429, detail="The satellite pictures of today are used up. They are back after midnight.")


PARENT_LEVELS = 3
# 1x1 transparent PNG; the <img> stretches it over the tile.
_EMPTY_PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082")


def upscale_quadrant(parent_bytes, up, x, y):
    """The part of a parent tile `up` levels higher that covers tile (x, y),
    scaled back to 256 px. None when the image cannot be decoded."""
    try:
        from io import BytesIO
        from PIL import Image
        im = Image.open(BytesIO(parent_bytes)).convert("RGB")
        n = 1 << up
        side = im.width // n
        ox, oy = (x % n) * side, (y % n) * side
        out = im.crop((ox, oy, ox + side, oy + side)).resize((im.width, im.height), Image.BILINEAR)
        buf = BytesIO()
        out.save(buf, "JPEG", quality=85)
        return buf.getvalue()
    except (OSError, ValueError, ImportError) as exc:
        log.warning("map_tiles upscale failed err=%s", type(exc).__name__)
        return None


def max_zoom_for(rects, n, s, e, w):
    """Highest maxZoom among Google's maxZoomRects that intersect the view.
    Rects are {maxZoom, north, south, east, west}; a rect crossing the
    antimeridian (west > east) is treated as covering both sides."""
    best = 0
    for r in rects or []:
        try:
            rn, rs, re_, rw = float(r["north"]), float(r["south"]), float(r["east"]), float(r["west"])
            mz = int(r["maxZoom"])
        except (KeyError, TypeError, ValueError):
            continue
        if rs > n or rn < s:
            continue
        if rw <= re_ and (rw > e or re_ < w):
            continue
        best = max(best, mz)
    return best or None


_vp_lock = threading.Lock()
_vp_cache = {}   # rounded key -> (t, payload); attribution changes slowly
_VP_TTL = 600
_VP_MAX = 2000


@router.get("/map/viewport/{variant}")
def map_viewport(
    variant: str,
    zoom: int = Query(..., ge=0, le=MAX_Z),
    north: float = Query(..., ge=-90, le=90),
    south: float = Query(..., ge=-90, le=90),
    east: float = Query(..., ge=-180, le=180),
    west: float = Query(..., ge=-180, le=180),
    current=Depends(get_current_user),
):
    """The copyright line Google requires on screen for this view, plus the
    highest zoom it has imagery for here (the frontend's maxNativeZoom)."""
    tenant = (current or {}).get("tenant_id")
    _variant_or_404(variant, tenant)
    _viewport_rate.require(caller_key(current), "Too many map requests. Wait a few seconds.")
    try:
        return viewport_info(variant, zoom, north, south, east, west, tenant)
    except ViewportCapReached:
        raise HTTPException(status_code=429, detail="Daily map limit of this workspace is reached. It resets at midnight.")
    except ImageryUnavailable:
        return _imagery_down()


def _imagery_down():
    """T2481 (GlitchTip #396/#397): the provider refused us or is down. That is the
    provider's state, already logged where it was heard (createSession / tile /
    viewport warnings) and remembered as a verdict, so /layers hides the option.
    A RETURNED 503 says so to the browser; a RAISED 5xx was an error event per map
    tile -- 18.12 Google's EEA refusal filed five of them in one minute."""
    return JSONResponse({"detail": "Satellite imagery unavailable"}, status_code=503,
                        headers={"Retry-After": "60", "Cache-Control": "no-store"})


def viewport_info(variant, zoom, north, south, east, west, tenant=None):
    """{"copyright", "maxZoom"} for a view -- shared by the route above and the
    printed map. Cached per rounded view; a miss is counted for `tenant` and refused
    past VIEWPORTS_PER_TENANT_PER_DAY (T2461). Raises ImageryUnavailable."""
    source, key = provider()
    ck = (source, variant, zoom, round(north, 2), round(south, 2), round(east, 2), round(west, 2))
    now = time.time()
    with _vp_lock:
        hit = _vp_cache.get(ck)
        if hit and now - hit[0] < _VP_TTL:
            return hit[1]
    if _bump(_vp_counts, tenant, "viewports") > VIEWPORTS_PER_TENANT_PER_DAY:   # counted first: parallel calls cannot slip past
        raise ViewportCapReached("daily cap")
    if source == "esri":
        payload = {"copyright": map_esri.credit(_http, variant, zoom, north, south, east, west),
                   "maxZoom": map_esri.MAX_NATIVE_Z}
        return _keep_viewport(ck, now, payload)
    if _verdict((source, key)) is False:
        raise ImageryUnavailable("refused a moment ago")
    try:
        def _ask(force=False):
            return _http.get(_BASE + "/tile/v1/viewport",
                             params={"session": get_session(variant, key, force=force), "key": key,
                                     "zoom": zoom, "north": north, "south": south,
                                     "east": east, "west": west}, timeout=_TIMEOUT)
        r = _ask()
        if r.status_code in (400, 401, 403):   # T2410: a retired session is renewed once, as tiles do
            r = _ask(force=True)
    except requests.RequestException as exc:
        log.warning("map_tiles viewport failed err=%s", type(exc).__name__)
        raise ImageryUnavailable(type(exc).__name__) from exc
    except HTTPException as exc:      # createSession refused
        raise ImageryUnavailable(str(exc.detail)) from exc
    if r.status_code != 200:
        log.warning("map_tiles viewport status=%s body=%s", r.status_code, r.text[:200])
        raise ImageryUnavailable("status %s" % r.status_code)
    data = r.json()
    payload = {"copyright": data.get("copyright") or "",
               "maxZoom": max_zoom_for(data.get("maxZoomRects"), north, south, east, west)}
    return _keep_viewport(ck, now, payload)


def _keep_viewport(ck, now, payload):
    with _vp_lock:
        if len(_vp_cache) >= _VP_MAX:
            _vp_cache.clear()
        _vp_cache[ck] = (now, payload)
    return payload
