"""Image and mask loading for U-Net road segmentation.

Training labels are drawn from OpenStreetMap: every road centreline is painted onto the image grid
with a typical carriageway width for its class (core.osm_area.WIDTH_M). These are *weak* labels:
OSM can be offset from the imagery by a few metres, widths are estimates, and trees hide roads.
To soften that, pixels in a thin band around every label edge are ignored by the loss.

Areas are prepared once and cached under data/ml/training/<area>/:
    image.png + image.json   Wayback mosaic (EPSG:3857, route-resilience.raster.v1)
    label.png                OSM road label on the same grid (0/255)
"""
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from core import osm_area
from ml import georef, imagery

ROOT = Path(__file__).resolve().parents[1]
TRAINING = ROOT / "data" / "ml" / "training"
MEAN = [0.485, 0.456, 0.406]
STD = [0.229, 0.224, 0.225]

# Bengaluru neighbourhoods (south, west, north, east), about 1.4 x 1.4 km each.
AREAS = {
    "koramangala": (12.9290, 77.6180, 12.9420, 77.6320),
    "jayanagar": (12.9230, 77.5760, 12.9360, 77.5900),
    "indiranagar": (12.9710, 77.6340, 12.9840, 77.6480),
    "malleshwaram": (12.9930, 77.5640, 13.0060, 77.5780),
    "hsr_layout": (12.9050, 77.6340, 12.9180, 77.6480),
    "rajajinagar": (12.9850, 77.5450, 12.9980, 77.5590),
    # held out: never used for training or threshold selection
    "btm_layout": (12.9100, 77.6050, 12.9230, 77.6190),
    "basavanagudi": (12.9380, 77.5650, 12.9510, 77.5790),
}
TEST_AREAS = ("btm_layout", "basavanagudi")


def rasterize_roads(ways, meta, types=osm_area.ROAD_TYPES, width_scale=1.0):
    """Paint road centrelines onto the raster grid in `meta`. Returns HxW uint8 (0 background, 255 road)."""
    to_px = georef.lonlat_to_pixel(meta)
    px_m = sum(georef.pixel_size_m(meta)) / 2
    canvas = Image.new("L", (meta["width"], meta["height"]), 0)
    draw = ImageDraw.Draw(canvas)
    for way in sorted(ways, key=lambda w: osm_area.width_m(w["highway"])):
        if way["highway"] not in types:
            continue
        width = max(1, round(osm_area.width_m(way["highway"]) * width_scale / px_m))
        points = [to_px(lon, lat) for lon, lat in way["coords"]]
        draw.line(points, fill=255, width=width, joint="curve")
        r = width / 2
        for x, y in (points[0], points[-1]):  # round caps
            draw.ellipse((x - r, y - r, x + r, y + r), fill=255)
    return np.asarray(canvas)


def ignore_band(label, pixels=2):
    """1 where the loss should count, 0 in a band of `pixels` around label edges."""
    from scipy import ndimage
    road = label > 127
    edge = ndimage.binary_dilation(road, iterations=pixels) & ~ndimage.binary_erosion(road, iterations=pixels)
    return (~edge).astype(np.float32)


def load_image(path):
    """(HxWx3 uint8, metadata) for a georeferenced image."""
    meta = georef.read_metadata(path)
    with Image.open(path) as im:
        rgb = np.asarray(im.convert("RGB"))
    if (rgb.shape[1], rgb.shape[0]) != (meta["width"], meta["height"]):
        raise georef.GeorefError(f"{path} is {rgb.shape[1]}x{rgb.shape[0]} but its metadata says {meta['width']}x{meta['height']}.")
    return rgb, meta


def load_mask(path):
    with Image.open(path) as im:
        return np.asarray(im.convert("L"))


def prepare_area(name, bbox=None, release=None, zoom=17, refresh=False, log=print):
    """Download imagery + OSM for an area and draw its label. Returns dict(image, label, meta, info).

    release=None: newest Wayback imagery. release="older": the oldest sharp, cloud-free capture
    (ml.imagery.pick_before_after), so the model also learns what older satellite imagery looks like.
    """
    bbox = bbox or AREAS[name]
    lat, lon = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
    folder = TRAINING / (name if release is None else f"{name}@older")
    if release == "older" and not (folder / "info.json").exists():
        release = imagery.pick_before_after(lat, lon, zoom)[0]["release"]
    image_path, label_path, info_path = folder / "image.png", folder / "label.png", folder / "info.json"
    if not refresh and image_path.exists() and label_path.exists() and info_path.exists():
        rgb, meta = load_image(image_path)
        return {"name": folder.name, "image": rgb, "label": load_mask(label_path), "meta": meta,
                "info": json.loads(info_path.read_text(encoding="utf-8"))}
    capture = None
    if release is None:
        latest = imagery.releases()[-1]
        capture = imagery.capture_info(latest, lat, lon, zoom)
        release = latest["id"]
    else:
        capture = next((imagery.capture_info(r, lat, lon, zoom) for r in imagery.releases() if r["id"] == release), None)
    log(f"[{name}] imagery release {release} (captured {capture and capture['captured']})")
    image, meta = imagery.export(bbox, zoom, release, image_path)
    log(f"[{name}] {image.width}x{image.height} px; downloading OSM roads")
    ways = osm_area.fetch_roads(bbox)
    label = rasterize_roads(ways, meta)
    Image.fromarray(label, "L").save(label_path)
    info = {"area": name, "date": "newest" if folder.name == name else "older", "bbox": list(bbox), "release": release, "capture": capture, "zoom": zoom,
            "osm_ways": len(ways), "label_source": "OpenStreetMap centrelines drawn at class widths (core.osm_area.WIDTH_M)",
            "road_fraction": round(float((label > 127).mean()), 4)}
    info_path.write_text(json.dumps(info, indent=2), encoding="utf-8")
    return {"name": folder.name, "image": np.asarray(image), "label": label, "meta": meta, "info": info}


def split_columns(width, val_fraction=0.2):
    """Spatial split inside one image: the east strip is validation, the rest training."""
    cut = int(width * (1 - val_fraction))
    return (0, cut), (cut, width)


def _torch_dataset():
    import torch
    from torch.utils.data import Dataset

    class RoadTiles(Dataset):
        """Random crops from (image, label) pairs, each limited to a column range of its image.

        Augmentation: flips, 90-degree rotations, brightness/contrast/colour jitter (imagery from different
        satellites and seasons looks different; change detection needs the model to cope with that).
        """

        def __init__(self, areas, columns, tile=256, samples=400, augment=True, seed=0):
            self.items = []
            for area, (c0, c1) in zip(areas, columns):
                h = area["image"].shape[0]
                if c1 - c0 >= tile and h >= tile:
                    self.items.append((area["image"], area["label"], ignore_band(area["label"]), c0, c1))
            if not self.items:
                raise ValueError("No area is large enough for the tile size.")
            self.tile, self.samples, self.augment = tile, samples, augment
            self.rng = np.random.default_rng(seed)
            self.mean = np.asarray(MEAN, np.float32)
            self.std = np.asarray(STD, np.float32)

        def __len__(self):
            return self.samples

        def __getitem__(self, index):
            rng = self.rng if self.augment else np.random.default_rng(index)
            image, label, weight, c0, c1 = self.items[index % len(self.items)]
            t = self.tile
            r = int(rng.integers(0, image.shape[0] - t + 1))
            c = int(rng.integers(c0, c1 - t + 1))
            x = image[r:r + t, c:c + t].astype(np.float32) / 255.0
            y = (label[r:r + t, c:c + t] > 127).astype(np.float32)
            w = weight[r:r + t, c:c + t]
            if self.augment:
                k = int(rng.integers(0, 4))
                x, y, w = np.rot90(x, k), np.rot90(y, k), np.rot90(w, k)
                if rng.random() < 0.5:
                    x, y, w = x[:, ::-1], y[:, ::-1], w[:, ::-1]
                x = x * rng.uniform(0.75, 1.25) + rng.uniform(-0.08, 0.08)
                x = (x - x.mean()) * rng.uniform(0.8, 1.2) + x.mean()
                x = x * rng.uniform(0.92, 1.08, size=3).astype(np.float32)
                x = np.clip(x, 0, 1)
            x = (x - self.mean) / self.std
            return (torch.from_numpy(np.ascontiguousarray(x.transpose(2, 0, 1), dtype=np.float32)),
                    torch.from_numpy(np.ascontiguousarray(y[None], dtype=np.float32)),
                    torch.from_numpy(np.ascontiguousarray(w[None], dtype=np.float32)))

    return RoadTiles


def __getattr__(name):  # torch stays optional: ml.dataset.RoadTiles imports it on first use
    if name == "RoadTiles":
        return _torch_dataset()
    raise AttributeError(name)


def tile_count(bbox, zoom=17):
    x0, y0 = imagery.tile_xy(bbox[2], bbox[1], zoom)
    x1, y1 = imagery.tile_xy(bbox[0], bbox[3], zoom)
    return (math.floor(x1) - math.floor(x0) + 1) * (math.floor(y1) - math.floor(y0) + 1)
