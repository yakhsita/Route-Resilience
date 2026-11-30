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
