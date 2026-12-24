"""Slow or missing internet: the analyser fails fast, reuses caches, and falls back to stored road data."""
import gzip
import json
import os
import socket
import time
import urllib.error

import pytest

from core import area_analysis, osm_area


def _blocked(calls):
    def urlopen(*args, **kwargs):
        calls.append(1)
        raise urllib.error.URLError(socket.gaierror(11001, "getaddrinfo failed"))
    return urlopen


def test_no_network_stops_after_one_round_with_a_clear_message(monkeypatch, tmp_path):
    monkeypatch.setattr(osm_area, "CACHE", tmp_path)
    calls = []
    monkeypatch.setattr(osm_area.urllib.request, "urlopen", _blocked(calls))
    monkeypatch.setattr(osm_area.time, "sleep", lambda s: pytest.fail("should not wait and retry without a network"))
    with pytest.raises(osm_area.OsmError, match="no working internet"):
        osm_area.fetch_roads((12.93, 77.62, 12.94, 77.63))
    assert len(calls) == len(osm_area.MIRRORS)


def test_old_and_covering_caches_are_used_when_offline(monkeypatch, tmp_path):
    monkeypatch.setattr(osm_area, "CACHE", tmp_path)
    monkeypatch.setattr(osm_area.urllib.request, "urlopen", _blocked([]))
    way = {"id": 1, "highway": "residential", "name": "A", "oneway": False, "nodes": [1, 2],
           "coords": [(77.621, 12.931), (77.622, 12.932)]}
    # an expired download of the same box
    import hashlib
    box = (12.93, 77.62, 12.94, 77.63)
    key = hashlib.sha1("12.93,77.62,12.94,77.63".encode()).hexdigest()[:16]
    old = tmp_path / f"{key}.json.gz"
    old.write_bytes(gzip.compress(json.dumps([way]).encode()))
    os.utime(old, (time.time() - 90 * 86400,) * 2)
    assert osm_area.fetch_roads(box)[0]["name"] == "A"
    # a bigger earlier download that covers a new, smaller box
    (tmp_path / "index.json").write_text(json.dumps({key: list(box)}), encoding="utf-8")
    assert osm_area.fetch_roads((12.932, 77.622, 12.938, 77.628))[0]["name"] == "A"


def test_stored_road_data_inside_and_outside_koramangala():
    ways, source = osm_area.local_roads(area_analysis.bbox_around(12.9352, 77.6245, 800))
    assert "Koramangala" in source and len(ways) > 500
    assert osm_area.build_graph(osm_area.clip_ways(ways, area_analysis.bbox_around(12.9352, 77.6245, 800))).number_of_nodes() > 100
    main, source = osm_area.local_roads(area_analysis.bbox_around(12.9756, 77.6067, 1000))  # MG Road
    assert "main-road" in source and main and all(w["highway"] == "main" for w in main)
    assert osm_area.build_graph(main, None).number_of_edges() > 10


def test_analysis_finishes_offline_with_imagery_skipped(monkeypatch, tmp_path):
    monkeypatch.setattr(area_analysis, "AREAS", tmp_path)

    def no_osm(bbox, *a, **k):
        raise osm_area.OsmError("no working internet")

    monkeypatch.setattr(osm_area, "fetch_roads", no_osm)
    from ml import imagery

    def no_imagery(*a, **k):
        raise imagery.ImageryError("no connection")

    monkeypatch.setattr(imagery, "pick_before_after", no_imagery)
    job = area_analysis.Job(12.9352, 77.6245, 600, "Koramangala")
    job.run()
    assert job.state == "done", job.error
    states = {s["key"]: s["state"] for s in job.steps}
    assert states == {"roads": "done", "network": "done", "imagery": "skipped", "segmentation": "skipped", "change": "skipped"}
    result = area_analysis.load_result(job.area)
    assert "Koramangala" in result["offline"]["source"] and result["network"]["stats"]["road_km"] > 5
    assert "no connection" in result["imagery_error"]
