# Route Resilience: technical documentation

This document explains how the project is built: the tech stack, the architecture, how a request flows through the system, and what every file does. Use it to find your way around the code or to present the project.

For installing and using the app, see [README.md](README.md). For the ML pipeline in depth, see [doc/ml_integration.md](doc/ml_integration.md).

---

## Contents

1. [Tech stack](#1-tech-stack)
2. [Architecture](#2-architecture)
3. [Key flows, step by step](#3-key-flows-step-by-step)
4. [Folder and file guide](#4-folder-and-file-guide)
5. [HTTP API](#5-http-api)
6. [Data and storage](#6-data-and-storage)
7. [Algorithms in one page](#7-algorithms-in-one-page)
8. [Testing](#8-testing)
9. [Security and privacy](#9-security-and-privacy)
10. [Known limitations](#10-known-limitations)
11. [How to explain the project in 5 minutes](#11-how-to-explain-the-project-in-5-minutes)

---

## 1. Tech stack

| Layer | Technology | Why |
|---|---|---|
| Web server | **Python 3** standard library `http.server` (`ThreadingHTTPServer`) | No framework to install or configure; one file serves the API and the static front end. |
| Route and road logic | **NetworkX** (graphs, Dijkstra, bridges), **Shapely** (geometry, buffers), **pyproj** (map projections), **NumPy / SciPy** (arrays, image morphology) | Standard, well-tested scientific Python. |
| OpenStreetMap data | **OSMnx** (Koramangala graph), **Overpass API** (any area, several mirrors), **Photon** (address search) | Free, open data (ODbL). |
| Routing services | **OSRM** on routing.openstreetmap.de (foot / bike / car), **Valhalla** as fallback, built-in offline Dijkstra | Real street routes; still works when the internet is blocked. |
| Live traffic | **TomTom Traffic Incidents API** | Real closures, accidents, flooding and congestion with delay levels. |
| Satellite imagery | **Esri World Imagery Wayback** (every release since 2014) + its metadata service | Same place on different dates, with real capture dates. |
| Machine learning | **PyTorch** (CPU), a **U-Net** written from scratch | Road segmentation from satellite images; trains on a laptop CPU in about 20 minutes. |
| Storage | **SQLite** (reports, accounts, sessions), JSON / PNG files (analysis results), browser **localStorage** (settings, recent places) | Zero setup; everything stays local. |
| Front end | **Vanilla JavaScript** (no framework), hand-written **SVG** map engine, CSS with design tokens, IBM Plex fonts | Fast, no build step, full control over the map. |
| Phone app | **Progressive Web App**: web app manifest, **service worker** (`sw.js`), home-screen icons, responsive layouts with a bottom tab bar, pinch-to-zoom, optional **https** (`--cert`/`--key`) | One code base for computer and phone; installable without an app store. |
| Tests | **pytest** | 177 tests, all offline with synthetic data. |
| Graph analysis toolkit | `src/graph` scripts + `src/api/main.py` (FastAPI models) | The first, day-by-day graph analysis of Koramangala; the web app reuses its routing-with-closures and nearest-road functions. |

---

## 2. Architecture

### 2.1 Big picture

```mermaid
flowchart LR
  subgraph Browser["Browser (ui/web)"]
    UI[index.html + styles.css]
    APP[app.js<br/>planner, reports, profile]
    AN[analyser.js<br/>City roads analyser]
    CS[cases.js]
    SH[sharing.js / traffic.js]
    MAP[map.js<br/>SVG map engine]
    DATA[data.js<br/>API client]
    SW[sw.js<br/>offline cache, installable]
  end

  subgraph Server["Python server (web_app.py)"]
    H[HTTP handler<br/>/api/*]
    JS[core/journey_service.py<br/>route planning]
    AA[core/area_analysis.py<br/>background jobs]
    RA[core/route_analysis.py]
    LS[core/location_share.py]
    ACC[core/accounts.py]
    HZ[hazards/*<br/>reports]
    API[src/api/main.py<br/>Koramangala graph]
  end

  subgraph ML["ml/ (PyTorch, optional)"]
    IMG[imagery.py]
    PRED[predict.py + model.py]
    CHG[change_detection.py]
    TR[train.py / dataset.py / evaluate.py]
  end

  subgraph External["External services"]
    OSRM[(OSRM / Valhalla)]
    TT[(TomTom)]
    OVP[(Overpass / Photon)]
    ESRI[(Esri tiles + Wayback)]
  end

  DB[(SQLite)]
  FILES[(data/areas, data/ml,<br/>data/cache)]

  APP & AN & CS & SH --> DATA --> H
  APP & AN & CS --> MAP --> SW --> ESRI
  H --> JS & AA & RA & LS & ACC & HZ & API
  JS --> OSRM & TT
  AA --> OVP & IMG & PRED & CHG
  IMG --> ESRI
  HZ & ACC --> DB
  AA & RA --> FILES
```

The same picture in text form:

```
 Browser ─ index.html, styles.css
   app.js ──────┐  analyser.js ─┐  cases.js ─┐  sharing.js, traffic.js
                ▼               ▼            ▼
             data.js (fetch /api/...)       map.js (SVG map, tiles from Esri)
                │
 ───────────────┼──────────────── HTTP (JSON) ───────────────────────────────
                ▼
 web_app.py  ──► journey_service ──► osm_router (OSRM/Valhalla/offline) ──► route
             │                  ├──► hazards (SQLite reports) ─► avoid
             │                  ├──► tomtom_traffic ─► avoid / rank
             │                  └──► hazard_detour, route_scoring
             ├──► area_analysis (thread) ─► osm_area (Overpass) ─► network_resilience
             │                          └─► ml.imagery ─► ml.predict (U-Net) ─► ml.change_detection
             ├──► route_analysis (reads saved area results)
             ├──► accounts (SQLite) + location_share (memory)
             └──► src/api/main.py (Koramangala graph: inspect road, case-study closures)
```

### 2.2 Design choices

- **One process, no build step.** `python web_app.py` serves everything. The front end is plain files, so changes show after a reload.
- **One front end, three layouts.**
  - **Wider than 1100 px:** panel on the left, maps on the right.
  - **1100 px or narrower:** stacked. In the planner, the search boxes come first, then the maps, then the route details; on the other screens the map comes first.
  - **640 px or narrower (phones):** the bottom tab bar replaces the menu button, controls get smaller, and inputs are 16 px so iOS doesn't zoom in on focus. The layout also respects the notch and home bar (safe areas).
- **Installable.** `manifest.webmanifest` and `sw.js` make the site a Progressive Web App:
  - The app shell is fetched network-first, so updates show straight away, with a cached copy for weak connections.
  - Map tiles are cached as you view them (up to 600).
  - `/api/*` is never cached, so routes, reports and live traffic are always current.
- **Heavy work runs in background jobs.** Area analysis (downloads, network analysis, U-Net) runs in a thread; the browser polls `/api/areas/jobs/<id>` and shows each step.
- **Everything degrades gracefully.**
  - No internet for routing: the offline main-road router.
  - No TomTom key: community reports only.
  - No PyTorch or checkpoint: the U-Net steps are marked "skipped" with the reason.
  - Address search offline: the built-in place list.
- **Honesty is built into the data model.** Imagery results carry a `caution` field, metrics say they are measured against OSM, and change flags are "observations", never closures.

---

## 3. Key flows, step by step

### 3.1 Planning a route

1. **`app.js`:** the user picks a start and destination (the `Endpoint` class handles search, recent places and map clicks), then `findRoutes()` calls `data.getRouteResult()`, which sends `POST /api/routes`.
2. **`web_app.py`:** passes the request to `JourneyService.plan(body)` in `core/journey_service.py`.
3. **`journey_service.plan`:**
   1. **Route alternatives:** asks `osm_router.get_route_alternatives(start, end, mode)` for up to 3 routes. OSRM is tried first, then Valhalla, then `offline_router` if both fail.
   2. **Scoring:** `route_scoring.score_route_alternatives` scores each route against reported hazards and the synthetic risk zones.
   3. **Reports:** collects every open community report (`hazards.hazard_service`). If the preferred route passes one, it asks the router for routes that avoid hazard polygons (`exclude_polygons`) and picks a clear one.
   4. **Live traffic:** gets TomTom incidents for the area (`tomtom_traffic.TomTomTraffic.get`, cached for 60 s). `RouteTraffic` measures which incidents each route passes. Routes are ranked by closures first, then by distance plus a cost in metres per incident: accident 500 m, flooding 700 m, a jam 120–360 m depending on its delay level. Around severe incidents it asks the router for a detour.
   5. **Response:** returns both the shortest route and the recommended one, with distance, duration (never faster than typical city speed for the mode), steps, matched incidents and avoided report IDs.
4. **`app.js`:** `renderPlan()` builds the panel:
   - the summary;
   - the Route analysis card (`routeCard`);
   - Live traffic (`renderLive`).

   `drawPlan()` draws the before/after maps. `loadRouteAnalysis()` calls `POST /api/route/analysis`, and if the area has never been analysed, starts the analysis.
5. **Every minute:** `refreshLive()` calls `POST /api/live/incidents`. If incidents or reports near the route change, `findRoutes()` runs again.

### 3.2 Navigation

1. **Start journey:** `openModePicker()` shows Walk / Bicycle / Two-wheeler / Car, and **Start navigation** calls `startJourney()`.
2. **Planning for the vehicle:** the route is planned again with `mode` (OSRM `foot` / `bike` / `car` profile). `navigator.geolocation.watchPosition` updates the position; every 50 m the route is re-planned from the current position.
3. **Next turn:** `nextStep()` projects the position onto the route and finds the next manoeuvre; `renderNav()` (the map card) and `renderJourney()` (ETA and directions) show it.
4. **Sharing:** if location sharing is on, `sharing.js` calls `POST /api/share/start`, then `/api/share/update` every 15 s.

### 3.3 Analysing an area (City roads analyser)

1. **`analyser.js` `run()`:** `data.areas.run()` sends `POST /api/areas/analyse`, then polls `GET /api/areas/jobs/<job>`.
2. **`core/area_analysis.Job._run()`** (in a thread):
   1. **roads:** `osm_area.fetch_roads` (Overpass, cached) and `build_graph`, with a 500 m buffer beyond the circle.
   2. **network:** `network_resilience.analyse(graph, core=bbox)`.
   3. **imagery:** `ml.imagery.pick_before_after` (real capture dates, cloud screening), then `export` for both dates.
   4. **segmentation:** `ml.predict.predict` with the U-Net, plus agreement with OSM labels (`ml.evaluate`).
   5. **change:** `ml.change_detection.compare` (co-registration, pixel change, per-road visibility).
3. **Results:** written to `data/areas/<id>/result.json` and PNG/JPG layers. The front end draws them with `map.extraRasters` and `scene.lines`.

### 3.4 Reporting an incident

`app.js` (report form) sends `POST /api/hazards`. `hazard_service.add_hazard` validates the report and `database.insert_hazard` stores it in SQLite. `refreshAll()` then re-plans any open route.

### 3.5 Opening on a phone and installing

1. **Serving it to the phone:** the server runs with `--host 0.0.0.0` so the phone can reach it. Add `--cert`/`--key` for https (`web_app.main` wraps the socket with `ssl`), or put a tunnel such as cloudflared in front of it. Browsers only allow geolocation and service workers on secure origins: https, or `localhost` on the computer itself.
2. **Registering the service worker:** `app.js` registers `sw.js` when `window.isSecureContext` is true. It listens for `beforeinstallprompt` to show **Install app** in Settings, and shows the iPhone instructions (Share → Add to Home Screen) on iOS.
3. **Offline caching:** `sw.js` caches the shell on install, and caches each new tile request in `rr-tiles-v1`.
4. **Requests over https:** the cross-origin check in `do_POST` accepts the page's own origin on both `http://` and `https://`. The session cookie is marked `Secure` when the connection is TLS.

### 3.6 Location sharing

- **Settings card** (`sharing.js`): if the user isn't signed in, it links to Profile; contacts have a **Share** flag (`core/accounts.validate`).
- **Starting a share:** `POST /api/share/start` (signed-in only) makes `LocationShares.start` create a random token and return `/share/<token>`.
- **The guardian's page:** opens `share.html`, which polls `GET /api/share/<token>` every 10 s.
- **Messages:** WhatsApp (`https://wa.me/<number>?text=`) and SMS (`sms:`) links contain the live link and a Google Maps pin.

---

## 4. Folder and file guide

Line counts are approximate and show where the weight of the code is.

### 4.1 Entry point

| File | Lines | What it contains |
|---|---|---|
| `web_app.py` | 265 | The HTTP server. `Handler.do_GET` serves static files, `/api/*` reads, area layers and `/share/<token>`. `do_POST` handles routes, geocoding, reports, accounts, area jobs, route analysis, live incidents, TomTom key and location sharing. It maps errors to HTTP status codes, rejects cross-origin POSTs, serves the manifest with its MIME type, and takes the command-line options `--port`, `--host`, `--database`, and `--cert`/`--key` for https. |

### 4.2 `core/`: application logic

| File | Lines | What it contains |
|---|---|---|
| `journey_service.py` | 330 | **Route planning service** (`JourneyService.plan`): route alternatives, avoiding reports, TomTom ranking and detours, packaging the response. |
| `osm_router.py` | 140 | Client for OSRM (foot/bike/car) with a Valhalla fallback, retries, `MODES` (profile, costing, city speed), and the offline fallback. |
| `offline_router.py` | 160 | Dijkstra on the packed Bengaluru main-road network (`data/processed/bengaluru_main_roads.json.gz`), used when routing services are unreachable. |
| `hazard_detour.py` | 230 | Builds detours around hazards during a journey without dead-end excursions: divergence points and exclusion polygons. |
| `route_scoring.py` | 130 | Scores route alternatives on reported hazards and the synthetic risk zones; picks the shortest and the preferred route. |
| `risk_alternatives.py`, `synthetic_routing.py`, `risk_engine.py`, `incident_model.py` | 60–145 each | Risk-zone model built on *synthetic* area-month records (clearly labelled as synthetic): hotspot bypasses, kernel risk field, count model. |
| `tomtom_traffic.py` | 200 | TomTom client (`TomTomTraffic`, 60 s cache), incident parsing (type, delay), `RouteTraffic` (which incidents a route passes, closures, cost in metres, avoidance polygons), and key management (`set_key`, `clear_key`, `key_status`). |
| `road_evidence.py` | 45 | Geometry matching of TomTom incidents against a route (`RoadCorridor`, `feature_geometry`). |
| `geocoding.py` | 230 | Address search (Photon, 30 km city radius) plus `LocalPlaces`, an offline list of 100 Bengaluru places with aliases. Reverse geocoding gives postal-style addresses. Explains `WinError 10013`. |
| `accounts.py` | 190 | Accounts in SQLite: PBKDF2 password hashes, revocable sessions in HttpOnly cookies, profile validation (contacts with a `share` flag), `identity()`. |
| `location_share.py` | 85 | `LocationShares`: in-memory live-location sessions with random tokens, owner-only updates and a 3-hour expiry. |
| `osm_area.py` | 170 | Overpass client with several mirrors, retries and a cache. `clip_ways`, and `build_graph`, which merges straight-through nodes into an undirected street graph. |
| `network_resilience.py` | 190 | Trip sampling, link usage, closure tests (detour %, trips cut off, before/after example paths), bridge-based single points of failure, and network statistics. |
| `area_analysis.py` | 300 | Background `Job` and `Jobs` manager for the analyser (5 steps), the result files, `covering()` (which saved area covers a route), and cache invalidation when the model changes. |
| `route_analysis.py` | 125 | For a route: critical roads and single points of failure it uses, and the share of the route where the U-Net sees road on each date. Uses a grid index for speed. |

### 4.3 `ml/`: satellite road extraction

| File | Lines | What it contains |
|---|---|---|
| `imagery.py` | 290 | Wayback release list, capture-date lookup, `cloud_fraction`, `pick_before_after`, tile cache and georeferenced mosaics. Command-line tool (`releases`, `export`). |
| `dataset.py` | 190 | `rasterize_roads` (OSM lines drawn at road widths as labels), `ignore_band`, `prepare_area`, `split_columns`, and the `RoadTiles` PyTorch Dataset with augmentation. |
| `model.py` | 110 | The `UNet` (encoder/decoder with skip connections) and `load_model` (state_dict, torch.export `.pt2`, TorchScript). |
| `train.py` | 160 | Training loop: BCE + Dice loss with an ignore band, AdamW with a one-cycle schedule, best-epoch choice, threshold tuning, test evaluation by date, saving the checkpoint and metrics. |
| `predict.py` | 130 | Tiled inference (256 px tiles, 32 px overlap, linear blending). Command-line tool that writes a georeferenced mask. |
| `evaluate.py` | 120 | Pixel precision, recall, F1 and IoU; relaxed (±3 px) metrics; `best_threshold`. |
| `change_detection.py` | 190 | Phase-correlation alignment, pixel change with clean-up, per-road-segment visibility classes, the change overlay. |
| `georef.py` | 135 | Raster metadata schema (`route-resilience.raster.v1`), CRS transforms and pixel/coordinate conversion. |
| `artifacts.py` | 55 | Where the ML files live (`config/ml.json` or defaults): checkpoint, default image and mask; file hashes. |

### 4.4 `hazards/`: community reports

| File | What it contains |
|---|---|
| `database.py` | SQLite table and queries for reports (insert, list, confirmed, update status). |
| `hazard_service.py` | Validation (type, coordinates, description) and moderation states: new, confirmed, resolved. |

### 4.5 `src/`: first-version graph analysis (Koramangala)

| File | What it contains |
|---|---|
| `src/api/main.py` | Functions over the Koramangala OSMnx graph: shortest route with closed edges, nearest road (direction, type, one-way) and road edges by name. Used by **Inspect road** and **Case studies**. |
| `src/graph/*.py` | The day-by-day analysis scripts from the project plan: Dijkstra, bridges and articulation points, betweenness, single and multiple closures, vulnerability ranking, criticality and impact heatmaps, graph input/output, OSM adapter. |

### 4.6 `ui/web/`: front end

| File | Lines | What it contains |
|---|---|---|
| `index.html` | 450 | App shell: sidebar navigation, top bar, SOS menu, the phone tab bar, and every view's markup (planner, reports, analyser, case studies, settings with the install card, profile). Install meta tags (manifest, theme colour, iOS icon) are in the `<head>`; the SVG icons are defined once at the top. |
| `css/styles.css` | 1000 | Design tokens (colours, radii, shadows; light and dark themes) and the styles for every component. Responsive rules: 1100 px or narrower, the panels stack, with the map placement set per screen; 640 px or narrower, the phone layout (tab bar, safe areas, compact controls). |
| `js/map.js` | 630 | **`SN.Map`**: a slippy map with tiles, pan and zoom, fit-to-bounds, linked maps, and an SVG overlay layer. Layers: roads, styled lines, critical corridors, routes, closures, incidents and reports with type icons, rasters, pins, popups. `SN.kinds` maps incident types to symbols. Touch: drag, fling, two-finger pinch and double-tap zoom. |
| `js/data.js` | 185 | API client: routes, geocoding, reverse geocoding (queued and cached), reports, accounts, area jobs, route analysis, live incidents. |
| `js/app.js` | 1275 | Shell and navigation, SOS menu, `Endpoint` (place search, recent places and routes), **route planner** (route card, live traffic, route analysis, navigation, vehicle picker, turn-by-turn), incident reports, settings, profile and contacts. |
| `js/analyser.js` | 395 | City roads analyser: area picker, job progress, Resilience, Critical roads, Satellite change and Model tabs; Network, Imagery and Change map layers; CSV export. |
| `js/cases.js` | 220 | Case studies: dated imagery, closures and reroute on the Koramangala graph, U-Net extraction with the same imagery releases. |
| `js/sharing.js` | 120 | Location sharing: the Settings card, starting/updating/stopping the share during navigation, WhatsApp/SMS buttons. |
| `js/traffic.js` | 35 | The TomTom key form in Settings. |
| `share.html` | 75 | The page guardians open: a live map, destination and ETA. |
| `manifest.webmanifest` | 25 | Web app manifest: name, colours, start page, icons, home-screen shortcuts (Plan a route, Report an incident). |
| `sw.js` | 55 | Service worker: cached app shell (network first), map-tile cache (up to 600 tiles), never caches `/api/`. |
| `img/logo.svg` | | The logo: a road in perspective leading to a destination pin. |
| `img/icon-192.png`, `icon-512.png`, `icon-maskable-512.png`, `apple-touch-icon.png` | | Home-screen icons rendered from the logo (Android, maskable, iPhone). |

### 4.7 Data, configuration and tools

| Path | What it is | In Git? |
|---|---|---|
| `data/raw/koramangala_roads.graphml` | Koramangala street graph (OSMnx) | yes |
| `data/processed/koramangala_criticality.json` | 100-trip criticality analysis | yes |
| `data/processed/bengaluru_main_roads.json.gz` | Packed main-road network for offline routing (688 KB) | yes |
| `data/processed/bengaluru_places.json` | 100 Bengaluru places with aliases (offline search) | yes |
| `data/safenisha.sqlite3` | Reports, accounts, sessions | no (local) |
| `data/areas/<id>/` | Analyser results (result.json, imagery, masks) | no |
| `data/ml/` | Training data, checkpoints (`unet.pt`, `unet.metrics.json`), imagery | no |
| `data/cache/` | Cached OSM downloads | no |
| `config/ml.example.json` | Template for ML paths | yes |
| `config/secrets.json` | Saved TomTom key | no |
| `tools/build_offline_graph.py` | Rebuilds the offline road file from GraphML | yes |
| `requirements.txt`, `requirements-ml.txt` | Python dependencies (base; ML) | yes |
| `case_study.md`, `doc/` | Case studies, ML guide, graph logic, original plan, screenshots | yes |

### 4.8 `tests/`

| Test file | Covers |
|---|---|
| `test_live_road_evidence.py` | TomTom matching and caching, reroute around closures, automatic avoidance of open reports, ranking by severity, travel modes, key handling. |
| `test_offline_services.py` | Local place search, offline router, reroute fallback when routing services are unreachable. |
| `test_city_roads.py` | Graph building and clipping, resilience analysis, metrics, label drawing, co-registration and change classes, route analysis. |
| `test_location_share.py` | Share lifecycle, privacy, expiry, contact share flag. |
| `test_ml_inference.py`, `test_ml_config_georef.py` | U-Net tiling, checkpoint loading, prediction command line; ML config and georeferencing. |
| `test_hazards.py` | Report validation, categories, coordinates, database migration and persistence. |
| `test_api_road_selection.py`, `test_osm_routing.py`, `test_*criticality*`, `test_*closure*`, `test_resilience.py`, `test_vulnerability.py`, … | The Koramangala graph analysis in `src/`. |

---

## 5. HTTP API

All endpoints return JSON unless noted. POST bodies are JSON; cross-origin POSTs are rejected.

| Method and path | Purpose |
|---|---|
| `POST /api/routes` | Plan a route `{start, destination, mode?, avoid_report_ids?, force_reroute?, journey_active?, current_location?}`. |
| `POST /api/geocode`, `POST /api/reverse` | Address search and reverse geocoding. |
| `GET/POST /api/hazards`, `POST /api/hazards/status` | List and add reports; confirm or resolve them. |
| `POST /api/live/incidents` | TomTom incidents and open reports in a bounding box. |
| `POST /api/route/analysis` | Route analysis from a saved area. |
| `POST /api/areas/analyse`, `GET /api/areas/jobs/<job>` | Start an area analysis and track its progress. |
| `GET /api/areas`, `GET /api/areas/<id>`, `GET /api/areas/<id>/<layer>` | Saved analyses, one result, image layers. |
| `GET /api/ml/model` | Checkpoint, training record and measured metrics. |
| `GET/POST /api/settings/tomtom` | TomTom key status, save (checked first) or remove. |
| `POST /api/share/start`, `/update`, `/stop`; `GET /api/share/<token>`; `GET /share/<token>` | Live location sharing. |
| `POST /api/auth/register`, `/login`, `/logout`; `GET /api/auth/me`; `POST /api/profile` | Accounts and profile. |
| `POST /api/simulation/nearest-road`, `/road-edges`, `/route` | Koramangala graph (Inspect road, case studies). |

---

## 6. Data and storage

- **SQLite** (`data/safenisha.sqlite3`): `hazards` (reports), `users` (profile JSON, password hash), `account_sessions` (hashed session tokens with expiry).
- **Files**: analyser results and ML artifacts under `data/`, described by `route-resilience.raster.v1` sidecar JSON files (CRS, bounds, size).
- **Memory**: TomTom cache (60 s), location shares (up to 3 h), loaded U-Net model, area jobs.
- **Browser localStorage** (`rr.*`): theme, basemap, sidebar state, travel mode, sharing toggle, recent places and routes.

---

## 7. Algorithms in one page

| Problem | Method | Where |
|---|---|---|
| Shortest path | Dijkstra on road length | NetworkX, `offline_router.py`, OSRM |
| Avoiding a reported issue | Router asked to avoid polygons around hazards; checked again afterwards | `journey_service.py`, `hazard_detour.py` |
| Weighing live traffic | Closures first, then distance + cost in metres per incident (scaled by TomTom delay level) | `tomtom_traffic.RouteTraffic`, `journey_service.traffic_rank` |
| Critical roads | 160 sampled trips, link usage counts, remove each top link and re-route | `network_resilience.analyse` |
| Single points of failure | Graph bridges that cut off ≥ 250 m of road | `network_resilience.analyse` |
| Edge effects | Analyse a graph extended 500 m beyond the area, report only inside it | `area_analysis`, `network_resilience(core=…)` |
| Road segmentation | U-Net (4 levels, 1.8 M parameters), BCE + Dice loss, OSM labels with an ignore band | `ml/model.py`, `ml/train.py` |
| Labels across dates | Train on newest + oldest clear capture | `ml/dataset.prepare_area(release="older")` |
| Cloud screening | Share of large bright, colourless blobs in the image tiles | `ml/imagery.cloud_fraction` |
| Aligning two dates | Phase correlation of edge images (FFT) | `ml/change_detection.estimate_shift` |
| Road change | Per-segment visibility before/after (≥ 50 % / < 25 %) | `ml/change_detection.segment_change` |
| Evaluation | Pixel IoU/F1 + relaxed precision/recall within ±3 px, on unseen neighbourhoods | `ml/evaluate.py` |
| Next turn | Project position on route, first manoeuvre further along | `app.js nextStep()` |

Measured U-Net results (unseen BTM Layout and Basavanagudi, against OSM labels): relaxed F1 **0.735** on 2026 imagery and **0.753** on 2013 imagery. Details are in [doc/ml_integration.md](doc/ml_integration.md).

---

## 8. Testing

```bash
python -m pytest                 # all 177 tests, offline
python -m pytest tests/test_city_roads.py -q
```

Tests use synthetic graphs, fake TomTom responses and temporary databases, so they need no internet or API keys. ML tests are skipped without PyTorch.

---

## 9. Security and privacy

- **Passwords:** PBKDF2 hashes with a salt. Sessions are random tokens stored as SHA-256 hashes, sent as `HttpOnly; SameSite=Strict` cookies.
- **Requests:** cross-origin POSTs are refused, and request bodies are limited to 1 MB.
- **TomTom key:** kept on the server (environment variable or Git-ignored `config/secrets.json`); the browser only sees its last 4 characters.
- **Location shares:** 128-bit random tokens, kept in memory only, updatable only by their owner, and expire after 3 hours. The guardian page shows a display name only.
- **Network exposure:** the server listens on `127.0.0.1` by default; `--host 0.0.0.0` exposes it to the local network, and a tunnel exposes it to anyone with the link.
- **https:** `--cert`/`--key` enable TLS, which also marks the session cookie `Secure`. Certificates (`*.pem`) are Git-ignored.

---

## 10. Known limitations

- Live data is only as complete as TomTom and community reports.
- Travel times use typical city speeds, not live speeds.
- U-Net labels come from OpenStreetMap, so its scores measure agreement with OSM, not ground truth. Roads under trees are often missed.
- Predicted masks are not turned into a routable graph; routing uses OSM.
- The app cannot send messages by itself; location sharing prepares WhatsApp/SMS messages for the user to send.
- The live link needs a reachable server (same Wi-Fi with `--host 0.0.0.0`, a tunnel, or a deployment).
- On a phone, location, navigation and installing need https (or the computer's own `localhost`).
- Offline, only the app shell and recently viewed map tiles work; planning a route needs the server (which itself falls back to its built-in main-road network if routing services are unreachable).

---

## 11. How to explain the project in 5 minutes

1. **Problem (30 s).** Roads in Bengaluru close without warning: flyover works, floods, accidents. Navigation apps rarely explain why they reroute, and planners need to know which roads the network depends on.
2. **Route planner (1 min).** Pick Sony World Junction → Kendriya Sadan. A construction report makes the app reroute, with before/after maps, the reason and the extra distance. Live traffic lists what was avoided. Start navigation by two-wheeler and show the next-turn card and arrival time.
3. **Safety and phone (30 s).** Open it on a phone: tab bar, pinch-zoom maps, installed on the home screen. SOS menu; guardians get a live location link by WhatsApp/SMS.
4. **City roads analyser (1.5 min).** Analyse Koramangala: 100 % of sampled trips survive the worst single closure, 10 single points of failure, critical roads with closure detours. Then satellite change from 2013 to 2026: the U-Net flags Inner Ring Road and Mahayogi Vemana Road as no longer visible, which are exactly the flyover-deck sites, found without being told.
5. **Evidence and honesty (1 min).** U-Net trained on a laptop CPU, tested on unseen neighbourhoods (relaxed F1 ≈ 0.74–0.75). Every model output is labelled as an observation, not proof of a closure. The app keeps working offline.
6. **Architecture (30 s).** Python server, vanilla-JS front end with its own map engine (installable as a phone app), NetworkX, PyTorch U-Net, OSRM/TomTom/Esri/OSM data. Diagram in section 2.
