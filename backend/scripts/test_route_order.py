#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# T1233 regression: stop ordering, both engines, headless and network-free.
#
# Two things are worth pinning. (1) The local fallback must produce a SANE
# order -- nearest-neighbour alone leaves the classic crossing, 2-opt removes
# it; the test uses four points on a line where the greedy order is provably
# wrong and the optimum is obvious. (2) The OSRM parser must map
# `waypoint_index` back to STOP IDS with the start (and end) pinned -- an
# off-by-one here would send the driver to the wrong customer first with every
# gate green. Auto-discovered by edablo-build-ok (backend/scripts/test_*.py).
import itertools
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from backend.route_order import (  # noqa: E402
    best_order, haversine_m, improve_order, insert_cheapest, local_drive, local_trip,
    matrix_from, nn_seed,
    parse_osrm_route, parse_osrm_trip, path_cost)

FAILS = []


def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        FAILS.append(label)


# Warsaw -> Krakow is ~252 km great-circle.
d = haversine_m((52.2297, 21.0122), (50.0647, 19.9450))
check("haversine Warsaw-Krakow ~252 km", 250_000 < d < 254_000)

# Five stops with a fixed end next to the start: greedy nearest-neighbour runs
# north and has to come all the way back; the optimum is checked by brute
# force over every permutation (5! = 120), so the assertion is against the
# true best, not against a hand-picked order.
stops = [{"id": 11, "lat": 1.0, "lng": 0.0}, {"id": 12, "lat": 10.0, "lng": 0.0},
         {"id": 13, "lat": 2.0, "lng": 0.3}, {"id": 14, "lat": 11.0, "lng": 0.2},
         {"id": 15, "lat": 5.0, "lng": -0.4}]
start, end = (0.0, 0.0), (0.0, 0.5)
pts = {s["id"]: (s["lat"], s["lng"]) for s in stops}


def tour(order):
    path = [start] + [pts[i] for i in order] + [end]
    return sum(haversine_m(path[k], path[k + 1]) for k in range(len(path) - 1))


best = min(tour(p) for p in itertools.permutations(pts))
res = local_trip(start, stops, end)
check("local engine tagged", res["engine"] == "local")
check("local order is a permutation of the stops", sorted(res["order"]) == sorted(pts))
check("local order is optimal on 5 stops (2-opt closed the crossing)",
      abs(tour(res["order"]) - best) < 1.0)
check("local legs = stops + 1 with a fixed end", len(res["legs"]) == len(stops) + 1)
check("local total = sum of legs", abs(res["total_distance_m"] - sum(l["distance_m"] for l in res["legs"])) < 0.5)
check("local geometry = start + stops + end", len(res["geometry"]) == len(stops) + 2)
check("local durations are unknown, not fake", res["total_duration_s"] is None)

open_res = local_trip(start, stops, None)
check("open end: legs = stops", len(open_res["legs"]) == len(stops))
check("empty run is empty, not an error", local_trip(start, [], None)["order"] == [])

# OSRM parser: inputs [start, A(1), B(2), C(3), end]; server says visit order
# start, C, A, B, end -> waypoint_index per INPUT: start 0, A 2, B 3, C 1, end 4.
payload = {"code": "Ok",
           "waypoints": [{"waypoint_index": 0, "trips_index": 0}, {"waypoint_index": 2, "trips_index": 0},
                         {"waypoint_index": 3, "trips_index": 0}, {"waypoint_index": 1, "trips_index": 0},
                         {"waypoint_index": 4, "trips_index": 0}],
           "trips": [{"distance": 1000.0, "duration": 600.0,
                      "legs": [{"distance": 250, "duration": 150}] * 4,
                      "geometry": {"type": "LineString", "coordinates": [[21.0, 52.0], [21.1, 52.1]]}}]}
r = parse_osrm_trip(payload, [1, 2, 3], has_end=True)
check("osrm order follows waypoint_index (C, A, B)", r and r["order"] == [3, 1, 2])
check("osrm geometry is lat,lng (swapped from GeoJSON)", r and r["geometry"][0] == [52.0, 21.0])
check("osrm legs and totals carried", r and len(r["legs"]) == 4 and r["total_duration_s"] == 600.0)
check("osrm engine tagged", r and r["engine"] == "osrm")
check("osrm rejects a non-Ok answer", parse_osrm_trip({"code": "NoRoute"}, [1], False) is None)
check("osrm rejects a waypoint count mismatch", parse_osrm_trip(payload, [1, 2], True) is None)
moved = {**payload, "waypoints": [dict(w) for w in payload["waypoints"]]}
moved["waypoints"][0]["waypoint_index"], moved["waypoints"][3]["waypoint_index"] = 1, 0
check("osrm rejects an answer that moved the start", parse_osrm_trip(moved, [1, 2, 3], True) is None)

# ── T1370: matrix refinement ────────────────────────────────────────────────
# The point of the ticket is that a good SEED is not a good ANSWER: OSRM /trip
# returns an unrefined order. These pin the refinement itself, network-free.

# Six stops on a circle, start at the centre-left. The optimum for a round trip
# is to walk the circle; a deliberately crossed seed must be repaired into it.
# Brute force (6! = 720) supplies the true best, so the assertion is against the
# optimum rather than against a hand-picked order.
import math as _m
ring = [(_m.cos(k * _m.pi / 3), _m.sin(k * _m.pi / 3)) for k in range(6)]
nodes = [(0.0, 0.0)] + ring
MC = [[_m.dist(a, b) for b in nodes] for a in nodes]
crossed = [1, 4, 2, 5, 3, 6]
true_best = min(itertools.permutations(range(1, 7)), key=lambda o: path_cost(MC, o, 0))
opt = improve_order(MC, crossed, 0)
check("improve_order reaches the brute-force optimum on a crossed seed",
      abs(path_cost(MC, opt, 0) - path_cost(MC, true_best, 0)) < 1e-9)
check("improve_order keeps the stop set intact", sorted(opt) == [1, 2, 3, 4, 5, 6])
check("improve_order never beats the true optimum",
      path_cost(MC, opt, 0) >= path_cost(MC, true_best, 0) - 1e-9)

# A seed is a starting point, not an authority: one that is not a permutation of
# the others must be skipped, or a malformed /trip answer could drop a customer.
good = nn_seed(MC, 6)
check("nn_seed visits every stop once", sorted(good) == [1, 2, 3, 4, 5, 6])
check("best_order ignores a seed with a missing stop",
      sorted(best_order(MC, [good, [1, 2, 3]], 0)) == [1, 2, 3, 4, 5, 6])
check("best_order ignores an empty seed", best_order(MC, [good, []], 0) is not None)
check("best_order is no worse than its best seed",
      path_cost(MC, best_order(MC, [crossed, good], 0), 0)
      <= min(path_cost(MC, crossed, 0), path_cost(MC, good, 0)) + 1e-9)

# An unreachable pair comes back as null. Left in, it compares smaller than every
# real cost and would silently route the driver down a road that does not exist.
tbl = {"code": "Ok", "durations": [[0, 1], [1, 0]], "distances": [[0, None], [1, 0]]}
check("matrix_from reads the requested annotation", matrix_from(tbl, "durations", 2) == [[0, 1], [1, 0]])
check("matrix_from rejects a null cell", matrix_from(tbl, "distances", 2) is None)
check("matrix_from rejects a wrong size", matrix_from(tbl, "durations", 3) is None)
check("matrix_from rejects a non-Ok answer", matrix_from({"code": "NoRoute"}, "durations", 2) is None)

rp = {"code": "Ok", "routes": [{"distance": 1234.0, "duration": 600.0,
      "legs": [{"distance": 600.0, "duration": 300.0}, {"distance": 634.0, "duration": 300.0}],
      "geometry": {"coordinates": [[21.0, 52.0], [21.1, 52.1]]}}]}
pr = parse_osrm_route(rp, [7, 9])
check("parse_osrm_route keeps the order it was given", pr and pr["order"] == [7, 9])
check("parse_osrm_route swaps geometry to lat,lng", pr and pr["geometry"][0] == [52.0, 21.0])
check("parse_osrm_route carries legs and totals",
      pr and len(pr["legs"]) == 2 and pr["total_distance_m"] == 1234.0)
check("parse_osrm_route rejects a geometry-less answer",
      parse_osrm_route({"code": "Ok", "routes": [{"legs": []}]}, [1]) is None)
check("parse_osrm_route rejects a non-Ok answer", parse_osrm_route({"code": "NoRoute"}, [1]) is None)


# ── T1372: a manual order is an instruction, not a hint ─────────────────────
# The offline fallback must NOT quietly re-optimise a sequence the planner set by
# hand -- that would undo the correction they just made, with no way to tell.
bad = [{"id": 21, "lat": 10.0, "lng": 0.0}, {"id": 22, "lat": 1.0, "lng": 0.0},
       {"id": 23, "lat": 11.0, "lng": 0.0}, {"id": 24, "lat": 2.0, "lng": 0.0}]
drv = local_drive((0.0, 0.0), bad, (0.0, 0.0))
check("local_drive keeps a deliberately bad order untouched", drv["order"] == [21, 22, 23, 24])
check("local_drive legs count arcs, not stops", len(drv["legs"]) == 5)
check("local_drive is tagged local", drv["engine"] == "local")
opt = local_trip((0.0, 0.0), bad, (0.0, 0.0))
check("local_trip on the same stops DOES reorder them", opt["order"] != drv["order"])
check("local_drive is the more expensive of the two, as it must be",
      drv["total_distance_m"] > opt["total_distance_m"])


# ── T1372 S3: fitting new stops into a plan someone settled by hand ─────────
# Five nodes on a line at x = 0(start),1,2,3,4. A saved order of [1,2,4] and a
# newcomer at 3 must land BETWEEN 2 and 4 -- and the kept sequence must come out
# in its original relative order, because re-optimising around a newcomer would
# undo the corrections that made the plan worth saving.
line = [0.0, 1.0, 2.0, 3.0, 4.0]
LC = [[abs(a - b) for b in line] for a in line]
fit = insert_cheapest(LC, [1, 2, 4], [3], None)
check("insert_cheapest puts the newcomer in its cheapest slot", fit == [1, 2, 3, 4])
check("insert_cheapest keeps every stop exactly once", sorted(fit) == [1, 2, 3, 4])

# A deliberately awkward kept order must survive verbatim: the newcomer moves,
# the planner's sequence does not.
kept = [4, 1, 2]
fit2 = insert_cheapest(LC, kept, [3], None)
check("insert_cheapest never reorders the kept sequence",
      [x for x in fit2 if x in kept] == kept)
check("insert_cheapest returns a full permutation", sorted(fit2) == [1, 2, 3, 4])

# Nothing to insert is a no-op, not a re-solve.
check("insert_cheapest with nothing missing is a no-op", insert_cheapest(LC, [4, 1, 2], [], None) == [4, 1, 2])

# With a closing arc home the cheapest slot can differ from the open case; what
# must hold either way is that the answer is complete and order-preserving.
fit3 = insert_cheapest(LC, [1, 2, 4], [3], 0)
check("insert_cheapest honours a closing arc", sorted(fit3) == [1, 2, 3, 4]
      and [x for x in fit3 if x in (1, 2, 4)] == [1, 2, 4])


print("\n%d failure(s)" % len(FAILS) if FAILS else "\nALL PASS")
sys.exit(1 if FAILS else 0)
