"""City roads analyser: analyse the area around any point, step by step, in a background job.

Steps
  roads        OpenStreetMap roads for the area (core.osm_area)
  network      resilience analysis: critical roads, closure tests, single points of failure
  imagery      the newest and the oldest sharp Esri Wayback imagery here, with real capture dates
  segmentation U-Net road masks for both dates (needs the trained checkpoint and PyTorch)
  change       co-registration and before/after change, per road segment (ml.change_detection)

Results are written to data/areas/<id>/ (ignored by Git) and reused by the route planner and case studies.
"""
import datetime as dt
import json
import math
import threading
import time
import traceback
import uuid
from pathlib import Path

import numpy as np
from PIL import Image

from core import network_resilience, osm_area

ROOT = Path(__file__).resolve().parents[1]
AREAS = ROOT / "data" / "areas"
MAX_RADIUS_M = 2500
MIN_RADIUS_M = 300
BUFFER_M = 500
ZOOM = 17
STEPS = (("roads", "Download OpenStreetMap roads"), ("network", "Network resilience analysis"),
         ("imagery", "Fetch before and after satellite imagery"), ("segmentation", "U-Net road extraction (both dates)"),
         ("change", "Before/after change detection"))
CAUTION = ("Predicted road pixels and change flags are model observations of imagery. They are not evidence "
           "that a road is open, closed or passable.")
_model_lock = threading.Lock()
_model_cache = {}


def area_id(lat, lon, radius, releases=None):
    base = "{:.4f}_{:.4f}_{}".format(lat, lon, int(radius)).replace("-", "m")
    return base + ("_r{}-{}".format(*releases) if releases else "")


def bbox_around(lat, lon, radius_m):
    dlat = radius_m / 110574
    dlon = radius_m / (111320 * math.cos(math.radians(lat)))
    return (lat - dlat, lon - dlon, lat + dlat, lon + dlon)


def _load_model():
    from ml import artifacts
    path = Path(artifacts.load_config()["paths"]["checkpoint"])
    if not path.exists():
        raise FileNotFoundError(f"No trained checkpoint at {artifacts._rel(path)}. Train one with: python -m ml.train")
    import torch  # noqa: F401  (ImportError is reported as a missing dependency)
    from ml.model import load_model
    key = (str(path), path.stat().st_mtime)
    with _model_lock:
        if key not in _model_cache:
            _model_cache.clear()
            _model_cache[key] = load_model(path)
        return _model_cache[key] + (path,)


def _mask_png(prob, threshold, color=(170, 170, 170)):  # neutral grey, so it never reads as water
    rgba = np.zeros(prob.shape + (4,), np.uint8)
    road = prob >= threshold
    rgba[road] = color + (215,)
    return Image.fromarray(rgba, "RGBA")


def load_result(identifier):
    path = AREAS / identifier / "result.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def list_results():
    out = []
    for path in sorted(AREAS.glob("*/result.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            r = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        out.append({k: r.get(k) for k in ("id", "name", "center", "radius_m", "bbox", "created", "steps_done")})
    return out


def covering(points, min_share=0.8):
    """Newest finished analysis that contains at least `min_share` of the (lat, lon) points."""
    for summary in list_results():
        s, w, n, e = summary["bbox"]
        inside = sum(1 for lat, lon in points if s <= lat <= n and w <= lon <= e)
        if points and inside / len(points) >= min_share:
            return load_result(summary["id"])
    return None


class Job:
    def __init__(self, lat, lon, radius, name=None, run_ml=True, releases=None):
        self.id = uuid.uuid4().hex[:12]
        self.releases = releases
        self.area = area_id(lat, lon, radius, releases)
        self.lat, self.lon, self.radius, self.name, self.run_ml = lat, lon, radius, name, run_ml
        self.state = "queued"
        self.error = None
        self.steps = [{"key": k, "label": label, "state": "pending", "detail": None, "progress": None} for k, label in STEPS]
        self.started = time.time()

    def step(self, key, state, detail=None, progress=None):
        for s in self.steps:
            if s["key"] == key:
                s.update(state=state, detail=detail if detail is not None else s["detail"], progress=progress)

    def public(self):
        return {"job": self.id, "area": self.area, "state": self.state, "error": self.error, "steps": self.steps,
                "elapsed_s": round(time.time() - self.started, 1)}

    def run(self):
        self.state = "running"
        try:
            self._run()
            self.state = "done"
        except Exception as error:  # report any failure in the UI instead of a silent dead job
            traceback.print_exc()
            self.state = "failed"
            self.error = str(error) or error.__class__.__name__
            for s in self.steps:
                if s["state"] == "running":
                    s.update(state="failed", detail=self.error)

    def _imagery(self, imagery, bbox, folder):
        """Pick the two dates and download both mosaics. Returns (before, after, images)."""
        if self.releases:
            catalogue = {r["id"]: r for r in imagery.releases()}
            picked = []
            for rid in self.releases:
                if rid not in catalogue:
                    raise ValueError(f"Unknown Wayback release {rid}.")
                info = imagery.capture_info(catalogue[rid], self.lat, self.lon, ZOOM)
                if info is None:
                    raise ValueError(f"No capture metadata for release {rid} here.")
                picked.append(info)
            before, after = picked
        else:
            before, after = imagery.pick_before_after(self.lat, self.lon, ZOOM)
        images = {}
        for label, info in (("before", before), ("after", after)):
            self.step("imagery", "running", f"Downloading {label} ({info['captured']})")
            image, meta = imagery.export(bbox, ZOOM, info["release"], folder / f"{label}.png",
                                         progress=lambda f, l=label: self.step("imagery", "running", None, round(f, 2)))
            image.save(folder / f"{label}.jpg", quality=85)
            images[label] = (np.asarray(image), meta)
        return before, after, images

    def _run(self):
        folder = AREAS / self.area
        folder.mkdir(parents=True, exist_ok=True)
        bbox = bbox_around(self.lat, self.lon, self.radius)
        result = {"id": self.area, "name": self.name, "releases": list(self.releases) if self.releases else None, "center": [self.lat, self.lon], "radius_m": self.radius,
                  "bbox": list(bbox), "created": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                  "caution": CAUTION, "steps_done": []}

        def save():
            (folder / "result.json").write_text(json.dumps(result, allow_nan=False), encoding="utf-8")

        # 1. roads
        self.step("roads", "running")
        # roads 500 m beyond the circle too, so edge roads are not mistaken for dead ends
        outer = bbox_around(self.lat, self.lon, self.radius + BUFFER_M)
        try:
            ways = osm_area.clip_ways(osm_area.fetch_roads(outer), outer)
            types, source = osm_area.NETWORK_TYPES, None
        except osm_area.OsmError as error:
            # slow or no internet: carry on with the road data stored in the project
            self.step("roads", "running", "Download failed; using stored road data")
            local, source = osm_area.local_roads(outer)
            if not local:
                raise osm_area.OsmError(f"{error} No stored road data covers this area either; "
                                        "analyse it once while online (or pre-download it, see README).") from error
            ways, types = osm_area.clip_ways(local, outer), None if "main-road" in source else osm_area.NETWORK_TYPES
            result["offline"] = {"reason": str(error), "source": source}
        graph = osm_area.build_graph(ways, types)
        self.step("roads", "done", (f"Offline: {source}" if source else f"{len(ways)} OSM ways incl. a {BUFFER_M} m buffer") +
                  f", {graph.number_of_nodes()} junctions")
        result["steps_done"].append("roads")

        # 2. network
        self.step("network", "running")
        result["network"] = network_resilience.analyse(graph, core=bbox)
        st = result["network"]["stats"]
        self.step("network", "done", f"{st['road_km']} km of road, {len(result['network']['critical'])} critical roads tested")
        result["steps_done"].append("network")
        save()

        if not self.run_ml:
            for key in ("imagery", "segmentation", "change"):
                self.step(key, "skipped", "Not requested.")
            return

        # 3. imagery
        from ml import georef, imagery
        self.step("imagery", "running", "Looking up capture dates")
        try:
            before, after, images = self._imagery(imagery, bbox, folder)
        except (imagery.ImageryError, OSError, ValueError) as error:
            # the network result is saved already; imagery needs a connection (or an earlier download)
            reason = f"Satellite imagery could not be downloaded ({error}). The network analysis is complete."
            self.step("imagery", "skipped", reason)
            self.step("segmentation", "skipped", "Needs the imagery.")
            self.step("change", "skipped", "Needs the imagery.")
            result["imagery_error"] = str(error)
            save()
            return
        meta = images["after"][1]
        result["imagery"] = {"before": before, "after": after, "crs": meta["crs"], "bounds": meta["bounds"],
                             "bounds_wgs84": georef.wgs84_bounds(meta), "width": meta["width"], "height": meta["height"],
                             "pixel_m": round(sum(georef.pixel_size_m(meta)) / 2, 3), "zoom": ZOOM,
                             "provider": "Esri World Imagery Wayback", "attribution": imagery.ATTRIBUTION}
        self.step("imagery", "done", f"{before['captured']} and {after['captured']}")
        result["steps_done"].append("imagery")
        save()

        # 4. segmentation
        self.step("segmentation", "running")
        try:
            model, info, ckpt = _load_model()
        except (FileNotFoundError, ImportError) as error:
            reason = str(error) if isinstance(error, FileNotFoundError) else "PyTorch is not installed (pip install -r requirements-ml.txt)."
            self.step("segmentation", "skipped", reason)
            self.step("change", "skipped", "Needs the road masks.")
            result["segmentation"] = {"available": False, "reason": reason}
            save()
            return
        from ml import change_detection, dataset, evaluate
        from ml.predict import predict
        threshold = info.get("threshold") or 0.5
        probs = {}
        for label in ("before", "after"):
            self.step("segmentation", "running", f"Predicting {label}")
            probs[label] = predict(model, images[label][0], normalize=info.get("normalize"))
        osm_label = dataset.rasterize_roads(ways, meta)
        agreement = evaluate._round(evaluate.evaluate(probs["after"], osm_label, threshold, 3, result["imagery"]["pixel_m"]))
        _mask_png(probs["after"], threshold).save(folder / "mask_after.png")
        _mask_png(probs["before"], threshold).save(folder / "mask_before_raw.png")  # on the before image's own pixels
        Image.fromarray((probs["after"] * 255).astype(np.uint8), "L").save(folder / "prob_after.png")
        result["segmentation"] = {"available": True, "threshold": threshold, "model_version": _model_version(),
                                  "checkpoint": str(ckpt.relative_to(ROOT)) if ckpt.is_relative_to(ROOT) else str(ckpt),
                                  "agreement_with_osm_after": agreement,
                                  "road_fraction": {k: round(float((p >= threshold).mean()), 4) for k, p in probs.items()},
                                  "model_evaluation": info.get("evaluation") if isinstance(info.get("evaluation"), dict) else None}
        self.step("segmentation", "done", f"agreement with OSM (relaxed F1) {agreement['relaxed']['f1']:.2f}")
        result["steps_done"].append("segmentation")

        # 5. change detection
        self.step("change", "running", "Co-registering the two dates")
        segments = [{"id": r["id"], "name": r["name"], "highway": r["highway"], "length_m": r["length_m"],
                     "coords": [(lon, lat) for lat, lon in r["coords"]]} for r in result["network"]["roads"]]
        change = change_detection.compare(images["before"][0], images["after"][0], probs["before"], probs["after"],
                                          meta, threshold, segments)
        reg = change["registration"]
        Image.fromarray(change_detection.shift(images["before"][0], reg["dy_px"], reg["dx_px"])).save(folder / "before.jpg", quality=85)
        _mask_png(change["arrays"]["before_prob"], threshold).save(folder / "mask_before.png")
        Image.fromarray((change["arrays"]["before_prob"] * 255).astype(np.uint8), "L").save(folder / "prob_before.png")
        change_detection.render(change["arrays"]["appeared"], change["arrays"]["disappeared"]).save(folder / "change.png")
        status = {s["id"]: s for s in change["segment_results"]}
        for road in result["network"]["roads"]:
            s = status.get(road["id"])
            if s:
                road.update(change=s["status"], before_visible=s["before_visible"], after_visible=s["after_visible"])
        result["change"] = {k: v for k, v in change.items() if k not in ("arrays", "segment_results")}
        result["change"]["flagged"] = sorted(
            ({"id": s["id"], "name": s["name"], "status": s["status"], "length_m": s["length_m"],
              "before_visible": s["before_visible"], "after_visible": s["after_visible"],
              "coords": [[lat, lon] for lon, lat in s["coords"]]}
             for s in change["segment_results"] if s["status"] in ("newly_visible", "no_longer_visible") and s["length_m"] >= 40),
            key=lambda s: -s["length_m"])[:40]
        c = result["change"]["segments"]
        self.step("change", "done", f"{c['newly_visible']} newly visible, {c['no_longer_visible']} no longer visible")
        result["steps_done"].append("change")
        save()


class Jobs:
    def __init__(self):
        self._jobs = {}
        self._lock = threading.Lock()

    def start(self, lat, lon, radius=1000, name=None, run_ml=True, reuse=True, releases=None):
        lat, lon, radius = float(lat), float(lon), int(radius)
        if releases is not None:
            if not (isinstance(releases, (list, tuple)) and len(releases) == 2 and all(isinstance(r, int) for r in releases)):
                raise ValueError("releases must be [before_release, after_release].")
            releases = tuple(releases)
        if not (-85 <= lat <= 85 and -180 <= lon <= 180):
            raise ValueError("Coordinates are out of range.")
        radius = max(MIN_RADIUS_M, min(MAX_RADIUS_M, radius))
        with self._lock:
            for job in self._jobs.values():
                if job.area == area_id(lat, lon, radius, releases) and job.state in ("queued", "running"):
                    return job.public()
            existing = load_result(area_id(lat, lon, radius, releases)) if reuse else None
            seg = (existing or {}).get("segmentation") or {}
            if existing and (not run_ml
                             or ("change" in existing["steps_done"] and seg.get("model_version") == _model_version())
                             or (seg.get("available") is False and _model_version() is None)):
                return {"job": None, "area": existing["id"], "state": "done", "error": None, "steps": [], "cached": True}
            job = Job(lat, lon, radius, name, run_ml, releases)
            self._jobs[job.id] = job
        threading.Thread(target=job.run, daemon=True, name=f"area-{job.id}").start()
        return job.public()

    def get(self, identifier):
        job = self._jobs.get(identifier)
        if job is None:
            raise KeyError("Unknown analysis job.")
        return job.public()


def _model_version():
    """Identifies the checkpoint (path + modification time), so results are recomputed after retraining."""
    from ml import artifacts
    path = Path(artifacts.load_config()["paths"]["checkpoint"])
    return f"{path.name}@{int(path.stat().st_mtime)}" if path.exists() else None
