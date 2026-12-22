"""Live location sharing with guardians during navigation.

A signed-in user starts a share; the app then posts its position every few seconds. Anyone with the
share link (a random 128-bit token) can see the latest position, destination and ETA until the user
stops sharing or the share goes quiet for EXPIRE_S. Shares live in memory only: nothing is stored on
disk, and restarting the server ends every share.
"""
import math
import secrets
import threading
import time

EXPIRE_S = 3 * 3600
MAX_SHARES = 200


class ShareError(ValueError):
    pass


def _point(lat, lon):
    if isinstance(lat, bool) or isinstance(lon, bool) or not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
        raise ShareError("Location must be numbers.")
    if not (math.isfinite(lat) and math.isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180):
        raise ShareError("Location is out of range.")
    return round(lat, 6), round(lon, 6)


def _text(value, limit):
    return value.strip()[:limit] if isinstance(value, str) else None


class LocationShares:
    def __init__(self, clock=time.time):
        self._shares = {}
        self._lock = threading.Lock()
        self._clock = clock

    def _prune(self):
        now = self._clock()
        for token in [t for t, s in self._shares.items() if now - s["updated"] > EXPIRE_S]:
            del self._shares[token]

    def start(self, user_id, name, body):
        lat, lon = _point(body.get("lat"), body.get("lon"))
        with self._lock:
            self._prune()
            # one active share per user: starting again replaces the old link
            for token in [t for t, s in self._shares.items() if s["user"] == user_id]:
                del self._shares[token]
            if len(self._shares) >= MAX_SHARES:
                raise ShareError("Too many active shares; try again later.")
            token = secrets.token_urlsafe(16)
            now = self._clock()
            self._shares[token] = {"user": user_id, "name": _text(name, 60) or "Someone", "lat": lat, "lon": lon,
                                   "dest": _text(body.get("dest"), 120), "eta": _text(body.get("eta"), 40),
                                   "mode": _text(body.get("mode"), 20), "started": now, "updated": now, "active": True}
            return token

    def update(self, user_id, token, body):
        lat, lon = _point(body.get("lat"), body.get("lon"))
        with self._lock:
            share = self._shares.get(token)
            if not share or share["user"] != user_id:
                raise ShareError("This share has ended.")
            share.update(lat=lat, lon=lon, updated=self._clock())
            for key in ("dest", "eta", "mode"):
                if key in body:
                    share[key] = _text(body.get(key), 120)

    def stop(self, user_id, token):
        with self._lock:
            share = self._shares.get(token)
            if share and share["user"] == user_id:
                share.update(active=False, updated=self._clock())

    def view(self, token):
        """What a guardian sees. Never includes the sharer's account details beyond their display name."""
        with self._lock:
            self._prune()
            share = self._shares.get(token)
            if not share:
                return None
            return {k: share[k] for k in ("name", "lat", "lon", "dest", "eta", "mode", "active")} | {
                "updated_s_ago": round(self._clock() - share["updated"])}
