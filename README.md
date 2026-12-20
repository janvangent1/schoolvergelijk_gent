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
| **STEM A-stroom** | 18 | Scholen met enkel A-stroom in de eerste graad (geen 1B) en een wiskunde- of wetenschapsaanbod |
| **Industriële wetenschappen** | 9 | Scholen die *Technologische wetenschappen* aanbieden, de opvolger van Industriële wetenschappen. Ook scholen met een B-stroom; een filter verbergt die. |

De lijsten zijn met de hand samengesteld en staan in `build_data.py` (`LIJSTEN`).

## Wat je te zien krijgt

**Overzichtspagina**
- Een ranking met per school de bijdrage van elk criterium.
- Een kaart met de fietsroute in kleur:
  - groen = afgescheiden fietspad of autovrij;
  - geel = rustige straat;
  - oranje = drukkere weg;
  - rood = hoofdweg zonder fietspad;
  - stippellijn = kasseien of onverhard.
- Een vergelijking van alle fietsroutes.
- Een tabel met de inspectie-oordelen per criterium.
- Een spreidingsdiagram van kwaliteit tegenover fietsafstand.

**Schoolfiche** (klik *Fiche →*)
- Contactgegevens.
- De fietsroute met een routebeschrijving per straat en een routeprofiel. Elke campus kan apart gekozen worden.
- De volledige doorlichting:
  - de beoordelingen met de tekst van de inspectie;
  - een vergelijking met het gemiddelde van de lijst;
  - aanbevelingen, eventuele inbreuken en de link naar de PDF.
- Het studieaanbod per campus.

Licht en donker thema; gewichten en adres worden in de browser onthouden.

## Starten

Nodig: **Python 3.9 of nieuwer**. Er zijn geen extra pakketten nodig, enkel de standaardbibliotheek.

```bash
python launcher.py
```

De launcher start een lokale webserver en opent `http://127.0.0.1:8765/index.html` in je browser. Vul rechtsboven je adres in en klik op **Bereken**.

- **Eerste keer:** de fietsroutes naar alle scholen worden berekend. Dat duurt meestal 1 à 3 minuten, want de gratis routeserver vertraagt bij drukte.
- **Daarna:** de routes worden onthouden, zowel in de browser als in `data/cache/`.

Opties:

```bash
python launcher.py --port 9000          # andere poort
python launcher.py --no-browser         # geen browser openen
python launcher.py --host 0.0.0.0       # ook bereikbaar vanaf andere toestellen in je netwerk
python launcher.py --strict-port        # stoppen als de poort bezet is i.p.v. een andere te kiezen
python launcher.py --rebuild            # eerst alle schooldata opnieuw ophalen (zie hieronder)
```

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
5. schrijft alles naar `web/data.js`.

Fietsroutes zitten niet in `data.js`: die hangen af van het adres van de gebruiker.

## Hoe de scores berekend worden

**Inspectieoordeel.** Sinds 2023 beoordeelt de inspectie op vier niveaus: *beneden*, *benadert*, *volgens* of *overstijgt de verwachting* (1–4).
- De score is het gemiddelde van alle beoordeelde criteria, herschaald naar 0–100.
- Daarbij komt +8 voor een gunstig advies, 0 voor *gunstig met tekorten* en −20 voor een ongunstig advies.
- Oudere verslagen hebben geen schaal. Die scholen krijgen een neutrale 45, of 25 bij een ongunstig advies.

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
- Een gevoelsafstand van 2,5 km of minder geeft 100 punten. Bij 12 km of meer (18 km voor de IW-lijst) zijn het 0 punten.
- Een korte route wint dus, tenzij ze over slechte wegen gaat.
- De reistijd is gerekend aan 14 km/u.

**Doorsteken.** Fietsers mogen over het terrein van AZ Sint-Lucas. BRouter kent die doorsteek niet. Daarom wordt voor elke route ook een variant via dat punt berekend, als dat geen duidelijke omweg is. Die variant wordt gekozen als hij minstens 20 m gevoelsafstand wint. Extra doorsteken voeg je toe in `VIA_PUNTEN` in `build_data.py`.

**Straatnamen** in de routebeschrijving komen van de Overpass API (OpenStreetMap). Is die dienst druk, dan wordt na 45 seconden zonder straatnamen verder gegaan.

## Projectstructuur

```
launcher.py      webserver + API (/api/suggest, /api/geocode, /api/route)
build_data.py    verzamelt schooldata -> web/data.js; bevat ook de route-analyse
web/
  index.html     overzichtspagina          app.js     logica overzicht
  school.html    schoolfiche               school.js  logica fiche
  common.js      gedeeld: adres, routes, scores, header
  style.css      opmaak (licht/donker)
  data.js        gegenereerde schooldata
data/cache/      downloads en berekende routes (niet in git)
```

De webpagina's gebruiken [Leaflet](https://leafletjs.com) (via unpkg) en OpenStreetMap-kaarttegels. Verder is er geen framework of build-stap.

## Privacy

- **In de browser:** het ingegeven adres wordt bewaard in de `localStorage` van de browser.
- **Naar externe diensten:** het adres wordt doorgestuurd naar geo.api.vlaanderen.be (adres opzoeken), brouter.de (route berekenen) en een Overpass-server (straatnamen).
- **Lokale cache:** de berekende routes komen ook in `data/cache/route2/` en `data/cache/names/` terecht. De bestandsnamen bevatten de coördinaten van het vertrekadres. Daarom staat `data/cache/` in `.gitignore`.
- **Geen login:** de launcher heeft geen login. Zet hem niet zomaar open op het internet: iedereen kan er dan routes mee laten berekenen.

## Beperkingen

- Een doorlichting is een momentopname. Elke school wordt op andere vakken onderzocht. Een ongunstig advies betekent dat de school onder begeleiding aan tekorten werkt, niet dat ze sluit.
- Het lezen van de PDF's is afgestemd op het verslagformaat van de inspectie. Bij een nieuw formaat moet `parse_report` misschien aangepast worden.
- Wegtypes komen uit OpenStreetMap en kunnen onvolledig of verouderd zijn. Fiets een route altijd eens samen.
- brouter.de en de Overpass-servers zijn gratis diensten met een *fair use*-beleid. De app vraagt hoogstens drie routes tegelijk op.

## Bronnen

- [Onderwijsaanbod Vlaanderen](https://data-onderwijs.vlaanderen.be/onderwijsaanbod/): doorlichtingsverslagen van de [onderwijsinspectie](https://www.onderwijsinspectie.be), studieaanbod, campussen en contactgegevens
- [geo.api.vlaanderen.be](https://geo.api.vlaanderen.be): adressen en coördinaten
- [BRouter](https://brouter.de): fietsroutes
- Kaartdata en wegkenmerken © [OpenStreetMap-bijdragers](https://www.openstreetmap.org/copyright), beschikbaar onder de ODbL
