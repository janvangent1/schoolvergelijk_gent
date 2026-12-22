"""Verzamelt alle data voor de schoolvergelijking en schrijft web/data.js.

Bronnen:
- Onderwijsaanbod (Vlaams Ministerie van Onderwijs): doorlichtingsverslagen, studieaanbod, campussen, contact
- Onderwijskiezer: infomomenten en opendeurdagen (CLB-gegevens)
- schoolwebsites: infomomenten als Onderwijskiezer nog niets vermeldt
- geo.api.vlaanderen.be: coördinaten van de adressen
- brouter.de (OpenStreetMap): fietsroutes met wegkenmerken per stuk
- Overpass API (OpenStreetMap): straatnamen langs de route

Gebruik:  python build_data.py          (cache in data/cache wordt hergebruikt)
          python build_data.py --fresh  (alles opnieuw downloaden)
Vereist: pdftotext (zit bij Git for Windows: C:/Program Files/Git/mingw64/bin).
"""
import datetime
import html
import json
import math
import os
import re
import shutil
import ssl
import subprocess
import sys
import time
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(ROOT, "data", "cache")
OUT = os.path.join(ROOT, "web", "data.js")
FRESH = "--fresh" in sys.argv
# Sommige onderwijssites sturen een onvolledige certificaatketen mee. Voor het ophalen van de schooldata
# proberen we dan opnieuw zonder controle; launcher.py zet dit uit voor de live aanvragen van bezoekers.
ALLOW_INSECURE_SSL = True

# Er is geen vast vertrekadres: de gebruiker geeft zijn adres in op de pagina en de routes worden dan
# via launcher.py berekend. Voor het filteren van verre vestigingen gebruiken we het centrum van Gent.
CENTRUM = (51.0543, 3.7174)
FIETS_KMU = 14  # rustig fietstempo van een kind, voor de reistijd

# Doorsteek over het terrein van AZ Sint-Lucas (fietsers mogen er door). Voor elke route wordt ook
# een variant via dit punt berekend; die wordt gekozen als de gevoelsafstand korter is.
VIA_PUNTEN = [{"naam": "AZ Sint-Lucas", "lat": 51.06260, "lon": 3.72235}]

API_VERSLAGEN = "https://data-onderwijs.vlaanderen.be/onderwijsaanbod/doorlichtingsverslagenAPI/{}"
API_INSTELLING = "https://data-onderwijs.vlaanderen.be/onderwijsaanbod/instelling?sn={}"
PDF_URL = "https://prod.onderwijsinspectie.cloud/ords/f?p=INSP_PUBLIEK:VERSLAGEN::DOWNLOAD:::P1000_DLSEC_BLOB_ID:{}"
OK_INFO = "https://www.onderwijskiezer.be/v2/secundair/sec_scholen_infomomenten.php?submit=zoeken"
OK_INFO_PAGINA = "https://www.onderwijskiezer.be/v2/secundair/sec_scholen_infomomenten.php"
GEO = "https://geo.api.vlaanderen.be/geolocation/v4/Location?q={}&c=1"
BROUTER = "https://brouter.de/brouter?lonlats={}&profile=trekking&alternativeidx=0&format=geojson"
OVERPASS = ["https://overpass.private.coffee/api/interpreter", "https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter",
            "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]

# ------------------------------------------------------------------ scholenlijsten
# 'campus' = adres waarvoor de fietsroute in de ranking geldt; 'verslag' = id van het recentste doorlichtingsverslag.
LIJSTEN = {
    "stem": {
        "titel": "STEM A-stroom",
        "uitleg": "Scholen met een wiskunde-/wetenschapsaanbod in Gent en omgeving. De meeste hebben uitsluitend A-stroom in de eerste graad; EDUGO De Toren en EDUGO Lochristi hebben ook een B-stroom.",
        "aanbod_label": "STEM-aanbod",
        "fiets_max_km": 20,
        "scholen": [
            dict(id="barbara", naam="Sint-Barbaracollege", nummers=[36962, 126649], campus="Savaanstraat 33, 9000 Gent", net="Katholiek", verslag=27175),
            dict(id="slc", naam="Sint-Lievenscollege (humaniora)", nummers=[127696, 127688], campus="Zilverenberg 1, 9000 Gent", net="Katholiek", verslag=27854),
            dict(id="slcb", naam="Sint-Lievenscollege Business", nummers=[36913], campus="Steendam 27, 9000 Gent", net="Katholiek", verslag=26231),
            dict(id="bavo", naam="Sint-Bavohumaniora", nummers=[36996, 112169], campus="Reep 4, 9000 Gent", net="Katholiek", verslag=28913),
            dict(id="sintjans", naam="Sint-Janscollege", nummers=[115352, 115361], campus="Visitatiestraat 5, 9040 Gent", net="Katholiek", verslag=28163),
            dict(id="dbz", naam="Don Boscocollege Zwijnaarde", nummers=[38604, 112144], campus="Grotesteenweg-Noord 113, 9052 Gent", net="Katholiek", verslag=24707),
            dict(id="einstein", naam="Einstein Atheneum", nummers=[43216], campus="Hofbilkstraat 21, 9940 Evergem", net="GO!", verslag=19202),
            dict(id="mariakerke", naam="GO! atheneum Mariakerke", nummers=[43554], campus="Amand Casier de ter Bekenlaan 26, 9030 Gent", net="GO!", verslag=20960),
            dict(id="wispelberg", naam="Atheneum Wispelberg", nummers=[112102], campus="Wispelbergstraat 2, 9000 Gent", net="Stad Gent", verslag=19820),
            dict(id="voskenslaan", naam="GO! atheneum + middenschool Voskenslaan", nummers=[43273, 44669], campus="Voskenslaan 60, 9000 Gent", net="GO!", verslag=22026, extra=[22010]),
            dict(id="sintpaulus", naam="Sint-Paulusinstituut", nummers=[127531, 127548], campus="Patijntjestraat 45, 9000 Gent", net="Katholiek", verslag=23574),
            dict(id="sfevergem", naam="Sint-Franciscus Evergem", nummers=[36517], campus="Schepenhuisstraat 4, 9940 Evergem", net="Katholiek", verslag=25552),
            dict(id="glorieux", naam="EDUGO campus Glorieux (technisch)", nummers=[110346, 127721], campus="Sint-Jozefstraat 7, 9041 Gent", net="Katholiek", verslag=25696),
            dict(id="dbsp", naam="Don Bosco Sint-Pieters", nummers=[36954, 128025], campus="Koning Albertlaan 70, 9000 Gent", net="Katholiek", verslag=25359,
                 info_urls=["https://www.dbsp.gent/infomomenten"]),
            dict(id="ivg", naam="IVG-School", nummers=[37085, 46871], campus="Nederkouter 112, 9000 Gent", net="Katholiek", verslag=21861),
            dict(id="lucerna", naam="Lucerna College Gent", nummers=[122382, 138263], campus="Ganzendries 149, 9000 Gent", net="Vrij (Lucerna)", verslag=30812),
            dict(id="gentbrugge", naam="GO! atheneum Gentbrugge", nummers=[115394], campus="Ooievaarsnest 3, 9050 Gent", net="GO!", verslag=10944),
            dict(id="nieuwenbosch", naam="Humaniora Nieuwen Bosch", nummers=[37028], campus="Lange Violettestraat 65, 9000 Gent", net="Katholiek", verslag=10895),
            dict(id="jozefieten", naam="College Paters Jozefieten Melle", nummers=[37606], campus="Brusselsesteenweg 459, 9090 Merelbeke-Melle", net="Katholiek", verslag=11203),
            dict(id="depinte", naam="GO! atheneum Erasmus De Pinte", nummers=[127993], campus="Polderdreef 42, 9840 Nazareth-De Pinte", net="GO!", verslag=27644,
                 info_urls=["https://www.erasmusdepinte.be/inschrijven"]),
            dict(id="gertrudis", naam="Sint-Gertrudiscollege Wetteren", nummers=[107599, 118299], campus="Wegvoeringstraat 21, 9230 Wetteren", net="Katholiek", verslag=10727,
                 info_urls=["https://www.sgw.be/eerste-jaar-inschrijven/"]),
            dict(id="leiepoort", naam="Leiepoort campus Sint-Hendrik Deinze", nummers=[107615, 112136], campus="Guido Gezellelaan 105, 9800 Deinze", net="Katholiek", verslag=26779),
            dict(id="toren", naam="EDUGO campus De Toren", nummers=[127704], partner=[127712, 127721],
                 campus="Sint-Jozefstraat 10, 9041 Gent", net="Katholiek", verslag=24724,
                 campussen=["Sint-Jozefstraat 10, 9041 Gent", "Simone Duboisstraat 15, 9041 Gent"]),
            dict(id="lochristi", naam="EDUGO campus Lochristi", nummers=[127704], campus="Dorp-Oost 32, 9080 Lochristi", net="Katholiek", verslag=24724,
                 campussen=["Dorp-Oost 32, 9080 Lochristi"],
                 fiche_extra={"telefoon": "09 355 89 46", "e-mail": "info.lochristi@edugo.be", "website": "www.edugo.be"}),
        ],
    },
    "iw": {
        "titel": "Industriële wetenschappen",
        "uitleg": "Scholen die 'Technologische wetenschappen' aanbieden (de opvolger van 'Industriële wetenschappen' sinds de modernisering), in Gent en omgeving. "
                  "Ook scholen met een B-stroom staan erbij; de kolom 1ste graad toont dat.",
        "aanbod_label": "IW-aanbod",
        "fiets_max_km": 22,
        "scholen": [
            dict(id="iw-slcb", naam="Sint-Lievenscollege Business", nummers=[36913], campus="Gildestraat 17, 9000 Gent", net="Katholiek", verslag=26231),
            dict(id="iw-glorieux", naam="EDUGO campus Glorieux Technisch Instituut", nummers=[110346], partner=[127721], campus="Sint-Jozefstraat 7, 9041 Gent", net="Katholiek", verslag=25696),
            dict(id="iw-viso", naam="VISO – Vrij Instituut voor Secundair Onderwijs", nummers=[36939], campus="Industrieweg 230, 9030 Gent", net="Katholiek", verslag=14398),
            dict(id="iw-merelbeke", naam="GO! atheneum Merelbeke", nummers=[37655], campus="Potaardeberg 59, 9820 Merelbeke-Melle", net="GO!", verslag=21120),
            dict(id="iw-dbti", naam="Don Bosco Technisch Instituut Zwijnaarde", nummers=[38083, 126177], campus="Kortrijksesteenweg 1025, 9051 Gent", net="Katholiek", verslag=10614),
            dict(id="iw-lutgardis", naam="Instituut Sint-Lutgardis Lievegem", nummers=[47209], campus="Dreef 47, 9930 Lievegem", net="Katholiek", verslag=15694,
                 info_urls=["https://www.svsl.be/middenschool/", "https://svsl.be/bovenbouw/"]),
            dict(id="iw-scheppers", naam="Scheppersinstituut Wetteren", nummers=[38381], campus="Cooppallaan 128, 9230 Wetteren", net="Katholiek", verslag=9743,
                 info_urls=["https://www.scheppers-wetteren.be/?page_id=2997", "https://www.scheppers-wetteren.be/?page_id=7311"]),
            dict(id="iw-kompas", naam="GO! atheneum Campus Kompas Wetteren", nummers=[43802], campus="Noordlaan 10, 9230 Wetteren", net="GO!", verslag=28915,
                 info_urls=["https://www.campuskompas.be/secundaironderwijs/"]),
            dict(id="iw-laurens", naam="Sint-Laurens Zelzate", nummers=[105494], campus="Patronagestraat 51, 9060 Zelzate", net="Katholiek", verslag=11140),
            dict(id="iw-vti", naam="VTI Deinze", nummers=[36202], campus="Leon Declercqstraat 1, 9800 Deinze", net="Katholiek", verslag=29255),
            dict(id="iw-emmaus", naam="Emmaüs Aalter", nummers=[127977, 127969], campus="Sint-Gerolflaan 20, 9880 Aalter", net="Katholiek", verslag=28337,
                 info_urls=["https://emmausaaltersecundair.op-weg.be/info-nieuwe-leerling"]),
            dict(id="iw-tandem", naam="GO! atheneum De Tandem Eeklo", nummers=[47944], campus="Eikelstraat 41, 9900 Eeklo", net="GO!", verslag=14935,
                 info_urls=["https://campusdetandem.be/inschrijven"]),
            dict(id="iw-richtpunt", naam="Richtpunt campus Eeklo", nummers=[36467], campus="Roze 131, 9900 Eeklo", net="Provinciaal", verslag=16414,
                 info_urls=["https://richtpunt.be/eeklo/inschrijven/", "https://www.eeklo.be/aanmelden"]),
        ],
    },
}

LEVELS = {"BENEDEN": 1, "BENADERT": 2, "VOLGENS": 3, "OVERSTIJGT": 4}
CRITERIA = [
    "Visie en strategisch beleid", "Organisatiebeleid", "Onderwijskundig beleid",
    "Cyclische evaluatie van de kwaliteit", "Betrouwbare evaluatie van de kwaliteit",
    "Borgen en bijsturen", "Ondersteuning van de teamleden", "Begeleiding volgens het zorgcontinuüm",
    "Leef- en leerklimaat", "Leer- en ontwikkelingsgerichte", "Effectieve feedback",
    "Materiële leef- en leeromgeving", "Afstemming op het gevalideerd doelenkader",
    "Onderwijs en begeleiding op", "Werving en personeelsinzet", "Professionalisering",
    "Aanvangsbegeleiding", "Interne samenwerking", "Positieve en inclusieve cultuur",
    "Leerlingenevaluatie", "Leereffecten", "Rapportering", "Oriëntering", "Personeelsbeleid",
    "Loopbaanbegeleiding", "Duaal leren",
]
CRIT_LABEL = {"Leer- en ontwikkelingsgerichte": "Leer- en ontwikkelingsgerichte didactiek",
              "Onderwijs en begeleiding op": "Onderwijs en begeleiding op maat"}


# ------------------------------------------------------------------ helpers
def log(*a):
    print(*a, flush=True)


def fetch(url, cache_name=None, binary=False, tries=3, data=None):
    path = os.path.join(CACHE, cache_name) if cache_name else None
    if path and os.path.exists(path) and not FRESH:
        with open(path, "rb") as f:
            raw = f.read()
        return raw if binary else raw.decode("utf-8-sig")
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers={"User-Agent": "schoolvergelijk/1.0"})
            try:
                raw = urllib.request.urlopen(req, timeout=90).read()
            except Exception as e:
                if not ALLOW_INSECURE_SSL or ("CERTIFICATE" not in str(e) and not isinstance(e, ssl.SSLError)):
                    raise
                raw = urllib.request.urlopen(req, timeout=90, context=ssl._create_unverified_context()).read()
            break
        except Exception:
            if attempt == tries - 1:
                raise
            time.sleep(3 + attempt * 5)
    if path:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(raw)
    time.sleep(0.4)
    return raw if binary else raw.decode("utf-8-sig")


def slug(s):
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


def pdftotext_bin():
    exe = shutil.which("pdftotext")
    if exe:
        return exe
    for p in [r"C:\Program Files\Git\mingw64\bin\pdftotext.exe", r"C:\Program Files\Git\usr\bin\pdftotext.exe"]:
        if os.path.exists(p):
            return p
    sys.exit("pdftotext niet gevonden (installeer Git for Windows of poppler).")


def geocode(query):
    js = json.loads(fetch(GEO.format(urllib.parse.quote(query)), f"geo/{slug(query)}.json"))
    loc = js["LocationResult"][0]["Location"]
    return round(loc["Lat_WGS84"], 6), round(loc["Lon_WGS84"], 6)


def haversine(lat1, lon1, lat2, lon2):
    r = 6371000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


# ------------------------------------------------------------------ verslagen
def norm_criterion(raw):
    best = None
    for c in CRITERIA:
        i = raw.find(c)
        if i >= 0 and (best is None or i > best[0]):
            best = (i, c)
    return CRIT_LABEL.get(best[1], best[1]) if best else None


BULLETS = "[\uf0a1\uf0b7\uf0a7•]"
PAGE_FOOT = re.compile(r"\n?[^\n]*Doorlichting schooljaar[^\n]*\n[^\n]*\n|\n\s*\d+/\d+\s*\n")


def parse_report(text):
    t = text
    info = {}
    m = re.search(r"Start- en einddatum doorlichting\s+(\S+)\s*-\s*(\S+)", t)
    if m:
        info["periode"] = [m.group(1), m.group(2)]
        info["datum"] = m.group(2)
    else:
        m = re.search(r"doorlichtingsbezoek\s+(\d\d-\d\d-\d{4})", t) or re.search(r"(\d\d[-/]\d\d[-/]20\d\d)", t)
        info["datum"] = m.group(1).replace("-", "/") if m else None
        info["periode"] = None
    m = re.search(r"(ONGUNSTIG ADVIES|GUNSTIG ADVIES)([^.]*)", t)
    raw = re.sub(r"\s+", " ", (m.group(1) + m.group(2))) if m else ""
    info["advies"] = ("ongunstig" if raw.startswith("ONGUNSTIG") else
                      "gunstig_met_tekorten" if "engageren" in raw else "gunstig" if raw else None)
    m = re.search(r"(De onderwijsinspectie formuleert over de verdere erkenning[^.]*\.)", t)
    info["advies_tekst"] = clean(m.group(1)) if m else None
    m = re.search(r"Uitspraak over de leerlingenbegeleiding:\s*(\w+)", t)
    info["leerlingenbegeleiding"] = m.group(1).capitalize() if m else None
    m = re.search(r"Uitspraak over het gelijkeonderwijskansenbeleid:\s*([^\n]+)", t)
    info["gok"] = m.group(1).strip().rstrip(".") if m else None
    m = re.search(r"eenheid omvat[^\n]*scholen:\s*\n(.*?)\n\s*\n", t, re.S)
    info["scope"] = [clean(x) for x in re.findall(r"[^\n\uf0b7\uf0a1•]+\(\d+\)", m.group(1))] if m else []
    m = re.search(r"\n\s*\d+\s+Addendum\s*\n(.*?)(?:\Z)", t, re.S)
    info["addendum"] = clean(PAGE_FOOT.sub("\n", m.group(1))) if m else None

    # regelgeving (hoofdstuk 5)
    inbreuken = []
    m = re.search(r"\n\s*5\s+Respecteert de school de regelgeving\?\s*\n(.*?)\n\s*6\s+Samenvatting", t, re.S)
    if m:
        body = PAGE_FOOT.sub("\n", m.group(1))
        for item in re.split(BULLETS, body)[1:]:
            first = re.split(r"\n\s*-\s", item)[0]
            first = clean(first)
            if len(first) > 8:
                inbreuken.append(first)
        if not inbreuken and "respecteert" in body.lower():
            info["regelgeving_ok"] = True
    info["inbreuken"] = inbreuken

    # beoordelingen + tekst (hoofdstuk 3 en 4)
    toc = {}
    for mm in re.finditer(r"^\s*(4\.\d+)\s+(.+?)\s*-{3,}\s*\d+\s*$", t, re.M):
        toc.setdefault(mm.group(1), mm.group(2).strip())
    blocks, sec, cur, started = [], None, None, False

    def new_block():
        return {"sectie": sec, "name": [], "up": [], "body": [], "score": None}

    for ln in t.split("\n"):
        s = ln.rstrip()
        if re.match(r"^\s*(Doorlichting schooljaar|so - )|^\s*\d+/\d+\s*$", s):
            continue
        m = re.match(r"^\s*(\d)\s{1,3}([A-Z][^-]{5,})$", s)
        if m and "-----" not in s:
            num = int(m.group(1))
            if num in (3, 4):
                started = True
                sec = "Kwaliteitsontwikkeling" if num == 3 else m.group(2).strip()
                cur = new_block()
                blocks.append(cur)
                continue
            if started and num >= 5:
                break
        if not started:
            continue
        m = re.match(r"^\s*(\d\.\d+)\s+(.+)$", s)
        if m and "-----" not in s:
            sec = toc.get(m.group(1), m.group(2).strip())
            cur = new_block()
            blocks.append(cur)
            continue
        if not s.strip():
            continue
        lead = len(s) - len(s.lstrip())
        if lead >= 28:
            cur["body"].append(s.strip())
            continue
        parts = re.split(r"\s{2,}", s.strip(), maxsplit=1)
        left, right = parts[0], (parts[1] if len(parts) > 1 else "")
        if re.fullmatch(r"[A-Z ]+", left) and re.search(r"VERWACHTING|BENEDEN|BENADERT|VOLGENS|OVERSTIJGT", left):
            cur["up"].append(left)
            joined = " ".join(cur["up"])
            if "VERWACHTING" in joined:
                cur["score"] = next((v for k, v in LEVELS.items() if k in joined), None)
        else:
            if cur["score"] is not None or (cur["body"] and not cur["name"]) or cur["sectie"] != sec:
                cur = new_block()
                blocks.append(cur)
            cur["name"].append(left)
        if right:
            cur["body"].append(right)

    ratings = []
    for b in blocks:
        if b["score"] is None:
            continue
        crit = norm_criterion(" ".join(b["name"]))
        if not crit:
            continue
        sect = b["sectie"]
        if sect and sect.startswith("De begeleidingsprincipes"):
            sect = "Begeleidingsprincipes"
        ratings.append({"sectie": sect, "criterium": crit, "score": b["score"],
                        "tekst": re.sub(r"\s+", " ", " ".join(b["body"])).strip()})
    info["ratings"] = ratings

    m = re.search(r"aanbevelingen met het oog[^\n]*\n(.*?)(?:\n\s*8\s|\Z)", t, re.S)
    aanb = []
    if m:
        body = PAGE_FOOT.sub("\n", m.group(1))
        for item in re.split(BULLETS, body)[1:]:
            item = re.sub(r"\s+", " ", item).strip()
            item = re.sub(r"\s*Doorlichting schooljaar.*$", "", item)
            item = re.sub(r"\s*\d+/\d+\s*$", "", item).rstrip(".") + "."
            if len(item) > 15:
                aanb.append(item.replace("..", "."))
    info["aanbevelingen"] = aanb[:10]
    return info


def report_meta(nummers):
    out = {}
    for n in nummers:
        js = json.loads(fetch(API_VERSLAGEN.format(n), f"verslagen/{n}.json"))
        if isinstance(js, str):
            js = json.loads(js)
        for sj in js["rapportenlijst"][0]["schooljaren"]:
            for r in sj["rapporten"]:
                out[r["id"]] = {"schooljaar": sj["schooljaar"], "titel": r["rapporttitel"], "id": r["id"]}
    return out


def load_report(rid, meta):
    pdf = os.path.join(CACHE, "pdf", f"{rid}.pdf")
    if not os.path.exists(pdf) or FRESH:
        fetch(PDF_URL.format(rid), f"pdf/{rid}.pdf", binary=True)
    txt = pdf[:-4] + ".txt"
    if not os.path.exists(txt) or FRESH:
        subprocess.run([pdftotext_bin(), "-layout", "-enc", "UTF-8", pdf, txt], check=True)
    with open(txt, encoding="utf-8", errors="replace") as f:
        rep = parse_report(f.read())
    m = meta.get(rid, {})
    rep.update({"id": rid, "schooljaar": m.get("schooljaar"), "type": m.get("titel"), "url": PDF_URL.format(rid)})
    return rep


# ------------------------------------------------------------------ instellingsfiche + aanbod
def parse_instelling(n):
    h = fetch(API_INSTELLING.format(n), f"instelling/{n}.html")
    fiche = {}
    for lab, val in re.findall(r'class="fichelabel">([^<]*)</div><div class="fichedata">(.*?)</div></div>', h, re.S):
        fiche[lab.strip()] = clean(val.replace("<br>", ", "))
    vest = []
    for part in re.split(r'<div class="panel-heading">', h)[1:]:
        mh = re.match(r"<span>([^<]*)</span>(?:<span[^>]*>([^<]*)</span>)?", part)
        if not mh or "zonder geregistreerde" in mh.group(1):
            continue
        body = part.split('<div class="panel panel-primary">')[0]
        groepen, cur, domein = [], None, None
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", body, re.S):
            cells = re.findall(r'<td[^>]*class="([^"]*)"[^>]*>(.*?)</td>', tr, re.S)
            if not cells:
                continue
            cls0, txt0 = cells[0][0], clean(cells[0][1])
            if "gekleurdetabelrij" in cls0:
                cur = {"titel": txt0, "kolommen": [clean(c[1]) for c in cells[1:]], "rijen": []}
                groepen.append(cur)
                domein = None
            elif "V41-vet" in cls0:
                domein = txt0
            elif "bulletsintabel" in cls0 and cur is not None:
                cur["rijen"].append({"domein": domein, "richting": txt0, "waarden": [clean(c[1]) for c in cells[1:]]})
        vest.append({"adres": mh.group(1).strip(), "vestigingsnr": (mh.group(2) or "").replace("vestigingsnummer:", "").strip(),
                     "schoolnummer": n, "groepen": groepen})
    return fiche, vest


def stem_profiel(items):
    s = {i.lower() for i in items}
    score, tags = 0, []
    def has(x):
        return x.lower() in s
    if has("Wetenschappen-Wiskunde"):
        score += 40; tags.append("Wetenschappen-Wiskunde")
    for r in ["Latijn-Wiskunde", "Grieks-Wiskunde", "Economie-Wiskunde"]:
        if has(r):
            score += 7; tags.append(r)
    for r in ["Latijn-Wetenschappen", "Moderne talen-Wetenschappen"]:
        if has(r):
            score += 4; tags.append(r)
    if has("Natuurwetenschappen"):
        score += 10; tags.append("Natuurwetenschappen (2e graad)")
    if has("2A Stem-wetenschappen (meer conceptueel)"):
        score += 12; tags.append("2A STEM-wetenschappen")
    for i in sorted(items):
        if re.search(r"Biotechnologische STEM|Biotechnologische & chem|Informatica- & communicatie|Technologische wetenschappen|Industri", i):
            score += 6; tags.append(i)
    if has("2A Stem-technieken (toepassingsgericht)"):
        score += 4; tags.append("2A STEM-technieken")
    return min(100, score), tags


IW_REL = re.compile(r"Elektromechanische technieken|Technicus industri|Industri.le ICT|Elektrotechnieken|Mechanische technieken|"
                    r"Informatica- & communicatie|Biotechnologische STEM|Biotechnologische & chem|Bouwwetenschappen|Bouw- en hout", re.I)


def iw_profiel(items):
    s = {i.lower() for i in items}
    score, tags = 0, []
    if "technologische wetenschappen" in s:
        score += 60; tags.append("Technologische wetenschappen")
    if "2a stem-wetenschappen (meer conceptueel)" in s:
        score += 10; tags.append("2A STEM-wetenschappen")
    if "2a stem-technieken (toepassingsgericht)" in s:
        score += 8; tags.append("2A STEM-technieken")
    for i in sorted(items):
        if IW_REL.search(i):
            score += 5; tags.append(i)
    return min(100, score), tags


# ------------------------------------------------------------------ infomomenten / opendeurdagen
OK_SKIP = re.compile(r"\b(cdo|duaal|kunstsecundair)\b", re.I)
MAAND = {
    "januari": 1, "februari": 2, "maart": 3, "april": 4, "mei": 5, "juni": 6,
    "juli": 7, "augustus": 8, "september": 9, "oktober": 10, "november": 11, "december": 12,
}
MAAND_RE = "|".join(MAAND)
BEZOEK_WOORD = re.compile(
    r"opendeurdagen|opendeurdag|openschooldag|openklasdag|open dag|infomomenten|infomoment|"
    r"infoavond|infodag|infomiddag|tandemdagen|tandemdag|kennismakingsnamiddag|kennismaking|"
    r"leerfestival|opendeur|infosessie|infobeurs",
    re.I,
)
SKIP_WOORD = re.compile(r"aanmeld|inschrijvingsdag|volzet|oudercontact|doedagen|doedag|zomervakantie", re.I)


def addr_key(adres):
    a = (adres or "").lower()
    m = re.search(r"([a-zà-ÿ0-9'’.\- ]+?)\s+(\d+\s*[a-z]?)", a)
    pc = re.search(r"\b(\d{4})\b", a)
    if not m:
        return None
    street = re.sub(r"[^a-z0-9]", "", m.group(1))
    nr = re.sub(r"\s+", "", m.group(2))
    return f"{street}|{nr}|{pc.group(1) if pc else ''}"


def html_text(raw):
    raw = re.sub(r"(?is)<script[^>]*>.*?</script>", " ", raw)
    raw = re.sub(r"(?is)<style[^>]*>.*?</style>", " ", raw)
    raw = re.sub(r"(?i)<br\s*/?>", "\n", raw)
    raw = re.sub(r"(?i)</(p|div|li|h[1-6]|tr)>", "\n", raw)
    raw = re.sub(r"<[^>]+>", " ", raw)
    return html.unescape(raw)


def start_uur(tijd):
    m = re.match(r"(\d{1,2})", tijd or "")
    return int(m.group(1)) if m else None


def soort_uit_tijd(tijd, tekst=""):
    t = f"{tijd} {tekst}".lower()
    if re.search(r"opendeurdag|openschooldag|openklasdag|open dag|tandemdag|opendeur|ganse dag", t):
        return "opendeurdag"
    uur = start_uur(tijd)
    if (tijd or "").strip().lower() == "avond" or "infoavond" in t or (uur is not None and uur >= 17):
        return "infoavond"
    if tijd and ("-" in tijd or "–" in tijd) and uur is not None and uur < 17:
        return "opendeurdag"
    return "infomoment"


def parse_ok_infomomenten(raw):
    out = []
    for p in re.split(r'<span class="vet">', raw)[1:]:
        naam = html.unescape(p.split("</span>", 1)[0]).strip()
        hm = re.search(r"</span>,\s*([^<]+?)\s+-\s+", p)
        adres = html.unescape(hm.group(1)).strip() if hm else ""
        events = []
        for em in re.finditer(r'<td width="100">(\d\d)-(\d\d)-(\d{4}):</td>\s*<td>(.*?)</td>', p, re.S):
            tijd = html.unescape(re.sub(r"<a\b.*", "", em.group(4), flags=re.S))
            tijd = " ".join(re.sub("<[^>]+>", " ", tijd).split())
            tijd = re.sub(r"^Infomoment\s*", "", tijd).strip(" ()")
            events.append({
                "datum": f"{em.group(3)}-{em.group(2)}-{em.group(1)}",
                "tijd": tijd,
                "soort": soort_uit_tijd(tijd),
                "plaats": adres,
                "bron": "Onderwijskiezer",
            })
        out.append({"naam": naam, "adres": adres, "events": events, "skip": bool(OK_SKIP.search(naam))})
    return out


def load_ok_infomomenten():
    data = urllib.parse.urlencode({"niv": "so", "prov": "4", "arron": "", "gemeente": ""}).encode()
    try:
        raw = fetch(OK_INFO, "ok/infomomenten_ovl.html", data=data)
    except Exception as e:
        log("   ! Onderwijskiezer infomomenten niet beschikbaar:", e)
        return []
    lijst = parse_ok_infomomenten(raw)
    log(f"Onderwijskiezer: {len(lijst)} vestigingen, {sum(len(x['events']) for x in lijst)} infomomenten")
    return lijst


def infer_year(day, month, year, vandaag):
    if year:
        return year
    try:
        d = datetime.date(vandaag.year, month, day)
    except ValueError:
        return None
    if d < vandaag - datetime.timedelta(days=120):
        return vandaag.year + 1
    return vandaag.year


def vind_datums(text, vandaag):
    found = []
    for m in re.finditer(rf"\b(\d{{1,2}})\s+en\s+(\d{{1,2}})\s+({MAAND_RE})(?:\s+(20\d{{2}}))?", text, re.I):
        month = MAAND[m.group(3).lower()]
        year = infer_year(int(m.group(1)), month, int(m.group(4)) if m.group(4) else None, vandaag)
        if not year:
            continue
        for day in (int(m.group(1)), int(m.group(2))):
            try:
                found.append((datetime.date(year, month, day), m.start(), m.end()))
            except ValueError:
                pass
    expliciet = {(d.day, d.month) for d, _, _ in found}
    for m in re.finditer(rf"\b(\d{{1,2}})\s+({MAAND_RE})(?:\s+(20\d{{2}}))?", text, re.I):
        month = MAAND[m.group(2).lower()]
        day = int(m.group(1))
        year_raw = int(m.group(3)) if m.group(3) else None
        if year_raw is None and (day, month) in expliciet:
            continue
        year = infer_year(day, month, year_raw, vandaag)
        if not year:
            continue
        try:
            found.append((datetime.date(year, month, day), m.start(), m.end()))
        except ValueError:
            pass
        if year_raw:
            expliciet.add((day, month))
    for m in re.finditer(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](20\d{2})\b", text):
        try:
            found.append((datetime.date(int(m.group(3)), int(m.group(2)), int(m.group(1))), m.start(), m.end()))
        except ValueError:
            pass
    uniq, seen = [], set()
    for item in found:
        if item[0] not in seen:
            seen.add(item[0])
            uniq.append(item)
    return uniq


def norm_tijd(t):
    t = t.lower().replace("tot", "-")
    t = re.sub(r"(\d{1,2})u(\d{2})", r"\1.\2", t)
    t = re.sub(r"(\d{1,2})u\b", r"\1.00", t)
    t = t.replace("uur", "").replace("  ", " ")
    return " ".join(t.split()) + (" uur" if re.search(r"\d", t) else "")


def tijd_uit_context(ctx):
    m = re.search(
        r"(\d{1,2}(?:[.:u]\d{2})?\s*(?:uur|u)?\s*(?:[-–]|tot)\s*\d{1,2}(?:[.:u]\d{2})?\s*(?:uur|u)?)",
        ctx,
        re.I,
    )
    if m and re.search(r"\d", m.group(1)) and not re.search(r"20\d{2}", m.group(1)) and re.search(r"uur|u\b|:|\.", m.group(1), re.I):
        return norm_tijd(m.group(1))
    m = re.search(r"\b(\d{1,2}(?:[.:u]\d{2})\s*(?:uur|u)?)", ctx, re.I)
    if m:
        return norm_tijd(m.group(1))
    m = re.search(r"van\s+(\d{1,2})\s+tot\s+(\d{1,2})\s*uur", ctx, re.I)
    if m:
        return f"{m.group(1)}.00 uur - {m.group(2)}.00 uur"
    return ""


def dichtstbij(regex, ctx, pos):
    best = 999
    for m in regex.finditer(ctx):
        best = min(best, min(abs(m.start() - pos), abs(m.end() - pos)))
    return best


def parse_bezoek_tekst(text, plaats, bron, vandaag):
    text = " ".join(text.split())
    events = []
    for d, start, end in vind_datums(text, vandaag):
        a, b = max(0, start - 100), min(len(text), end + 100)
        ctx = text[a:b]
        pos = start - a
        bezoek_d, bezoek_m = dichtstbij(BEZOEK_WOORD, ctx, pos), None
        if bezoek_d > 130 and not re.search(r"op afspraak bezoeken", ctx, re.I):
            continue
        if dichtstbij(SKIP_WOORD, ctx, pos) < bezoek_d:
            continue
        local = text[max(0, start - 40) : min(len(text), end + 50)]
        if re.search(r"vanaf.{0,20}inschrijven|tot en met", local, re.I):
            continue
        if re.search(r"aanmeld", local, re.I) and not BEZOEK_WOORD.search(local):
            continue
        tijd = tijd_uit_context(local) or tijd_uit_context(ctx)
        na_datum = text[start : min(len(text), end + 36)]
        if re.search(r"\bdigitaal\b", na_datum, re.I):
            tijd = "digitaal"
        elif re.search(r"op afspraak", local, re.I):
            tijd = "op afspraak"
        kw = None
        na = text[end : min(len(text), end + 28)]
        m_na = BEZOEK_WOORD.search(na)
        if m_na:
            kw = m_na.group(0)
        else:
            best = 999
            for m in BEZOEK_WOORD.finditer(ctx):
                dist = min(abs(m.start() - pos), abs(m.end() - pos))
                if dist < best:
                    best, kw = dist, m.group(0)
        events.append({
            "datum": d.isoformat(),
            "tijd": tijd,
            "soort": soort_uit_tijd(tijd, kw or local),
            "plaats": plaats,
            "bron": bron,
        })
    return events


def scrape_school_infomomenten(school, meta, vandaag):
    urls = list(meta.get("info_urls") or [])
    if not urls:
        web = ((school.get("fiche") or {}).get("website") or "").strip()
        if web:
            urls.append(web if web.startswith("http") else "https://" + web)
    gezien, events = set(), []
    for url in urls:
        if url in gezien:
            continue
        gezien.add(url)
        try:
            raw = fetch(url, f"ok/web_{slug(url)}.html")
        except Exception as e:
            log(f"   . infomomenten {url}: {e}")
            continue
        text = html_text(raw)
        if "eeklo.be/aanmelden" in url:
            m = re.search(r"Richtpunt Campus Eeklo:.{0,180}", text, re.I | re.S)
            text = m.group(0) if m else ""
        events += parse_bezoek_tekst(text, school["adres"], url, vandaag)
    return events


def unieke_momenten(events):
    per = {}
    for e in events:
        key = (e["datum"], e.get("plaats") or "")
        old = per.get(key)
        if not old or (e.get("tijd") and not old.get("tijd")) or (e["soort"] == "opendeurdag" and old["soort"] != "opendeurdag"):
            per[key] = e
        elif old and e.get("bron") == "Onderwijskiezer":
            per[key] = e
    return [per[k] for k in sorted(per, key=lambda x: (x[0], x[1]))]


def koppel_infomomenten(school, meta, ok_lijst, vandaag):
    keys = {addr_key(c["adres"]) for c in school.get("campussen") or []}
    keys.add(addr_key(school["adres"]))
    keys.discard(None)
    momenten = []
    for ok in ok_lijst:
        if ok["skip"]:
            continue
        if addr_key(ok["adres"]) in keys:
            momenten += ok["events"]
    if not any(m["datum"] >= vandaag.isoformat() for m in momenten):
        extra = scrape_school_infomomenten(school, meta, vandaag)
        if extra:
            log(f"   infomomenten via schoolwebsite: {len(extra)}")
        momenten += extra
    vanaf = (vandaag - datetime.timedelta(days=150)).isoformat()
    school["infomomenten"] = [m for m in unieke_momenten(momenten) if m["datum"] >= vanaf]
    school["infomomenten_url"] = OK_INFO_PAGINA
    n_up = sum(1 for m in school["infomomenten"] if m["datum"] >= vandaag.isoformat())
    log(f"   infomomenten {len(school['infomomenten'])} ({n_up} komend)")


# ------------------------------------------------------------------ fietsroutes
CATS = ["afgescheiden", "rustig", "gemengd", "slecht"]
PENALTY = {"afgescheiden": 0.0, "rustig": 0.3, "gemengd": 1.0, "slecht": 2.0}  # gevoelsafstand = m × (1 + penalty)
KAS_PENALTY = 0.2


def classify(tagstr):
    t = dict(kv.split("=", 1) for kv in tagstr.split() if "=" in kv)
    hw = t.get("highway", "")
    # in België rijd je rechts: met de wegrichting mee telt de rechterkant, tegen de richting in de linkerkant
    side = "cycleway:left" if t.get("reversedirection") == "yes" else "cycleway:right"
    keys = ["cycleway", "cycleway:both", side]
    if t.get("oneway") == "yes":
        keys += ["cycleway:left", "cycleway:right"]
    track = any(t.get(k) in ("track", "separate", "opposite_track") for k in keys)
    lane = any(t.get(k) in ("lane", "opposite_lane") for k in keys)
    if hw in ("cycleway", "path", "footway", "pedestrian", "bridleway", "steps", "track") or track:
        return "afgescheiden"
    if t.get("cyclestreet") == "yes" or t.get("bicycle_road") == "yes":
        return "rustig"
    car_limited = any(t.get(k) in ("no", "private", "permit", "destination", "delivery") for k in ("motor_vehicle", "vehicle", "motorcar", "access"))
    if hw in ("residential", "living_street", "service", "unclassified", "road", "") or car_limited:
        return "rustig"
    if hw in ("tertiary", "tertiary_link"):
        return "gemengd"
    if hw in ("secondary", "secondary_link"):
        return "gemengd" if lane else "slecht"
    if hw in ("primary", "primary_link", "trunk", "trunk_link"):
        return "slecht"
    return "rustig"


def is_kassei(tagstr):
    return bool(re.search(r"surface=(sett|cobblestone|unhewn_cobblestone|gravel|unpaved|dirt|ground|grass)", tagstr))


def brouter(points, key):
    lonlats = "|".join(f"{p[1]},{p[0]}" for p in points)
    return json.loads(fetch(BROUTER.format(lonlats), f"route2/{key}.json"))


def analyse_route(js, key):
    feat = js["features"][0]
    msgs = feat["properties"]["messages"]
    head, rows = msgs[0], msgs[1:]
    il, ib, it, inode = head.index("Longitude"), head.index("Latitude"), head.index("WayTags"), head.index("NodeTags")
    mpts = [((int(r[il]), int(r[ib])), r[it], r[inode]) for r in rows]
    coords = feat["geometry"]["coordinates"]
    segs, mi = [], 0
    for k in range(1, len(coords)):
        lon, lat = coords[k][0], coords[k][1]
        tags = mpts[mi][1] if mi < len(mpts) else mpts[-1][1]
        p0 = coords[k - 1]
        segs.append({"a": [round(p0[1], 6), round(p0[0], 6)], "b": [round(lat, 6), round(lon, 6)], "cat": classify(tags),
                     "m": haversine(p0[1], p0[0], lat, lon), "kas": is_kassei(tags)})
        kp = (round(lon * 1e6), round(lat * 1e6))
        if mi < len(mpts) and abs(kp[0] - mpts[mi][0][0]) <= 1 and abs(kp[1] - mpts[mi][0][1]) <= 1:
            mi += 1
    if mi < len(mpts) - 1:
        log(f"   ! route {key}: slechts {mi}/{len(mpts)} wegstukken gekoppeld")
    nodes = " ".join(r[2] for r in mpts)
    tot = sum(s["m"] for s in segs) or 1
    per = {c: sum(s["m"] for s in segs if s["cat"] == c) for c in CATS}
    kas = sum(s["m"] for s in segs if s["kas"])
    eff = sum(per[c] * (1 + PENALTY[c]) for c in CATS) + kas * KAS_PENALTY
    return {"segs": segs, "tot": tot, "per": per, "kas": kas, "eff": eff,
            "lichten": nodes.count("highway=traffic_signals"),
            "oversteken": len(re.findall(r"highway=crossing", nodes))}


def overpass_names(segs, key):
    """Straatnamen per segment via Overpass (way around de route). Faalt stil."""
    pts = [s["a"] for s in segs] + [segs[-1]["b"]]
    step = max(1, len(pts) // 150)
    sample = pts[::step] + [pts[-1]]
    poly = ",".join(f"{p[0]:.6f},{p[1]:.6f}" for p in sample)
    q = f"[out:json][timeout:25];way(around:20,{poly})[highway][name];out tags geom;"
    path = os.path.join(CACHE, "names", f"{key}.json")
    js = None
    if os.path.exists(path) and not FRESH:
        js = json.load(open(path, encoding="utf-8"))
    else:
        deadline = time.time() + 45  # straatnamen zijn bijzaak: nooit lang laten wachten
        for ep in OVERPASS:
            if time.time() > deadline:
                break
            try:
                raw = urllib.request.urlopen(urllib.request.Request(ep, data=urllib.parse.urlencode({"data": q}).encode(),
                                                                    headers={"User-Agent": "schoolvergelijk/1.0"}),
                                             timeout=max(5, min(30, deadline - time.time()))).read()
                js = json.loads(raw)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                json.dump(js, open(path, "w", encoding="utf-8"))
                break
            except Exception as e:
                log(f"   . overpass {ep.split('/')[2]}: {str(e)[:60]}")
    if not js:
        return [None] * len(segs)
    lat0 = math.radians(segs[0]["a"][0])
    kx, ky = 111320 * math.cos(lat0), 110540
    ways = []
    for e in js.get("elements", []):
        g = [(p["lon"] * kx, p["lat"] * ky) for p in e.get("geometry", [])]
        if len(g) >= 2:
            ways.append((e["tags"].get("name"), e["tags"].get("highway"), g))

    def dist_seg(px, py, ax, ay, bx, by):
        dx, dy = bx - ax, by - ay
        L = dx * dx + dy * dy
        u = 0 if L == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / L))
        return math.hypot(px - (ax + u * dx), py - (ay + u * dy))

    out = []
    for s in segs:
        mx = (s["a"][1] + s["b"][1]) / 2 * kx
        my = (s["a"][0] + s["b"][0]) / 2 * ky
        best = (25, None)
        for name, hw, g in ways:
            for i in range(1, len(g)):
                d = dist_seg(mx, my, g[i - 1][0], g[i - 1][1], g[i][0], g[i][1])
                if d < best[0]:
                    best = (d, name)
        out.append(best[1])
    return out


def build_route(start, dest, key, with_names):
    direct = analyse_route(brouter([start, dest], key), key)
    best, via_naam = direct, None
    d0 = haversine(start[0], start[1], dest[0], dest[1])
    for v in VIA_PUNTEN:
        omweg = haversine(start[0], start[1], v["lat"], v["lon"]) + haversine(v["lat"], v["lon"], dest[0], dest[1])
        if omweg > d0 * 1.25 + 300:  # duidelijk een omweg: niet proberen
            continue
        try:
            alt = analyse_route(brouter([start, (v["lat"], v["lon"]), dest], f"{key}__via_{slug(v['naam'])}"), key)
        except Exception as e:
            log(f"   . via {v['naam']} mislukt: {e}")
            continue
        if alt["eff"] < best["eff"] - 20:  # minstens 20 m gevoelsafstand winst
            best, via_naam = alt, v["naam"]
    segs = best["segs"]
    names = overpass_names(segs, key + ("__via" if via_naam else "")) if with_names else [None] * len(segs)

    lines = []
    for s in segs:
        if lines and lines[-1]["cat"] == s["cat"] and lines[-1]["pts"][-1] == s["a"]:
            lines[-1]["pts"].append(s["b"]); lines[-1]["m"] += s["m"]
        else:
            lines.append({"cat": s["cat"], "pts": [s["a"], s["b"]], "m": s["m"]})
    kas_lines = []
    for s in segs:
        if s["kas"]:
            if kas_lines and kas_lines[-1][-1] == s["a"]:
                kas_lines[-1].append(s["b"])
            else:
                kas_lines.append([s["a"], s["b"]])
    # stappen (straatnaam-blokken)
    steps = []
    for s, nm in zip(segs, names):
        if steps and steps[-1]["naam"] == nm:
            st = steps[-1]
        else:
            st = {"naam": nm, "m": 0.0, "cats": {c: 0.0 for c in CATS}, "kas": 0.0, "start": s["a"]}
            steps.append(st)
        st["m"] += s["m"]; st["cats"][s["cat"]] += s["m"]; st["kas"] += s["m"] if s["kas"] else 0
    merged = []
    for st in steps:
        if merged and (st["m"] < 30 or (st["naam"] is None and merged[-1]["naam"] is None)):
            prev = merged[-1]
            prev["m"] += st["m"]; prev["kas"] += st["kas"]
            for c in CATS:
                prev["cats"][c] += st["cats"][c]
        else:
            merged.append(st)
    stappen = [{"naam": st["naam"], "m": round(st["m"]), "kas": round(st["kas"]),
                "cat": max(CATS, key=lambda c: st["cats"][c]),
                "cats": {c: round(v) for c, v in st["cats"].items() if v >= 1}, "start": st["start"]} for st in merged]
    tot = best["tot"]
    w = {"afgescheiden": 1.0, "rustig": 0.75, "gemengd": 0.35, "slecht": 0.0}
    return {
        "km": round(tot / 1000, 2),
        "minuten": round(tot / 1000 / FIETS_KMU * 60),
        "aandeel": {c: round(best["per"][c] / tot * 100, 1) for c in CATS},
        "meter": {c: round(best["per"][c]) for c in CATS},
        "kasseien_m": round(best["kas"]),
        "gevoel_km": round(best["eff"] / 1000, 2),
        "kwaliteit": round(sum(best["per"][c] * w[c] for c in CATS) / tot * 100, 1),
        "langste_slecht_m": round(max([l["m"] for l in lines if l["cat"] == "slecht"] or [0])),
        "verkeerslichten": best["lichten"],
        "oversteken": best["oversteken"],
        "via": via_naam,
        "direct_km": round(direct["tot"] / 1000, 2),
        "lijnen": [{"cat": l["cat"], "m": round(l["m"]), "pts": l["pts"]} for l in lines],
        "kasseien_lijnen": kas_lines,
        "stappen": stappen,
        "namen_geprobeerd": bool(with_names),
    }


# ------------------------------------------------------------------ main
MAX_CAMPUS_M = 25000


def build_school(s, lijst):
    log("-", s["naam"])
    alle_nummers = s["nummers"] + s.get("partner", [])
    meta = report_meta(s["nummers"])
    rep = load_report(s["verslag"], meta)
    extra = [load_report(e, meta) for e in s.get("extra", [])]
    skip = ("BVH", "bewoonbaarheid", "HBO5", "controle")
    historiek = sorted([{"schooljaar": v["schooljaar"], "titel": v["titel"], "url": PDF_URL.format(k), "id": k}
                        for k, v in meta.items() if not any(x in v["titel"] for x in skip)],
                       key=lambda x: (x["schooljaar"], x["id"]), reverse=True)
    fiche, vestigingen = {}, []
    for i, n in enumerate(alle_nummers):
        f, v = parse_instelling(n)
        if i == 0:
            fiche = f
            fiche.update(s.get("fiche_extra") or {})
        for vv in v:
            vv["partner"] = n in s.get("partner", [])
        vestigingen += v
    # vestigingen met hetzelfde adres samenvoegen
    per_adres = {}
    for v in vestigingen:
        if v["adres"] in per_adres:
            per_adres[v["adres"]]["groepen"] += v["groepen"]
            per_adres[v["adres"]]["schoolnummers"].append(v["schoolnummer"])
        else:
            per_adres[v["adres"]] = dict(v, schoolnummers=[v["schoolnummer"]])
    vestigingen = list(per_adres.values())
    # enkel vestigingen in de buurt (sommige scholengroepen hebben vestigingen in heel Vlaanderen)
    dichtbij = []
    for v in vestigingen:
        loc = geocode(v["adres"])
        v["_loc"] = loc
        if v["adres"] == s["campus"] or haversine(CENTRUM[0], CENTRUM[1], loc[0], loc[1]) <= MAX_CAMPUS_M:
            dichtbij.append(v)
        else:
            log(f"   (vestiging {v['adres']} te ver, overgeslagen)")
    vestigingen = dichtbij
    if s.get("campussen"):
        allow = {a.lower() for a in s["campussen"]}
        vestigingen = [v for v in vestigingen if v["adres"].lower() in allow]
    per_adres = {v["adres"]: v for v in vestigingen}
    items = sorted({r["richting"] for v in vestigingen if not v.get("partner") for g in v["groepen"] for r in g["rijen"]})
    items_all = sorted({r["richting"] for v in vestigingen for g in v["groepen"] for r in g["rijen"]})
    score, tags = (stem_profiel if lijst == "stem" else iw_profiel)(items_all)

    campus_adres = s["campus"]
    if campus_adres not in per_adres:
        vestigingen.insert(0, {"adres": campus_adres, "vestigingsnr": "", "schoolnummers": s["nummers"], "groepen": []})
    campussen = []
    for v in vestigingen:
        loc = v.get("_loc") or geocode(v["adres"])
        is_main = v["adres"] == campus_adres
        graden = sorted({g["titel"] for g in v["groepen"]})
        campussen.append({"adres": v["adres"], "lat": loc[0], "lon": loc[1], "hoofd": is_main, "graden": graden,
                          "partner": bool(v.get("partner")), "groepen": v["groepen"],
                          "schoolnummers": v["schoolnummers"]})
        log(f"   campus {v['adres']}")
    campussen.sort(key=lambda c: (not c["hoofd"], haversine(CENTRUM[0], CENTRUM[1], c["lat"], c["lon"])))
    main = campussen[0]
    eerste_graad = "A+B" if "1ste leerjaar B" in items_all and "1ste leerjaar A" in items_all else (
        "A" if "1ste leerjaar A" in items_all else ("B" if "1ste leerjaar B" in items_all else "geen"))
    log(f"   verslag {rep['datum']} {rep['advies']} ratings={len(rep['ratings'])} inbreuken={len(rep['inbreuken'])}")
    return {
        "id": s["id"], "naam": s["naam"], "nummers": s["nummers"], "net": s["net"], "adres": campus_adres,
        "lat": main["lat"], "lon": main["lon"],
        "fiche": {k: fiche.get(k) for k in ("telefoon", "e-mail", "website", "onderwijsnet", "bestuur", "scholengemeenschap", "clb", "leersteuncentrum")},
        "verslag": rep, "extra_verslagen": extra, "historiek": historiek,
        "aanbod": items_all, "aanbod_score": score, "aanbod_richtingen": tags, "eerste_graad": eerste_graad,
        "campussen": campussen,
        "onderwijsaanbod_url": API_INSTELLING.format(s["nummers"][0]),
    }


def main():
    vandaag = datetime.date.today()
    ok_info = load_ok_infomomenten()
    out = {"gegenereerd": time.strftime("%Y-%m-%d"),
           "fiets_kmu": FIETS_KMU, "penalty": PENALTY, "kas_penalty": KAS_PENALTY, "via_punten": VIA_PUNTEN,
           "infomomenten_bron": OK_INFO_PAGINA, "lijsten": {}}
    for key, L in LIJSTEN.items():
        log(f"=== {L['titel']}")
        scholen = []
        for s in L["scholen"]:
            built = build_school(s, key)
            koppel_infomomenten(built, s, ok_info, vandaag)
            scholen.append(built)
        out["lijsten"][key] = {k: L[k] for k in ("titel", "uitleg", "aanbod_label", "fiets_max_km")} | {"scholen": scholen}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("window.SCHOOL_DATA = ")
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
        f.write(";\n")
    log("Geschreven:", OUT, f"({os.path.getsize(OUT) // 1024} kB)")


if __name__ == "__main__":
    main()
