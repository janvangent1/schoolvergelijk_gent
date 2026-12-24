"""Verzamelt alle data voor de schoolvergelijking en schrijft web/data.js.

Bronnen:
- Onderwijsaanbod (Vlaams Ministerie van Onderwijs): doorlichtingsverslagen, studieaanbod, campussen, contact
- Onderwijskiezer: infomomenten en opendeurdagen (CLB-gegevens)
- schoolwebsites: infomomenten als Onderwijskiezer nog niets vermeldt
- geo.api.vlaanderen.be: coördinaten van de adressen
- brouter.de (OpenStreetMap): fietsroutes met wegkenmerken per stuk
- Overpass API (OpenStreetMap): straatnamen langs de route

Gebruik:  python build_data.py            (cache in data/cache wordt hergebruikt)
          python build_data.py --refresh  (verversen: wat kan veranderen opnieuw ophalen, zie REFRESH)
          python build_data.py --fresh    (alles opnieuw downloaden)
Vereist: pdftotext (zit bij Git for Windows: C:/Program Files/Git/mingw64/bin).
Aanbevolen: pypdf (pip install pypdf), om de scores uit de samenvattende tabellen van de verslagen van 2018–2023 te
lezen. Zonder pypdf (de lichte versie, bv. op de Pi) worden die scores overgenomen uit de bestaande web/fiche.
"""
import concurrent.futures
import csv
import datetime
import glob
import html
import io
import json
import math
import os
import re
import shutil
import ssl
import subprocess
import sys
import threading
import time
import unicodedata
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(ROOT, "data", "cache")
OUT = os.path.join(ROOT, "web", "data.js")
FRESH = "--fresh" in sys.argv
# --refresh haalt opnieuw op wat kan veranderen (lijst met verslagen, studieaanbod, campussen, infomomenten),
# maar niet wat vastligt: een verslag-PDF verandert niet meer, een adres verhuist niet. Lukt een download
# niet, dan wordt de vorige versie uit de cache gebruikt, zodat één onbereikbare schoolsite niets breekt.
REFRESH = "--refresh" in sys.argv
STABLE_CACHE = ("pdf/", "geo/")
# Sommige onderwijssites sturen een onvolledige certificaatketen mee. Voor het ophalen van de schooldata
# proberen we dan opnieuw zonder controle; launcher.py zet dit uit voor de live aanvragen van bezoekers.
ALLOW_INSECURE_SSL = True

# Er is geen vast vertrekadres: de gebruiker geeft zijn adres in op de pagina en de routes worden dan
# via launcher.py berekend.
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
# Routeservers, in volgorde. Met SCHOOLVERGELIJK_BROUTER (bv. http://127.0.0.1:17777/brouter, een eigen BRouter
# op de Pi) komt die eerst; brouter.de blijft de reserve als de eigen server niet antwoordt.
BROUTER_PUBLIC = "https://brouter.de/brouter"
BROUTER_URLS = [u.strip().rstrip("/") for u in os.environ.get("SCHOOLVERGELIJK_BROUTER", "").split(",") if u.strip()] + [BROUTER_PUBLIC]
BROUTER_QUERY = "?lonlats={}&profile=trekking&alternativeidx=0&format=geojson"
OVERPASS = ["https://overpass.private.coffee/api/interpreter", "https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter",
            "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]
# Officiële lijsten van alle scholen (CSV-export van Onderwijsaanbod): hs = hoofdstructuur (311 = voltijds gewoon
# secundair, 211 = gewoon lager, 111 = gewoon kleuter), om = onderwijsmethode.
OA_CSV = "https://data-onderwijs.vlaanderen.be/onderwijsaanbod/csv.ashx?{}"
# Heel Vlaanderen en de Nederlandstalige scholen in Brussel. Vestigingen van één schoolnummer die verder dan
# SO_CLUSTER_M uit elkaar liggen, worden aparte scholen (sommige scholen hebben campussen in verschillende gemeenten).
SO_CLUSTER_M = 3000
# Enkel voor testen: --gebied=lat,lon,km beperkt de build tot de scholen in die cirkel.
GEBIED = next(([float(x) for x in a.split("=", 1)[1].split(",")] for a in sys.argv if a.startswith("--gebied=")), None)
# De site laadt enkel de scholen rond het adres van de bezoeker: de scholen staan per tegel in web/regio/.
# Tegelgrootte in graden (breedte, lengte) en straal waarbinnen de pagina scholen toont, per niveau.
TEGELS = {"so": {"grootte": [0.2, 0.3], "straal_km": 25}, "bao": {"grootte": [0.1, 0.15], "straal_km": 10}}
REGIO_DIR = os.path.join(ROOT, "web", "regio")
METHODES = {"01": "Dalton", "02": "Freinet", "03": "Montessori", "04": "Steiner", "05": "Leefschool",
            "06": "Ervaringsgericht onderwijs", "07": "Jenaplan", "08": "Spelend leren", "09": "Andere methode", "10": "GOVA"}
WANDEL_KMU = 4.5                  # wandeltempo met een kind, voor de lagere school
AANMELDEN_BAO = "https://www.kieseenschoolregiogent.be/"
AANMELDEN_BAO_INFO = "https://stad.gent/nl/onderwijs-kinderopvang/basisonderwijs/aanmelden-en-inschrijven"
# buiten Gent: algemene uitleg van de Vlaamse overheid over aanmelden en inschrijven (per gemeente verschillend)
AANMELDEN_INFO = "https://www.vlaanderen.be/onderwijs-en-vorming/inschrijving-en-toelating-in-onderwijs/basis-en-secundair-onderwijs/gewoon-onderwijs/aanmelden"
FICHE_DIR = os.path.join(ROOT, "web", "fiche")   # zware details per school, enkel geladen op de fiche
FORMAAT = 3                        # verhogen als de structuur van data.js wijzigt (de deployer kijkt ernaar)
GENT_POSTCODES = range(9000, 9053)  # voor de Gentse aanmeldlink bij de lagere scholen

# ------------------------------------------------------------------ scholenlijsten
# 'campus' = adres waarvoor de fietsroute in de ranking geldt; 'verslag' = id van het recentste doorlichtingsverslag.
LIJSTEN = {
    "stem": {
        "titel": "STEM A-stroom",
        "kort": "STEM",
        "aanbod_uitleg": "<b>STEM-aanbod</b>: punten voor Wetenschappen-wiskunde, de andere wiskunderichtingen, Natuurwetenschappen, 2A STEM-wetenschappen "
                         "en technologische of biotechnologische STEM-richtingen (Onderwijsaanbod Vlaanderen).",
        "uitleg": "Scholen met een wiskunde-/wetenschapsaanbod in Vlaanderen en Brussel, automatisch gekozen uit het officiële studieaanbod (rond Gent met de hand nagekeken). De meeste hebben uitsluitend A-stroom in de eerste graad; "
                  "enkele hebben ook een B-stroom of geen eigen eerste graad (zie de filters).",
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
            # toegevoegd na een controle tegen de officiële lijsten van Onderwijsaanbod (december 2026)
            dict(id="sfimelle", naam="Sint-Franciscusinstituut Melle", nummers=[37614], campus="Tuinstraat 105, 9090 Merelbeke-Melle", net="Katholiek", verslag=26254),
            dict(id="dalton", naam="GO! Dalton Gent campus LEF", nummers=[43299], campus="Kortrijksesteenweg 12, 9000 Gent", net="GO!", verslag=18290),
            dict(id="erasmusdeinze", naam="GO! Erasmusatheneum Deinze", nummers=[127985], campus="Peter Benoitlaan 10, 9800 Deinze", net="GO!", verslag=11634,
                 campussen=["Peter Benoitlaan 10, 9800 Deinze", "Volhardingslaan 11, 9800 Deinze"]),
            dict(id="merelbeke", naam="GO! atheneum Merelbeke", nummers=[37655], campus="Gaversesteenweg 195, 9820 Merelbeke-Melle", net="GO!", verslag=21120),
            dict(id="kompas", naam="GO! atheneum Campus Kompas Wetteren", nummers=[43802], campus="Noordlaan 10, 9230 Wetteren", net="GO!", verslag=28915,
                 info_urls=["https://www.campuskompas.be/secundaironderwijs/"]),
            dict(id="lutgardis", naam="Instituut Sint-Lutgardis Lievegem", nummers=[47209], campus="Dreef 47, 9930 Lievegem", net="Katholiek", verslag=15694,
                 info_urls=["https://www.svsl.be/middenschool/", "https://svsl.be/bovenbouw/"]),
            dict(id="theresia", naam="Leiepoort campus Sint-Theresia Deinze", nummers=[36228], campus="Gentpoortstraat 37, 9800 Deinze", net="Katholiek", verslag=30877),
            dict(id="mariagaard", naam="Mariagaard Wetteren", nummers=[38422], campus="Oosterzelesteenweg 80, 9230 Wetteren", net="Katholiek", verslag=9686),
        ],
    },
    "iw": {
        "titel": "Industriële wetenschappen",
        "kort": "Technologie (IW)",
        "aanbod_uitleg": "<b>IW-aanbod</b>: 60 punten voor Technologische wetenschappen, plus punten voor 2A STEM-wetenschappen/-technieken en verwante richtingen "
                         "(elektromechanica, industriële ICT, informatica, biotechnologie) (Onderwijsaanbod Vlaanderen).",
        "uitleg": "Scholen die 'Technologische wetenschappen' aanbieden (de opvolger van 'Industriële wetenschappen' sinds de modernisering), in Vlaanderen en Brussel. "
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
            dict(id="iw-vlot", naam="VLOT! Lokeren", nummers=[37499], campus="Prosper Thuysbaertlaan 1, 9160 Lokeren", net="Katholiek", verslag=15170),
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
    "Loopbaanbegeleiding", "Duaal leren", "Studiebekrachtiging en oriëntering",
]
CRIT_LABEL = {"Leer- en ontwikkelingsgerichte": "Leer- en ontwikkelingsgerichte didactiek",
              "Onderwijs en begeleiding op": "Onderwijs en begeleiding op maat"}


# ------------------------------------------------------------------ helpers
def log(*a):
    print(*a, flush=True)


# Voor build_gui.py: met SCHOOLVERGELIJK_VOORTGANG=1 schrijft de build regels '@@fase|klaar|totaal|waarmee bezig'.
VOORTGANG = os.environ.get("SCHOOLVERGELIJK_VOORTGANG") == "1"
_VG = {"t": 0.0, "lock": threading.Lock()}


def voortgang(fase, n, tot, wat="", altijd=False):
    if not VOORTGANG:
        return
    with _VG["lock"]:
        nu = time.monotonic()
        if not altijd and n < tot and nu - _VG["t"] < 0.3:   # hoogstens ±3 regels per seconde
            return
        _VG["t"] = nu
        print(f"@@{fase}|{n}|{tot}|{str(wat).replace(chr(10), ' ')[:150]}", flush=True)


def fetch(url, cache_name=None, binary=False, tries=3, data=None, pause=0.4, timeout=90, check=None):
    """Downloaden met cache. 'check' (tekst → bool) weigert een antwoord dat wel lukte maar een foutmelding is:
    dan wordt opnieuw geprobeerd, en zo'n antwoord komt nooit in de cache (een goede vorige versie blijft staan)."""
    path = os.path.join(CACHE, cache_name) if cache_name else None
    reuse = not FRESH and not (REFRESH and not cache_name.startswith(STABLE_CACHE)) if path else False
    # wat in deze run al (opnieuw) gedownload werd, niet nog eens ophalen (een school kan meerdere keren langskomen)
    if path and os.path.exists(path) and (reuse or path in _VERS):
        return read_cached(path, binary)
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers={"User-Agent": "schoolvergelijk/1.0"})
            try:
                raw = urllib.request.urlopen(req, timeout=timeout).read()
            except Exception as e:
                if not ALLOW_INSECURE_SSL or ("CERTIFICATE" not in str(e) and not isinstance(e, ssl.SSLError)):
                    raise
                raw = urllib.request.urlopen(req, timeout=timeout, context=ssl._create_unverified_context()).read()
            if check and not check(raw.decode("utf-8-sig", "replace")):
                raise ValueError("antwoord is een foutmelding")
            break
        except Exception as e:
            if attempt == tries - 1:
                if path and os.path.exists(path):
                    log(f"   ! {urllib.parse.urlparse(url).netloc} niet bereikbaar ({type(e).__name__}), vorige versie gebruikt")
                    return read_cached(path, binary)
                raise
            time.sleep(3 + attempt * 5)
    if path:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = f"{path}.{threading.get_ident()}.tmp"   # eerst naast het echte bestand: veilig met meerdere threads
        with open(tmp, "wb") as f:
            f.write(raw)
        os.replace(tmp, path)
        _VERS.add(path)
    if pause:
        time.sleep(pause)   # beleefd voor gratis diensten
    return raw if binary else raw.decode("utf-8-sig")


_VERS = set()


def prefetch(taken, threads=3, label=""):
    """Veel bestanden tegelijk in de cache zetten (taken = [(url, cache_name, kwargs)]), met een paar threads:
    duizenden kleine aanvragen na elkaar duren anders uren. Fouten worden genegeerd: de build zelf probeert
    het daarna nog eens en meldt het dan."""
    def nodig(name):
        path = os.path.join(CACHE, name)
        if path in _VERS:
            return False
        return FRESH or not os.path.exists(path) or (REFRESH and not name.startswith(STABLE_CACHE))
    todo = list({t[1]: t for t in taken if nodig(t[1])}.values())
    if not todo:
        log(f"   {label}: alles staat al in de cache")
        voortgang(label, 1, 1, "alles staat al in de cache", altijd=True)
        return
    log(f"   {label}: {len(todo)} bestanden ophalen ({threads} tegelijk)")
    voortgang(label, 0, len(todo), "starten", altijd=True)
    klaar, mislukt = [0], [0]
    lock = threading.Lock()

    def een(t):
        url, name, kw = t
        try:
            fetch(url, name, **kw)
        except Exception as e:   # noqa: BLE001 – de build probeert het later nog eens
            with lock:
                mislukt[0] += 1
            log(f"   . download mislukt ({label}): {name}: {type(e).__name__}: {str(e)[:120]}")
        with lock:
            klaar[0] += 1
            if klaar[0] % 250 == 0:
                log(f"   {label}: {klaar[0]}/{len(todo)}")
            voortgang(label, klaar[0], len(todo), name, altijd=klaar[0] == len(todo))

    with concurrent.futures.ThreadPoolExecutor(threads) as ex:
        list(ex.map(een, todo))
    if mislukt[0]:
        log(f"   . {label}: {mislukt[0]} downloads mislukt; de build probeert ze straks nog eens")


def read_cached(path, binary):
    with open(path, "rb") as f:
        raw = f.read()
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
    # het onderwijsregister schrijft busnummers soms als "1_A"; de adresdienst kent dan "1A" of alleen "1"
    tries = [query, re.sub(r"(\d+)_([A-Za-z0-9]+)", r"\1\2", query), re.sub(r"(\d+)_[A-Za-z0-9]*", r"\1", query)]
    for q in dict.fromkeys(tries):
        js = json.loads(fetch(GEO.format(urllib.parse.quote(q)), f"geo/{slug(q)}.json"))
        if js.get("LocationResult"):
            loc = js["LocationResult"][0]["Location"]
            return round(loc["Lat_WGS84"], 6), round(loc["Lon_WGS84"], 6)
    raise ValueError(f"adres niet gevonden: {query}")


def lambert72_wgs84(x, y):
    """Lambert 72 (de coördinaten in het scholenregister) naar breedte/lengte. Op adressen in Gent nagemeten
    tegen geo.api.vlaanderen.be: ongeveer 1 m verschil. Enkel als terugval als de adresdienst een adres niet kent."""
    n, F, fudge, e, a, x0, y0, theta0 = 0.77164219, 1.81329763, 0.00014204, 0.08199189, 6378388, 149910, 5400150, 0.07604294
    xr, yr = x0 - x, y0 - y
    rho, theta = math.hypot(xr, yr), math.atan(xr / -yr)
    lat = 0.0
    for _ in range(6):
        lat = 2 * math.atan((F * a / rho) ** (1 / n) * ((1 + e * math.sin(lat)) / (1 - e * math.sin(lat))) ** (e / 2)) - math.pi / 2
    return round(math.degrees(lat), 6), round(math.degrees(theta0 + (theta + fudge) / n), 6)


def lxy(r):
    """Lambert 72-coördinaten van een CSV-rij. Een deel van de rijen (±300) staat in Lambert 2008: dat is op ±6 m na
    Lambert 72 plus 500 km in beide richtingen."""
    x, y = float(r["lx"]), float(r["ly"])
    if x > 400000 and y > 400000:
        x, y = x - 500000, y - 500000
    return x, y


def csv_coords(rows):
    """adres (kleine letters) → (lat, lon) uit de Lambert-coördinaten van CSV-rijen."""
    out = {}
    for r in rows:
        try:
            lat, lon = lambert72_wgs84(*lxy(r))
        except (KeyError, ValueError, ZeroDivisionError):
            continue
        if 49.4 < lat < 51.6 and 2.4 < lon < 6.5:
            out[r["adres"].strip().lower()] = (lat, lon)
    return out


def locate(adres, coords=None):
    """Coördinaten van een adres: uit het scholenregister als dat het adres kent (op ±1 m juist, en zo hoeven er geen
    duizenden adressen opgezocht te worden), anders via de adresdienst."""
    loc = (coords or {}).get(adres.strip().lower())
    if loc:
        return loc
    k = adres_sleutel(adres)
    for a, c in (coords or {}).items():
        if k and adres_sleutel(a) == k:
            return c
    return geocode(adres)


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


NIVEAU_START = re.compile(r"(?:BENEDEN|BENADERT|VOLGENS|OVERSTIJGT)(?: DE)?(?: VERWACHTING)?|(?:DE )?VERWACHTING")
CRIT_START = re.compile("|".join(re.escape(c) for c in sorted(CRITERIA, key=len, reverse=True)))


def CRIT_PREFIX(x):
    """Is x het begin van een criteriumnaam (een stuk van een naam die over meerdere regels loopt)?"""
    return len(x) >= 4 and any(c.startswith(x) for c in CRITERIA)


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
    m = re.search(r"(ONGUNSTIG\s+ADVIES|GUNSTIG\s+ADVIES)([^.]*)", t)
    raw = re.sub(r"\s+", " ", (m.group(1) + m.group(2))) if m else ""
    info["advies"] = ("ongunstig" if raw.startswith("ONGUNSTIG") else
                      "gunstig_met_tekorten" if "engageren" in raw else "gunstig" if raw else None)
    if not raw:
        # oudste formaat (doorlichtingsronde 3): "De onderwijsinspectie formuleert een gunstig advies voor ...",
        # soms per erkenningsvoorwaarde; het strengste telt
        soorten = {re.sub(r"\s+", " ", x).lower() for x in re.findall(r"formuleert\s+een\s+(ongunstig|beperkt\s+gunstig|gunstig)\s+advies", t)}
        # ronde 3 (2011-2018): "... is het advies (voor ...):" met daaronder het oordeel in hoofdletters, soms per
        # onderdeel (kleuter/lager, onderwijsdoelstellingen/overige); en "advies: ERKENNING" na een voorlopige erkenning
        for m in re.finditer(r"is\s+het\s+advies", t):
            for x in re.findall(r"^\s*(BEPERKT\s+GUNSTIG|ONGUNSTIG|GUNSTIG|GEEN\s+ERKENNING|ERKENNING)\s*$", t[m.end():m.end() + 700], re.M):
                x = re.sub(r"\s+", " ", x).lower()
                soorten.add({"erkenning": "gunstig", "geen erkenning": "ongunstig"}.get(x, x))
        info["advies"] = ("ongunstig" if "ongunstig" in soorten else "gunstig_met_tekorten" if "beperkt gunstig" in soorten
                          else "gunstig" if soorten else None)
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
    # hoofdstuk 5 in de nieuwe verslagen, hoofdstuk 6 in die van 2018–2023 (soms in hoofdletters)
    m = re.search(r"\n\s*[56]\s+Respecteert de school de regelgeving\?\s*\n(.*?)\n\s*[67]\s+Samenvatting", t, re.S | re.I)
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
        # paginakop ("Doorlichting schooljaar ...", "so - <school>", "bao - <school>") en paginanummer
        if re.match(r"^\s*(Doorlichting schooljaar|(so|bao|ko|lo|bso|buo|buso|bubao|sec)\s+-\s)|^\s*\d+/\d+\s*$", s):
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
        s = s.replace("\f", "")
        if not s.strip():
            continue
        lead = len(s) - len(s.lstrip())
        parts = re.split(r"\s{2,}", s.strip(), maxsplit=1)
        left, right = parts[0], (parts[1] if len(parts) > 1 else "")
        # een niveau-label of criteriumnaam staat soms met maar één spatie tegen de tekst ("BENEDEN DE bottom up",
        # "Leereffecten De leerprestaties ...")
        m = NIVEAU_START.match(left) or CRIT_START.match(left)
        if m and m.end() < len(left) and left[m.end()] == " ":
            left, right = left[:m.end()], (left[m.end():].strip() + (" " + right if right else "")).strip()
        if lead >= 28 and not (right and len(left) <= 25 and CRIT_PREFIX(left)):
            # een criteriumnaam kan rechts uitgelijnd ver inspringen ("Leer- en" boven "ontwikkelingsgerichte")
            cur["body"].append(s.strip())
            continue
        if NIVEAU_START.fullmatch(left):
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
    info["aanbevelingen"] = aanb
    return info


AANB_SOORT = ((re.compile(r"^De kwaliteit borgen", re.I), "borgen"),
              (re.compile(r"^De ontwikkelkansen benutten", re.I), "kansen"),
              (re.compile(r"^(De|De resterende( structurele)?) tekorten", re.I), "tekorten"))


def aanbeveling_telling(aanb):
    """Telt de aanbevelingen per soort. Verslagen van inspectie 2.0 en de brede doorlichting (2018–2023) hebben
    geen schaalscores, maar elke aanbeveling zegt wel hoe een kwaliteitsgebied ervoor staat: 'kwaliteit borgen'
    (volgens de verwachting), 'ontwikkelkansen benutten' (benadert de verwachting) of 'tekorten wegwerken'
    (beneden de verwachting). Geeft None als er geen zo'n aanbevelingen zijn."""
    t = {"borgen": 0, "kansen": 0, "tekorten": 0}
    for x in aanb or []:
        for rx, k in AANB_SOORT:
            if rx.match(x):
                t[k] += 1
                break
    return t if sum(t.values()) else None


def report_meta(nummers):
    out = {}
    for n in nummers:
        # de dienst antwoordt bij drukte soms met "Fout bij het ophalen van de doorlichtingsverslagen."
        js = json.loads(fetch(API_VERSLAGEN.format(n), f"verslagen/{n}.json", tries=5, check=lambda x: x.lstrip()[:1] in ("{", "[", '"')))
        if isinstance(js, str):
            js = json.loads(js)
        lijst = js.get("rapportenlijst") or [{}]
        for sj in lijst[0].get("schooljaren") or []:
            for r in sj.get("rapporten") or []:
                out[r["id"]] = {"schooljaar": sj["schooljaar"], "titel": r["rapporttitel"], "id": r["id"]}
    return out


# Verslagen van inspectie 2.0 (2018–2020) en de brede doorlichting (2021–2023) schrijven het niveau niet voluit bij
# elk criterium: het staat enkel als symbool in de tabellen van het hoofdstuk 'Samenvatting'. pdftotext haalt die
# tabellen door elkaar (de vakken staan als gedraaide kolomkoppen), dus die tabellen worden met pypdf gelezen, met
# de positie van elk stuk tekst. Zonder pypdf blijven die verslagen zonder schaalscores (de site telt dan de
# aanbevelingen).
CRIT_ALIAS = [
    (r"^Systematische evaluatie", "Cyclische evaluatie van de kwaliteit"),
    (r"^Afstemming (van het aanbod )?op het gevalideerd", "Afstemming op het gevalideerd doelenkader"),
    (r"^Leer-? en ontwikkelingsgericht", "Leer- en ontwikkelingsgerichte didactiek"),
    (r"(Leer-? en leefklimaat|Leef-? en leerklimaat)", "Leef- en leerklimaat"),
    (r"^Materi.le (leef|leer)", "Materiële leef- en leeromgeving"),
    (r"^(Effectieve )?feedback", "Effectieve feedback"),
    (r"leerlingen-? ?evaluatie|^De kleuter-", "Leerlingenevaluatie"),
    (r"^Beeldvorming en begeleiding|begeleiding op de beeldvorming", "Onderwijs en begeleiding op maat"),
]
_PYPDF = None


def crit_naam(label):
    lab = re.sub(r"\s+", " ", label).strip()
    for rx, naam in CRIT_ALIAS:
        if re.search(rx, lab, re.I):
            return naam
    return norm_criterion(lab) or lab


def _pypdf():
    global _PYPDF
    if _PYPDF is None:
        try:
            import pypdf
            _PYPDF = pypdf
        except ImportError:
            log("   . pypdf ontbreekt (lichte versie): de scoretabellen van verslagen uit 2018–2023 worden niet zelf gelezen,"
                " maar overgenomen uit web/fiche. Voor de volledige versie: pip install pypdf.")
            _PYPDF = False
    return _PYPDF


def _groepen(waarden, tol):
    """Gesorteerde waarden in groepjes die minder dan tol uit elkaar liggen; geeft de middens."""
    out = []
    for v in sorted(waarden):
        if out and v - out[-1][-1] <= tol:
            out[-1].append(v)
        else:
            out.append([v])
    return [sum(g) / len(g) for g in out]


def samenvatting_ratings(pdf):
    """Schaalscores uit de tabellen van het hoofdstuk 'Samenvatting' (zie hierboven); [] als dat niet lukt."""
    pypdf = _pypdf()
    if not pypdf:
        return []
    try:
        reader = pypdf.PdfReader(pdf)
        n = len(reader.pages)
        pages = []
        for pi in range(max(0, n - 12), n):
            items = []

            def visit(text, cm, tm, fd, fs, items=items):
                kort = re.sub(r"\s+", " ", text).strip()
                if kort:
                    items.append((tm[4] * cm[0] + tm[5] * cm[2] + cm[4], tm[4] * cm[1] + tm[5] * cm[3] + cm[5], kort,
                                  re.sub(r"\s+", " ", text)))

            reader.pages[pi].extract_text(visitor_text=visit)
            pages.append(items)
    except Exception as e:  # noqa: BLE001 – een kapotte PDF mag de build niet stoppen
        log(f"   . samenvatting niet leesbaar: {e}")
        return []

    def symbolen(text):
        return [c for c in text if ord(c) > 127 and not c.isalnum() and c not in "’‘“”–—…·•"]

    # de legende: vier symbolen, van boven naar onder beneden / benadert / volgens / overstijgt de verwachting
    start = None
    for pi in range(len(pages) - 1, -1, -1):
        if any(re.search(r"^Legend[ae]\b", t) for _, _, t, _ in pages[pi]):
            start = pi
            break
    if start is None:
        return []
    it = pages[start]
    y_leg = max(y for _, y, t, _ in it if re.search(r"^Legend[ae]\b", t))
    y_71 = max((y for _, y, t, _ in it if re.match(r"^7\.1\b", t) and y < y_leg), default=y_leg - 80)
    leg = sorted(((y, c) for _, y, t, _ in it if y_71 < y <= y_leg + 2 for c in symbolen(t)), key=lambda z: -z[0])
    niveaus = [(y, n) for _, y, t, _ in it if y_71 < y <= y_leg + 2
               for w, n in (("beneden", 1), ("benadert", 2), ("volgens", 3), ("overstijgt", 4)) if w in t.lower()]
    # elk symbool krijgt het niveau dat op dezelfde hoogte staat; lukt dat niet, dan de volgorde (1 tot 4)
    glyph = {}
    for y, c in leg:
        bij = [n for ny, n in niveaus if abs(ny - y) < 4]
        if c not in glyph and len(bij) == 1:
            glyph[c] = bij[0]
    if len(glyph) != len({c for _, c in leg}) or len(set(glyph.values())) != len(glyph):
        glyph = {}
        for _, c in leg:
            if c not in glyph:
                glyph[c] = len(glyph) + 1
        if len(glyph) != 4:
            return []
    if len(glyph) < 3:
        return []

    ratings, sect = [], None
    for pi in range(start, len(pages)):
        # stukjes tekst op dezelfde hoogte vormen een regel; koppen ("7.2.1" + titel) worden op regels herkend
        lijnen = []
        for x, y, t, raw in sorted(pages[pi], key=lambda z: (-z[1], z[0])):
            if lijnen and abs(lijnen[-1][0] - y) < 2.5:
                lijnen[-1][1].append((x, y, t, raw))
            else:
                lijnen.append([y, [(x, y, t, raw)]])
        chunks = {}
        stop = False
        for y, its in lijnen:
            tekst = " ".join(t for _, _, t, _ in sorted(its))
            if pi == start and y >= y_71 + 1:
                continue
            if re.match(r"^8\s+(Advies|ADVIES)", tekst):
                stop = True
                break
            m = re.match(r"^7\.(\d)(?:\.(\d))?\s+(\D.*)", tekst)
            if m:
                sect = (m.group(1), m.group(2), m.group(3))
                continue
            if y < 55 or sect is None:
                continue
            for x, yy, t, raw in its:
                if not re.search(r"Doorlichting schooljaar|DLOI|^\d+/\d+$|^\d+$|^/$", t, re.I):
                    chunks.setdefault(sect, []).append((x, yy, t, raw))
        for (n1, n2, titel), items in chunks.items():
            if n1 == "3" or (n1 == "2" and n2 is None):
                continue  # bewoonbaarheid/veiligheid/hygiëne telt niet mee, net als in de nieuwe verslagen
            gl = [(x, y, glyph[c]) for x, y, t, _ in items if (s := symbolen(t)) and len(s) == 1 and s[0] in glyph
                  and len(t.replace(" ", "")) == 1 for c in s]
            if not gl:
                continue
            gx0 = min(x for x, _, _ in gl)
            labels = [(y, t) for x, y, t, _ in items if x < gx0 - 15 and not symbolen(t) and t != "-"]
            # kolomkoppen staan gedraaid: stukjes met dezelfde x vormen één regel, van onder naar boven te lezen;
            # de ruwe tekst bepaalt of er een spatie tussen twee stukjes hoort ("Natuurweten" + "schappen")
            ymax = max(gy for _, gy, _ in gl) + 4
            kop = sorted((x, y, raw) for x, y, t, raw in items if x >= gx0 - 30 and y > ymax and not symbolen(t))
            heads = []
            for x, y, raw in kop:
                if heads and abs(heads[-1][0] - x) < 1.5:
                    heads[-1][1].append((y, raw))
                else:
                    heads.append([x, [(y, raw)]])
            heads = [(x, "".join(r for _, r in sorted(parts))) for x, parts in heads]
            cols = _groepen([x for x, _, _ in gl], 12)
            rows = _groepen([y for _, y, _ in gl], 4)[::-1]  # van boven naar onder
            # elke labelregel hoort bij de dichtstbijzijnde rij symbolen (een label kan over twee regels lopen)
            # een label over twee regels: de tweede regel begint met een kleine letter en hoort bij de regel erboven
            samen = []
            for ly, t in sorted(labels, key=lambda z: -z[0]):
                if samen and t[:1].islower() and samen[-1][0] - ly < 16:
                    samen[-1][1].append(t)
                elif samen and abs(samen[-1][0] - ly) < 2.5:
                    samen[-1][1].append(t)
                else:
                    samen.append([ly, [t]])
            rij_label = {}
            for ly, ts in samen:
                ry = min(rows, key=lambda r: abs(r - ly))
                if abs(ry - ly) <= 8:
                    rij_label.setdefault(ry, []).extend(ts)
            olp = n1 == "2" and "onderwijsleerpraktijk" in titel.lower()
            namen = []
            for c in cols:
                # een gedraaide kop begint net links van zijn kolom en loopt naar rechts
                h = [t for x, t in sorted(heads) if max((k for k in cols if k <= x + 14), default=cols[0]) == c and -14 <= x - c < 45]
                namen.append(re.sub(r"\s+", " ", " ".join(h)).replace(" - ", "-").strip().rstrip(".") or None)
            for ry in rows:
                lab = " ".join(rij_label.get(ry, []))
                if not lab:
                    continue
                for x, y, score in gl:
                    if abs(y - ry) > 4:
                        continue
                    ci = min(range(len(cols)), key=lambda k: abs(cols[k] - x))
                    if n1 == "1":
                        s_naam = "Kwaliteitsontwikkeling"
                    elif olp:
                        s_naam = namen[ci] or re.sub(r"^De\s+", "", titel).strip()
                    else:
                        s_naam = re.sub(r"\s+", " ", titel).strip()
                    ratings.append({"sectie": s_naam, "criterium": crit_naam(lab), "score": score, "tekst": ""})
        if stop:
            break
    return ratings


def criterium_teksten(t, namen):
    """Tekst van de inspectie per (sectie, criterium) uit hoofdstuk 3 en 4, voor verslagen waar de score enkel in
    de samenvatting staat. Sectie = 'Kwaliteitsontwikkeling' of de titel van 4.x; namen = de criteria uit de
    samenvatting. Links staat het criterium (soms over meerdere regels, rechts uitgelijnd), rechts de tekst."""
    toc = {}
    for mm in re.finditer(r"^\s*(4\.\d+)\s+(.+?)\s*[-.]{3,}\s*\d*\s*$", t, re.M):
        toc.setdefault(mm.group(1), mm.group(2).strip())
    blokken, sec, cur, started = [], None, None, False
    for ln in t.split("\n"):
        s = ln.rstrip()
        if re.match(r"^\s*(Doorlichting schooljaar|Brede doorlichting schooljaar|DLOI|so - |bao - |dbso\+?so - )|^\s*\d+(/\d+)?\s*$", s):
            continue
        m = re.match(r"^\s*(\d)\s{1,8}([A-Z][^-.]{5,})$", s)
        if m:
            num = int(m.group(1))
            if num in (3, 4):
                started, sec, cur = True, ("Kwaliteitsontwikkeling" if num == 3 else None), None
                continue
            if started and num >= 5:
                break
        if not started:
            continue
        m = re.match(r"^\s*(4\.\d+)\s+(.+)$", s)
        if m:
            sec, cur = toc.get(m.group(1), m.group(2).strip()), None
            continue
        if not s.strip() or sec is None:
            continue
        lead = len(s) - len(s.lstrip())
        if lead >= 20:
            label, body = "", s.strip()
        else:
            m = re.match(r"^\s*(\S.*?)\s{2,}(\S.*)$", s)
            label, body = (m.group(1), m.group(2)) if m and len(m.group(1)) < 45 else (s.strip(), "")
        if label and label[:1].isupper():
            cur = {"sec": sec, "label": [label], "body": []}
            blokken.append(cur)
        elif label and cur is not None:
            cur["label"].append(label)
        if body and cur is not None:
            cur["body"].append(body)
    out = {}
    for b in blokken:
        crit = crit_naam(" ".join(b["label"]))
        if crit in namen and b["body"]:
            out.setdefault((b["sec"], crit), re.sub(r"\s+", " ", " ".join(b["body"])).strip())
    return out


_EERDER = None


def _kopie_sleutel(rep):
    """Herkent identieke kopieën van één doorlichting (een verslag per schoolnummer, met een ander id)."""
    return (rep.get("datum"), rep.get("advies"), tuple(rep.get("aanbevelingen") or ()))


def eerdere_ratings(rid, rep):
    """Zonder pypdf (de lichte versie, bv. op de Pi): de scores die een eerdere build met pypdf voor hetzelfde verslag
    (of een identieke kopie ervan met een ander id) uit de samenvatting haalde, staan nog in web/fiche/*.json. Die
    worden hergebruikt."""
    global _EERDER
    if _EERDER is None:
        _EERDER = {}
        for fn in glob.glob(os.path.join(FICHE_DIR, "*.json")):
            try:
                with open(fn, encoding="utf-8") as f:
                    fiche = json.load(f) or {}
            except (OSError, ValueError):
                continue
            for v in [fiche.get("verslag") or {}] + list(fiche.get("extra_verslagen") or []):
                if v.get("id") and v.get("scores_uit") == "samenvatting" and v.get("ratings"):
                    _EERDER[v["id"]] = v["ratings"]
                    _EERDER[_kopie_sleutel(v)] = v["ratings"]
        if _EERDER:
            log(f"   . pypdf ontbreekt: scores uit de samenvatting worden hergebruikt uit web/fiche")
    r = _EERDER.get(rid) or _EERDER.get(_kopie_sleutel(rep)) or []
    return [dict(x) for x in r]


def _sleutel(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def verslag_tekst(rid):
    """De PDF van een verslag (gedownload en gecachet) en de tekst ervan."""
    pdf = os.path.join(CACHE, "pdf", f"{rid}.pdf")
    if not os.path.exists(pdf) or FRESH:
        fetch(PDF_URL.format(rid), f"pdf/{rid}.pdf", binary=True)
    txt = pdf[:-4] + ".txt"
    if not os.path.exists(txt) or FRESH:
        subprocess.run([pdftotext_bin(), "-layout", "-enc", "UTF-8", pdf, txt], check=True)
    with open(txt, encoding="utf-8", errors="replace") as f:
        return pdf, f.read()


def load_report(rid, meta):
    pdf, text = verslag_tekst(rid)
    rep = parse_report(text)
    if not rep["ratings"]:
        rep["ratings"] = samenvatting_ratings(pdf) if _pypdf() else eerdere_ratings(rid, rep)
        if rep["ratings"]:
            teksten = criterium_teksten(text, {r["criterium"] for r in rep["ratings"]})
            for r in rep["ratings"]:
                k = _sleutel(r["sectie"])
                for (sec, crit), tekst in teksten.items():
                    ks = _sleutel(sec)
                    if crit == r["criterium"] and (ks == k or (min(len(ks), len(k)) >= 15 and (ks.startswith(k[:30]) or k.startswith(ks[:30])))):
                        r["tekst"] = tekst
                        break
            rep["scores_uit"] = "samenvatting"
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
        adres = html.unescape(mh.group(1)).strip()
        # soms staat de naam van de campus ervoor ("GO! Dalton Gent campus LEF, Kortrijksesteenweg 12, 9000 Gent"):
        # alleen "straat nr, postcode gemeente" houden, zodat adressen te vergelijken en op te zoeken zijn
        delen = [d.strip() for d in adres.split(",")]
        if len(delen) > 2 and re.match(r"\d{4} ", delen[-1]):
            adres = ", ".join(delen[-2:])
        vest.append({"adres": adres, "vestigingsnr": (mh.group(2) or "").replace("vestigingsnummer:", "").strip(),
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


# ------------------------------------------------------------------ interesses (automatische lijsten)
# Voor de andere interesses dan STEM en IW is er geen handgemaakte lijst: elke gewone secundaire school
# in Vlaanderen en Brussel komt in aanmerking, en het studieaanbod bepaalt de score. Een school staat in
# de lijst vanaf INTERESSE_MIN punten. De opties in 2A tellen flink mee: dat is wat een kind van 12 nu kiest.
# Punten per richting (exacte namen zoals op Onderwijsaanbod; reguliere expressie, hoofdletters maken niet uit).
INTERESSE_MIN = 20
INTERESSES = {
    "talen": dict(
        titel="Talen", kort="Talen", aanbod_label="Talenaanbod",
        uitleg="Scholen met een talenaanbod (moderne talen, Latijn en Grieks, taal en communicatie) in Vlaanderen en Brussel, "
               "automatisch gekozen uit het officiële studieaanbod.",
        aanbod_uitleg="<b>Talenaanbod</b>: punten voor Moderne talen, Latijn en Grieks (en hun combinaties in de 3de graad), "
                      "Taal en communicatie(wetenschappen), Toerisme en de 2A-opties Klassieke talen en Moderne talen en wetenschappen (Onderwijsaanbod Vlaanderen).",
        regels=[("Moderne talen", 30), ("Latijn-Moderne talen|Grieks-Latijn", 15), ("Latijn", 10),
                ("Moderne talen-Wetenschappen|Economie-Moderne talen", 8), ("Grieks-Wiskunde", 5), ("Latijn-Wiskunde|Latijn-Wetenschappen", 4),
                ("Taal en communicatiewetenschappen", 25), ("Taal en communicatie", 20), ("Toerisme.*", 10),
                ("2A Klassieke talen.*", 20), ("2A Moderne talen en wetenschappen", 15)]),
    "economie": dict(
        titel="Economie en organisatie", kort="Economie", aanbod_label="Economie-aanbod",
        uitleg="Scholen met economie, bedrijfsbeheer of organisatie in het aanbod, in Vlaanderen en Brussel, "
               "automatisch gekozen uit het officiële studieaanbod.",
        aanbod_uitleg="<b>Economie-aanbod</b>: punten voor Economische wetenschappen, Bedrijfswetenschappen, de economierichtingen in de 3de graad, "
                      "Bedrijf en organisatie, handel en logistiek, en de 2A-optie Economie en organisatie (Onderwijsaanbod Vlaanderen).",
        regels=[("Economische wetenschappen", 30), ("Bedrijfswetenschappen", 25), ("Bedrijf en organisatie", 15),
                ("Economie-Moderne talen|Economie-Wiskunde", 10), ("Bedrijfsondersteunende informaticawet.*", 10),
                ("Bedrijfsorganisatie|Internationale handel en logistiek|Topsport-Economie", 8),
                ("Commerci.le organisatie|Organisatie en logistiek|Applicatie- en databeheer \\(domein E&O\\)", 6),
                ("Onthaal, organisatie en sales", 4), ("Commercieel assistent|Logistiek", 3),
                ("2A Economie en organisatie", 20), ("2B Economie en organisatie.*|2B Eco.*", 3)]),
    "maatschappij": dict(
        titel="Mens en maatschappij", kort="Mens & maatschappij", aanbod_label="Aanbod mens & maatschappij",
        uitleg="Scholen met humane wetenschappen, welzijn, opvoeding of zorg in het aanbod, in Vlaanderen en Brussel, "
               "automatisch gekozen uit het officiële studieaanbod.",
        aanbod_uitleg="<b>Aanbod mens &amp; maatschappij</b>: punten voor Humane wetenschappen, (Maatschappij- en) Welzijnswetenschappen, "
                      "Maatschappij en welzijn, Gezondheidszorg, Opvoeding en begeleiding, zorgrichtingen en de 2A-optie Maatschappij en welzijn (Onderwijsaanbod Vlaanderen).",
        regels=[("Humane wetenschappen", 30), ("Maatschappij- en welzijnswetenschappen", 20), ("Welzijnswetenschappen", 15),
                ("Maatschappij en welzijn", 10), ("Gezondheidszorg|Opvoeding en begeleiding", 8), ("Zorg en welzijn", 6),
                ("Kinderbegeleider|Verpleegkunde HBO", 4),
                ("Basiszorg en ondersteuning|Basisverpleegkunde HBO|Verzorgende/Zorgkundige|Persoonsbegeleider|Integrale veiligheid|Defensie en veiligheid", 3),
                ("2A Maatschappij en welzijn", 20), ("2B Maatschappij en welzijn.*|2B .*Maatschappij-welzijn", 3)]),
    "kunst": dict(
        titel="Kunst en creatie", kort="Kunst", aanbod_label="Kunstaanbod",
        uitleg="Scholen met beeldende of audiovisuele kunst, architectuur, muziek, dans, woordkunst of creatie in het aanbod, "
               "in Vlaanderen en Brussel, automatisch gekozen uit het officiële studieaanbod.",
        aanbod_uitleg="<b>Kunstaanbod</b>: punten voor beeldende, audiovisuele en architecturale kunsten en vorming, muziek, dans, woordkunst-drama, "
                      "fotografie, creatie en mode, podiumtechnieken en de 2A-optie Kunst en creatie (Onderwijsaanbod Vlaanderen).",
        regels=[("Beeldende en audiovisuele kunsten|Architecturale en beeldende kunsten", 30), ("Dans|Muziek|Woordkunst-drama", 25),
                ("Beeldende kunst", 20), ("Beeldende vorming|Architecturale en beeldende vorming|Beeldende en audiovisuele vorming", 15),
                ("Architecturale vorming|Audiovisuele vorming|Architectuur en interieur|Fotografie", 12),
                ("Creatie en mode.*|Podiumtechnieken", 10), ("Decor.*", 6),
                ("Mode .*|Grafimedia.*|Crossmedia.*|Printmedia|Grafische technieken.*|Bijzond.*na OK4", 5), ("Moderealisatie.*", 3),
                ("2A Kunst en creatie", 20), ("2B .*Kunst.*", 3)]),
    "sport": dict(
        titel="Sport", kort="Sport", aanbod_label="Sportaanbod",
        uitleg="Scholen met sport of topsport in het aanbod, in Vlaanderen en Brussel, automatisch gekozen uit het officiële studieaanbod.",
        aanbod_uitleg="<b>Sportaanbod</b>: punten voor Sportwetenschappen, Sport, Beweging en sport, Sportbegeleiding, topsport en de 2A-opties Sport en Topsport (Onderwijsaanbod Vlaanderen).",
        regels=[("Sportwetenschappen", 35), ("Sport|Topsport.*", 20), ("Beweging en sport|Sportbegeleiding", 15),
                ("2A Sport|2A Topsport", 20), ("2B Sport.*|2B .*- Sport", 5)]),
}


def interesse_profiel(items, regels):
    score, tags = 0, []
    for it in sorted(items):
        for rx, punten in regels:
            if re.fullmatch(rx, it, re.I):
                score += punten
                tags.append(it)
                break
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
        out.append({"naam": naam, "adres": adres, "events": events, "skip": bool(OK_SKIP.search(naam)), "key": addr_key(adres)})
    return out


OK_PROVINCIES = {"1": "antwerpen", "2": "vlaams_brabant", "3": "limburg", "4": "ovl", "5": "wvl", "6": "brussel"}


def load_ok_infomomenten():
    lijst = []
    for code, naam in OK_PROVINCIES.items():
        data = urllib.parse.urlencode({"niv": "so", "prov": code, "arron": "", "gemeente": ""}).encode()
        try:
            lijst += parse_ok_infomomenten(fetch(OK_INFO, f"ok/infomomenten_{naam}.html", data=data))
        except Exception as e:
            log(f"   ! Onderwijskiezer infomomenten ({naam}) niet beschikbaar:", e)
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


def nette_tijd(t):
    """Eén schrijfwijze voor een uur of een tijdvak: '19.00 uur', '10.00 - 16.30 uur'.
    Leest '19u', '19u30', '19:30', '19.30 u', '10 tot 16 uur' en ook de oude fout '18:30.00 uur'.
    Tekst zonder uur ('avond', 'ganse dag', 'op afspraak') of met andere woorden erbij blijft zoals hij is."""
    t = " ".join((t or "").split())
    if not re.search(r"\d", t):
        return t
    s = t.lower().replace("–", "-").replace("tot", "-")
    s = re.sub(r"(\d{1,2}[.:u]\d{2})[.:]00\b", r"\1", s)  # '18:30.00' (oude fout) -> '18:30'
    uren = re.findall(r"(\d{1,2})(?:\s*[.:uh]\s*(\d{2}))?(?!\d)", s)
    rest = re.sub(r"\d{1,2}(?:\s*[.:uh]\s*\d{2})?(?!\d)", " ", s)
    rest = re.sub(r"\b(uur|u|h|van|vanaf)\b|-", " ", rest).strip()
    if rest or not 1 <= len(uren) <= 2 or any(int(h) > 24 or int(m or 0) > 59 for h, m in uren):
        return t
    return " - ".join(f"{int(h)}.{m or '00'}" for h, m in uren) + " uur"


def norm_tijd(t):
    return nette_tijd(t)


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
            # één korte poging: een trage of dode schoolsite mag de build van heel Vlaanderen niet ophouden
            raw = fetch(url, f"ok/web_{slug(url)[:120]}.html", tries=1, timeout=20)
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
        if ok["key"] in keys:
            momenten += [dict(m) for m in ok["events"]]
    if not any(m["datum"] >= vandaag.isoformat() for m in momenten):
        extra = scrape_school_infomomenten(school, meta, vandaag)
        if extra:
            log(f"   infomomenten via schoolwebsite: {len(extra)}")
        momenten += extra
    vanaf = (vandaag - datetime.timedelta(days=150)).isoformat()
    for m in momenten:
        m["tijd"] = nette_tijd(m.get("tijd"))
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
    query = BROUTER_QUERY.format(lonlats)
    for base in BROUTER_URLS[:-1]:   # eigen server: één poging, snel opgeven, dan de publieke server
        try:
            return json.loads(fetch(base + query, f"route2/{key}.json", tries=1, pause=0, timeout=30))
        except Exception as e:
            log(f"   . eigen routeserver: {type(e).__name__}, brouter.de wordt gebruikt")
    return json.loads(fetch(BROUTER_PUBLIC + query, f"route2/{key}.json"))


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


# ------------------------------------------------------------------ officiële schoollijsten
def oa_csv(query, name):
    """Een CSV-export van Onderwijsaanbod: enkel de onderwijsinstellingen (niet de besturen, CLB's ...)."""
    raw = fetch(OA_CSV.format(query), f"oa/{name}.csv", timeout=180)
    raw = raw.replace("\r\n", "\n").replace("\r", "\n")
    return [r for r in csv.DictReader(io.StringIO(raw), delimiter=";")
            if (r.get("soort instelling") or "").strip() == "Onderwijsinstelling"]


def rij_m(a, b):
    """Afstand in meter tussen twee CSV-rijen (Lambert-coördinaten)."""
    try:
        (ax, ay), (bx, by) = lxy(a), lxy(b)
        return math.hypot(ax - bx, ay - by)
    except (KeyError, TypeError, ValueError):
        return float("inf")


def in_gebied(r):
    """Voor testbuilds met --gebied: ligt deze CSV-rij in de cirkel? Zonder --gebied altijd waar."""
    if not GEBIED:
        return True
    try:
        lat, lon = lambert72_wgs84(*lxy(r))
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return False
    return haversine(GEBIED[0], GEBIED[1], lat, lon) <= GEBIED[2] * 1000


def nederlandstalig(r):
    return not (r.get("taalstelsel") or "").startswith("Frans")


def adres_in(adres, lijst):
    """Staat dit adres in de lijst? Gelijk, of dezelfde straat, huisnummer en postcode (het register en de
    instellingsfiche schrijven een adres soms net anders)."""
    a, k = adres.strip().lower(), adres_sleutel(adres)
    return any(a == x.strip().lower() or (k and adres_sleutel(x) == k) for x in lijst)


# Het register zegt enkel "vrij gesubsidieerd"; katholieke scholen herken je aan bestuur of scholengemeenschap.
KATHOLIEK = re.compile(r"katholiek|\bKOBA\b|\bKOGEKA\b|Connected|Evara|EDUGO|Arkorum|Sint-|Heilig|Onze-Lieve|O\.-?L\.-?V|\bOLV\b|Don Bosco|"
                       r"Broeders|Zusters|Jozef|Maria|Vincentius|Annuntiaten|Visitatie|Ursulinen|Kindsheid Jesu|Christus|Kerk|Leiepoort|"
                       r"Mozaïek|Scheppers|Emmaüs|VLOT|Lutgardis|\bIVG\b", re.I)


def net_label(fiche, csv_net=""):
    net = fiche.get("onderwijsnet") or csv_net or ""
    wie = " ".join(fiche.get(k) or "" for k in ("bestuur", "scholengemeenschap", "naam"))
    if net.startswith("Gemeenschap"):
        return "GO!"
    if net.startswith("Officieel"):
        return "Stad Gent" if "Stad Gent" in wie else "Provinciaal" if re.search(r"provinc", wie, re.I) else "Gemeentelijk"
    if net.startswith("Vrij"):
        return "Katholiek" if KATHOLIEK.search(wie) else "Vrij"
    return net or "?"


VERSLAG_SKIP = re.compile(r"BVH|bewoonbaarheid|controle|opvolging|onderzoek|HBO5", re.I)
ADRES_KOP = re.compile(r"organiseert onderwijs (?:op|in) volgende (?:adressen|vestigingsplaats)", re.I)
ADRES_LIJN = re.compile(r"^[^A-Za-zÀ-ÿ]*([A-Za-zÀ-ÿ].*?)\s+(\d+)[A-Za-z0-9/_+]*(?:\s+bus\s+\S+)?\s*[-–]\s+(\d{4})\s+\S")


def straat_sleutel(straat):
    s_ = straat.lower().replace("st.-", "sint-").replace("st-", "sint-")
    return re.sub(r"[^a-z0-9]", "", s_.translate(str.maketrans("àáâäèéêëìíîïòóôöùúûü", "aaaaeeeeiiiioooouuuu")))


def adres_sleutel(adres):
    """'Kartuizerlaan 20, 9000 Gent' → ('kartuizerlaan', '20', '9000')."""
    m = re.match(r"^\s*(.*?\D)\s*(\d+)\D.*?(\d{4})\b", adres)
    return (straat_sleutel(m.group(1)), m.group(2), m.group(3)) if m else None


def verslag_adressen(text):
    """De adressen waarop een verslag betrekking heeft: 'De doorlichtingseenheid organiseert onderwijs op volgende
    adressen' of 'De school organiseert onderwijs in volgende vestigingsplaats(en)'. Leeg bij oudere verslagen."""
    out = set()
    for m in ADRES_KOP.finditer(text):
        for ln in text[m.end():m.end() + 2500].split("\n")[1:40]:
            if re.match(r"^\s*(Het aanbod|Deze eenheid|[0-9]\s{1,3}[A-Z][a-z])", ln):
                break
            if re.search(r"DLOI|doorlichting schooljaar|instelling \d", ln, re.I):
                continue   # kop- of voettekst van de pagina
            a = ADRES_LIJN.match(ln)
            if a:
                out.add((straat_sleutel(a.group(1)), a.group(2), a.group(3)))
    return out


def zelfde_straat(a, b):
    """'wachtebekedorp' ~ 'dorp', 'hhartlaan' ~ 'heilighartlaan': gelijk, of de ene eindigt op de andere, of een
    gemeenschappelijk einde van minstens 6 letters."""
    if a == b or (min(len(a), len(b)) >= 4 and (a.endswith(b) or b.endswith(a))):
        return True
    n = 0
    while n < min(len(a), len(b)) and a[-1 - n] == b[-1 - n]:
        n += 1
    return n >= 6 and n >= min(len(a), len(b)) - 3


def adres_past(verslag_adr, school_adr):
    """Dezelfde straat met hetzelfde huisnummer, of dezelfde straat en postcode (huisnummers verschillen soms)."""
    for k in school_adr:
        for a in verslag_adr:
            if k and zelfde_straat(k[0], a[0]) and (k[1] == a[1] or k[2] == a[2]):
                return True
    return False


def _inhoud(rep):
    return (rep.get("datum"), rep.get("advies"), tuple((r["sectie"], r["criterium"], r["score"]) for r in rep.get("ratings") or []))


def kies_verslagen(meta, niveau, hoofdadres, andere_adressen=()):
    """Het juiste doorlichtingsverslag voor een school: het recentste voor dit niveau waarvan de doorlichte adressen
    het adres van de school bevatten (een verslag geldt voor een doorlichtingseenheid, niet altijd de hele school).
    Geeft (verslag-id, extra ids, opmerking): extra = andere verslagen uit hetzelfde schooljaar voor dezelfde school
    met een andere inhoud (bv. middenschool en bovenbouw apart doorgelicht); identieke kopieën per schoolnummer niet."""
    kand = kandidaten(meta, niveau)
    if not kand:
        return None, [], None
    hoofd = [adres_sleutel(hoofdadres)]
    alle = hoofd + [adres_sleutel(a) for a in andere_adressen]

    class Adressen(dict):
        """De adressen van een verslag, pas gedownload als ze nodig zijn: meestal past het recentste verslag al,
        en dan hoeven de oudere niet opgehaald te worden (dat scheelt duizenden downloads voor heel Vlaanderen)."""
        def __missing__(self, rid):
            try:
                v = verslag_adressen(verslag_tekst(rid)[1])
            except Exception as e:  # noqa: BLE001 – een verslag dat niet te downloaden is, slaan we over
                log(f"   . verslag {rid} niet leesbaar: {e}")
                v = None
            self[rid] = v
            return v
    adr = Adressen()
    # eerst een verslag over het hoofdadres, dan over een andere campus van de school, dan een ouder verslag
    # zonder adreslijst (doorlichtingsronde 3, voor de hele school)
    keuze, opm = None, None
    for adressen in (hoofd, alle):
        keuze = next((m for m in kand if adr[m["id"]] and adres_past(adr[m["id"]], adressen)), None)
        if keuze:
            break
    if keuze is None:
        keuze = next((m for m in kand if adr[m["id"]] == set()), None)
    if keuze is None:
        keuze = kand[0]
        opm = "geen verslag met het adres van de school gevonden; het recentste genomen"
    elif keuze is not kand[0]:
        nieuwer = [m for m in kand if (m["schooljaar"] or "", m["id"]) > (keuze["schooljaar"] or "", keuze["id"])]
        anders = [m["id"] for m in nieuwer if adr[m["id"]]]
        zonder = [m["id"] for m in nieuwer if not adr[m["id"]]]
        opm = "; ".join(x for x in (f"recentere verslagen {anders} gelden voor een andere vestiging" if anders else "",
                                    f"recentere verslagen {zonder} zonder adreslijst niet genomen" if zonder else "") if x) or None
    extra, gezien = [], None
    for m in kand:
        if m is keuze or m["schooljaar"] != keuze["schooljaar"] or not adr[m["id"]] or not adres_past(adr[m["id"]], alle):
            continue
        if gezien is None:
            gezien = {_inhoud(load_report(keuze["id"], meta))}
        inh = _inhoud(load_report(m["id"], meta))
        if inh not in gezien:
            gezien.add(inh)
            extra.append(m["id"])
    return keuze["id"], extra, opm


def verslagen_voor(naam, meta, niveau, hoofdadres, andere_adressen=(), lijst_id=None):
    """Hoofdverslag (met het advies van een latere opvolging) en de extra verslagen van een school."""
    rid, extra_ids, opm = kies_verslagen(meta, niveau, hoofdadres, andere_adressen)
    if opm:
        log(f"   . {opm}")
    # het verslag uit de lijst kan een identieke kopie zijn (zelfde doorlichting, ander schoolnummer): dan dat houden
    if lijst_id and rid != lijst_id and lijst_id in meta and meta[lijst_id]["schooljaar"] == meta.get(rid, {}).get("schooljaar") \
            and _inhoud(load_report(lijst_id, meta)) == _inhoud(load_report(rid, meta)):
        rid = lijst_id
    if lijst_id and rid != lijst_id:
        oud, nieuw = meta.get(lijst_id, {}), meta.get(rid, {})
        if (nieuw.get("schooljaar") or "") > (oud.get("schooljaar") or ""):
            log(f"NIEUWER VERSLAG: {naam} · {nieuw.get('titel')} ({nieuw.get('schooljaar')}, id {rid}) gebruikt i.p.v. {lijst_id}")
        else:
            log(f"   ! verslag {rid} gekozen i.p.v. {lijst_id} uit de lijst (adres van de school)")
    rep = load_report(rid, meta) if rid else geen_verslag()
    if rid and not rep.get("advies"):
        # soms staat het advies in een apart kort verslag met dezelfde titel (bv. na een voorlopige erkenning)
        for m in meta.values():
            if m["id"] != rid and m["titel"] == meta[rid]["titel"] and m["schooljaar"] == meta[rid]["schooljaar"]:
                a = load_report(m["id"], meta)
                if a.get("advies"):
                    rep["advies"], rep["advies_uit"] = a["advies"], {"id": m["id"], "url": PDF_URL.format(m["id"])}
                    log(f"   . advies {a['advies']} uit verslag {m['id']}")
                    break
    opv = opvolging(meta, niveau, rep)
    # een latere opvolging altijd bewaren (de fiche en de bronkolom vermelden ze); haar advies geldt
    if opv:
        rep["opvolging"] = opv
        rep["advies_doorlichting"] = rep.get("advies")
        rep["advies"] = opv["advies"]
        if opv["advies"] != rep["advies_doorlichting"]:
            log(f"   . advies na opvolging {opv['schooljaar']}: {opv['advies']} (was {rep['advies_doorlichting']})")
    extra = []
    for x in extra_ids:
        r = load_report(x, meta)
        o = opvolging(meta, niveau, r)
        if o:
            r["opvolging"], r["advies_doorlichting"], r["advies"] = o, r.get("advies"), o["advies"]
        extra.append(r)
    if extra:
        log(f"   . ook verslag(en) {extra_ids} van dezelfde doorlichting (andere eenheid)")
    return rep, extra


def opvolging(meta, niveau, rep):
    """Een opvolgingsverslag na dit verslag (na een beperkt gunstig of ongunstig advies): het nieuwe advies."""
    later = [m for m in meta.values() if "opvolging" in m["titel"].lower() and "bewoonbaarheid" not in m["titel"].lower()
             and re.search(rf"\(([a-z]+\+)*{niveau}(\+[a-z]+)*\)", m["titel"])
             and (m["schooljaar"] or "") >= (rep.get("schooljaar") or "") and m["id"] != rep.get("id")]
    if not later or not rep.get("id"):
        return None
    m = max(later, key=lambda m: (m["schooljaar"] or "", m["id"]))
    o = load_report(m["id"], meta)
    if not o.get("advies"):
        return None
    return {"id": m["id"], "datum": o.get("datum"), "schooljaar": m["schooljaar"], "type": m["titel"], "advies": o["advies"],
            "url": PDF_URL.format(m["id"])}


def geen_verslag():
    return {"id": None, "datum": None, "periode": None, "advies": None, "advies_tekst": None, "leerlingenbegeleiding": None,
            "gok": None, "scope": [], "addendum": None, "inbreuken": [], "ratings": [], "aanbevelingen": [],
            "schooljaar": None, "type": None, "url": None}


def historiek_van(meta):
    skip = ("BVH", "bewoonbaarheid", "HBO5", "controle")
    return sorted([{"schooljaar": v["schooljaar"], "titel": v["titel"], "url": PDF_URL.format(k), "id": k}
                   for k, v in meta.items() if not any(x in v["titel"] for x in skip)],
                  key=lambda x: (x["schooljaar"], x["id"]), reverse=True)


# ------------------------------------------------------------------ secundaire scholen
MAX_CAMPUS_M = 25000


def build_school(s):
    log("-", s["naam"])
    alle_nummers = s["nummers"] + s.get("partner", [])
    meta = report_meta(s["nummers"])
    rep, extra = verslagen_voor(s["naam"], meta, "so", s["campus"], s.get("campussen") or [], s.get("verslag"))
    historiek = historiek_van(meta)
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
    # een school met een opgegeven lijst campussen: enkel die vestigingen (een schoolnummer kan vestigingen in
    # verschillende gemeenten hebben; de verre zijn dan een aparte school)
    if s.get("campussen"):
        vestigingen = [v for v in vestigingen if adres_in(v["adres"], s["campussen"])]
    # enkel vestigingen in de buurt van de campus
    hoofd_loc = locate(s["campus"], s.get("coords"))
    dichtbij = []
    for v in vestigingen:
        try:
            loc = locate(v["adres"], s.get("coords"))
        except ValueError as e:
            log(f"   ! {e}, vestiging overgeslagen")
            continue
        v["_loc"] = loc
        if adres_in(v["adres"], [s["campus"]]) or haversine(hoofd_loc[0], hoofd_loc[1], loc[0], loc[1]) <= MAX_CAMPUS_M:
            dichtbij.append(v)
        else:
            log(f"   (vestiging {v['adres']} te ver, overgeslagen)")
    vestigingen = dichtbij
    per_adres = {v["adres"]: v for v in vestigingen}
    items_all = sorted({r["richting"] for v in vestigingen for g in v["groepen"] for r in g["rijen"]})

    campus_adres = s["campus"]
    if campus_adres not in per_adres:
        vestigingen.insert(0, {"adres": campus_adres, "vestigingsnr": "", "schoolnummers": s["nummers"], "groepen": []})
    campussen = []
    for v in vestigingen:
        loc = v.get("_loc") or locate(v["adres"], s.get("coords"))
        is_main = v["adres"] == campus_adres
        graden = sorted({g["titel"] for g in v["groepen"]})
        campussen.append({"adres": v["adres"], "lat": loc[0], "lon": loc[1], "hoofd": is_main, "graden": graden,
                          "partner": bool(v.get("partner")), "groepen": v["groepen"],
                          "schoolnummers": v["schoolnummers"]})
        log(f"   campus {v['adres']}")
    campussen.sort(key=lambda c: (not c["hoofd"], haversine(hoofd_loc[0], hoofd_loc[1], c["lat"], c["lon"])))
    main = campussen[0]
    eerste_graad = "A+B" if "1ste leerjaar B" in items_all and "1ste leerjaar A" in items_all else (
        "A" if "1ste leerjaar A" in items_all else ("B" if "1ste leerjaar B" in items_all else "geen"))
    eigen_graden = [g for c in campussen if not c["partner"] for g in c["graden"]]
    middenschool = bool(eigen_graden) and all(g.lower().startswith("1ste graad") for g in eigen_graden)
    log(f"   verslag {rep['datum']} {rep['advies']} ratings={len(rep['ratings'])} inbreuken={len(rep['inbreuken'])}")
    return {
        "id": s["id"], "niveau": "so", "naam": s["naam"], "nummers": s["nummers"], "net": s["net"], "adres": campus_adres,
        "lat": main["lat"], "lon": main["lon"],
        "fiche": {k: fiche.get(k) for k in ("telefoon", "e-mail", "website", "onderwijsnet", "directeur", "bestuur", "scholengemeenschap", "clb", "leersteuncentrum")},
        "verslag": rep, "extra_verslagen": extra, "historiek": historiek,
        "aanbod": items_all, "eerste_graad": eerste_graad, "middenschool": middenschool,
        "campussen": campussen,
        "onderwijsaanbod_url": API_INSTELLING.format(s["nummers"][0]),
    }


def so_rijen():
    """Alle Nederlandstalige gewone voltijdse secundaire scholen in Vlaanderen en Brussel: nummer → CSV-rijen
    (één rij per vestiging). Met --gebied enkel de nummers met een vestiging in die cirkel."""
    per = {}
    for r in oa_csv("hs=311", "secundair"):
        if "voltijds gewoon secundair" in (r.get("instellingstype") or "") and nederlandstalig(r):
            per.setdefault(int(r["schoolnummer"]), []).append(r)
    return {n: rows for n, rows in per.items() if any(in_gebied(r) for r in rows)}


def clusters(rows, max_m=SO_CLUSTER_M):
    """Vestigingen van één schoolnummer in groepen die bij elkaar liggen (elke vestiging hoogstens max_m van een
    andere in de groep). De groep met de hoofdzetel komt eerst."""
    rows = sorted(rows, key=lambda r: (r.get("hoofdzetel") != "True", int(r.get("intern_vplnummer") or 0)))
    groepen = []
    for r in rows:
        bij = [g for g in groepen if any(rij_m(r, x) <= max_m for x in g)]
        if not bij:
            groepen.append([r])
            continue
        bij[0].append(r)
        for g in bij[1:]:   # r verbindt twee groepen
            bij[0].extend(g)
            groepen.remove(g)
    return groepen


def auto_so_defs(n, rows, bezet=()):
    """De scholen van een schoolnummer dat niet (helemaal) in een handgemaakte lijst staat: één per groep
    vestigingen die bij elkaar liggen. Campus = de vestiging met een 1ste graad (daar begint een kind), anders die
    met het grootste aanbod. bezet = coördinaten van handgemaakte campussen van dit nummer: groepen binnen
    MAX_CAMPUS_M daarvan horen al bij die school."""
    fiche, vest = parse_instelling(n)

    def gewicht(v):
        return (any(g["titel"].lower().startswith("1ste graad") for g in v["groepen"]), sum(len(g["rijen"]) for g in v["groepen"]))
    groepen = clusters(rows)
    defs = []
    for i, g in enumerate(groepen):
        coords = csv_coords(g)
        if any(haversine(b[0], b[1], c[0], c[1]) <= MAX_CAMPUS_M for b in bezet for c in coords.values()):
            continue
        adressen = [r["adres"].strip() for r in g]
        kand = [v for v in vest if adres_in(v["adres"], adressen)] or (vest if len(groepen) == 1 else [])
        campus = max(kand, key=gewicht)["adres"] if kand else adressen[0]
        naam, sid = fiche.get("naam") or g[0]["naam"].strip(), f"s{n}"
        if i:   # een verre vestiging: eigen id en de gemeente (of straat) achter de naam
            sid = f"s{n}c{g[0].get('intern_vplnummer') or i}"
            plaats = (g[0].get("gemeente") or "").strip()
            if not plaats or plaats == (groepen[0][0].get("gemeente") or "").strip():
                plaats = (g[0].get("straat") or plaats).strip()
            naam = f"{naam} – {plaats}" if plaats else naam
        defs.append(dict(id=sid, naam=naam, nummers=[n], campus=campus, campussen=[v["adres"] for v in kand] or [campus],
                         net=net_label(fiche, g[0].get("net") or ""), coords=coords,
                         gemeente=(g[0].get("gemeente") or "").strip(), ver=bool(i),
                         gewicht=gewicht(max(kand, key=gewicht)) if kand else (False, 0)))
    return defs


# woorden die niets zeggen over wélke school het is (ook "1ste graad", "middenschool" en de gemeente niet)
ALGEMEEN = set("""go campus school scholen schoolgroep instituut college atheneum athenee lyceum middenschool bovenbouw
onderbouw secundair secundaire onderwijs so aso tso bso kso graad graden eerste tweede derde 1ste 2de 3de 1e 2e 3e ste de
en te van het der den op vrij vrije stedelijk stedelijke gemeentelijk gemeentelijke provinciaal provinciale technisch
technische sint st""".split())


def naam_woorden(d):
    naam = d["naam"].split(" – ")[0]
    naam = unicodedata.normalize("NFKD", naam).encode("ascii", "ignore").decode().lower()
    plaats = set(re.split(r"[^a-z0-9]+", unicodedata.normalize("NFKD", d.get("gemeente", "")).encode("ascii", "ignore").decode().lower()))
    return {w for w in re.split(r"[^a-z0-9]+", naam) if w and not w.isdigit() and w not in ALGEMEEN and w not in plaats}


def basisnaam(naam):
    """'Spes Nostra 2' → 'Spes Nostra', 'Klein Seminarie eerste graad' → 'Klein Seminarie' (de plaats achteraan blijft)."""
    kern, _, plaats = naam.partition(" – ")
    k, vorig = kern, None
    while k != vorig:
        vorig = k
        k = re.sub(r"[\s\-–]*\b(\d+(ste|de|e)?(\s*(en|-|&)\s*\d*(ste|de|e)?)?\s*graad(\s+so)?|eerste\s*graad\w*|bovenbouw|middenschool"
                   r"|e\.?g\.?|eg|ms)\s*$", "", k, flags=re.I)
        k = re.sub(r"[\s\-–]+\d+$", "", k).strip(" -–")
    if not zegt_iets(k):   # 'Vrije Middenschool 1' niet tot 'Vrije' inkorten, wel tot 'Vrije Middenschool'
        k = re.sub(r"[\s\-–]+\d+$", "", kern).strip(" -–")
    k = k or kern
    return f"{k} – {plaats}" if plaats else k


def zegt_iets(x):
    return any(w and w not in ALGEMEEN for w in re.split(r"[^a-z0-9]+", x.lower()))


def gemeenschappelijke_naam(g, noemer):
    """'kOsh A' … 'kOsh F' → 'kOsh'; zonder herkenbaar gemeenschappelijk begin de naam van de grootste, ingekort."""
    leden = [d for d in g if not d["ver"]] or g
    woorden = [d["naam"].split(" – ")[0].split() for d in leden]
    begin = []
    for ws in zip(*woorden):
        if len({w.lower() for w in ws}) > 1:
            break
        begin.append(ws[0])
    kort = " ".join(begin).strip(" -–")

    def enkel_volgnummer(d):   # de namen verschillen alleen in een nummer, een letter of de graad
        kern = d["naam"].split(" – ")[0]
        rest = kern[len(kort):].strip(" -–")
        return not rest or re.fullmatch(r"[A-Za-z]|\d+", rest) or basisnaam(kern) == kort
    plaats = noemer["naam"].partition(" – ")[2]
    if kort and zegt_iets(kort) and all(enkel_volgnummer(d) for d in leden):
        return basisnaam(f"{kort} – {plaats}" if plaats else kort)
    return basisnaam(noemer["naam"])


def samenvoegen(defs, max_m=100):
    """Sinds de modernisering heeft één campus vaak meerdere instellingsnummers (bv. een voor de 1ste graad en een
    voor de 2de en 3de graad, of 'Spes Nostra 1' en 'Spes Nostra 2'). Die worden één school met alle nummers, zodat ze
    niet dubbel in de ranking staan en het aanbod van de hele school meetelt. Samen = op dezelfde plek (max_m), van
    hetzelfde net en met een gemeenschappelijk naamwoord (of een van beide heeft alleen algemene woorden, zoals
    'GO! atheneum Avelgem' en 'GO! middenschool Avelgem'). Verschillende scholen op één campus (VABI en Klein
    Seminarie) blijven apart."""
    loc = [locate(d["campus"], d["coords"]) for d in defs]
    woorden = [naam_woorden(d) for d in defs]
    ouder = list(range(len(defs)))

    def wortel(i):
        while ouder[i] != i:
            ouder[i] = ouder[ouder[i]]
            i = ouder[i]
        return i
    rooster = {}   # cellen van ±110 m, zodat niet elk paar vergeleken moet worden
    for i, (la, lo) in enumerate(loc):
        rooster.setdefault((round(la * 1000), round(lo * 650)), []).append(i)
    for (cy, cx), ii in rooster.items():
        buren = [j for dy in (-1, 0, 1) for dx in (-1, 0, 1) for j in rooster.get((cy + dy, cx + dx), [])]
        for i in ii:
            for j in buren:
                if j <= i or defs[i]["net"] != defs[j]["net"] or set(defs[i]["nummers"]) & set(defs[j]["nummers"]):
                    continue
                if haversine(*loc[i], *loc[j]) > max_m:
                    continue
                if woorden[i] & woorden[j] or not woorden[i] or not woorden[j]:
                    ouder[wortel(j)] = wortel(i)
    groepen = {}
    for i in range(len(defs)):
        groepen.setdefault(wortel(i), []).append(defs[i])
    uit = []
    for g in groepen.values():
        if len(g) == 1:
            uit.append(g[0])
            continue
        hoofd = max(g, key=lambda d: (d["gewicht"][0], not d["ver"], d["gewicht"][1]))      # campus met een 1ste graad
        noemer = max(g, key=lambda d: (not d["ver"], d["gewicht"][1]))                       # het grootste aanbod
        naam = noemer["naam"] if len({d["naam"] for d in g}) == 1 else gemeenschappelijke_naam(g, noemer)
        rest = [d for d in g if d is not hoofd]
        log(f"   (samen als één school '{naam}': " + " + ".join(f"{d['naam']} [{d['nummers'][0]}]" for d in [hoofd] + rest) + ")")
        uit.append(dict(hoofd, naam=naam, nummers=list(dict.fromkeys(n for d in [hoofd] + rest for n in d["nummers"])),
                        campussen=list(dict.fromkeys(a for d in [hoofd] + rest for a in d["campussen"])),
                        coords={k: v for d in reversed(g) for k, v in d["coords"].items()},
                        ver=all(d["ver"] for d in g)))
    return uit


# ------------------------------------------------------------------ lagere scholen
def bao_defs():
    """Alle Nederlandstalige lagere scholen in Vlaanderen en Brussel, één per vestiging. Vestigingen vlak bij elkaar
    (< 400 m) blijven één school."""
    lager = [r for r in oa_csv("hs=211", "lager") if nederlandstalig(r) and in_gebied(r)]
    kleuter = oa_csv("hs=111", "kleuter")
    kl_adres = {(r["schoolnummer"], r["adres"].strip().lower()) for r in kleuter}
    kl_nr = {r["schoolnummer"] for r in kleuter}
    methode, methode_nr = {}, {}
    for code, naam in METHODES.items():
        for r in oa_csv(f"om={code}", f"methode_{code}"):
            methode[(r["schoolnummer"], r["adres"].strip().lower())] = naam
            methode_nr.setdefault(r["schoolnummer"], naam)
    per = {}
    for r in lager:
        per.setdefault(r["schoolnummer"], []).append(r)
    defs, gezien = [], {}
    for nr, rows in sorted(per.items(), key=lambda x: int(x[0])):
        rows.sort(key=lambda r: (r.get("hoofdzetel") != "True", int(r.get("intern_vplnummer") or 0)))
        groepen = []   # [hoofdrij, [rijen dichtbij]]
        for r in rows:
            for g in groepen:
                try:
                    d = rij_m(r, g[0])
                except ValueError:
                    d = 1e9
                if d < 400:
                    g[1].append(r)
                    break
            else:
                groepen.append([r, []])
        for i, (r, bij) in enumerate(groepen):
            adres = r["adres"].strip()
            key = (nr, adres.lower())
            kl = "ja" if key in kl_adres or any((nr, b["adres"].strip().lower()) in kl_adres for b in bij) else "elders" if nr in kl_nr else "nee"
            meth = methode.get(key) or (methode_nr.get(nr) if len(rows) == 1 else None)
            naam = r["naam"].strip()
            if i and naam == groepen[0][0]["naam"].strip():
                naam += f" – vestiging {r['straat'].strip()}"
            # twee instellingsnummers met dezelfde naam op dezelfde adressen of vlak bij elkaar (bv. Klim): één school tonen
            adressen = {adres.lower()} | {b["adres"].strip().lower() for b in bij}

            def vlakbij(x):
                try:
                    return rij_m(r, x) < 60
                except ValueError:
                    return False
            basis = r["naam"].strip().lower()   # zonder ' – vestiging …'
            if any(adressen & a or vlakbij(x) for a, x in gezien.get(basis, [])):
                log(f"   ({naam}, nummer {nr}: zelfde school als een eerder nummer, overgeslagen)")
                continue
            gezien.setdefault(basis, []).append((adressen, r))
            defs.append(dict(id=f"b{nr}" if i == 0 else f"b{nr}v{r.get('intern_vplnummer') or i}", nummer=int(nr), naam=naam,
                             adres=adres, bij=[b["adres"].strip() for b in bij], csv_net=r.get("net") or "",
                             kleuter=kl, methode=meth, soort=r.get("instellingstype") or "", coords=csv_coords([r] + bij),
                             postcode=(r.get("postcode") or "").strip()))
    return defs


def build_bao(e, gedeeld):
    log("-", e["naam"])
    nr = e["nummer"]
    if nr not in gedeeld:   # fiche en lijst van verslagen gelden voor alle vestigingen van een school
        fiche, _ = parse_instelling(nr)
        meta = report_meta([nr])
        gedeeld[nr] = (fiche, meta, historiek_van(meta))
    fiche, meta, historiek = gedeeld[nr]
    # het verslag hangt af van de vestiging: een school kan per vestiging een eigen doorlichtingseenheid hebben
    rep, extra = verslagen_voor(e["naam"], meta, "bao", e["adres"], e["bij"])
    log(f"   verslag {rep['datum']} {rep['advies']} ratings={len(rep['ratings'])}")
    campussen = []
    for adres in [e["adres"]] + e["bij"]:
        try:
            lat, lon = locate(adres, e["coords"])
        except ValueError as err:
            log(f"   ! {err}")
            continue
        campussen.append({"adres": adres, "lat": lat, "lon": lon, "hoofd": adres == e["adres"], "graden": [],
                          "partner": False, "groepen": [], "schoolnummers": [nr]})
    if not campussen or not campussen[0]["hoofd"]:
        raise ValueError(f"adres niet gevonden: {e['adres']}")
    return {
        "id": e["id"], "niveau": "bao", "naam": e["naam"], "nummers": [nr], "net": net_label(fiche, e["csv_net"]),
        "adres": e["adres"], "lat": campussen[0]["lat"], "lon": campussen[0]["lon"],
        "fiche": {k: fiche.get(k) for k in ("telefoon", "e-mail", "website", "onderwijsnet", "directeur", "bestuur", "scholengemeenschap", "clb", "leersteuncentrum")},
        "verslag": rep, "extra_verslagen": extra, "historiek": historiek, "aanbod": [], "campussen": campussen,
        "methode": e["methode"], "kleuter": e["kleuter"], "lager_alleen": "autonome lagere" in e["soort"].lower(),
        "infomomenten": [], "onderwijsaanbod_url": API_INSTELLING.format(nr),
        # aanmelden: in Gent centraal via Kies een school regio Gent; elders verschilt het per gemeente
        "gent": e["postcode"].isdigit() and int(e["postcode"]) in GENT_POSTCODES,
    }


# ------------------------------------------------------------------ uitvoer
LICHT_VERSLAG = ("id", "datum", "advies", "leerlingenbegeleiding", "schooljaar", "type", "url", "scores_uit")


def licht(s):
    """Wat de overzichtspagina nodig heeft; de rest staat in web/fiche/<id>.json."""
    out = {k: v for k, v in s.items() if k not in ("verslag", "extra_verslagen", "historiek", "aanbod", "fiche", "campussen")}
    v = s["verslag"]
    # werd de school in meerdere eenheden doorgelicht (extra_verslagen), dan tellen alle scores mee en geldt het
    # strengste advies
    alle = [v] + list(s.get("extra_verslagen") or [])
    streng = {"ongunstig": 3, "gunstig_met_tekorten": 2, "gunstig": 1}
    adviezen = [x.get("advies") for x in alle if x.get("advies") in streng]
    out["verslag"] = {k: v.get(k) for k in LICHT_VERSLAG} | {
        "advies": max(adviezen, key=streng.get) if adviezen else v.get("advies"),
        "ratings": [{"sectie": r["sectie"], "criterium": r["criterium"], "score": r["score"]} for x in alle for r in x.get("ratings") or []],
        "aantal_verslagen": len(alle),
        "telling": aanbeveling_telling(v.get("aanbevelingen"))}
    # voor de bronvermelding in de vergelijkingstabel: een latere opvolging en de bijkomende verslagen
    if v.get("opvolging"):
        out["verslag"]["opvolging"] = {k: v["opvolging"].get(k) for k in ("schooljaar", "advies", "url")}
    if s.get("extra_verslagen"):
        out["verslag"]["extra"] = [{k: x.get(k) for k in ("datum", "schooljaar", "type", "url")} for x in s["extra_verslagen"]]
    out["campussen"] = [{k: c[k] for k in ("adres", "lat", "lon", "hoofd", "partner")} for c in s["campussen"]]
    out["website"] = (s.get("fiche") or {}).get("website")
    return out


def zwaar(s):
    return {"id": s["id"], "verslag": s["verslag"] | {"telling": aanbeveling_telling(s["verslag"].get("aanbevelingen"))},
            "extra_verslagen": s.get("extra_verslagen") or [],
            "historiek": s.get("historiek") or [], "aanbod": s.get("aanbod") or [], "fiche": s.get("fiche") or {},
            "campussen": [{"groepen": c.get("groepen") or [], "graden": c.get("graden") or [], "schoolnummers": c.get("schoolnummers") or []}
                          for c in s["campussen"]]}


def write_atomic(path, text):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


# Middelbaar: standaard de 30 dichtstbijzijnde scholen; een echte fietsroute voor de 40 dichtstbijzijnde (de rest
# blijft een schatting), zodat een bezoeker de gratis routeserver niet met honderden aanvragen belast.
SO_AFSTAND = {"fiets_max_km": 20, "fiets_ok_km": 2.5, "km_opties": [5, 8, 12, 16, 20, 25], "dichtst_opties": [20, 30, 50],
              "km_standaard": "n30", "route_max": 40}
BAO_LIJST = {
    "titel": "Lagere scholen", "kort": "Lagere school", "niveau": "bao",
    "uitleg": "Alle lagere scholen in Vlaanderen en de Nederlandstalige in Brussel (officieel register van Onderwijsaanbod). "
              "De ranking weegt de doorlichting en de afstand en veiligheid van de weg naar school; filter op net, "
              "onderwijsmethode en kleuterschool.",
    "aanbod_label": None, "aanbod_uitleg": None,
    # standaard de 20 dichtstbijzijnde scholen: een vaste straal geeft op het platteland te weinig scholen
    "fiets_max_km": 5, "fiets_ok_km": 0.8, "km_opties": [1, 2, 3, 5], "dichtst_opties": [10, 20, 30], "km_standaard": "n20",
    # enkel voor de dichtstbijzijnde wordt een echte route berekend, de rest blijft een schatting
    "route_max": 30,
}
STEM_MIN = 40   # automatische STEM-lijst: vanaf 40 punten (Wetenschappen-Wiskunde alleen is al 40) of 2A STEM-wetenschappen


def stem_auto(aanbod):
    score, _ = stem_profiel(aanbod)
    return score >= STEM_MIN or "2a stem-wetenschappen (meer conceptueel)" in {a.lower() for a in aanbod}


def iw_auto(aanbod):
    return "technologische wetenschappen" in {a.lower() for a in aanbod}


def s_insp(v):
    """Dezelfde inspectiescore als SV.derive in common.js (zonder de neutrale waarde): voor de neutrale waarde van
    een lijst, berekend over heel Vlaanderen zodat ze niet afhangt van welke scholen een bezoeker geladen heeft."""
    R = [r["score"] for r in v.get("ratings") or []]
    T = v.get("telling")
    n_t = sum(T.values()) if T else 0
    if R:
        m = sum(R) / len(R)
    elif n_t >= 3:
        m = (3 * T["borgen"] + 2 * T["kansen"] + T["tekorten"]) / n_t
    else:
        return None
    adv = v.get("advies")
    return max(0.0, min(100.0, (m - 1) / 3 * 100 + (8 if adv == "gunstig" else -20 if adv == "ongunstig" else 0)))


def mediaan(xs):
    xs = sorted(xs)
    if not xs:
        return None
    h = len(xs) // 2
    return xs[h] if len(xs) % 2 else (xs[h - 1] + xs[h]) / 2


def tegel(niveau, lat, lon):
    g = TEGELS[niveau]["grootte"]
    return f"{math.floor(lat / g[0])}_{math.floor(lon / g[1])}"


def kandidaten(meta, niveau):
    return sorted([m for m in meta.values() if "doorlichting" in m["titel"].lower() and not VERSLAG_SKIP.search(m["titel"])
                   and re.search(rf"\(([a-z]+\+)*{niveau}(\+[a-z]+)*\)", m["titel"])],
                  key=lambda m: (m["schooljaar"] or "", m["id"]), reverse=True)


def voorbereiden(so_nummers, bao_nummers):
    """Alles wat per schoolnummer opgevraagd wordt, eerst met een paar threads in de cache zetten: de fiche met het
    studieaanbod, de lijst met verslagen en het recentste doorlichtingsverslag. Daarna loopt de build zelf vooral
    uit de cache."""
    alle = sorted(set(so_nummers) | set(bao_nummers))
    prefetch([(API_INSTELLING.format(n), f"instelling/{n}.html", {}) for n in alle], label="Schoolfiches")
    ok_json = lambda x: x.lstrip()[:1] in ("{", "[", '"')
    prefetch([(API_VERSLAGEN.format(n), f"verslagen/{n}.json", {"tries": 5, "check": ok_json}) for n in alle], label="Verslaglijsten")
    pdfs = []
    voortgang("Verslagen (PDF)", 0, 0, "kiezen welke verslagen nodig zijn", altijd=True)
    for niveau, nummers in (("so", so_nummers), ("bao", bao_nummers)):
        for n in nummers:
            try:
                kand = kandidaten(report_meta([n]), niveau)
            except Exception:   # noqa: BLE001 – de build meldt het later
                continue
            if kand:
                pdfs.append((PDF_URL.format(kand[0]["id"]), f"pdf/{kand[0]['id']}.pdf", {"binary": True}))
    prefetch(pdfs, label="Verslagen (PDF)")


def main():
    vandaag = datetime.date.today()
    t0 = time.time()
    if GEBIED:
        log(f"TESTBUILD: enkel scholen binnen {GEBIED[2]:g} km van {GEBIED[0]}, {GEBIED[1]}")
    voortgang("Register", 0, 1, "officiële scholenlijsten en infomomenten van Onderwijskiezer", altijd=True)
    ok_info = load_ok_infomomenten()
    so_per = so_rijen()
    bao_lijst = bao_defs()
    voortgang("Register", 1, 1, f"{len(so_per)} secundaire en {len(bao_lijst)} lagere scholen", altijd=True)
    log(f"Register: {len(so_per)} secundaire scholen (schoolnummers), {len(bao_lijst)} lagere scholen (vestigingen)")

    # handgemaakte lijsten (Gent en omgeving): enkel de scholen in het gebied (testbuild)
    alle_rijen = [r for rows in so_per.values() for r in rows]
    for L in LIJSTEN.values():
        for s in L["scholen"]:
            nrs = set(s["nummers"] + s.get("partner", []))
            s.setdefault("coords", csv_coords([r for r in alle_rijen if int(r["schoolnummer"]) in nrs]))
    hand = {key: [s for s in L["scholen"] if not GEBIED or haversine(GEBIED[0], GEBIED[1], *locate(s["campus"], s["coords"])) <= GEBIED[2] * 1000]
            for key, L in LIJSTEN.items()}
    voorbereiden(set(so_per) | {n for ss in hand.values() for s in ss for n in s["nummers"] + s.get("partner", [])},
                 {e["nummer"] for e in bao_lijst})
    log(f"Voorbereid in {(time.time() - t0) / 60:.0f} min")

    gebouwd, fouten = {}, []

    def bouw(s):
        if s["id"] not in gebouwd:
            try:
                b = build_school(s)
                koppel_infomomenten(b, s, ok_info, vandaag)
            except Exception as e:   # één school met rare gegevens mag de rest niet tegenhouden
                log(f"   ! {s['naam']} ({s['id']}) overgeslagen: {type(e).__name__}: {e}")
                fouten.append(f"{s['naam']} ({s['id']}): {type(e).__name__}: {e}")
                gebouwd[s["id"]] = None
                return None
            gebouwd[s["id"]] = b
        return gebouwd[s["id"]]

    # de handgemaakte scholen eerst; hun schoolnummers krijgen rond die campussen geen automatische school
    lijsten, per_nr, bezet = {}, {}, {}
    n_hand, i_hand = sum(len(ss) for ss in hand.values()), 0
    for key, ss in hand.items():
        log(f"=== {LIJSTEN[key]['titel']} (met de hand nagekeken, Gent en omgeving)")
        for s in ss:
            voortgang("Gentse lijsten", i_hand, n_hand, s["naam"])
            i_hand += 1
            if bouw(s):
                for n in s["nummers"] + s.get("partner", []):
                    per_nr.setdefault(n, s)
                    bezet.setdefault(n, []).append((gebouwd[s["id"]]["lat"], gebouwd[s["id"]]["lon"]))
    voortgang("Gentse lijsten", n_hand, n_hand, "klaar", altijd=True)
    log("=== Alle secundaire scholen")
    pool = []
    for sid in dict.fromkeys(s["id"] for s in per_nr.values()):   # één handgemaakte school per nummer, in volgorde
        pool.append(gebouwd[sid])
    hand_ids = {b["id"] for b in pool}
    so_defs = []
    for n, rows in sorted(so_per.items()):
        try:
            so_defs += auto_so_defs(n, rows, bezet.get(n, []))
        except Exception as e:   # noqa: BLE001
            log(f"   ! schoolnummer {n} overgeslagen: {type(e).__name__}: {e}")
            fouten.append(f"schoolnummer {n}: {type(e).__name__}: {e}")
    n_voor = len(so_defs)
    so_defs = samenvoegen(so_defs)
    log(f"   {n_voor} campussen van {len(so_per)} schoolnummers → {len(so_defs)} scholen na samenvoegen")
    for i, s in enumerate(so_defs):
        if i % 50 == 0:
            log(f"   [{i}/{len(so_defs)} scholen, {(time.time() - t0) / 60:.0f} min]")
        voortgang("Middelbare scholen", i, len(so_defs), f"{s['naam']} (schoolnummer {', '.join(map(str, s['nummers']))})")
        b = bouw(s)
        if b and b["id"] not in hand_ids:
            pool.append(b)

    voortgang("Middelbare scholen", len(so_defs), len(so_defs), "klaar", altijd=True)

    def entry(b, prof):
        score, tags = prof(b["aanbod"])
        return {"id": b["id"], "aanbod_score": score, "aanbod_richtingen": tags}
    for key, prof, auto in (("stem", stem_profiel, stem_auto), ("iw", iw_profiel, iw_auto)):
        L = LIJSTEN[key]
        entries = [entry(gebouwd[s["id"]], prof) for s in hand[key] if gebouwd.get(s["id"])]
        entries += [entry(b, prof) for b in pool if b["id"] not in hand_ids and auto(b["aanbod"])]
        log(f"   {L['titel']}: {len(entries)} scholen")
        lijsten[key] = (SO_AFSTAND | {k: L[k] for k in ("titel", "kort", "uitleg", "aanbod_label", "aanbod_uitleg", "fiets_max_km")}
                        | {"niveau": "so", "scholen": entries})
    for key, I in INTERESSES.items():
        entries = []
        for b in pool:
            score, tags = interesse_profiel(b["aanbod"], I["regels"])
            if score >= INTERESSE_MIN:
                entries.append({"id": b["id"], "aanbod_score": score, "aanbod_richtingen": tags})
        log(f"   {I['titel']}: {len(entries)} scholen")
        lijsten[key] = SO_AFSTAND | {k: I[k] for k in ("titel", "kort", "uitleg", "aanbod_label", "aanbod_uitleg")} | {"niveau": "so", "scholen": entries}

    lijsten["alle"] = SO_AFSTAND | {"titel": "Alle middelbare scholen", "kort": "Alle", "niveau": "so", "aanbod_label": None, "aanbod_uitleg": None,
                                    "uitleg": "Alle gewone secundaire scholen in Vlaanderen en de Nederlandstalige in Brussel, ook de technische en "
                                              "beroepsscholen die in geen interesse vallen. Hier telt het studieaanbod niet mee in de score.",
                                    "scholen": [{"id": b["id"]} for b in pool]}
    log(f"   Alle middelbare scholen: {len(pool)}")

    log("=== Lagere scholen")
    gedeeld, bao = {}, []
    for i, e in enumerate(bao_lijst):
        if i % 100 == 0:
            log(f"   [{i}/{len(bao_lijst)} lagere scholen, {(time.time() - t0) / 60:.0f} min]")
        voortgang("Lagere scholen", i, len(bao_lijst), e["naam"])
        try:
            b = build_bao(e, gedeeld)
            gebouwd[b["id"]] = b
            bao.append({"id": b["id"]})
        except Exception as err:
            log(f"   ! {e['naam']} overgeslagen: {type(err).__name__}: {err}")
            fouten.append(f"{e['naam']} ({e['id']}): {type(err).__name__}: {err}")
    voortgang("Lagere scholen", len(bao_lijst), len(bao_lijst), "klaar", altijd=True)
    lijsten["bao"] = BAO_LIJST | {"scholen": bao}
    gebouwd = {i: b for i, b in gebouwd.items() if b}
    # scholen die in geen enkele lijst staan (bv. een handgemaakte IW-school die ook automatisch bestaat), niet uitschrijven
    in_lijst = {e["id"] for L in lijsten.values() for e in L["scholen"]}
    gebouwd = {i: b for i, b in gebouwd.items() if i in in_lijst}
    voortgang("Schrijven", 0, 1, "data.js, regio's en fiches", altijd=True)
    schrijf(lijsten, gebouwd, vandaag)
    voortgang("Schrijven", 1, 1, f"{len(gebouwd)} scholen", altijd=True)
    if fouten:
        log(f"{len(fouten)} scholen overgeslagen:")
        for f in fouten:
            log("   " + f)
    log(f"Klaar in {(time.time() - t0) / 60:.0f} min")


def schrijf(lijsten, gebouwd, vandaag):
    """Schrijft web/data.js (lijsten en instellingen, zonder scholen), de scholen per tegel in web/regio/ (de pagina
    laadt enkel de tegels rond het adres), een fiche per school in web/fiche/ en web/regio/overzicht.json (namen
    voor de beheerpagina en de verversing)."""
    versie = time.strftime("%Y%m%d%H%M%S")
    lt = {i: licht(b) for i, b in gebouwd.items()}
    # neutrale inspectiescore per lijst (mediaan van de scholen met scores), over heel Vlaanderen
    for L in lijsten.values():
        L["neutraal"] = mediaan([x for x in (s_insp(lt[e["id"]]["verslag"]) for e in L["scholen"]) if x is not None])
        L["aantal"] = len(L["scholen"])
    # data.js compact houden: de namen van onderdelen en criteria staan één keer in 'namen', een score is
    # [onderdeel, criterium, score] met de plaats in die lijst (common.js zet ze terug om)
    namen = {}
    for sch in lt.values():
        sch["verslag"]["ratings"] = [[namen.setdefault(r["sectie"], len(namen)), namen.setdefault(r["criterium"], len(namen)), r["score"]]
                                     for r in sch["verslag"]["ratings"]]
    per_school = {}   # id → {lijst: entry}
    for key, L in lijsten.items():
        for e in L["scholen"]:
            per_school.setdefault(e["id"], {})[key] = e
    tegels = {}       # bestandsnaam → {"scholen": {...}, "lijsten": {...}}
    for i, s in lt.items():
        niveau = s["niveau"]
        t = tegels.setdefault(f"{niveau}_{tegel(niveau, s['lat'], s['lon'])}", {"scholen": {}, "lijsten": {}})
        t["scholen"][i] = s
        for key, e in per_school.get(i, {}).items():
            t["lijsten"].setdefault(key, []).append(e)
    meta_lijsten = {k: {x: y for x, y in L.items() if x != "scholen"} for k, L in lijsten.items()}
    out = {"gegenereerd": time.strftime("%Y-%m-%d"), "formaat": FORMAAT, "versie": versie,
           "fiets_kmu": FIETS_KMU, "wandel_kmu": WANDEL_KMU, "penalty": PENALTY, "kas_penalty": KAS_PENALTY, "via_punten": VIA_PUNTEN,
           "infomomenten_bron": OK_INFO_PAGINA, "aanmelden_bao": AANMELDEN_BAO, "aanmelden_bao_info": AANMELDEN_BAO_INFO,
           "aanmelden_info": AANMELDEN_INFO,
           "niveaus": {"so": {"titel": "Middelbare school", "lijsten": [k for k in lijsten if lijsten[k]["niveau"] == "so"]},
                       "bao": {"titel": "Lagere school", "lijsten": ["bao"]}},
           "lijsten": meta_lijsten, "namen": list(namen),
           "tegels": {n: dict(T, bestanden=sorted(k.split("_", 1)[1] for k in tegels if k.startswith(n + "_"))) for n, T in TEGELS.items()},
           "aantal_scholen": {n: sum(1 for s in lt.values() if s["niveau"] == n) for n in TEGELS}}
    # eerst de fiches en tegels, dan data.js; elk bestand eerst naast het echte geschreven, zodat de webserver
    # nooit een half bestand uitserveert. Fiches en tegels die er niet meer zijn, gaan daarna weg.
    os.makedirs(FICHE_DIR, exist_ok=True)
    os.makedirs(REGIO_DIR, exist_ok=True)
    for i, b in gebouwd.items():
        write_atomic(os.path.join(FICHE_DIR, f"{i}.json"),
                     json.dumps(zwaar(b) | {"licht": lt[i], "lijsten": per_school.get(i, {})}, ensure_ascii=False, separators=(",", ":")))
    for naam, t in tegels.items():
        write_atomic(os.path.join(REGIO_DIR, f"{naam}.json"), json.dumps(t, ensure_ascii=False, separators=(",", ":")))
    komend = sum(1 for s in lt.values() for m in s.get("infomomenten") or [] if m.get("datum", "") >= vandaag.isoformat())
    overzicht = {"gegenereerd": out["gegenereerd"], "versie": versie,
                 "lijsten": {k: L["titel"] for k, L in lijsten.items()}, "kort": {k: L.get("kort") for k, L in lijsten.items()},
                 "aantal": {k: len(L["scholen"]) for k, L in lijsten.items()},
                 "scholen": {f"{k}:{e['id']}": lt[e["id"]]["naam"] for k, L in lijsten.items() for e in L["scholen"]},
                 "komend": komend}
    write_atomic(os.path.join(REGIO_DIR, "overzicht.json"), json.dumps(overzicht, ensure_ascii=False, separators=(",", ":")))
    write_atomic(OUT, "window.SCHOOL_DATA = " + json.dumps(out, ensure_ascii=False, separators=(",", ":")) + ";\n")
    for name in os.listdir(FICHE_DIR):
        if name.endswith(".json") and name[:-5] not in gebouwd:
            os.remove(os.path.join(FICHE_DIR, name))
    for name in os.listdir(REGIO_DIR):
        if name.endswith(".json") and name != "overzicht.json" and name[:-5] not in tegels:
            os.remove(os.path.join(REGIO_DIR, name))
    grootte = sum(os.path.getsize(os.path.join(REGIO_DIR, f)) for f in os.listdir(REGIO_DIR))
    log(f"Geschreven: {OUT} ({os.path.getsize(OUT) // 1024} kB), {len(tegels)} tegels ({grootte // 1024} kB) en {len(gebouwd)} fiches")


if __name__ == "__main__":
    main()
