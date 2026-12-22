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

`launcher.py`, `build_data.py`, `admin.py`, `README.md` en de map `web/` (inclusief de gegenereerde `web/data.js`).

`data/`, `deploy/deploy_config.json` en lokale hulpscripts blijven op deze pc. Op de Pi worden `data/cache/` en `data/stats.json` (de bezoekersstatistieken) niet overschreven.

`pdftotext` is alleen nodig als je op de Pi zelf `python build_data.py` wilt draaien. Voor een gewone deploy volstaat de al gegenereerde `web/data.js`.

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

`launcher.py` schrijft geen requestlogs: adressen en coördinaten horen niet in journald. Alleen start en stop van de dienst, eventuele opstartfouten, het opruimen van de routecache, API-fouten en inlogpogingen op `/admin` (gelukt of verkeerd wachtwoord, zonder IP-adres). Een API-fout wordt gelogd als pad, type fout en plaats in de code (bv. `API-fout /api/route: HTTPError (HTTP 502) in build_data.py:156`), nooit met de foutmelding zelf, want die kan een adres bevatten. De unit begrenst het journal tot 100 regels per 30 seconden.

## Handige commando's op de Pi

```bash
systemctl status schoolvergelijk
journalctl -u schoolvergelijk -n 50 --no-pager
curl -s http://127.0.0.1:8767/api/health
curl -I http://127.0.0.1:8767/
systemctl status cloudflared
```
