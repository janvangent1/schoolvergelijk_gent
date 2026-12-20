"""Start een lokale webserver voor de schoolvergelijking en opent de pagina in de browser.

Gebruik:
    python launcher.py            # start server + opent browser
    python launcher.py --rebuild  # haalt eerst alle data opnieuw op (build_data.py --fresh)
    python launcher.py --port 9000
    python launcher.py --host 0.0.0.0 --port 8810 --strict-port --no-browser    # als achtergronddienst, bereikbaar in het netwerk
Stoppen: Ctrl+C in dit venster.

De server biedt ook een kleine API, zodat je in de pagina een eigen adres kan ingeven:
    /api/suggest?q=...                 adressuggesties (geo.api.vlaanderen.be)
    /api/geocode?q=...                 adres -> coördinaten
    /api/route?flat=&flon=&tlat=&tlon=&key=&names=0|1   fietsroute + analyse (BRouter)
"""
import argparse
import functools
import http.server
import json
import os
import socket
import subprocess
import sys
import threading
import urllib.parse
import urllib.request
import webbrowser

ROOT = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(ROOT, "web")
sys.path.insert(0, ROOT)
import build_data as B  # noqa: E402

_route_lock = threading.Semaphore(3)  # max. 3 gelijktijdige routeberekeningen


def free_port(start):
    for port in range(start, start + 50):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise SystemExit("Geen vrije poort gevonden.")


class Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args):  # geen log per request
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def _json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if not u.path.startswith("/api/"):
            return super().do_GET()
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        try:
            if u.path == "/api/suggest":
                url = "https://geo.api.vlaanderen.be/geolocation/v4/Suggestion?c=6&q=" + urllib.parse.quote(q.get("q", ""))
                raw = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "schoolvergelijk/1.0"}), timeout=20).read()
                return self._json(json.loads(raw).get("SuggestionResult", []))
            if u.path == "/api/geocode":
                url = B.GEO.format(urllib.parse.quote(q["q"]))
                raw = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "schoolvergelijk/1.0"}), timeout=20).read()
                res = json.loads(raw).get("LocationResult", [])
                if not res:
                    return self._json({"fout": "Adres niet gevonden"}, 404)
                loc = res[0]["Location"]
                return self._json({"label": res[0]["FormattedAddress"], "lat": round(loc["Lat_WGS84"], 6), "lon": round(loc["Lon_WGS84"], 6)})
            if u.path == "/api/route":
                f = (round(float(q["flat"]), 5), round(float(q["flon"]), 5))
                t = (round(float(q["tlat"]), 6), round(float(q["tlon"]), 6))
                key = f"o{f[0]:.5f}_{f[1]:.5f}__" + B.slug(q.get("key", f"{t[0]}_{t[1]}"))
                with _route_lock:
                    r = B.build_route(f, t, key, with_names=q.get("names") == "1")
                return self._json(r)
            return self._json({"fout": "onbekend"}, 404)
        except Exception as e:  # fout netjes teruggeven aan de pagina
            return self._json({"fout": str(e)}, 500)


def main():
    ap = argparse.ArgumentParser(description="Schoolvergelijking – lokale viewer")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default="127.0.0.1", help="adres om op te luisteren (0.0.0.0 = hele thuisnetwerk)")
    ap.add_argument("--strict-port", action="store_true", help="stoppen als de poort bezet is i.p.v. een andere te kiezen")
    ap.add_argument("--rebuild", action="store_true", help="data opnieuw ophalen voor het starten")
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    data_js = os.path.join(WEB, "data.js")
    if args.rebuild or not os.path.exists(data_js):
        print("Data ophalen (dit duurt een paar minuten)...")
        cmd = [sys.executable, os.path.join(ROOT, "build_data.py")] + (["--fresh"] if args.rebuild else [])
        subprocess.run(cmd, check=True)

    if args.strict_port:
        port = args.port
        # zelf controleren: op Windows laat SO_REUSEADDR (http.server) een dubbele binding toe
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((args.host, port))
            except OSError as e:
                raise SystemExit(f"Poort {port} op {args.host} is al in gebruik: {e}")
    else:
        port = free_port(args.port)
    try:
        server = http.server.ThreadingHTTPServer((args.host, port), functools.partial(Handler, directory=WEB))
    except OSError as e:
        raise SystemExit(f"Kan niet luisteren op {args.host}:{port}: {e}")
    url = f"http://{'127.0.0.1' if args.host in ('0.0.0.0', '') else args.host}:{port}/index.html"
    print(f"Schoolvergelijking draait op {url}")
    print("Stoppen met Ctrl+C.")
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nGestopt.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
