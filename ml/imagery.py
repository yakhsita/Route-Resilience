"""Multi-temporal satellite imagery from Esri World Imagery Wayback.

Wayback keeps every published release of Esri's World Imagery basemap (2014 onwards), so the same
place can be fetched as it looked in different years. This module:

* reads the release catalogue (``waybackconfig.json``),
* looks up the real capture date, sensor and resolution of the imagery shown at a point in a release
  (Esri's per-release metadata service; release date != capture date),
* picks a "before" and an "after" release for a place,
* exports a georeferenced mosaic (PNG + ``route-resilience.raster.v1`` JSON, EPSG:3857) with a disk tile cache.

    python -m ml.imagery releases --lat 12.9352 --lon 77.6245
    python -m ml.imagery export --bbox 12.9217 77.6107 12.9487 77.6383 --zoom 17 --release 43291 \
        --out data/ml/imagery/source.png

Licensing: Esri imagery is provided under Esri's terms of use. Keep exported imagery and the tile cache
out of Git (data/ml/ is ignored) and keep the attribution "Esri, Maxar, Vantor, Earthstar Geographics".
"""
import argparse
import datetime as dt
import io
import json
import math
import re
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

from ml import georef

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "ml" / "cache"
CONFIG_URL = "https://s3-us-west-2.amazonaws.com/config.maptiles.arcgis.com/waybackconfig.json"
TILE_URL = "https://wayback.maptiles.arcgis.com/arcgis/rest/services/World_Imagery/WMTS/1.0.0/default028mm/MapServer/tile/{r}/{z}/{y}/{x}"
ATTRIBUTION = "Esri, Maxar, Vantor, Earthstar Geographics"
USER_AGENT = "route-resilience-ml/0.2"
HALF = 20037508.342789244
TILE = 256
MAX_TILES = 900


class ImageryError(RuntimeError):
    pass


def _no_network(error):
    from core.osm_area import no_network
    return no_network(error)


def _get(url, timeout=30, data=None):
    request = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def releases(max_age_hours=24):
    """All Wayback releases, oldest first: [{"id", "date" (YYYY-MM-DD release date), "metadata_url"}]."""
    path = CACHE / "waybackconfig.json"
    raw = None
    if path.exists() and time.time() - path.stat().st_mtime < max_age_hours * 3600:
        raw = path.read_bytes()
    if raw is None:
        try:
            raw = _get(CONFIG_URL)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        except OSError as error:
            if not path.exists():
                raise ImageryError(f"Cannot read the Wayback release list ({error}).") from error
            raw = path.read_bytes()  # stale copy is better than nothing
    out = []
    for key, value in json.loads(raw).items():
        match = re.search(r"(\d{4}-\d{2}-\d{2})", value.get("itemTitle", ""))
        if match and key.isdigit():
            out.append({"id": int(key), "date": match.group(1), "metadata_url": value.get("metadataLayerUrl")})
    return sorted(out, key=lambda r: r["date"])


def _capture_cache():
    path = CACHE / "capture_info.json"
    try:
        return path, json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return path, {}


def capture_info(release, lat, lon, zoom=17):
    """What imagery a release shows at a point: capture date, sensor/provider, resolution. None if unknown.

    Answers are cached on disk (per release and ~100 m cell), so an area analysed once while online can be
    analysed again without a connection.
    """
    path, cache = _capture_cache()
    key = f"{release['id']}:{lat:.3f}:{lon:.3f}:{zoom}"
    try:
        info = _capture_lookup(release, lat, lon, zoom)
    except ImageryError:
        if key in cache:
            return cache[key]  # offline: what we learned last time
        raise
    if info is None:
        return cache.get(key)
    cache[key] = info
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(cache), encoding="utf-8")
    except OSError:
        pass
    return info


def _capture_lookup(release, lat, lon, zoom):
    if not release.get("metadata_url"):
        return None
    base = max(0, min(13, 23 - zoom))
    features = []
    # the metadata layer for this zoom first, then neighbouring zoom levels; retry transient failures
    for layer in (base, base - 1, base + 1, base - 2):
        if not 0 <= layer <= 13:
            continue
        query = urllib.parse.urlencode({
            "geometry": f"{lon},{lat}", "geometryType": "esriGeometryPoint", "inSR": 4326,
            "spatialRel": "esriSpatialRelIntersects", "outFields": "SRC_DATE,SRC_RES,SRC_DESC,NICE_DESC",
            "returnGeometry": "false", "f": "json"})
        for attempt in range(2):
            try:
                payload = json.loads(_get(f"{release['metadata_url']}/{layer}/query?{query}", timeout=20))
                break
            except (OSError, ValueError) as error:
                if isinstance(error, OSError) and _no_network(error):
                    raise ImageryError("No internet connection for satellite imagery.") from error
                payload = {}
                time.sleep(0.5)
        features = [f for f in payload.get("features") or [] if re.fullmatch(r"\d{8}", str(f.get("attributes", {}).get("SRC_DATE") or ""))]
        if features:
            break
    if not features:
        return None
    a = features[0]["attributes"]
    date = str(a.get("SRC_DATE") or "")
    if not re.fullmatch(r"\d{8}", date):
        return None
    return {"release": release["id"], "release_date": release["date"],
            "captured": f"{date[:4]}-{date[4:6]}-{date[6:]}", "resolution_m": a.get("SRC_RES"),
            "sensor": a.get("SRC_DESC"), "provider": a.get("NICE_DESC")}


CLOUD_LIMIT = 0.004  # share of pixels in large bright grey blobs; clear Bengaluru scenes measure < 0.001


def cloud_fraction(release_id, lat, lon, zoom=17, half=3):
    """Share of the (2*half)^2 tiles around a point covered by large bright, colourless blobs (clouds, haze).

    Bright roofs are small and scattered; clouds form blobs over ~2000 m^2. Calibrated on Koramangala:
    cloudy 2013 capture 0.009-0.014, clear captures 0.000-0.001.
    """
    import numpy as np
    from scipy import ndimage
    cx, cy = (int(v) for v in tile_xy(lat, lon, zoom))
    tiles = [(x, y) for x in range(cx - half, cx + half) for y in range(cy - half, cy + half)]
    with ThreadPoolExecutor(max_workers=6) as pool:
        images = list(pool.map(lambda xy: _tile(release_id, zoom, *xy), tiles))
    fractions = []
    for im in images:
        a = np.asarray(im, np.int16)
        bright = (a.min(2) > 200) & ((a.max(2) - a.min(2)) < 25)
        labels, n = ndimage.label(ndimage.binary_opening(bright, iterations=2))
        sizes = ndimage.sum(bright, labels, range(1, n + 1)) if n else np.zeros(1)
        fractions.append(float(sizes[sizes > 1500].sum()) / bright.size)
    return float(np.mean(fractions))


def pick_before_after(lat, lon, zoom=17, min_gap_years=4, max_resolution_m=1.0, before_year=None, screen_clouds=True):
    """Choose the newest clear imagery as "after" and the oldest sharp, clear imagery as "before".

    Only capture dates read from Esri's metadata are used, so the dates shown in the app are real.
    Releases whose imagery looks cloudy around the point are skipped (see cloud_fraction).
    """
    catalogue = releases()
    if not catalogue:
        raise ImageryError("The Wayback release list is empty.")

    def clear(info):
        if not screen_clouds:
            return True
        try:
            info["cloud_fraction"] = round(cloud_fraction(info["release"], lat, lon, zoom), 4)
        except OSError:
            return True  # cannot check: do not block on it
        return info["cloud_fraction"] <= CLOUD_LIMIT

    after, seen = None, set()
    for release in list(reversed(catalogue))[:8]:  # the newest few releases are enough
        info = capture_info(release, lat, lon, zoom)
        if not info or info["captured"] in seen:
            continue
        seen.add(info["captured"])
        if clear(info):
            after = info
            break
        if len(seen) >= 4:
            break
    if not after:
        raise ImageryError("No imagery metadata for this location in recent Wayback releases.")
    after_year = int(after["captured"][:4])
    # one release per year from the oldest, then the first that is sharp and old enough
    by_year = {}
    for release in catalogue:
        by_year.setdefault(int(release["date"][:4]), release)
    years = sorted(by_year)
    if before_year:
        years = [y for y in years if y >= int(before_year)]
    for year in years:
        if year > after_year - min_gap_years + 1:
            break
        info = capture_info(by_year[year], lat, lon, zoom)
        if not info or info["captured"] == after["captured"]:
            continue
        if int(info["captured"][:4]) > after_year - min_gap_years:
            continue
        if info.get("resolution_m") is not None and info["resolution_m"] > max_resolution_m:
            continue
        if not clear(info):
            continue
        return info, after
    raise ImageryError(f"No sharp imagery at least {min_gap_years} years older than {after['captured']} was found here.")


def tile_xy(lat, lon, z):
    n = 2 ** z
    s = math.sin(math.radians(max(-85.0, min(85.0, lat))))
    return (lon + 180) / 360 * n, (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n


def _tile(release, z, x, y):
    path = CACHE / "tiles" / str(release) / str(z) / f"{x}_{y}.jpg"
    if path.exists():
        return Image.open(path).convert("RGB")
    raw = None
    for attempt in range(3):
        try:
            raw = _get(TILE_URL.format(r=release, z=z, y=y, x=x))
            break
        except OSError as error:
            if attempt == 2 or _no_network(error):
                raise
            time.sleep(0.5 * (attempt + 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return Image.open(io.BytesIO(raw)).convert("RGB")


def export(bbox, zoom, release, out=None, progress=None, workers=6):
    """Mosaic of a WGS84 bbox (south, west, north, east). Returns (PIL image, metadata); saves if `out`."""
    south, west, north, east = bbox
    x0, y0 = (int(v) for v in tile_xy(north, west, zoom))
    x1, y1 = (int(v) for v in tile_xy(south, east, zoom))
    count = (x1 - x0 + 1) * (y1 - y0 + 1)
    if count > MAX_TILES:
        raise ImageryError(f"{count} tiles requested; lower the zoom or shrink the area (limit {MAX_TILES}).")
    image = Image.new("RGB", ((x1 - x0 + 1) * TILE, (y1 - y0 + 1) * TILE))
    jobs = [(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]
    done = 0
    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for (x, y), tile in zip(jobs, pool.map(lambda xy: _tile(release, zoom, *xy), jobs)):
                image.paste(tile, ((x - x0) * TILE, (y - y0) * TILE))
                done += 1
                if progress and done % 10 == 0:
                    progress(done / count)
    except OSError as error:
        raise ImageryError(f"Could not download imagery tiles ({error}).") from error
    size = 2 * HALF / 2 ** zoom
    bounds = [-HALF + x0 * size, HALF - (y1 + 1) * size, -HALF + (x1 + 1) * size, HALF - y0 * size]
    meta = {
        "schema": georef.SCHEMA, "kind": "satellite_image", "crs": "EPSG:3857", "bounds": bounds,
        "width": image.width, "height": image.height,
        "source": {"provider": "Esri World Imagery Wayback", "release": release, "zoom": zoom,
                   "requested_bbox_wgs84": [west, south, east, north], "tiles": count,
                   "exported": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                   "attribution": ATTRIBUTION},
    }
    if out:
        out = Path(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        image.save(out)
        georef.write_metadata(out.with_suffix(".json"), meta)
    return image, meta


def bbox_around(lat, lon, radius_m):
    dlat = radius_m / 110574
    dlon = radius_m / (111320 * math.cos(math.radians(lat)))
    return (lat - dlat, lon - dlon, lat + dlat, lon + dlon)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("releases", help="show the before/after imagery picked for a point")
    r.add_argument("--lat", type=float, required=True)
    r.add_argument("--lon", type=float, required=True)
    r.add_argument("--zoom", type=int, default=17)
    e = sub.add_parser("export", help="export a georeferenced mosaic")
    e.add_argument("--bbox", nargs=4, type=float, metavar=("SOUTH", "WEST", "NORTH", "EAST"), required=True)
    e.add_argument("--zoom", type=int, default=17)
    e.add_argument("--release", type=int, required=True)
    e.add_argument("--out", default="data/ml/imagery/source.png")
    a = parser.parse_args(argv)
    try:
        if a.cmd == "releases":
            before, after = pick_before_after(a.lat, a.lon, a.zoom)
            print(json.dumps({"before": before, "after": after}, indent=2))
        else:
            image, meta = export(a.bbox, a.zoom, a.release, a.out)
            print(f"Wrote {a.out} ({image.width}x{image.height}, {meta['source']['tiles']} tiles) and {Path(a.out).with_suffix('.json')}")
    except ImageryError as error:
        print(error, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
