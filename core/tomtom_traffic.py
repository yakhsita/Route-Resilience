"""Fetch current TomTom incidents and compare them against route geometries."""

import json
import math
import os
import time
from datetime import datetime, timezone
from threading import Lock
from urllib.parse import urlencode
from urllib.request import urlopen

from shapely.affinity import scale

from core.road_evidence import RoadCorridor, feature_geometry


ENDPOINT = "https://api.tomtom.com/traffic/services/5/incidentDetails"
FIELDS = "{incidents{geometry{type,coordinates},properties{id,iconCategory,magnitudeOfDelay,events{description,iconCategory},startTime,endTime,from,to,roadNumbers,lastReportTime}}}"
CATEGORIES = {
    0: "Other incident", 1: "Accident", 2: "Fog", 3: "Dangerous conditions",
    4: "Rain", 5: "Ice", 6: "Congestion", 7: "Lane closure", 8: "Road closure",
    9: "Roadworks", 10: "Wind", 11: "Flooding", 14: "Broken-down vehicle",
}
INCIDENT_WEIGHTS = {1: 3, 3: 3, 5: 3, 7: 2, 8: 5, 11: 4}
REFRESH_SECONDS = 60


def _incident(feature):
    if not isinstance(feature, dict) or not isinstance(feature.get("properties"), dict):
        return None
    props = feature["properties"]
    geometry = feature_geometry(feature.get("geometry"))
    if geometry is None or not isinstance(props.get("id"), str):
        return None
    events = props.get("events")
    events = [event for event in events if isinstance(event, dict)] if isinstance(events, list) else []
    category = props.get("iconCategory")
    if type(category) is not int:
        category = 0
    categories = {category, *(event["iconCategory"] for event in events if type(event.get("iconCategory")) is int)}
    label = CATEGORIES.get(category, CATEGORIES[0])
    return {
        "id": props["id"], "label": label,
        "description": next((e["description"] for e in events if isinstance(e.get("description"), str)), label),
        "categories": sorted(categories),
        "road": " – ".join(props[k] for k in ("from", "to") if isinstance(props.get(k), str)),
        "reported_at": props.get("lastReportTime") or props.get("startTime"),
        "ends_at": props.get("endTime"),
        "geometry": feature["geometry"],
    }


def _bounds(routes):
    points = [point for route in routes for point in route["geometry"]["coordinates"]]
    longitudes, latitudes = zip(*points)
    # Quantize the buffered area so nearby requests share a snapshot.
    def lower(value, limit):
        return max(limit, math.floor((value - 0.005) * 100) / 100)

    def upper(value, limit):
        return min(limit, math.ceil((value + 0.005) * 100) / 100)

    return (lower(min(longitudes), -180), lower(min(latitudes), -90),
            upper(max(longitudes), 180), upper(max(latitudes), 90))


class TomTomTraffic:
    def __init__(self):
        self.cache = {}
        self.lock = Lock()

    def get(self, routes):
        key = os.environ.get("TOMTOM_API_KEY", "").strip()
        snapshot = {"source": "TomTom", "incidents": [], "fetched_at": None}
        if not key:
            return {**snapshot, "status": "disabled"}
        west, south, east, north = bounds = _bounds(routes)
        # Conservative area calculation using the greatest longitude scale in the box.
        latitude = min(abs(south), abs(north)) if south * north > 0 else 0
        area = (east - west) * (north - south) * 112 ** 2 * math.cos(math.radians(latitude))
        if area > 10000 or east - west > 180:
            return {**snapshot, "status": "area_too_large"}
        with self.lock:
            cached = self.cache.get(bounds)
            if cached and time.monotonic() - cached[0] < REFRESH_SECONDS:
                return cached[1]
            query = urlencode({"key": key, "bbox": ",".join(map(str, bounds)),
                               "timeValidityFilter": "present", "fields": FIELDS})
            try:
                with urlopen(f"{ENDPOINT}?{query}", timeout=5) as response:
                    payload = json.loads(response.read(5_000_000))
                if not isinstance(payload["incidents"], list):
                    raise ValueError("Invalid incident response")
                incidents = {item["id"]: item for entry in payload["incidents"]
                             if (item := _incident(entry)) is not None}
                snapshot.update(status="available", fetched_at=datetime.now(timezone.utc).isoformat(),
                                incidents=list(incidents.values()))
            except (OSError, ValueError, TypeError, KeyError):
                snapshot.update(status="unavailable")
            if len(self.cache) >= 64:
                self.cache.pop(next(iter(self.cache)))
            self.cache[bounds] = (time.monotonic(), snapshot)
            return snapshot


class RouteTraffic:
    def __init__(self, route, incidents):
        self.corridor = RoadCorridor(route["geometry"]["coordinates"])
        self.matches = []
        self.closures = []
        self.penalty = 0
        for incident in incidents:
            geometry = feature_geometry(incident["geometry"])
            if geometry is None or not self.corridor.overlaps(geometry, 16 if geometry.geom_type == "LineString" else 25):
                continue
            self.matches.append(incident["id"])
            if geometry.geom_type == "LineString" and 8 in incident["categories"]:
                self.closures.append(geometry)
            self.penalty += max(INCIDENT_WEIGHTS.get(code, 1) for code in incident["categories"])

    def avoidance_rings(self):
        return [
            list(scale(self.corridor.to_metres(line).buffer(22, quad_segs=2).simplify(3),
                       xfact=1 / self.corridor.longitude_scale, yfact=1 / 110574,
                       origin=(0, 0)).exterior.coords)
            for line in self.closures[:8]
        ]
