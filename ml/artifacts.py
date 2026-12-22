"""Locate, validate and serve road-segmentation artifacts for the web app.

Configuration (first match wins):
  1. env ROUTE_RESILIENCE_ML_CONFIG = path to a JSON config file
  2. config/ml.json in the repository
  3. built-in defaults below (all under data/ml/, which Git ignores)

Config keys (paths relative to the repository root unless absolute):
  image, image_metadata, checkpoint, mask, mask_metadata

This module never fabricates artifacts. If something is missing, the status
report names the exact path that was checked and what to put there.
"""
import hashlib
import io
import json
import math
import os
from functools import lru_cache
from pathlib import Path

from ml import georef

ROOT = Path(__file__).resolve().parents[1]
DEFAULTS = {
    "image": "data/ml/imagery/source.png",
    "image_metadata": None,  # None -> sidecar next to the image (source.json)
    "checkpoint": "data/ml/checkpoints/unet.pt",
    "mask": "data/ml/predictions/road_mask.png",
    "mask_metadata": None,   # None -> sidecar next to the mask (road_mask.json)
}
MASK_RGBA = (0, 200, 215, 210)  # cyan: distinct from route blue, reroute green and closure red
MAX_DISPLAY_PX = 4096


def _resolve(value):
    if not value:
        return None
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def load_config():
    env = os.environ.get("ROUTE_RESILIENCE_ML_CONFIG")
    source, values = "defaults", {}
    candidate = Path(env) if env else ROOT / "config" / "ml.json"
    if candidate.exists():
        try:
            values = json.loads(candidate.read_text(encoding="utf-8"))
            source = str(candidate)
        except ValueError as error:
            return {"error": f"{candidate} is not valid JSON: {error}", "source": str(candidate), "paths": {}}
    elif env:
        return {"error": f"ROUTE_RESILIENCE_ML_CONFIG points to {candidate}, which does not exist.", "source": env, "paths": {}}
    merged = {**DEFAULTS, **{k: v for k, v in values.items() if k in DEFAULTS}}
    paths = {k: _resolve(v) for k, v in merged.items()}
    if paths["image"] and not paths["image_metadata"]:
        paths["image_metadata"] = georef.sidecar_path(paths["image"])
    if paths["mask"] and not paths["mask_metadata"]:
        paths["mask_metadata"] = georef.sidecar_path(paths["mask"])
    return {"source": source, "paths": paths}


def _rel(path):
    if path is None:
        return None
    try:
        return str(Path(path).resolve().relative_to(ROOT)).replace("\\", "/")
    except ValueError:
        return str(path)


def _fingerprint(paths):
    parts = []
    for key in sorted(paths):
        p = paths[key]
        if p and Path(p).exists():
            st = Path(p).stat()
            parts.append(f"{key}:{p}:{st.st_size}:{st.st_mtime_ns}")
        else:
            parts.append(f"{key}:{p}:missing")
    return "|".join(parts)


def torch_available():
    import importlib.util
    return importlib.util.find_spec("torch") is not None


def status(road_graph_bounds=None, road_graph_lines=None):
    """Full report: which artifacts exist, which mode is usable, georeferencing and alignment."""
    config = load_config()
    if "error" in config:
        return {"mode": "config_error", "config_source": config["source"], "message": config["error"], "artifacts": []}
    paths = config["paths"]
    return _status_cached(_fingerprint(paths), config["source"], tuple(sorted((k, str(v) if v else "") for k, v in paths.items())),
                          tuple(road_graph_bounds) if road_graph_bounds else None, road_graph_lines)


@lru_cache(maxsize=8)
def _status_cached(_fingerprint_key, config_source, path_items, road_graph_bounds, road_graph_lines):
    paths = {k: (Path(v) if v else None) for k, v in path_items}
    artifacts, problems = [], []

    def entry(role, path, needed_for, note=None):
        exists = bool(path and path.exists())
        item = {"role": role, "path": _rel(path), "exists": exists, "needed_for": needed_for}
        if note:
            item["note"] = note
        artifacts.append(item)
        return item

    mask_item = entry("predicted_mask", paths["mask"], "precomputed mask layer", "Single-channel PNG/TIFF, 0 = background, 255 = road")
    mask_meta_item = entry("mask_metadata", paths["mask_metadata"], "precomputed mask layer", "route-resilience.raster.v1 JSON (CRS, bounds, size, model info)")
    image_item = entry("source_image", paths["image"], "inference, imagery layer", "RGB satellite image the model reads")
    image_meta_item = entry("image_metadata", paths["image_metadata"], "inference, imagery layer", "route-resilience.raster.v1 JSON")
    ckpt_item = entry("checkpoint", paths["checkpoint"], "inference", "state_dict (.pt/.pth) matching ml/model.py, or a torch.export program (.pt2)")
    torch_ok = torch_available()

    result = {"config_source": config_source, "artifacts": artifacts, "torch_installed": torch_ok,
              "mask": None, "image": None, "alignment": None}

    def load_layer(raster_item, meta_item, path, meta_path, kind):
        if not raster_item["exists"]:
            return None
        try:
            meta = georef.read_metadata(path, meta_path if meta_item["exists"] else None)
        except georef.GeorefError as error:
            problems.append(f"{kind}: {error}")
            raster_item["problem"] = str(error)
            return None
        try:
            from PIL import Image
            with Image.open(path) as im:
                size = im.size
                mode = im.mode
        except Exception as error:  # PIL raises many types for unreadable files
            problems.append(f"{kind}: cannot read {path.name}: {error}")
            raster_item["problem"] = f"cannot read: {error}"
            return None
        if size != (meta["width"], meta["height"]):
            msg = f"image is {size[0]}x{size[1]} px but metadata says {meta['width']}x{meta['height']}"
            problems.append(f"{kind}: {msg}")
            raster_item["problem"] = msg
            return None
        w, s, e, n = georef.wgs84_bounds(meta)
        px, py = georef.pixel_size_m(meta)
        layer = {"crs": meta["crs"], "bounds": meta["bounds"], "bounds_wgs84": [w, s, e, n],
                 "width": meta["width"], "height": meta["height"], "pixel_size_m": [round(px, 3), round(py, 3)],
                 "pixel_mode": mode, "source": meta.get("source"), "file": _rel(path)}
        if kind == "mask":
            layer["model"] = meta.get("model")
            layer["evaluation"] = meta.get("evaluation")  # only what the ML pipeline measured; never filled in here
            layer["image"] = meta.get("image")
        return layer, meta

    mask = load_layer(mask_item, mask_meta_item, paths["mask"], paths["mask_metadata"], "mask")
    image = load_layer(image_item, image_meta_item, paths["image"], paths["image_metadata"], "image")
    if mask:
        result["mask"], mask_meta = mask
        result["mask"]["road_pixel_fraction"] = _road_fraction(paths["mask"])
    if image:
        result["image"], image_meta = image
    if mask and image:
        result["mask"]["aligned_with_image"] = georef.same_grid(mask_meta, image_meta)
        if not result["mask"]["aligned_with_image"]:
            problems.append("mask and source image do not share the same CRS, size and bounds; they will not line up pixel for pixel.")

    if mask:
        mode = "precomputed_mask"
    elif image and ckpt_item["exists"] and torch_ok:
        mode = "inference_ready"
    else:
        mode = "missing"
    result["mode"] = mode
    missing = [a["path"] for a in artifacts if not a["exists"] and a["role"] in ("predicted_mask", "mask_metadata")]
    if mode == "missing":
        need = []
        if not ckpt_item["exists"]:
            need.append(f"a trained U-Net checkpoint at {ckpt_item['path']}")
        if not image_item["exists"]:
            need.append(f"a satellite image at {image_item['path']}")
        if image_item["exists"] and not image_meta_item["exists"]:
            need.append(f"its georeferencing JSON at {image_meta_item['path']}")
        if not torch_ok:
            need.append("PyTorch (pip install -r requirements-ml.txt)")
        result["message"] = ("No predicted road mask found (" + ", ".join(missing) + "). To run inference you still need: "
                             + "; ".join(need) + ".") if need else "No predicted mask yet. Run inference to create one."
    elif mode == "inference_ready":
        result["message"] = "Checkpoint and image found. Run: python -m ml.predict  (see doc/ml_integration.md)."
    else:
        result["message"] = "Predicted road mask loaded."
    result["problems"] = problems

    layer = result["mask"] or result["image"]
    if layer and road_graph_bounds:
        frac = georef.overlap_fraction(layer["bounds_wgs84"], list(road_graph_bounds))
        result["alignment"] = {"road_graph": "Koramangala OSM graph", "overlap_fraction": round(frac, 4),
                               "statement": ("The raster extent overlaps the Koramangala road graph. Pixel-level registration to OSM "
                                             "is not verified beyond the agreement figures below.") if frac > 0 else
                               "The raster does not overlap the Koramangala road graph, so it is not connected to the simulator."}
        if result["mask"] and frac > 0 and road_graph_lines:
            result["alignment"]["osm_agreement"] = _osm_agreement(paths["mask"], mask_meta, road_graph_lines, road_graph_bounds)
    return result


def _road_fraction(mask_path):
    import numpy as np
    from PIL import Image
    with Image.open(mask_path) as im:
        arr = np.asarray(im.convert("L"))
    return round(float((arr >= 128).mean()), 5)


def _osm_agreement(mask_path, meta, lines, graph_bounds, buffer_m=10.0):
    """Measured overlap between predicted road pixels and OSM road centrelines (OSM is not ground truth).

    precision_vs_osm: share of predicted road pixels within buffer_m of an OSM road.
    recall_vs_osm: share of OSM road pixels (centreline buffered by buffer_m) predicted as road.
    Computed only on the part of the mask that lies inside the road graph's extent.
    """
    import numpy as np
    from PIL import Image, ImageDraw
    with Image.open(mask_path) as im:
        pred = np.asarray(im.convert("L")) >= 128
    to_px = georef.lonlat_to_pixel(meta)
    px, py = georef.pixel_size_m(meta)
    width_px = max(1, int(round(2 * buffer_m / ((px + py) / 2))))
    osm = Image.new("L", (meta["width"], meta["height"]), 0)
    draw = ImageDraw.Draw(osm)
    for line in lines:
        pts = [to_px(lon, lat) for lon, lat in line]
        if len(pts) >= 2:
            draw.line(pts, fill=255, width=width_px)
    osm = np.asarray(osm) >= 128
    # Only compare inside the road graph's extent; outside it OSM roads were not loaded.
    w, s, e, n = graph_bounds
    corners = [to_px(lon, lat) for lon, lat in ((w, s), (w, n), (e, s), (e, n))]
    c0 = max(0, int(min(c for c, _ in corners))); c1 = min(meta["width"], int(math.ceil(max(c for c, _ in corners))))
    r0 = max(0, int(min(r for _, r in corners))); r1 = min(meta["height"], int(math.ceil(max(r for _, r in corners))))
    if c1 <= c0 or r1 <= r0:
        return None
    pred, osm = pred[r0:r1, c0:c1], osm[r0:r1, c0:c1]
    if not osm.any():
        return None
    predicted = int(pred.sum())
    osm_pixels = int(osm.sum())
    return {"buffer_m": buffer_m,
            "precision_vs_osm": round(float((pred & osm).sum() / predicted), 4) if predicted else None,
            "recall_vs_osm": round(float((pred & osm).sum() / osm_pixels), 4) if osm_pixels else None,
            "note": "Agreement with OpenStreetMap centrelines, not accuracy against ground truth."}


def display_png(kind):
    """PNG bytes for the map layer: the mask recoloured with transparency, or the source image."""
    config = load_config()
    if "error" in config:
        raise FileNotFoundError(config["error"])
    paths = config["paths"]
    path = paths["mask" if kind == "mask" else "image"]
    if not path or not path.exists():
        raise FileNotFoundError(f"{_rel(path)} does not exist.")
    return _render(str(path), path.stat().st_mtime_ns, kind)


@lru_cache(maxsize=4)
def _render(path, _mtime, kind):
    import numpy as np
    from PIL import Image
    with Image.open(path) as im:
        if kind == "mask":
            arr = np.asarray(im.convert("L")) >= 128
            rgba = np.zeros(arr.shape + (4,), dtype=np.uint8)
            rgba[arr] = MASK_RGBA
            out = Image.fromarray(rgba, "RGBA")
        else:
            out = im.convert("RGB")
    if max(out.size) > MAX_DISPLAY_PX:  # keep browser memory sane; alignment is by bounds, so scaling is safe
        scale = MAX_DISPLAY_PX / max(out.size)
        out = out.resize((max(1, int(out.width * scale)), max(1, int(out.height * scale))), Image.NEAREST if kind == "mask" else Image.BILINEAR)
    buffer = io.BytesIO()
    out.save(buffer, "PNG", optimize=kind == "mask")
    return buffer.getvalue()


def sha256(path, chunk=1 << 20):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(chunk), b""):
            digest.update(block)
    return digest.hexdigest()
