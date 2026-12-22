# U-Net road extraction and the City roads analyser

The web app analyses **any area** a user picks, not just Koramangala. For a point and a radius, the server:

1. downloads the OpenStreetMap roads (`core/osm_area.py`, several Overpass mirrors, cached),
2. runs a network-resilience analysis (`core/network_resilience.py`),
3. picks the newest and the oldest sharp, cloud-free satellite imagery for that spot from Esri World Imagery Wayback, with real capture dates (`ml/imagery.py`),
4. extracts roads from both images with the trained U-Net (`ml/predict.py`),
5. co-registers the two dates and compares them road by road (`ml/change_detection.py`).

The route planner and the case studies reuse these results.

## ML pipeline files

| File | Purpose |
|---|---|
| `ml/dataset.py` | Image and mask loading. Draws OSM road centrelines at typical carriageway widths as training labels, ignores a 2 px band at label edges, provides random 256 px crops with flips, rotations and colour jitter. |
| `ml/model.py` | U-Net architecture (4 levels, bilinear up-sampling, one output logit) and checkpoint loading (state_dict, `torch.export` `.pt2`, or TorchScript on older PyTorch). |
| `ml/train.py` | Training pipeline on CPU: data preparation, BCE + Dice loss, AdamW with one-cycle learning rate, best-epoch selection, threshold choice and test evaluation. |
| `ml/predict.py` | Road-mask prediction: 256 px tiles, 32 px overlap with linear blending, sigmoid, threshold. CLI writes a georeferenced mask. |
| `ml/evaluate.py` | Evaluation metrics: pixel precision, recall, F1, IoU, and relaxed (buffered) precision/recall/F1. |
| `ml/change_detection.py` | Before/after comparison: phase-correlation co-registration, pixel change, per-road-segment visibility change. |
| `ml/imagery.py` | Multi-temporal imagery source: Wayback release list, capture-date lookup, cloud screening, georeferenced mosaics with a tile cache. |
| `ml/georef.py`, `ml/artifacts.py` | Georeferencing metadata (`route-resilience.raster.v1`) and configured paths. |

## Where the data comes from

| Data | Source | Notes |
|---|---|---|
| Satellite imagery, several dates | Esri World Imagery Wayback (every basemap release since 2014) | Zoom 17, about 1.16 m per pixel in Bengaluru, EPSG:3857. Capture date, sensor and resolution are read from Esri's per-release metadata service at the location. Releases whose tiles contain large bright grey blobs (clouds) are skipped. Esri terms of use apply; keep exported imagery out of Git. |
| Road labels and road network | OpenStreetMap via Overpass API | ODbL. Labels are drawn at class widths (primary 12 m, residential 6 m, …). |

## Trained model

Trained on this laptop's CPU with `python -m ml.train`:

- **Training areas:** Koramangala, Jayanagar, Indiranagar, Malleshwaram, HSR Layout, Rajajinagar. Each area uses its newest imagery and its oldest clear capture (2013–2016), both labelled with today's OSM roads.
- **Validation:** the east 20 % strip of each training area. Used to pick the best epoch and the threshold.
- **Test:** BTM Layout and Basavanagudi. These neighbourhoods are never seen in training or threshold selection.

Measured on the two test neighbourhoods (threshold 0.35, tolerance ±3.48 m):

| Model | Test imagery | Relaxed F1 | Relaxed precision | Relaxed recall | Pixel IoU |
|---|---|---|---|---|---|
| **Current** (newest + older imagery) | newest (8 Jan 2026) | **0.735** | 0.679 | 0.801 | 0.351 |
| **Current** | older (2013 capture) | **0.753** | 0.710 | 0.802 | 0.388 |
| First run (newest imagery only) | newest | 0.746 | 0.676 | 0.834 | 0.363 |
| First run | older | 0.655 | 0.546 | 0.818 | 0.293 |

The first model, trained on 2026 imagery only, over-predicted road on the older images: it found 34 % road pixels in Koramangala on the 2013 image (a partly cloudy copy, now screened out) against 20 % in 2026. Adding each area's older capture to training raised older-imagery F1 from 0.655 to 0.753, for a small drop on the newest imagery.

The current model was trained for 18 epochs (320 crops each, batch 8) on CPU in 23 minutes. The best validation epoch was 14. It has 1.8 M parameters (U-Net, 16 base channels).

These numbers measure agreement with OpenStreetMap-derived labels, not ground truth: OSM misses some lanes, label widths are estimates, and roads built after the older capture are labelled as road on it. Relaxed metrics accept a pixel within ±3 px (≈3.5 m). The full record, including the per-epoch curve, is in `data/ml/checkpoints/unet.metrics.json` and is shown on the analyser's **Model** tab.

The checkpoint (`data/ml/checkpoints/unet.pt`, about 7 MB) and all imagery stay out of Git (`data/ml/`, `data/areas/`, `data/cache/` and `*.pt` are ignored). Re-create them with the commands below.

## Setup and run

```bash
# 1. CPU PyTorch and ML dependencies
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements-ml.txt

# 2. Train (downloads imagery + OSM for the training areas first; about 20 minutes on a laptop CPU)
python -m ml.train
#    quick smoke run:
python -m ml.train --epochs 1 --samples 32 --areas koramangala --test-areas btm_layout --out /tmp/unet.pt

# 3. Start the app and open the City roads analyser
python web_app.py            # http://127.0.0.1:8502/#roads
```

Without PyTorch or a checkpoint, the analyser still runs the network analysis and fetches imagery. The U-Net steps are marked as skipped, with the exact reason shown.

### Command-line tools

```bash
python -m ml.imagery releases --lat 12.9352 --lon 77.6245          # before/after capture picked for a point
python -m ml.imagery export --bbox 12.92 77.61 12.95 77.64 --zoom 17 --release 12718 --out data/ml/imagery/source.png
python -m ml.predict --image data/ml/imagery/source.png --out data/ml/predictions/road_mask.png --save-prob
python -m ml.evaluate --checkpoint data/ml/checkpoints/unet.pt --areas btm_layout basavanagudi
python -m ml.evaluate --pred road_mask.png --label label.png
python -m ml.change_detection --before before.png --after after.png --out out_folder
```

## Configuration

Paths are resolved in this order:

1. the `ROUTE_RESILIENCE_ML_CONFIG` environment variable (path to a JSON file),
2. `config/ml.json` (copy `config/ml.example.json`),
3. the defaults: checkpoint `data/ml/checkpoints/unet.pt`, image `data/ml/imagery/source.png`, mask `data/ml/predictions/road_mask.png`, each with a sidecar `.json`.

Georeferencing sidecar (`route-resilience.raster.v1`): `crs` (any CRS pyproj understands), `bounds` = `[minx, miny, maxx, maxy]` of the outer pixel edges in CRS units, `width`, `height`. Rasters must be north-up.

## In the web app

- **City roads analyser** (`#roads`)
  - **Inputs:** search a place, use your location, or click the map; then choose a radius (600 m, 1 km or 1.5 km).
  - **Progress:** each step is shown as it runs.
  - **Resilience tab:** share of trips still possible after the worst single closure, mean detour, single points of failure, road length, junction density and circuity.
  - **Critical roads tab:** the busiest links, each closure-tested, with the worst-affected trip shown before and after the closure. Exportable as CSV.
  - **Satellite change tab:** capture dates, co-registration shift, agreement with OSM in this area, a road-by-road change summary and a list of changed links to check.
  - **Model tab:** measured test metrics per imagery date, the training curve and the training data.
  - **Map layers:** Network (usage heat, critical-road ranks, single points of failure), Imagery (swipe or side by side, with the road mask) and Change.
- **Route planner**
  - **Route analysis:** if a finished analysis covers the route, the planner lists the critical roads and single points of failure the route relies on, plus the share of the route where the U-Net sees road on each date. If not, it offers to analyse the area.
  - **Road mask button:** overlays the newest-date mask on the route map.
  - **Live incidents:** TomTom incidents (when `TOMTOM_API_KEY` is set) and open community reports, refreshed every minute, along the route or in the map view.
- **Case studies:** **Extract roads here** runs the U-Net on the same two Wayback releases the case maps show (5 Feb 2016 and 8 Jan 2026). It reports how much of the affected road is visible on each date and can overlay both masks.

A predicted road pixel or a change flag is never treated as evidence that a road is open, closed or passable. Masks, OSM roads, inferred links and incident reports stay separate layers. Routing still uses the OSM graph.

### Network method

- **Graph:** the undirected OSM street graph, with motorway to residential roads plus links; service roads and footpaths are excluded. Roads 500 m beyond the circle are kept so edge roads are not mistaken for dead ends, but only the circle is reported.
- **Trips:** 160 sampled trips between junctions at least 400 m apart, routed by length.
- **Closure test:** the 12 most-used links are each closed in turn, and the trips that used them are re-routed.
- **Single point of failure:** a bridge edge of the graph whose loss disconnects at least 250 m of road.

### Change method

- **Co-registration:** Wayback captures can be offset by several metres. Esri gives about 8.5 m accuracy for the 2026 Bengaluru capture. The shift is estimated by phase correlation of edge images and applied to the older date.
- **Per-link visibility:** each OSM link is sampled every 2 px; its visibility is the share of samples where the model sees road.
- **Labels:**
  - *visible in both*
  - *newly visible:* ≥ 50 % now, < 25 % before
  - *no longer visible:* the reverse
  - *not detected:* both under 25 %
  - *partial:* anything else
- **Why a link can change visibility:**
  - construction or a flyover deck
  - tree growth
  - shadows
  - a different sensor
  - a real change in the road

  Each flag is a lead to check on the ground.

## API

| Endpoint | Purpose |
|---|---|
| `POST /api/areas/analyse` `{lat, lon, radius_m, name?, releases?: [before, after]}` | start (or reuse) an area job |
| `GET /api/areas/jobs/<job>` | step-by-step progress |
| `GET /api/areas`, `GET /api/areas/<id>` | saved analyses, one result |
| `GET /api/areas/<id>/{before.jpg, after.jpg, mask_before.png, mask_before_raw.png, mask_after.png, change.png}` | layers |
| `POST /api/route/analysis` `{path: [[lat, lon], …]}` | route analysis from a covering area |
| `POST /api/live/incidents` `{bbox: [s, w, n, e]}` | TomTom incidents + open reports |
| `GET /api/ml/model` | checkpoint, training record and measured metrics |
| `GET /api/ml/status`, `/api/ml/layer/{mask,image}.png` | configured single image/mask (previous integration, still available) |

## Limitations

- Labels come from OSM, so the model learns OSM's idea of a road, and the scores measure agreement with OSM.
- At zoom 17 (≈1.2 m/px), lanes under tree canopy are often missed, and wide paved areas (parking, plazas) can be predicted as road.
- Older imagery comes from different sensors and seasons. Training on both dates reduces this domain gap but does not remove it; a site-wide shift in predicted road area between dates is more likely a sensor difference than a real change.
- The masks are not converted into a routable graph; routing uses OSM.
- Overpass mirrors and Esri tiles are public services. The first analysis of an area needs the internet; repeat runs use the cache.

## Validation

```bash
python -m pytest
```

- `tests/test_city_roads.py`: graph building and clipping, resilience analysis, metrics, label drawing, co-registration and change classification, and route analysis on a saved area. All synthetic; no network needed.
- `tests/test_ml_inference.py`: tiling, blending, checkpoint loading and the prediction CLI. Skipped if PyTorch is missing.
- `tests/test_ml_artifacts.py`: configuration, metadata and the single-mask layer.
