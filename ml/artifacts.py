"""Where the ML files live: the U-Net checkpoint and the default image/mask for the prediction CLI.

Configuration (first match wins):
  1. env ROUTE_RESILIENCE_ML_CONFIG = path to a JSON config file
  2. config/ml.json in the repository (copy config/ml.example.json)
  3. the defaults below (all under data/ml/, which Git ignores)

Keys: checkpoint, image, mask. Relative paths are relative to the repository root.
"""
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULTS = {
    "checkpoint": "data/ml/checkpoints/unet.pt",
    "image": "data/ml/imagery/source.png",
    "mask": "data/ml/predictions/road_mask.png",
}


def _resolve(value):
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def load_config():
    """{"source": where the settings came from, "paths": {key: Path}}. Raises ValueError for a bad config file."""
    env = os.environ.get("ROUTE_RESILIENCE_ML_CONFIG")
    candidate = Path(env) if env else ROOT / "config" / "ml.json"
    values, source = {}, "defaults"
    if candidate.exists():
        try:
            values = json.loads(candidate.read_text(encoding="utf-8"))
        except ValueError as error:
            raise ValueError(f"{candidate} is not valid JSON: {error}") from error
        source = str(candidate)
    elif env:
        raise ValueError(f"ROUTE_RESILIENCE_ML_CONFIG points to {candidate}, which does not exist.")
    merged = {**DEFAULTS, **{k: v for k, v in values.items() if k in DEFAULTS and v}}
    return {"source": source, "paths": {k: _resolve(v) for k, v in merged.items()}}


def _rel(path):
    """Path relative to the repository, for display."""
    try:
        return str(Path(path).resolve().relative_to(ROOT)).replace("\\", "/")
    except ValueError:
        return str(path)


def sha256(path, chunk=1 << 20):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(chunk), b""):
            digest.update(block)
    return digest.hexdigest()
