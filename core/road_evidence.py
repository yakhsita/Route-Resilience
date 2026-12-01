"""Spatial matching for provider incidents and the satellite evidence handoff."""

import json
import math
import os
from functools import lru_cache
from pathlib import Path

from shapely.affinity import scale
from shapely.geometry import LineString, shape
from shapely.errors import ShapelyError


SATELLITE_FILE = Path(__file__).resolve().parents[1] / "data" / "processed" / "satellite_segment_evidence.geojson"


def feature_geometry(geometry):
    try:
        result = shape(geometry)
        if result.geom_type in ("Point", "LineString") and not result.is_empty and result.is_valid:
            west, south, east, north = result.bounds
            if -180 <= west <= east <= 180 and -90 <= south <= north <= 90:
                return result
    except (AttributeError, KeyError, TypeError, ValueError, ShapelyError):
        pass
    return None


class RoadCorridor:
    def __init__(self, coordinates):
        line = LineString(coordinates)
        self.longitude_scale = max(1, 111320 * math.cos(math.radians(line.centroid.y)))
        self.line = self.to_metres(line)

    def to_metres(self, geometry):
        return scale(geometry, xfact=self.longitude_scale, yfact=110574, origin=(0, 0))

    def overlaps(self, geometry, radius):
        feature = self.to_metres(geometry)
        if feature.geom_type == "Point":
            return self.line.distance(feature) <= radius
        # Reject short crossings of longer linear events. Flat ends limit spillover.
        overlap = self.line.intersection(feature.buffer(radius, cap_style="flat")).length
        required = min(3 * radius, 0.6 * feature.length, 0.6 * self.line.length)
        return required > 0 and overlap >= required


@lru_cache(maxsize=4)
def _load_satellite(path, fingerprint):
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    return [
        (feature["properties"], geometry)
        for feature in payload["features"]
        if (geometry := feature_geometry(feature["geometry"])) is not None
        and geometry.geom_type == "LineString"
    ]


def satellite_evidence(coordinates, way_ids=None):
    path = Path(os.environ.get("ROUTE_RESILIENCE_SATELLITE_FILE") or SATELLITE_FILE)
    try:
        features = _load_satellite(path, path.stat().st_mtime_ns)
    except (OSError, ValueError, TypeError, KeyError):
        return {"status": "unavailable", "segments": []}
    corridor = RoadCorridor(coordinates)
    segments = []
    for properties, geometry in features:
        if way_ids is not None and str(properties.get("osm_way_id")) not in way_ids:
            continue
        if corridor.overlaps(geometry, 20):
            segments.append({
                "segment_id": properties.get("segment_id"),
                "osm_way_id": properties.get("osm_way_id"),
                "evidence_status": properties.get("evidence_status", "unknown"),
                "accessibility_status": "unknown",
                "usable_fraction": properties.get("usable_fraction"),
                "anomaly_fraction": properties.get("anomaly_fraction"),
            })
    return {"status": "matched" if segments else "no_overlap", "segments": segments}
