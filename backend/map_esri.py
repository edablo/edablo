# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/map_esri.py -- T2470: Esri World Imagery as the source of satellite pictures.
#
# Why a second source: Google gives no satellite tiles to projects made after 8 July 2025
# with a billing account in the EEA (403 on createSession). router_map_tiles uses Esri when
# ESRI_MAP_API_KEY is set and Google otherwise; caps, counting, hole filling and the routes
# are there, this file only knows how to talk to Esri.
#
# What the terms ask (ArcGIS Location Platform Agreement E204, 3.1 d, read 2026-12-19):
#   * cache only as the caching headers allow -> passed through, nothing is kept here;
#   * one request serves one person -> no shared tile cache;
#   * a static PDF is allowed;
#   * "Powered by Esri" and the data sources are shown on the map.
#
# Esri reports a refusal as HTTP 200 with {"error": {"code": 498}} in the body (measured),
# so an answer counts as a picture only when its type says image/.
import io
import json
import logging
import os
import threading
import time

import requests

log = logging.getLogger("edablo.map_esri")

ENV_KEY = "ESRI_MAP_API_KEY"
_BASE = "https://ibasemaps-api.arcgis.com/arcgis/rest/services/%s/MapServer/tile/%d/%d/%d"
IMAGERY = "World_Imagery"
LABELS = ("Reference/World_Transportation", "Reference/World_Boundaries_and_Places")
# Deepest zoom asked for. Measured 2026-12-19: Frankfurt (Oder) has 20, Warsaw 21, a Bavarian
# village 19; below that the hole is filled from the parent tile.
MAX_NATIVE_Z = 20
_TIMEOUT = 8


def api_key():
    return (os.environ.get(ENV_KEY) or "").strip()


class EsriError(Exception):
    """No picture. `refused` = the key or the account was turned down (expired key, used-up
    free allowance), as opposed to a hiccup."""

    def __init__(self, what, refused=False):
        super().__init__(what)
        self.refused = refused


def get_tile(http, key, service, z, x, y):
    """(bytes, content type, cache-control) of one 256 px tile, or None where Esri has none."""
    # blankTile=false: without it a hole is a grey "Map data not yet available" picture.
    r = http.get(_BASE % (service, z, y, x), params={"blankTile": "false", "token": key}, timeout=_TIMEOUT)
    if r.status_code == 404:
        return None
    ctype = r.headers.get("Content-Type") or ""
    if r.status_code == 200 and ctype.startswith("image/"):
        return r.content, ctype, r.headers.get("Cache-Control") or "private, max-age=3600"
    code = r.status_code
    if code == 200:
        try:
            code = int(r.json()["error"]["code"])
        except (ValueError, KeyError, TypeError):
            code = 0
    log.warning("map_esri %s z=%d status=%s code=%s", service, z, r.status_code, code)
    raise EsriError("code %s" % code, refused=code in (401, 403, 498, 499))


def with_labels(picture, overlays):
    """The satellite picture with transparent label tiles drawn over it, as JPEG."""
    from PIL import Image
    im = Image.open(io.BytesIO(picture)).convert("RGBA")
    for o in overlays:
        top = Image.open(io.BytesIO(o)).convert("RGBA")
        im.alpha_composite(top if top.size == im.size else top.resize(im.size))
    out = io.BytesIO()
    im.convert("RGB").save(out, "JPEG", quality=88)
    return out.getvalue()


# ── Credits ──────────────────────────────────────────────────────────────────
# Esri's public list of who made the pictures where (no key, 0.6 MB, changes rarely).
_CREDITS_URL = "https://static.arcgis.com/attribution/World_Imagery"
_GENERAL = ["Vantor", "Earthstar Geographics", "and the GIS User Community"]
_LABEL_SOURCES = ["HERE", "Garmin", "© OpenStreetMap contributors"]
_credits_lock = threading.Lock()
_credits = {"areas": None, "until": 0}


def _load(http):
    r = http.get(_CREDITS_URL, timeout=_TIMEOUT)
    if r.status_code != 200:
        raise ValueError("status %s" % r.status_code)
    out = []
    for c in json.loads(r.content.decode("utf-8-sig"))["contributors"]:
        for a in c["coverageAreas"]:
            s, w, n, e = a["bbox"]
            out.append((a["zoomMin"], a["zoomMax"], s, w, n, e, a.get("score") or 0, str(c["attribution"])))
    return out


def _areas(http):
    with _credits_lock:
        if time.time() < _credits["until"]:
            return _credits["areas"]
        _credits["until"] = time.time() + 600     # others do not wait for this download
    try:
        areas = _load(http)
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        log.warning("map_esri credits failed err=%s", type(exc).__name__)
        return _credits["areas"]                  # the last good list, or None
    with _credits_lock:
        _credits.update(areas=areas, until=time.time() + 24 * 3600)
    return areas


def credit(http, variant, zoom, north, south, east, west):
    """The line Esri requires on the map, for the area in view."""
    names = {}
    for z0, z1, s, w, n, e, score, name in _areas(http) or ():
        if z0 <= zoom <= z1 and s <= north and n >= south and (w <= east and e >= west or west > east):
            names[name] = max(score, names.get(name, 0))
    sources = sorted(names, key=lambda k: (-names[k], k)) or list(_GENERAL)
    if variant == "hybrid":
        sources += [s for s in _LABEL_SOURCES if s not in sources]
    return "Powered by Esri | Sources: " + ", ".join(["Esri"] + sources)
