"""Offline walking-route fallback on a packed OpenStreetMap main-road network.

Used only when the public routers cannot be reached. It knows main roads
(motorway to tertiary) for Bengaluru, so trips start and end with a straight
walking connector to the nearest main-road junction. Results are labelled
``source = "offline_main_roads"`` so the UI can say so.
"""
import gzip
import heapq
import json
import math
from functools import lru_cache
from pathlib import Path

GRAPH_FILE = Path(__file__).resolve().parents[1] / "data" / "processed" / "bengaluru_main_roads.json.gz"
MAX_CONNECTOR_M = 2500
WALK_MPS = 5000 / 3600


class OfflineRoutingError(ValueError):
    pass


def _metres(a, b):
    dy = (b[0] - a[0]) * 110574
    dx = (b[1] - a[1]) * 111320 * math.cos(math.radians((a[0] + b[0]) / 2))
    return math.hypot(dx, dy)


@lru_cache(maxsize=1)
def _graph(path=str(GRAPH_FILE)):
    try:
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            data = json.load(handle)
    except OSError as error:
        raise OfflineRoutingError("The offline road network file is missing: " + path) from error
    adjacency = [[] for _ in data["nodes"]]
    for index, (u, v, length, _name, _mid) in enumerate(data["edges"]):
        adjacency[u].append((v, length, index, False))
        adjacency[v].append((u, length, index, True))
    return data, adjacency


def _nearest(nodes, point):
    best, best_d = None, float("inf")
    for i, node in enumerate(nodes):
        if abs(node[0] - point[0]) > 0.05 or abs(node[1] - point[1]) > 0.05:
            continue
        d = _metres(point, node)
        if d < best_d:
            best, best_d = i, d
    return best, best_d


def _blocked_edges(data, polygons):
    if not polygons:
        return set()
    from shapely.geometry import LineString, Polygon
    shapes = [Polygon(ring) for ring in polygons if len(ring) >= 3]
    blocked = set()
    for index, (u, v, _length, _name, mid) in enumerate(data["edges"]):
        coords = [data["nodes"][u], *mid, data["nodes"][v]]
        line = LineString([(lon, lat) for lat, lon in coords])
        if any(line.intersects(shape) for shape in shapes):
            blocked.add(index)
    return blocked


def _bearing(a, b):
    dx = (b[1] - a[1]) * math.cos(math.radians(a[0]))
    return math.degrees(math.atan2(dx, b[0] - a[0])) % 360


def _modifier(turn):
    turn = (turn + 540) % 360 - 180
    if abs(turn) < 25:
        return "straight"
    side = "right" if turn > 0 else "left"
    if abs(turn) < 60:
        return "slight " + side
    if abs(turn) > 150:
        return "uturn"
    return side


def offline_route(start, destination, exclude_polygons=None, path=None):
    """Return one OSRM-shaped walking route between (lat, lon) points."""
    data, adjacency = _graph(str(path or GRAPH_FILE))
    nodes, edges, names = data["nodes"], data["edges"], data["names"]
    s, s_gap = _nearest(nodes, start)
    t, t_gap = _nearest(nodes, destination)
    if s is None or t is None or max(s_gap, t_gap) > MAX_CONNECTOR_M:
        raise OfflineRoutingError("Offline routing covers Bengaluru main roads only; this point is too far from one.")
    blocked = _blocked_edges(data, exclude_polygons)
    dist, prev = {s: 0.0}, {}
    queue = [(0.0, s)]
    while queue:
        d, node = heapq.heappop(queue)
        if node == t:
            break
        if d > dist.get(node, float("inf")):
            continue
        for other, length, edge, reverse in adjacency[node]:
            if edge in blocked:
                continue
            nd = d + length
            if nd < dist.get(other, float("inf")):
                dist[other], prev[other] = nd, (node, edge, reverse)
                heapq.heappush(queue, (nd, other))
    if t not in dist:
        raise OfflineRoutingError("No offline main-road path connects these points.")
    chain, node = [], t
    while node != s:
        parent, edge, reverse = prev[node]
        chain.append((edge, reverse))
        node = parent
    chain.reverse()

    points = [list(start)]
    pieces = []  # (name, length, first point)
    if s_gap > 1:
        pieces.append(("", s_gap, list(start)))
    points.append(nodes[s])
    for edge, reverse in chain:
        u, v, length, name, mid = edges[edge]
        coords = [nodes[u], *mid, nodes[v]]
        if reverse:
            coords.reverse()
        pieces.append((names[name], length, coords[0]))
        points.extend(coords[1:])
    if t_gap > 1:
        pieces.append(("", t_gap, nodes[t]))
        points.append(list(destination))

    steps = []
    for name, length, first in pieces:
        if steps and steps[-1]["name"] == name:
            steps[-1]["distance"] += length
            continue
        steps.append({"name": name, "distance": length, "maneuver": {"type": "turn", "location": [first[1], first[0]]}})
    if steps:
        steps[0]["maneuver"]["type"] = "depart"
        for prev_step, step in zip(steps, steps[1:]):
            i = next((k for k, p in enumerate(points) if p[0] == step["maneuver"]["location"][1] and p[1] == step["maneuver"]["location"][0]), None)
            if i and 0 < i < len(points) - 1:
                step["maneuver"]["modifier"] = _modifier(_bearing(points[i], points[i + 1]) - _bearing(points[i - 1], points[i]))
    steps.append({"name": "", "distance": 0, "maneuver": {"type": "arrive", "location": [destination[1], destination[0]]}})
    total = s_gap + dist[t] + t_gap
    return {
        "distance": total,
        "duration": total / WALK_MPS,
        "geometry": {"type": "LineString", "coordinates": [[lon, lat] for lat, lon in points]},
        "legs": [{"steps": steps}],
        "source": "offline_main_roads",
        "connector_m": round(s_gap + t_gap),
    }
