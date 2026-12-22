"""Spatial matching of provider incidents (TomTom) against route geometry."""

import math

from shapely.affinity import scale
from shapely.geometry import LineString, shape
from shapely.errors import ShapelyError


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
