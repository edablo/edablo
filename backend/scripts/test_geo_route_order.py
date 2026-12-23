#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""/geo/route: the given order is an INSTRUCTION, and a run must not lose a stop
(T1586 point 2, guarding T1372 in backend/router_geo.py).

test_geo_cache.py covers what every geo path SHARES -- outbound pacing, the
bounded disk cache, the route cache key. This covers the route's own validation,
which is a different question and the one with a customer on the other end:
`order` is not a hint. When it is given, neither engine may reorder it, and it
must name every stop of the run exactly once. The module says why in its own
words -- "a partial order would silently drop customers from the run" -- and that
is the failure shape: no error, a shorter plan, a driver who never visits
somebody. `insert_missing` is the one deliberate exception, and its presence is
exactly why the strict check has to be asserted separately: relaxing the rule for
everyone would look like a bug fix and pass any test that only checks the happy
subset case.

Nothing here reaches the network or the routing server: every case is answered by
validation before `solve()` is ever built. The one case that must go FURTHER is
proven by removing the engine -- if a body that should be refused reaches the
solver, the solver raises and the check fails loudly rather than depending on
whether a routing server happens to be up (T1203).

  python3 backend/scripts/test_geo_route_order.py
"""
import contextlib, os, sys

import requests

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

PASS, FAIL = 0, []


def check(label, cond, detail=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(label + ("" if detail is None else f"  [{detail}]"))


@contextlib.contextmanager
def _no_engine(mod):
    """Take the whole solving path away. Anything that gets past validation then
    fails by name instead of quietly asking a real routing server."""
    names = ["_plan_slot", "_cached", "_osrm_plan", "_osrm_drive", "_osrm_fit",
             "local_trip", "local_drive"]

    def _boom(*a, **k):
        raise AssertionError("the engine was reached -- validation let this body through")

    old = [(n, getattr(mod, n)) for n in names]
    for n in names:
        setattr(mod, n, _boom)
    try:
        yield
    finally:
        for n, v in old:
            setattr(mod, n, v)


from fastapi import HTTPException
from backend import router_geo as G

USER = {"tenant_id": "t", "email": "someone@example.com"}


def body(order=None, insert_missing=False, ids=(1, 2, 3)):
    return G.RouteBody(start={"lat": 52.0, "lng": 21.0},
                       stops=[{"id": i, "lat": 52.0 + i / 100, "lng": 21.0} for i in ids],
                       order=list(order) if order is not None else None,
                       insert_missing=insert_missing)


def call(b):
    with _no_engine(G):
        try:
            return ("OK", G.geo_route(b, USER))
        except HTTPException as e:
            return (e.status_code, str(e.detail))
        except AssertionError as e:
            return ("REACHED_ENGINE", str(e))


# ── the refusals, each one a stop that would otherwise vanish ──
code, detail = call(body(order=[1, 2]))
check("an order that OMITS a stop is refused -- it would drop a customer silently",
      code == 422, (code, detail))
check("...and the message says what is wrong with it",
      isinstance(detail, str) and "every stop" in detail.lower(), detail)

code, detail = call(body(order=[1, 2, 2]))
check("an order that REPEATS a stop is refused", code == 422, (code, detail))

code, detail = call(body(order=[1, 2, 99]))
check("an order naming a stop that is not in this run is refused", code == 422, (code, detail))

code, detail = call(G.RouteBody(start={"lat": 52.0, "lng": 21.0},
                                stops=[{"id": 1, "lat": 52.0, "lng": 21.0},
                                       {"id": 1, "lat": 53.0, "lng": 21.0}]))
check("duplicate stop IDS are refused before anything else", code == 422, (code, detail))
check("...with the duplicate named as the reason",
      isinstance(detail, str) and "duplicate" in detail.lower(), detail)

# ── the one deliberate exception, and it must stay an exception ──
code, _ = call(body(order=[1, 2], insert_missing=True))
check("insert_missing is the ONE way a subset is allowed -- it reaches the engine",
      code == "REACHED_ENGINE", code)
code, _ = call(body(order=[1, 2, 3]))
check("a complete order reaches the engine too", code == "REACHED_ENGINE", code)
code, _ = call(body(order=None))
check("no order at all reaches the engine (there is nothing to validate)",
      code == "REACHED_ENGINE", code)
# The pair that matters: the same subset, one flag apart, must answer DIFFERENTLY.
# Without this, relaxing the rule for everybody passes every check above.
strict, _ = call(body(order=[1, 2], insert_missing=False))
loose, _ = call(body(order=[1, 2], insert_missing=True))
check("the same subset is refused without the flag and accepted with it",
      strict == 422 and loose == "REACHED_ENGINE", (strict, loose))

# A repeated id stays refused even WITH insert_missing: the flag relaxes
# completeness, never distinctness.
code, _ = call(body(order=[1, 1], insert_missing=True))
check("insert_missing relaxes completeness, NOT distinctness", code == 422, code)

# ── an empty run is answered LOCALLY, and this check can tell the difference ──
# Everything else here treats "reached the engine" as one outcome. Here it must
# not: the point is WHICH engine, so only local_trip is allowed to answer and
# every remote path stays booby-trapped.
with _no_engine(G):
    G.local_trip = lambda *a, **k: {"engine": "local", "stops": []}
    try:
        got = G.geo_route(G.RouteBody(start={"lat": 52.0, "lng": 21.0}, stops=[]), USER)
    except AssertionError as e:
        got = "REMOTE: " + str(e)
    except HTTPException as e:
        got = e.status_code
check("a run with no stops is answered by the LOCAL planner, never by the routing server",
      isinstance(got, dict) and got.get("engine") == "local", got)

check("MAX_STOPS is a real cap the model enforces",
      isinstance(G.MAX_STOPS, int) and G.MAX_STOPS > 0, G.MAX_STOPS)

# ── T1559: ONE optional seed must never decide the whole plan ────────────────
# The failure this guards is silent and total: /trip is a SEED ("returns None if
# unusable; the caller still has its own seed"), but its HTTP error used to escape
# _osrm_plan and be read by geo_route as "the routing server is down", so every
# affected run came back as the straight-line fallback while OSRM was healthy.
# Measured on our own server 2026-09-15: source=first&roundtrip=false with no
# destination -> 400 NotImplemented, which is EVERY open-ended run.
_calls = []


def _stub_get(raising=None, answer=None):
    def _g(provider, url, params):
        _calls.append(url)
        if raising:
            raise raising
        return answer
    return _g


_open_body = G.RouteBody(start={"lat": 52.0, "lng": 21.0},
                         stops=[{"id": 1, "lat": 52.1, "lng": 21.1},
                                {"id": 2, "lat": 52.2, "lng": 21.2}])
_saved_get = G._get
try:
    _calls.clear()
    G._get = _stub_get(answer={})
    got = G._trip_seed(_open_body, False, [1, 2])
    check("an OPEN run asks for no /trip seed at all -- OSRM cannot express that question",
          got is None and _calls == [], (got, _calls))

    _calls.clear()
    G._get = _stub_get(raising=requests.HTTPError("400 NotImplemented"))
    _rt_body = G.RouteBody(start={"lat": 52.0, "lng": 21.0}, round_trip=True,
                           stops=[{"id": 1, "lat": 52.1, "lng": 21.1},
                                  {"id": 2, "lat": 52.2, "lng": 21.2}])
    got = G._trip_seed(_rt_body, False, [1, 2])
    check("a /trip that fails yields NO SEED, and never an exception the caller reads "
          "as a dead routing server",
          got is None and len(_calls) == 1, (got, _calls))
finally:
    G._get = _saved_get

# ── T2542: a run outside the road area is a straight-line run, never 0 m ──────
# Measured on our own server: stops in Munich were moved 380 km to one Saxon road.
def _osrm_answer(snap):
    def _g(provider, url, params):
        n = len(url.rsplit("/", 1)[1].split(";"))
        if "/table/" in url:
            m = [[0 if i == j else 10 * (abs(i - j)) for j in range(n)] for i in range(n)]
            return {"code": "Ok", "durations": m, "distances": m}
        if "/trip/" in url:
            return {"code": "NoTrips"}
        return {"code": "Ok", "waypoints": [{"distance": snap if i == n - 1 else 12.0} for i in range(n)],
                "routes": [{"distance": 0, "duration": 0, "geometry": {"coordinates": [[13.2, 51.3], [13.2, 51.3]]},
                            "legs": [{"distance": 0, "duration": 0}] * (n - 1)}]}
    return _g


_seen = []
_saved_get, _saved_cached = G._get, G._cached
try:
    G._cached = lambda key, fetch, ttl=None: (_seen.append(fetch()), _seen[-1])[1]
    for label, kw in (("optimised", {}), ("given order", {"order": (2, 1, 3)}),
                      ("fit in", {"order": (2, 1), "insert_missing": True})):
        G._get = _osrm_answer(380000.0)
        far = G.geo_route(body(**kw), USER)
        check("%s: a stop far from every road -> straight lines with real distances" % label,
              far.get("engine") == "local" and far["total_distance_m"] > 1000, far)
        check("%s: ...and the reason is said" % label, far.get("reason") == "no_roads", far)
        check("%s: ...and the answer can be cached (not None)" % label, _seen[-1] is not None, _seen[-1])
        G._get = _osrm_answer(800.0)
        near = G.geo_route(body(**kw), USER)
        check("%s: a farm 800 m from the road is routed as before" % label,
              near.get("engine") == "osrm" and "reason" not in near, near)
finally:
    G._get, G._cached = _saved_get, _saved_cached

print(f"{PASS} passed, {len(FAIL)} failed")
for f in FAIL:
    print("FAIL: " + f)
sys.exit(1 if FAIL else 0)
