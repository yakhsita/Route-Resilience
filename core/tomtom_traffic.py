"""Fetch current TomTom incidents and compare them against route geometries."""

import json
import math
import os
from pathlib import Path
import time
from datetime import datetime, timezone
from threading import Lock
from urllib.parse import urlencode
from urllib.error import HTTPError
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
# Extra walking distance (metres) worth accepting to avoid each kind of incident. Jams scale with
# TomTom's magnitudeOfDelay (1 minor .. 3 major). Road closures (8) are always avoided when possible.
AVOID_COST_M = {1: 500, 3: 350, 5: 350, 7: 150, 9: 200, 11: 700, 14: 150, 6: 120}
SEVERE = {1, 3, 7, 8, 11}  # request a detour around these, not just prefer another alternative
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
        "road_numbers": [r for r in props.get("roadNumbers") or [] if isinstance(r, str)],
        "delay": props.get("magnitudeOfDelay") if type(props.get("magnitudeOfDelay")) is int else None,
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
        self.severe = []
        self.penalty = 0
        self.cost_m = 0
        for incident in incidents:
            geometry = feature_geometry(incident["geometry"])
            if geometry is None or not self.corridor.overlaps(geometry, 16 if geometry.geom_type == "LineString" else 25):
                continue
            self.matches.append(incident["id"])
            if geometry.geom_type == "LineString" and 8 in incident["categories"]:
                self.closures.append(geometry)
            if SEVERE & set(incident["categories"]):
                self.severe.append(geometry)
            self.penalty += max(INCIDENT_WEIGHTS.get(code, 1) for code in incident["categories"])
            delay = incident.get("delay") if incident.get("delay") in (1, 2, 3) else 1
            self.cost_m += max(AVOID_COST_M.get(code, 80) * (delay if code == 6 else 1) for code in incident["categories"])

    def avoidance_rings(self):
        return [
            list(scale(self.corridor.to_metres(line).buffer(22, quad_segs=2).simplify(3),
                       xfact=1 / self.corridor.longitude_scale, yfact=1 / 110574,
                       origin=(0, 0)).exterior.coords)
            for line in self.closures[:8]
        ]

    def severe_rings(self):
        """Avoidance polygons around closures, accidents, flooding, lane closures and hazards on this route."""
        rings = []
        for geometry in self.severe[:10]:
            shape = self.corridor.to_metres(geometry).buffer(22 if geometry.geom_type == "LineString" else 35, quad_segs=2).simplify(3)
            rings.append(list(scale(shape, xfact=1 / self.corridor.longitude_scale, yfact=1 / 110574, origin=(0, 0)).exterior.coords))
        return rings


# ---------- API key handling (the key never leaves the server) ----------
SECRETS = Path(__file__).resolve().parents[1] / "config" / "secrets.json"


def load_saved_key():
    """Use a key saved from the Settings page if the environment does not set one."""
    if os.environ.get("TOMTOM_API_KEY", "").strip() or not SECRETS.exists():
        return
    try:
        key = json.loads(SECRETS.read_text(encoding="utf-8")).get("tomtom_api_key", "")
    except (OSError, ValueError):
        return
    if isinstance(key, str) and key.strip():
        os.environ["TOMTOM_API_KEY"] = key.strip()


def key_status():
    key = os.environ.get("TOMTOM_API_KEY", "").strip()
    return {"configured": bool(key), "saved": SECRETS.exists() and bool(key),
            "hint": ("…" + key[-4:]) if len(key) >= 8 else None}


def set_key(key, remember=False, check=True):
    """Validate a TomTom key with a tiny request, then use it (and optionally save it, Git-ignored)."""
    if not isinstance(key, str) or not 10 <= len(key.strip()) <= 128 or not key.strip().isalnum():
        raise ValueError("That does not look like a TomTom API key (letters and digits only).")
    key = key.strip()
    if check:
        query = urlencode({"key": key, "bbox": "77.58,12.96,77.60,12.98", "timeValidityFilter": "present",
                           "fields": "{incidents{properties{id}}}"})
        try:
            with urlopen(f"{ENDPOINT}?{query}", timeout=8) as response:
                json.loads(response.read(1_000_000))
        except HTTPError as error:
            if error.code in (401, 403):
                raise ValueError("TomTom rejected this key. Check it on developer.tomtom.com.") from error
            raise ValueError(f"TomTom answered HTTP {error.code}; try again later.") from error
        except (OSError, ValueError) as error:
            raise ValueError(f"Could not reach TomTom to check the key ({error}).") from error
    os.environ["TOMTOM_API_KEY"] = key
    if remember:
        SECRETS.parent.mkdir(parents=True, exist_ok=True)
        SECRETS.write_text(json.dumps({"tomtom_api_key": key}), encoding="utf-8")
    return key_status()


FLOW_TILE = "https://api.tomtom.com/traffic/map/4/tile/flow/relative0/{z}/{x}/{y}.png"
FLOW_TTL = 120  # seconds; TomTom refreshes flow about every minute
_flow_cache = {}
_flow_lock = Lock()


def flow_tile(z, x, y):
    """Live traffic-flow tile (PNG, transparent except coloured roads), fetched with the server's key.

    Returns None when no key is connected. Tiles are cached briefly so panning back and forth
    does not spend the TomTom quota twice."""
    key = os.environ.get("TOMTOM_API_KEY", "").strip()
    if not key:
        return None
    if not (0 <= z <= 22 and 0 <= x < 2 ** z and 0 <= y < 2 ** z):
        raise ValueError("Tile out of range.")
    now = time.time()
    with _flow_lock:
        hit = _flow_cache.get((z, x, y))
        if hit and now - hit[0] < FLOW_TTL:
            return hit[1]
    url = FLOW_TILE.format(z=z, x=x, y=y) + "?" + urlencode({"key": key, "tileSize": 256})
    with urlopen(url, timeout=8) as response:
        png = response.read(2_000_000)
    with _flow_lock:
        if len(_flow_cache) > 600:
            for k in [k for k, v in _flow_cache.items() if now - v[0] >= FLOW_TTL] or list(_flow_cache)[:200]:
                _flow_cache.pop(k, None)
        _flow_cache[(z, x, y)] = (now, png)
    return png


def clear_key():
    os.environ.pop("TOMTOM_API_KEY", None)
    if SECRETS.exists():
        SECRETS.unlink()
    return key_status()
