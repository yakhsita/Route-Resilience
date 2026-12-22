"""Offline place search and routing fallbacks (used when the server cannot reach the internet)."""
import pytest

import core.geocoding as geocoding
import core.osm_router as osm_router
from core.offline_router import OfflineRoutingError, offline_route

ATTIGUPPE = (12.961858, 77.533593)
DR_AIT = (12.964598, 77.506586)


def blocked(*_args, **_kwargs):
    raise OSError(10013, "An attempt was made to access a socket in a way forbidden by its access permissions")


def test_local_places_find_user_examples():
    labels = [p["label"] for p in geocoding.LOCAL_PLACES.search("attiguppe metro station")]
    assert labels and labels[0].startswith("Attiguppe")
    labels = [p["label"] for p in geocoding.LOCAL_PLACES.search("dr. ambedkar institute of technology, malathalli")]
    assert labels and labels[0].startswith("Dr. Ambedkar Institute of Technology")


def test_search_falls_back_to_local_places_when_offline(monkeypatch):
    monkeypatch.setattr(geocoding, "urlopen", blocked)
    places = geocoding.AddressSearch().search("Attiguppe", {"lat": 12.935, "lon": 77.62})
    assert places[0]["offline"] is True and places[0]["distance_m"] > 5000


def test_offline_search_error_explains_winerror_10013(monkeypatch):
    monkeypatch.setattr(geocoding, "urlopen", blocked)
    with pytest.raises(geocoding.GeocodingServiceError, match="10013"):
        geocoding.AddressSearch().search("zzqx nowhere")


def test_router_uses_offline_main_roads_when_blocked(monkeypatch):
    monkeypatch.setattr(osm_router, "urlopen", blocked)
    routes = osm_router.get_route_alternatives(ATTIGUPPE, DR_AIT, timeout=1)
    route = routes[0]
    assert route["source"] == "offline_main_roads"
    assert "10013" in route["offline_reason"]
    assert 2500 < route["distance"] < 8000
    first, last = route["geometry"]["coordinates"][0], route["geometry"]["coordinates"][-1]
    assert first == [ATTIGUPPE[1], ATTIGUPPE[0]] and last == [DR_AIT[1], DR_AIT[0]]


def test_offline_route_respects_excluded_area():
    base = offline_route(ATTIGUPPE, DR_AIT)
    mid = base["geometry"]["coordinates"][len(base["geometry"]["coordinates"]) // 2]
    d = 0.0008
    ring = [[mid[0] - d, mid[1] - d], [mid[0] + d, mid[1] - d], [mid[0] + d, mid[1] + d], [mid[0] - d, mid[1] + d], [mid[0] - d, mid[1] - d]]
    detour = offline_route(ATTIGUPPE, DR_AIT, exclude_polygons=[ring])
    assert detour["distance"] >= base["distance"]
    assert detour["geometry"]["coordinates"] != base["geometry"]["coordinates"]


def test_offline_route_rejects_points_outside_bengaluru():
    with pytest.raises(OfflineRoutingError):
        offline_route((28.6, 77.2), DR_AIT)  # Delhi
