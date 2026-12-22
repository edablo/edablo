#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2461 (R2-29) -- the map credit line (/map/viewport) is a Google call too: counted
and capped per workspace per day. And a PUBLIC DEMO tenant (one shared account,
anybody on the internet) never spends a paid key: no Google imagery on screen or in
print, and the free geocoder whatever the server is set to.
  python3 backend/scripts/test_t2461_map_caps_demo.py
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
_TMP = tempfile.mkdtemp(prefix='t2461_')
os.environ['PANEL_DATA_DIR'] = _TMP                     # before tenant_paths is imported
os.makedirs(os.path.join(_TMP, 'demo-public'))
with open(os.path.join(_TMP, 'demo-public', 'PUBLIC_DEMO.json'), 'w', encoding='utf-8') as fh:
    json.dump({'login': 'demo@x', 'password': 'p'}, fh)

from fastapi import FastAPI                             # noqa: E402
from fastapi.testclient import TestClient               # noqa: E402
from backend import pdf_images, pdf_map                 # noqa: E402
from backend import router_geo as G                     # noqa: E402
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


class Resp:
    status_code, content, headers, text = 200, b'JPEG', {'Content-Type': 'image/jpeg'}, ''

    def json(self):
        return {'copyright': '(c) Google', 'maxZoomRects': []}


google = []
M._http = type('H', (), {'get': lambda self, url, **kw: google.append(url) or Resp()})()
M.get_session = lambda *a, **kw: 'S'
os.environ[M.ENV_KEY] = 'K'

me = {'tenant_id': 'a', 'session': {'login': 'x'}}
app = FastAPI()
app.include_router(M.router, prefix='/api')
app.dependency_overrides[get_current_user] = lambda: me
c = TestClient(app)


def view(i):
    return c.get('/api/map/viewport/satellite?zoom=15&north=%.2f&south=1&east=2&west=1' % (2 + i / 100))


print('-- viewport: counted and capped per workspace --')
M.VIEWPORTS_PER_TENANT_PER_DAY = 3
codes = [view(i).status_code for i in range(5)]
check('3 new views pass, then 429', codes == [200, 200, 200, 429, 429], codes)
check('  and Google was asked 3 times', len(google) == 3, len(google))
check('  a view already known is still answered', view(0).status_code == 200 and len(google) == 3)
check('  tiles keep their own count', M.tenant_tiles_today('a') == 0 and c.get('/api/map/tiles/satellite/1/0/0').status_code == 200)
me['tenant_id'] = 'b'
check('another workspace is not held back', view(50).status_code == 200)
M.VIEWPORTS_PER_TENANT_PER_DAY = 10 ** 6
codes = [view(100 + i).status_code for i in range(200)]
check('one person cannot ask without end in a minute', 429 in codes and codes[0] == 200, codes.count(200))

print('-- the public demo spends no paid key --')
me.update(tenant_id='demo-public', session={'login': 'demo@x'})
google.clear()
check('layers: satellite is not offered', c.get('/api/map/layers').json()['satellite'] is False)
check('tile -> 404', c.get('/api/map/tiles/satellite/1/0/0').status_code == 404)
check('viewport -> 404', view(900).status_code == 404)
pdf_images._DOC_TENANT.set('demo-public')
check('printed map: no imagery provider', pdf_map.satellite_imagery('satellite') is None)
check('nothing reached Google', not google, google)
os.environ.update(GEO_PROVIDER='geoapify', GEO_API_KEY='paid')
check('geocoder: the free one', G._provider_for(me) == ('nominatim', ''), G._provider_for(me))
os.environ.update(GEO_PROVIDER__DEMO_PUBLIC='locationiq', GEO_API_KEY__DEMO_PUBLIC='paid')
check('  also with a per-tenant override', G._provider_for(me) == ('nominatim', ''))

print('-- everybody else as before --')
me['tenant_id'] = 'c'
check('layers: satellite offered', c.get('/api/map/layers').json()['satellite'] is True)
pdf_images._DOC_TENANT.set('c')
check('printed map: imagery', pdf_map.satellite_imagery('satellite') is not None)
check('geocoder: the configured one', G._provider_for(me) == ('geoapify', 'paid'))

print(f'\n{PASS} passed, {len(FAIL)} failed')
sys.exit(1 if FAIL else 0)
