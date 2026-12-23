# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/route_order.py -- T1233: ordering of delivery stops, engine-neutral.
#
# Three parts, kept apart on purpose:
#   * the REFINEMENT (T1370) -- path_cost/nn_seed/improve_order/best_order, 2-opt
#     + Or-opt over ANY cost matrix with the endpoints pinned. This is what turns
#     a seed into an answer, and both engines below go through it.
#   * the PARSERS -- parse_osrm_trip (a /trip answer, used only as a SEED now),
#     parse_osrm_route (the drawn line + per-leg numbers of an order already
#     chosen) and matrix_from (a /table matrix, rejecting unreachable pairs).
#   * local_trip() -- the same shape computed here over great-circle distances.
#     It is the FALLBACK for when the routing server is down, not a second
#     engine: straight-line legs, no durations, marked engine="local" so the
#     widget can say so. It shares the refinement above rather than keeping its
#     own copy, so the offline order cannot drift from the online one.
# Nothing in here touches the network, so the whole file is testable headless
# (backend/scripts/test_route_order.py).
#
# Shape returned by both (and by POST /api/geo/route):
#   {"engine": "osrm"|"local",
#    "order": [stop_id, ...],                 # stops only, in visiting order
#    "legs": [{"distance_m": float, "duration_s": float|None}, ...],
#             # one per arc driven: start->first stop, ..., [last stop->end]
#    "geometry": [[lat, lng], ...],           # polyline to draw
#    "total_distance_m": float, "total_duration_s": float|None}

import math

# T1717: raised from 98 on the maintainer's instruction 2026-09-14. The old ceiling was the PUBLIC
# demo server's default (100 coordinates including start and end); with our own OSRM
# (T1559) the server is started with --max-table-size/--max-trip-size 200, so the limit is
# now ours to choose. The maintainer's profile: drivers with up to 100 stops a day, so 98 rejected
# real work before OSRM ever saw it.
# ⚠ This number is MIRRORED in frontend/src/widgets/RouteMap/index.jsx (MAX_ROUTE_STOPS).
# Raising one alone produces "the server accepts it and the button will not" --
# frontend/scripts/test_route_stop_limit.cjs fails the pair apart.
MAX_STOPS = 150

_R = 6371008.8   # mean Earth radius, metres


def haversine_m(a, b):
    """Great-circle distance between two (lat, lng) pairs, in metres."""
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * _R * math.asin(math.sqrt(h))


# ── Matrix refinement (T1370) ────────────────────────────────────────────────
# OSRM /trip is a greedy insertion heuristic with no local refinement: whatever
# it returned is what the panel drew. Measured on 41 real stops around Testowo
# it left 98 km and 86 minutes on the table (446.3 km -> 330.7 km). What follows
# takes ANY seed order and improves it against a cost matrix -- real road costs
# from /table for the OSRM path, great-circle for the offline fallback.


def path_cost(C, order, end_node):
    """Cost of start -> order... -> end_node over matrix C. `end_node` is the
    node the run must finish at, or None for an open end."""
    total, cur = 0.0, 0
    for i in order:
        total += C[cur][i]
        cur = i
    if end_node is not None:
        total += C[cur][end_node]
    return total


def nn_seed(C, n_stops):
    """Greedy nearest-neighbour over nodes 1..n_stops, starting at node 0."""
    left, order, cur = set(range(1, n_stops + 1)), [], 0
    while left:
        i = min(left, key=lambda k: C[cur][k])
        left.discard(i)
        order.append(i)
        cur = i
    return order


def rounds_for(n):
    """How many refinement rounds are worth running for n stops.

    Measured 2026-09-14 at 150 stops, against the cost 6 rounds reaches:
        1 round   1.96 s   +17.8%
        2 rounds  4.23 s    +4.6%
        3 rounds  5.84 s    +0.31%
        6 rounds 10.77 s        --
    Three rounds land within a third of a percent of six, in 54% of the time. Below ~100
    stops the whole thing costs a few seconds either way, so nothing is gained by
    trimming and the extra rounds stay.
    ⚠ This exists because raising MAX_STOPS 98 -> 150 (T1717) nearly TRIPLED planning
    time: the optimiser is quadratic per round, two seeds are refined per plan, and three
    plans may run at once per process. Raising the ceiling without bounding the work would
    have bought the higher limit with a ~27 s plan, and nobody asked for that trade.
    """
    return 6 if n <= 100 else 3


def improve_order(C, order, end_node, max_rounds=None):
    """2-opt (segment reversal) + Or-opt (relocate a run of 1-3, either way round)
    with the endpoints pinned. Candidate costs are recomputed IN FULL on purpose:
    a road matrix is not symmetric (one-way streets), so the O(1) delta that is
    correct for a Euclidean 2-opt would misprice every reversal without saying so.
    `max_rounds` bounds the worst case; left unset it comes from rounds_for(n), which is
    measured rather than guessed. (An older note here said "1.8 s for 98 stops per seed";
    re-measured 2026-09-14 on this machine it is 4.6 s, so the figure had drifted from the
    hardware it was taken on -- and it was the figure the 98 ceiling was reasoned about.)"""
    order = list(order)
    n = len(order)
    if max_rounds is None:
        max_rounds = rounds_for(n)
    if n < 3:
        return order
    best = path_cost(C, order, end_node)
    rounds, changed = 0, True
    while changed and rounds < max_rounds:
        changed = False
        rounds += 1
        for i in range(n - 1):
            for j in range(i + 1, n):
                cand = order[:i] + order[i:j + 1][::-1] + order[j + 1:]
                c = path_cost(C, cand, end_node)
                if c + 1e-9 < best:
                    order, best, changed = cand, c, True
        for run in (1, 2, 3):
            for i in range(n - run + 1):
                seg, rest = order[i:i + run], order[:i] + order[i + run:]
                for k in range(len(rest) + 1):
                    for piece in (seg, seg[::-1]):
                        cand = rest[:k] + piece + rest[k:]
                        c = path_cost(C, cand, end_node)
                        if c + 1e-9 < best:
                            order, best, changed = cand, c, True
    return order


def insert_cheapest(C, order, missing, end_node):
    """Insert every node in `missing` into `order` at the position that adds the
    least cost, WITHOUT reordering what is already there (T1372 S3).

    That restriction is the whole point rather than a simplification: the sequence
    came from a planner who settled it by hand, so the newcomers are the only part
    we are entitled to place. Re-optimising around them would silently undo the
    corrections that made the run worth saving."""
    seq = list(order)
    for node in missing:
        best, at = None, None
        for pos in range(len(seq) + 1):
            c = path_cost(C, seq[:pos] + [node] + seq[pos:], end_node)
            if best is None or c < best:
                best, at = c, pos
        seq.insert(at, node)
    return seq


def best_order(C, seeds, end_node, max_rounds=None):
    """Refine every seed and keep the cheapest. More than one seed is not
    belt-and-braces: local search lands in a DIFFERENT optimum per seed, and on
    the 41-stop measurement the OSRM /trip seed beat nearest-neighbour by 7.2%
    on distance while nearest-neighbour beat it by 1.5% on duration. A seed that
    is empty, or not a permutation of the first one, is skipped rather than
    trusted -- a bad seed must not be able to smuggle in a wrong stop set."""
    want, best, best_cost = None, None, None
    for seed in seeds:
        if not seed:
            continue
        if want is None:
            want = sorted(seed)
        elif sorted(seed) != want:
            continue
        cand = improve_order(C, seed, end_node, max_rounds)
        c = path_cost(C, cand, end_node)
        if best_cost is None or c < best_cost:
            best, best_cost = cand, c
    return best


def local_drive(start, stops, end=None):
    """Legs and a straight line through the stops EXACTLY AS GIVEN -- no reordering.
    The offline counterpart of driving a manual order (T1372): when the planner has
    already said what the sequence is, the fallback must not quietly re-optimise it
    into a different run."""
    pts = [(s["lat"], s["lng"]) for s in stops]
    if not pts:
        return _empty("local")
    path = [start] + pts + ([end] if end is not None else [])
    legs = [{"distance_m": round(haversine_m(path[k], path[k + 1]), 1), "duration_s": None}
            for k in range(len(path) - 1)]
    return {
        "engine": "local",
        "order": [s["id"] for s in stops],
        "legs": legs,
        "geometry": [[round(p[0], 6), round(p[1], 6)] for p in path],
        "total_distance_m": round(sum(l["distance_m"] for l in legs), 1),
        "total_duration_s": None,
    }


def local_trip(start, stops, end=None):
    """start/end: (lat, lng) or None for an open end; stops: [{id, lat, lng}]."""
    pts = [(s["lat"], s["lng"]) for s in stops]
    if not pts:
        return _empty("local")
    # T1370: one refinement implementation for both engines. The fallback differs
    # only in the matrix it is handed -- great-circle here, real road costs when
    # /table answered -- so 2-opt/Or-opt cannot drift between the two paths.
    nodes = [start] + pts + ([end] if end is not None else [])
    C = [[haversine_m(a, b) for b in nodes] for a in nodes]
    end_node = (len(nodes) - 1) if end is not None else None
    idx = best_order(C, [nn_seed(C, len(pts))], end_node) or nn_seed(C, len(pts))
    order = [i - 1 for i in idx]
    path = [start] + [pts[i] for i in order] + ([end] if end is not None else [])
    legs = [{"distance_m": round(haversine_m(path[k], path[k + 1]), 1), "duration_s": None}
            for k in range(len(path) - 1)]
    return {
        "engine": "local",
        "order": [stops[i]["id"] for i in order],
        "legs": legs,
        "geometry": [[round(p[0], 6), round(p[1], 6)] for p in path],
        "total_distance_m": round(sum(l["distance_m"] for l in legs), 1),
        "total_duration_s": None,
    }


def _empty(engine):
    return {"engine": engine, "order": [], "legs": [], "geometry": [],
            "total_distance_m": 0.0, "total_duration_s": 0.0 if engine == "osrm" else None}


def parse_osrm_trip(payload, stop_ids, has_end):
    """OSRM /trip answer -> panel shape. Input coordinates were sent as
    [start, *stops, end?]; `waypoints[i].waypoint_index` says where input i
    landed in the trip. Returns None when the answer is unusable."""
    if not isinstance(payload, dict) or payload.get("code") != "Ok":
        return None
    trips = payload.get("trips") or []
    wps = payload.get("waypoints") or []
    n_in = 1 + len(stop_ids) + (1 if has_end else 0)
    if not trips or len(wps) != n_in:
        return None
    trip = trips[0]
    # position in trip -> input index
    by_pos = {}
    for i, w in enumerate(wps):
        pos = w.get("waypoint_index")
        if not isinstance(pos, int) or w.get("trips_index", 0) != 0:
            return None
        by_pos[pos] = i
    if sorted(by_pos) != list(range(n_in)) or by_pos[0] != 0:
        return None
    if has_end and by_pos[n_in - 1] != n_in - 1:
        return None
    order = []
    for pos in range(1, n_in - (1 if has_end else 0)):
        order.append(stop_ids[by_pos[pos] - 1])
    legs = [{"distance_m": round(float(l.get("distance") or 0), 1),
             "duration_s": round(float(l.get("duration") or 0), 1)}
            for l in trip.get("legs") or []]
    # roundtrip=true adds a closing leg back to start; the widget shows it as
    # the "-> end" arc, which for a round trip IS the start.
    coords = ((trip.get("geometry") or {}).get("coordinates") or [])
    geometry = [[round(float(c[1]), 6), round(float(c[0]), 6)] for c in coords if len(c) >= 2]
    return {
        "engine": "osrm",
        "order": order,
        "legs": legs,
        "geometry": geometry,
        "total_distance_m": round(float(trip.get("distance") or 0), 1),
        "total_duration_s": round(float(trip.get("duration") or 0), 1),
    }


def parse_osrm_route(payload, order_ids):
    """OSRM /route answer for an ALREADY ordered run -> panel shape. Used after
    the order has been refined against the /table matrix, so this only carries
    the drawn line and the per-leg numbers. Returns None when unusable."""
    if not isinstance(payload, dict) or payload.get("code") != "Ok":
        return None
    routes = payload.get("routes") or []
    if not routes:
        return None
    r = routes[0]
    legs = [{"distance_m": round(float(l.get("distance") or 0), 1),
             "duration_s": round(float(l.get("duration") or 0), 1)}
            for l in r.get("legs") or []]
    coords = ((r.get("geometry") or {}).get("coordinates") or [])
    geometry = [[round(float(c[1]), 6), round(float(c[0]), 6)] for c in coords if len(c) >= 2]
    if not geometry:
        return None
    return {
        "engine": "osrm",
        "order": list(order_ids),
        "legs": legs,
        "geometry": geometry,
        "total_distance_m": round(float(r.get("distance") or 0), 1),
        "total_duration_s": round(float(r.get("duration") or 0), 1),
    }


# T2542: a routing server with roads for a part of the world moves a point outside it to the
# nearest road it knows -- 380 km away, measured -- and all stops land on one spot: 0 m. A real
# address, a farm or a field is within a few hundred metres of a road.
MAX_SNAP_M = 5000


def off_road(payload):
    """True when an OSRM /route answer moved a point further than MAX_SNAP_M from its place."""
    return isinstance(payload, dict) and any(
        isinstance(w, dict) and float(w.get("distance") or 0) > MAX_SNAP_M
        for w in payload.get("waypoints") or [])


def matrix_from(payload, key, size):
    """Pull `durations` or `distances` out of an OSRM /table answer, or None when
    the answer is the wrong shape or has an unreachable pair. A single null cell
    is enough to reject: it would otherwise compare as smaller than every real
    cost and quietly pull the driver through a road that does not connect."""
    if not isinstance(payload, dict) or payload.get("code") != "Ok":
        return None
    C = payload.get(key)
    if not isinstance(C, list) or len(C) != size:
        return None
    for row in C:
        if not isinstance(row, list) or len(row) != size:
            return None
        for cell in row:
            if not isinstance(cell, (int, float)):
                return None
    return C
