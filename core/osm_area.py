"""Download OpenStreetMap roads for any area (Overpass API, several mirrors) and build a street graph.

Used by the city roads analyser (network resilience) and by ml.dataset (training labels).
Responses are cached under data/cache/osm/ so an area is downloaded once.

Slow or missing internet:
* downloads ask for gzip (5-10x less data) and try several mirrors with retries;
* when the machine has no network at all (DNS failure, firewall refusal) it stops after one round
  instead of retrying for minutes;
* any cached download that covers the area is reused, however old;
* local_roads() builds the network from data shipped with the project (the detailed Koramangala graph,
  or the Bengaluru main-road network) so the analysis still runs offline.
OSM data (c) OpenStreetMap contributors, ODbL.
"""
import gzip
import hashlib
import json
import math
import socket
import time
import urllib.parse
import urllib.request
from pathlib import Path

import networkx as nx

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "cache" / "osm"
MIRRORS = (
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)
USER_AGENT = "route-resilience/0.2 (road network analysis)"
ROAD_TYPES = ("motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential",
              "living_street", "service", "pedestrian", "motorway_link", "trunk_link", "primary_link",
              "secondary_link", "tertiary_link")
# Roads that form the public network. Service roads (driveways, parking aisles) are kept for
# image labels but left out of the network analysis, where they would only add dead ends.
NETWORK_TYPES = set(ROAD_TYPES) - {"service", "pedestrian"}
# Typical carriageway widths in Bengaluru, metres (used to draw image labels).
WIDTH_M = {"motorway": 16, "trunk": 14, "primary": 12, "secondary": 10, "tertiary": 8, "unclassified": 6,
           "residential": 6, "living_street": 5, "service": 4, "pedestrian": 5}
CACHE_DAYS = 30


class OsmError(RuntimeError):
    pass


def no_network(error):
    """True for errors that mean "this computer has no usable internet", not "the server is slow or busy"."""
    reason = getattr(error, "reason", error)
    if isinstance(reason, socket.gaierror):
        return True  # DNS lookup failed
    code = getattr(reason, "winerror", None) or getattr(reason, "errno", None)
    # blocked by firewall/proxy, no route, DNS failure, connection refused (what a blocked proxy returns)
    return code in (10013, 10050, 10051, 10061, 10065, 11001, 11004, 101, 111, 113, -2, -3)


def _index_path():
    return CACHE / "index.json"


def _read_index():
    try:
        return json.loads(_index_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _cached_covering(bbox):
    """Ways from any earlier download whose box contains this one (callers clip to their box)."""
    south, west, north, east = bbox
    for key, box in _read_index().items():
        if box[0] <= south and box[1] <= west and box[2] >= north and box[3] >= east:
            path = CACHE / f"{key}.json.gz"
            if path.exists():
                return json.loads(gzip.decompress(path.read_bytes()))
    return None


def width_m(highway):
    return WIDTH_M.get((highway or "").replace("_link", ""), 6)


def haversine(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 6371008.8 * 2 * math.asin(math.sqrt(a))


def fetch_roads(bbox, timeout=90, rounds=3):
    """Roads in a WGS84 bbox (south, west, north, east). Returns list of ways:
    {"id", "highway", "name", "oneway", "coords": [(lon, lat), ...], "nodes": [osm node ids]}."""
    south, west, north, east = (round(v, 5) for v in bbox)
    key = hashlib.sha1(f"{south},{west},{north},{east}".encode()).hexdigest()[:16]
    path = CACHE / f"{key}.json.gz"
    if path.exists() and time.time() - path.stat().st_mtime < CACHE_DAYS * 86400:
        return json.loads(gzip.decompress(path.read_bytes()))
    covering = _cached_covering((south, west, north, east))
    if covering is not None and not path.exists():
        return covering
    query = (f'[out:json][timeout:{timeout - 10}];way["highway"~"^({"|".join(ROAD_TYPES)})$"]'
             f'["area"!="yes"]({south},{west},{north},{east});(._;>;);out body;')
    data = urllib.parse.urlencode({"data": query}).encode()
    errors, offline = [], []
    payload = None
    for attempt, url in enumerate([m for _ in range(rounds) for m in MIRRORS]):
        if attempt and attempt % len(MIRRORS) == 0:
            if len(offline) == len(errors):
                break  # every mirror failed because there is no network at all: retrying won't help
            time.sleep(4)  # every mirror failed once: give them a moment before the next round
        try:
            request = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read()
                if response.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                payload = json.loads(raw)
            if isinstance(payload, dict) and isinstance(payload.get("elements"), list):
                break
            errors.append("unexpected reply")
        except (OSError, ValueError) as error:
            errors.append(str(error))
            if no_network(error):
                offline.append(error)
        payload = None
    if payload is None:
        if path.exists():  # an old copy is better than nothing
            return json.loads(gzip.decompress(path.read_bytes()))
        if errors and len(offline) == len(errors):
            from core.geocoding import network_error_message
            raise OsmError(network_error_message("OpenStreetMap download", offline[0]) +
                           " This computer has no working internet connection for the app.")
        raise OsmError("OpenStreetMap servers are busy or the connection is too slow "
                       f"({len(errors)} attempts failed). Try again, or use a smaller radius.")
    nodes = {e["id"]: (e["lon"], e["lat"]) for e in payload["elements"] if e["type"] == "node"}
    ways = []
    for e in payload["elements"]:
        if e["type"] != "way":
            continue
        tags = e.get("tags", {})
        ids = [n for n in e.get("nodes", []) if n in nodes]
        if len(ids) < 2:
            continue
        ways.append({"id": e["id"], "highway": tags.get("highway"), "name": tags.get("name") or tags.get("ref"),
                     "oneway": tags.get("oneway") in ("yes", "1", "true"),
                     "coords": [nodes[n] for n in ids], "nodes": ids})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(json.dumps(ways).encode()))
    index = _read_index()
    index[key] = [south, west, north, east]
    _index_path().write_text(json.dumps(index), encoding="utf-8")
    return ways


KORAMANGALA_GRAPH = ROOT / "data" / "raw" / "koramangala_roads.graphml"
MAIN_ROADS = ROOT / "data" / "processed" / "bengaluru_main_roads.json.gz"


def local_roads(bbox):
    """Roads from data shipped with the project, for when OpenStreetMap can't be downloaded.

    Returns (ways, description). Inside Koramangala this is the full street graph; elsewhere in
    Bengaluru it is the main-road network only (motorway to tertiary), which the result says.
    """
    south, west, north, east = bbox
    clat, clon = (south + north) / 2, (west + east) / 2
    try:
        from src.api.main import edge_geometry, get_graph
        graph = get_graph()
        lats = [d["y"] for _, d in graph.nodes(data=True)]
        lons = [d["x"] for _, d in graph.nodes(data=True)]
        if min(lats) <= clat <= max(lats) and min(lons) <= clon <= max(lons):
            ways, seen, fake = [], set(), -1
            for u, v, k, d in graph.edges(keys=True, data=True):
                if (min(u, v), max(u, v)) in seen:
                    continue
                seen.add((min(u, v), max(u, v)))
                coords = [tuple(c) for c in edge_geometry(graph, u, v, k)]
                ids = [u] + list(range(fake, fake - (len(coords) - 2), -1)) + [v]
                fake -= max(0, len(coords) - 2)
                highway = d.get("highway")
                name = d.get("name")
                ways.append({"id": d.get("osmid") if isinstance(d.get("osmid"), int) else u, "nodes": ids, "coords": coords,
                             "highway": highway[0] if isinstance(highway, list) else highway,
                             "name": " / ".join(dict.fromkeys(name)) if isinstance(name, list) else name, "oneway": bool(d.get("oneway"))})
            return ways, "the project's stored Koramangala street graph (OpenStreetMap)"
    except Exception:  # missing file or OSMnx problem: fall through to the main-road network
        pass
    try:
        with gzip.open(MAIN_ROADS, "rt", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return [], None
    nodes, names = data["nodes"], data["names"]
    inside = lambda p: south <= p[0] <= north and west <= p[1] <= east  # noqa: E731
    ways, fake = [], -10 ** 9
    for i, (u, v, _length, name_index, mid) in enumerate(data["edges"]):
        pts = [nodes[u], *mid, nodes[v]]
        if not any(inside(p) for p in pts):
            continue
        ids = [10 ** 12 + u] + list(range(fake, fake - len(mid), -1)) + [10 ** 12 + v]
        fake -= len(mid)
        ways.append({"id": i, "nodes": ids, "coords": [(p[1], p[0]) for p in pts], "highway": "main",
                     "name": names[name_index] or None, "oneway": False})
    return (ways, "the project's stored Bengaluru main-road network (main roads only)") if ways else ([], None)


def clip_ways(ways, bbox):
    """Keep only the parts of ways inside the bbox (south, west, north, east); split where they leave it."""
    south, west, north, east = bbox
    out = []
    for way in ways:
        run_c, run_n = [], []
        for c, n in zip(way["coords"] + [None], way["nodes"] + [None]):
            if c is not None and west <= c[0] <= east and south <= c[1] <= north:
                run_c.append(c); run_n.append(n)
                continue
            if len(run_c) >= 2:
                out.append({**way, "coords": run_c, "nodes": run_n})
            run_c, run_n = [], []
    return out


def build_graph(ways, types=NETWORK_TYPES):
    """Undirected street graph; chains of degree-2 nodes on the same road are merged into one edge.

    Nodes: OSM node ids with x (lon), y (lat). Edges: length (m), name, highway, way, coords [(lon, lat)].
    Only the largest connected component is kept.
    """
    raw = nx.MultiGraph()
    for way in ways:
        if types and way["highway"] not in types:
            continue
        for a, b, pa, pb in zip(way["nodes"], way["nodes"][1:], way["coords"], way["coords"][1:]):
            if a != b:
                raw.add_node(a, x=pa[0], y=pa[1])
                raw.add_node(b, x=pb[0], y=pb[1])
                raw.add_edge(a, b, length=haversine(pa[1], pa[0], pb[1], pb[0]), name=way["name"],
                             highway=way["highway"], way=way["id"])
    if not raw.number_of_nodes():
        return nx.MultiGraph()
    raw = raw.subgraph(max(nx.connected_components(raw), key=len)).copy()

    def label(edge):
        return raw.edges[edge]["name"], raw.edges[edge]["highway"]

    def through(node):  # node only continues one road: merge across it
        edges = list(raw.edges(node, keys=True))
        return len(edges) == 2 and edges[0][1] != node and edges[1][1] != node and label(edges[0]) == label(edges[1])

    graph = nx.MultiGraph()
    graph.add_nodes_from((n, raw.nodes[n]) for n in raw.nodes if not through(n))
    if not graph.number_of_nodes():  # a single loop road
        n = next(iter(raw.nodes)); graph.add_node(n, **raw.nodes[n])
    used = set()
    for start in list(graph.nodes):
        for edge in list(raw.edges(start, keys=True)):
            ident = (min(edge[0], edge[1]), max(edge[0], edge[1]), edge[2])
            if ident in used:
                continue
            first = raw.edges[edge]
            coords = [(raw.nodes[start]["x"], raw.nodes[start]["y"])]
            length, cur, step = 0.0, start, edge
            while True:
                used.add((min(step[0], step[1]), max(step[0], step[1]), step[2]))
                length += raw.edges[step]["length"]
                cur = step[1] if step[0] == cur else step[0]
                coords.append((raw.nodes[cur]["x"], raw.nodes[cur]["y"]))
                if cur in graph:
                    break
                step = next(((cur, v, k) for _, v, k in raw.edges(cur, keys=True)
                             if (min(cur, v), max(cur, v), k) not in used), None)
                if step is None:
                    graph.add_node(cur, **raw.nodes[cur])
                    break
            graph.add_edge(start, cur, length=length, name=first["name"], highway=first["highway"],
                           way=first["way"], coords=coords)
    return graph


def nearest_node(graph, lat, lon):
    return min(graph.nodes, key=lambda n: (graph.nodes[n]["y"] - lat) ** 2 + ((graph.nodes[n]["x"] - lon) * math.cos(math.radians(lat))) ** 2)
