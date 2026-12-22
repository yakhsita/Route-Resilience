# Route Resilience

**Safer, disruption-aware routes for Bengaluru, and a road-network analyser for planners.**

Route Resilience is a web app for computers and phones. You can install it on a phone's home screen. It plans walking, cycling, two-wheeler and car routes that steer around road closures, accidents, floods and roadworks. It uses community reports and, when connected, TomTom live traffic. For road planners it analyses any neighbourhood's street network and finds the links that trips depend on. A U-Net model trained on dated satellite imagery shows how the roads changed between two dates.

![Route planner with a reroute](doc/screenshots/01-planner-reroute.png)

> **Scope and honesty.** Live data comes from real providers (TomTom, community reports) and is only as complete as they are. An empty feed does not mean every road is open. Predicted road pixels from satellite imagery are observations, never proof that a road is passable or closed. This is a student prototype, not an emergency-dispatch system.

For how the code is organised, see **[docs.md](docs.md)**. The ML pipeline is described in [doc/ml_integration.md](doc/ml_integration.md), the Bengaluru case studies in [case_study.md](case_study.md), and the original six-week plan in [doc/project_plan.md](doc/project_plan.md).

---

## Contents

1. [What you can do](#1-what-you-can-do)
2. [Set up on a new computer (VS Code)](#2-set-up-on-a-new-computer-vs-code)
3. [Run the app](#3-run-the-app)
4. [Use it on your phone](#4-use-it-on-your-phone)
5. [How to use each screen](#5-how-to-use-each-screen)
6. [Optional: live traffic, location sharing, U-Net training](#6-optional-live-traffic-location-sharing-u-net-training)
7. [Run the tests](#7-run-the-tests)
8. [Troubleshooting](#8-troubleshooting)
9. [Data sources and licences](#9-data-sources-and-licences)

---

## 1. What you can do

| Screen | What it does |
|---|---|
| **Route planner** | Search a start and destination. Get a route that avoids open incident reports and live TomTom incidents, compared with the original route on side-by-side before/after maps. Includes Route analysis (critical roads, U-Net imagery checks), Live traffic on the route, recent places and routes, and turn-by-turn navigation for walk, bicycle, two-wheeler or car. |
| **Incident reports** | Report an accident, flooding, construction or another issue at a point on the map. Every planned route avoids open reports straight away. |
| **City roads analyser** | Pick any area. The app downloads its OpenStreetMap roads, measures network resilience (critical roads, closure tests, single points of failure), and compares the newest and oldest clear satellite images with the trained U-Net. |
| **Case studies** | Three real Bengaluru disruptions (the Ejipura flyover works), each with before/after imagery, the rerouted trip and U-Net road extraction. |
| **Settings** | Map style, theme, live location sharing, and the TomTom live-traffic key. |
| **Profile** | Sign in, add guardians and loved ones (for SOS calls and location sharing). |
| **SOS** (top right) | One tap to call 112, ambulance, police, fire, women's helpline, disaster lines or your own contacts. |
| **On a phone** | The same app with a bottom tab bar (Route, Report, Roads, Cases, More), pinch-to-zoom maps, and install to the home screen. Recently viewed maps keep working with a weak connection. |

---

## 2. Set up on a new computer (VS Code)

### 2.1 Install the tools

| Tool | Version | Notes |
|---|---|---|
| [Python](https://www.python.org/downloads/) | 3.12 or newer (developed on 3.15) | On Windows, tick **"Add python.exe to PATH"** in the installer. |
| [Git](https://git-scm.com/downloads) | any recent | |
| [VS Code](https://code.visualstudio.com/) | any recent | Install the **Python** extension (ms-python.python). |
| A modern browser | Chrome, Edge or Firefox | |

### 2.2 Get the code

In VS Code: **View → Command Palette → "Git: Clone"**, paste the repository URL, and open the folder. Or use a terminal:

```bash
git clone https://github.com/yakhsita/Route-Resilience.git
cd Route-Resilience
code .
```

### 2.3 Create the virtual environment

Open the VS Code terminal (**Terminal → New Terminal**) in the project folder.

**Windows (PowerShell)**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1          # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
python -m pip install --upgrade pip
pip install -r requirements.txt
```

**macOS / Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Then pick the interpreter in VS Code: **Command Palette → "Python: Select Interpreter" → `.venv`**. New terminals will then activate it automatically.

### 2.4 Optional: the U-Net model (CPU only, no GPU needed)

Only needed for the satellite parts (road masks, change detection). Everything else works without it.

```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements-ml.txt
python -m ml.train        # about 20 minutes on a laptop CPU; downloads imagery and OSM data first
```

The trained model is saved to `data/ml/checkpoints/unet.pt`. It is **not** in Git (7 MB), so each computer either trains it or copies the file from a teammate into that folder.

---

## 3. Run the app

```bash
python web_app.py
```

Open **http://127.0.0.1:8502** in your browser. Stop the server with **Ctrl + C**.

| Option | Example | Use |
|---|---|---|
| `--port` | `python web_app.py --port 8600` | Use another port if 8502 is busy. |
| `--host` | `python web_app.py --host 0.0.0.0` | Let phones on the same Wi-Fi open the app and shared live-location links (use your computer's IP address, for example `http://192.168.1.20:8502`). This exposes the app to your local network, so only do it on networks you trust. |
| `--database` | `python web_app.py --database demo.sqlite3` | Use a separate database for reports and accounts. |
| `--cert`, `--key` | `python web_app.py --host 0.0.0.0 --cert cert.pem --key key.pem` | Serve over **https**. Phones only allow location, navigation and installing the app on https pages (see 4.2). |

**Run from VS Code with F5.** Create `.vscode/launch.json`:

```json
{
  "version": "0.2.0",
  "configurations": [
    { "name": "Route Resilience web app", "type": "debugpy", "request": "launch",
      "program": "${workspaceFolder}/web_app.py", "args": ["--port", "8502"], "console": "integratedTerminal" }
  ]
}
```

The first run needs internet for map tiles, routing, address search, OpenStreetMap downloads and imagery. Searches and areas you've used before are cached. If the routing service can't be reached, the planner falls back to a built-in Bengaluru main-road network and says so.

---

## 4. Use it on your phone

![Phone: route with live traffic](doc/screenshots/13-phone-route.png) ![Phone: navigation](doc/screenshots/14-phone-navigation.png) ![Phone: reporting an incident](doc/screenshots/15-phone-report.png)

On a phone the layout changes:

- **Tab bar:** a bottom tab bar (Route · Report · Roads · Cases · More). **More** opens Settings and Profile.
- **Layout:** in the planner the maps sit between the search boxes and the route details; on the other screens the map comes first.
- **Maps:** they support **pinch to zoom** and drag; double-tap also zooms.
- **Installing:** add the app to the home screen to open it full-screen like an app. The app shell and recently viewed map tiles are kept on the phone (up to about 600 tiles). Routes, reports and live traffic always need a connection.

### 4.1 Open it on the phone

The phone has to reach the computer running `web_app.py`.

| Way | How | Location and install |
|---|---|---|
| **Same Wi-Fi, quick look** | `python web_app.py --host 0.0.0.0`, then open `http://<computer's IP>:8502` on the phone. Find the IP with `ipconfig` on Windows (IPv4 Address) or `ipconfig getifaddr en0` on macOS. | No: phones block location and installing on plain http. |
| **Same Wi-Fi with https** (recommended for demos) | See 4.2. | Yes |
| **Public https link** | Run a tunnel, for example [cloudflared](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/): `cloudflared tunnel --url http://localhost:8502`. Open the `https://….trycloudflare.com` address it prints. | Yes. Anyone with the link can open the app, so stop the tunnel (Ctrl + C) when you're done. |

If Windows asks whether to allow Python on the network, allow it for **private networks**.

### 4.2 https on your Wi-Fi with mkcert

1. Install [mkcert](https://github.com/FiloSottile/mkcert) (`winget install FiloSottile.mkcert`, `choco install mkcert`, or `brew install mkcert`), then create a certificate for your computer's IP:
   ```bash
   mkcert -install
   mkcert -cert-file cert.pem -key-file key.pem 192.168.1.20 localhost 127.0.0.1
   ```
2. Start the server with it:
   ```bash
   python web_app.py --host 0.0.0.0 --cert cert.pem --key key.pem
   ```
3. Make the phone trust the certificate once. Run `mkcert -CAROOT` to find `rootCA.pem`, copy it to the phone, then:
   - **Android:** Settings → Security → Encryption & credentials → Install a certificate → CA certificate.
   - **iPhone:** open the file to install the profile, then Settings → General → About → Certificate Trust Settings → turn it on.
4. Open `https://192.168.1.20:8502` on the phone.

Keep `cert.pem`, `key.pem` and `rootCA.pem` private and out of Git (`*.pem` is ignored).

### 4.3 Install it on the home screen

- **Android (Chrome):** Settings → **Install on your phone** → **Install app**, or Chrome menu ⋮ → **Install app** / **Add to Home screen**.
- **iPhone (Safari):** Share button → **Add to Home Screen**.

The installed app opens straight into the route planner. Long-press the icon for the shortcuts **Plan a route** and **Report an incident**.

---

## 5. How to use each screen

### 5.1 Route planner

![Route planner: route analysis and live traffic](doc/screenshots/02-planner-analysis.png)

1. Click **Starting point** and type a place (for example "Attiguppe metro"), use **Use my location**, or click the map. When the box is empty, it lists your **recent routes and places**; one click fills both boxes.
2. Choose the **Destination** the same way. The route is planned straight away.
3. If the direct route crosses an open report or a live incident, you'll see **Rerouted**, the **Before** (original) and **After** (new) maps side by side, and the reason.
4. **Route analysis** (left) compares the original and alternative routes: distance, time and the difference. Below that are the critical roads the route uses and how much of it the U-Net sees on each imagery date. The first time, the area analysis runs in the background.
5. **Live traffic on this route** (right) lists what the route **avoided** and what is **still on your route**, with a symbol for each type. Open **Symbols** for the key. It refreshes every minute and re-plans the route if something new appears.
6. Use **View route →** to zoom to the route, and the map tools for your location, inspecting a road, reporting an issue, or avoiding every reported issue.

#### Navigation

![Choosing a vehicle](doc/screenshots/03-vehicle-picker.png)
![Turn-by-turn navigation](doc/screenshots/04-navigation.png)

1. Press **Start journey** and choose **Walk, Bicycle, Two-wheeler or Car**, then **Start navigation**.
2. The route is planned for that vehicle and the recommended route is shown on one map. A card shows the **next turn**. The panel shows **arrive-by time, time left, distance** and the full **directions**, with the current step highlighted. **Live traffic on this route** stays beside them.
3. If location sharing is on, the panel shows your guardians with **WhatsApp** and **SMS** buttons (see 6.2).
4. Press **Stop navigation** to finish.

Times use typical Bengaluru city speeds (walk 5, bicycle 14, car 20, two-wheeler 24 km/h), not live traffic speeds.

### 5.2 Incident reports

![Reporting an incident](doc/screenshots/05-incident-report.png)

1. Click the map where the problem is (or **Use my location**). The address appears under **Location**.
2. Choose **What is happening?** (Accident, Flooding, Construction, Something else) and add optional details.
3. **Submit report**. It shows as *unverified* until someone marks it confirmed or resolved in the **Recent** tab, but routes avoid it straight away.

Your planned start, destination and route are shown on this map too.

### 5.3 City roads analyser

![City roads analyser: resilience](doc/screenshots/06-analyser-resilience.png)
![City roads analyser: satellite change](doc/screenshots/07-analyser-imagery.png)

1. Search an area, use **My location**, or click the map. Pick a radius (600 m, 1 km or 1.5 km).
2. Press **Analyse this area** and watch the steps: roads, then network, then imagery, then U-Net, then change.
3. Use the tabs:
   - **Resilience:** share of trips still possible when the worst road closes, the detour, single points of failure, road length and junction density.
   - **Critical roads:** select one to see the worst-hit trip before and after it closes. Export as **CSV**.
   - **Satellite change:** the real capture dates, how well the model agrees with OpenStreetMap here, and which links became visible or stopped being visible.
   - **Model:** the measured test scores and the training curve.
4. Switch the map between **Network**, **Imagery** (swipe or side by side, with the road mask) and **Change**.

### 5.4 Case studies

![Case studies](doc/screenshots/08-case-studies.png)

Choose a case to see the 2016 and 2026 imagery side by side (or swipe), the reroute when the road is unusable, the timeline and sources. **Extract roads here** runs the U-Net on both dates and reports how much of the affected road is still visible. Details are in [case_study.md](case_study.md).

### 5.5 SOS menu

![SOS menu](doc/screenshots/09-sos.png)

Press **SOS** (top right) to call 112 or a specific service in one tap. Contacts you add in Profile appear at the bottom.

---

## 6. Optional: live traffic, location sharing, U-Net training

### 6.1 TomTom live traffic

![Settings](doc/screenshots/10-settings.png)

1. Create a free account at [developer.tomtom.com](https://developer.tomtom.com/), create an app and copy its **API key**. The free tier allows 2,500 requests a day; the app asks at most once a minute per area.
2. In the app: **Settings → Live traffic (TomTom)**. Paste the key and press **Check and save**. The key is tested first. With **Remember** ticked it is saved in `config/secrets.json`, which Git ignores. The key never reaches the browser.
3. The planner's **Live traffic** section then lists closures, accidents, flooding, roadworks and congestion, and routes avoid them according to severity.

Without a key, the section is titled **Reported issues** and shows community reports only. You can also set the key as an environment variable before starting the app:

```powershell
$env:TOMTOM_API_KEY = "your-key"; python web_app.py
```

### 6.2 Live location sharing with guardians

![Guardians in profile](doc/screenshots/11-profile-guardians.png)
![What a guardian sees](doc/screenshots/12-guardian-view.png)

1. **Profile**: sign in (or create an account) and add **guardians and loved ones** with a phone number. Tick **Share** for those who should get your location.
2. **Settings → Live location sharing**: turn on **Share my live location when I start navigation**. If you're not signed in, the card sends you to Profile first.
3. When you start navigation, the app creates a private live link and shows each guardian with **WhatsApp** and **SMS** buttons. The message contains your destination, expected arrival time, the live link and a Google Maps pin.
4. The guardian's page shows your position, updated every 15 seconds while you move. Sharing stops when you stop navigating (or after 3 hours without updates).

The app cannot send messages by itself, so you tap **WhatsApp** or **SMS** for each person. The live link only opens on devices that can reach your server: on the same Wi-Fi (`--host 0.0.0.0`), through a tunnel, or on a deployed server (see section 4). The Google Maps pin in the message always works.

### 6.3 Training and evaluating the U-Net

See [doc/ml_integration.md](doc/ml_integration.md) for the data, the split, the measured results and all commands, for example `python -m ml.train`, `python -m ml.evaluate --checkpoint data/ml/checkpoints/unet.pt` and `python -m ml.imagery releases --lat 12.9352 --lon 77.6245`.

---

## 7. Run the tests

```bash
python -m pytest
```

All tests run offline with synthetic data; the PyTorch tests are skipped if PyTorch is not installed. On Windows, if pytest reports a permission error for its temp folder, run `python -m pytest -p no:cacheprovider --basetemp=.pytest_tmp`.

---

## 8. Troubleshooting

| Problem | Cause and fix |
|---|---|
| `WinError 10013 … forbidden by its access permissions` | Windows (a firewall, antivirus web shield or VPN) blocked `python.exe` from the internet. Allow it, or run the server from a normal terminal rather than a sandboxed tool. The planner still works on the built-in main-road network. |
| "Search unavailable" in the address box | Same cause as above. The built-in place list still works (for example "AIT", "IISc", "MG Road"). |
| Page looks old after an update | Restart `python web_app.py` (Python changes need a restart), then reload with **Ctrl + F5**. |
| Port 8502 already in use | `python web_app.py --port 8600`, or stop the other server. |
| U-Net steps say "skipped" | No PyTorch or no trained model: see 2.4. |
| On the phone, "Use my location" or **Start journey** does nothing, or there's no Install option | The page is on plain `http://` from another device. Use https (section 4.1–4.2). On the computer itself, `http://127.0.0.1` is fine. |
| Phone can't open `http://<IP>:8502` | Start with `--host 0.0.0.0`, check both devices are on the same Wi-Fi, and allow Python through the Windows firewall for private networks. |
| Analyser stuck on "Download OpenStreetMap roads" | Public Overpass servers are busy; the app tries several mirrors. Wait or retry. |
| `Activate.ps1 cannot be loaded` | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, then reopen the terminal. |

---

## 9. Data sources and licences

| Data | Source | Licence / terms |
|---|---|---|
| Roads, places, labels | © OpenStreetMap contributors (Overpass API, Photon) | ODbL |
| Walking/cycling/driving routes | routing.openstreetmap.de (OSRM), valhalla1.openstreetmap.de | FOSSGIS usage policy |
| Map tiles and dated imagery | Esri World Street Map, World Imagery, World Imagery Wayback | Esri terms of use |
| Live traffic incidents | TomTom Traffic Incidents API (your own key) | TomTom terms |
| Case-study facts | Citizen Matters, The News Minute, Deccan Herald (links in [case_study.md](case_study.md)) | cited |

Downloaded imagery, the trained model, caches and accounts stay out of Git (see `.gitignore`).
