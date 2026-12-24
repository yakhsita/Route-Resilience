import networkx as nx
import pytest
from fastapi import HTTPException

from src.api.main import (
    Location,
    RouteRequest,
    calculate_route,
    reverse_edge_ids,
)


def test_reverse_edge_ids_returns_every_opposite_direction_edge():
    graph = nx.MultiDiGraph()
    graph.add_edge(12, 34, key=0, length=100)
    graph.add_edge(34, 12, key=1, length=105)
    graph.add_edge(34, 12, key=2, length=110)

    assert reverse_edge_ids(graph, 12, 34) == [
        {"u": 34, "v": 12, "key": 1},
        {"u": 34, "v": 12, "key": 2},
    ]


def test_reverse_edge_ids_is_empty_for_one_way_edge():
    graph = nx.MultiDiGraph()
    graph.add_edge(12, 34, key=0, length=100)

    assert reverse_edge_ids(graph, 12, 34) == []


def test_calculate_route_rejects_points_outside_local_study_area(monkeypatch):
    graph = nx.MultiDiGraph()
    graph.add_node(12, x=77.62, y=12.93)
    monkeypatch.setattr("src.api.main.get_graph", lambda: graph)
    monkeypatch.setattr("src.api.main.nearest_node", lambda current_graph, location: 12)
    request = RouteRequest(
        start=Location(lat=12.93, lon=77.50),
        destination=Location(lat=12.93, lon=77.62),
    )

    with pytest.raises(HTTPException) as error:
        calculate_route(request)

    assert error.value.status_code == 422
    assert "outside the local Koramangala road network" in error.value.detail


def test_calculate_route_still_works_inside_local_study_area(monkeypatch):
    graph = nx.MultiDiGraph()
    graph.add_node(12, x=77.62, y=12.93)
    graph.add_node(34, x=77.621, y=12.93)
    graph.add_edge(12, 34, key=0, length=100)
    monkeypatch.setattr("src.api.main.get_graph", lambda: graph)
    monkeypatch.setattr(
        "src.api.main.nearest_node",
        lambda current_graph, location: 12 if location.lon < 77.6205 else 34,
    )
    request = RouteRequest(
        start=Location(lat=12.93, lon=77.62),
        destination=Location(lat=12.93, lon=77.621),
    )

    result = calculate_route(request)

    assert result["original_distance_m"] == 100
    assert result["reachable"] is True


def test_nakkhu_flood_case_reroutes_on_the_nepal_graph():
    """Case study: closing the flooded Nakkhu Khola Corridor Marg (Lalitpur, Sept 2024) forces a detour."""
    from src.api.main import REGION_GRAPHS, RoadEdgesRequest, road_edges

    if not REGION_GRAPHS["nakkhu"].exists():
        pytest.skip("Nakkhu road graph not present")
    road = road_edges(RoadEdgesRequest(road_name="Nakkhu Khola Corridor Marg", south=27.641, west=85.305,
                                       north=27.664, east=85.315, region="nakkhu"))
    assert len(road["edges"]) > 10
    closed = [{"u": e["u"], "v": e["v"], "key": e["key"]} for e in road["edges"]]
    result = calculate_route(RouteRequest(start=Location(lat=27.66, lon=85.3085), destination=Location(lat=27.645, lon=85.3112),
                                          closed_edges=closed, region="nakkhu"))
    assert result["reachable"]
    assert result["alternative_distance_m"] > result["original_distance_m"] * 1.1
    used = {f["properties"].get("road_name") for f in result["alternative_geometry"]["features"]}
    assert "Nakkhu Khola Corridor Marg" not in used
