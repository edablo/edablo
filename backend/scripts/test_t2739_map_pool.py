#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2739 -- the day's Esri tiles are shared by all companies: one cannot take them all, a
restart and a second process count on, and a used-up day gives the street map. Offline.
  python3 backend/scripts/test_t2739_map_pool.py
"""
import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.environ['PANEL_DATA_DIR'] = tempfile.mkdtemp(prefix='t2739_')
os.environ.pop('PANEL_LIVE_DATA_DIR', None)

from fastapi import FastAPI                             # noqa: E402
from fastapi.testclient import TestClient               # noqa: E402
from backend import map_day_pool as P, pdf_images, pdf_map   # noqa: E402
from backend import router_map_tiles as M               # noqa: E402
from backend.deps import get_current_user               # noqa: E402

FAIL = []


def check(label, got, want=True):
    print(('  ok  ' if got == want else 'FAIL  ') + label + ('' if got == want else '  [%r, not %r]' % (got, want)))
    if got != want:
        FAIL.append(label)


def process():
    """The module as another process has it: the same file, a memory of its own."""
    spec = importlib.util.spec_from_file_location('backend.map_day_pool', P.__file__)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.POOL_PER_DAY, m.COMPANY_PER_DAY = P.POOL_PER_DAY, P.COMPANY_PER_DAY
    return m


def fresh(pool, company):
    P.POOL_PER_DAY, P.COMPANY_PER_DAY = pool, company
    P._state.update(day='', held={}, said=set(), own=None, file_after=0.0)
    with contextlib.suppress(FileNotFoundError):
        os.remove(P.path())


def drain(mod, company, limit=10 ** 4):
    n = 0
    while n < limit and mod.take(company):
        n += 1
    return n


print('-- the numbers --')
check('the longest month stays under the free allowance', P.POOL_PER_DAY * 31 < P.MONTH_FREE)
check('one company gets a part of a day, not the day', P.COMPANY_PER_DAY * 10 <= P.POOL_PER_DAY)

print('-- shares --')
fresh(300, 100)
out = io.StringIO()
with contextlib.redirect_stdout(out):
    got = {c: drain(P, c) for c in 'abcd'}
check('each company stops at its share, all together at the pool', got, {'a': 100, 'b': 100, 'c': 100, 'd': 0})
lines = [x for x in out.getvalue().splitlines() if 'DAY LIMIT' in x]
check('the journal says it once per limit', (len(lines), sum('of all companies' in x for x in lines)), (3, 1))
check('  and names the company', 'tenant=a' in lines[0])
check('closed for everybody', [P.is_open(c) for c in 'ad'], [False, False])

print('-- restart and the second process --')
fresh(1000, 100)
for _ in range(50):
    P.take('a')
again = process()
left = drain(again, 'a')
check('a restart does not start the day again (at most one step is lost)', 100 - 50 - P.STEP <= left <= 50)
check('two processes together stay inside the share', 50 + left + drain(P, 'a') <= 100)
P._state['day'] = '2000-01-01'
with open(P.path(), encoding='utf-8') as f:
    old = json.load(f)
with open(P.path(), 'w', encoding='utf-8') as f:
    json.dump(dict(old, day='2000-01-01'), f)
check('a new day is a full one', drain(P, 'a'), 100)

print('-- many at once --')
fresh(500, 400)
other, taken = process(), []
threads = [threading.Thread(target=lambda m=m, c=c: taken.append(drain(m, c))) for m in (P, other) for c in 'abab']
for t in threads:
    t.start()
for t in threads:
    t.join()
check('never more than the pool', sum(taken) <= 500 and sum(taken) >= 500 - 4 * P.STEP)

print('-- the file cannot be used --')
fresh(300, 100)
real, P.write_json_atomic = P.write_json_atomic, lambda *a: (_ for _ in ()).throw(PermissionError('x'))
out = io.StringIO()
with contextlib.redirect_stdout(out):
    got = drain(P, 'a')
check('the process counts for itself, with the same limit', got, 100)
check('  and says so once', out.getvalue().count('is not available'), 1)
P.write_json_atomic = real

print('-- the map --')
calls = []


class Resp:
    status_code, headers, text = 200, {'Content-Type': 'image/jpeg'}, ''
    from PIL import Image as _I
    _b = io.BytesIO()
    _I.new('RGB', (256, 256), (9, 99, 9)).save(_b, 'JPEG')
    content = _b.getvalue()

    def json(self):
        return {}


M._http = type('H', (), {'get': lambda self, url, **kw: calls.append(url) or Resp()})()
os.environ['ESRI_MAP_API_KEY'] = 'K'
M._note(('esri', 'K'), True, 3600)
me = {'tenant_id': 'a', 'session': {'login': 'x'}}
app = FastAPI()
app.include_router(M.router, prefix='/api')
app.dependency_overrides[get_current_user] = lambda: me
c = TestClient(app)
TILE = '/api/map/tiles/satellite/15/17710/10752'


def layers():
    r = c.get('/api/map/layers').json()
    return r['satellite'], r['capped'], r['variants']


fresh(300, 3)
check('offered', layers()[:2], (True, False))
check('the share of a company, then 429 and Esri is not asked', ([c.get(TILE).status_code for _ in range(4)], len(calls)), ([200, 200, 200, 429], 3))
check('  the next map is the street map, without a switcher', layers(), (False, True, []))
me['tenant_id'] = 'b'
check('  another company still has satellite', (layers()[0], c.get(TILE).status_code), (True, 200))
fresh(1, 5)
calls.clear()
r = c.get(TILE.replace('satellite', 'hybrid'))
check('the last tile without its names is still a picture', (r.status_code, len(calls)), (200, 1))
check('the pool of all is used up: nobody is offered satellite', layers()[0], False)

print('-- paper --')
route = {'geometry': [[52.328, 14.5299], [52.3284, 14.5303]], 'stops': [{'lat': 52.328, 'lng': 14.5299, 'n': 1}], 'base': 'satellite'}
pdf_images._DOC_TENANT.set('b')
streets = []


def street(*a):
    streets.append(a)


check('a used-up day prints the street map', pdf_map.satellite_imagery('satellite') is None)
fresh(300, 2)
check('  also when it ends in the middle of the sheet', bool(pdf_map.route_map_data_uri(route, fetch=street)) and len(streets) > 0)
fresh(300, 200)
streets.clear()
M.tiles_today = lambda: 10 ** 6
check('what others looked at does not take satellite off the paper', bool(pdf_map.route_map_data_uri(route, fetch=street)) and not streets)

print('\n%s' % ('FAILED: %d' % len(FAIL) if FAIL else 'all passed'))
sys.exit(1 if FAIL else 0)
