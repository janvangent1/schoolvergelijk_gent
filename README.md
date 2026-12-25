# Waar doe ik mijn kind op school?

*Lagere en middelbare scholen in Vlaanderen en Brussel vergelijken.*

Een kleine webapp die scholen in heel Vlaanderen (en de Nederlandstalige scholen in Brussel) vergelijkt. Ze begon in Gent, toen nog als *Woar stéék ek mijne klêne op schol*. Op de startpagina kies je **lagere school** of **middelbare school**; bij de middelbare school kies je daarna de interesse van je kind. Je geeft je eigen adres in. De app combineert dan tot één ranking:

- **het oordeel van de onderwijsinspectie** uit het recentste doorlichtingsverslag;
- **het studieaanbod** dat past bij de gekozen interesse (enkel middelbaar);
- **de route** van jouw adres naar de school: afstand, reistijd (met de fiets, of te voet voor de lagere school) en hoe veilig de route is.

Hoe zwaar elk weegt, kies je zelf met schuifjes.

### Welke scholen

Alle scholen uit het officiële register van [Onderwijsaanbod Vlaanderen](https://data-onderwijs.vlaanderen.be/onderwijsaanbod/), in Vlaanderen en de Nederlandstalige in Brussel:
- **middelbaar:** alle gewone voltijdse secundaire scholen (`csv.ashx?hs=311`): 994 schoolnummers, samen ±930 scholen (campussen);
- **lager:** alle gewone lagere scholen (`csv.ashx?hs=211`): ±2.630 scholen, één per vestiging; vestigingen binnen 400 m van elkaar blijven één school.

Een volledige build (december 2026) schrijft ±3.560 schoolfiches (±70 MB) en 185 kaarttegels (±5 MB); ingepakt voor de deploy is dat ±13 MB.

Een schoolnummer met vestigingen ver uit elkaar (meer dan 3 km, bv. een school met campussen in verschillende gemeenten) wordt per groep vestigingen een aparte school, met de gemeente achter de naam. Zo krijgt elke campus haar eigen studieaanbod en haar eigen doorlichtingsverslag.

Omgekeerd heeft één campus sinds de modernisering vaak meerdere schoolnummers: een voor de 1ste graad en een voor de 2de en 3de graad, of *Spes Nostra 1* en *Spes Nostra 2*. Die worden één school met al hun nummers (`samenvoegen` in `build_data.py`), zodat ze niet dubbel in de ranking staan en het aanbod van de hele school meetelt. Samen gaan: campussen op minder dan 100 m van elkaar, van hetzelfde net, met een gemeenschappelijk naamwoord (algemene woorden zoals *atheneum*, *middenschool*, *graad* en de gemeente tellen niet). Twee verschillende scholen op één campus, zoals VABI en Klein Seminarie in Roeselare, blijven apart. De build schrijft elke samenvoeging in de log (`samen als één school`).

De site laadt nooit alle scholen tegelijk: ze staan per kaarttegel in `web/regio/`, en de pagina laadt enkel de scholen binnen **25 km** (middelbaar) of **10 km** (lager) van het ingegeven adres. Een schoolfiche werkt ook voor een school verder weg.

### Middelbare school: lijsten per interesse

| Lijst | Selectie |
|---|---|
| **STEM A-stroom** | automatisch: vanaf 40 STEM-punten (Wetenschappen-Wiskunde alleen is al 40) of met 2A STEM-wetenschappen. Rond Gent met de hand nagekeken (zie hieronder). Een filter verbergt scholen met een B-stroom of zonder eigen eerste graad. |
| **Technologie (IW)** | automatisch: scholen die *Technologische wetenschappen* aanbieden, de opvolger van Industriële wetenschappen. Rond Gent met de hand nagekeken. |
| **Talen** | automatisch: moderne talen, Latijn en Grieks, taal en communicatie |
| **Economie** | automatisch: economische wetenschappen, bedrijfswetenschappen, bedrijf en organisatie, handel en logistiek |
| **Mens & maatschappij** | automatisch: humane wetenschappen, welzijn, opvoeding, zorg |
| **Kunst** | automatisch: beeldende, audiovisuele en architecturale kunsten, muziek, dans, woordkunst, creatie en mode |
| **Sport** | automatisch: sportwetenschappen, sport, topsport |
| **Alle** | alle middelbare scholen, ook technische en beroepsscholen die in geen interesse vallen; hier telt het studieaanbod niet mee |

Per interesse krijgt elke school punten voor passende richtingen in haar studieaanbod (`INTERESSES` in `build_data.py`); vanaf 20 punten staat ze in de lijst. De opties in 2A tellen flink mee, want dat is wat een kind van 12 nu kiest; zo staan ook middenscholen (enkel een 1ste graad) in de lijsten. Campus = de vestiging met een 1ste graad, anders die met het grootste aanbod.

**Gent en omgeving met de hand nagekeken.** De STEM- en IW-scholen rond Gent staan met de hand in `build_data.py` (`LIJSTEN`), met hun campus en het verslag per school (`verslag=`). In december 2026 zijn ze nagekeken tegen de officiële lijsten van Onderwijsaanbod (STEM: alle vestigingen binnen 16 km van Gent met *Wetenschappen-Wiskunde*, *Natuurwetenschappen* of *Biotechnologische STEM-wetenschappen*; IW: binnen 20 km met *Technologische wetenschappen*). Voor hun schoolnummers maakt het script rond die campussen geen automatische school. Je doet die controle opnieuw met de CSV-export van zo'n lijst: `csv.ashx?ohs=311&o=<code>`, met code 1521 voor Wetenschappen-Wiskunde en 1326 voor Technologische wetenschappen.

### Lagere school

Per school:
- het recentste doorlichtingsverslag (basisonderwijs) voor die vestiging;
- het **onderwijsnet** (GO!, Stad Gent, gemeentelijk, provinciaal, katholiek, vrij; het register zegt enkel *vrij gesubsidieerd*, dus katholiek wordt afgeleid uit bestuur en scholengemeenschap);
- de **onderwijsmethode** (Freinet, Steiner, Dalton, Montessori, Jenaplan, leefschool, ervaringsgericht, …; `csv.ashx?om=01` tot `10`);
- of er een **kleuterschool** is op dezelfde vestiging (`csv.ashx?hs=111`).

De ranking weegt inspectie en de weg naar school; filters voor net, methode, kleuterschool en afstand: standaard de 20 dichtstbijzijnde scholen (ook 10 of 30), of binnen 1, 2, 3 of 5 km. De reistijd is te voet (4,5 km/u). **Aanmelden:** in veel steden en gemeenten meld je eerst centraal aan. Voor scholen in Gent verwijst de site naar [Kies een school regio Gent](https://www.kieseenschoolregiogent.be/), elders naar de [uitleg op vlaanderen.be](https://www.vlaanderen.be/onderwijs-en-vorming/inschrijving-en-toelating-in-onderwijs/basis-en-secundair-onderwijs/gewoon-onderwijs/aanmelden).

## Wat je te zien krijgt

**Startpagina** — kies lagere of middelbare school (en voor middelbaar een interesse). Bovenaan elke pagina kan je wisselen; de laatste keuze wordt onthouden.

**Overzichtspagina** — drie tabs:
- **Ranking**: gewichten en filters, de ranking met per school de bijdrage van elk criterium, de eerste graad (eigen 1ste graad of een aparte middenschool) en het eerstvolgende bezoekmoment. Op een breed scherm staan de kaart en de gekozen school rechts naast de ranking en schuiven ze mee. Vink 2 tot 4 scholen aan: onderaan verschijnt een balk met je shortlist, en *Vergelijk →* zet ze naast elkaar in een venster. De kaart toont ofwel de **route** naar de gekozen school, ofwel **alle scholen**, gekleurd volgens de totaalscore (donkerder = hoger, het cijfer is de rang). De route staat in kleur:
  - groen = afgescheiden fietspad of autovrij;
  - geel = rustige straat;
  - oranje = drukkere weg;
  - rood = hoofdweg zonder fietspad;
  - stippellijn = kasseien of onverhard.
- **Bezoeken**: een kalender met de komende infomomenten en opendeurdagen, met de afstand erbij. Je kiest welke scholen (binnen de filters van de ranking, alle, of enkel je shortlist) en welke soort moment. Elk moment, of de hele selectie, zet je met een `.ics`-bestand in je agenda. Bij de lagere scholen heet deze tab **Aanmelden**, met uitleg over het aanmelden (en de centrale aanmelding in Gent).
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

De schooldata zit niet in git (het zijn duizenden bestanden die bij elke build veranderen). Bouw ze eerst, zie *Schooldata bouwen* hieronder; voor heel Vlaanderen duurt dat de eerste keer enkele uren.

```bash
python launcher.py
```

De launcher start een lokale webserver en opent `http://127.0.0.1:8765/index.html` in je browser. Vul rechtsboven je adres in en klik op **Bereken**.

- **Eerste keer:** de ranking verschijnt meteen, met een geschatte afstand (≈). De echte route wordt enkel berekend voor de 40 dichtstbijzijnde scholen van de lijst (lager: 30); de andere houden de schatting, zodat een bezoeker de gratis routeserver niet met honderden aanvragen belast. Standaard toont de ranking de 30 dichtstbijzijnde scholen (lager: 20). Scholen met een geschatte route staan grijs. Intussen worden de fietsroutes naar alle scholen berekend; elke route die binnenkomt, vervangt de schatting en de rij krijgt haar kleur. Met de publieke routeserver brouter.de duurt dat 1 à 3 minuten, want die vertraagt bij drukte. Met een eigen BRouter op de Pi (zie hieronder) zijn het enkele seconden. Lukt een route niet, dan probeert de pagina ze vanzelf opnieuw, na 6, 20 en 45 seconden. Lukt het dan nog niet, dan blijft de schatting staan en kan je onder het adresvak *opnieuw proberen*.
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

**Schooldata verversen.** Op de pc haal je onderaan de beheerpagina met **Nu verversen** de schoolgegevens opnieuw op (zie *Schooldata bouwen* hieronder). Je kan dat ook automatisch laten gebeuren: elke dag, om de 2, 3, 7, 14 of 30 dagen, telkens om 2 uur 's nachts. **Op de Pi staat verversen uit** (`--no-refresh`, en de deploy zet `data/geen_verversen`): voor heel Vlaanderen duurt een build uren, dus die gebeurt op de pc en de deploy brengt het resultaat naar de Pi.
- Stond de server om 2 uur uit, dan gebeurt het nog tot 6 uur. Daarna wacht hij tot de volgende nacht.
- De site blijft werken terwijl de gegevens opgehaald worden. Voor heel Vlaanderen duurt dat uren.
- Daarna toont de pagina wat er veranderde, per school: nieuwe infomomenten, aanbod erbij of weg, nieuwe verslagen.
- Het verloop staat in `data/refresh.log`, de instelling in `data/refresh.json`.

Inloggen blijft 12 uur geldig. Na 5 foute pogingen in 10 minuten wordt dat adres even geblokkeerd. De cijfers staan in `data/stats.json` (niet in git) en blijven 400 dagen bewaard; de cijfers per toestel 90 dagen.

> De pagina's werken alleen via de launcher. Rechtstreeks openen kan niet, want de fietsroutes worden berekend door de kleine API in `launcher.py`.

## Schooldata bouwen

`web/data.js`, `web/regio/` en `web/fiche/` bevatten de schooldata. Ze zitten niet in git; je bouwt ze op de pc (met de venv, die pypdf bevat) en de deploy zet ze op de Pi:

```bash
python build_data.py             # hergebruikt wat al in data/cache staat
python build_data.py --refresh   # verversen: haalt opnieuw op wat kan veranderen
python build_data.py --fresh     # alles opnieuw downloaden
python build_data.py --gebied=51.05,3.72,8   # testbuild: enkel de scholen binnen 8 km van dat punt
```

Makkelijker is het venster **`build_gui.py`** (`.venv/Scripts/python build_gui.py`, met `--start` begint het meteen). Het toont per fase hoe ver de build is, met tempo en geschatte resterende tijd, waarmee hij nu bezig is, en apart de fouten (een school die wegvalt, een crash) en meldingen (bv. een download die later opnieuw geprobeerd wordt). Stoppen kan altijd: de downloads blijven in `data/cache`, dus *Start* gaat daarna verder waar hij was. Het volledige verloop komt ook in `data/build_vlaanderen.log`.

`--refresh` is wat de beheerpagina gebruikt.
- **Opnieuw opgehaald:** de officiële scholenlijsten (nieuwe of verdwenen scholen), de lijst met doorlichtingsverslagen, de schoolfiches (aanbod, campussen, contact) en de infomomenten.
- **Niet opnieuw opgehaald:** de verslag-PDF's en de coördinaten van adressen, want die veranderen niet.
- **Bron onbereikbaar:** dan gebruikt het de vorige versie uit de cache.
- **Foutmelding als antwoord:** de verslagendienst antwoordt bij drukte soms met een foutmelding in plaats van de lijst. Die wordt herkend, opnieuw geprobeerd en nooit in de cache gezet.
- **`data.js`:** wordt pas op het einde en in één keer vervangen. Mislukt er onderweg iets, dan blijft de oude staan. Eén school met onvolledige gegevens wordt overgeslagen (dat staat in het log), de rest gaat door.
- **Duur:** voor heel Vlaanderen de eerste keer enkele uren (duizenden fiches, verslaglijsten en PDF's; die worden eerst met drie tegelijk opgehaald). Daarna loopt het grotendeels uit de cache: een gewone herbouw duurt dan ±8 minuten. Het verloop van een build met de hand schrijf je best naar een log, bv. `data/build_vlaanderen.log`.
- **Cache:** `data/cache/` wordt voor heel Vlaanderen ±2 GB groot (vooral de verslag-PDF's).

In de handgemaakte STEM- en IW-lijst rond Gent is het verslag per school met de hand gekozen (`verslag=` in `LIJSTEN`). Verschijnt er een verslag uit een later schooljaar, dan meldt de beheerpagina dat. Je past het dan aan in `build_data.py` en deployt opnieuw. Voor de andere scholen kiest het script zelf het juiste doorlichtingsverslag (zie *Welk verslag*); oudere verslagen downloadt het enkel als het recentste niet over de school gaat.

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
4. neemt de coördinaten van elke campus uit het register (een deel staat in Lambert 2008 in plaats van Lambert 72; dat wordt omgerekend), anders van geo.api.vlaanderen.be;
5. haalt infomomenten en opendeurdagen op bij Onderwijskiezer (alle provincies), en vult aan via de schoolwebsite als die bron niets vermeldt;
6. schrijft:
   - `web/data.js`: de lijsten, de instellingen en welke kaarttegels er zijn (geen scholen);
   - `web/regio/<niveau>_<tegel>.json`: wat het overzicht nodig heeft van de scholen in die tegel, en hun plaats in de lijsten;
   - `web/fiche/<id>.json`: de zware details per school (tekst van de inspectie, verslagen, studieaanbod per campus, contact), plus de lichte gegevens zodat de fiche op zichzelf werkt;
   - `web/regio/overzicht.json`: de namen van lijsten en scholen, voor de beheerpagina.

Fietsroutes zitten niet in de data: die hangen af van het adres van de gebruiker. Het veld `formaat` in `data.js` gaat omhoog als de structuur wijzigt (nu 3).

## Hoe de scores berekend worden

**Inspectieoordeel.** Sinds 2023 beoordeelt de inspectie op vier niveaus: *beneden*, *benadert*, *volgens* of *overstijgt de verwachting* (1–4).
- De score is het gemiddelde van alle beoordeelde criteria, herschaald naar 0–100.
- Daarbij komt +8 voor een gunstig advies, 0 voor *gunstig met tekorten* en −20 voor een ongunstig advies.
- Verslagen van 2018–2023 (inspectie 2.0, brede doorlichting) schrijven het niveau niet bij elk criterium, maar enkel als symbool in de tabellen van het hoofdstuk *Samenvatting*. `build_data.py` leest die tabellen met **pypdf**, op basis van de positie van elk symbool. De betekenis van de symbolen komt uit de legende van het verslag zelf; een rij hoort bij het criterium links, een kolom bij het vak erboven. Gecontroleerd tegen de pagina's zelf. pypdf is enkel nodig op de pc (`pip install -r requirements.txt`). Zonder pypdf (de lichte versie op de Pi) neemt de build die scores over uit de bestaande `web/fiche/*.json` van hetzelfde verslag. Lukt ook dat niet, dan telt de site de aanbevelingen: *kwaliteit borgen* = 3, *ontwikkelkansen benutten* = 2, *tekorten wegwerken* = 1.
- Nog oudere verslagen (doorlichtingsronde 3, vóór 2018) hebben geen schaal en geen aanbevelingen. Die scholen krijgen een neutrale score: de mediaan van de andere scholen in dezelfde lijst (over heel Vlaanderen), 8 punten minder bij een beperkt gunstig advies, of 20 punten minder bij een ongunstig advies. Zo scoort een school die lang niet doorgelicht is als een doorsnee school, niet lager. Bij de lagere scholen in Gent gaat het om 16 vestigingen (14 schoolnummers). Voor hen bestaat echt geen recenter verslag: niet in de verslagen-API, niet in de zoekpagina van de onderwijsinspectie zelf, niet onder het nummer van een doorlichtingseenheid en niet als verslag van een andere school dat hun adres vermeldt. Ze zijn sinds 2018 nog niet doorgelicht.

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
- Een gevoelsafstand van 2,5 km of minder geeft 100 punten (lagere school: 0,8 km). Daarna zakt de score tot 0 bij de verste school in je lijst, dus binnen de afstandsfilter en de andere filters. Die grens ligt nooit dichter dan 20 km (22 km voor de IW-lijst; lagere school: 5 km). In de stad verandert de score daardoor niet. Op het platteland, waar alle scholen ver liggen, maakt de afstand zo toch nog verschil. (Een middelbare school tot 25 km ver staat wel in de lijst: wie met de bus of trein gaat, ziet ze zo nog.)
- De fiche van een school rekent met dezelfde afstandsfilter als de ranking. Die keuze blijft bewaard zolang het tabblad open is.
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
build_data.py    verzamelt schooldata -> web/data.js, web/regio/, web/fiche/; bevat ook de route-analyse
build_gui.py     venster om build_data.py te starten en te volgen (voortgang, fouten, log)
web/
  index.html     overzichtspagina          app.js     logica overzicht
  school.html    schoolfiche               school.js  logica fiche
  common.js      gedeeld: adres, routes, scores, header
  style.css      opmaak (licht/donker)
  data.js        gegenereerd: lijsten en instellingen (niet in git)
  regio/         gegenereerd: de scholen per kaarttegel + overzicht.json (niet in git)
  fiche/<id>.json  gegenereerd: details per school (tekst van de inspectie, aanbod, contact; niet in git)
data/cache/      downloads en berekende routes (niet in git)
data/stats.json  bezoekersstatistieken (niet in git)
deploy/          upload naar de Raspberry Pi (zie deploy/SETUP.md)
```

De webpagina's gebruiken [Leaflet](https://leafletjs.com) (via unpkg, met een SRI-hash) en OpenStreetMap-kaarttegels. Verder is er geen framework of build-stap.

## Raspberry Pi en Cloudflare

De site kan op dezelfde Pi en dezelfde Cloudflare-tunnel als de andere sites. De deploy zet de schooldata van de pc op de Pi, als één archief dat daar uitgepakt en in één keer omgewisseld wordt. De dienst luistert alleen op `127.0.0.1:8767`. Eenmalig voeg je in het Cloudflare-dashboard de hostname `scholen.jbouquet.be` toe. Uploaden doe je met het venster in `deploy/`; de stappen staan in [deploy/SETUP.md](deploy/SETUP.md).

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
