"""Run the integrated standalone frontend: python web_app.py [--port 8502]."""
import argparse
import json
import re
from http.cookies import SimpleCookie
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from core.journey_service import JourneyService
from core.geocoding import AddressSearch, ReverseGeocoder, GeocodingServiceError
from core.accounts import Accounts, AccountError, SESSION_SECONDS
from core import area_analysis, route_analysis, tomtom_traffic
from core.location_share import LocationShares, ShareError
from core.osm_area import OsmError

ADDRESS_SEARCH = AddressSearch()
REVERSE_GEOCODER = ReverseGeocoder(ADDRESS_SEARCH)
from core.osm_router import RoutingServiceError
from hazards import database, hazard_service
from fastapi import HTTPException
from src.api.main import (
    RoadSelectionRequest,
    RoadEdgesRequest,
    road_edges,
    RouteRequest,
    calculate_route,
    nearest_road,
)

WEB_ROOT = Path(__file__).resolve().parent / "ui" / "web"
AREA_JOBS = area_analysis.Jobs()
SHARES = LocationShares()
SHARE_TOKEN = re.compile(r"[A-Za-z0-9_-]{16,40}")
FLOW_PATH = re.compile(r"/api/traffic/flow/(\d{1,2})/(\d{1,7})/(\d{1,7})\.png")
AREA_ID = re.compile(r"m?\d{1,3}\.\d{4}_m?\d{1,3}\.\d{4}_\d{3,4}(_r\d{1,6}-\d{1,6})?")
AREA_FILES = {"before.jpg": "image/jpeg", "after.jpg": "image/jpeg", "mask_before.png": "image/png",
              "mask_after.png": "image/png", "change.png": "image/png", "mask_before_raw.png": "image/png"}


def model_card():
    """Trained checkpoint, its training record and measured test metrics (written by ml.train)."""
    from ml import artifacts
    ckpt = Path(artifacts.load_config()["paths"]["checkpoint"])
    record_path = ckpt.with_suffix(".metrics.json")
    try:
        import torch  # noqa: F401
        torch_ok = True
    except ImportError:
        torch_ok = False
    record = json.loads(record_path.read_text(encoding="utf-8")) if record_path.exists() else None
    return {"checkpoint": artifacts._rel(ckpt), "checkpoint_exists": ckpt.exists(), "torch_installed": torch_ok,
            "record": record}


def live_incidents(service, body):
    bbox = body.get("bbox")
    if not (isinstance(bbox, list) and len(bbox) == 4 and all(isinstance(v, (int, float)) for v in bbox)):
        raise ValueError("bbox must be [south, west, north, east].")
    south, west, north, east = bbox
    if not (south < north and west < east) or (north - south) > 0.5 or (east - west) > 0.5:
        raise ValueError("The area is too large for live incidents.")
    traffic = service.traffic_provider.get([{"geometry": {"coordinates": [[west, south], [east, north]]}}])
    reports = [r for r in service.reports() if r.get("status") != "resolved"
               and south <= r["lat"] <= north and west <= r["lon"] <= east]
    return {"traffic": traffic, "reports": reports}


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".webmanifest": "application/manifest+json", ".js": "text/javascript"}

    def __init__(self, *args, service, accounts=None, **kwargs):
        self.service = service
        self.accounts = accounts if accounts is not None else Accounts(service.database_path)
        super().__init__(*args, directory=str(WEB_ROOT), **kwargs)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def respond(self, status, payload, cookie=None):
        raw = json.dumps(payload,allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length",str(len(raw)))
        if cookie is not None:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(raw)

    def traffic_tile(self, z, x, y):
        """Proxy one TomTom live-flow tile so the API key never reaches the browser."""
        try:
            png = tomtom_traffic.flow_tile(z, x, y)
        except ValueError as error:
            return self.respond(400, {"error": str(error)})
        except OSError:
            return self.respond(502, {"error": "Could not reach TomTom for live traffic."})
        if png is None:
            return self.respond(404, {"error": "Connect a TomTom key in Settings to see live traffic."})
        self.send_response(200)
        self.send_header("Content-Type", "image/png")
        self.send_header("Content-Length", str(len(png)))
        self.send_header("Cache-Control", "private, max-age=60")
        self.end_headers()
        self.wfile.write(png)

    def session_token(self):
        try:
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
            return cookie["sn_session"].value if "sn_session" in cookie else ""
        except Exception:
            return ""

    def session_cookie(self, token, clear=False):
        secure = "; Secure" if type(self.connection).__name__ == "SSLSocket" else ""
        return "sn_session={}; HttpOnly; SameSite=Strict; Path=/; Max-Age={}{}".format(token, 0 if clear else SESSION_SECONDS, secure)

    def do_GET(self):
        path=urlsplit(self.path).path
        if path == "/api/health":
            return self.respond(200,{"ok":True,"frontend":"integrated-web"})
        if path == "/api/auth/me":
            return self.respond(200, {"ok": True, "profile": self.accounts.current(self.session_token())})
        if path == "/api/hazards":
            return self.respond(200,{"hazards":self.service.reports()})
        if path == "/api/settings/tomtom":
            return self.respond(200, tomtom_traffic.key_status())
        flow = FLOW_PATH.fullmatch(path)
        if flow:
            return self.traffic_tile(*map(int, flow.groups()))
        if path.startswith("/api/share/"):
            token = path.rsplit("/", 1)[1]
            view = SHARES.view(token) if SHARE_TOKEN.fullmatch(token) else None
            return self.respond(200, view) if view else self.respond(404, {"error": "This live location link has ended."})
        if path.startswith("/share/"):
            self.path = "/share.html"
            return super().do_GET()
        if path == "/api/ml/model":
            return self.respond(200, model_card())
        if path == "/api/areas":
            return self.respond(200, {"areas": area_analysis.list_results()})
        if path.startswith("/api/areas/jobs/"):
            try:
                return self.respond(200, AREA_JOBS.get(path.rsplit("/", 1)[1]))
            except KeyError as error:
                return self.respond(404, {"error": str(error)})
        if path.startswith("/api/areas/"):
            parts = path.split("/")[3:]
            if not parts or not AREA_ID.fullmatch(parts[0]):
                return self.respond(404, {"error": "Unknown area."})
            folder = area_analysis.AREAS / parts[0]
            if len(parts) == 1:
                result = area_analysis.load_result(parts[0]) if folder.is_dir() else None
                return self.respond(200, result) if result else self.respond(404, {"error": "This area has not been analysed."})
            if len(parts) == 2 and parts[1] in AREA_FILES and (folder / parts[1]).is_file():
                raw = (folder / parts[1]).read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", AREA_FILES[parts[1]])
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                return self.wfile.write(raw)
            return self.respond(404, {"error": "Unknown file."})
        if path.startswith("/api/"):
            return self.respond(404,{"error":"Unknown endpoint."})
        super().do_GET()

    def do_POST(self):
        origin=self.headers.get("Origin")
        if origin and origin not in ("http://"+self.headers.get("Host", ""), "https://"+self.headers.get("Host", "")):
            return self.respond(403,{"error":"Cross-origin requests are not allowed."})
        try:
            length=int(self.headers.get("Content-Length",0))
            if not 0 < length <= 1_000_000:
                raise ValueError("Invalid request size.")
            body=json.loads(self.rfile.read(length))
            if not isinstance(body,dict):
                raise ValueError("Expected a JSON object.")
            path=urlsplit(self.path).path
            if path in ("/api/auth/register", "/api/auth/login"):
                if path.endswith("register"):
                    profile, token = self.accounts.register(body)
                else:
                    profile, token = self.accounts.login(body, self.client_address[0])
                return self.respond(201 if path.endswith("register") else 200,
                                    {"ok": True, "profile": profile}, self.session_cookie(token))
            if path == "/api/auth/logout":
                self.accounts.logout(self.session_token())
                return self.respond(200, {"ok": True}, self.session_cookie("", clear=True))
            if path == "/api/profile":
                return self.respond(200, {"ok": True, "profile": self.accounts.update(self.session_token(), body)})
            if path == "/api/geocode":
                return self.respond(200,{"places":ADDRESS_SEARCH.search(body.get("query"),body.get("bias"))})
            if path == "/api/reverse":
                return self.respond(200,{"address":REVERSE_GEOCODER.lookup(body.get("lat"),body.get("lon"))})
            if path == "/api/routes":
                return self.respond(200,self.service.plan(body))
            if path == "/api/areas/analyse":
                return self.respond(202, AREA_JOBS.start(body.get("lat"), body.get("lon"), body.get("radius_m", 1000),
                                                         body.get("name"), bool(body.get("run_ml", True)),
                                                         releases=body.get("releases")))
            if path == "/api/route/analysis":
                return self.respond(200, route_analysis.analyse(body.get("path") or []))
            if path in ("/api/share/start", "/api/share/update", "/api/share/stop"):
                who = self.accounts.identity(self.session_token())
                if not who:
                    raise AccountError("Sign in to share your live location.", 401)
                if path.endswith("start"):
                    token = SHARES.start(who[0], who[1], body)
                    return self.respond(201, {"ok": True, "token": token, "path": "/share/" + token})
                if path.endswith("update"):
                    SHARES.update(who[0], body.get("token"), body)
                else:
                    SHARES.stop(who[0], body.get("token"))
                return self.respond(200, {"ok": True})
            if path == "/api/settings/tomtom":
                if body.get("clear"):
                    return self.respond(200, tomtom_traffic.clear_key())
                return self.respond(200, tomtom_traffic.set_key(body.get("key"), bool(body.get("remember"))))
            if path == "/api/live/incidents":
                return self.respond(200, live_incidents(self.service, body))
            if path == "/api/simulation/nearest-road":
                selection = RoadSelectionRequest(**body)
                return self.respond(200, nearest_road(selection))
            if path == "/api/simulation/road-edges":
                return self.respond(200, road_edges(RoadEdgesRequest(**body)))
            if path == "/api/simulation/route":
                route_request = RouteRequest(**body)
                return self.respond(200, calculate_route(route_request))
            if path == "/api/hazards":
                report_id=hazard_service.add_hazard(
                    hazard_type=body.get("hazard_type"),description=body.get("description",""),
                    latitude=body.get("lat"),longitude=body.get("lon"),
                    database_path=self.service.database_path)
                report=next(r for r in self.service.reports() if r["id"]==report_id)
                return self.respond(201,{"ok":True,"hazard":report,"message":"Report saved for local review."})
            if path == "/api/hazards/status":
                hazard_service.set_report_status(body.get("id"),body.get("status"),
                                                database_path=self.service.database_path)
                return self.respond(200,{"ok":True,"hazards":self.service.reports()})
            self.respond(404,{"error":"Unknown endpoint."})
        except AccountError as error:
            self.respond(error.status, {"ok": False, "error": str(error)})
        except HTTPException as error:
            self.respond(error.status_code, {"error": error.detail})
        except ShareError as error:
            self.respond(410 if "ended" in str(error) else 400, {"error": str(error)})
        except (RoutingServiceError,GeocodingServiceError,OsmError) as error:
            self.respond(502,{"error":str(error)})
        except (ValueError,TypeError,KeyError) as error:
            self.respond(400,{"error":str(error)})
        except Exception:
            self.log_error("Application request failed")
            self.respond(500,{"error":"Could not complete the request. Please retry."})


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=8502)
    parser.add_argument("--host",default="127.0.0.1",help="0.0.0.0 lets phones on the same Wi-Fi open shared live-location links")
    parser.add_argument("--database",default=None)
    parser.add_argument("--cert",help="TLS certificate (PEM) for https; phones need https for location and installing")
    parser.add_argument("--key",help="TLS private key (PEM) for --cert")
    args=parser.parse_args()
    database.initialize_database(args.database)
    tomtom_traffic.load_saved_key()
    server=ThreadingHTTPServer((args.host,args.port),partial(Handler,service=JourneyService(args.database),accounts=Accounts(args.database)))
    scheme = "http"
    if args.cert:
        import ssl
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(args.cert, args.key)
        server.socket = context.wrap_socket(server.socket, server_side=True)
        scheme = "https"
    print("Route Resilience web app: {}://{}:{}".format(scheme, "127.0.0.1" if args.host in ("0.0.0.0", "") else args.host, args.port),flush=True)
    if args.host in ("0.0.0.0", ""):
        print("On your phone (same Wi-Fi): {}://<this computer's IP address>:{}".format(scheme, args.port), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()


if __name__ == "__main__":
    main()
