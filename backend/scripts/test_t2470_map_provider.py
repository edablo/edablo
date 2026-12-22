#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2470 -- satellite is offered only while the provider accepts us, and Esri World
Imagery can stand in for Google (which refuses satellite to EEA accounts). Offline.
  python3 backend/scripts/test_t2470_map_provider.py
"""
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

import requests                                         # noqa: E402
from fastapi import FastAPI                             # noqa: E402
from fastapi.testclient import TestClient               # noqa: E402
from PIL import Image                                   # noqa: E402
from backend import integrations, pdf_map, router_integrations   # noqa: E402
from backend import router_map_tiles as M               # noqa: E402
from backend.deps import get_current_user               # noqa: E402

PASS, FAIL = 0, []


def check(label, cond, extra=None):
    global PASS
    if cond:
        PASS += 1
        print('  ok  ' + label)
    else:
        FAIL.append(label)
        print('FAIL  ' + label + ('' if extra is None else f'  [{extra}]'))


def picture(rgb, fmt='JPEG', mode='RGB', size=256):
    b = io.BytesIO()
    Image.new(mode, (size, size), rgb).save(b, fmt)
    return b.getvalue()


class Resp:
    def __init__(self, status=200, content=b'', ctype='image/jpeg', cache='max-age=86400'):
        self.status_code, self.content = status, content
        self.headers = {'Content-Type': ctype, 'Cache-Control': cache}
        self.text = content.decode('utf-8', 'replace')

    def json(self):
        return json.loads(self.content)


EEA = Resp(403, b'{\n "error": {"message": "satellite tiles and 3D tiles are not available for your account and region"}}', 'application/json')


class Http:
    """Every call to a provider is written down; `answer` decides what comes back."""
    def __init__(self, answer):
        self.calls, self.answer = [], answer

    def post(self, url, **kw):
        return self.get(url, **kw)

    def get(self, url, params=None, **kw):
        self.calls.append((url, dict(params or {})))
        r = self.answer(url)
        if isinstance(r, Exception):
            raise r
        return r


def start(answer, **env):
    for n in ('GOOGLE_MAP_TILES_API_KEY', 'ESRI_MAP_API_KEY'):
        os.environ.pop(n, None)
    os.environ.update(env)
    for store in ('_sessions', '_counts', '_vp_counts', '_vp_cache', '_verdicts'):
        getattr(M, store, {}).clear()
    M._http = Http(answer)
    if hasattr(M, 'map_esri'):
        M.map_esri._credits.update(areas=None, until=0)
    return M._http


app = FastAPI()
app.include_router(M.router, prefix='/api')
app.dependency_overrides[get_current_user] = lambda: {'tenant_id': 'a', 'session': {'login': 'x'}}
c = TestClient(app)
TILE = '/api/map/tiles/satellite/18/141200/84300'
VIEW = '/api/map/viewport/satellite?zoom=18&north=52.34&south=52.32&east=14.54&west=14.52'

print('-- Google refuses the account: no Satellite option, and no hammering --')
h = start(lambda url: EEA, GOOGLE_MAP_TILES_API_KEY='G')
r = c.get('/api/map/layers').json()
check('layers: satellite is not offered', r['satellite'] is False and r['variants'] == [], r)
for _ in range(3):
    c.get('/api/map/layers')
check('  the refusal is remembered (1 question, not 4)', len(h.calls) == 1, len(h.calls))
check('  a tile of an open map answers 503 without asking again', c.get(TILE).status_code == 503 and len(h.calls) == 1, len(h.calls))
if FAIL and not hasattr(M, 'map_esri'):
    sys.exit('the code before T2470')
M._verdicts.clear()
h.answer = lambda url: Resp(200, b'{"session": "S", "expiry": "9999999999"}', 'application/json')
check('  accepted later: offered again', c.get('/api/map/layers').json()['satellite'] is True)
h = start(lambda url: requests.ConnectionError('x'), GOOGLE_MAP_TILES_API_KEY='G')
check('Google unreachable: not offered, no 500', c.get('/api/map/layers').json()['satellite'] is False)
check('  asked again sooner than after a refusal', M.RETRY_DOWN < M.RETRY_REFUSED)

print('-- Esri --')
IMG, GREEN = picture((200, 30, 30)), picture((0, 160, 0, 255), 'PNG', 'RGBA')
CLEAR = picture((0, 0, 0, 0), 'PNG', 'RGBA')
CREDITS = '\ufeff' + json.dumps({'contributors': [
    {'attribution': 'GUGiK', 'coverageAreas': [{'zoomMin': 14, 'zoomMax': 23, 'score': 100, 'bbox': [49, 14, 55, 24]}]},
    {'attribution': 'Vantor', 'coverageAreas': [{'zoomMin': 14, 'zoomMax': 23, 'score': 80, 'bbox': [-80, -180, 80, 180]}]},
    {'attribution': 'Elsewhere', 'coverageAreas': [{'zoomMin': 0, 'zoomMax': 23, 'score': 100, 'bbox': [0, 0, 1, 1]}]}]})


def esri(url):
    if '/attribution/' in url:
        return Resp(200, CREDITS.encode(), 'text/plain')
    if 'Boundaries' in url:
        return Resp(200, GREEN, 'image/png')
    return Resp(200, CLEAR, 'image/png') if 'Transportation' in url else Resp(200, IMG)


h = start(esri, GOOGLE_MAP_TILES_API_KEY='G', ESRI_MAP_API_KEY='SECRET-e')
r = c.get('/api/map/layers').json()
check('with both keys Esri is used', r['satellite'] is True and r['provider'] == 'esri' and not any('google' in u for u, _p in h.calls), r)
r = c.get(TILE)
check('tile: the picture, with Esri\'s own cache time', r.status_code == 200 and r.content == IMG and r.headers['cache-control'] == 'max-age=86400')
url, params = h.calls[-1]
check('  row before column in the address', url.endswith('/World_Imagery/MapServer/tile/18/84300/141200'), url)
check('  a hole must answer 404, not a grey picture', params.get('blankTile') == 'false', params)
check('  the key is in no answer', 'SECRET' not in r.text and 'SECRET' not in str(r.headers) and 'SECRET' not in url)
check('  counted for the workspace', M.tenant_tiles_today('a') == 1)
r = c.get(TILE.replace('satellite', 'hybrid'))
px = Image.open(io.BytesIO(r.content)).convert('RGB').getpixel((9, 9))
check('hybrid: labels drawn over the picture', r.status_code == 200 and px[1] > 120 and px[0] < 60, px)
check('  three Esri tiles, three counted', M.tenant_tiles_today('a') == 4, M.tenant_tiles_today('a'))

h.answer = lambda url: Resp(404) if '/tile/20/' in url else esri(url)
r = c.get('/api/map/tiles/satellite/20/564800/337200')
check('a hole is filled from the parent tile', r.status_code == 200 and '/tile/19/168600/282400' in h.calls[-1][0], h.calls[-1][0])

h.answer = esri
r = c.get(VIEW).json()
check('credit: Powered by Esri + who made the pictures here', r['copyright'] == 'Powered by Esri | Sources: Esri, GUGiK, Vantor', r)
h.answer = lambda url: Resp(500) if '/attribution/' in url else esri(url)
M._vp_cache.clear(); M.map_esri._credits.update(areas=None, until=0)
r = c.get(VIEW)
check('  no credits file: the general line, never none', r.status_code == 200 and r.json()['copyright'].startswith('Powered by Esri | Sources: Esri, Vantor'), r.text)

print('-- Esri refuses with HTTP 200 and an error inside --')
BAD = Resp(200, b'{"error":{"code":498,"message":"Token Invalid."}}', 'application/json')
h = start(lambda url: BAD, ESRI_MAP_API_KEY='SECRET-e')
check('layers: not offered', c.get('/api/map/layers').json()['satellite'] is False)
h = start(esri, ESRI_MAP_API_KEY='SECRET-e')
c.get('/api/map/layers')
h.answer = lambda url: BAD
check('key expires in use: 503, never the error text as a picture', c.get(TILE).status_code == 503)
check('  and the next page no longer offers satellite', c.get('/api/map/layers').json()['satellite'] is False)
h = start(lambda url: BAD if 'Reference' in url else esri(url), ESRI_MAP_API_KEY='SECRET-e')
check('only the labels refused: the picture without them', c.get(TILE.replace('satellite', 'hybrid')).status_code == 200)

print('-- the cap of a workspace holds for Esri --')
h = start(esri, ESRI_MAP_API_KEY='SECRET-e')
for _ in range(M.TILES_PER_TENANT_PER_DAY):
    M.count_tile('a')
check('429 at the cap, Esri not asked', c.get(TILE).status_code == 429 and not h.calls)

print('-- paper --')
route = {'geometry': [[52.328, 14.5299], [52.3284, 14.5303]], 'stops': [{'lat': 52.328, 'lng': 14.5299, 'n': 1}], 'base': 'satellite'}
for env, logo in (({'ESRI_MAP_API_KEY': 'SECRET-e'}, False), ({'GOOGLE_MAP_TILES_API_KEY': 'G'}, True)):
    start(esri, **env)
    seen, real = [], pdf_map._google_logo
    pdf_map._google_logo = lambda: seen.append(1)
    M.viewport_info = (lambda keep: lambda *a: {'copyright': 'c', 'maxZoom': None} if logo else keep(*a))(M.viewport_info)
    M.get_session = lambda *a, **k: 'S'
    out = pdf_map.route_map_data_uri(route, fetch=lambda *a: None)
    pdf_map._google_logo = real
    check('printed map, %s: Google logo %s' % (next(iter(env)), 'drawn' if logo else 'not drawn'), out and bool(seen) is logo)

print('-- Integrations screen --')
row = lambda e: next(i for i in integrations.status(e) if i['id'] == 'satellite')    # noqa: E731
check('Esri key alone is enough', row({'ESRI_MAP_API_KEY': 'x'})['state'] == 'on' and 'Esri' in row({'ESRI_MAP_API_KEY': 'x'})['using'])
check('no key: the Esri one is asked for', row({})['missing'] == ['ESRI_MAP_API_KEY'])
start(esri, ESRI_MAP_API_KEY='SECRET-e')
check('Test: accepted', router_integrations._test_satellite({})[0] is True)
start(lambda url: BAD, ESRI_MAP_API_KEY='SECRET-e')
good, text = router_integrations._test_satellite({})
check('Test: refused, names Esri, no key', good is False and 'Esri' in text and 'SECRET' not in text, text)

print(f'\n{PASS} passed, {len(FAIL)} failed')
sys.exit(1 if FAIL else 0)
