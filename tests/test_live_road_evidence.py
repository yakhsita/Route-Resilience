import json
from io import BytesIO
from urllib.parse import parse_qs, urlsplit

import pytest

from core.journey_service import JourneyService
from core.road_evidence import satellite_evidence
from core.tomtom_traffic import TomTomTraffic
from hazards.database import initialize_database


def route(points, distance):
    return {"distance": distance, "geometry": {"type": "LineString", "coordinates": points}}


SHORT = route([[77.61, 12.93], [77.613, 12.93]], 326)
DETOUR = route([[77.61, 12.93], [77.61, 12.931], [77.613, 12.931], [77.613, 12.93]], 548)
CLOSURE = {
    "geometry": {"type": "LineString", "coordinates": [[77.611, 12.93], [77.612, 12.93]]},
    "properties": {"id": "closure", "iconCategory": 8, "events": [{"description": "Road closed"}]},
}
ENDPOINTS = {"start": [12.93, 77.61], "destination": [12.93, 77.613]}


@pytest.fixture
def service(tmp_path):
    database = tmp_path / "reports.sqlite"
    initialize_database(database)
    return JourneyService(database)


def test_tomtom_prefers_open_alternative_and_caches_feed(monkeypatch, service):
    requests = []

    def fetch(url, timeout):
        requests.append(parse_qs(urlsplit(url).query))
        return BytesIO(json.dumps({"incidents": [CLOSURE]}).encode())

    monkeypatch.setenv("TOMTOM_API_KEY", "test-key")
    monkeypatch.setattr("core.tomtom_traffic.urlopen", fetch)
    monkeypatch.setattr("core.journey_service.get_route_alternatives", lambda *a, **kw: [SHORT, DETOUR])
    result = service.plan(ENDPOINTS)
    service.plan(ENDPOINTS)

    assert len(requests) == 1
    assert requests[0]["timeValidityFilter"] == ["present"]
    assert result["traffic"]["route_changed"]
    assert result["shortest"]["traffic_closure"]
    assert result["lower_risk"]["distance_m"] == DETOUR["distance"]
    assert not result["lower_risk"]["traffic_closure"]
    assert result["traffic"]["incidents"][0]["id"] == "closure"


def test_tomtom_requests_an_avoidance_route(monkeypatch, service):
    monkeypatch.setenv("TOMTOM_API_KEY", "test-key")
    monkeypatch.setattr("core.tomtom_traffic.urlopen",
                        lambda *a, **kw: BytesIO(json.dumps({"incidents": [CLOSURE]}).encode()))
    monkeypatch.setattr("core.journey_service.get_route_alternatives", lambda *a, **kw: [SHORT])

    def avoid(points, *, alternatives, timeout, exclude_polygons):
        assert exclude_polygons and exclude_polygons[0][0] == exclude_polygons[0][-1]
        return [DETOUR]

    monkeypatch.setattr("core.journey_service.get_routes", avoid)
    result = service.plan(ENDPOINTS)
    assert result["lower_risk"]["distance_m"] == DETOUR["distance"]
    assert not result["traffic"]["closure_on_recommended_route"]


def test_missing_tomtom_key_disables_fetch(monkeypatch):
    monkeypatch.delenv("TOMTOM_API_KEY", raising=False)
    assert TomTomTraffic().get([SHORT])["status"] == "disabled"


def test_satellite_match_preserves_ids_and_unknown_accessibility(monkeypatch, tmp_path):
    path = tmp_path / "evidence.geojson"
    path.write_text(json.dumps({"features": [{
        "geometry": SHORT["geometry"],
        "properties": {"segment_id": "example-segment", "osm_way_id": "123",
                       "evidence_status": "review_required", "accessibility_status": "closed"},
    }]}), encoding="utf-8")
    monkeypatch.setenv("ROUTE_RESILIENCE_SATELLITE_FILE", str(path))

    match = satellite_evidence(SHORT["geometry"]["coordinates"], {"123"})
    assert match["segments"][0]["segment_id"] == "example-segment"
    assert match["segments"][0]["evidence_status"] == "review_required"
    assert match["segments"][0]["accessibility_status"] == "unknown"
    assert satellite_evidence(SHORT["geometry"]["coordinates"], {"456"})["status"] == "no_overlap"
