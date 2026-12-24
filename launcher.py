"""Start een lokale webserver voor de schoolvergelijking en opent de pagina in de browser.

Gebruik:
    python launcher.py            # start server + opent browser
    python launcher.py --rebuild  # haalt eerst alle data opnieuw op (build_data.py --fresh)
    python launcher.py --port 9000
    python launcher.py --host 127.0.0.1 --port 8767 --strict-port --no-browser    # als achtergronddienst (Pi / Cloudflare)
Stoppen: Ctrl+C in dit venster.

De server biedt ook een kleine API, zodat je in de pagina een eigen adres kan ingeven:
    /api/health                        of de server draait
    /api/suggest?q=...                 adressuggesties (geo.api.vlaanderen.be)
    /api/geocode?q=...                 adres -> coördinaten
    /api/route?flat=&flon=&tlat=&tlon=&key=&names=0|1   fietsroute + analyse (BRouter)
"""
import argparse
import functools
import http.server
import json
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

ROOT = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(ROOT, "web")
sys.path.insert(0, ROOT)
import admin as A  # noqa: E402
import build_data as B  # noqa: E402
import refresh as R  # noqa: E402

STATS = A.Stats(os.path.join(ROOT, "data", "stats.json"))
SITE = A.SiteData(os.path.join(WEB, "regio", "overzicht.json"))
LOGIN = A.Login()
REFRESH = R.Refresher(ROOT, os.path.join(ROOT, "data"), os.path.join(WEB, "data.js"))
PAGES = {"/": "index", "/index.html": "index", "/school.html": "school"}
ID_RE = re.compile(r"^[a-z0-9_-]{1,40}$")
CACHE_DAYS = 7.0  # door main() gezet; voor de beheerpagina

# Live aanvragen (routes van bezoekers) altijd met een geldig certificaat: de terugval zonder controle
# in build_data.fetch is alleen bedoeld voor het ophalen van de schooldata.
B.ALLOW_INSECURE_SSL = False

_route_lock = threading.Semaphore(3)  # max. 3 gelijktijdige routeberekeningen
ROUTE_WAIT = 60  # seconden wachten op een vrije plaats, daarna 503

# België, ruim genomen. De route-API mag geen wereldwijde proxy worden.
BE_LAT = (49.4, 51.6)
BE_LON = (2.5, 6.5)
KEY_RE = re.compile(r"^[a-z0-9_-]{1,80}$")
MAX_QUERY = 400
MAX_Q = 200
RATE_WINDOW = 60.0
RATE_GEO = 30     # suggest + geocode per IP per minuut
RATE_ROUTE = 80   # routeberekeningen per IP per minuut; een eerste bezoek vraagt alle scholen van een lijst
# Berekende routes en straatnamen per vertrekadres; de bestandsnamen bevatten het (afgeronde) vertrekpunt.
ROUTE_CACHE_DIRS = ("route2", "names")
PRUNE_INTERVAL = 6 * 3600


class RateLimiter:
    def __init__(self):
        self._lock = threading.Lock()
        self._hits = {}

    def allow(self, ip, bucket, limit):
        now = time.monotonic()
        key = (ip, bucket)
        with self._lock:
            stamps = [t for t in self._hits.get(key, ()) if now - t < RATE_WINDOW]
            if len(stamps) >= limit:
                self._hits[key] = stamps
                return False
            stamps.append(now)
            self._hits[key] = stamps
            if len(self._hits) > 4000:
                cutoff = now - RATE_WINDOW
                self._hits = {k: v for k, v in self._hits.items() if v and v[-1] >= cutoff}
            return True


_limiter = RateLimiter()


def log_error(path, exc):
    """Logt een API-fout zonder gebruikersdata: het pad (zonder query), het type fout en waar ze ontstond.
    De foutmelding zelf niet: die kan een adres of coördinaten bevatten."""
    where = ""
    tb = traceback.extract_tb(exc.__traceback__)
    if tb:
        where = f" in {os.path.basename(tb[-1].filename)}:{tb[-1].lineno}"
    code = f" (HTTP {exc.code})" if isinstance(exc, urllib.error.HTTPError) else ""
    print(f"API-fout {path}: {type(exc).__name__}{code}{where}", file=sys.stderr, flush=True)


def in_belgium(lat, lon):
    return BE_LAT[0] <= lat <= BE_LAT[1] and BE_LON[0] <= lon <= BE_LON[1]


def prune_route_cache(max_age_days):
    """Wist berekende routes en straatnamen die ouder zijn dan max_age_days. Bezoekers hebben hun routes
    zelf nog in de browser; op de server horen hun vertrekpunten niet onbeperkt te blijven staan."""
    cutoff = time.time() - max_age_days * 86400
    removed = 0
    for sub in ROUTE_CACHE_DIRS:
        folder = os.path.join(B.CACHE, sub)
        try:
            names = os.listdir(folder)
        except FileNotFoundError:
            continue
        for name in names:
            if not (name.startswith("o") and name.endswith(".json")):  # enkel routes vanaf een vertrekadres
                continue
            path = os.path.join(folder, name)
            try:
                if os.path.getmtime(path) < cutoff:
                    os.remove(path)
                    removed += 1
            except OSError:
                pass
    return removed


def start_cache_pruner(max_age_days):
    def loop():
        while True:
            try:
                n = prune_route_cache(max_age_days)
                if n:
                    print(f"Routecache: {n} bestanden ouder dan {max_age_days:g} dagen gewist.", flush=True)
            except Exception as e:  # nooit de server laten vallen om een opruimfout
                print(f"Routecache opruimen mislukt: {type(e).__name__}", flush=True)
            time.sleep(PRUNE_INTERVAL)
    threading.Thread(target=loop, name="cache-pruner", daemon=True).start()


def server_info():
    """Voor de beheerpagina: hoe lang de server draait en hoe groot de routecache is."""
    files, size = 0, 0
    for sub in ROUTE_CACHE_DIRS:
        folder = os.path.join(B.CACHE, sub)
        try:
            with os.scandir(folder) as it:
                for e in it:
                    if e.is_file():
                        files += 1
                        size += e.stat().st_size
        except FileNotFoundError:
            pass
    return {"uptime": time.time() - STATS.started, "started": time.strftime("%d/%m/%Y %H:%M", time.localtime(STATS.started)),
            "cache_files": files, "cache_mb": size / 1e6, "cache_days": f"{CACHE_DAYS:g}" if CACHE_DAYS > 0 else "nooit"}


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
    # niet elke Python (of /etc/mime.types op de Pi) kent deze types; het icoontje en het manifest hebben ze nodig
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map,
                      ".svg": "image/svg+xml", ".ico": "image/x-icon", ".webmanifest": "application/manifest+json"}

    def log_message(self, fmt, *args):  # geen log per request: adressen horen niet in journald
        pass

    def end_headers(self):
        # API-antwoorden (routes, adressen) en de beheerpagina nooit bewaren. Statische bestanden mogen in de
        # cache, maar de browser moet ze telkens hervalideren: ongewijzigd geeft dan een 304 in plaats van
        # 700 kB data.js.
        private = self.path.startswith("/api/") or self.path.startswith("/admin")
        self.send_header("Cache-Control", "no-store" if private else "no-cache")
        super().end_headers()

    def _versioned_page(self, path):
        """Een pagina met ?v=<wijzigingstijd> achter de eigen scripts en het stijlblad: na een nieuwe versie of
        nieuwe data vraagt de browser (en Cloudflare) zo zeker het nieuwe bestand op, nooit een oude kopie."""
        file = self.translate_path(path)
        if os.path.isdir(file):
            file = os.path.join(file, "index.html")
        try:
            with open(file, encoding="utf-8") as f:
                text = f.read()
        except OSError:
            return None
        root = os.path.dirname(file)

        def stamp(m):
            try:
                return f'{m.group(1)}="{m.group(2)}?v={int(os.path.getmtime(os.path.join(root, m.group(2))))}"'
            except OSError:
                return m.group(0)

        return re.sub(r'\b(src|href)="([\w-]+\.(?:js|css))"', stamp, text)

    def _html(self, text, status=200, headers=None):
        body = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _redirect(self, location, headers=None):
        self.send_response(303)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()

    # ---------- statistieken
    def _count_page(self, u):
        """Een paginaweergave tellen (overzicht of fiche), met de lijst en de school als die geldig zijn."""
        page = PAGES.get(u.path)
        if not page:
            return
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        site = SITE.get()
        lijst = q.get("lijst") if q.get("lijst") in site["lijsten"] else (next(iter(site["lijsten"]), None))
        school = None
        if page == "school" and lijst and ID_RE.fullmatch(q.get("id") or "") and f"{lijst}:{q['id']}" in site["scholen"]:
            school = f"{lijst}:{q['id']}"
        try:
            STATS.visit(self._client_ip(), self.headers.get("User-Agent", ""), page,
                        lijst=lijst if page == "index" else None, school=school)
        except Exception as e:  # tellen mag de site nooit breken
            log_error("stats", e)

    # ---------- beheer
    def _admin_get(self, u):
        if not A.ADMIN_PASSWORD:
            return self._html(A.login_html("Beheer staat uit: er is geen wachtwoord ingesteld.", form=False), 503)
        if not LOGIN.session_ok(self.headers.get("Cookie", "")):
            return self._html(A.login_html())
        q = urllib.parse.parse_qs(u.query)
        period = (q.get("periode") or ["30"])[0]
        return self._html(A.stats_html(STATS.snapshot(), period, SITE.get(), server_info(), REFRESH.status()))

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        if u.path not in ("/admin", "/admin/"):
            return self._json({"fout": "onbekend"}, 404)
        length = min(int(self.headers.get("Content-Length") or 0), 4096)
        form = urllib.parse.parse_qs(self.rfile.read(length).decode("utf-8", "replace") if length else "")
        if (form.get("actie") or [""])[0] == "uitloggen":
            LOGIN.logout(self.headers.get("Cookie", ""))
            return self._redirect("/admin", {"Set-Cookie": f"{A.COOKIE}=; HttpOnly; SameSite=Strict; Path=/admin; Max-Age=0"})
        if not A.ADMIN_PASSWORD:
            return self._html(A.login_html("Beheer staat uit: er is geen wachtwoord ingesteld.", form=False), 503)
        actie = (form.get("actie") or [""])[0]
        if actie in ("verversen", "planning"):
            # alleen met een geldige sessie; de cookie is SameSite=Strict, dus een andere site kan dit niet sturen
            if not LOGIN.session_ok(self.headers.get("Cookie", "")) or not REFRESH.enabled:
                return self._redirect("/admin")
            if actie == "verversen":
                REFRESH.start("met de hand")
            else:
                try:
                    REFRESH.set_auto(int((form.get("dagen") or [""])[0]))
                except ValueError:
                    pass
            return self._redirect("/admin#schooldata")
        result, token = LOGIN.try_login(self._client_ip(), (form.get("password") or [""])[0])
        if result == "blocked":
            print("admin: inlogpoging geweigerd (te veel foute pogingen)", flush=True)
            return self._html(A.login_html("Te veel pogingen. Probeer het over 10 minuten opnieuw."), 429)
        if result == "wrong":
            print("admin: verkeerd wachtwoord", flush=True)
            return self._html(A.login_html("Verkeerd wachtwoord."), 401)
        print("admin: ingelogd", flush=True)
        secure = "; Secure" if self.headers.get("CF-Connecting-IP") or self.headers.get("X-Forwarded-Proto") == "https" else ""
        return self._redirect("/admin", {"Set-Cookie": f"{A.COOKIE}={token}; HttpOnly; SameSite=Strict; Path=/admin; Max-Age={A.SESSION_SECONDS}{secure}"})

    def _json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _client_ip(self):
        cf = (self.headers.get("CF-Connecting-IP") or "").strip()
        if cf:
            return cf.split(",")[0].strip()
        return self.client_address[0]

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if u.path in ("/admin", "/admin/"):
            return self._admin_get(u)
        if not u.path.startswith("/api/"):
            self._count_page(u)
            if u.path == "/" or u.path.endswith(".html"):
                page = self._versioned_page(u.path)
                if page is not None:
                    return self._html(page)
            return super().do_GET()
        if len(u.query) > MAX_QUERY:
            return self._json({"fout": "Aanvraag te lang"}, 400)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query, keep_blank_values=True).items()}
        try:
            if u.path == "/api/health":
                return self._json({"ok": True, "naam": "schoolvergelijk"})
            if u.path == "/api/suggest":
                if not _limiter.allow(self._client_ip(), "geo", RATE_GEO):
                    return self._json({"fout": "Te veel verzoeken. Wacht even en probeer opnieuw."}, 429)
                tekst = (q.get("q") or "").strip()
                if len(tekst) > MAX_Q:
                    return self._json({"fout": "Zoekterm te lang"}, 400)
                if len(tekst) < 3:
                    return self._json([])
                url = "https://geo.api.vlaanderen.be/geolocation/v4/Suggestion?c=6&q=" + urllib.parse.quote(tekst)
                raw = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "schoolvergelijk/1.0"}), timeout=20).read()
                return self._json(json.loads(raw).get("SuggestionResult", []))
            if u.path == "/api/geocode":
                if not _limiter.allow(self._client_ip(), "geo", RATE_GEO):
                    return self._json({"fout": "Te veel verzoeken. Wacht even en probeer opnieuw."}, 429)
                tekst = (q.get("q") or "").strip()
                if not tekst:
                    return self._json({"fout": "Geef een adres in"}, 400)
                if len(tekst) > MAX_Q:
                    return self._json({"fout": "Adres te lang"}, 400)
                url = B.GEO.format(urllib.parse.quote(tekst))
                raw = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "schoolvergelijk/1.0"}), timeout=20).read()
                res = json.loads(raw).get("LocationResult", [])
                if not res:
                    return self._json({"fout": "Adres niet gevonden"}, 404)
                loc = res[0]["Location"]
                lat, lon = round(loc["Lat_WGS84"], 6), round(loc["Lon_WGS84"], 6)
                if not in_belgium(lat, lon):
                    return self._json({"fout": "Adres ligt buiten België"}, 400)
                return self._json({"label": res[0]["FormattedAddress"], "lat": lat, "lon": lon})
            if u.path == "/api/route":
                if not _limiter.allow(self._client_ip(), "route", RATE_ROUTE):
                    STATS.bump("te_veel")
                    return self._json({"fout": "Te veel verzoeken. Wacht even en probeer opnieuw."}, 429)
                try:
                    # vertrekpunt afgerond op ~10 m: genoeg voor de route, minder precies in de cache
                    f = (round(float(q["flat"]), 4), round(float(q["flon"]), 4))
                    t = (round(float(q["tlat"]), 6), round(float(q["tlon"]), 6))
                except (KeyError, TypeError, ValueError):
                    return self._json({"fout": "Ongeldige coördinaten"}, 400)
                if not (in_belgium(*f) and in_belgium(*t)):
                    return self._json({"fout": "Coördinaten liggen buiten België"}, 400)
                raw_key = q.get("key") or f"{t[0]}_{t[1]}"
                if not KEY_RE.fullmatch(raw_key):
                    return self._json({"fout": "Ongeldige routesleutel"}, 400)
                key = f"o{f[0]:.4f}_{f[1]:.4f}__" + B.slug(raw_key)
                STATS.origin(*f)
                # niet onbeperkt wachten: hangt brouter.de, dan stapelen de threads zich anders op
                if not _route_lock.acquire(timeout=ROUTE_WAIT):
                    STATS.route("druk")
                    return self._json({"fout": "De routeserver is druk. Probeer het zo meteen opnieuw."}, 503)
                cached = os.path.exists(os.path.join(B.CACHE, "route2", key + ".json"))
                t0 = time.monotonic()
                try:
                    r = B.build_route(f, t, key, with_names=q.get("names") == "1")
                except Exception:
                    STATS.route("fout")
                    raise
                finally:
                    _route_lock.release()
                STATS.route("cache" if cached else "nieuw", None if cached else (time.monotonic() - t0) * 1000)
                return self._json(r)
            return self._json({"fout": "onbekend"}, 404)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return  # de bezoeker gaf het op of ging naar een andere pagina; de route staat wel al in de cache
        except Exception as e:
            log_error(u.path, e)
            STATS.bump("api_fout")
            return self._json({"fout": "De aanvraag kon niet worden uitgevoerd"}, 500)


def main():
    ap = argparse.ArgumentParser(description="Schoolvergelijking – lokale viewer")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default="127.0.0.1", help="adres om op te luisteren (0.0.0.0 = hele thuisnetwerk)")
    ap.add_argument("--strict-port", action="store_true", help="stoppen als de poort bezet is i.p.v. een andere te kiezen")
    ap.add_argument("--rebuild", action="store_true", help="data opnieuw ophalen voor het starten")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--no-refresh", action="store_true",
                    help="de schooldata hier niet verversen (de Pi: de data komt met de deploy van de pc)")
    ap.add_argument("--cache-days", type=float, default=7,
                    help="berekende routes ouder dan zoveel dagen wissen (0 = nooit wissen)")
    args = ap.parse_args()
    # op de Pi zet de deploy dit bestand: daar komt de schooldata enkel van de pc (de build duurt uren)
    REFRESH.enabled = not (args.no_refresh or os.path.exists(os.path.join(ROOT, "data", "geen_verversen")))

    data_js = os.path.join(WEB, "data.js")
    if args.rebuild or not os.path.exists(data_js):
        print("Let op: de data van alle scholen in Vlaanderen bouwen duurt enkele uren (de downloads blijven in data/cache).")
        print("Data ophalen (dit duurt een paar minuten)...")
        cmd = [sys.executable, os.path.join(ROOT, "build_data.py")] + (["--fresh"] if args.rebuild else [])
        subprocess.run(cmd, check=True)

    if args.strict_port:
        port = args.port
        # Zelf controleren of er al een server luistert. Op Windows laat SO_REUSEADDR (dat http.server zet)
        # een dubbele binding toe, dus daar zonder die optie testen. Op Linux juist mét: zonder SO_REUSEADDR
        # weigert Linux de poort ook zolang er nog gesloten verbindingen in TIME_WAIT staan (tot 60 s na
        # een herstart), terwijl een echte luisterende server ook met de optie geweigerd wordt.
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if os.name != "nt":
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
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
    global CACHE_DAYS
    CACHE_DAYS = args.cache_days
    if args.cache_days > 0:
        start_cache_pruner(args.cache_days)
    REFRESH.start_scheduler()
    print("Beheerpagina: " + (url.replace("/index.html", "/admin") if A.ADMIN_PASSWORD
                              else "uit (geen SCHOOLVERGELIJK_ADMIN_PASSWORD ingesteld)"))
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    def stop(*_):  # systemd stopt met SIGTERM: netjes afsluiten zodat de statistieken bewaard worden
        raise SystemExit(0)
    signal.signal(signal.SIGTERM, stop)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nGestopt.")
    finally:
        server.server_close()
        STATS.flush()


if __name__ == "__main__":
    main()
