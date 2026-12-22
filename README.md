# Woar stéék ek mijne klêne op schol

*Gents voor: waar doe ik mijn kind op school?*

Een kleine webapp die middelbare scholen in Gent en omgeving vergelijkt voor een kind met interesse in wiskunde en wetenschappen. Je geeft je eigen adres in. De app combineert dan drie dingen tot één ranking:

- **het oordeel van de onderwijsinspectie** uit het recentste doorlichtingsverslag;
- **het studieaanbod** in wiskunde, wetenschappen en STEM;
- **de fietsroute** van jouw adres naar de school: afstand, reistijd en hoe veilig de route is.

Hoe zwaar elk van de drie weegt, kies je zelf met schuifjes.

Er zijn twee lijsten (tabs):

| Lijst | Scholen | Selectie |
|---|---|---|
| **STEM A-stroom** | 24 | Scholen met een wiskunde- of wetenschapsaanbod in Gent en de ruimere omgeving (o.a. Melle, De Pinte, Wetteren, Deinze, Oostakker, Lochristi). De meeste hebben enkel A-stroom in de eerste graad; EDUGO De Toren en EDUGO Lochristi hebben ook een B-stroom, en een filter verbergt die. |
| **Industriële wetenschappen** | 13 | Scholen die *Technologische wetenschappen* aanbieden, de opvolger van Industriële wetenschappen. Ook scholen met een B-stroom; een filter verbergt die. Naast Gent ook Merelbeke, Lievegem, Wetteren, Zelzate, Deinze, Aalter en Eeklo. |

De lijsten zijn met de hand samengesteld en staan in `build_data.py` (`LIJSTEN`).

## Wat je te zien krijgt

**Overzichtspagina** — drie tabs:
- **Ranking**: gewichten en filters, de ranking met per school de bijdrage van elk criterium, de eerste graad (eigen 1ste graad of een aparte middenschool) en het eerstvolgende bezoekmoment, de shortlist (vink 2 tot 4 scholen aan) en de kaart met de fietsroute in kleur:
  - groen = afgescheiden fietspad of autovrij;
  - geel = rustige straat;
  - oranje = drukkere weg;
  - rood = hoofdweg zonder fietspad;
  - stippellijn = kasseien of onverhard.
- **Bezoeken**: een kalender met de komende infomomenten en opendeurdagen van de scholen in de lijst.
- **Vergelijking**: alle fietsroutes naast elkaar, de inspectie-oordelen per criterium, een spreidingsdiagram van kwaliteit tegenover fietsafstand, en de uitleg bij de scores.

**Schoolfiche** (klik *Fiche →*) — contact en scores blijven bovenaan; de rest staat in tabs:
- **Bezoeken**: infomomenten en opendeurdagen, met uur, plaats en bron.
- **Fietsroute**: routebeschrijving per straat en routeprofiel. Elke campus kan apart gekozen worden.
- **Doorlichting**: de beoordelingen met de tekst van de inspectie, een vergelijking met het gemiddelde van de lijst, aanbevelingen, eventuele inbreuken en de link naar de PDF.
- **Aanbod**: het studieaanbod per campus.

Filters: maximale fietsafstand, B-stroom verbergen, technische scholen tonen en *enkel scholen met een eigen 1ste graad*. Een filter dat in de gekozen lijst niets doet, wordt niet getoond.

Licht en donker thema; gewichten en adres worden in de browser onthouden. Op een gsm past de ranking op het scherm; de uitleg bij een balk of score verschijnt door erop te tikken.

## Starten

Nodig: **Python 3.9 of nieuwer**. De site zelf heeft geen extra pakketten nodig, enkel de standaardbibliotheek. Het project heeft één venv voor alles, met daarin ook `paramiko` voor het deployscript:

```powershell
py -3 -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
```

```bash
python launcher.py
```

De launcher start een lokale webserver en opent `http://127.0.0.1:8765/index.html` in je browser. Vul rechtsboven je adres in en klik op **Bereken**.

- **Eerste keer:** de ranking verschijnt meteen, met een geschatte afstand (≈). Scholen met een geschatte route staan grijs. Intussen worden de fietsroutes naar alle scholen berekend; elke route die binnenkomt, vervangt de schatting en de rij krijgt haar kleur. Dat duurt meestal 1 à 3 minuten, want de gratis routeserver vertraagt bij drukte. Lukt een route niet, dan blijft de schatting staan en kan je onder het adresvak *opnieuw proberen*.
- **Daarna:** de routes worden onthouden in de browser, en een week lang in `data/cache/`.

Opties:

```bash
python launcher.py --port 9000          # andere poort
python launcher.py --no-browser         # geen browser openen
python launcher.py --host 0.0.0.0       # ook bereikbaar vanaf andere toestellen in je netwerk
python launcher.py --strict-port        # stoppen als de poort bezet is i.p.v. een andere te kiezen
python launcher.py --rebuild            # eerst alle schooldata opnieuw ophalen (zie hieronder)
python launcher.py --cache-days 3       # berekende routes na 3 dagen wissen i.p.v. 7 (0 = nooit)
python launcher.py --host 127.0.0.1 --port 8767 --strict-port --no-browser   # zoals op de Raspberry Pi
```

## Beheerpagina

Op `/admin` staan bezoekersstatistieken, zoals bij de hockeysite:
- bezoekers en paginaweergaven per dag, uur en weekdag;
- welke lijst en welke schoolfiches het meest bekeken worden;
- hoeveel vertrekadressen er ingegeven werden, en hoeveel fietsroutes nieuw berekend werden of uit de cache kwamen, met de gemiddelde rekentijd;
- toestel, browser en besturingssysteem;
- de server zelf: hoe lang hij draait en hoe groot de routecache is.

Je kiest de periode: 7, 30 of 90 dagen of alles. Elk cijfer wordt vergeleken met de periode ervoor.

De pagina zit achter een wachtwoord. Dat staat niet in de code, want de repository is publiek. Je geeft het mee via een omgevingsvariabele:

```powershell
$env:SCHOOLVERGELIJK_ADMIN_PASSWORD = "..."; python launcher.py
```

Zonder wachtwoord staat `/admin` uit. Op de Pi vul je het wachtwoord in het deployvenster in (*Admin password*). Het komt dan in `/etc/schoolvergelijk.env`, dat alleen root kan lezen.

Inloggen blijft 12 uur geldig. Na 5 foute pogingen in 10 minuten wordt dat adres even geblokkeerd. De cijfers staan in `data/stats.json` (niet in git) en blijven 400 dagen bewaard; de cijfers per toestel 90 dagen.

> De pagina's werken alleen via de launcher. Rechtstreeks openen kan niet, want de fietsroutes worden berekend door de kleine API in `launcher.py`.

## Schooldata verversen

`web/data.js` bevat de schooldata en is al gegenereerd. Wil je ze vernieuwen, bijvoorbeeld na nieuwe doorlichtingen:

```bash
python build_data.py           # hergebruikt wat al in data/cache staat
python build_data.py --fresh   # alles opnieuw downloaden
```

Dit vraagt **`pdftotext`** (Poppler) om de doorlichtingsverslagen te lezen:

| Systeem | Installatie |
|---|---|
| Windows | Zit bij Git for Windows (`C:\Program Files\Git\mingw64\bin`) |
| Debian/Ubuntu | `sudo apt install poppler-utils` |
| macOS | `brew install poppler` |

Het script doet het volgende:

1. haalt per school de lijst met doorlichtingsverslagen op en download het gekozen verslag (PDF);
2. leest daaruit de periode, het advies, de beoordelingen per criterium met hun tekst, de aanbevelingen en de inbreuken;
3. haalt de schoolfiche op: contact, campussen en studieaanbod per campus;
4. zoekt de coördinaten van elke campus op;
5. haalt infomomenten en opendeurdagen op bij Onderwijskiezer, en vult aan via de schoolwebsite als die bron niets vermeldt;
6. schrijft alles naar `web/data.js`.

Fietsroutes zitten niet in `data.js`: die hangen af van het adres van de gebruiker.

## Hoe de scores berekend worden

**Inspectieoordeel.** Sinds 2023 beoordeelt de inspectie op vier niveaus: *beneden*, *benadert*, *volgens* of *overstijgt de verwachting* (1–4).
- De score is het gemiddelde van alle beoordeelde criteria, herschaald naar 0–100.
- Daarbij komt +8 voor een gunstig advies, 0 voor *gunstig met tekorten* en −20 voor een ongunstig advies.
- Oudere verslagen hebben geen schaal. Die scholen krijgen een neutrale score: de mediaan van de scholen met een nieuw verslag in dezelfde lijst (nu 59 voor STEM en 49 voor IW), of 20 punten minder bij een ongunstig advies. Zo scoort een school die lang niet doorgelicht is als een doorsnee school, niet lager.

**Studieaanbod.** Punten voor relevante richtingen: Wetenschappen-wiskunde, de andere wiskunderichtingen, 2A STEM-wetenschappen, (bio)technologische STEM-richtingen, …
- Voor de IW-lijst levert Technologische wetenschappen 60 punten op.
- De regels staan in `stem_profiel` en `iw_profiel` in `build_data.py`.

**Fietsroute.** De route komt van [BRouter](https://brouter.de) met het profiel *trekking*. Elk stuk wordt ingedeeld op basis van de OpenStreetMap-wegkenmerken. Daaruit volgt een **gevoelsafstand**: elke meter telt, maar onveilige meters tellen zwaarder.

| Type weg | Een meter telt als |
|---|---|
| Afgescheiden fietspad / autovrij | 1 |
| Rustige straat | 1 + 0,3 × q |
| Drukkere weg | 1 + 1,0 × q |
| Hoofdweg zonder fietspad | 1 + 2,0 × q |
| Kasseien / onverhard | + 0,2 × q extra |

- *q* is de schuif "kwaliteit van de fietsroute telt": 0 = alleen afstand, 1 = standaard, 2 = zwaar.
- Een gevoelsafstand van 2,5 km of minder geeft 100 punten. Bij 20 km of meer (22 km voor de IW-lijst) zijn het 0 punten.
- Een korte route wint dus, tenzij ze over slechte wegen gaat.
- De reistijd is gerekend aan 14 km/u.
- Zolang een route niet berekend is, wordt ze geschat: de afstand in vogelvlucht × 1,25, met een gevoelsafstand die 27 % hoger ligt (bij q = 1). Dat zijn de medianen van 121 routes rond Gent. Zodra er minstens drie echte routes vanaf het adres zijn, rekent de schatting met hun medianen.

**Doorsteken.** Fietsers mogen over het terrein van AZ Sint-Lucas. BRouter kent die doorsteek niet. Daarom wordt voor elke route ook een variant via dat punt berekend, als dat geen duidelijke omweg is. Die variant wordt gekozen als hij minstens 20 m gevoelsafstand wint. Extra doorsteken voeg je toe in `VIA_PUNTEN` in `build_data.py`.

**Straatnamen** in de routebeschrijving komen van de Overpass API (OpenStreetMap). Is die dienst druk, dan wordt na 45 seconden zonder straatnamen verder gegaan.

## Projectstructuur

```
launcher.py      webserver + API (/api/health, /api/suggest, /api/geocode, /api/route) + /admin
admin.py         bezoekersstatistieken, login en de beheerpagina
build_data.py    verzamelt schooldata -> web/data.js; bevat ook de route-analyse
web/
  index.html     overzichtspagina          app.js     logica overzicht
  school.html    schoolfiche               school.js  logica fiche
  common.js      gedeeld: adres, routes, scores, header
  style.css      opmaak (licht/donker)
  data.js        gegenereerde schooldata
data/cache/      downloads en berekende routes (niet in git)
data/stats.json  bezoekersstatistieken (niet in git)
deploy/          upload naar de Raspberry Pi (zie deploy/SETUP.md)
```

De webpagina's gebruiken [Leaflet](https://leafletjs.com) (via unpkg, met een SRI-hash) en OpenStreetMap-kaarttegels. Verder is er geen framework of build-stap.

## Raspberry Pi en Cloudflare

De site kan op dezelfde Pi en dezelfde Cloudflare-tunnel als de andere sites. De dienst luistert alleen op `127.0.0.1:8767`. Eenmalig voeg je in het Cloudflare-dashboard de hostname `scholen.jbouquet.be` toe. Uploaden doe je met het venster in `deploy/`; de stappen staan in [deploy/SETUP.md](deploy/SETUP.md).

## Privacy

- **In de browser:** het ingegeven adres en de shortlist worden bewaard in de `localStorage` van de browser.
- **Naar externe diensten:** het adres wordt doorgestuurd naar geo.api.vlaanderen.be (adres opzoeken), brouter.de (route berekenen) en een Overpass-server (straatnamen).
- **Cache op de server:** de berekende routes komen in `data/cache/route2/` en `data/cache/names/` terecht. De bestandsnamen bevatten het vertrekpunt, afgerond op ongeveer 10 m. De launcher wist die bestanden na 7 dagen (instelbaar met `--cache-days`). Daarom staat `data/cache/` ook in `.gitignore`. Een deploy overschrijft die map op de Pi niet.
- **Statistieken:** een bezoeker wordt per dag geteld met een versleutelde code van IP-adres en browser. De sleutel daarvoor staat alleen in het geheugen en verandert elke dag, dus de volgende dag is niemand meer te herkennen. IP-adressen en adressen komen nooit in `data/stats.json`. Van vertrekadressen wordt alleen geteld hoeveel verschillende er per dag waren. Bots en linkvoorbeelden (WhatsApp, …) worden apart geteld.
- **Geen login voor bezoekers:** de site is publiek bereikbaar. De API beperkt per bezoeker het aantal adreszoekopdrachten en routeberekeningen, en routes mogen alleen binnen België. Requestlogs met adressen worden niet bijgehouden.

## Beperkingen

- Een doorlichting is een momentopname. Elke school wordt op andere vakken onderzocht. Een ongunstig advies betekent dat de school onder begeleiding aan tekorten werkt, niet dat ze sluit.
- Het lezen van de PDF's is afgestemd op het verslagformaat van de inspectie. Bij een nieuw formaat moet `parse_report` misschien aangepast worden.
- Wegtypes komen uit OpenStreetMap en kunnen onvolledig of verouderd zijn. Fiets een route altijd eens samen.
- brouter.de en de Overpass-servers zijn gratis diensten met een *fair use*-beleid. De app vraagt hoogstens drie routes tegelijk op.
- Infomomenten komen van Onderwijskiezer (CLB’s) en soms van de schoolwebsite. Data kunnen ontbreken of wijzigen; de school zelf blijft de juiste bron.

## Bronnen

- [Onderwijsaanbod Vlaanderen](https://data-onderwijs.vlaanderen.be/onderwijsaanbod/): doorlichtingsverslagen van de [onderwijsinspectie](https://www.onderwijsinspectie.be), studieaanbod, campussen en contactgegevens
- [Onderwijskiezer](https://www.onderwijskiezer.be/v2/secundair/sec_scholen_infomomenten.php): infomomenten en opendeurdagen van secundaire scholen
- [geo.api.vlaanderen.be](https://geo.api.vlaanderen.be): adressen en coördinaten
- [BRouter](https://brouter.de): fietsroutes
- Kaartdata en wegkenmerken © [OpenStreetMap-bijdragers](https://www.openstreetmap.org/copyright), beschikbaar onder de ODbL
