# Woar stéék ek mijne klêne op schol

*Gents voor: waar doe ik mijn kind op school?*

Een kleine webapp die scholen in Gent vergelijkt. Op de startpagina kies je **lagere school** of **middelbare school**; bij de middelbare school kies je daarna de interesse van je kind. Je geeft je eigen adres in. De app combineert dan tot één ranking:

- **het oordeel van de onderwijsinspectie** uit het recentste doorlichtingsverslag;
- **het studieaanbod** dat past bij de gekozen interesse (enkel middelbaar);
- **de route** van jouw adres naar de school: afstand, reistijd (met de fiets, of te voet voor de lagere school) en hoe veilig de route is.

Hoe zwaar elk weegt, kies je zelf met schuifjes.

### Middelbare school: lijsten per interesse

| Lijst | Scholen | Selectie |
|---|---|---|
| **STEM A-stroom** | 32 | Scholen met een wiskunde- of wetenschapsaanbod in Gent en de ruimere omgeving (o.a. Melle, Merelbeke, De Pinte, Wetteren, Deinze, Lievegem, Oostakker, Lochristi). De meeste hebben enkel A-stroom in de eerste graad. Vijf hebben ook een B-stroom en vier geen eigen eerste graad; filters verbergen die. |
| **Technologie (IW)** | 14 | Scholen die *Technologische wetenschappen* aanbieden, de opvolger van Industriële wetenschappen. Ook scholen met een B-stroom; een filter verbergt die. Naast Gent ook Merelbeke, Lievegem, Wetteren, Zelzate, Deinze, Aalter, Eeklo en Lokeren. |
| **Talen** | 36 | automatisch (zie hieronder): moderne talen, Latijn en Grieks, taal en communicatie |
| **Economie** | 39 | automatisch: economische wetenschappen, bedrijfswetenschappen, bedrijf en organisatie, handel en logistiek |
| **Mens & maatschappij** | 38 | automatisch: humane wetenschappen, welzijn, opvoeding, zorg |
| **Kunst** | 11 | automatisch: beeldende, audiovisuele en architecturale kunsten, muziek, dans, woordkunst, creatie en mode |
| **Sport** | 10 | automatisch: sportwetenschappen, sport, topsport |

**STEM** en **Technologie (IW)** zijn met de hand samengesteld en staan in `build_data.py` (`LIJSTEN`). In december 2026 zijn ze nagekeken tegen de officiële lijsten van [Onderwijsaanbod Vlaanderen](https://data-onderwijs.vlaanderen.be/onderwijsaanbod/so):
- **STEM-lijst:** alle vestigingen binnen 16 km van Gent met *Wetenschappen-Wiskunde*, *Natuurwetenschappen* of *Biotechnologische STEM-wetenschappen*.
- **IW-lijst:** alle vestigingen binnen 20 km met *Technologische wetenschappen (en engineering)*.

Je doet die controle opnieuw met de CSV-export van zo'n lijst: `csv.ashx?ohs=311&o=<code>`, met code 1521 voor Wetenschappen-Wiskunde en 1326 voor Technologische wetenschappen.

De **andere interesses** worden automatisch opgebouwd. `build_data.py` haalt het officiële register van alle gewone voltijdse secundaire scholen op (`csv.ashx?hs=311`) en houdt de scholen met een vestiging binnen 16 km van Gent (75 scholen; een school waarvan de campus toch verder dan ±18 km ligt, valt weg). Per interesse krijgt elke school punten voor passende richtingen in haar studieaanbod (`INTERESSES` in `build_data.py`). Vanaf 20 punten staat ze in de lijst. De opties in 2A tellen flink mee, want dat is wat een kind van 12 nu kiest; zo staan ook middenscholen (enkel een 1ste graad) in de lijsten. Scholen uit de STEM- of IW-lijst houden hun gegevens en campus; voor de andere neemt het script het recentste doorlichtingsverslag (`kies_verslag`) en de vestiging met een 1ste graad als campus.

### Lagere school

**Lagere scholen in Gent**: 92 scholen uit het officiële register (gewoon lager onderwijs, `csv.ashx?hs=211`, postcodes 9000–9052). Een school met vestigingen ver uit elkaar staat er per vestiging in. Per school:
- het recentste doorlichtingsverslag (basisonderwijs);
- het **onderwijsnet** (GO!, Stad Gent, katholiek, vrij; het register zegt enkel *vrij gesubsidieerd*, dus katholiek wordt afgeleid uit bestuur en scholengemeenschap);
- de **onderwijsmethode** (Freinet, Steiner, Dalton, Montessori, Jenaplan, leefschool, ervaringsgericht, …; `csv.ashx?om=01` tot `10`);
- of er een **kleuterschool** is op dezelfde vestiging (`csv.ashx?hs=111`).

De ranking weegt inspectie en de weg naar school; filters voor net, methode, kleuterschool en afstand: standaard de 20 dichtstbijzijnde scholen (ook 10 of 30), of binnen 1, 2, 3 of 5 km. De reistijd is te voet (4,5 km/u). Aanmelden gaat in Gent centraal via [Kies een school regio Gent](https://www.kieseenschoolregiogent.be/); de site verwijst ernaar.

## Wat je te zien krijgt

**Startpagina** — kies lagere of middelbare school (en voor middelbaar een interesse). Bovenaan elke pagina kan je wisselen; de laatste keuze wordt onthouden.

**Overzichtspagina** — drie tabs:
- **Ranking**: gewichten en filters, de ranking met per school de bijdrage van elk criterium, de eerste graad (eigen 1ste graad of een aparte middenschool) en het eerstvolgende bezoekmoment. Op een breed scherm staan de kaart en de gekozen school rechts naast de ranking en schuiven ze mee. Vink 2 tot 4 scholen aan: onderaan verschijnt een balk met je shortlist, en *Vergelijk →* zet ze naast elkaar in een venster. De kaart toont ofwel de **route** naar de gekozen school, ofwel **alle scholen**, gekleurd volgens de totaalscore (donkerder = hoger, het cijfer is de rang). De route staat in kleur:
  - groen = afgescheiden fietspad of autovrij;
  - geel = rustige straat;
  - oranje = drukkere weg;
  - rood = hoofdweg zonder fietspad;
  - stippellijn = kasseien of onverhard.
- **Bezoeken**: een kalender met de komende infomomenten en opendeurdagen, met de afstand erbij. Je kiest welke scholen (binnen de filters van de ranking, alle, of enkel je shortlist) en welke soort moment. Elk moment, of de hele selectie, zet je met een `.ics`-bestand in je agenda. Bij de lagere scholen heet deze tab **Aanmelden**, met uitleg over de centrale aanmelding in Gent.
- **Vergelijking**: alle fietsroutes naast elkaar, de inspectie-oordelen per criterium, een spreidingsdiagram van kwaliteit tegenover fietsafstand, en de uitleg bij de scores.

**Schoolfiche** (klik *Fiche →*) — contact en scores blijven bovenaan; de rest staat in tabs:
- **Bezoeken**: infomomenten en opendeurdagen, met uur, plaats en bron, en een knop om ze in je agenda te zetten.
- **Fietsroute**: routebeschrijving per straat en routeprofiel. Elke campus kan apart gekozen worden.
- **Doorlichting**: de beoordelingen met de tekst van de inspectie, een vergelijking met het gemiddelde van de lijst, aanbevelingen, eventuele inbreuken en de link naar de PDF.
- **Aanbod**: het studieaanbod per campus, met de richtingen die voor de gekozen interesse meetellen gemarkeerd.
- Lagere school: **School & aanmelden** (methode, kleuterschool, net, vestigingen, aanmelden) in plaats van Bezoeken en Aanbod.

Filters: maximale afstand, B-stroom verbergen, technische scholen tonen en *enkel scholen met een eigen 1ste graad*; voor de lagere school net, onderwijsmethode en *enkel met kleuterschool*. Een filter dat in de gekozen lijst niets doet, wordt niet getoond.

Licht en donker thema; gewichten en adres worden in de browser onthouden. Op een gsm is de kop compact (het adres klapt in tot één regel), staan de gewichten en filters achter een knop en is elke school in de ranking één compacte rij: tik erop voor het adres, het volgende bezoekmoment en de knoppen *Toon op de kaart* en *Fiche →*. De uitleg bij een balk of score verschijnt door erop te tikken.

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

- **Eerste keer:** de ranking verschijnt meteen, met een geschatte afstand (≈). Bij de lagere scholen wordt de echte route enkel berekend voor de 30 dichtstbijzijnde scholen; de andere houden de schatting. Scholen met een geschatte route staan grijs. Intussen worden de fietsroutes naar alle scholen berekend; elke route die binnenkomt, vervangt de schatting en de rij krijgt haar kleur. Met de publieke routeserver brouter.de duurt dat 1 à 3 minuten, want die vertraagt bij drukte. Met een eigen BRouter op de Pi (zie hieronder) zijn het enkele seconden. Lukt een route niet, dan probeert de pagina ze vanzelf opnieuw, na 6, 20 en 45 seconden. Lukt het dan nog niet, dan blijft de schatting staan en kan je onder het adresvak *opnieuw proberen*.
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

**Schooldata verversen.** Onderaan de beheerpagina haal je met **Nu verversen** de schoolgegevens opnieuw op (zie *Schooldata verversen* hieronder). Je kan dat ook automatisch laten gebeuren: elke dag, om de 2, 3, 7, 14 of 30 dagen, telkens om 2 uur 's nachts.
- Stond de server om 2 uur uit, dan gebeurt het nog tot 6 uur. Daarna wacht hij tot de volgende nacht.
- De site blijft werken terwijl de gegevens opgehaald worden. Dat duurt een paar minuten.
- Daarna toont de pagina wat er veranderde, per school: nieuwe infomomenten, aanbod erbij of weg, nieuwe verslagen.
- Het verloop staat in `data/refresh.log`, de instelling in `data/refresh.json`.

Inloggen blijft 12 uur geldig. Na 5 foute pogingen in 10 minuten wordt dat adres even geblokkeerd. De cijfers staan in `data/stats.json` (niet in git) en blijven 400 dagen bewaard; de cijfers per toestel 90 dagen.

> De pagina's werken alleen via de launcher. Rechtstreeks openen kan niet, want de fietsroutes worden berekend door de kleine API in `launcher.py`.

## Schooldata verversen

`web/data.js` en `web/fiche/` bevatten de schooldata en zijn al gegenereerd. Wil je ze vernieuwen, bijvoorbeeld na nieuwe doorlichtingen:

```bash
python build_data.py             # hergebruikt wat al in data/cache staat
python build_data.py --refresh   # verversen: haalt opnieuw op wat kan veranderen
python build_data.py --fresh     # alles opnieuw downloaden
```

`--refresh` is wat de beheerpagina gebruikt.
- **Opnieuw opgehaald:** de officiële scholenlijsten (nieuwe of verdwenen scholen), de lijst met doorlichtingsverslagen, de schoolfiches (aanbod, campussen, contact) en de infomomenten.
- **Niet opnieuw opgehaald:** de verslag-PDF's en de coördinaten van adressen, want die veranderen niet.
- **Bron onbereikbaar:** dan gebruikt het de vorige versie uit de cache.
- **Foutmelding als antwoord:** de verslagendienst antwoordt bij drukte soms met een foutmelding in plaats van de lijst. Die wordt herkend, opnieuw geprobeerd en nooit in de cache gezet.
- **`data.js`:** wordt pas op het einde en in één keer vervangen. Mislukt er onderweg iets, dan blijft de oude staan. Eén school met onvolledige gegevens wordt overgeslagen (dat staat in het log), de rest gaat door.
- **Duur:** met ongeveer 190 scholen een kwartier tot een half uur; de eerste keer op een lege cache langer.

In de STEM- en IW-lijst is het verslag per school met de hand gekozen (`verslag=` in `LIJSTEN`). Verschijnt er een verslag uit een later schooljaar, dan meldt de beheerpagina dat. Je past het dan aan in `build_data.py` en deployt opnieuw. Voor de andere scholen kiest het script zelf het recentste doorlichtingsverslag.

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
6. schrijft wat de overzichtspagina nodig heeft naar `web/data.js` (elke school één keer, de lijsten verwijzen ernaar), en per school de zware details (tekst van de inspectie, verslagen, studieaanbod per campus, contact) naar `web/fiche/<id>.json`. Die laadt de schoolfiche pas als je ze opent.

Fietsroutes zitten niet in `data.js`: die hangen af van het adres van de gebruiker. Het veld `formaat` in `data.js` gaat omhoog als de structuur wijzigt; de deployer gebruikt het om nooit oude data bij nieuwe pagina's te zetten.

## Hoe de scores berekend worden

**Inspectieoordeel.** Sinds 2023 beoordeelt de inspectie op vier niveaus: *beneden*, *benadert*, *volgens* of *overstijgt de verwachting* (1–4).
- De score is het gemiddelde van alle beoordeelde criteria, herschaald naar 0–100.
- Daarbij komt +8 voor een gunstig advies, 0 voor *gunstig met tekorten* en −20 voor een ongunstig advies.
- Verslagen van 2018–2023 (inspectie 2.0, brede doorlichting) schrijven het niveau niet bij elk criterium, maar enkel als symbool in de tabellen van het hoofdstuk *Samenvatting*. `build_data.py` leest die tabellen met **pypdf**, op basis van de positie van elk symbool. De betekenis van de symbolen komt uit de legende van het verslag zelf; een rij hoort bij het criterium links, een kolom bij het vak erboven. Gecontroleerd tegen de pagina's zelf. pypdf is enkel nodig op de pc (`pip install -r requirements.txt`). Zonder pypdf (de lichte versie op de Pi) neemt de build die scores over uit de bestaande `web/fiche/*.json` van hetzelfde verslag. Lukt ook dat niet, dan telt de site de aanbevelingen: *kwaliteit borgen* = 3, *ontwikkelkansen benutten* = 2, *tekorten wegwerken* = 1.
- Nog oudere verslagen (doorlichtingsronde 3, vóór 2018) hebben geen schaal en geen aanbevelingen. Die scholen krijgen een neutrale score: de mediaan van de andere scholen in dezelfde lijst, 8 punten minder bij een beperkt gunstig advies, of 20 punten minder bij een ongunstig advies. Zo scoort een school die lang niet doorgelicht is als een doorsnee school, niet lager. Bij de lagere scholen in Gent gaat het om 16 vestigingen (14 schoolnummers). Voor hen bestaat echt geen recenter verslag: niet in de verslagen-API, niet in de zoekpagina van de onderwijsinspectie zelf, niet onder het nummer van een doorlichtingseenheid en niet als verslag van een andere school dat hun adres vermeldt. Ze zijn sinds 2018 nog niet doorgelicht.

Een school zonder gevonden verslag krijgt dezelfde neutrale score.

**Welk verslag.** Een verslag geldt voor een *doorlichtingseenheid*: de adressen staan in het verslag zelf. De build neemt:
1. het recentste verslag waarvan de adressen het hoofdadres van de school bevatten;
2. anders het recentste over een andere campus van de school;
3. anders een ouder verslag zonder adreslijst (ronde 3, voor de hele school).

Een ander verslag uit hetzelfde schooljaar met een andere inhoud (bv. een andere graad of vestiging apart doorgelicht) telt mee: de ranking neemt de scores van alle verslagen samen en het strengste advies. Identieke kopieën (één per schoolnummer) tellen één keer. Volgde er later een *opvolging* van de doorlichting, dan geldt het advies van die opvolging. De fiche toont dan beide adviezen.

**Controle.** De geparste scores zijn nagekeken tegen de verslagen zelf:
- bij de nieuwe verslagen elk niveaulabel in de tekst van hoofdstuk 3–4;
- bij de verslagen van 2018–2023 elk symbool in de samenvatting, geteld met een tweede PDF-lezer, zonder 7.3 (bewoonbaarheid, veiligheid en hygiëne, dat bewust niet meetelt);
- het advies, telkens tegen de tekst van het verslag.

**Studieaanbod** (enkel middelbaar). Punten voor richtingen die bij de interesse passen, tot 100:
- STEM: Wetenschappen-wiskunde, de andere wiskunderichtingen, 2A STEM-wetenschappen, (bio)technologische STEM-richtingen, …; IW: 60 punten voor Technologische wetenschappen.
- Talen, economie, mens & maatschappij, kunst en sport: zie `INTERESSES` in `build_data.py`. Per interesse staat ook op de pagina (*Hoe lees je dit?*) wat meetelt.
- De regels staan in `stem_profiel`, `iw_profiel` en `INTERESSES` in `build_data.py`.

**Fietsroute.** De route komt van [BRouter](https://brouter.de) met het profiel *trekking*: van een eigen BRouter als `SCHOOLVERGELIJK_BROUTER` ingesteld is (bv. `http://127.0.0.1:17777/brouter`), anders of als reserve van brouter.de. Elk stuk wordt ingedeeld op basis van de OpenStreetMap-wegkenmerken. Daaruit volgt een **gevoelsafstand**: elke meter telt, maar onveilige meters tellen zwaarder.

| Type weg | Een meter telt als |
|---|---|
| Afgescheiden fietspad / autovrij | 1 |
| Rustige straat | 1 + 0,3 × q |
| Drukkere weg | 1 + 1,0 × q |
| Hoofdweg zonder fietspad | 1 + 2,0 × q |
| Kasseien / onverhard | + 0,2 × q extra |

- *q* is de schuif "kwaliteit van de fietsroute telt": 0 = alleen afstand, 1 = standaard, 2 = zwaar.
- Een gevoelsafstand van 2,5 km of minder geeft 100 punten. Bij 20 km of meer (22 km voor de IW-lijst) zijn het 0 punten. Voor de lagere school: 0,8 km of minder = 100, 5 km of meer = 0.
- Een korte route wint dus, tenzij ze over slechte wegen gaat.
- De reistijd is gerekend aan 14 km/u met de fiets, of 4,5 km/u te voet voor de lagere school.
- Zolang een route niet berekend is, wordt ze geschat: de afstand in vogelvlucht × 1,25, met een gevoelsafstand die 27 % hoger ligt (bij q = 1). Dat zijn de medianen van 121 routes rond Gent. Zodra er minstens drie echte routes vanaf het adres zijn, rekent de schatting met hun medianen.

**Doorsteken.** Fietsers mogen over het terrein van AZ Sint-Lucas. BRouter kent die doorsteek niet. Daarom wordt voor elke route ook een variant via dat punt berekend, als dat geen duidelijke omweg is. Die variant wordt gekozen als hij minstens 20 m gevoelsafstand wint. Extra doorsteken voeg je toe in `VIA_PUNTEN` in `build_data.py`.

**Straatnamen** in de routebeschrijving komen van de Overpass API (OpenStreetMap). Is die dienst druk, dan wordt na 45 seconden zonder straatnamen verder gegaan.

## Projectstructuur

```
launcher.py      webserver + API (/api/health, /api/suggest, /api/geocode, /api/route) + /admin
admin.py         bezoekersstatistieken, login en de beheerpagina
refresh.py       schooldata verversen vanuit de beheerpagina, ook automatisch 's nachts
build_data.py    verzamelt schooldata -> web/data.js; bevat ook de route-analyse
web/
  index.html     overzichtspagina          app.js     logica overzicht
  school.html    schoolfiche               school.js  logica fiche
  common.js      gedeeld: adres, routes, scores, header
  style.css      opmaak (licht/donker)
  data.js        gegenereerde schooldata (lijsten + wat het overzicht nodig heeft)
  fiche/<id>.json  gegenereerde details per school (tekst van de inspectie, aanbod, contact)
data/cache/      downloads en berekende routes (niet in git)
data/stats.json  bezoekersstatistieken (niet in git)
deploy/          upload naar de Raspberry Pi (zie deploy/SETUP.md)
```

De webpagina's gebruiken [Leaflet](https://leafletjs.com) (via unpkg, met een SRI-hash) en OpenStreetMap-kaarttegels. Verder is er geen framework of build-stap.

## Raspberry Pi en Cloudflare

De site kan op dezelfde Pi en dezelfde Cloudflare-tunnel als de andere sites. De dienst luistert alleen op `127.0.0.1:8767`. Eenmalig voeg je in het Cloudflare-dashboard de hostname `scholen.jbouquet.be` toe. Uploaden doe je met het venster in `deploy/`; de stappen staan in [deploy/SETUP.md](deploy/SETUP.md).

## Privacy

- **In de browser:** het ingegeven adres en de shortlist worden bewaard in de `localStorage` van de browser.
- **Naar externe diensten:** het adres wordt doorgestuurd naar geo.api.vlaanderen.be (adres opzoeken), brouter.de (route berekenen; niet met een eigen BRouter, behalve als die niet antwoordt) en een Overpass-server (straatnamen).
- **Cache op de server:** de berekende routes komen in `data/cache/route2/` en `data/cache/names/` terecht. De bestandsnamen bevatten het vertrekpunt, afgerond op ongeveer 10 m. De launcher wist die bestanden na 7 dagen (instelbaar met `--cache-days`). Daarom staat `data/cache/` ook in `.gitignore`. Een deploy overschrijft die map op de Pi niet.
- **Statistieken:** een bezoeker wordt per dag geteld met een versleutelde code van IP-adres en browser. De sleutel daarvoor staat alleen in het geheugen en verandert elke dag, dus de volgende dag is niemand meer te herkennen. IP-adressen en adressen komen nooit in `data/stats.json`. Van vertrekadressen wordt alleen geteld hoeveel verschillende er per dag waren. Bots en linkvoorbeelden (WhatsApp, …) worden apart geteld.
- **Geen login voor bezoekers:** de site is publiek bereikbaar. De API beperkt per bezoeker het aantal adreszoekopdrachten en routeberekeningen, en routes mogen alleen binnen België. Requestlogs met adressen worden niet bijgehouden.

## Beperkingen

- Een doorlichting is een momentopname. Elke school wordt op andere vakken onderzocht. Een ongunstig advies betekent dat de school onder begeleiding aan tekorten werkt, niet dat ze sluit.
- Het lezen van de PDF's is afgestemd op het verslagformaat van de inspectie. Bij een nieuw formaat moet `parse_report` misschien aangepast worden.
- Wegtypes komen uit OpenStreetMap en kunnen onvolledig of verouderd zijn. Fiets een route altijd eens samen.
- brouter.de en de Overpass-servers zijn gratis diensten met een *fair use*-beleid. De app vraagt hoogstens drie routes tegelijk op. brouter.de is bij drukte traag en weigert dan soms aanvragen (*operation killed by thread-priority-watchdog*, HTTP 403). Een eigen BRouter op de Pi lost dat op.
- Infomomenten komen van Onderwijskiezer (CLB’s) en soms van de schoolwebsite. Data kunnen ontbreken of wijzigen; de school zelf blijft de juiste bron.

## Bronnen

- [Onderwijsaanbod Vlaanderen](https://data-onderwijs.vlaanderen.be/onderwijsaanbod/): scholenregister (CSV-export), doorlichtingsverslagen van de [onderwijsinspectie](https://www.onderwijsinspectie.be), studieaanbod, onderwijsmethode, campussen en contactgegevens
- [Kies een school regio Gent](https://www.kieseenschoolregiogent.be/): centrale aanmelding (de site verwijst er enkel naar)
- [Onderwijskiezer](https://www.onderwijskiezer.be/v2/secundair/sec_scholen_infomomenten.php): infomomenten en opendeurdagen van secundaire scholen
- [geo.api.vlaanderen.be](https://geo.api.vlaanderen.be): adressen en coördinaten
- [BRouter](https://brouter.de): fietsroutes
- Kaartdata en wegkenmerken © [OpenStreetMap-bijdragers](https://www.openstreetmap.org/copyright), beschikbaar onder de ODbL
