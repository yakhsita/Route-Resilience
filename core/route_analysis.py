"""Route analysis for the planner, using a finished city-roads analysis that covers the route.

For a route (list of [lat, lon]) it reports:
* critical roads and single points of failure the route relies on (from core.network_resilience),
* imagery evidence: share of the route where the U-Net sees road in the newest imagery, and route
  stretches whose road segment changed visibility between the two imagery dates.
Imagery evidence is an observation of pixels, never proof that a stretch is open or closed.
"""
import math
from pathlib import Path

import numpy as np
from PIL import Image

from core import area_analysis

NEAR_M = 14  # route within this distance of a road segment counts as using it


def _xy(lat0):
    k = math.cos(math.radians(lat0))
    return lambda lat, lon: (lon * 111320 * k, lat * 110574)


def _seg_dist(p, a, b):
    ax, ay = a; bx, by = b; px, py = p
    dx, dy = bx - ax, by - ay
    t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def _densify(path_xy, step=8.0):
    out = [path_xy[0]]
    for a, b in zip(path_xy, path_xy[1:]):
        n = max(1, int(math.hypot(b[0] - a[0], b[1] - a[1]) / step))
        out += [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(1, n + 1)]
    return out


class _RouteIndex:
    """Grid of densified route points for fast "is this point near the route" checks."""

    def __init__(self, pts, cell=NEAR_M):
        self.cell = cell
        self.grid = {}
        for x, y in pts:
            self.grid.setdefault((int(x // cell), int(y // cell)), []).append((x, y))

    def near(self, p):
        cx, cy = int(p[0] // self.cell), int(p[1] // self.cell)
        return any(math.hypot(p[0] - q[0], p[1] - q[1]) <= NEAR_M
                   for dx in (-1, 0, 1) for dy in (-1, 0, 1) for q in self.grid.get((cx + dx, cy + dy), ()))


def _uses(index, coords, to_xy, share=0.6):
    """True if most of a road segment lies along the route."""
    seg = _densify([to_xy(lat, lon) for lat, lon in coords], 10.0)
    return bool(seg) and sum(index.near(p) for p in seg) / len(seg) >= share


def analyse(path):
    points = [(float(lat), float(lon)) for lat, lon in path]
    if len(points) < 2:
        raise ValueError("A route needs at least two points.")
    area = area_analysis.covering(points)
    if area is None:
        lats = [p[0] for p in points]
        lons = [p[1] for p in points]
        centre = ((min(lats) + max(lats)) / 2, (min(lons) + max(lons)) / 2)
        to_xy = _xy(centre[0])
        span = max(math.hypot(*(np.subtract(to_xy(*p), to_xy(*centre)))) for p in points)
        return {"covered": False, "suggest": {"lat": round(centre[0], 5), "lon": round(centre[1], 5),
                                              "radius_m": int(min(area_analysis.MAX_RADIUS_M, max(600, span + 300)))},
                "fits": span + 300 <= area_analysis.MAX_RADIUS_M}
    to_xy = _xy(points[0][0])
    route_pts = _densify([to_xy(*p) for p in points], 5.0)
    index = _RouteIndex(route_pts)
    net = area["network"]
    critical = [{k: c[k] for k in ("id", "name", "trips_using", "trips_cut_off", "mean_detour_pct", "worst_detour_pct")}
                for c in net["critical"] if any(_uses(index, seg, to_xy) for seg in c.get("segments", [c["coords"]]))]
    spof = [{k: s[k] for k in ("id", "name", "cut_off_road_m")} for s in net["single_points_of_failure"]
            if _uses(index, s["coords"], to_xy)]
    out = {"covered": True, "area": {"id": area["id"], "name": area.get("name"), "center": area["center"],
                                      "radius_m": area["radius_m"], "created": area["created"],
                                      "bounds_wgs84": (area.get("imagery") or {}).get("bounds_wgs84"),
                                      "has_mask": bool((area.get("segmentation") or {}).get("available"))},
           "critical_roads": critical, "single_points_of_failure": spof, "network": net["stats"], "imagery": None}

    seg_info = area.get("segmentation") or {}
    folder = area_analysis.AREAS / area["id"]
    if seg_info.get("available") and (folder / "prob_after.png").exists():
        from ml import georef
        meta = {"crs": area["imagery"]["crs"], "bounds": area["imagery"]["bounds"],
                "width": area["imagery"]["width"], "height": area["imagery"]["height"]}
        to_px = georef.lonlat_to_pixel(meta)
        threshold = seg_info.get("threshold") or 0.5
        result = {"dates": {"before": area["imagery"]["before"]["captured"], "after": area["imagery"]["after"]["captured"]},
                  "threshold": threshold}
        lat0 = points[0][0]
        inv = lambda x, y: (y / 110574, x / (111320 * math.cos(math.radians(lat0))))  # noqa: E731
        samples = [inv(*p) for p in route_pts]
        for label in ("after", "before"):
            path_png = folder / f"prob_{label}.png"
            if not path_png.exists():
                continue
            with Image.open(path_png) as im:
                prob = np.asarray(im, np.float32) / 255.0
            from scipy import ndimage
            prob = ndimage.maximum_filter(prob, size=5)
            hits = total = 0
            for lat, lon in samples:
                c, r = to_px(lon, lat)
                r, c = int(round(r)), int(round(c))
                if 0 <= r < prob.shape[0] and 0 <= c < prob.shape[1]:
                    total += 1
                    hits += prob[r, c] >= threshold
            result[f"visible_{label}_pct"] = round(100 * hits / total, 1) if total else None
        changed = []
        for road in net["roads"]:
            if road.get("change") in ("newly_visible", "no_longer_visible") and _uses(index, road["coords"], to_xy, 0.5):
                changed.append({"id": road["id"], "name": road["name"], "status": road["change"], "length_m": road["length_m"],
                                "coords": road["coords"]})
        result["changed_segments"] = changed
        result["caution"] = area_analysis.CAUTION
        out["imagery"] = result
    return out
