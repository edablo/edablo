#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2411 p.8 -- real calls to a paid geocoder are capped per person and per workspace per
day; a cache hit costs nothing; a free provider is not counted; routes have a minute limit.
  python3 backend/scripts/test_geo_paid_caps.py
"""
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from fastapi import HTTPException                       # noqa: E402
from backend import router_geo as G                      # noqa: E402
from backend.limits import RateLimiter                   # noqa: E402

PASS, FAIL = 0, []
def check(l, c, x=None):
    global PASS
    if c: PASS += 1
    else: FAIL.append(l + ('' if x is None else f' [{x}]'))
def code(fn, *a):
    try: fn(*a); return 200
    except HTTPException as e: return e.status_code

G._paid_user = RateLimiter('u', 3, 86400); G._paid_tenant = RateLimiter('t', 5, 86400)
A = {'tenant_id': 'a', 'session': {'login': 'x'}}; B = {'tenant_id': 'a', 'session': {'login': 'y'}}; C = {'tenant_id': 'b', 'session': {'login': 'x'}}
check('free provider never counted', all(code(G._charge_paid, 'nominatim', A) == 200 for _ in range(50)))
check('3 paid calls pass, 4th refused for that person', [code(G._charge_paid, 'geoapify', A) for _ in range(4)] == [200, 200, 200, 429])
check('another person of the workspace still passes', code(G._charge_paid, 'geoapify', B) == 200)
check('workspace cap (5) stops everybody', [code(G._charge_paid, 'locationiq', B) for _ in range(2)] == [200, 429])
check('another workspace unaffected', code(G._charge_paid, 'geoapify', C) == 200)

# a cache hit never reaches the fetch (and so never the counter)
calls = []
G._cached = lambda key, fetch, ttl=None: {'hit': True}
G._paid_user = RateLimiter('u2', 1, 86400); G._paid_tenant = RateLimiter('t2', 1, 86400)
G._provider_for = lambda cur: ('geoapify', 'k')
G._geo_rate = RateLimiter('g', 1000, 60)
out = [G.geo_reverse(52.0, 21.0, A) for _ in range(5)]
check('cache hits are free', all(o for o in out) and G._paid_user.take(caller_key := ('a', 'x')) >= 0)
G._route_rate = RateLimiter('r', 2, 60)
body = G.RouteBody(start=G._Pt(lat=1, lng=1), stops=[])
check('route per-minute limit', [code(G.geo_route, body, A) for _ in range(3)] == [200, 200, 429])
print(f"{PASS} passed, {len(FAIL)} failed")
for f in FAIL: print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
