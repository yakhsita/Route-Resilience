"""ML configuration (checkpoint/image/mask paths) and raster georeferencing."""
import json

import pytest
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


def test_defaults_live_under_data_ml(monkeypatch, tmp_path):
    monkeypatch.setenv("ROUTE_RESILIENCE_ML_CONFIG", str(tmp_path / "none.json"))
    with pytest.raises(ValueError, match="does not exist"):
        artifacts.load_config()
    monkeypatch.delenv("ROUTE_RESILIENCE_ML_CONFIG")
    monkeypatch.setattr(artifacts, "ROOT", tmp_path)
    cfg = artifacts.load_config()
    assert cfg["source"] == "defaults"
    assert cfg["paths"]["checkpoint"] == tmp_path / "data/ml/checkpoints/unet.pt"


def test_config_file_overrides_paths_and_rejects_bad_json(monkeypatch, tmp_path):
    path = tmp_path / "ml.json"
    path.write_text(json.dumps({"checkpoint": str(tmp_path / "x.pt"), "unknown": "ignored"}), encoding="utf-8")
    monkeypatch.setenv("ROUTE_RESILIENCE_ML_CONFIG", str(path))
    cfg = artifacts.load_config()
    assert cfg["paths"]["checkpoint"] == tmp_path / "x.pt" and "unknown" not in cfg["paths"]
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError, match="not valid JSON"):
        artifacts.load_config()


def test_sha256_and_relative_paths(tmp_path):
    f = tmp_path / "a.bin"
    f.write_bytes(b"abc")
    assert artifacts.sha256(f) == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert artifacts._rel(artifacts.ROOT / "ml" / "model.py") == "ml/model.py"


@pytest.mark.parametrize("bad, message", [
    ({"bounds": [1, 2, 3]}, "bounds"),
    ({"bounds": [5, 5, 1, 1]}, "smaller"),
    ({"crs": "EPSG:999999"}, "unknown CRS"),
    ({"width": 0}, "positive"),
])
def test_metadata_validation(bad, message):
    with pytest.raises(georef.GeorefError, match=message):
        georef.validate({**meta(), **bad})


def test_grid_bounds_and_pixel_mapping():
    m = meta()
    w, s, e, n = georef.wgs84_bounds(m)
    assert (w, s, e, n) == pytest.approx((W, S, E, N), abs=1e-9)
    assert georef.same_grid(m, meta()) and not georef.same_grid(m, meta(width=SIZE + 1))
    f = georef.lonlat_to_pixel(m)
    assert f(W, N) == pytest.approx((0, 0), abs=1e-6)
    assert f(E, S) == pytest.approx((SIZE, SIZE), abs=1e-6)
    px, py = georef.pixel_size_m(m)
    assert 5 < px < 6 and 5 < py < 6  # ~1.1 km box over 200 px
