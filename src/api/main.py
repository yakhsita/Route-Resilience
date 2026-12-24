
"""
Route Resilience REST API — Version 0.1

Run:
python -m uvicorn src.api.main:app --reload
"""

from functools import lru_cache
from pathlib import Path
from typing import List, Literal
import math

from shapely.geometry import Point, LineString
from shapely.ops import transform
from pyproj import Transformer

import osmnx as ox
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from src.graph.routing import dijkstra_osm
from src.graph.directed_closure import (
    close_directed_edges,
    find_route_edges,
)

GRAPH_PATH = (
    Path(__file__).resolve().parents[2]
    / "data"
    / "raw"
    / "koramangala_roads.graphml"
)
MAX_ENDPOINT_SNAP_DISTANCE_METERS = 1000
# Extra study areas used by case studies elsewhere (each an OSMnx drive graph saved as GraphML).
REGION_GRAPHS = {
    "nakkhu": GRAPH_PATH.with_name("nakkhu_roads.graphml"),
}
REGION_NAMES = {"koramangala": "Koramangala", "nakkhu": "Nakkhu (Lalitpur, Nepal)"}
Region = Literal["koramangala", "nakkhu"]

app = FastAPI(
    title="Route Resilience API",
    version="0.1.0",
)


class Location(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class EdgeID(BaseModel):
    u: int
    v: int
    key: int


class RouteRequest(BaseModel):
    start: Location
    destination: Location
    closed_edges: List[EdgeID] = Field(
        default_factory=list
    )
    region: Region = "koramangala"


@lru_cache(maxsize=1)
def get_graph():
    if not GRAPH_PATH.exists():
        raise FileNotFoundError(
            f"Graph not found: {GRAPH_PATH}"
        )
    return ox.load_graphml(GRAPH_PATH)


@lru_cache(maxsize=len(REGION_GRAPHS))
def get_region_graph(region):
    path = REGION_GRAPHS[region]
    if not path.exists():
        raise FileNotFoundError(f"Graph not found: {path}")
    return ox.load_graphml(path)


def graph_for(region="koramangala"):
    return get_graph() if region == "koramangala" else get_region_graph(region)


def nearest_node(graph, location):
    return int(
        ox.distance.nearest_nodes(
            graph,
            X=location.lon,
            Y=location.lat,
        )
    )


def nearest_node_within_study_area(graph, location, endpoint, region="koramangala"):
    node = nearest_node(graph, location)
    node_data = graph.nodes[node]
    latitude = math.radians(location.lat)
    node_latitude = math.radians(node_data["y"])
    delta_latitude = node_latitude - latitude
    delta_longitude = math.radians(node_data["x"] - location.lon)
    haversine = (
        math.sin(delta_latitude / 2) ** 2
        + math.cos(latitude)
        * math.cos(node_latitude)
        * math.sin(delta_longitude / 2) ** 2
    )
    distance = 6_371_008.8 * 2 * math.asin(math.sqrt(min(1.0, haversine)))
    if distance > MAX_ENDPOINT_SNAP_DISTANCE_METERS:
        raise HTTPException(
            status_code=422,
            detail=(
                f"The {endpoint} point is outside the local {REGION_NAMES[region]} road "
                "network; closure rerouting and accessibility analysis are "
                "available only within the mapped study area."
            ),
        )
    return node


def edge_geometry(graph, u, v, key):
    data = graph[u][v][key]

    if "geometry" in data:
        return [
            list(point)
            for point in data["geometry"].coords
        ]

    return [
        [
            graph.nodes[u]["x"],
            graph.nodes[u]["y"],
        ],
        [
            graph.nodes[v]["x"],
            graph.nodes[v]["y"],
        ],
    ]


def reverse_edge_ids(graph, u, v):
    """Return directed edges for travel in the opposite direction."""
    reverse_data = graph.get_edge_data(v, u, default={})
    return [
        {"u": v, "v": u, "key": key}
        for key in reverse_data
    ]


def route_geojson(graph, route):
    """Return a FeatureCollection of exact route edges."""
    features = []

    for u, v, key in find_route_edges(graph, route):
        features.append({
            "type": "Feature",
            "geometry": {
                "type": "LineString",
                "coordinates": edge_geometry(
                    graph, u, v, key
                ),
            },
            "properties": {
                "segment_id": f"osm:{u}:{v}:{key}",
                "u": u,
                "v": v,
                "key": key,
                "road_name": _road_label(graph[u][v][key]),
                "length_m": graph[u][v][key].get("length"),
            },
        })

    return {
        "type": "FeatureCollection",
        "features": features,
    }


def _bearing_label(geometry):
    """Compass direction of travel from the first to the last vertex."""
    (lon1, lat1), (lon2, lat2) = geometry[0], geometry[-1]
    dx = (lon2 - lon1) * math.cos(math.radians((lat1 + lat2) / 2))
    dy = lat2 - lat1
    if not dx and not dy:
        return "Unknown direction"
    names = ["Northbound", "North-eastbound", "Eastbound", "South-eastbound",
             "Southbound", "South-westbound", "Westbound", "North-westbound"]
    return names[round((math.degrees(math.atan2(dx, dy)) % 360) / 45) % 8]


def _road_label(edge):
    name = edge.get("name")
    if isinstance(name, list):
        name = " / ".join(dict.fromkeys(name))
    return name or "Unnamed road"


@app.post("/route")
def calculate_route(request: RouteRequest):
    graph = graph_for(request.region)

    start = nearest_node_within_study_area(
        graph, request.start, "start", request.region
    )
    destination = nearest_node_within_study_area(
        graph, request.destination, "destination", request.region
    )

    original_route, original_distance = dijkstra_osm(
        graph,
        start,
        destination,
        weight="length",
    )

    if not original_route:
        raise HTTPException(
            status_code=422,
            detail="No original route exists.",
        )

    closures = [
        (edge.u, edge.v, edge.key)
        for edge in request.closed_edges
    ]

    if len(closures) != len(set(closures)):
        raise HTTPException(
            status_code=422,
            detail="Duplicate closure edges.",
        )

    for u, v, key in closures:
        if not graph.has_edge(u, v, key):
            raise HTTPException(
                status_code=422,
                detail=f"Unknown edge: {u}, {v}, {key}",
            )

    modified = close_directed_edges(
        graph, closures
    )

    alternative_route, alternative_distance = (
        dijkstra_osm(
            modified,
            start,
            destination,
            weight="length",
        )
    )

    reachable = math.isfinite(
        alternative_distance
    )

    detour_percent = (
        100 * (
            alternative_distance - original_distance
        ) / original_distance
        if reachable and original_distance > 0
        else None
    )

    return {
        "start_node": start,
        "destination_node": destination,
        "original_distance_m": original_distance,
        "alternative_distance_m": (
            alternative_distance if reachable else None
        ),
        "detour_percent": detour_percent,
        "reachable": reachable,
        "original_geometry": route_geojson(
            graph, original_route
        ),
        "alternative_geometry": route_geojson(
            modified, alternative_route
        ) if reachable else {
            "type": "FeatureCollection",
            "features": [],
        },
        "route_edges": [
            {"u": u, "v": v, "key": key}
            for u, v, key in find_route_edges(
                graph, original_route
            )
        ],
        "closed_edges": [
            {
                "u": u,
                "v": v,
                "key": key,
                "geometry": edge_geometry(
                    graph, u, v, key
                ),
            }
            for u, v, key in closures
        ],
        "closure_type": "simulated",
    }



class RoadSelectionRequest(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


@app.post("/network/nearest-road")
def nearest_road(request: RoadSelectionRequest):
    """
    Find the nearest directed OSM road edge
    to a clicked map coordinate.

    Returns exact edge ID and road geometry.
    """
    graph = get_graph()

    # Project geographic coordinates to metres
    # for meaningful distance comparison.
    transformer = Transformer.from_crs(
        "EPSG:4326",
        "EPSG:32643",
        always_xy=True,
    )

    clicked_point = transform(
        transformer.transform,
        Point(request.lon, request.lat),
    )

    best_edge = None
    best_distance = float("inf")

    for u, v, key in graph.edges(keys=True):
        coords = edge_geometry(graph, u, v, key)

        line = LineString(coords)
        projected_line = transform(
            transformer.transform,
            line,
        )

        distance = clicked_point.distance(
            projected_line
        )

        if distance < best_distance:
            best_distance = distance
            best_edge = (u, v, key)

    if best_edge is None:
        raise HTTPException(
            status_code=404,
            detail="No road segment found.",
        )

    u, v, key = best_edge
    edge_data = graph[u][v][key]
    geometry = edge_geometry(graph, u, v, key)
    way_ids = edge_data.get("osmid")
    if not isinstance(way_ids, list):
        way_ids = [way_ids]

    return {
        "segment_id": f"osm:{u}:{v}:{key}",
        "u": u,
        "v": v,
        "key": key,
        "road_name": _road_label(edge_data),
        "length_m": edge_data.get("length"),
        "distance_from_click_m": round(
            best_distance, 2
        ),
        "geometry": geometry,
        "direction": _bearing_label(geometry),
        "highway": edge_data.get("highway") if not isinstance(edge_data.get("highway"), list) else edge_data["highway"][0],
        "oneway": bool(edge_data.get("oneway")) and edge_data.get("oneway") not in ("False", "false"),
        "reverse_edges": reverse_edge_ids(
            graph, u, v
        ),
    }



class RoadEdgesRequest(BaseModel):
    road_name: str = Field(min_length=2, max_length=120)
    south: float = Field(ge=-90, le=90)
    west: float = Field(ge=-180, le=180)
    north: float = Field(ge=-90, le=90)
    east: float = Field(ge=-180, le=180)
    region: Region = "koramangala"


def road_edges(request: RoadEdgesRequest):
    """Directed edges of a named road whose geometry lies inside a bounding box.

    Used to apply a documented, road-level closure (for example a barricaded
    corridor) instead of a single clicked segment.
    """
    graph = graph_for(request.region)
    edges = []
    for u, v, key, data in graph.edges(keys=True, data=True):
        if _road_label(data).lower() != request.road_name.lower() and request.road_name.lower() not in _road_label(data).lower().split(" / "):
            continue
        geometry = edge_geometry(graph, u, v, key)
        if all(request.south <= lat <= request.north and request.west <= lon <= request.east for lon, lat in geometry):
            edges.append({"u": u, "v": v, "key": key, "geometry": geometry})
    if not edges:
        raise HTTPException(status_code=404, detail=f"No mapped segments of {request.road_name} in that area.")
    return {"road_name": request.road_name, "edges": edges}
