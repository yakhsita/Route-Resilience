# Route Resilience: technical documentation

How the project is built: stack, architecture, main flows, every file, the API, the algorithms, and how to present it, including the case studies. For setup and use, see [README.md](README.md). For the ML pipeline in depth, see [doc/ml_integration.md](doc/ml_integration.md).

1. [Tech stack](#1-tech-stack) · 2. [Architecture](#2-architecture) · 3. [Main flows](#3-main-flows) · 4. [Files](#4-files) · 5. [API](#5-api) · 6. [Storage](#6-storage) · 7. [Algorithms](#7-algorithms) · 8. [Tests](#8-tests) · 9. [Security and privacy](#9-security-and-privacy) · 10. [Limitations](#10-limitations) · 11. [Explaining the case studies](#11-explaining-the-case-studies) · 12. [5-minute presentation](#12-5-minute-presentation)

---

## 1. Tech stack

| Layer | Technology |
|---|---|
| Server | Python 3 standard library `http.server` (threaded), one file, no framework; optional https via `ssl` |
| Road and route logic | NetworkX (graphs, Dijkstra, bridges), Shapely (geometry), pyproj (projections), NumPy / SciPy |
| Map data | OSMnx (Koramangala graph), Overpass API (any area, several mirrors), Photon (address search) |
| Routing services | OSRM (foot / bike / car) → Valhalla fallback → built-in offline Dijkstra |
| Live traffic | TomTom Traffic Incidents API |
| Satellite imagery | Esri World Imagery **Wayback** (every release since 2014) + its capture-date metadata |
| Machine learning | PyTorch (CPU), U-Net written from scratch |
| Storage | SQLite (reports, accounts, sessions), JSON/PNG files (analysis results), browser localStorage (settings, recent places) |
| Front end | Vanilla JavaScript, a hand-written SVG map engine, CSS design tokens (light and dark), IBM Plex fonts; no build step |
| Phone app | Progressive Web App: manifest, service worker, home-screen icons, responsive layouts, pinch-zoom |
| Tests | pytest: 183 tests, offline, synthetic data |

---

## 2. Architecture

```mermaid
flowchart LR
  subgraph Browser["Browser / phone (ui/web)"]
    APP[app.js: planner, reports, profile]
    AN[analyser.js]
    CS[cases.js]
    SH[sharing.js, traffic.js]
    MAP[map.js: SVG map engine]
    DATA[data.js: API client]
    SW[sw.js: offline cache]
  end
  subgraph Server["web_app.py"]
    JS[journey_service: route planning]
    AA[area_analysis: background jobs]
    RA[route_analysis]
    LS[location_share]
    ACC[accounts]
    HZ[hazards]
    API[src/api: Koramangala graph]
  end
  subgraph ML["ml/ (optional PyTorch)"]
    IMG[imagery] --> PRED[predict + model] --> CHG[change_detection]
    TR[train, dataset, evaluate]
  end
  EXT[(OSRM / Valhalla · TomTom · Overpass / Photon · Esri)]
  DB[(SQLite)]
  FILES[(data/areas, data/ml, data/cache)]
  APP & AN & CS & SH --> DATA --> Server
  MAP --> SW --> EXT
  JS --> EXT
  AA --> EXT
  AA --> IMG
  HZ & ACC --> DB
  AA & RA --> FILES
```

**Design choices**

- **One process.** `python web_app.py` serves the API and the static front end.
- **Heavy work runs in background jobs.** The browser polls a job's progress, step by step.
- **Graceful degradation:**
  - no internet for routing: offline main-road router;
  - no TomTom key: community reports only;
  - no PyTorch or model: U-Net steps marked "skipped" with the reason;
  - search offline: built-in place list.
- **Slow or no internet in the analyser:**
  - Downloads are compressed (gzip) and retried across mirrors.
  - With no network at all (DNS failure, firewall refusal), the download stops after one round (`osm_area.no_network`).
  - Any cached download that covers the area is reused, however old.
  - Otherwise `osm_area.local_roads` builds the network from shipped data: the Koramangala graph, or the Bengaluru main-road network.
  - Imagery failures skip the imagery, U-Net and change steps without failing the job.
  - Capture-date lookups are cached, so areas analysed once can be re-run offline.
  - `tools/prefetch_areas.py` pre-downloads demo areas.
- **Three layouts from one front end:**
  - wider than 1100 px: panel left, maps right;
  - 1100 px or narrower: stacked. The planner shows search boxes, then maps, then details; other screens show the map first;
  - 640 px or narrower (phone): bottom tab bar, before/after maps stacked vertically, safe areas, 16 px inputs.
- **Installable.** The service worker fetches the app shell network-first (cached fallback), caches map tiles (up to 600), and never caches `/api/*`.
- **Honest outputs.** Imagery results carry a `caution`; metrics state they are measured against OSM; change flags are observations, not closures.

---

## 3. Main flows

**Planning a route**

1. `app.js` `findRoutes()` sends `POST /api/routes`, which `web_app.py` passes to `JourneyService.plan()`.
2. `osm_router.get_route_alternatives(mode)` asks OSRM, falling back to Valhalla, then to `offline_router`.
3. `route_scoring` scores each route against reports and the synthetic risk zones.
4. **Reports:** all open reports, confirmed or not, are avoided. If the preferred route passes one, the router is asked for routes that avoid polygons around it.
5. **TomTom:** `RouteTraffic` matches each route to TomTom incidents. Routes are ranked by closures first, then by distance plus a cost per incident: accident 500 m, flooding 700 m, a jam 120 m × its delay level. Severe incidents trigger a detour request.
6. **Response:** the shortest and the recommended route, with duration (never faster than city speed for the mode), steps, matched incidents and avoided report IDs.
7. **Rendering:** `renderPlan()` shows the summary, the Route analysis card (`routeCard`) and Live traffic (`renderLive`); `drawPlan()` draws the before/after maps.
8. **Analysis:** `loadRouteAnalysis()` sends `POST /api/route/analysis`, and starts an area analysis if the area has none yet.
9. **Every minute:** `refreshLive()` sends `POST /api/live/incidents`, and re-plans if anything near the route changed.

**Navigation**

1. `openModePicker()`, then `startJourney()`: the route is re-planned for the vehicle, and `watchPosition` re-plans from the current spot every 50 m.
2. `nextStep()` projects the position onto the route; `renderNav()` (map card) and `renderJourney()` (ETA and directions) show the result.

**Area analysis** (`area_analysis.Job`, in a thread)

1. **roads:** Overpass, with a 500 m buffer around the area.
2. **network:** `network_resilience.analyse(core=bbox)`.
3. **imagery:** `ml.imagery.pick_before_after` (real dates, cloud screening), then `export`.
4. **segmentation:** `ml.predict` on both dates, plus agreement with OSM labels.
5. **change:** `ml.change_detection.compare`.

Results go to `data/areas/<id>/`. The front end draws them as rasters and styled lines.

**Report:** `POST /api/hazards`, then `hazard_service` validation, then SQLite. Any open route is re-planned.

**Location sharing**

1. `POST /api/share/start` (signed-in only) returns `/share/<token>`.
2. The app sends `POST /api/share/update` every 15 s.
3. The guardian opens `share.html`, which polls `GET /api/share/<token>`.
4. WhatsApp (`wa.me`) and SMS (`sms:`) links carry the live link and a Google Maps pin.

**On a phone:** `app.js` registers `sw.js` on secure origins (https or localhost) and shows **Install app** when the browser fires `beforeinstallprompt` (on iPhone, it shows instructions instead). Over TLS the session cookie gets `Secure`, and the origin check accepts both `http://` and `https://`.

---

## 4. Files

### Server and logic

| File | Lines | Contents |
|---|---|---|
| `web_app.py` | 265 | HTTP server: static files, all `/api/*` endpoints, error → status mapping, cross-origin check, manifest MIME type. Options `--port`, `--host`, `--database`, `--cert`, `--key`. |
| `core/journey_service.py` | 320 | `JourneyService.plan`: route alternatives, report avoidance, TomTom ranking and detours, response packaging. |
| `core/osm_router.py` | 140 | OSRM / Valhalla client, retries, `MODES` (profile, costing, city speed), offline fallback. |
| `core/offline_router.py` | 155 | Dijkstra on the packed Bengaluru main-road network. |
| `core/hazard_detour.py` | 235 | Mid-journey detours around hazards without dead-end excursions. |
| `core/route_scoring.py` | 130 | Scores routes on reports and the synthetic risk zones; picks shortest and preferred. |
| `core/risk_alternatives.py`, `synthetic_routing.py`, `risk_engine.py`, `incident_model.py` | 40–140 | Risk-zone model on *synthetic* area-month records (labelled as such): hotspot bypasses, kernel field, count model. |
| `core/tomtom_traffic.py` | 200 | TomTom client (60 s cache), incident parsing, `RouteTraffic` (matches, closures, cost, avoidance polygons), key management. |
| `core/road_evidence.py` | 40 | Matches incident geometry against a route (`RoadCorridor`). |
| `core/geocoding.py` | 230 | Photon search (30 km radius), offline `LocalPlaces` (100 places), reverse geocoding, `WinError 10013` message. |
| `core/accounts.py` | 180 | SQLite accounts, PBKDF2 hashes, revocable sessions, profile validation (contacts with `share`). |
| `core/location_share.py` | 85 | In-memory live-location shares: random tokens, owner-only updates, 3 h expiry. |
| `core/osm_area.py` | 270 | Overpass client (gzip, mirrors, retries, fail fast offline, cache reuse), `local_roads` (offline fallback), `clip_ways`, `build_graph`. |
| `core/network_resilience.py` | 190 | Trip sampling, link usage, closure tests, single points of failure, statistics. |
| `core/area_analysis.py` | 300 | Analyser `Job` (5 steps) and `Jobs`, results, `covering()`, cache invalidation when the model changes. |
| `core/route_analysis.py` | 120 | For a route: critical roads, single points of failure, U-Net visibility per date. |
| `hazards/database.py`, `hazard_service.py` | 145, 70 | Report storage and validation (new → confirmed → resolved). |
| `src/api/main.py` | 420 | Koramangala OSMnx graph, plus the Nakkhu (Lalitpur, Nepal) graph via `region`: route with closed edges, nearest road, road edges by name (Inspect road, case studies). |
| `src/graph/*.py` | | The day-by-day graph analysis: Dijkstra, bridges, betweenness, single and multiple closures, vulnerability, criticality and impact heatmaps. They wrote `data/processed/koramangala_criticality.json` and the heatmaps. |
| `tools/build_offline_graph.py` | 65 | Rebuilds the offline road file. |
| `tools/prefetch_areas.py` | 60 | Pre-downloads and analyses demo areas, so they work without internet. |

### ML (`ml/`)

| File | Lines | Contents |
|---|---|---|
| `imagery.py` | 290 | Wayback releases, capture dates, cloud screening, before/after choice, georeferenced mosaics, tile cache. |
| `dataset.py` | 180 | OSM roads drawn at class widths as labels, ignore band, area preparation (newest + older imagery), `RoadTiles` dataset. |
| `model.py` | 110 | `UNet` and `load_model` (state_dict, `.pt2`, TorchScript). |
| `train.py` | 160 | Training: BCE + Dice, AdamW one-cycle, best epoch, threshold on validation, test by imagery date. |
| `predict.py` | 130 | Tiled prediction (256 px tiles, 32 px overlap, blending); command-line tool. |
| `evaluate.py` | 120 | Pixel and relaxed (±3 px) precision, recall, F1, IoU; `best_threshold`. |
| `change_detection.py` | 190 | Phase-correlation alignment, pixel change, per-road visibility classes, overlay. |
| `georef.py` | 135 | Raster metadata (`route-resilience.raster.v1`), CRS and pixel conversion. |
| `artifacts.py` | 60 | ML paths from `config/ml.json` or defaults; file hashes. |

### Front end (`ui/web/`)

| File | Lines | Contents |
|---|---|---|
| `index.html` | 445 | Shell: sidebar, top bar, SOS menu, phone tab bar, all views, install meta tags, SVG icons. |
| `css/styles.css` | 1025 | Tokens, light and dark themes, components, responsive rules (1100 px, 640 px). |
| `js/map.js` | 630 | `SN.Map`: tiles, pan, zoom, pinch, fit, linked maps, SVG layers (roads, lines, routes, closures, incidents and reports with icons, rasters, pins, popups); `SN.kinds` symbols. |
| `js/data.js` | 180 | API client. |
| `js/app.js` | 1275 | Navigation, SOS, `Endpoint` (search, recent places and routes), planner (route card, live traffic, route analysis, vehicle picker, turn-by-turn), reports, settings, profile, install. |
| `js/analyser.js` | 395 | City roads analyser: area picker, job progress, tabs, map layers, CSV. |
| `js/cases.js` | 245 | Case studies: dated imagery (one pair per case), closures or floods and the reroute, U-Net extraction. |
| `js/sharing.js`, `js/traffic.js` | 115, 35 | Location sharing; TomTom key form. |
| `share.html` | 75 | The guardian's live view (follows the phone's dark mode). |
| `manifest.webmanifest`, `sw.js` | 25, 55 | Install manifest (icons, shortcuts); service worker. |
| `img/` | | `logo.svg` (a road leading to a destination pin) and home-screen PNG icons. |

### Data and configuration

| Path | Contents | In Git |
|---|---|---|
| `data/raw/koramangala_roads.graphml` | Koramangala street graph | yes |
| `data/processed/koramangala_criticality.json`, heatmap PNGs | 100-trip criticality analysis | yes |
| `data/processed/bengaluru_main_roads.json.gz`, `bengaluru_places.json` | Offline router network, offline place list | yes |
| `data/safenisha.sqlite3` | Reports, accounts, sessions | no |
| `data/areas/`, `data/ml/`, `data/cache/` | Analyser results, model and training data, OSM cache | no |
| `config/ml.example.json`; `config/secrets.json` | ML paths template; saved TomTom key | yes; **no** |
| `requirements.txt`, `requirements-ml.txt` | Dependencies | yes |
| `case_study.md`, `doc/` | Case studies, ML guide, graph logic, original plan, screenshots | yes |

**Tests (`tests/`):**

| Test files | Cover |
|---|---|
| `test_live_road_evidence.py` | TomTom matching, avoidance, severity ranking, travel modes, key handling |
| `test_offline_services.py`, `test_offline_analysis.py` | Offline search and routing; analyser without internet (fail fast, cache reuse, stored roads, imagery skipped) |
| `test_city_roads.py` | Graphs, resilience, metrics, labels, change, route analysis |
| `test_location_share.py` | Live location sharing |
| `test_hazards.py` | Reports |
| `test_ml_inference.py`, `test_ml_config_georef.py` | U-Net, ML configuration, georeferencing |
| `test_*` (the rest) | The `src/graph` analysis |

---

## 5. API

| Endpoint | Purpose |
|---|---|
| `POST /api/routes` | Plan `{start, destination, mode?, avoid_report_ids?, force_reroute?, journey_active?, current_location?}` |
| `POST /api/geocode`, `/api/reverse` | Address search, reverse geocoding |
| `GET/POST /api/hazards`, `POST /api/hazards/status` | List/add reports; confirm/resolve |
| `POST /api/live/incidents` | TomTom incidents and open reports in a bbox |
| `POST /api/route/analysis` | Route analysis from a saved area |
| `POST /api/areas/analyse`, `GET /api/areas/jobs/<job>`, `GET /api/areas[/<id>[/<layer>]]` | Area analysis and its results |
| `GET /api/ml/model` | Checkpoint, training record, metrics |
| `GET/POST /api/settings/tomtom` | TomTom key status, save (checked), remove |
| `POST /api/share/start` `/update` `/stop`, `GET /api/share/<token>`, `GET /share/<token>` | Location sharing |
| `POST /api/auth/register` `/login` `/logout`, `GET /api/auth/me`, `POST /api/profile` | Accounts |
| `POST /api/simulation/nearest-road` `/road-edges` `/route` | Koramangala graph |

---

## 6. Storage

- **SQLite:** `hazards`, `users` (profile JSON, password hash), `account_sessions` (hashed tokens with expiry).
- **Files** under `data/`: results with `route-resilience.raster.v1` sidecar JSON (CRS, bounds, size).
- **Memory:** TomTom cache (60 s), location shares (≤ 3 h), loaded U-Net, area jobs.
- **Browser:** localStorage `rr.*` (theme, basemap, mode, sharing, recent places and routes); service-worker caches `rr-shell-v1` and `rr-tiles-v1`.

---

## 7. Algorithms

| Problem | Method | Where |
|---|---|---|
| Shortest path | Dijkstra on length | NetworkX, `offline_router`, OSRM |
| Avoiding reports | Router avoids polygons around hazards; checked again afterwards | `journey_service`, `hazard_detour` |
| Weighing live traffic | Closures first, then distance + cost in metres per incident | `RouteTraffic`, `traffic_rank` |
| Critical roads | 160 sampled trips, link usage, close each top link and re-route | `network_resilience` |
| Single points of failure | Bridges cutting off ≥ 250 m of road | `network_resilience` |
| Edge effects | Analyse with a 500 m buffer, report inside the area only | `area_analysis` |
| Road segmentation | U-Net (4 levels, 1.8 M parameters), BCE + Dice, OSM labels with ignore band | `ml/model`, `ml/train` |
| Sensor differences | Train on newest + oldest clear capture | `ml/dataset` |
| Clouds | Share of large bright, colourless blobs | `ml/imagery.cloud_fraction` |
| Aligning dates | Phase correlation (FFT) of edge images | `ml/change_detection` |
| Road change | Per-segment visibility before/after (≥ 50 % / < 25 %) | `ml/change_detection` |
| Next turn | Project position onto the route; next manoeuvre ahead | `app.js nextStep()` |

**U-Net results** on unseen BTM Layout and Basavanagudi, measured against OSM labels: relaxed F1 **0.735** (2026 imagery) and **0.753** (2013 imagery).

---

## 8. Tests

```bash
python -m pytest                      # 183 tests, offline
```

Tests use synthetic graphs, fake TomTom responses and temporary databases. The PyTorch tests are skipped without PyTorch.

---

## 9. Security and privacy

- **Passwords:** PBKDF2-SHA256 (600k iterations, salted).
- **Sessions:** random tokens stored as SHA-256 hashes, in `HttpOnly; SameSite=Strict` cookies (plus `Secure` over https).
- **Requests:** cross-origin POSTs are refused; bodies are capped at 1 MB.
- **TomTom key:** kept on the server only (environment variable or Git-ignored `config/secrets.json`); the browser sees its last 4 characters.
- **Location shares:** 128-bit tokens, in memory, owner-only updates, 3 h expiry; the guardian sees a display name only.
- **Exposure:**
  - The server binds to `127.0.0.1` by default.
  - `--host 0.0.0.0` exposes it to the local network, and a tunnel to anyone with the link.
  - Certificates (`*.pem`) are Git-ignored.

---

## 10. Limitations

- **Live data:** only as complete as TomTom and community reports.
- **Offline analyser:** outside Koramangala (and areas downloaded earlier), it uses main roads only, and satellite imagery needs a connection or a pre-download.
- **Travel times:** typical city speeds, not live speeds.
- **U-Net:**
  - It learns from OpenStreetMap labels, so its scores measure agreement with OSM.
  - Roads under trees are often missed.
  - Its masks are not used for routing.
- **Location sharing:**
  - The app prepares WhatsApp/SMS messages; it can't send them itself.
  - The live link needs a reachable server.
- **Phones:**
  - Location and installing need https.
  - Offline, only the app shell and viewed tiles work. Planning needs the server, which falls back to its offline router if routing services are unreachable.

---

## 11. Explaining the case studies

**What they are.** Three real places in Koramangala, chosen because something physical happened to the road between two dated satellite images. They show the whole project on one road:

1. dated imagery;
2. a modelled closure;
3. the reroute and its cost;
4. the U-Net measuring the change without being told where it is.

**How to present each one, in four steps (about 30 s per case):**

1. **The road and what happened.** State the source: news articles, cited in the app and in [case_study.md](case_study.md).
2. **The two dates.** Swipe between the before and after images (real capture dates from Esri metadata).
3. **The impact.** The road is modelled as unusable; the app re-routes the trip on the OSM graph and shows the extra distance.
4. **The evidence.** Press **Extract roads here**; the U-Net reports how much of the road it can see on each date.

| Case | Story | Trip impact | U-Net: road visible before → after |
|---|---|---|---|
| 1. Mahayogi Vemana Road | Ejipura flyover deck built above it since 2017; repeatedly delayed | Sony World Junction → Kendriya Sadan: 1.72 → 2.66 km (**+55 %**) | 66 % → 51 % |
| 2. Inner Ring Road at Sony World Junction | Same corridor lifts over the junction | Koramangala 4th Block → Ejipura: 1.10 → 1.44 km (**+32 %**) | 55 % → 37 % |
| 3. Nakkhu Khola Corridor Marg, Lalitpur, Nepal | **Recorded flood**, 27–28 Sep 2024: the Nakkhu river overtopped its banks; the corridor road went under water and mud. Imagery 13 Jan 2024 vs 5 Feb 2025 | Naya Nagar → Kantipur Colony: 2.35 → 2.84 km (**+21 %**) | 31 % → 25 % (weak: model trained on Bengaluru, F1 0.39 here) |

**The key message.**

- **Change where something was built:** the two roads under the new deck lose visibility between 2016 and 2026.
- **Independent confirmation:** the separate 1 km Koramangala analysis (2013 vs 2026) flagged the same stretches as "no longer visible" without being pointed at them: Inner Ring Road went from 100 % to 0 % visible, and Mahayogi Vemana Road from 91 % to 16 %.

**Say clearly** (examiners will ask):

- Closures are modelled as full, worst-case closures of the mapped road; in reality some lanes stay open.
- Routes are shortest paths, not recorded traffic diversions.
- "No longer visible" means the deck hides the road from above, **not** that the road is closed. Satellite output is evidence of physical change, never a closure record.
- Case 3 (Nakkhu) is a recorded flood, but the after image is from February 2025, four months later: it shows the aftermath, not water on the road.
- The U-Net scores are agreement with OpenStreetMap, measured on unseen neighbourhoods.

**Likely questions:**

| Question | Answer |
|---|---|
| Why these places? | Documented events with clear before/after imagery, inside an area a stored road graph covers: long-running works in Koramangala, and a recorded flood in Lalitpur, Nepal. |
| How do you know the dates? | Esri's metadata service gives the capture date of each image at each point. A Wayback release date is only when Esri published it. |
| Could the change be noise? | The two dates are co-registered, and the separate 1 km analysis found the same stretches "no longer visible" without being pointed at them. |
| How would a planner use this? | To find roads whose closure costs the most, check them on recent imagery, and plan diversions or second access roads before works start. |

---

## 12. 5-minute presentation

1. **Problem (30 s).** Bengaluru roads close without warning (works, floods, accidents); apps rarely explain reroutes, and planners need to know which roads the network depends on.
2. **Route planner (1 min).** Sony World Junction → Kendriya Sadan reroutes around a construction report: before/after maps, the reason, the extra distance, and Live traffic listing what was avoided. Start navigation by two-wheeler: next-turn card and arrival time.
3. **Safety and phone (30 s).** Open it on a phone (tab bar, installed on the home screen). SOS menu; guardians get a live-location link by WhatsApp/SMS.
4. **City roads analyser (1 min).** Koramangala: 100 % of trips survive the worst single closure, 10 single points of failure, critical roads with closure detours; satellite change 2013 → 2026.
5. **Case studies (1 min).** Section 11: two deck sites lose visibility. Then the Nakkhu flood in Nepal: a recorded disaster, the same method on another city's road graph, and a 21 % detour.
6. **Evidence and architecture (1 min).** U-Net trained on a laptop CPU, relaxed F1 ≈ 0.74–0.75 on unseen areas. Every model output is labelled as an observation, and the app works offline. Python server, vanilla-JS front end with its own map engine, PyTorch, OSRM / TomTom / Esri / OSM (section 2).

**If asked "what about areas with slow internet?"**

- Routing, place search and saved analyses work offline.
- A new area analysis stops within seconds when there's no connection, then still runs on cached or stored road data, with the imagery skipped and explained.
- Areas can be pre-downloaded with one command (`python -m tools.prefetch_areas`).
- Downloads are compressed.
