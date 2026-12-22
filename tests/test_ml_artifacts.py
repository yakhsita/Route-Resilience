"""Road-mask integration: config, georeferencing, status reporting and the display layer.

Masks here are synthetic test fixtures drawn in a temp folder, not model output.
"""
import io
import json

import numpy as np
import pytest
from PIL import Image, ImageDraw
from pyproj import Transformer

from ml import artifacts, georef

# A small box in Koramangala, in Web Mercator
_T = Transformer.from_crs("EPSG:4326", "EPSG:3857", always_xy=True)
W, S, E, N = 77.620, 12.930, 77.630, 12.940
X0, Y0 = _T.transform(W, S)
X1, Y1 = _T.transform(E, N)
SIZE = 200


def meta(**extra):
    return {"schema": georef.SCHEMA, "crs": "EPSG:3857", "bounds": [X0, Y0, X1, Y1], "width": SIZE, "height": SIZE, **extra}


def write_raster(path, array, mode, metadata):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(array, mode).save(path)
    path.with_suffix(".json").write_text(json.dumps(metadata), encoding="utf-8")


@pytest.fixture
def config(tmp_path, monkeypatch):
    cfg = {"image": str(tmp_path / "img" / "source.png"), "checkpoint": str(tmp_path / "ckpt" / "unet.pt"),
           "mask": str(tmp_path / "pred" / "road_mask.png")}
    path = tmp_path / "ml.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    monkeypatch.setenv("ROUTE_RESILIENCE_ML_CONFIG", str(path))
    artifacts._status_cached.cache_clear()
    artifacts._render.cache_clear()
    return tmp_path


def test_missing_artifacts_are_named_exactly(config):
    report = artifacts.status()
    assert report["mode"] == "missing"
    assert report["mask"] is None and report["image"] is None
    roles = {a["role"]: a for a in report["artifacts"]}
    assert not roles["predicted_mask"]["exists"]
    assert roles["predicted_mask"]["path"].endswith("road_mask.png")
    assert "unet.pt" in report["message"] and "road_mask.png" in report["message"]


def test_bad_config_path_is_reported(tmp_path, monkeypatch):
    monkeypatch.setenv("ROUTE_RESILIENCE_ML_CONFIG", str(tmp_path / "nope.json"))
    report = artifacts.status()
    assert report["mode"] == "config_error" and "nope.json" in report["message"]


def test_precomputed_mask_loads_with_wgs84_bounds_and_alignment(config):
    rgb = np.zeros((SIZE, SIZE, 3), np.uint8)
    write_raster(config / "img" / "source.png", rgb, "RGB", meta())
    mask = np.zeros((SIZE, SIZE), np.uint8)
    mask[95:105, :] = 255
    write_raster(config / "pred" / "road_mask.png", mask, "L", meta(model={"architecture": "U-Net"}, evaluation=None))
    report = artifacts.status()
    assert report["mode"] == "precomputed_mask"
    layer = report["mask"]
    assert layer["crs"] == "EPSG:3857"
    assert layer["bounds_wgs84"] == pytest.approx([W, S, E, N], abs=1e-9)
    assert layer["aligned_with_image"] is True
    assert layer["road_pixel_fraction"] == pytest.approx(0.05)
    assert layer["evaluation"] is None  # never invented
    assert report["problems"] == []


def test_mask_on_a_different_grid_is_flagged(config):
    write_raster(config / "img" / "source.png", np.zeros((SIZE, SIZE, 3), np.uint8), "RGB", meta())
    shifted = meta()
    shifted["bounds"] = [X0 + 500, Y0, X1 + 500, Y1]
    write_raster(config / "pred" / "road_mask.png", np.zeros((SIZE, SIZE), np.uint8), "L", shifted)
    report = artifacts.status()
    assert report["mask"]["aligned_with_image"] is False
    assert any("do not share" in p for p in report["problems"])


def test_size_mismatch_between_file_and_metadata_is_rejected(config):
    write_raster(config / "pred" / "road_mask.png", np.zeros((50, 50), np.uint8), "L", meta())
    report = artifacts.status()
    assert report["mode"] != "precomputed_mask"
    assert any("metadata says" in p for p in report["problems"])


@pytest.mark.parametrize("bad, message", [
    ({"bounds": [1, 2, 3]}, "bounds"),
    ({"bounds": [5, 5, 1, 1]}, "smaller"),
    ({"crs": "EPSG:999999"}, "unknown CRS"),
    ({"width": 0}, "positive"),
])
def test_metadata_validation(bad, message):
    with pytest.raises(georef.GeorefError, match=message):
        georef.validate({**meta(), **bad})


def test_display_layer_is_transparent_except_roads(config):
    mask = np.zeros((SIZE, SIZE), np.uint8)
    mask[0:10, 0:10] = 255
    write_raster(config / "pred" / "road_mask.png", mask, "L", meta())
    png = Image.open(io.BytesIO(artifacts.display_png("mask")))
    assert png.mode == "RGBA" and png.size == (SIZE, SIZE)
    alpha = np.asarray(png)[:, :, 3]
    assert alpha[5, 5] > 0 and alpha[100, 100] == 0


def test_alignment_with_road_graph_and_osm_agreement(config):
    # Draw the "prediction" exactly along two OSM-like centrelines, so agreement must be high.
    lines = (((W + 0.001, S + 0.005), (E - 0.001, S + 0.005)), ((W + 0.005, S + 0.001), (W + 0.005, N - 0.001)))
    to_px = georef.lonlat_to_pixel(meta())
    im = Image.new("L", (SIZE, SIZE), 0)
    draw = ImageDraw.Draw(im)
    for line in lines:
        draw.line([to_px(*p) for p in line], fill=255, width=3)  # ~17 m wide at 5.6 m/px
    write_raster(config / "pred" / "road_mask.png", np.asarray(im), "L", meta())
    report = artifacts.status(road_graph_bounds=(W, S, E, N), road_graph_lines=lines)
    align = report["alignment"]
    assert align["overlap_fraction"] == pytest.approx(1.0)
    agreement = align["osm_agreement"]
    assert agreement["precision_vs_osm"] > 0.95
    assert 0 < agreement["recall_vs_osm"] <= 1
    assert "not accuracy" in agreement["note"]


def test_raster_away_from_road_graph_is_not_claimed_as_connected(config):
    write_raster(config / "pred" / "road_mask.png", np.zeros((SIZE, SIZE), np.uint8), "L", meta())
    far = (85.0, 28.0, 85.1, 28.1)  # Nepal
    report = artifacts.status(road_graph_bounds=far, road_graph_lines=())
    assert report["alignment"]["overlap_fraction"] == 0
    assert "not connected" in report["alignment"]["statement"]


def test_lonlat_to_pixel_maps_corners():
    f = georef.lonlat_to_pixel(meta())
    assert f(W, N) == pytest.approx((0, 0), abs=1e-6)
    assert f(E, S) == pytest.approx((SIZE, SIZE), abs=1e-6)
