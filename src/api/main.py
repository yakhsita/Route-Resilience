
"""
Route Resilience REST API — Version 0.1

Run:
python -m uvicorn src.api.main:app --reload
"""

from functools import lru_cache
from pathlib import Path
from typing import List
import math

from shapely.geometry import Point, LineString
from shapely.ops import transform
from pyproj import Transformer

import networkx as nx
import osmnx as ox
from core.road_evidence import satellite_evidence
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


@lru_cache(maxsize=1)
def get_graph():
    if not GRAPH_PATH.exists():
        raise FileNotFoundError(
            f"Graph not found: {GRAPH_PATH}"
        )
    return ox.load_graphml(GRAPH_PATH)


def nearest_node(graph, location):
    return int(
        ox.distance.nearest_nodes(
            graph,
            X=location.lon,
            Y=location.lat,
        )
    )


def nearest_node_within_study_area(graph, location, endpoint):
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
                f"The {endpoint} point is outside the local Koramangala road "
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
            },
        })

    return {
        "type": "FeatureCollection",
        "features": features,
    }


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/network/summary")
def network_summary():
    graph = get_graph()

    return {
        "study_area": "Koramangala, Bengaluru",
        "nodes": graph.number_of_nodes(),
        "directed_edges": graph.number_of_edges(),
        "graph_type": type(graph).__name__,
    }


@lru_cache(maxsize=1)
def critical_roads_data():
    from src.graph.real_criticality import rank_critical_roads, sample_od_pairs

    graph = get_graph()
    journeys = sample_od_pairs(graph, count=10, seed=42)
    ranked = rank_critical_roads(graph, journeys, max_candidates=10)
    roads = []
    for rank, result in enumerate(ranked, 1):
        u, v, key = result["edge"]
        edge = graph[u][v][key]
        roads.append({
            "rank": rank,
            "segment_id": f"osm:{u}:{v}:{key}",
            "road_name": edge.get("name", "Unnamed road"),
            "direction": f"{u} → {v}",
            "length_m": edge.get("length"),
            "geometry": edge_geometry(graph, u, v, key),
            "impact": result,
        })
    return {
        "method": "Hypothetical directed-edge closures evaluated on 10 reproducibly sampled journeys.",
        "sampled_journeys": len(journeys),
        "roads": roads,
    }


@app.get("/network/critical-roads")
def network_critical_roads():
    return critical_roads_data()


@app.get("/network/roads")
def network_roads():
    """Return road geometry for the interactive map."""
    graph = get_graph()
    features = []

    for u, v, key in graph.edges(keys=True):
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
            },
        })

    return {
        "type": "FeatureCollection",
        "features": features,
    }


@app.post("/route")
def calculate_route(request: RouteRequest):
    graph = get_graph()

    start = nearest_node_within_study_area(
        graph, request.start, "start"
    )
    destination = nearest_node_within_study_area(
        graph, request.destination, "destination"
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
        "road_name": edge_data.get(
            "name", "Unnamed road"
        ),
        "length_m": edge_data.get("length"),
        "distance_from_click_m": round(
            best_distance, 2
        ),
        "geometry": geometry,
        "satellite_evidence": satellite_evidence(geometry, set(map(str, way_ids))),
        "direction": f"{u} → {v}",
        "reverse_edges": reverse_edge_ids(
            graph, u, v
        ),
    }

