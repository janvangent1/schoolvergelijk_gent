"""Statistieken en de beheerpagina (/admin) van de schoolvergelijking.

Wat geteld wordt, en wat niet:
- bezoekers: per dag een gezouten hash van IP-adres + browser. De zout staat alleen in het geheugen en
  de hash wordt niet bewaard, dus een bezoeker is de volgende dag (of na een herstart) niet meer te
  herkennen. IP-adressen en adressen komen nooit in stats.json.
- per unieke bezoeker: toestel, browser en besturingssysteem (ruw uit de User-Agent) en het uur.
- paginaweergaven: overzicht of schoolfiche, welke lijst en welke school.
- vertrekadressen: alleen hoeveel verschillende per dag (ook weer een gezouten hash in het geheugen).
- routes: nieuw berekend, uit de cache, mislukt of routeserver druk, en de rekentijd.

Het wachtwoord komt uit de omgeving (SCHOOLVERGELIJK_ADMIN_PASSWORD, of base64-gecodeerd in
SCHOOLVERGELIJK_ADMIN_PASSWORD_B64 zoals de deployer het op de Pi zet). Er is geen standaard: zonder
wachtwoord staat /admin uit. Zo staat het wachtwoord nooit in de (publieke) code.
"""
from __future__ import annotations

import base64
import hashlib
import html
import json
import os
import platform
import re
import secrets
import threading
import time
from datetime import date, datetime, timedelta


def admin_password_from_env() -> str:
    encoded = os.environ.get("SCHOOLVERGELIJK_ADMIN_PASSWORD_B64", "").strip()
    if encoded:
        try:
            return base64.b64decode(encoded, validate=True).decode("utf-8")
        except ValueError:
            print("SCHOOLVERGELIJK_ADMIN_PASSWORD_B64 kon niet gelezen worden; probeer SCHOOLVERGELIJK_ADMIN_PASSWORD.", flush=True)
    return os.environ.get("SCHOOLVERGELIJK_ADMIN_PASSWORD", "")


ADMIN_PASSWORD = admin_password_from_env()
COOKIE = "sv_admin"
SESSION_SECONDS = 12 * 3600
DAILY_DAYS = 400  # dagtellingen: ruim een schooljaar
AGENT_DAYS = 90   # toestel/browser per dag


# --------------------------------------------------------------------------- opslag

def load_json(path: str) -> dict | None:
    """De dict in `path`, of None als er nog geen is. Een beschadigd bestand wordt opzij gezet
    (stats.json.broken-…) in plaats van overschreven, zodat de oude cijfers niet verloren gaan."""
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except FileNotFoundError:
        return None
    except OSError as e:
        print(f"stats: kan {path} niet lezen: {e}", flush=True)
        return None
    try:
        loaded = json.loads(text)
        if isinstance(loaded, dict):
            return loaded
    except ValueError:
        pass
    aside = f"{path}.broken-{time.strftime('%Y%m%d-%H%M%S')}"
    try:
        os.replace(path, aside)
        print(f"stats: {os.path.basename(path)} onleesbaar; bewaard als {os.path.basename(aside)}", flush=True)
    except OSError as e:
        print(f"stats: {os.path.basename(path)} onleesbaar en niet opzij te zetten: {e}", flush=True)
    return None


def save_json(path: str, text: str) -> None:
    """Via een tijdelijk bestand, zodat een crash halverwege nooit een afgekapt bestand achterlaat."""
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except OSError as e:
        print(f"stats: kan niet bewaren: {e}", flush=True)


# --------------------------------------------------------------------------- tellen

BOT_MARKERS = (
    "bot", "crawl", "spider", "slurp", "curl", "wget", "python", "httpclient", "go-http", "java/",
    "headless", "lighthouse", "facebookexternalhit", "whatsapp", "telegram", "preview", "monitor",
)


def classify_agent(agent: str) -> dict:
    """Ruw toestel, browser en besturingssysteem uit de User-Agent. Verder wordt er niets van bewaard."""
    ua = agent.lower()
    if not ua or any(m in ua for m in BOT_MARKERS):
        return {"device": "bot", "browser": "bot", "os": "bot"}
    if "iphone" in ua or "ipod" in ua:
        os_name = "iOS"
    elif "ipad" in ua:
        os_name = "iPadOS"
    elif "android" in ua:
        os_name = "Android"
    elif "cros" in ua:
        os_name = "ChromeOS"
    elif "windows" in ua:
        os_name = "Windows"
    elif "macintosh" in ua or "mac os x" in ua:
        os_name = "macOS"  # iPads vragen standaard de desktopsite en komen ook hier
    elif "linux" in ua:
        os_name = "Linux"
    else:
        os_name = "other"
    if any(m in ua for m in ("smart-tv", "smarttv", "tizen", "webos", "crkey", "appletv")):
        device = "tv"
    elif os_name == "iPadOS" or "tablet" in ua or "kindle" in ua or "silk/" in ua or (os_name == "Android" and "mobile" not in ua):
        device = "tablet"
    elif os_name in ("iOS", "Android") or "mobile" in ua:
        device = "phone"
    else:
        device = "desktop"
    if "fban" in ua or "fbav" in ua:
        browser = "Facebook-app"
    elif "instagram" in ua:
        browser = "Instagram-app"
    elif "edg/" in ua or "edga/" in ua or "edgios/" in ua:
        browser = "Edge"
    elif "samsungbrowser" in ua:
        browser = "Samsung Internet"
    elif "opr/" in ua or "opera" in ua:
        browser = "Opera"
    elif "firefox" in ua or "fxios" in ua:
        browser = "Firefox"
    elif "crios" in ua or "chrome" in ua or "chromium" in ua:
        browser = "Chrome"
    elif "safari" in ua:
        browser = "Safari"
    else:
        browser = "other"
    return {"device": device, "browser": browser, "os": os_name}


class Stats:
    """Tellers in data/stats.json, een paar seconden na een wijziging weggeschreven."""

    DELAY = 4.0

    def __init__(self, path: str):
        self.path = path
        self.lock = threading.Lock()
        self.timer = None
        self.salt = secrets.token_hex(16)
        self.seen: dict[str, set] = {}      # dag -> hashes van bezoekers (alleen in het geheugen)
        self.origins: dict[str, set] = {}   # dag -> hashes van vertrekadressen (alleen in het geheugen)
        self.started = time.time()
        self.data = {"since": date.today().isoformat(), "visitors": {}, "visits": {}, "bots": {}, "agents": {}, "daily": {}}
        loaded = load_json(path)
        if loaded is not None:
            self.data.update(loaded)

    # -- intern (met het slot vast)
    def _day(self, today: str) -> dict:
        daily = self.data.setdefault("daily", {})
        if today not in daily:  # eerste teller van een nieuwe dag: oude dagen opruimen
            cut = (date.today() - timedelta(days=DAILY_DAYS)).isoformat()
            cut_agents = (date.today() - timedelta(days=AGENT_DAYS)).isoformat()
            for group in ("daily", "visitors", "visits", "bots"):
                g = self.data.setdefault(group, {})
                for d in [d for d in g if d < cut]:
                    del g[d]
            agents = self.data.setdefault("agents", {})
            for d in [d for d in agents if d < cut_agents]:
                del agents[d]
            for mem in (self.seen, self.origins):
                for d in [d for d in mem if d != today]:
                    del mem[d]
        return daily.setdefault(today, {})

    def _inc(self, bucket: dict, key: str, n: float = 1) -> None:
        bucket[key] = bucket.get(key, 0) + n

    def _hash(self, *parts) -> str:
        return hashlib.sha256("|".join([self.salt, *map(str, parts)]).encode()).hexdigest()[:20]

    # -- publiek
    def bump(self, key: str, n: float = 1) -> None:
        today = date.today().isoformat()
        with self.lock:
            self._inc(self._day(today), key, n)
        self._save_soon()

    def visit(self, ip: str, agent: str, page: str, lijst: str | None = None, school: str | None = None) -> None:
        """Een paginaweergave: page = "index" of "school"; school = "lijst:id"."""
        today = date.today().isoformat()
        token = self._hash(today, ip, agent)
        kind = classify_agent(agent)
        with self.lock:
            day = self._day(today)
            seen = self.seen.setdefault(today, set())
            new = token not in seen
            seen.add(token)
            if kind["device"] == "bot":
                if new:
                    self._inc(self.data.setdefault("bots", {}), today)
            else:
                self._inc(self.data.setdefault("visits", {}), today)
                self._inc(day, f"page.{page}")
                if lijst:
                    self._inc(day, f"lijst.{lijst}")
                if school:
                    self._inc(day, f"fiche.{school}")
                if new:
                    self._inc(self.data.setdefault("visitors", {}), today)
                    a = self.data.setdefault("agents", {}).setdefault(today, {})
                    for group, value in kind.items():
                        self._inc(a.setdefault(group, {}), value)
                    self._inc(a.setdefault("hour", {}), f"{time.localtime().tm_hour:02d}")
        self._save_soon()

    def origin(self, lat: float, lon: float) -> None:
        """Een vertrekadres: alleen geteld als het vandaag nog niet voorkwam."""
        today = date.today().isoformat()
        token = self._hash(today, f"{lat:.4f}", f"{lon:.4f}")
        with self.lock:
            day = self._day(today)
            seen = self.origins.setdefault(today, set())
            if token not in seen:
                seen.add(token)
                self._inc(day, "adressen")
        self._save_soon()

    def route(self, result: str, ms: float | None = None) -> None:
        """result: nieuw, cache, fout of druk. ms: rekentijd van een nieuw berekende route."""
        today = date.today().isoformat()
        with self.lock:
            day = self._day(today)
            self._inc(day, f"route.{result}")
            if ms is not None:
                self._inc(day, "route.ms", round(ms))
                self._inc(day, "route.ms_n")
        self._save_soon()

    def snapshot(self) -> dict:
        with self.lock:
            return json.loads(json.dumps(self.data))

    def _save_soon(self) -> None:
        with self.lock:
            if self.timer is None:
                self.timer = threading.Timer(self.DELAY, self._save)
                self.timer.daemon = True
                self.timer.start()

    def _save(self) -> None:
        with self.lock:
            self.timer = None
            text = json.dumps(self.data, indent=1)
        save_json(self.path, text)

    def flush(self) -> None:
        """Een wachtende wijziging nu wegschrijven (de server stopt, bv. voor een deploy)."""
        with self.lock:
            pending = self.timer is not None
            if pending:
                self.timer.cancel()
        if pending:
            self._save()


class SiteData:
    """Namen van lijsten en scholen uit web/data.js, opnieuw ingelezen als het bestand wijzigt."""

    def __init__(self, path: str):
        self.path = path
        self.mtime = None
        self.data = {"lijsten": {}, "scholen": {}, "gegenereerd": None, "aantal": {}, "komend": 0}
        self.lock = threading.Lock()

    def get(self) -> dict:
        try:
            mtime = os.path.getmtime(self.path)
        except OSError:
            return self.data
        with self.lock:
            if mtime != self.mtime:
                try:
                    with open(self.path, encoding="utf-8") as f:
                        raw = f.read()
                    js = json.loads(raw[raw.index("{"):raw.rstrip().rstrip(";").rindex("}") + 1])
                    vandaag = date.today().isoformat()
                    # sinds formaat 2 staat een school één keer in js["scholen"]; een lijst bevat enkel id's
                    S = js.get("scholen") or {}
                    naam = lambda e: (S.get(e["id"]) or e).get("naam", e["id"])
                    self.data = {
                        "lijsten": {k: L["titel"] for k, L in js["lijsten"].items()},
                        "scholen": {f"{k}:{e['id']}": naam(e) for k, L in js["lijsten"].items() for e in L["scholen"]},
                        "aantal": {k: len(L["scholen"]) for k, L in js["lijsten"].items()},
                        "komend": sum(1 for s in (S.values() if S else (e for L in js["lijsten"].values() for e in L["scholen"]))
                                      for m in s.get("infomomenten") or [] if m.get("datum", "") >= vandaag),
                        "gegenereerd": js.get("gegenereerd"),
                    }
                    self.mtime = mtime
                except (OSError, ValueError, KeyError) as e:
                    print(f"admin: data.js niet te lezen: {type(e).__name__}", flush=True)
            return self.data


# --------------------------------------------------------------------------- inloggen

class Login:
    """Sessies in het geheugen; na 5 foute pogingen in 10 minuten wordt dat adres even geblokkeerd,
    en na 30 foute pogingen in 10 minuten (van waar ook) iedereen. Dat laatste maakt raden met veel
    verschillende adressen onbegonnen werk, ook bij een kort wachtwoord."""

    PER_IP = 5
    GLOBAL = 30
    WINDOW = 600

    def __init__(self):
        self.lock = threading.Lock()
        self.sessions: dict[str, float] = {}
        self.failed: dict[str, list] = {}
        self.failed_all: list = []

    def session_ok(self, cookie_header: str) -> bool:
        now = time.time()
        for part in (cookie_header or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == COOKIE:
                with self.lock:
                    if self.sessions.get(v, 0) > now:
                        return True
        return False

    def try_login(self, ip: str, password: str) -> tuple[str, str | None]:
        """("ok", token) | ("wrong", None) | ("blocked", None)"""
        who = hashlib.sha256(ip.encode()).hexdigest()[:16]
        now = time.time()
        with self.lock:
            mine = [t for t in self.failed.get(who, []) if now - t < self.WINDOW]
            self.failed_all = [t for t in self.failed_all if now - t < self.WINDOW]
            if len(mine) >= self.PER_IP or len(self.failed_all) >= self.GLOBAL:
                return "blocked", None
            # als bytes: compare_digest aanvaardt alleen ASCII-tekst, het wachtwoord mag é of ü bevatten
            if not ADMIN_PASSWORD or not secrets.compare_digest(password.encode("utf-8"), ADMIN_PASSWORD.encode("utf-8")):
                mine.append(now)
                self.failed[who] = mine
                self.failed_all.append(now)
                return "wrong", None
            self.failed.pop(who, None)
            token = secrets.token_urlsafe(24)
            self.sessions = {k: v for k, v in self.sessions.items() if v > now}
            self.sessions[token] = now + SESSION_SECONDS
            return "ok", token

    def logout(self, cookie_header: str) -> None:
        for part in (cookie_header or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == COOKIE:
                with self.lock:
                    self.sessions.pop(v, None)


# --------------------------------------------------------------------------- pagina

BLUE, ORANGE, GREEN, YELLOW, RED, GREY = "#257de0", "#f47230", "#00b894", "#f2a600", "#dc3c3d", "#b8b8b8"
LABELS = {
    "phone": "Telefoon", "tablet": "Tablet", "desktop": "Computer", "tv": "Tv", "other": "Anders", "unknown": "Onbekend",
    "nieuw": "Nieuw berekend", "cache": "Uit de cache", "fout": "Mislukt", "druk": "Routeserver druk",
    "index": "Overzicht", "school": "Schoolfiche",
}
DEVICES = (("desktop", BLUE), ("phone", ORANGE), ("tablet", GREEN), ("other", YELLOW), ("unknown", GREY))
ROUTES = (("nieuw", BLUE), ("cache", GREEN), ("druk", YELLOW), ("fout", RED))
PERIODS = (("7", 7, "7 dagen"), ("30", 30, "30 dagen"), ("90", 90, "90 dagen"), ("alles", 0, "Alles"))
WEEKDAYS = ("ma", "di", "wo", "do", "vr", "za", "zo")
WEEKDAYS_LONG = ("maandag", "dinsdag", "woensdag", "donderdag", "vrijdag", "zaterdag", "zondag")
MONTHS = ("jan", "feb", "mrt", "apr", "mei", "jun", "jul", "aug", "sep", "okt", "nov", "dec")

STYLE = """
:root{--page:#f6f6f4;--card:#fff;--ink:#191919;--ink2:#666;--grid:#e7e7e7;--base:#c2c2c2;--accent:#257de0;--good:#0a8a1d;--bad:#c62828;--tipbg:#fff}
@media (prefers-color-scheme:dark){:root{--page:#0b0b0b;--card:#191919;--ink:#efefef;--ink2:#9c9c9c;--grid:#303030;--base:#474747;--accent:#338ced;--good:#53c556;--bad:#ff8a80;--tipbg:#222}}
*{box-sizing:border-box}
body{font:14px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif;background:var(--page);color:var(--ink);margin:0;padding:22px 16px 40px}
a{color:var(--accent)}
.wrap{max-width:1100px;margin:0 auto}
header{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px 20px;margin-bottom:16px}
h1{font-size:22px;margin:0;font-weight:650}
.sub{color:var(--ink2);font-size:12.5px;margin-top:2px}
.tools{display:flex;flex-wrap:wrap;align-items:center;gap:10px}
nav{display:flex;gap:2px;background:var(--card);border:1px solid var(--grid);border-radius:10px;padding:3px}
nav a{color:var(--ink2);text-decoration:none;padding:6px 12px;border-radius:8px;font-size:13px;white-space:nowrap}
nav a:hover{color:var(--ink)} nav a.on{background:var(--accent);color:#fff;font-weight:600}
.out button{font:inherit;font-size:13px;background:none;border:1px solid var(--grid);border-radius:8px;padding:6px 12px;color:var(--ink2);cursor:pointer}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-bottom:12px}
.kpi,.card{background:var(--card);border:1px solid var(--grid);border-radius:12px}
.kpi{padding:14px 16px}
.kpi .k{color:var(--ink2);font-size:12.5px} .kpi .v{font-size:30px;font-weight:650;line-height:1.1;margin:6px 0 4px;font-variant-numeric:tabular-nums}
.kpi .d,.kpi .x{font-size:12px;color:var(--ink2)} .kpi .x{margin-top:2px}
.up{color:var(--good)!important} .down{color:var(--bad)!important}
.card{padding:16px 18px 14px;margin-bottom:12px;min-width:0}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:12px;margin-bottom:12px}
.grid .card{margin:0} .grid.two{grid-template-columns:repeat(auto-fit,minmax(min(100%,420px),1fr))}
h2{font-size:15px;margin:0;font-weight:650}
h3{font-size:12px;margin:22px 0 8px;color:var(--ink2);text-transform:uppercase;letter-spacing:.08em;font-weight:600}
.note{color:var(--ink2);font-size:12.5px;margin:2px 0 12px}
.legend{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:12.5px;color:var(--ink2);margin:-4px 0 12px}
.legend span{display:inline-flex;align-items:center;gap:6px} .legend i{width:10px;height:10px;border-radius:2px}
.empty{color:var(--ink2);font-size:13px;padding:26px 0;text-align:center}
.cc{padding-left:34px}
.plot{position:relative;height:var(--h,180px);border-bottom:1px solid var(--base)}
.gl{position:absolute;left:0;right:0;border-top:1px solid var(--grid);height:0}
.gl span{position:absolute;right:100%;margin-right:8px;transform:translateY(-50%);font-size:11px;color:var(--ink2);font-variant-numeric:tabular-nums}
.cols{position:absolute;inset:0;display:flex;gap:2px}
.col{flex:1;min-width:0;display:flex;flex-direction:column;justify-content:flex-end;border-radius:4px 4px 0 0;outline:none}
.col:hover,.col:focus-visible{background:rgba(127,127,127,.08)}
.st{display:flex;flex-direction:column-reverse;width:100%;max-width:24px;margin:0 auto;border-radius:4px 4px 0 0;overflow:hidden}
.st i{display:block;min-height:2px} .st i+i{border-bottom:2px solid var(--card);min-height:4px}
.xax{position:relative;height:20px}
.xax span{position:absolute;top:5px;font-size:11px;color:var(--ink2);transform:translateX(-50%);white-space:nowrap}
.rank{display:grid;grid-template-columns:minmax(70px,auto) 1fr auto auto;gap:7px 10px;align-items:center;font-size:13px}
.rank .l{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:230px}
.rank .t{height:10px} .rank .t i{display:block;height:100%;border-radius:0 4px 4px 0;min-width:2px}
.rank .n{text-align:right;font-variant-numeric:tabular-nums} .rank .p{text-align:right;color:var(--ink2);font-variant-numeric:tabular-nums;min-width:36px}
table{border-collapse:collapse;width:100%;font-size:13px}
th{color:var(--ink2);font-weight:600;font-size:12px;text-align:left}
td,th{padding:6px 8px;border-bottom:1px solid var(--grid);white-space:nowrap}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
tr.we td:first-child{color:var(--accent)}
.scroll{overflow-x:auto}
details summary{cursor:pointer;font-weight:650;font-size:15px} details[open] summary{margin-bottom:12px}
.facts{display:grid;grid-template-columns:auto 1fr;gap:6px 16px;font-size:13px} .facts>span{color:var(--ink2)}
footer{color:var(--ink2);font-size:12px;margin-top:18px;line-height:1.6}
#tip{position:fixed;z-index:9;pointer-events:none;background:var(--tipbg);border:1px solid var(--grid);border-radius:8px;padding:8px 10px;font-size:12.5px;box-shadow:0 6px 20px rgba(0,0,0,.18);min-width:140px}
#tip b{display:block;font-weight:600;color:var(--ink2);margin-bottom:4px}
#tip .r{display:flex;align-items:center;gap:8px;line-height:1.6}
#tip .r i{width:12px;height:2px;border-radius:1px;flex:none} #tip .r strong{min-width:22px;text-align:right;font-variant-numeric:tabular-nums}
#tip .r span{color:var(--ink2)} #tip .f{border-top:1px solid var(--grid);margin-top:4px;padding-top:4px;color:var(--ink2)}
.login{max-width:360px;margin:12vh auto 0}
.login input{font:inherit;font-size:16px;padding:9px 12px;border-radius:8px;border:1px solid var(--base);background:var(--page);color:var(--ink);width:100%;margin:10px 0}
.login button{font:inherit;font-size:15px;padding:9px 18px;border-radius:8px;border:none;background:var(--accent);color:#fff;font-weight:650;cursor:pointer}
.msg{color:var(--bad)}
.acts{display:flex;flex-wrap:wrap;align-items:center;gap:10px 18px;margin:14px 0 4px}
.acts form{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:0}
.btn{font:inherit;font-size:13.5px;padding:7px 14px;border-radius:8px;border:1px solid var(--grid);background:var(--card);color:var(--ink);cursor:pointer}
.btn.main{background:var(--accent);border-color:var(--accent);color:#fff;font-weight:650}
.btn:disabled{opacity:.5;cursor:default}
select{font:inherit;font-size:13.5px;padding:6px 8px;border-radius:8px;border:1px solid var(--base);background:var(--page);color:var(--ink)}
pre.log{background:var(--page);border:1px solid var(--grid);border-radius:8px;padding:10px 12px;font-size:12px;line-height:1.5;overflow:auto;max-height:340px;margin:10px 0 0;white-space:pre-wrap;word-break:break-word}
.busy{color:var(--accent);font-weight:600;margin:12px 0 0}
.warn{border-left:3px solid #f2a600;padding:2px 0 2px 12px;margin:14px 0 0;font-size:13px}
.changes{margin:6px 0 0;padding-left:18px;font-size:13px} .changes li{margin:2px 0}
.sec{margin-top:16px} .sec>b{font-size:13px}
.ok{color:var(--good)} .ko{color:var(--bad)}
@media (max-width:560px){body{padding:14px 10px 30px} h1{font-size:19px} .kpis{grid-template-columns:1fr 1fr;gap:8px} .kpi{padding:12px} .kpi .v{font-size:24px}
 .card{padding:14px 12px 12px} nav a{padding:6px 9px} .cc{padding-left:28px} .rank .l{max-width:140px}}
"""

# Toont de cijfers van een kolom in een klein vak bij muis, tikken en toetsenbord. Tekst gaat er
# alleen via textContent in. Elke waarde staat ook in de tabel onderaan.
SCRIPT = """
const tip=document.getElementById('tip');
function show(el,x,y){
  let d; try{d=JSON.parse(el.dataset.tip)}catch(e){return}
  tip.replaceChildren();
  const h=document.createElement('b'); h.textContent=d.t; tip.append(h);
  for(const [label,value,color] of d.r){
    const r=document.createElement('div'); r.className='r';
    const k=document.createElement('i'); k.style.background=color||'transparent';
    const v=document.createElement('strong'); v.textContent=value;
    const l=document.createElement('span'); l.textContent=label;
    r.append(k,v,l); tip.append(r);
  }
  if(d.f){const f=document.createElement('div'); f.className='f'; f.textContent=d.f; tip.append(f)}
  tip.hidden=false;
  const w=tip.offsetWidth, hh=tip.offsetHeight;
  let left=x+14, top=y-hh-12;
  if(left+w>innerWidth-8) left=x-w-14;
  if(left<8) left=8;
  if(top<8) top=y+16;
  tip.style.left=left+'px'; tip.style.top=top+'px';
}
function hide(){tip.hidden=true}
document.addEventListener('pointermove',e=>{const el=e.target.closest('[data-tip]'); el?show(el,e.clientX,e.clientY):hide()});
document.addEventListener('pointerdown',e=>{const el=e.target.closest('[data-tip]'); el?show(el,e.clientX,e.clientY):hide()});
document.addEventListener('focusin',e=>{const el=e.target.closest('[data-tip]'); if(!el) return hide(); const r=el.getBoundingClientRect(); show(el,r.left+r.width/2,r.top)});
document.addEventListener('scroll',hide,{passive:true});
// elke minuut verse cijfers, behalve als de pagina verborgen is of de lezer iets openklikte
setInterval(()=>{if(document.visibilityState==='visible'&&tip.hidden&&!document.querySelector('details[open]')) location.reload()},60000);
"""


def num(n: float, digits: int = 0) -> str:
    """Een getal op zijn Belgisch: 1.234 en 2,5."""
    text = f"{n:,.{digits}f}"
    return text.replace(",", " ").replace(".", ",").replace(" ", ".")


def pct(part: float, whole: float) -> str:
    return f"{round(100 * part / whole)}%" if whole else "—"


def day_name(d: date, long: bool = False) -> str:
    return f"{WEEKDAYS[d.weekday()]} {d.day} {MONTHS[d.month - 1]}{f' {d.year}' if long else ''}"


def tip(title: str, rows: list, foot: str = "") -> str:
    data = {"t": title, "r": rows}
    if foot:
        data["f"] = foot
    return html.escape(json.dumps(data, separators=(",", ":")), quote=True)


def nice_top(value: float) -> tuple:
    """Een ronde bovengrens voor de y-as en de stap: 0, 5, 10, 15 in plaats van 0, 4,3, 8,6."""
    if value <= 0:
        return 1, 1
    for step in (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 2500, 5000, 10000, 20000, 50000):
        if value / step <= 4:
            return step * -(-value // step), step
    step = 10 ** len(str(int(value / 4)))
    return step * -(-value // step), step


def column_chart(cols: list, series: tuple, height: int = 180, every: int = 1) -> str:
    """Gestapelde kolommen in gewone HTML. cols: [{"label", "tip", "values": {reeks: getal}}]."""
    if not any(sum(c["values"].values()) for c in cols):
        return "<p class='empty'>Nog geen gegevens in deze periode.</p>"
    top, step = nice_top(max(sum(c["values"].values()) for c in cols))
    lines = "".join(f"<div class='gl' style='bottom:{100 * v / top:.3f}%'><span>{num(v)}</span></div>"
                    for v in [step * i for i in range(int(top // step) + 1)])
    bars = []
    for c in cols:
        total = sum(c["values"].values())
        segs = "".join(f"<i style='height:{100 * c['values'].get(k, 0) / total:.3f}%;background:{colour}'></i>"
                       for k, colour in series if c["values"].get(k, 0) > 0) if total else ""
        bars.append(f"<div class='col' tabindex='0' data-tip=\"{c['tip']}\"><div class='st' style='height:{100 * total / top:.3f}%'>{segs}</div></div>")
    n = len(cols)
    labels = "".join(f"<span style='left:{100 * (i + 0.5) / n:.3f}%'>{html.escape(c['label'])}</span>"
                     for i, c in enumerate(cols) if c["label"] and i % every == 0)
    return f"<div class='cc'><div class='plot' style='--h:{height}px'>{lines}<div class='cols'>{''.join(bars)}</div></div><div class='xax'>{labels}</div></div>"


def legend(items: list) -> str:
    return "<div class='legend'>" + "".join(f"<span><i style='background:{c}'></i>{html.escape(t)}</span>" for t, c in items) + "</div>"


def ranked(counts: dict, colours: dict | None = None, names: dict | None = None, order: tuple | None = None, keep: int = 6) -> str:
    """Balkjes met aantal en aandeel; gesorteerd op aantal, of in een vaste volgorde."""
    counts = {k: int(v) for k, v in counts.items() if int(v) > 0}
    if not counts:
        return "<p class='empty'>Nog geen gegevens.</p>"
    items = [(k, counts[k]) for k in order if k in counts] if order else sorted(counts.items(), key=lambda kv: -kv[1])
    if not order and len(items) > keep:
        rest = sum(v for _, v in items[keep - 1:])
        items = items[:keep - 1] + [("other", rest)]
    total = sum(counts.values())
    most = max(v for _, v in items)
    rows = []
    for key, value in items:
        colour = (colours or {}).get(key, BLUE)
        label = (names or {}).get(key) or LABELS.get(key, key)
        rows.append(f"<span class='l' title='{html.escape(label)}'>{html.escape(label)}</span>"
                    f"<span class='t'><i style='width:{100 * value / most:.1f}%;background:{colour}'></i></span>"
                    f"<span class='n'>{num(value)}</span><span class='p'>{pct(value, total)}</span>")
    return "<div class='rank'>" + "".join(rows) + "</div>"


def card(title: str, body: str, note: str = "") -> str:
    note_html = f"<p class='note'>{note}</p>" if note else "<div style='height:12px'></div>"
    return f"<div class='card'><h2>{html.escape(title)}</h2>{note_html}{body}</div>"


def sum_days(source: dict, days: list) -> dict:
    out: dict = {}
    for d in days:
        for k, v in source.get(d, {}).items():
            if isinstance(v, (int, float)):
                out[k] = out.get(k, 0) + v
    return out


def agent_totals(agents: dict, days: list, group: str) -> dict:
    out: dict = {}
    for d in days:
        for k, v in agents.get(d, {}).get(group, {}).items():
            if k != "bot":
                out[k] = out.get(k, 0) + int(v)
    return out


def delta(now: float, before: float | None, words: str, more_is_better: bool = True) -> str:
    if before is None:
        return "<div class='d'>&nbsp;</div>"
    if before == 0:
        return f"<div class='d'>{words}: 0</div>" if now == 0 else f"<div class='d'><span class='{'up' if more_is_better else 'down'}'>▲ nieuw</span> · {words}: 0</div>"
    change = round(100 * (now - before) / before)
    if change == 0:
        return f"<div class='d'>= gelijk aan {words}</div>"
    good = (change > 0) == more_is_better
    return f"<div class='d'><span class='{'up' if good else 'down'}'>{'▲' if change > 0 else '▼'} {abs(change)}%</span> t.o.v. {words}</div>"


def page(title: str, body: str, script: bool = False) -> str:
    return f"""<!doctype html><html lang="nl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><link rel="icon" href="/favicon.ico" sizes="48x48"><link rel="icon" href="/favicon.svg" type="image/svg+xml"><title>{html.escape(title)}</title><style>{STYLE}</style></head><body>{body}
{'<div id="tip" hidden></div><script>' + SCRIPT + '</script>' if script else ''}</body></html>"""


def login_html(message: str = "", form: bool = True) -> str:
    msg = f'<p class="msg">{html.escape(message)}</p>' if message else ""
    login = ('<form method="post" action="/admin"><input type="password" name="password" placeholder="Wachtwoord" '
             'autocomplete="current-password" autofocus><button>Inloggen</button></form>') if form else ""
    return page("Schoolvergelijk · beheer", f"""<div class="card login"><h1>Woar stéék ek mijne klêne op schol</h1>
<p class="sub">Statistieken · alleen voor beheer</p>{msg}{login}</div>""")


AUTO_LABELS = {0: "uit", 1: "elke dag", 2: "om de 2 dagen", 3: "om de 3 dagen", 7: "elke week",
               14: "om de 2 weken", 30: "om de 30 dagen"}


def duration(seconds: float) -> str:
    m, s = divmod(int(seconds), 60)
    return f"{m} min {s} s" if m else f"{s} s"


def when(iso: str) -> str:
    try:
        dt = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return "?"
    return f"{day_name(dt.date(), long=dt.year != date.today().year)} {dt:%H:%M}"


def refresh_html(r: dict, site: dict) -> str:
    """Het blok 'Schooldata': nu verversen, automatisch verversen, en wat de laatste keer veranderde."""
    running, runs = r.get("running"), r.get("runs") or []
    last = runs[0] if runs else None
    try:
        gen = day_name(date.fromisoformat(site.get("gegenereerd") or ""), long=True)
    except ValueError:
        gen = "?"
    if last:
        result = (f"<span class='ok'>gelukt</span> in {duration(last.get('duur', 0))}" if last.get("ok")
                  else f"<span class='ko'>mislukt</span>: {html.escape(last.get('melding') or '?')}")
        last_text = f"{when(last.get('start'))} · {html.escape(last.get('reden', ''))} · {result}"
    else:
        last_text = "nog niet vanaf deze pagina"
    days = r.get("auto_days") or 0
    nxt = r.get("next")
    auto_text = AUTO_LABELS.get(days, f"om de {days} dagen") + (f", om 2 uur 's nachts · volgende keer: {day_name(nxt.date())} om 2:00" if days and nxt else "")
    facts = [("Gegevens van", gen), ("Laatste verversing", last_text), ("Automatisch", auto_text)]
    body = "<div class='facts'>" + "".join(f"<span>{k}</span><div>{v}</div>" for k, v in facts) + "</div>"

    if running:
        started = datetime.fromtimestamp(running["start"])
        lines = "\n".join(r.get("lines") or ["(starten…)"])
        body += (f"<p class='busy'>Bezig sinds {started:%H:%M} ({html.escape(running.get('reden', ''))})… "
                 f"Dit duurt meestal enkele minuten; de pagina volgt vanzelf.</p><pre class='log'>{html.escape(lines)}</pre>"
                 "<script>setTimeout(()=>{if(document.visibilityState==='visible')location.reload()},5000)</script>")

    options = "".join(f"<option value='{d}'{' selected' if d == days else ''}>{t}</option>" for d, t in AUTO_LABELS.items())
    body += f"""<div class="acts">
<form method="post" action="/admin"><input type="hidden" name="actie" value="verversen"><button class="btn main"{' disabled' if running else ''}>Nu verversen</button></form>
<form method="post" action="/admin"><input type="hidden" name="actie" value="planning"><label for="dagen">Automatisch verversen</label>
<select id="dagen" name="dagen">{options}</select><button class="btn">Bewaren</button></form></div>
<p class="note">Haalt opnieuw op wat kan veranderen: studieaanbod, campussen, de lijst met doorlichtingsverslagen en de infomomenten.
De site blijft intussen gewoon werken; de nieuwe gegevens verschijnen pas als alles binnen is. Lukt het niet, dan blijven de vorige staan.</p>"""

    if last and not running:
        if last.get("nieuwer"):
            items = "".join(f"<li>{html.escape(x)}</li>" for x in last["nieuwer"])
            body += (f"<div class='warn'><b>Nieuwer doorlichtingsverslag gevonden</b><ul class='changes'>{items}</ul>"
                     "De scores gebruiken nog het verslag dat in <code>build_data.py</code> gekozen is (<code>verslag=</code>). "
                     "Pas het daar aan en deploy opnieuw om het nieuwe verslag te gebruiken.</div>")
        if last.get("onbereikbaar"):
            n = last["onbereikbaar"]
            body += f"<p class='warn'>{n} bron{'nen waren' if n > 1 else ' was'} niet bereikbaar; daarvoor is de vorige versie gebruikt.</p>"
        if last.get("ok"):
            ch = last.get("wijzigingen") or []
            items = "".join(f"<li>{html.escape(x)}</li>" for x in ch)
            body += (f"<div class='sec'><b>Wat veranderde bij de laatste verversing</b><ul class='changes'>{items}</ul></div>" if ch
                     else "<p class='note' style='margin-top:14px'>Bij de laatste verversing veranderde er niets.</p>")
    if len(runs) > 1:
        rows = "".join(f"<tr><td>{when(x.get('start'))}</td><td>{html.escape(x.get('reden', ''))}</td>"
                       f"<td>{'<span class=ok>gelukt</span>' if x.get('ok') else '<span class=ko>mislukt</span>'}</td>"
                       f"<td class='n'>{duration(x.get('duur', 0))}</td><td class='n'>{len(x.get('wijzigingen') or [])}</td></tr>" for x in runs)
        body += ("<details class='sec'><summary>Eerdere verversingen</summary><div class='scroll'><table><tr><th>Wanneer</th><th>Hoe</th>"
                 f"<th>Resultaat</th><th class='n'>Duur</th><th class='n'>Scholen gewijzigd</th></tr>{rows}</table></div></details>")
    if r.get("log"):
        body += f"<details class='sec'><summary>Verloop van de laatste verversing</summary><pre class='log'>{html.escape(chr(10).join(r['log']))}</pre></details>"
    return card("Schooldata verversen", body)


def stats_html(s: dict, period: str, site: dict, server: dict, refresh: dict | None = None, today: date | None = None) -> str:
    today = today or date.today()
    visitors, visits, bots = s.get("visitors", {}), s.get("visits", {}), s.get("bots", {})
    agents, daily = s.get("agents", {}), s.get("daily", {})

    # -- de getoonde dagen: de gekozen periode, maar nooit vóór de eerste dag met gegevens
    known = [d for d in [*visits, *visitors, *daily] if re.fullmatch(r"\d{4}-\d\d-\d\d", d)]
    first = min([str(s.get("since") or today.isoformat())] + known)
    try:
        first_day = min(date.fromisoformat(first), today)
    except ValueError:
        first_day = today
    if period not in {p for p, _, _ in PERIODS}:
        period = "30"
    length = dict((p, n) for p, n, _ in PERIODS)[period]
    start = first_day if length == 0 else max(first_day, today - timedelta(days=length - 1))
    span = (today - start).days + 1
    days = [(start + timedelta(days=i)).isoformat() for i in range(span)]
    # de vorige periode van dezelfde lengte, om mee te vergelijken: alleen als die volledig gekend is
    prev = [(start - timedelta(days=span - i)).isoformat() for i in range(span)] if length and (start - timedelta(days=span)) >= first_day else None
    words = f"vorige {span} dagen" if prev else ""

    def tot(src: dict, ds: list | None) -> int | None:
        return None if ds is None else sum(int(src.get(d, 0)) for d in ds)

    flat = sum_days(daily, days)
    pflat = sum_days(daily, prev) if prev else None
    f = lambda k, src=None: int((src if src is not None else flat).get(k, 0))  # noqa: E731
    pf = lambda k: None if pflat is None else int(pflat.get(k, 0))  # noqa: E731

    # -- kerncijfers
    n_vis, p_vis = tot(visitors, days), tot(visitors, prev)
    n_views, p_views = tot(visits, days), tot(visits, prev)
    n_fiche = f("page.school")
    n_new, n_cache, n_fail, n_busy = f("route.nieuw"), f("route.cache"), f("route.fout"), f("route.druk")
    errors = n_fail + n_busy + f("api_fout")
    p_errors = None if pflat is None else pf("route.fout") + pf("route.druk") + pf("api_fout")
    today_iso, yesterday_iso = today.isoformat(), (today - timedelta(days=1)).isoformat()
    avg_ms = flat.get("route.ms", 0) / flat["route.ms_n"] if flat.get("route.ms_n") else None
    tiles = [
        ("Bezoekers", n_vis, delta(n_vis, p_vis, words), f"vandaag {num(int(visitors.get(today_iso, 0)))} · gisteren {num(int(visitors.get(yesterday_iso, 0)))}"),
        ("Paginaweergaven", n_views, delta(n_views, p_views, words), f"{num(n_views / n_vis, 1)} per bezoeker" if n_vis else ""),
        ("Vertrekadressen", f("adressen"), delta(f("adressen"), pf("adressen"), words), "verschillende per dag"),
        ("Schoolfiches bekeken", n_fiche, delta(n_fiche, pf("page.school"), words), f"{num(n_fiche / n_vis, 1)} per bezoeker" if n_vis else ""),
        ("Routes berekend", n_new, delta(n_new, pf("route.nieuw"), words), f"+ {num(n_cache)} uit de cache" + (f" · gem. {num(avg_ms / 1000, 1)} s" if avg_ms else "")),
        ("Fouten", errors, delta(errors, p_errors, words, more_is_better=False), f"{num(n_fail)} route mislukt · {num(n_busy)} server druk" if errors else "geen"),
    ]
    kpi_html = "".join(f"<div class='kpi'><div class='k'>{k}</div><div class='v'>{num(v)}</div>{d}<div class='x'>{x or '&nbsp;'}</div></div>" for k, v, d, x in tiles)

    # -- kolommen per dag, of per week bij een lange periode
    weekly = span > 92

    def week(d: str) -> date:
        x = date.fromisoformat(d)
        return x - timedelta(days=x.weekday())

    groups: list = []
    for d in days:
        if weekly and groups and week(groups[-1][0]) == week(d):
            groups[-1].append(d)
        else:
            groups.append([d])
    every = max(1, -(-len(groups) // 8))

    def group_title(g: list) -> str:
        a, b = date.fromisoformat(g[0]), date.fromisoformat(g[-1])
        return day_name(a, True) if len(g) == 1 else f"week van {day_name(a)} tot {day_name(b)}"

    def group_label(g: list) -> str:
        a = date.fromisoformat(g[0])
        return f"{a.day}/{a.month}"

    device_names = {"desktop", "phone", "tablet"}
    visit_cols, route_cols, used_dev, used_routes = [], [], set(), set()
    for g in groups:
        dev = agent_totals(agents, g, "device")
        values = {k: dev.get(k, 0) for k in device_names}
        values["other"] = sum(v for k, v in dev.items() if k not in device_names)
        seen = sum(int(visitors.get(d, 0)) for d in g)
        values["unknown"] = max(0, seen - sum(values.values()))
        used_dev |= {k for k, v in values.items() if v}
        rows = [(LABELS[k], num(values[k]), c) for k, c in DEVICES if values.get(k)]
        gflat = sum_days(daily, g)
        foot = f"{num(sum(int(visits.get(d, 0)) for d in g))} weergaven · {num(int(gflat.get('adressen', 0)))} vertrekadressen · {num(sum(int(bots.get(d, 0)) for d in g))} bots"
        visit_cols.append({"label": group_label(g), "values": values,
                           "tip": tip(group_title(g), rows + [("totaal", num(seen), "")] if len(rows) > 1 else rows or [("bezoekers", "0", "")], foot)})
        rv = {k: int(gflat.get(f"route.{k}", 0)) for k, _ in ROUTES}
        used_routes |= {k for k, v in rv.items() if v}
        rrows = [(LABELS[k], num(rv[k]), c) for k, c in ROUTES if rv[k]]
        rfoot = f"gem. rekentijd {num(gflat['route.ms'] / gflat['route.ms_n'] / 1000, 1)} s" if gflat.get("route.ms_n") else ""
        route_cols.append({"label": group_label(g), "values": rv, "tip": tip(group_title(g), rrows or [("routes", "0", "")], rfoot)})

    unit = "week" if weekly else "dag"
    visit_card = card(f"Bezoekers per {unit}", legend([(LABELS[k], c) for k, c in DEVICES if k in used_dev]) + column_chart(visit_cols, DEVICES, 200, every),
                      "Unieke bezoekers per dag, naar toestel. Bots en linkvoorbeelden (WhatsApp, …) tellen niet mee.")
    route_card = card(f"Fietsroutes per {unit}", legend([(LABELS[k], c) for k, c in ROUTES if k in used_routes]) + column_chart(route_cols, ROUTES, 160, every),
                      "Elke routevraag van een bezoeker. <i>Nieuw berekend</i> ging naar brouter.de; <i>uit de cache</i> stond al op de Pi.")

    # -- wanneer: uur van de dag en dag van de week
    agent_days = [d for d in days if d in agents]
    hours = agent_totals(agents, agent_days, "hour")
    hour_cols = [{"label": f"{h}u" if h % 6 == 0 else "", "values": {"v": int(hours.get(f"{h:02d}", 0))},
                  "tip": tip(f"{h}:00 – {h}:59", [("bezoekers", num(int(hours.get(f'{h:02d}', 0))), BLUE)])} for h in range(24)]
    peak = max(range(24), key=lambda h: int(hours.get(f"{h:02d}", 0))) if hours else None
    hour_note = "Unieke bezoekers per uur (klok van de Pi)." + (f" Drukst rond {peak}:00." if peak is not None and hours.get(f"{peak:02d}") else "")
    per_wd: list = [[] for _ in range(7)]
    for d in days:
        per_wd[date.fromisoformat(d).weekday()].append(int(visitors.get(d, 0)))
    week_cols = []
    for i, vals in enumerate(per_wd):
        avg = sum(vals) / len(vals) if vals else 0
        week_cols.append({"label": WEEKDAYS[i], "values": {"v": avg},
                          "tip": tip(WEEKDAYS_LONG[i], [("bezoekers gemiddeld", num(avg, 1), BLUE)], f"over {len(vals)} {'dag' if len(vals) == 1 else 'dagen'}")})
    when = ("<div class='grid two'>"
            + card("Per uur", column_chart(hour_cols, (("v", BLUE),), 130) if hours else "<p class='empty'>Nog geen gegevens.</p>", hour_note)
            + card("Per weekdag", column_chart(week_cols, (("v", BLUE),), 130), "Gemiddeld aantal unieke bezoekers op die dag.")
            + "</div>")

    # -- wat bekijken ze
    lijsten = site.get("lijsten") or {}
    lijst_counts = {k: f(f"lijst.{k}") for k in lijsten}
    page_counts = {"index": f("page.index"), "school": f("page.school")}
    what_cards = [
        card("Pagina", ranked(page_counts, order=("index", "school")), "Weergaven van het overzicht en van de schoolfiches."),
        card("Lijst op het overzicht", ranked(lijst_counts, names=lijsten, order=tuple(lijsten)), "Met welke lijst het overzicht geopend werd."),
    ]
    for key, titel in lijsten.items():
        counts = {k.split(":", 1)[1]: v for k, v in flat.items() if k.startswith(f"fiche.{key}:")}
        names = {k.split(":", 1)[1]: v for k, v in (site.get("scholen") or {}).items() if k.startswith(f"{key}:")}
        what_cards.append(card(f"Meest bekeken fiches · {titel}", ranked(counts, names=names, keep=10), "Hoe vaak de fiche van een school geopend werd."))
    what = "<div class='grid'>" + "".join(what_cards) + "</div>"

    # -- toestellen (maximaal 90 dagen bewaard)
    device_counts = agent_totals(agents, agent_days, "device")
    shown_dev: dict = {}
    for k, v in device_counts.items():
        key = k if k in device_names else "other"
        shown_dev[key] = shown_dev.get(key, 0) + v
    agent_note = "Unieke bezoekers" + (" van de laatste 90 dagen" if length == 0 or length > 90 else "") + "."
    who = "<div class='grid'>" + "".join([
        card("Toestel", ranked(shown_dev, dict(DEVICES)), agent_note + " iPads tonen zich vaak als Mac."),
        card("Browser", ranked(agent_totals(agents, agent_days, "browser")), agent_note),
        card("Besturingssysteem", ranked(agent_totals(agents, agent_days, "os")), agent_note),
    ]) + "</div>"

    # -- server
    up = int(server.get("uptime", 0))
    up_text = f"{up // 86400} d {up % 86400 // 3600} u" if up >= 86400 else f"{up // 3600} u {up % 3600 // 60} min"
    aantal = site.get("aantal") or {}
    facts = [
        ("Draait sinds", f"{server.get('started', '?')} ({up_text})"),
        ("Routecache", f"{num(server.get('cache_files', 0))} bestanden · {num(server.get('cache_mb', 0), 1)} MB · gewist na {server.get('cache_days', '?')} dagen"),
        ("Scholen", " · ".join(f"{html.escape(lijsten.get(k, k))}: {n}" for k, n in aantal.items()) or "?"),
        ("Komende infomomenten", num(int(site.get("komend") or 0))),
        ("Python", html.escape(platform.python_version())),
    ]
    server_card = card("Server", "<div class='facts'>" + "".join(f"<span>{k}</span><div>{v}</div>" for k, v in facts) + "</div>")

    # -- alle cijfers per dag, nieuwste eerst
    heads = ["Bezoekers", "Weergaven", "Fiches", "Bots", "Adressen", "Routes nieuw", "Uit cache", "Mislukt", "Druk", "Gem. s"]
    table_rows = []
    for d in reversed(days):
        dd = date.fromisoformat(d)
        day = daily.get(d, {})
        avg = (day.get("route.ms", 0) / day["route.ms_n"] / 1000) if day.get("route.ms_n") else 0
        cells = [int(visitors.get(d, 0)), int(visits.get(d, 0)), int(day.get("page.school", 0)), int(bots.get(d, 0)), int(day.get("adressen", 0)),
                 int(day.get("route.nieuw", 0)), int(day.get("route.cache", 0)), int(day.get("route.fout", 0)), int(day.get("route.druk", 0))]
        tds = "".join(f"<td class='n'>{num(c) if c else '·'}</td>" for c in cells) + f"<td class='n'>{num(avg, 1) if avg else '·'}</td>"
        table_rows.append(f"<tr{' class=we' if dd.weekday() >= 5 else ''}><td>{day_name(dd)}</td>{tds}</tr>")
    table_html = ("<div class='card'><details><summary>Alle cijfers per dag</summary><div class='scroll'><table><tr><th>Dag</th>"
                  + "".join(f"<th class='n'>{h}</th>" for h in heads) + "</tr>" + "".join(table_rows) + "</table></div></details></div>")

    nav = "".join(f"<a href='?periode={p}'{' class=on' if p == period else ''}>{t}</a>" for p, _, t in PERIODS)
    shown = f"{day_name(date.fromisoformat(days[0]))} – {day_name(today)}" if span > 1 else day_name(today)
    since_text = f"gegevens sinds {first_day.day} {MONTHS[first_day.month - 1]} {first_day.year}"
    body = f"""<div class="wrap">
<header><div><h1>Woar stéék ek mijne klêne op schol · statistieken</h1><div class="sub">{shown} · {since_text} · bijgewerkt {time.strftime('%H:%M')} · <a href="#schooldata">schooldata verversen</a> · <a href="/index.html">naar de site</a></div></div>
<div class="tools"><nav>{nav}</nav><form method="post" action="/admin" class="out"><input type="hidden" name="actie" value="uitloggen"><button>Uitloggen</button></form></div></header>
<div class="kpis">{kpi_html}</div>
{visit_card}{route_card}
<h3>Wanneer</h3>{when}
<h3>Wat wordt er bekeken</h3>{what}
<h3>Toestellen</h3>{who}
<h3 id="schooldata">Schooldata</h3>{refresh_html(refresh, site) if refresh is not None else ''}
<h3>Server</h3>{server_card}
{table_html}
<footer>Bezoekers worden anoniem geteld: per dag een versleutelde code die de volgende dag niet meer te herkennen is, geen IP-adressen.
Een bezoeker die op twee dagen komt, telt twee keer. Vertrekadressen worden alleen geteld, nooit bewaard. Paginaweergaven = elke keer dat het overzicht of een fiche geladen wordt. De pagina ververst elke minuut.</footer>
</div>"""
    return page("Schoolvergelijk · statistieken", body, script=True)
