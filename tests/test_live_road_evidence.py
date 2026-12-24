import json
from io import BytesIO
from urllib.parse import parse_qs, urlsplit

import pytest

from core.journey_service import JourneyService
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

    def avoid(points, *, alternatives, timeout, exclude_polygons, mode="walk"):
        assert exclude_polygons and exclude_polygons[0][0] == exclude_polygons[0][-1]
        return [DETOUR]

    monkeypatch.setattr("core.journey_service.get_routes", avoid)
    result = service.plan(ENDPOINTS)
    assert result["lower_risk"]["distance_m"] == DETOUR["distance"]
    assert not result["traffic"]["closure_on_recommended_route"]


def test_missing_tomtom_key_disables_fetch(monkeypatch):
    monkeypatch.delenv("TOMTOM_API_KEY", raising=False)
    assert TomTomTraffic().get([SHORT])["status"] == "disabled"


def _report(service, hazard_type, status=None):
    from hazards import hazard_service
    rid = hazard_service.add_hazard(hazard_type=hazard_type, description="test", latitude=12.93, longitude=77.6115,
                                    database_path=service.database_path)
    if status:
        hazard_service.set_report_status(rid, status, database_path=service.database_path)
    return rid


@pytest.mark.parametrize("status", [None, "confirmed"])
def test_first_plan_avoids_open_reports_without_being_asked(monkeypatch, service, status):
    """A flood or accident report on the shortest route reroutes the very first plan, verified or not."""
    monkeypatch.delenv("TOMTOM_API_KEY", raising=False)
    rid = _report(service, "disaster", status)
    monkeypatch.setattr("core.journey_service.get_route_alternatives", lambda *a, **kw: [SHORT, DETOUR])
    monkeypatch.setattr("core.journey_service.get_routes", lambda *a, **kw: [DETOUR])
    result = service.plan(ENDPOINTS)
    assert result["shortest"]["distance_m"] == SHORT["distance"]
    assert result["lower_risk"]["distance_m"] == DETOUR["distance"]
    assert rid in result["avoided_report_ids"]
    assert not result["hazard_blocked"]


def test_resolved_reports_and_opt_out_do_not_reroute(monkeypatch, service):
    monkeypatch.delenv("TOMTOM_API_KEY", raising=False)
    _report(service, "accident", "resolved")
    monkeypatch.setattr("core.journey_service.get_route_alternatives", lambda *a, **kw: [SHORT, DETOUR])
    assert service.plan(ENDPOINTS)["lower_risk"]["distance_m"] == SHORT["distance"]
    _report(service, "accident")
    assert service.plan({**ENDPOINTS, "avoid_open_reports": False})["lower_risk"]["distance_m"] == SHORT["distance"]


def test_tomtom_key_is_validated_and_never_echoed(monkeypatch, tmp_path):
    from core import tomtom_traffic
    monkeypatch.delenv("TOMTOM_API_KEY", raising=False)
    monkeypatch.setattr(tomtom_traffic, "SECRETS", tmp_path / "secrets.json")
    with pytest.raises(ValueError):
        tomtom_traffic.set_key("bad key!", check=False)
    status = tomtom_traffic.set_key("abcdefghij123456", remember=True, check=False)
    assert status == {"configured": True, "saved": True, "hint": "…3456"}
    assert "abcdefghij123456" not in json.dumps(status)
    assert json.loads((tmp_path / "secrets.json").read_text())["tomtom_api_key"] == "abcdefghij123456"
    assert tomtom_traffic.clear_key()["configured"] is False and not (tmp_path / "secrets.json").exists()


def _incident(category, delay=None):
    props = {"id": f"c{category}-{delay}", "iconCategory": category, "events": [{"description": "test"}]}
    if delay is not None:
        props["magnitudeOfDelay"] = delay
    return {"geometry": {"type": "LineString", "coordinates": [[77.611, 12.93], [77.612, 12.93]]}, "properties": props}


@pytest.mark.parametrize("incident, expected", [
    (_incident(1), DETOUR),          # accident on the direct way: 222 m extra is worth it
    (_incident(11), DETOUR),         # flooding
    (_incident(6, 1), SHORT),        # minor jam: not worth 222 m extra
    (_incident(6, 3), DETOUR),       # major jam: worth it
])
def test_live_traffic_changes_the_route_by_severity(monkeypatch, service, incident, expected):
    monkeypatch.setenv("TOMTOM_API_KEY", "test-key")
    monkeypatch.setattr("core.tomtom_traffic.urlopen", lambda *a, **kw: BytesIO(json.dumps({"incidents": [incident]}).encode()))
    monkeypatch.setattr("core.journey_service.get_route_alternatives", lambda *a, **kw: [SHORT, DETOUR])
    monkeypatch.setattr("core.journey_service.get_routes", lambda *a, **kw: [])
    result = service.plan(ENDPOINTS)
    assert result["lower_risk"]["distance_m"] == expected["distance"]
    assert incident["properties"]["id"] in result["shortest"]["traffic_incident_ids"]
    assert result["traffic"]["incidents"][0]["delay"] == incident["properties"].get("magnitudeOfDelay")


def test_travel_mode_is_passed_to_the_router_and_sets_duration(monkeypatch, service):
    monkeypatch.delenv("TOMTOM_API_KEY", raising=False)
    seen = []

    def alternatives(start, end, timeout, mode):
        seen.append(mode)
        return [{**SHORT, "duration": 30}]  # a router that assumes empty roads

    monkeypatch.setattr("core.journey_service.get_route_alternatives", alternatives)
    walk = service.plan(ENDPOINTS)["lower_risk"]
    car = service.plan({**ENDPOINTS, "mode": "car"})["lower_risk"]
    assert seen == ["walk", "car"]
    assert car["mode"] == "car" and walk["mode"] == "walk"
    assert car["duration_s"] == round(326 / (20 / 3.6))     # capped at typical city speed, not 30 s
    assert walk["duration_s"] == round(326 / (5 / 3.6))
    with pytest.raises(ValueError):
        service.plan({**ENDPOINTS, "mode": "helicopter"})


def test_flow_tile_needs_key_proxies_once_and_checks_range(monkeypatch):
    from core import tomtom_traffic
    monkeypatch.setattr(tomtom_traffic, "_flow_cache", {})
    monkeypatch.delenv("TOMTOM_API_KEY", raising=False)
    assert tomtom_traffic.flow_tile(15, 23456, 15123) is None
    calls = []

    def fetch(url, timeout):
        calls.append(url)
        return BytesIO(b"\x89PNG tile")

    monkeypatch.setenv("TOMTOM_API_KEY", "test-key")
    monkeypatch.setattr(tomtom_traffic, "urlopen", fetch)
    assert tomtom_traffic.flow_tile(15, 23456, 15123) == b"\x89PNG tile"
    assert tomtom_traffic.flow_tile(15, 23456, 15123) == b"\x89PNG tile"
    assert len(calls) == 1 and "/flow/relative0/15/23456/15123.png" in calls[0]
    assert parse_qs(urlsplit(calls[0]).query)["key"] == ["test-key"]
    with pytest.raises(ValueError):
        tomtom_traffic.flow_tile(3, 8, 0)
