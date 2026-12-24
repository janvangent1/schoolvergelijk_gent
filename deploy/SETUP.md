# Schoolvergelijk op de Raspberry Pi

De site is gewone HTML, CSS en JavaScript plus `launcher.py`. De Pi serveert die bestanden op `127.0.0.1:8767` via systemd. De bestaande Cloudflare-tunnel publiceert ze.

```
Browser
  └── Cloudflare Tunnel
        └── scholen.jbouquet.be  →  localhost:8767
```

De deployer schrijft:

- de sitebestanden in `/home/pi/schoolvergelijk`
- de systemd-unit `/etc/systemd/system/schoolvergelijk.service`

Hij laat nginx, cloudflared en de andere diensten op de Pi zoals hij ze vond. Misio blijft op 8765, hockey op 8766. De routecache in `data/cache/` blijft staan bij een update.

## Eenmalige Cloudflare-hostname

De tunnel beheer je in het Cloudflare-dashboard. Doe dit één keer, nadat de dienst draait.

1. Open [https://one.dash.cloudflare.com](https://one.dash.cloudflare.com)
2. **Networks** → **Tunnels**
3. Tunnel `jbouquet` → **⋯** → **Configure**
4. **Public Hostname** → **Add a public hostname**
5. Vul in:
   - **Subdomain:** `scholen`
   - **Domain:** `jbouquet.be`
   - **Path:** leeg
   - **Service type:** `HTTP`
   - **URL:** `localhost:8767`
6. **Save hostname**

Cloudflare maakt het DNS-record. Open daarna `https://scholen.jbouquet.be`.

## Deploy vanaf deze pc

```powershell
py -3 -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python deploy/deploy_schoolvergelijk.py
```

Het venster opent met host `192.168.1.11`, gebruiker `pi`. Vul het SSH-wachtwoord in, of kies een sleutel. **Deploy and start** uploadt de site en installeert de dienst.

Latere updates zijn dezelfde knop. Alleen `schoolvergelijk` wordt herstart.

Het venster onthoudt de laatste instellingen in `deploy/deploy_config.json`, inclusief het SSH-wachtwoord en het beheerwachtwoord. Dat bestand staat in `.gitignore`.

### Beheerwachtwoord

**Admin password** is het wachtwoord voor `/admin`, de pagina met bezoekersstatistieken. Het script schrijft het als base64 in `/etc/schoolvergelijk.env`. Alleen root kan dat bestand lezen, en systemd geeft het door aan de dienst (`EnvironmentFile=`).
- Laat je het veld leeg, dan blijft het wachtwoord dat al op de Pi staat.
- Staat er nog geen wachtwoord op de Pi, dan staat `/admin` uit en zegt het log dat.

## Wat er geüpload wordt

`launcher.py`, `build_data.py`, `admin.py`, `refresh.py`, `README.md` en de map `web/`, met de gegenereerde schooldata: `web/data.js`, en de duizenden bestanden in `web/regio/` (scholen per kaarttegel) en `web/fiche/` (details per school). Die laatste twee gaan als één archief naar de Pi; daar worden ze naast de live mappen uitgepakt en in één keer omgewisseld. Bouw de schooldata dus eerst op deze pc (`python build_data.py`, zie de README); ze zit niet in git.

`data/`, `deploy/deploy_config.json` en lokale hulpscripts blijven op deze pc. Op de Pi worden `data/cache/` en `data/stats.json` (de bezoekersstatistieken) niet overschreven.

**Op de Pi wordt de schooldata niet ververst.** De site bevat alle scholen van Vlaanderen; een build duurt uren en gebeurt op deze pc. De dienst start met `--no-refresh`, en de deploy zet ook `data/geen_verversen` op de Pi (zo staat verversen ook uit bij een oudere dienst). De beheerpagina toont dan enkel de datum van de gegevens. Nieuwe gegevens: op de pc opnieuw bouwen en deployen. De pagina's laden hun scripts en `data.js` met `?v=<wijzigingstijd>` in de URL, en de regio's en fiches met de versie van de data: na een deploy toont geen browser of Cloudflare nog een oude kopie.

## Eigen routeserver (BRouter)

De knop **Install local BRouter** zet een eigen BRouter op de Pi. Fietsroutes worden dan op de Pi berekend, in minder dan een seconde, in plaats van aan te schuiven bij de gratis server brouter.de. Die is bij drukte traag en weigert dan soms aanvragen. De knop:

- installeert Java 17 (`openjdk-17-jre-headless`), alleen als er nog geen Java is;
- haalt BRouter 1.7.11 van GitHub en de kaart van Vlaanderen (`E0_N50.rd5`, ongeveer 80 MB) van brouter.de, in `/home/pi/brouter`;
- installeert de dienst `brouter-local`. Die luistert alleen op `127.0.0.1:17777`, met maximaal 512 MB geheugen, en houdt geen requestlog bij, want daarin zouden coördinaten staan;
- installeert `schoolvergelijk` opnieuw, zodat die de eigen server gebruikt. Antwoordt die niet, dan valt de site terug op brouter.de.

brouter.de ververst de kaart wekelijks. Druk af en toe opnieuw op de knop: hij downloadt de kaart alleen als er een nieuwere is.

Weghalen kan zo:

```bash
sudo systemctl disable --now brouter-local
sudo rm /etc/systemd/system/brouter-local.service && sudo systemctl daemon-reload
rm -rf ~/brouter
```

Daarna deploy je opnieuw. `sudo apt remove openjdk-17-jre-headless` haalt ook Java weg.

## Controles van het script

Voor een herstart noteert het of cloudflared, nginx en de andere bekende diensten draaien, en of hun poorten luisteren. Daarna opnieuw. Als er één wegvalt, zegt het log dat.

Op de Pi zelf wordt de site gecontroleerd met `http://127.0.0.1:8767/api/health` en de homepage.

## Rate limiting

De launcher beperkt per bezoeker (`CF-Connecting-IP`): 30 adreszoekopdrachten en 80 routeberekeningen per minuut. Een eerste bezoek vraagt de routes van alle scholen in de lijst, dus die limiet moet ruim genoeg zijn. Routes mogen alleen binnen België.

Optioneel, als extra slot aan de Cloudflare-kant (gratis plan: één rate-limitingregel):

```
Security -> WAF -> Rate limiting rules -> Create rule
Name:      Schoolvergelijk API
If:        Hostname equals scholen.jbouquet.be and URI Path starts with /api/
Rate:      20 requests per 10 seconds, counted per IP
Then:      Block
```

## Wat er gelogd wordt

`launcher.py` schrijft geen requestlogs: adressen en coördinaten horen niet in journald. Alleen start en stop van de dienst, eventuele opstartfouten, het opruimen van de routecache, API-fouten en inlogpogingen op `/admin` (gelukt of verkeerd wachtwoord, zonder IP-adres). Een verversing van de schooldata geeft een regel bij de start en een bij het einde (`schooldata: klaar na 3 min 28 s`); het volledige verloop staat in `data/refresh.log`. Een API-fout wordt gelogd als pad, type fout en plaats in de code (bv. `API-fout /api/route: HTTPError (HTTP 502) in build_data.py:156`), nooit met de foutmelding zelf, want die kan een adres bevatten. De unit begrenst het journal tot 100 regels per 30 seconden.

## Handige commando's op de Pi

```bash
systemctl status schoolvergelijk
journalctl -u schoolvergelijk -n 50 --no-pager
curl -s http://127.0.0.1:8767/api/health
curl -I http://127.0.0.1:8767/
systemctl status cloudflared
```
