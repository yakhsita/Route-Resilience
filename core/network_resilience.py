"""Resilience of a street network: which roads carry the most trips and what happens when one closes.

Method (deterministic for a given seed):
* Sample trips between random intersections at least MIN_TRIP_M apart (straight line), shortest by length.
* Usage of a segment = number of sampled trips whose shortest path uses it (a sampled betweenness).
* Closure test: remove each of the most-used segments in turn and re-route the trips that used it.
  Report trips cut off, mean and worst detour, and the worst trip's before/after paths for the map.
* Single points of failure: bridges of the graph (an edge whose removal disconnects it) that cut off
  at least MIN_CUT_M of road, i.e. not just the end of a cul-de-sac.
The graph is undirected (one-way rules ignored), which suits walking and emergency access.
"""
import math
import random

import networkx as nx

from core.osm_area import haversine

MIN_TRIP_M = 400
MIN_CUT_M = 250


def _edge_key(graph, u, v):
    """Parallel edges: shortest-path routing uses the shortest one."""
    k = min(graph[u][v], key=lambda key: graph[u][v][key]["length"])
    return (u, v, k) if u <= v else (v, u, k)


def _path_edges(graph, nodes):
    return [_edge_key(graph, a, b) for a, b in zip(nodes, nodes[1:])]


def _coords(graph, edges, nodes):
    out = []
    for (u, v, k), a in zip(edges, nodes):
        c = graph.edges[u, v, k]["coords"]
        first = (graph.nodes[a]["x"], graph.nodes[a]["y"])
        c = c if (c[0][0], c[0][1]) == first else list(reversed(c))
        out.extend(c if not out else c[1:])
    return [[round(lat, 6), round(lon, 6)] for lon, lat in out]


def _road_label(data):
    return data.get("name") or "Unnamed {} road".format((data.get("highway") or "").replace("_link", " link").replace("_", " ")).replace("  ", " ")


def analyse(graph, trips=160, origins=32, closures=12, seed=1, core=None):
    """`core` (south, west, north, east): the area being reported. The graph should extend beyond it
    (a buffer) so roads cut at the edge of the area are not mistaken for dead ends or cut-off links;
    trips, closure candidates, single points of failure and statistics are limited to the core."""
    if graph.number_of_nodes() < 10:
        raise ValueError("Too few roads here for a network analysis.")
    rng = random.Random(seed)
    nodes = sorted(graph.nodes)
    pos = {n: (graph.nodes[n]["y"], graph.nodes[n]["x"]) for n in nodes}
    if core:
        s0, w0, n0, e0 = core
        in_core = lambda lat, lon: s0 <= lat <= n0 and w0 <= lon <= e0  # noqa: E731
    else:
        in_core = lambda lat, lon: True  # noqa: E731

    def edge_in_core(data):
        c = data["coords"][len(data["coords"]) // 2]
        return in_core(c[1], c[0])

    core_nodes = [n for n in nodes if in_core(*pos[n])]
    if len(core_nodes) < 10:
        raise ValueError("Too few roads here for a network analysis.")
    junctions = [n for n in core_nodes if graph.degree(n) >= 3] or core_nodes
    per_origin = max(1, trips // origins)
    sampled = []  # (origin, dest, length, edges)
    for origin in rng.sample(junctions, min(origins, len(junctions))):
        dist, paths = nx.single_source_dijkstra(graph, origin, weight="length")
        far = [n for n in junctions if n in dist and haversine(*pos[origin], *pos[n]) >= MIN_TRIP_M]
        for dest in rng.sample(far, min(per_origin, len(far))):
            sampled.append((origin, dest, dist[dest], _path_edges(graph, paths[dest]), paths[dest]))
    if not sampled:
        raise ValueError("The area is too small to sample trips.")
    usage = {}
    for *_, edges, _ in sampled:
        for e in edges:
            usage[e] = usage.get(e, 0) + 1

    # closure tests on the most-used segments
    results = []
    candidates = [e for e in sorted(usage, key=usage.get, reverse=True) if edge_in_core(graph.edges[e])]
    for edge in candidates[:closures]:
        u, v, k = edge
        data = graph.edges[u, v, k]
        view = nx.subgraph_view(graph, filter_edge=lambda a, b, key, e=edge: (min(a, b), max(a, b), key) != e)
        affected = [t for t in sampled if edge in t[3]]
        lost, ratios, worst = 0, [], None
        by_origin = {}
        for t in affected:
            by_origin.setdefault(t[0], []).append(t)
        for origin, group in by_origin.items():
            dist, paths = nx.single_source_dijkstra(view, origin, weight="length")
            for t in group:
                if t[1] not in dist:
                    lost += 1
                    score = math.inf
                    new = None
                else:
                    score = dist[t[1]] / t[2]
                    ratios.append(score)
                    new = paths[t[1]]
                if worst is None or score > worst[0]:
                    worst = (score, t, new)
        score, trip, new = worst
        results.append({
            "id": "{}-{}-{}".format(*edge), "name": _road_label(data), "highway": data.get("highway"),
            "length_m": round(data["length"]), "trips_using": usage[edge], "trips_cut_off": lost,
            "mean_detour_pct": round((sum(ratios) / len(ratios) - 1) * 100, 1) if ratios else None,
            "worst_detour_pct": None if not ratios else round((max(ratios) - 1) * 100, 1),
            "coords": [[round(lat, 6), round(lon, 6)] for lon, lat in data["coords"]],
            "example": {"before": _coords(graph, trip[3], trip[4]),
                        "after": _coords(graph, _path_edges(graph, new), new) if new else None,
                        "before_m": round(trip[2]), "after_m": round(trip[2] * score) if new else None},
        })

    # single points of failure
    simple = nx.Graph()
    for u, v, d in graph.edges(data=True):
        if simple.has_edge(u, v):
            simple[u][v]["count"] += 1
        else:
            simple.add_edge(u, v, count=1)
    total_m = sum(d["length"] for *_, d in graph.edges(data=True) if edge_in_core(d))
    spof = []
    for u, v in nx.bridges(simple):
        if simple[u][v]["count"] > 1 or not edge_in_core(graph.edges[_edge_key(graph, u, v)]):
            continue
        simple.remove_edge(u, v)
        side = min(nx.node_connected_component(simple, u), nx.node_connected_component(simple, v), key=len)
        simple.add_edge(u, v, count=1)
        cut_m = sum(d["length"] for a, b, d in graph.edges(side, data=True) if a in side and b in side)
        if cut_m < MIN_CUT_M:
            continue
        key = _edge_key(graph, u, v)
        data = graph.edges[key]
        spof.append({"id": "{}-{}-{}".format(*key), "name": _road_label(data), "cut_off_road_m": round(cut_m),
                     "cut_off_junctions": len(side), "length_m": round(data["length"]),
                     "coords": [[round(lat, 6), round(lon, 6)] for lon, lat in data["coords"]]})
    spof.sort(key=lambda s: -s["cut_off_road_m"])

    degrees = {n: graph.degree(n) for n in core_nodes}
    if core:
        area_km2 = (core[2] - core[0]) * 110.574 * (core[3] - core[1]) * 111.32 * math.cos(math.radians((core[0] + core[2]) / 2))
    else:
        lats = [p[0] for p in pos.values()]
        lons = [p[1] for p in pos.values()]
        area_km2 = (max(lats) - min(lats)) * 110.574 * (max(lons) - min(lons)) * 111.32 * math.cos(math.radians(sum(lats) / len(lats)))
    worst = max(results, key=lambda r: (r["trips_cut_off"], r["mean_detour_pct"] or 0)) if results else None
    straight = [haversine(*pos[t[0]], *pos[t[1]]) for t in sampled]
    stats = {
        "road_km": round(total_m / 1000, 1),
        "intersections": sum(1 for d in degrees.values() if d >= 3),
        "dead_ends": sum(1 for d in degrees.values() if d == 1),
        "segments": sum(1 for *_, d in graph.edges(data=True) if edge_in_core(d)),
        "area_km2": round(area_km2, 2),
        "intersection_density": round(sum(1 for d in degrees.values() if d >= 3) / max(area_km2, 0.01)),
        "link_node_ratio": round(graph.number_of_edges() / graph.number_of_nodes(), 2),  # whole buffered graph
        "circuity": round(sum(t[2] for t in sampled) / max(1.0, sum(straight)), 2),
        "trips": len(sampled),
        "single_points_of_failure": len(spof),
        "robustness_pct": round(100 * (1 - (worst["trips_cut_off"] / len(sampled))), 1) if worst else 100.0,
        "worst_closure": worst and worst["name"],
        "worst_mean_detour_pct": worst and worst["mean_detour_pct"],
    }
    peak = max(usage.values()) if usage else 1
    roads = []
    for u, v, k, d in graph.edges(keys=True, data=True):
        if not edge_in_core(d):
            continue
        key = (u, v, k) if u <= v else (v, u, k)
        roads.append({"id": "{}-{}-{}".format(*key), "name": d.get("name"), "highway": d.get("highway"),
                      "length_m": round(d["length"]), "usage": round(usage.get(key, 0) / peak, 3),
                      "coords": [[round(lat, 6), round(lon, 6)] for lon, lat in d["coords"]]})
    # neighbouring segments of one road are one corridor for planners: keep the worst segment's numbers
    corridors = {}
    for r in results:
        key = r["name"]
        if key not in corridors:
            corridors[key] = {**r, "segments": [r["coords"]], "segment_ids": [r["id"]]}
        else:
            corridors[key]["segments"].append(r["coords"])
            corridors[key]["segment_ids"].append(r["id"])
    return {"stats": stats, "critical": list(corridors.values()), "single_points_of_failure": spof[:15], "roads": roads,
            "method": {"trips": len(sampled), "closures_tested": len(results), "seed": seed,
                       "min_trip_m": MIN_TRIP_M, "min_cut_m": MIN_CUT_M, "graph": "undirected, largest connected component",
                       "buffered": bool(core)}}
