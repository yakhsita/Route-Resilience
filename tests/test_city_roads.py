"""City roads analyser: OSM graph building, resilience analysis, metrics, change detection, route analysis.

All inputs are synthetic, so these tests need no network access and no PyTorch.
"""
import json

import numpy as np
import pytest

from core import area_analysis, network_resilience, osm_area, route_analysis
from ml import change_detection, dataset, evaluate, georef

LAT0, LON0 = 12.95, 77.60
STEP = 0.001  # ~110 m


def way(wid, nodes, coords, highway="residential", name=None):
    return {"id": wid, "highway": highway, "name": name, "oneway": False, "nodes": nodes, "coords": coords}


def grid_ways(n=5, spur=True):
    """n x n street grid plus a 3-node spur reached by one link (a single point of failure)."""
    ways, nid = [], lambda i, j: 1000 + i * n + j
    pos = lambda i, j: (LON0 + j * STEP, LAT0 + i * STEP)  # noqa: E731
    for i in range(n):
        ways.append(way(i + 1, [nid(i, j) for j in range(n)], [pos(i, j) for j in range(n)], name=f"Row {i}"))
        ways.append(way(100 + i, [nid(j, i) for j in range(n)], [pos(j, i) for j in range(n)], name=f"Col {i}"))
    if spur:
        a = nid(n - 1, n - 1)
        ways.append(way(900, [a, 5000, 5001, 5002], [pos(n - 1, n - 1), pos(n, n), pos(n + 1, n), pos(n + 2, n + 1)], name="Spur Road"))
        ways.append(way(901, [5001, 5003], [pos(n + 1, n), pos(n + 1, n + 2)], name="Spur Lane"))
    return ways


def test_build_graph_merges_chains_and_keeps_lengths():
    ways = [way(1, [1, 2, 3, 4], [(LON0, LAT0), (LON0 + STEP, LAT0), (LON0 + 2 * STEP, LAT0), (LON0 + 3 * STEP, LAT0)], name="A"),
            way(2, [2, 9], [(LON0 + STEP, LAT0), (LON0 + STEP, LAT0 + STEP)], name="B")]
    g = osm_area.build_graph(ways)
    # node 3 continues road A only, so it is merged away; node 2 is a junction
    assert 3 not in g and 2 in g
    total = sum(d["length"] for *_, d in g.edges(data=True))
    assert total == pytest.approx(4 * STEP * 111320 * np.cos(np.radians(LAT0)), rel=0.02)
    merged = [d for u, v, d in g.edges(data=True) if {u, v} == {2, 4}][0]
    assert len(merged["coords"]) == 3 and merged["name"] == "A"


def test_build_graph_skips_service_roads_and_clip_splits_ways():
    ways = grid_ways(3, spur=False) + [way(77, [1000, 7777], [(LON0, LAT0), (LON0 - STEP, LAT0)], highway="service")]
    assert 7777 not in osm_area.build_graph(ways)
    long = way(5, [1, 2, 3], [(LON0, LAT0), (LON0 + 1, LAT0), (LON0 + 2 * STEP, LAT0)])
    clipped = osm_area.clip_ways([long], (LAT0 - 0.01, LON0 - 0.01, LAT0 + 0.01, LON0 + 0.01))
    assert clipped == []  # the middle node is far outside, leaving no 2-node run
    inside = way(6, [1, 2, 3], [(LON0, LAT0), (LON0 + STEP, LAT0), (LON0 + 1, LAT0)])
    assert osm_area.clip_ways([inside], (LAT0 - 0.01, LON0 - 0.01, LAT0 + 0.01, LON0 + 0.01))[0]["nodes"] == [1, 2]


def test_network_resilience_finds_spof_and_tests_closures():
    g = osm_area.build_graph(grid_ways(6))
    result = network_resilience.analyse(g, trips=60, origins=12, closures=6, seed=3)
    stats = result["stats"]
    assert stats["trips"] > 0 and stats["road_km"] > 5
    assert [s["name"] for s in result["single_points_of_failure"]] == ["Spur Road"]
    assert result["critical"], "busiest links are closure tested"
    for c in result["critical"]:
        assert c["trips_using"] > 0
        if c["example"]["after"]:
            assert c["example"]["after_m"] >= c["example"]["before_m"]
    # usage is normalised to the busiest link
    assert max(r["usage"] for r in result["roads"]) == 1.0
    json.dumps(result, allow_nan=False)


def test_network_resilience_rejects_tiny_graphs():
    with pytest.raises(ValueError):
        network_resilience.analyse(osm_area.build_graph([way(1, [1, 2], [(LON0, LAT0), (LON0 + STEP, LAT0)])]))


def test_pixel_and_relaxed_metrics():
    label = np.zeros((40, 40), np.uint8); label[20, :] = 255
    exact = evaluate.pixel_metrics(label, label)
    assert exact["f1"] == 1 and exact["iou"] == 1
    shifted = np.roll(label, 2, axis=0)
    assert evaluate.pixel_metrics(shifted, label)["f1"] == 0
    relaxed = evaluate.relaxed_metrics(shifted, label, tolerance_px=3)
    assert relaxed["precision"] == 1 and relaxed["recall"] == 1
    prob = np.where(label > 0, 0.7, 0.1).astype(np.float32)
    assert 0.2 < evaluate.best_threshold([prob], [label]) <= 0.7


def _meta(w=64, h=64):
    x0, y0 = 8_640_000.0, 1_454_000.0
    return {"schema": georef.SCHEMA, "crs": "EPSG:3857", "bounds": [x0, y0, x0 + w * 1.2, y0 + h * 1.2], "width": w, "height": h}


def test_rasterize_roads_draws_on_the_right_pixels():
    meta = _meta()
    w, s, e, n = georef.wgs84_bounds(meta)
    mid = (s + n) / 2
    label = dataset.rasterize_roads([way(1, [1, 2], [(w, mid), (e, mid)], highway="primary")], meta)
    rows = np.where(label[:, 32] > 0)[0]
    assert 26 <= rows.min() and rows.max() <= 38  # 12 m road at 1.2 m/px, centred on row 32
    assert label[:, 32].sum() // 255 == pytest.approx(12 / 1.2, abs=2)


def test_change_detection_registration_and_segments():
    rng = np.random.default_rng(0)
    after = (rng.random((96, 96, 3)) * 255).astype(np.uint8)
    before = change_detection.shift(after, -3, 4)  # before is after moved by (-3, +4)
    dy, dx, _ = change_detection.estimate_shift(before, after, max_shift=8)
    assert (dy, dx) == (3, -4)  # shift needed to move before back onto after
    meta = _meta(96, 96)
    w, s, e, n = georef.wgs84_bounds(meta)
    row = lambda r: s + (n - s) * (1 - (r + 0.5) / 96)  # noqa: E731
    p_after = np.zeros((96, 96), np.float32); p_before = np.zeros_like(p_after)
    p_after[20:24, :] = 0.9; p_before[20:24, :] = 0.9   # visible in both
    p_after[60:64, :] = 0.9                              # new road
    segs = [{"id": "a", "coords": [(w, row(22)), (e, row(22))]}, {"id": "b", "coords": [(w, row(62)), (e, row(62))]}]
    out = {x["id"]: x["status"] for x in change_detection.segment_change(p_before, p_after, meta, segs)}
    assert out == {"a": "visible_both", "b": "newly_visible"}
    appeared, disappeared = change_detection.pixel_change(p_before, p_after, pixel_m=1.2, min_area_m2=20)
    assert appeared[62].all() and not disappeared.any()


def test_area_ids_and_route_analysis_uses_saved_area(tmp_path, monkeypatch):
    assert area_analysis.area_id(12.93521, 77.62449, 600) == "12.9352_77.6245_600"
    assert area_analysis.area_id(12.9, 77.6, 600, (20365, 43291)).endswith("_r20365-43291")
    monkeypatch.setattr(area_analysis, "AREAS", tmp_path)
    g = osm_area.build_graph(grid_ways(6))
    net = network_resilience.analyse(g, trips=60, origins=12, closures=6, seed=3)
    bbox = [LAT0 - 0.002, LON0 - 0.002, LAT0 + 0.01, LON0 + 0.01]
    folder = tmp_path / "x"
    folder.mkdir()
    (folder / "result.json").write_text(json.dumps({"id": "x", "name": "Grid", "center": [LAT0, LON0], "radius_m": 600, "bbox": bbox,
                                                     "created": "2026-01-01T00:00:00+00:00", "steps_done": ["roads", "network"],
                                                     "network": net}), encoding="utf-8")
    spur = next(s for s in net["single_points_of_failure"] if s["name"] == "Spur Road")
    path = [[LAT0 + 5 * STEP, LON0 + 5 * STEP]] + [list(p) for p in spur["coords"]]
    out = route_analysis.analyse(path)
    assert out["covered"] and out["area"]["id"] == "x"
    assert [s["name"] for s in out["single_points_of_failure"]] == ["Spur Road"]
    assert out["imagery"] is None
    far = route_analysis.analyse([[13.2, 77.9], [13.201, 77.901]])
    assert far["covered"] is False and far["fits"] is True
