"""Place search: Photon (online) biased to a 30 km city radius, plus a built-in Bengaluru place list that also works offline."""
import json
import math
import os
import re
from pathlib import Path
import time
from threading import Lock
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from core.osm_router import USER_AGENT


class GeocodingServiceError(ValueError):
    pass


SEARCH_RADIUS_M = 30000
PLACES_FILE = Path(__file__).resolve().parents[1] / "data" / "processed" / "bengaluru_places.json"


def network_error_message(service, error):
    """Plain explanation for the user; WinError 10013 means the OS or a firewall refused the connection."""
    text = str(error)
    if "10013" in text or "forbidden by its access permissions" in text:
        return (f"{service} could not connect: Windows refused the outbound connection (WinError 10013). "
                "A firewall, antivirus web shield or VPN is blocking python.exe.")
    if "timed out" in text.lower():
        return f"{service} timed out. Check the internet connection and retry."
    return f"{service} is unavailable right now ({text[:120]})."


class LocalPlaces:
    """Fuzzy search over a small, verified list of Bengaluru landmarks (works without internet)."""
    GENERIC = {"metro", "station", "stn", "the", "of", "and", "bengaluru", "bangalore", "near", "college", "road", "rd"}

    def __init__(self, path=PLACES_FILE):
        try:
            self.places = json.loads(Path(path).read_text(encoding="utf-8"))["places"]
        except (OSError, ValueError, KeyError):
            self.places = []

    @staticmethod
    def tokens(text):
        return [t for t in re.findall(r"[a-z0-9]+", text.lower().replace(".", ""))]

    def search(self, query, bias=None, limit=6):
        words = [w for w in self.tokens(query) if w not in self.GENERIC and len(w) > 1] or self.tokens(query)
        if not words:
            return []
        scored = []
        for place in self.places:
            names = [place["name"], *place.get("aliases", [])]
            haystack = set(t for n in names for t in self.tokens(n)) | set(self.tokens(place.get("locality") or ""))
            hits = sum(1 for w in words if any(w == h or (len(w) >= 3 and h.startswith(w[:6])) or (len(h) > 3 and w.startswith(h[:6])) for h in haystack))
            if hits * 2 >= len(words) + (1 if len(words) > 2 else 0):
                label = ", ".join(v for v in (place["name"], place.get("locality"), "Bengaluru", place.get("postcode")) if v)
                result = {"lat": place["lat"], "lon": place["lon"], "label": label}
                if bias and isinstance(bias, dict) and all(isinstance(bias.get(k), (int, float)) for k in ("lat", "lon")):
                    result["distance_m"] = round(math.hypot((place["lat"] - bias["lat"]) * 110574,
                                                            (place["lon"] - bias["lon"]) * 111320 * math.cos(math.radians(bias["lat"]))))
                scored.append((-hits, result.get("distance_m", 0), result))
        scored.sort(key=lambda item: item[:2])
        return [item[2] for item in scored[:limit]]


LOCAL_PLACES = LocalPlaces()


class AddressSearch:
    def __init__(self):
        self.lock = Lock()
        self.cache = {}
        self.last_request = 0.0

    def search(self, query, bias=None):
        """Local matches first, then Photon. If Photon is unreachable, local matches alone are returned."""
        if not isinstance(query, str) or not 2 <= len(query.strip()) <= 250:
            raise ValueError("Enter an address or place name between 2 and 250 characters.")
        local = LOCAL_PLACES.search(query, bias)
        try:
            online = self.online_search(query, bias)
        except GeocodingServiceError as error:
            if local:
                return [dict(place, offline=True) for place in local]
            raise GeocodingServiceError(str(error) + " No built-in Bengaluru place matches either.") from error
        merged = list(local)
        for place in online:
            if not any(abs(place["lat"] - p["lat"]) < 5e-4 and abs(place["lon"] - p["lon"]) < 5e-4 for p in merged):
                merged.append(place)
        return merged[:20]

    def online_search(self, query, bias=None):
        if not isinstance(query, str) or not 2 <= len(query.strip()) <= 250:
            raise ValueError("Enter an address or place name between 2 and 250 characters.")
        query = query.strip()
        params = {"q":query,"limit":20,"lang":"en"}
        search_center=None
        if bias is not None:
            if not isinstance(bias,dict):
                raise ValueError("Invalid search location.")
            lat,lon=bias.get("lat"),bias.get("lon")
            if any(isinstance(v,bool) or not isinstance(v,(float,int)) or not math.isfinite(v) for v in (lat,lon)) or abs(lat)>90 or abs(lon)>180:
                raise ValueError("Invalid search location.")
            search_center=(lat,lon)
            latitude_span=SEARCH_RADIUS_M/110574.0
            longitude_span=SEARCH_RADIUS_M/(111320.0*max(0.01,math.cos(math.radians(lat))))
            params.update(lat=round(lat,3),lon=round(lon,3),zoom=13,location_bias_scale=0.1,
                          bbox=",".join(str(v) for v in (max(-180,lon-longitude_span),max(-90,lat-latitude_span),min(180,lon+longitude_span),min(90,lat+latitude_span))))
        key=json.dumps(params,sort_keys=True)
        with self.lock:
            if key in self.cache:
                return self.cache[key]
            endpoint=os.environ.get("SAFENISHA_GEOCODER_URL","https://photon.komoot.io/api/")
            def fetch(parameters):
                delay=1.0-(time.monotonic()-self.last_request)
                if delay>0:time.sleep(delay)
                self.last_request=time.monotonic()
                request=Request(endpoint+"?"+urlencode(parameters),headers={"User-Agent":USER_AGENT,"Accept":"application/json"})
                try:
                    with urlopen(request,timeout=8) as response:
                        payload=json.loads(response.read(2_000_000).decode("utf-8"))
                except (HTTPError,URLError,OSError,ValueError) as error:
                    raise GeocodingServiceError(network_error_message("Address search", error)) from error
                if not isinstance(payload,dict) or not isinstance(payload.get("features"),list):
                    raise GeocodingServiceError("The address service returned an invalid response.")
                return payload["features"]
            features=fetch(params)
            if search_center:
                center_lat,center_lon=search_center
                def is_near(feature):
                    try:
                        lon,lat=feature["geometry"]["coordinates"]
                        return math.hypot((lat-center_lat)*110574,(lon-center_lon)*111320*math.cos(math.radians(center_lat)))<=SEARCH_RADIUS_M
                    except (KeyError,TypeError,ValueError):return False
                features=[f for f in features if is_near(f)]
            local=bool(search_center)
            if not features and search_center:
                # Explicitly named places farther away remain searchable too.
                features=fetch({k:v for k,v in params.items() if k!="bbox"})
                local=False
            places=[]
            for feature in features[:20]:
                try:
                    lon,lat=feature["geometry"]["coordinates"]
                    if not all(isinstance(v,(float,int)) and math.isfinite(v) for v in (lat,lon)) or abs(lat)>90 or abs(lon)>180:
                        continue
                    props=feature.get("properties",{})
                    labels=[]
                    for field in ("name","housenumber","street","district","city","state","postcode","country"):
                        value=props.get(field)
                        if isinstance(value,str) and value and value not in labels:
                            labels.append(value)
                    distance=None
                    if search_center:
                        center_lat,center_lon=search_center
                        distance=math.hypot((lat-center_lat)*110574,(lon-center_lon)*111320*math.cos(math.radians(center_lat)))
                        if local and distance>SEARCH_RADIUS_M:continue
                    place={"lat":lat,"lon":lon,"label":", ".join(labels) or query}
                    if distance is not None:place["distance_m"]=round(distance)
                    if not any(p["lat"]==lat and p["lon"]==lon for p in places):places.append(place)
                except (KeyError,ValueError,TypeError):
                    continue
            if search_center:places.sort(key=lambda p:p.get("distance_m",float("inf")))
            if len(self.cache)>=256:
                self.cache.pop(next(iter(self.cache)))
            self.cache[key]=places
            return places


def _address_parts(props):
    """Order Photon properties as a postal-style address: road, locality, city, postcode."""
    road = props.get("street") or (props.get("name") if props.get("osm_key") == "highway" else None)
    name = props.get("name") if props.get("name") != road else None
    locality = props.get("locality") or props.get("district")
    parts = []
    for value in (name, road, locality, props.get("city"), props.get("postcode")):
        if isinstance(value, str) and value and value not in parts:
            parts.append(value)
    return road, locality, parts


class ReverseGeocoder:
    """Cached Photon reverse lookups. Results are rounded to ~11 m so map clicks share cache entries."""

    def __init__(self, search=None):
        # Own lock and rate-limit clock, so background address lookups never delay what the user is typing.
        self.lock = Lock()
        self.last_request = 0.0
        self.cache = {}

    def lookup(self, lat, lon):
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in (lat, lon)) \
                or abs(lat) > 90 or abs(lon) > 180:
            raise ValueError("Invalid location.")
        key = (round(lat, 4), round(lon, 4))
        with self.lock:
            if key in self.cache:
                return self.cache[key]
            endpoint = os.environ.get("SAFENISHA_REVERSE_URL", "https://photon.komoot.io/reverse")
            delay = 1.0 - (time.monotonic() - self.last_request)
            if delay > 0:
                time.sleep(delay)
            self.last_request = time.monotonic()
            request = Request(endpoint + "?" + urlencode({"lat": key[0], "lon": key[1], "lang": "en", "limit": 1}),
                              headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
            try:
                with urlopen(request, timeout=15) as response:
                    payload = json.loads(response.read(500_000).decode("utf-8"))
            except (HTTPError, URLError, OSError, ValueError) as error:
                raise GeocodingServiceError(network_error_message("Address lookup", error)) from error
            features = payload.get("features") if isinstance(payload, dict) else None
            if not isinstance(features, list):
                raise GeocodingServiceError("The address service returned an invalid response.")
            props = features[0].get("properties", {}) if features else {}
            road, locality, parts = _address_parts(props)
            city = props.get("city")
            county = props.get("county") or ""
            if city in ("Bangalore", "Bengaluru") or (not city and ("Bangalore" in county or "Bengaluru" in county)):
                city = "Bengaluru"
            result = {"road": road, "locality": locality, "city": city,
                      "postcode": props.get("postcode"), "label": ", ".join(parts) or None}
            if len(self.cache) >= 2048:
                self.cache.pop(next(iter(self.cache)))
            self.cache[key] = result
            return result
