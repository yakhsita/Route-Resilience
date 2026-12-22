"""Inference mechanics. Skipped when PyTorch is not installed (it is optional: requirements-ml.txt).

Models here are untrained and exist only to exercise loading, tiling and georeferenced output.
"""
import json

import numpy as np
import pytest
from PIL import Image

from ml import georef
from ml.predict import tiles

torch = pytest.importorskip("torch")
from ml.predict import main, predict  # noqa: E402
from ml.model import UNet, load_model  # noqa: E402


def test_tile_starts_cover_the_image():
    assert tiles(100, 256, 32) == [0]
    starts = tiles(600, 256, 32)
    assert starts[0] == 0 and starts[-1] == 600 - 256
    assert all(b - a <= 256 - 32 for a, b in zip(starts, starts[1:]))


class Constant(torch.nn.Module):
    """Returns a fixed logit everywhere, so the blended probability is known exactly."""
    def forward(self, x):
        return torch.full((x.shape[0], 1, x.shape[2], x.shape[3]), 2.0)


def test_predict_blends_tiles_and_keeps_image_size():
    rgb = np.zeros((300, 410, 3), np.uint8)
    prob = predict(Constant(), rgb, tile=128, overlap=32)
    assert prob.shape == (300, 410)
    assert np.allclose(prob, torch.sigmoid(torch.tensor(2.0)).item(), atol=1e-5)


def test_state_dict_round_trip_and_mismatch(tmp_path):
    model = UNet(base_channels=8, depth=2).eval()
    torch.save({"state_dict": model.state_dict(), "config": model.config, "threshold": 0.4}, tmp_path / "m.pt")
    loaded, info = load_model(tmp_path / "m.pt")
    x = torch.rand(1, 3, 64, 64)
    assert torch.allclose(loaded(x), model(x))
    assert info["format"] == "state_dict" and info["threshold"] == 0.4
    torch.save(UNet(base_channels=4, depth=2).state_dict(), tmp_path / "bad.pt")
    with pytest.raises(ValueError, match="do not match"):
        load_model(tmp_path / "bad.pt", config_override={"depth": 2, "base_channels": 8})


def test_cli_writes_mask_on_the_image_grid(tmp_path):
    image = tmp_path / "source.png"
    Image.fromarray(np.zeros((96, 80, 3), np.uint8)).save(image)
    meta = {"schema": georef.SCHEMA, "crs": "EPSG:3857", "bounds": [8639524.0, 1450774.0, 8639604.0, 1450870.0], "width": 80, "height": 96}
    image.with_suffix(".json").write_text(json.dumps(meta))
    model = UNet(base_channels=4, depth=2).eval()
    torch.save({"state_dict": model.state_dict(), "config": model.config}, tmp_path / "unet.pt")
    out = tmp_path / "pred" / "road_mask.png"
    assert main(["--image", str(image), "--checkpoint", str(tmp_path / "unet.pt"), "--out", str(out), "--tile", "64", "--overlap", "16"]) == 0
    mask = np.asarray(Image.open(out))
    assert mask.shape == (96, 80) and set(np.unique(mask)) <= {0, 255}
    written = json.loads(out.with_suffix(".json").read_text())
    assert written["bounds"] == meta["bounds"] and written["crs"] == "EPSG:3857"
    assert written["evaluation"] is None and written["model"]["checkpoint_sha256"]
