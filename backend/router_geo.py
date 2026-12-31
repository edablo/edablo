# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_geo.py — T829: geocoding proxy for the Location field.
#
# The provider sits BEHIND this proxy so (a) the browser never talks to it
# directly, (b) results are cached on disk, (c) outbound calls are throttled,
# and (d) the provider can be swapped WITHOUT touching the frontend or the
# stored records -- the panel only ever sees {label, lat, lng}.
#
# Provider selection (T829 S4), highest priority first:
#   GEO_PROVIDER__<TENANT> / GEO_API_KEY__<TENANT>   per-tenant override
#   GEO_PROVIDER          / GEO_API_KEY             instance default
#   nominatim                                        built-in fallback
# <TENANT> is the tenant id upper-cased with non-alphanumerics as underscores
# (northwind -> GEO_PROVIDER__EDABLO). A keyed provider without its key silently falls
# back to Nominatim, so a typo in .env degrades service instead of breaking it.
#
# Google Maps stays out of this list on purpose: its terms cap caching of
# lat/lng at 30 days while the panel stores coordinates permanently in the
# record; only place IDs may be kept indefinitely.

import contextvars
import logging
import os
import re
import threading
import time
from contextlib import contextmanager, nullcontext

import requests
from fastapi import APIRouter, Depends, HTTPException, Query
from typing import Literal, Optional

from pydantic import BaseModel, Field

from . import public_demo
from .deps import get_current_user
from .limits import RateLimiter, caller_key   # T2410
from .observability.swallow import swallowed
# The User-Agent, the outbound pacing and the disk cache are shared with the
# printed map's tile fetch (T1425) -- they used to be copied there by hand.
from .geo_common import CACHE_ROOT, LANG, MIN_GAP, UA, PacingBusy, cached, pace
from .route_order import (MAX_STOPS, best_order, insert_cheapest, local_drive, local_trip,
                          matrix_from, nn_seed, off_road, parse_osrm_route, parse_osrm_trip)

router = APIRouter()

# T1425: the cache lives OUTSIDE the repo tree. It used to be
# backend/geo_cache/, i.e. inside whichever tree imported this module, so the
# edit tree, the DEV serving tree and LIVE each geocoded the same addresses
# separately, and the serving tree collected gitignored data that a deploy's
# `reset --hard` never cleans.
_CACHE_DIR = os.environ.get("EDABLO_GEO_CACHE") or os.path.join(CACHE_ROOT, "_geocache")
# What actually bounds the disk: every logged-in user can mint new keys, so the
# cap is a quota, not a tuning knob. ~128 MB is far more than the working set
# (measured: 49 files / 208 KB after months on DEV) and far less than the volume.
_MAX_FILES, _MAX_BYTES = 20000, 128 * 1024 * 1024
# Geocoding entries never go stale -- a street does not move, and the file is
# deleted to force a refresh. A ROAD PLAN does: OSRM's graph is rebuilt from OSM,
# so a plan kept forever would outlive the roads it was solved on.
_ROUTE_TTL = 7 * 24 * 3600


# T2336: the geocoders are asked with a short leash and get a cooldown after a
# network failure. 11.12 (wingtip) the PRIMARY provider timed out at 8 s and
# the search answered 502 "Geocoder unavailable" -- the user saw an error, and
# every such 5xx became a GlitchTip issue. An upstream outage is weather, not a
# bug: the answer is 200 with degraded=True (the editor then says "type the
# address and press Enter"), logged as a WARNING -- a breadcrumb, not an issue
# (sentry_backend: event_level=ERROR; swallow() logs at ERROR, so it is NOT used).
_PROVIDER_TIMEOUT = 5
_PROVIDER_COOLDOWN = 30
_log = logging.getLogger("edablo.geo")


# T2505: the language of the answers follows the panel of the person who asks (`lang` on the
# two routes): a Pole reads "Niemcy", somebody with an English panel "Germany". Without it,
# or with GEO_LANGUAGE set by the operator, the server's own language, as before.
_lang = contextvars.ContextVar("geo_language", default=LANG)
_PANEL_LANGS = {"en": "en", "pl": "pl,en", "de": "de,en", "es": "es,en", "it": "it,en"}


def _set_language(lang):
    """Use the panel's language for this request; returns the ending of its cache keys
    (empty for the server's own language, so the answers remembered so far stay in use)."""
    want = _PANEL_LANGS.get(str(lang or "").strip().lower())
    if not want or (os.environ.get("GEO_LANGUAGE") or "").strip():
        want = LANG
    _lang.set(want)
    return "" if want == LANG else "|" + want[:2]


def _photon_lang():
    """Photon knows these; "default" = the local name, which is what a Polish panel gets."""
    lang = _lang.get()[:2]
    return lang if lang in ("en", "de") else "default"


def _get(provider, url, params, timeout=8):
    pace(provider)
    r = requests.get(url, params=params, timeout=timeout,
                     headers={"User-Agent": UA, "Accept-Language": _lang.get()})
    r.raise_for_status()
    return r.json()


def _pt(label, lat, lng):
    """One result in the panel's shape, or None when the row is unusable."""
    try:
        la, ln = float(lat), float(lng)
    except (TypeError, ValueError):
        return None
    if abs(la) > 90 or abs(ln) > 180 or not label:
        return None
    return {"label": str(label), "lat": round(la, 6), "lng": round(ln, 6)}


# T2357: an own Nominatim server (NOMINATIM_URL). The one-request-a-second rule belongs to
# the public service, so an own server is only paced like the other fast ones.
_NOMINATIM_PUBLIC = "https://nominatim.openstreetmap.org"
_NOMINATIM_URL = (os.environ.get("NOMINATIM_URL") or _NOMINATIM_PUBLIC).strip().rstrip("/")
if _NOMINATIM_URL != _NOMINATIM_PUBLIC:
    MIN_GAP["nominatim"] = 0.05
# The prefix search (Photon). `off` = addresses never leave for the public service.
_PHOTON_URL = (os.environ.get("PHOTON_URL") or "https://photon.komoot.io").strip().rstrip("/")


# ── Provider adapters ───────────────────────────────────────────────────────
# search(q, limit, key) -> [{label, lat, lng}]      reverse(lat, lng, key) -> label|None

def _nominatim_search(q, limit, key):
    rows = _get("nominatim", _NOMINATIM_URL + "/search",
                {"q": q, "format": "jsonv2", "limit": limit, "addressdetails": 0}, timeout=_PROVIDER_TIMEOUT)
    return [p for p in (_pt(r.get("display_name"), r.get("lat"), r.get("lon")) for r in rows or []) if p]


def _nominatim_reverse(lat, lng, key):
    r = _get("nominatim", _NOMINATIM_URL + "/reverse",
             # T2010: zoom 18 = building. 17 is "major and minor streets", so a
             # click on a house came back as the street without its number.
             {"lat": lat, "lon": lng, "format": "jsonv2", "addressdetails": 0, "zoom": 18}, timeout=_PROVIDER_TIMEOUT)
    return (r or {}).get("display_name") or None


def _locationiq_search(q, limit, key):
    rows = _get("locationiq", "https://us1.locationiq.com/v1/search",
                {"key": key, "q": q, "format": "json", "limit": limit, "accept-language": _lang.get()},
                timeout=_PROVIDER_TIMEOUT)
    return [p for p in (_pt(r.get("display_name"), r.get("lat"), r.get("lon")) for r in rows or []) if p]


def _locationiq_reverse(lat, lng, key):
    r = _get("locationiq", "https://us1.locationiq.com/v1/reverse",
             {"key": key, "lat": lat, "lon": lng, "format": "json", "accept-language": _lang.get()},
             timeout=_PROVIDER_TIMEOUT)
    return (r or {}).get("display_name") or None


def _geoapify_features(payload):
    for f in (payload or {}).get("features") or []:
        props = f.get("properties") or {}
        yield props.get("formatted"), props.get("lat"), props.get("lon")


def _geoapify_search(q, limit, key):
    data = _get("geoapify", "https://api.geoapify.com/v1/geocode/search",
                {"text": q, "limit": limit, "lang": _lang.get()[:2], "apiKey": key}, timeout=_PROVIDER_TIMEOUT)
    return [p for p in (_pt(*row) for row in _geoapify_features(data)) if p]


def _geoapify_reverse(lat, lng, key):
    data = _get("geoapify", "https://api.geoapify.com/v1/geocode/reverse",
                {"lat": lat, "lon": lng, "lang": _lang.get()[:2], "apiKey": key}, timeout=_PROVIDER_TIMEOUT)
    for label, _la, _ln in _geoapify_features(data):
        if label:
            return label
    return None


# T2010: Photon (komoot, OSM data) matches word PREFIXES -- "testowo plac
# przyja" finds Plac Zielony, where Nominatim needs whole words and answers
# nothing. It is not a provider of its own: geo_search asks it only when the
# main provider came back empty, so finished addresses still go to Nominatim.
def _photon_label(p):
    house = " ".join(x for x in (p.get("street"), p.get("housenumber")) if x)
    name = p.get("name")
    if name and house and (name == p.get("street") or name in house):
        name = None
    town = " ".join(x for x in (p.get("postcode"), p.get("city") or p.get("locality")) if x)
    parts = [x for x in (name, house, town, p.get("country")) if x]
    seen, out = set(), []
    for x in parts:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return ", ".join(out)


# T2330: Photon is an OPTIONAL helper asked on every keystroke pause, so it gets a
# short leash. 9.12 (wingtip) it hung for the full 8 s five times in two
# minutes; suggestions came late or not at all while the user kept typing. After a
# failure it is skipped for _PHOTON_COOLDOWN s, so the next keystrokes do not each
# pay the timeout again.
_PHOTON_TIMEOUT = 3
_PHOTON_COOLDOWN = 60
# provider name -> time.monotonic() until which it is not asked over the network
_down_until = {}
_down_lock = threading.Lock()   # T2410: written from threadpool threads
# T2410: autocomplete types a few characters a second; 120 a minute per person is
# far above a person and far below a loop that burns the geocoder's paid key.
_geo_rate = RateLimiter("geocoding", 120, 60)

# T2411 p8: a minute limit does not protect a monthly paid key -- 120 a minute is 170 000
# a day. What is counted here is a REAL call to a paid provider (a cache miss; a cache
# hit costs nothing), per person and per workspace per day. Measured read-only on LIVE
# 2026-12-17: the whole instance wrote at most 100 new geocode entries on its busiest day
# (446 files since 2026-09-06), so the defaults are 4x and 15x that. Raise them in .env:
# GEO_PAID_DAILY_USER / GEO_PAID_DAILY_TENANT. A route solve is ONE slot on a shared
# server and one new file on the shared disk: its own per-person minute limit and a
# per-workspace daily cap of NEW plans (the quota that keeps one tenant from evicting
# the others' cache).
def _env_int(name, default):
    try:
        return max(1, int(os.environ.get(name) or default))
    except ValueError:
        return default


_paid_user = RateLimiter("geo paid per user", _env_int("GEO_PAID_DAILY_USER", 400), 86400)
_paid_tenant = RateLimiter("geo paid per workspace", _env_int("GEO_PAID_DAILY_TENANT", 1500), 86400)
_route_rate = RateLimiter("geo route", _env_int("GEO_ROUTE_PER_MINUTE", 30), 60)
_route_new_user = RateLimiter("geo route new plans per user", _env_int("GEO_ROUTE_NEW_DAILY_USER", 700), 86400)
_route_new_tenant = RateLimiter("geo route new plans", _env_int("GEO_ROUTE_NEW_DAILY_TENANT", 1000), 86400)


def _charge_paid(provider, current):
    """Count one real call to a paid provider; 429 over the daily cap. Free providers pass."""
    if not _PROVIDERS.get(provider, {}).get("needs_key"):
        return
    # the person first: one who is over their own cap must not burn the workspace's allowance
    _paid_user.require(caller_key(current), "You have used today's address lookups. Try again tomorrow.")
    _paid_tenant.require((current or {}).get("tenant_id"),
                         "This workspace has used today's address lookups. Try again tomorrow or ask the owner.")


def _guarded(provider, ck, fetch, cooldown, failed, where, busy_ok=False):
    """_cached(ck, fetch) that never raises on an upstream failure (T2330, T2336).

    During a provider's cooldown a cached answer is still served, a network call
    is not (a fetch returning None is neither stored nor returned as a hit). A
    network error starts the cooldown. Either way the provider lands in `failed`
    and the caller gets None -- "could not ask", which is not "nothing found".
    PacingBusy (the outbound queue is too long) is degraded only when `busy_ok`;
    otherwise it stays the 429 it is, and it starts no cooldown."""
    if time.monotonic() < _down_until.get(provider, 0.0):
        hit = _cached(ck, lambda: None)
        if hit is None:
            failed.append(provider)
        return hit
    try:
        return _cached(ck, fetch)
    except requests.RequestException as exc:
        # T2734: 400 and 404 speak of this text (LocationIQ: no such address), not of the service
        if getattr(getattr(exc, "response", None), "status_code", None) in (400, 404):
            return None      # deny-ok: "no such address", an answer and no permission
        with _down_lock:
            _down_until[provider] = time.monotonic() + cooldown
        failed.append(provider)
        _log.warning("[geo] %s degraded: provider=%s error=%s (cooldown %ss)",
                     where, provider, type(exc).__name__, cooldown)
        return None
    except PacingBusy:
        if not busy_ok:
            raise
        failed.append(provider)
        _log.warning("[geo] %s degraded: provider=%s error=PacingBusy", where, provider)
        return None


def _photon_search(q, limit, key=None):
    if _PHOTON_URL.lower() == "off":
        return []
    data = _get("photon", _PHOTON_URL + "/api/", {"q": q, "limit": limit, "lang": _photon_lang()},
                timeout=_PHOTON_TIMEOUT)
    rows = []
    for f in (data or {}).get("features") or []:
        coords = (f.get("geometry") or {}).get("coordinates") or [None, None]
        rows.append(_pt(_photon_label(f.get("properties") or {}), coords[1], coords[0]))
    out, seen = [], set()
    for p in rows:
        if p and p["label"] not in seen:
            seen.add(p["label"])
            out.append(p)
    return out


_PROVIDERS = {
    "nominatim": {"search": _nominatim_search, "reverse": _nominatim_reverse, "needs_key": False},
    "locationiq": {"search": _locationiq_search, "reverse": _locationiq_reverse, "needs_key": True},
    "geoapify": {"search": _geoapify_search, "reverse": _geoapify_reverse, "needs_key": True},
}


def _env_suffix(tenant_id):
    return re.sub(r"[^A-Z0-9]", "_", str(tenant_id or "").upper())


def _provider_for(current):
    """(name, key) for this request's tenant. Never raises; worst case Nominatim."""
    if public_demo.is_public((current or {}).get("tenant_id")):   # T2461: anonymous traffic spends no paid key
        return "nominatim", ""
    suffix = _env_suffix((current or {}).get("tenant_id"))
    name = (os.environ.get("GEO_PROVIDER__" + suffix) if suffix else None) \
        or os.environ.get("GEO_PROVIDER") or "nominatim"
    name = name.strip().lower()
    key = (os.environ.get("GEO_API_KEY__" + suffix) if suffix else None) \
        or os.environ.get("GEO_API_KEY") or ""
    cfg = _PROVIDERS.get(name)
    if not cfg or (cfg["needs_key"] and not key):
        return "nominatim", ""
    return name, key


def _cached(key, fetch, ttl=None):
    """This router's disk cache: the shared implementation, bound by our quota."""
    return cached(_CACHE_DIR, key, fetch, ttl=ttl,
                  max_files=_MAX_FILES, max_bytes=_MAX_BYTES)


# T2010: Polish addresses carry the FLAT after the building -- "24/10",
# "24 m. 10", "24 lok. 10". No geocoder knows flats, and Nominatim answers such a
# query with nothing at all, so the flat is cut before the provider sees it. The
# panel keeps the text the user typed (a delivery needs the flat); only the
# coordinates come from the geocoder.
_FLAT_SLASH = re.compile(r"(\d+[^\W\d_]?)\s*/\s*\d+[^\W\d_]?\b")
_FLAT_WORD = re.compile(r"(\d[^\W\d_]?)\s*,?\s*(?:(?:m|lok|lokal|mieszk|apt)\.\s*|\s(?:m|lok|lokal|mieszk|apt)\s+)\d+[^\W\d_]?\b",
                        re.IGNORECASE)
# The house number: digits (and one letter) right after a word, closing a comma
# segment. A postcode ("00-001 Testowo") is preceded by digits and followed by a
# word, so it never matches.
_HOUSE = re.compile(r"(?<=[^\W\d_])\s+\d+[^\W\d_]?(?=\s*(?:,|$))")


def _strip_flat(q):
    """'plac Zielony 24/10, Testowo' -> 'plac Zielony 24, Testowo'."""
    out = _FLAT_SLASH.sub(r"\1", q)
    out = _FLAT_WORD.sub(r"\1", out)
    return re.sub(r"\s{2,}", " ", out).strip()


def _strip_house(q):
    """'plac Zielony 24, Testowo' -> 'plac Zielony, Testowo'; None if no number."""
    out = _HOUSE.sub("", q, count=1)
    return out.strip() if out != q else None


@router.get("/geo/search")
def geo_search(
    q: str = Query(..., min_length=2, max_length=200),
    limit: int = Query(5, ge=1, le=10),
    current=Depends(get_current_user),
    lang: Optional[str] = None,
):
    """Forward geocoding: free-text address -> up to `limit` candidates.

    `query` is what the provider was actually asked and `normalized` says it
    differs from `q` (flat cut, or the street fallback below). When the building
    is not in the map either, the street alone is asked and those rows carry
    approx=True -- a pin on the right street beats no pin at all.

    T2330: `degraded` says a helper geocoder failed (timeout, down) on the way,
    so an empty list means "could not ask", not "no such address" -- the editor
    then tells the user to type the address and press Enter."""
    _geo_rate.require(caller_key(current), "Too many address lookups. Wait a moment.")
    provider, key = _provider_for(current)
    tail = _set_language(lang)
    typed = q.strip()
    if not typed:        # T2734: nothing to ask anybody
        return {"results": [], "provider": provider, "query": "", "normalized": False, "degraded": False}
    failed = []

    def ask(text):
        ck = "s%s|%s|%d|%s" % (tail, provider, limit, text.lower())     # T2734: the language before the text
        def fetch():
            _charge_paid(provider, current)   # a miss only: a cache hit never gets here
            return _PROVIDERS[provider]["search"](text, limit, key)
        return _guarded(provider, ck, fetch, _PROVIDER_COOLDOWN, failed, "geo_search") or []

    def ask_prefix(text):
        # Optional by nature: Photon down must not turn a "no matches" into an error.
        ck = "p%s|photon|%d|%s" % (tail, limit, text.lower())
        return _guarded("photon", ck, lambda: _photon_search(text, limit),
                        _PHOTON_COOLDOWN, failed, "geo_search.prefix", busy_ok=True) or []

    used = _strip_flat(typed) or typed
    results = ask(used)
    if not results:
        results = ask_prefix(used)
    if not results:
        street = _strip_house(used)
        if street and len(street) >= 3:
            rows = ask(street)
            if rows:
                used, results = street, [dict(r, approx=True) for r in rows]
    return {"results": results, "provider": provider,
            "query": used, "normalized": used != typed,
            "degraded": bool(failed) and not results}


@router.get("/geo/reverse")
def geo_reverse(
    lat: float = Query(..., ge=-90, le=90),
    lng: float = Query(..., ge=-180, le=180),
    current=Depends(get_current_user),
    lang: Optional[str] = None,
):
    """Reverse geocoding: coordinates -> one display label (or null)."""
    _geo_rate.require(caller_key(current), "Too many address lookups. Wait a moment.")
    provider, key = _provider_for(current)
    la, ln = round(lat, 5), round(lng, 5)
    # T2010: building-level answers need a building-sized key -- 4 decimals is
    # ~11 m, so neighbours shared one remembered address. "r2" also retires the
    # street-level (zoom 17) entries cached before this change.
    ck = "r2|%s|%s|%s" % (provider, la, ln) + _set_language(lang)
    # T2336: provider down -> no label (the pin stands without a map address),
    # degraded=True, never a 502. The answer is not cached.
    failed = []
    def fetch():
        _charge_paid(provider, current)   # a miss only
        return {"label": _PROVIDERS[provider]["reverse"](la, ln, key)}
    hit = _guarded(provider, ck, fetch, _PROVIDER_COOLDOWN, failed, "geo_reverse")
    if hit is None:
        return {"label": None, "degraded": True}
    return hit


# ── Route planning (T1233) ──────────────────────────────────────────────────
# Stop ORDERING is delegated to OSRM's /trip (a travelling-salesman solve over
# real road distances, with the start pinned and optionally the end), which
# also hands back the drawn line and per-leg distance/duration. The public
# demo server is the default; OSRM_URL points at a self-hosted instance for a
# tenant that outgrows it (URL is the only thing that changes). When the server
# is unreachable the panel still answers -- nearest-neighbour + 2-opt over
# great-circle distances, marked engine="local" so the widget says so.

_OSRM_URL = (os.environ.get("OSRM_URL") or "https://router.project-osrm.org").rstrip("/")

# T1425: how many plans this process solves at once, and how many one user may
# have in flight. One solve is up to three paced calls to a public routing
# server, so an unbounded number of them is an unbounded number of threads held
# out of the shared pool -- the pool every other synchronous route draws from.
# Over the limit the answer is 429; see geo_common for why excess bounces
# instead of queueing. A cache HIT never takes a slot: the limit guards the
# outbound work, and refusing an answer that is already on disk would be theatre.
#
# THREE is not a taste: pacing already caps 'osrm' at one call per 0.5 s, so the
# ceiling is ~0.67 plans/s however many solvers are admitted -- a fourth would
# only queue on the pacing and then be refused there anyway. It also keeps the
# two limits consistent: three solvers can hold at most three osrm calls in the
# queue, i.e. a 1.5 s wait, comfortably inside geo_common.MAX_WAIT. Raise both
# together or neither.
_PLAN_SLOTS, _PLAN_PER_USER = 3, 2
_plan_guard = threading.Lock()
_plan_total = 0
_plan_by_user = {}


def _plan_who(current):
    """Who is asking, for the per-user limit: the login inside its tenant. Two
    tenants with the same login are two users -- the session is minted per
    tenant, so the pair is the identity the rest of the backend uses too."""
    sess = (current or {}).get("session") or {}
    return ((current or {}).get("tenant_id"), sess.get("login"))


_FREE_STOPS = 30     # T2704: up to here a straight-line order takes well under a second


@contextmanager
def _plan_slot(current):
    """Hold one solve slot, or refuse with 429."""
    global _plan_total
    who = _plan_who(current)
    with _plan_guard:
        if _plan_total >= _PLAN_SLOTS or _plan_by_user.get(who, 0) >= _PLAN_PER_USER:
            raise HTTPException(status_code=429,
                                detail="Route planner busy, retry in a moment")
        _plan_total += 1
        _plan_by_user[who] = _plan_by_user.get(who, 0) + 1
    try:
        yield
    finally:
        with _plan_guard:
            _plan_total -= 1
            left = _plan_by_user.get(who, 0) - 1
            if left > 0:
                _plan_by_user[who] = left
            else:
                _plan_by_user.pop(who, None)


class _Pt(BaseModel):
    lat: float = Field(..., ge=-90, le=90)
    lng: float = Field(..., ge=-180, le=180)


class _Stop(_Pt):
    id: int


class RouteBody(BaseModel):
    start: _Pt
    end: _Pt | None = None          # None = open end (route stops at the last visit)
    round_trip: bool = False        # True = come back to start (end is ignored)
    strategy: Literal["time", "distance"] = "time"   # which matrix is optimised, see _osrm_plan
    order: list[int] | None = None   # T1372: drive THIS order; do not optimise at all
    insert_missing: bool = False     # T1372 S3: `order` may be a SUBSET; place the rest cheaply
    stops: list[_Stop] = Field(..., max_length=MAX_STOPS)


# T2542: the solver's answer for a run outside the area the routing server covers. A dict, so
# it is cached like a plan: asking again for the same stops cannot find new roads.
NO_ROADS = {"no_roads": True}


def _ck_pt(p):
    """One point inside a cache key. Five decimals is ~1.1 m -- the precision
    /geo/reverse already keys on, and finer than any stop a human placed."""
    return "%.5f,%.5f" % (p.lat, p.lng)


def _route_ck(body: RouteBody, has_end):
    """The cache key of one plan: the question, and nothing else.

    It used to be json.dumps(body.model_dump()), which keyed on FULL float
    precision -- two clicks a millimetre apart were two entries and two solves,
    and since any logged-in user chooses the coordinates, the key space had no
    bottom and the directory no cap. Rounding raises the hit rate; the quota in
    _cached is what bounds the disk. Naming the fields (instead of dumping the
    model) also means a field added to RouteBody later cannot silently join the
    key without someone deciding that it should."""
    return "t2|%s|%s|%s|%s|%s|%s|%s" % (   # T2542: "t2" leaves the cached 0 m plans behind
        body.strategy,
        "round" if body.round_trip else "open",
        _ck_pt(body.start),
        _ck_pt(body.end) if has_end else "-",
        ";".join("%d@%s" % (s.id, _ck_pt(s)) for s in body.stops),
        ",".join(str(i) for i in body.order) if body.order is not None else "-",
        "fit" if body.insert_missing else "-",
    )


def _pathstr(pts):
    return ";".join("%.6f,%.6f" % (p.lng, p.lat) for p in pts)


def _trip_seed(body: RouteBody, has_end, ids):
    """OSRM's own /trip order, as node indices (1..n), for use as ONE seed. Its
    answer is unrefined -- that is the whole reason for this ticket -- but it is
    a GOOD starting point: measured on 41 real stops it beat a nearest-neighbour
    seed by 7.2% on distance after both were refined. Returns None if unusable;
    the caller still has its own seed."""
    coords = [body.start] + list(body.stops) + ([body.end] if has_end else [])
    # T1559: an OPEN run cannot be expressed as a /trip question at all. OSRM
    # accepts `roundtrip=false` only when BOTH ends are pinned; with `source=first`
    # and no `destination` it answers 400 {"code":"NotImplemented"}. Measured on our
    # own server 2026-09-15: source=first&roundtrip=false -> 400, the same request
    # plus destination=last -> 200, and the same request without roundtrip=false ->
    # 200. So this is not a seed we lost -- it is a seed that never existed for open
    # runs, and asking for it cost a guaranteed-failing round trip.
    if not has_end and not body.round_trip:
        return None
    params = {"source": "first", "roundtrip": "true" if body.round_trip else "false",
              "overview": "false", "geometries": "geojson"}
    if has_end:
        params["destination"] = "last"
    # The docstring above promises "returns None if unusable; the caller still has
    # its own seed", and until now that promise held only for a well-formed answer:
    # an HTTP error escaped, left _osrm_plan, and was caught by geo_route as "the
    # routing server is down" -- so ONE optional seed failing downgraded the whole
    # plan to the straight-line fallback. /table is fetched BEFORE this call, so a
    # genuinely dead server still fails loudly there and reaches the same fallback
    # by the honest route.
    try:
        raw = _get("osrm", "%s/trip/v1/driving/%s" % (_OSRM_URL, _pathstr(coords)), params)
    except requests.RequestException as exc:
        return swallowed("router_geo._trip_seed", None, error=type(exc).__name__,
                         stops=len(body.stops))
    out = parse_osrm_trip(raw, ids, has_end)
    if not out or not out.get("order"):
        return None
    pos = {sid: k + 1 for k, sid in enumerate(ids)}
    try:
        return [pos[sid] for sid in out["order"]]
    except KeyError:
        return None


def _osrm_line(points, order_ids):
    """The drawn line and the legs of an ordered run. T2542: NO_ROADS when the server has no
    roads near one of the points; the caller then answers with straight lines and says why."""
    raw = _get("osrm", "%s/route/v1/driving/%s" % (_OSRM_URL, _pathstr(points)),
               {"overview": "simplified", "geometries": "geojson"})
    return dict(NO_ROADS) if off_road(raw) else parse_osrm_route(raw, order_ids)


def _osrm_fit(body: RouteBody, has_end, ids):
    """Keep the given order and slot the stops it does not mention into their
    cheapest positions (T1372 S3). This is what "Fit in" does when rows have
    appeared under a saved plan: the planner's sequence survives untouched and
    only the newcomers are placed. Needs the /table matrix, so it costs the same
    two calls a fresh plan does, minus the /trip seed -- there is nothing to seed."""
    n = len(body.stops)
    coords = [body.start] + list(body.stops) + ([body.end] if has_end else [])
    key = "distances" if body.strategy == "distance" else "durations"
    C = matrix_from(_get("osrm", "%s/table/v1/driving/%s" % (_OSRM_URL, _pathstr(coords)),
                         {"annotations": "duration,distance"}), key, len(coords))
    if C is None:
        return None
    pos = {sid: k + 1 for k, sid in enumerate(ids)}
    kept = [pos[i] for i in body.order]
    missing = [pos[i] for i in ids if i not in set(body.order)]
    end_node = (n + 1) if has_end else (0 if body.round_trip else None)
    idx = insert_cheapest(C, kept, missing, end_node)
    if sorted(idx) != list(range(1, n + 1)):
        return None
    ordered = [body.stops[i - 1] for i in idx]
    tail = [body.end] if has_end else ([body.start] if body.round_trip else [])
    return _osrm_line([body.start] + ordered + tail, [s.id for s in ordered])


def _osrm_plan(body: RouteBody, has_end, ids):
    """Order the run against REAL road costs, then draw it.

    Three calls, each doing one job: /trip for a good seed, /table for the cost
    matrix the refinement needs, /route for the line and the per-leg numbers of
    the order we actually chose. /trip alone is what shipped before, and it is a
    greedy insertion heuristic with no local refinement -- 446.3 km / 8 h 34 min
    where 2-opt + Or-opt over the same roads gives 330.7 km / 7 h 01 on the same
    41 stops. `strategy` picks WHICH matrix is optimised; the two answers really
    do differ, so it is a user choice rather than a constant."""
    n = len(body.stops)
    coords = [body.start] + list(body.stops) + ([body.end] if has_end else [])
    key = "distances" if body.strategy == "distance" else "durations"
    C = matrix_from(_get("osrm", "%s/table/v1/driving/%s" % (_OSRM_URL, _pathstr(coords)),
                         {"annotations": "duration,distance"}), key, len(coords))
    if C is None:
        return None
    end_node = (n + 1) if has_end else (0 if body.round_trip else None)
    seeds = [s for s in (_trip_seed(body, has_end, ids), nn_seed(C, n)) if s]
    idx = best_order(C, seeds, end_node)
    if not idx or sorted(idx) != list(range(1, n + 1)):
        return None
    ordered = [body.stops[i - 1] for i in idx]
    tail = [body.end] if has_end else ([body.start] if body.round_trip else [])
    return _osrm_line([body.start] + ordered + tail, [s.id for s in ordered])


def _osrm_drive(body: RouteBody, has_end, order_ids):
    """Draw and cost the run in the order GIVEN, with no optimisation (T1372).
    One call instead of three: the planner has already said what the sequence is,
    so there is nothing to solve -- /route alone answers with the line and the
    per-leg numbers. A manual order that came back re-optimised would silently
    undo the correction the planner just made by hand."""
    by_id = {s.id: s for s in body.stops}
    ordered = [by_id[i] for i in order_ids]
    tail = [body.end] if has_end else ([body.start] if body.round_trip else [])
    return _osrm_line([body.start] + ordered + tail, list(order_ids))


@router.post("/geo/route")
def geo_route(body: RouteBody, current=Depends(get_current_user)):
    """Order the stops of one run.

    A routing server that is DOWN is not a failure: the answer falls back to a
    local straight-line ordering and says so in `engine`. Being over CAPACITY is
    a different condition and gets a different answer -- 429 -- because handing
    back a straight-line plan dressed as a solved one is worse than asking for a
    retry a second later. _osrm_plan's own measurement is the argument: 446.3 km
    against 330.7 km over the same 41 stops."""
    _route_rate.require(caller_key(current), "Too many route plans. Wait a moment.")   # T2411 p8
    ids = [s.id for s in body.stops]
    if len(set(ids)) != len(ids):
        raise HTTPException(status_code=422, detail="Duplicate stop ids")
    has_end = body.end is not None and not body.round_trip
    end = (body.end.lat, body.end.lng) if has_end else None
    if body.round_trip:
        end = (body.start.lat, body.start.lng)
    stops = [s.model_dump() for s in body.stops]
    if not stops:
        return local_trip((body.start.lat, body.start.lng), [], end)
    # T1372: a given order is an instruction, not a hint. Validate it names every
    # stop exactly once -- a partial order would silently drop customers from the
    # run -- and then neither engine is allowed to reorder it.
    if body.order is not None:
        seen = set(body.order)
        if len(seen) != len(body.order) or not seen.issubset(set(ids)):
            raise HTTPException(status_code=422,
                                detail="order must name distinct stops of this run")
        # Without insert_missing an order that omits a stop would silently drop a
        # customer from the run, so the strict check stays the default.
        if not body.insert_missing and seen != set(ids):
            raise HTTPException(status_code=422,
                                detail="order must list every stop exactly once")
    def solve():
        # Inside the cache's fetch callback on purpose: a hit answers without
        # taking a slot, and only real outbound work is rationed.
        # T2734: the person first, so that one login leaves some of the day to the others
        _route_new_user.require(caller_key(current), "You have planned too many new routes today.")
        _route_new_tenant.require((current or {}).get("tenant_id"),
                                  "This workspace has planned too many new routes today.")   # T2411 p8: cache quota per workspace
        with _plan_slot(current):
            if body.order is not None:
                if body.insert_missing and set(body.order) != set(ids):
                    return _osrm_fit(body, has_end, ids)
                return _osrm_drive(body, has_end, body.order)
            return _osrm_plan(body, has_end, ids)

    def straight(**why):
        if body.order is not None:
            by_id = {s["id"]: s for s in stops}
            # Offline: keep the given order and append whatever it does not mention.
            # Appending rather than guessing a cheap slot -- straight-line distances
            # would place a newcomer confidently and probably wrongly, and the widget
            # already tells the user this run is a fallback.
            seq = list(body.order) + [i for i in ids if i not in set(body.order)]
            return {**local_drive((body.start.lat, body.start.lng), [by_id[i] for i in seq], end), **why}
        # T2704: ordering a long run is as heavy here as a solve, so it takes a place too
        with _plan_slot(current) if len(stops) > _FREE_STOPS else nullcontext():
            return {**local_trip((body.start.lat, body.start.lng), stops, end), **why}

    try:
        out = _cached(_route_ck(body, has_end), solve, ttl=_ROUTE_TTL)
        if out:
            return straight(reason="no_roads") if out.get("no_roads") else out   # T2542
    # silent-ok: routing server down -> local fallback below, marked engine=local
    except requests.RequestException:
        pass
    return straight()
