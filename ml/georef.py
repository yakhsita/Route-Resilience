"""Georeferencing for satellite images and predicted road masks.

A raster is described by a sidecar JSON file (schema ``route-resilience.raster.v1``)::

    {
      "schema": "route-resilience.raster.v1",
      "crs": "EPSG:3857",                      # any CRS pyproj understands
      "bounds": [minx, miny, maxx, maxy],      # outer pixel edges, in `crs` units
      "width": 1024, "height": 1024,           # pixels
      "source": {...}                          # free-form provenance
    }

The raster must be north-up (no rotation or shear). GeoTIFFs are read with
rasterio when it is installed; otherwise a sidecar JSON is required.
No torch import here, so the web app can use this module without ML dependencies.
"""
import json
import math
from pathlib import Path

from pyproj import CRS, Transformer

SCHEMA = "route-resilience.raster.v1"


class GeorefError(ValueError):
    pass


def sidecar_path(raster_path):
    """Default metadata location: same name with .json (road_mask.png -> road_mask.json)."""
    return Path(raster_path).with_suffix(".json")


def read_metadata(raster_path, metadata_path=None):
    """Load and validate georeferencing for a raster. Returns a dict in the v1 schema."""
    raster_path = Path(raster_path)
    meta_path = Path(metadata_path) if metadata_path else sidecar_path(raster_path)
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except ValueError as error:
            raise GeorefError(f"{meta_path} is not valid JSON: {error}") from error
    elif raster_path.suffix.lower() in (".tif", ".tiff"):
        meta = _geotiff_metadata(raster_path)
    else:
        raise GeorefError(f"No georeferencing metadata: expected {meta_path}")
    validate(meta, where=str(meta_path))
    return meta


def _geotiff_metadata(path):
    try:
        import rasterio
    except ImportError as error:
        raise GeorefError(f"{path} is a GeoTIFF but rasterio is not installed; install it or add a sidecar JSON.") from error
    with rasterio.open(path) as dataset:
        t = dataset.transform
        if t.b or t.d:
            raise GeorefError(f"{path} is rotated or sheared; only north-up rasters are supported.")
        if dataset.crs is None:
            raise GeorefError(f"{path} has no CRS.")
        b = dataset.bounds
        return {"schema": SCHEMA, "crs": dataset.crs.to_string(), "bounds": [b.left, b.bottom, b.right, b.top],
                "width": dataset.width, "height": dataset.height, "source": {"file": path.name, "format": "GeoTIFF"}}


def validate(meta, where="metadata"):
    for key in ("crs", "bounds", "width", "height"):
        if key not in meta:
            raise GeorefError(f"{where}: missing '{key}'.")
    bounds = meta["bounds"]
    if not (isinstance(bounds, list) and len(bounds) == 4 and all(isinstance(v, (int, float)) and math.isfinite(v) for v in bounds)):
        raise GeorefError(f"{where}: 'bounds' must be [minx, miny, maxx, maxy].")
    if not (bounds[0] < bounds[2] and bounds[1] < bounds[3]):
        raise GeorefError(f"{where}: 'bounds' min values must be smaller than max values.")
    if not all(isinstance(meta[k], int) and meta[k] > 0 for k in ("width", "height")):
        raise GeorefError(f"{where}: 'width' and 'height' must be positive integers.")
    try:
        Transformer.from_crs(meta["crs"], "EPSG:4326", always_xy=True)
    except Exception as error:  # pyproj raises several types for unknown CRS strings
        raise GeorefError(f"{where}: unknown CRS {meta['crs']!r}.") from error


def wgs84_bounds(meta):
    """[west, south, east, north] in EPSG:4326, from the four corners (handles projected CRSs)."""
    t = Transformer.from_crs(meta["crs"], "EPSG:4326", always_xy=True)
    x0, y0, x1, y1 = meta["bounds"]
    lons, lats = zip(*(t.transform(x, y) for x, y in ((x0, y0), (x0, y1), (x1, y0), (x1, y1))))
    return [min(lons), min(lats), max(lons), max(lats)]


def pixel_size_m(meta):
    """Approximate ground size of one pixel in metres (x, y)."""
    w, s, e, n = wgs84_bounds(meta)
    lat = math.radians((s + n) / 2)
    return ((e - w) * 111320 * math.cos(lat) / meta["width"], (n - s) * 110574 / meta["height"])


def same_grid(a, b, tolerance_px=0.5):
    """True if two rasters share CRS, size and bounds (within half a pixel)."""
    if a["width"] != b["width"] or a["height"] != b["height"]:
        return False
    if not CRS.from_user_input(a["crs"]).equals(CRS.from_user_input(b["crs"])):
        return False
    px = (a["bounds"][2] - a["bounds"][0]) / a["width"]
    py = (a["bounds"][3] - a["bounds"][1]) / a["height"]
    return all(abs(u - v) <= tolerance_px * (px if i % 2 == 0 else py) for i, (u, v) in enumerate(zip(a["bounds"], b["bounds"])))


def overlap_fraction(bounds_a, bounds_b):
    """Share of box A (WGS84 [w, s, e, n]) that lies inside box B."""
    w, s = max(bounds_a[0], bounds_b[0]), max(bounds_a[1], bounds_b[1])
    e, n = min(bounds_a[2], bounds_b[2]), min(bounds_a[3], bounds_b[3])
    if e <= w or n <= s:
        return 0.0
    area = (bounds_a[2] - bounds_a[0]) * (bounds_a[3] - bounds_a[1])
    return (e - w) * (n - s) / area if area else 0.0


def lonlat_to_pixel(meta):
    """Return f(lon, lat) -> (col, row) as floats in raster pixel space."""
    t = Transformer.from_crs("EPSG:4326", meta["crs"], always_xy=True)
    x0, y0, x1, y1 = meta["bounds"]
    sx, sy = meta["width"] / (x1 - x0), meta["height"] / (y1 - y0)

    def convert(lon, lat):
        x, y = t.transform(lon, lat)
        return (x - x0) * sx, (y1 - y) * sy
    return convert


def write_metadata(path, meta):
    validate(meta, where=str(path))
    Path(path).write_text(json.dumps(meta, indent=2), encoding="utf-8")
