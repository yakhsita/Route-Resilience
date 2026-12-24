# Route Resilience

**Disruption-aware routes for Bengaluru, and a road-network analyser for planners. Works on computers and phones.**

- **Routes:** walking, cycling, two-wheeler and car routes that avoid road closures, accidents, floods and roadworks.
- **Live data:** community reports, plus TomTom live traffic when you connect a key.
- **For planners:** any neighbourhood's street network is analysed for the links trips depend on, and a U-Net trained on dated satellite imagery shows how the roads changed.

<img src="doc/screenshots/01-planner-reroute.png" width="100%" alt="Route planner with a reroute">

> **Scope.** Live data is only as complete as its providers; an empty feed does not mean every road is open. Satellite road predictions are observations, never proof that a road is passable or closed. This is a student prototype, not an emergency-dispatch system.

How the code works: **[docs.md](docs.md)** · ML pipeline: [doc/ml_integration.md](doc/ml_integration.md) · Case studies: [case_study.md](case_study.md) · Original plan: [doc/project_plan.md](doc/project_plan.md)

---

## 1. Features

| Screen | What it does |
|---|---|
| **Route planner** | Plans a route that avoids open reports and live incidents. Before/after maps when it reroutes. **Route analysis** (original vs alternative, critical roads, U-Net checks) and **Live traffic on this route** side by side. Recent places and routes. Turn-by-turn navigation for walk, bicycle, two-wheeler or car. |
| **Incident reports** | Report an accident, flooding, construction or other issue on the map; routes avoid it at once. |
| **City roads analyser** | Any area: OpenStreetMap roads, network resilience (critical roads, closure tests, single points of failure), and U-Net road extraction on the newest and oldest clear satellite images. |
| **Case studies** | Real road disruptions on dated satellite imagery, with reroutes and U-Net results: the Ejipura flyover works in Bengaluru, and the September 2024 Nakkhu river flood in Lalitpur (Kathmandu Valley, Nepal). |
| **Settings / Profile** | Map style, light/dark theme, install on phone, live location sharing, TomTom key; sign in and add guardians. |
| **SOS** | One tap to call 112, ambulance, police, fire, women's helpline, disaster lines or your own contacts. |
| **Phone** | The same web app, installable on the home screen, with a bottom tab bar and pinch-zoom maps (see 4). |

---

## 2. Set up (VS Code, any computer)

You need [Python](https://www.python.org/downloads/) 3.12+ (tick **Add to PATH** on Windows), [Git](https://git-scm.com/downloads), [VS Code](https://code.visualstudio.com/) with the **Python** extension, and Chrome, Edge or Firefox.

```bash
git clone https://github.com/yakhsita/Route-Resilience.git
cd Route-Resilience
python -m venv .venv
.\.venv\Scripts\Activate.ps1          # Windows (if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned)
source .venv/bin/activate             # macOS / Linux
pip install -r requirements.txt
```

In VS Code, select the interpreter: **Command Palette → Python: Select Interpreter → .venv**.

**Optional: U-Net (CPU, no GPU).** This is only needed for the satellite parts.

```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements-ml.txt
python -m ml.train                    # about 20 minutes; writes data/ml/checkpoints/unet.pt
```

The 7 MB model is not in Git, so train it on each computer or copy the file into that folder.

---

## 3. Run

```bash
python web_app.py                     # then open http://127.0.0.1:8502   (Ctrl + C to stop)
```

| Option | Use |
|---|---|
| `--port 8600` | Another port if 8502 is busy. |
| `--host 0.0.0.0` | Let other devices on your Wi-Fi open it. This exposes the app to that network, so use it only on networks you trust. |
| `--cert cert.pem --key key.pem` | Serve over **https**. Phones need it for location, navigation and installing. |
| `--database demo.sqlite3` | A separate database for reports and accounts. |

**Debugging with F5:** add a `.vscode/launch.json` configuration with `"type": "debugpy"` and `"program": "${workspaceFolder}/web_app.py"`.

**Slow or no internet.** The app keeps working:

| Part | With a slow or missing connection |
|---|---|
| Route planner | Falls back to a built-in Bengaluru main-road network and says so. |
| Place search | A built-in list of Bengaluru places, e.g. "AIT", "IISc", "MG Road". |
| City roads analyser | Downloads are compressed (gzip), retried across several servers, and cached. With no connection it stops within seconds instead of waiting. It then reuses any earlier download of the area, or the road data shipped with the project (the full Koramangala street graph, or Bengaluru main roads elsewhere). Imagery steps are skipped with a note; the network analysis still completes. |
| Saved analyses | Open instantly, with or without internet. |

**Before a demo, pre-download the areas** so everything works without a connection:

```bash
python -m tools.prefetch_areas                                    # Koramangala + the three case studies
python -m tools.prefetch_areas --area 12.9716 77.5946 1000 "MG Road"   # any extra area
```

Viewed map tiles are kept by the browser (and by the installed phone app).

---

## 4. On a phone

The app works in a phone browser and can be installed to the home screen. It opens full-screen, with a bottom tab bar (Route, Report, Roads, Cases, More), pinch-to-zoom maps, and before/after maps stacked vertically. The app shell and up to about 600 recently viewed map tiles are kept on the phone; routes, reports and live traffic always need a connection.

**Opening it.** The phone has to reach the computer running the server, and **location and installing need https**:

| Way | How |
|---|---|
| Quick look, same Wi-Fi (no location, no install) | Start with `python web_app.py --host 0.0.0.0` and open `http://<computer IP>:8502`. Find the IP with `ipconfig` on Windows. Allow Python on private networks if Windows asks. |
| https, same Wi-Fi | Install [mkcert](https://github.com/FiloSottile/mkcert), then run:<br>`mkcert -install`<br>`mkcert -cert-file cert.pem -key-file key.pem <IP> localhost`<br>`python web_app.py --host 0.0.0.0 --cert cert.pem --key key.pem`<br>Install mkcert's `rootCA.pem` (find it with `mkcert -CAROOT`) on the phone as a trusted CA certificate, then open `https://<IP>:8502`. |
| https, public link | Run `cloudflared tunnel --url http://localhost:8502` and open the printed `https://…trycloudflare.com` address. Anyone with the link can open the app, so stop the tunnel when you're done. |

**Installing.**

- **Android:** Settings → **Install app**, or Chrome menu → **Install app**.
- **iPhone:** Safari → **Share** → **Add to Home Screen**.

Long-press the icon for shortcuts to *Plan a route* and *Report an incident*. Certificates (`*.pem`) are Git-ignored; keep them private.

---

## 5. Using the app

### Route planner

<img src="doc/screenshots/01-planner-reroute.png" width="49%" alt="Route analysis and live traffic"> <img src="doc/screenshots/03-vehicle-picker.png" width="49%" alt="Choosing a vehicle">

1. **Choose a start and destination.** Type a place (e.g. "Attiguppe metro"), use **Use my location**, or click the map. An empty box lists **recent routes and places**.
2. **Reroutes.** The route is planned at once. If the direct route crosses a report or live incident, you see **Rerouted**, the reason, and the **Before / After** maps.
3. **Route analysis** (left): original vs alternative distance, time and the difference; the critical roads used; and how much of the route the U-Net sees on each imagery date. The area analysis starts automatically the first time.
4. **Live traffic on this route** (right): what the route **avoided** and what is **still on your route**, with a symbol per type (open **Symbols**). It refreshes every minute and re-plans when something changes.
5. **Navigation:** **Start journey**, choose **Walk / Bicycle / Two-wheeler / Car**, then **Start navigation**. You get one map, a next-turn card, arrive-by time, time left, distance and directions (current step highlighted), with Live traffic kept beside them. Times use typical city speeds (5 / 14 / 24 / 20 km/h), not live speeds.

<img src="doc/screenshots/04-navigation.png" width="64%" alt="Navigation"> <img src="doc/screenshots/09-sos.png" width="34%" alt="SOS menu">

### Incident reports

<img src="doc/screenshots/05-incident-report.png" width="100%" alt="Reporting an incident">

Click the map (or **Use my location**), choose **What is happening?**, add details, then **Submit report**. Reports show as *unverified* until confirmed or resolved in **Recent**, but routes avoid them straight away. Your planned start, destination and route appear on this map.

### City roads analyser

<img src="doc/screenshots/06-analyser-resilience.png" width="49%" alt="Network resilience"> <img src="doc/screenshots/07-analyser-imagery.png" width="49%" alt="Satellite change">

Pick an area and a radius (600 m, 1 km or 1.5 km), then press **Analyse this area**. The steps run in order: roads, network, imagery, U-Net, change. The tabs:

- **Resilience:** trips still possible after the worst closure, detour, single points of failure, road length, junction density.
- **Critical roads:** the worst-hit trip before and after each closure; **CSV** export.
- **Satellite change:** real capture dates, agreement with OSM, and links that became visible or stopped being visible.
- **Model:** measured test scores and the training curve.

Map layers: **Network**, **Imagery** (swipe or both maps, with the road mask) and **Change**.

### Case studies

<img src="doc/screenshots/08-case-studies.png" width="100%" alt="Case studies">

Choose a case to compare imagery from before and after (both maps or swipe; 2016 vs 2026 in Bengaluru, Jan 2024 vs Feb 2025 for the Nakkhu flood), the reroute, the timeline and the sources. **Extract roads here** measures how much of the affected road the U-Net still sees. Details: [case_study.md](case_study.md).

---

## 6. Optional services

**TomTom live traffic.**

<img src="doc/screenshots/10-settings.png" width="100%" alt="Settings">

- **Getting a key:** get a free key at [developer.tomtom.com](https://developer.tomtom.com/). The free tier is 2,500 requests a day; the app asks at most once a minute per area.
- **Adding it:** in **Settings → Live traffic**, paste it and press **Check and save**. It's tested first, then kept on the server (in `config/secrets.json`, which Git ignores), and never sent to the browser. You can also set the `TOMTOM_API_KEY` environment variable instead.
- **Without a key:** the planner shows community reports only.

**Live location sharing.**

<img src="doc/screenshots/11-profile-guardians.png" width="100%" alt="Guardians">

1. **Profile:** sign in and add guardians with phone numbers; tick **Share** for each.
2. **Settings:** turn on **Share my live location when I start navigation**. If you're not signed in, it sends you to Profile.
3. **During navigation:** each guardian gets a **WhatsApp** or **SMS** button. The message holds your destination, ETA, a private live link (updated every 15 s, ending when you stop or after 3 h) and a Google Maps pin.

The app can't send messages by itself. The live link needs a reachable server (Wi-Fi, tunnel or deployment); the Maps pin always works.

**U-Net training and evaluation:** see [doc/ml_integration.md](doc/ml_integration.md) (`python -m ml.train`, `python -m ml.evaluate`, `python -m ml.imagery`).

---

## 7. Tests

```bash
python -m pytest                      # offline, synthetic data; PyTorch tests skipped without PyTorch
```

On Windows, if pytest reports a temp-folder permission error, run `python -m pytest -p no:cacheprovider --basetemp=.pytest_tmp`.

---

## 8. Troubleshooting

| Problem | Fix |
|---|---|
| `WinError 10013`, `getaddrinfo failed`, or "Search unavailable" | The app server has **no internet**: a firewall, antivirus or VPN is blocking `python.exe`, the server runs inside a sandboxed tool, or the computer is offline. Allow Python through the firewall, or run from a normal terminal. Until then the offline fallbacks above keep it working. |
| Page looks old after an update | Restart `python web_app.py`, then press **Ctrl + F5**. |
| Port 8502 in use | `--port 8600`. |
| U-Net steps "skipped" | Install PyTorch and train the model (section 2). |
| Phone: no location, no navigation, no Install | The page is on plain `http://`; use https (section 4). |
| Phone can't open the app | Use `--host 0.0.0.0`, the same Wi-Fi, and allow Python through the firewall. |
| Analyser says the OpenStreetMap servers are busy | The connection is slow or the public servers are overloaded; retry, use a smaller radius, or pre-download the area. |

---

## 9. Data sources

| Data | Source | Terms |
|---|---|---|
| Roads, places, training labels | © OpenStreetMap contributors (Overpass, Photon) | ODbL |
| Routes | routing.openstreetmap.de (OSRM), valhalla1.openstreetmap.de | FOSSGIS usage policy |
| Map tiles, dated imagery | Esri World Street Map, World Imagery, Wayback | Esri terms |
| Live traffic | TomTom Traffic Incidents API (your key) | TomTom terms |
| Case-study facts | Citizen Matters, The News Minute, Deccan Herald, The Kathmandu Post, Ratopati, Onlinekhabar | cited in [case_study.md](case_study.md) |

Imagery, the trained model, caches, accounts and keys stay out of Git.
