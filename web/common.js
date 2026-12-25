/* Gedeelde logica: data, gekozen adres, routes, scores, hulpfuncties, header. */
(function () {
  "use strict";
  const D = window.SCHOOL_DATA;
  const SV = (window.SV = { D });
  if (!D) return;
  D.scholen = {};   // komt per regio uit web/regio/ (SV.start)
  // scores staan compact: [onderdeel, criterium, score] als plaatsen in D.namen
  const unpack = (s) => {
    const v = s.verslag;
    if (D.namen && v && v.ratings && v.ratings.length && Array.isArray(v.ratings[0]))
      v.ratings = v.ratings.map(([a, b, c]) => ({ sectie: D.namen[a], criterium: D.namen[b], score: c }));
    return s;
  };

  // ---------- thema
  const root = document.documentElement;
  root.dataset.theme = localStorage.getItem("theme") || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  SV.toggleTheme = () => {
    root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
    localStorage.setItem("theme", root.dataset.theme);
  };
  SV.css = (v) => getComputedStyle(document.querySelector(".viz-root")).getPropertyValue(v).trim();

  // ---------- lijst en niveau (lagere of middelbare school)
  // De lijst komt uit de URL, anders de laatst gekozen lijst. Is er nog niets gekozen, dan toont de
  // startpagina eerst de keuze lagere of middelbare school (SV.needChoice).
  const params = new URLSearchParams(location.search);
  SV.params = params;
  const LIJST_KEY = "sv_lijst";
  let key = params.get("lijst");
  if (!D.lijsten[key]) {
    const saved = localStorage.getItem(LIJST_KEY);
    key = D.lijsten[saved] ? saved : null;
  }
  SV.needChoice = !key;
  SV.lijstKey = key || "stem";
  if (key) {
    localStorage.setItem(LIJST_KEY, key);
    localStorage.setItem(`${LIJST_KEY}::${D.lijsten[key].niveau}`, key);
  }
  SV.L = D.lijsten[SV.lijstKey];
  SV.niveau = SV.L.niveau;
  SV.isBao = SV.niveau === "bao";
  SV.stemLike = SV.lijstKey === "stem" || SV.lijstKey === "iw";
  /** De lijst om naartoe te gaan voor een niveau: de laatst gebruikte van dat niveau, anders de eerste. */
  SV.lijstVoor = (niveau) => {
    const saved = localStorage.getItem(`${LIJST_KEY}::${niveau}`);
    return D.lijsten[saved] ? saved : D.niveaus[niveau].lijsten[0];
  };
  // De scholen van de lijst komen pas na het laden van de regio rond het adres (SV.start); een lijst bevat per
  // school enkel het id en de score voor het aanbod, de school zelf staat één keer in D.scholen.
  SV.L.scholen = [];
  SV.heeftAanbod = !SV.isBao && !!SV.L.aanbod_label;   // "Alle middelbare scholen": zonder aanbodscore

  // ---------- constanten
  SV.COMP = SV.isBao ? [
    { key: "insp", label: "Inspectie­oordeel", color: "--series-1", def: 45 },
    { key: "fiets", label: "Weg naar school (afstand × kwaliteit)", color: "--series-3", def: 55 },
  ] : !SV.heeftAanbod ? [
    { key: "insp", label: "Inspectie­oordeel", color: "--series-1", def: 50 },
    { key: "fiets", label: "Fietsroute (afstand × kwaliteit)", color: "--series-3", def: 50 },
  ] : [
    { key: "insp", label: "Inspectie­oordeel", color: "--series-1", def: 40 },
    { key: "aanbod", label: SV.L.aanbod_label, color: "--series-2", def: 25 },
    { key: "fiets", label: "Fietsroute (afstand × kwaliteit)", color: "--series-3", def: 35 },
  ];
  SV.RCATS = [
    { key: "afgescheiden", label: "Afgescheiden fietspad / autovrij" },
    { key: "rustig", label: "Rustige straat" },
    { key: "gemengd", label: "Drukkere weg" },
    { key: "slecht", label: "Hoofdweg zonder afgescheiden fietspad" },
  ];
  SV.LV = { 1: "Beneden de verwachting", 2: "Benadert de verwachting", 3: "Volgens de verwachting", 4: "Overstijgt de verwachting" };
  SV.LV_SHORT = { 1: "Beneden", 2: "Benadert", 3: "Volgens", 4: "Overstijgt" };
  SV.ADV = { gunstig: "Gunstig advies", gunstig_met_tekorten: "Gunstig, met tekorten", ongunstig: "Ongunstig advies" };
  SV.ADV_ICON = { gunstig: "✓", gunstig_met_tekorten: "!", ongunstig: "✕" };
  SV.KO = ["Visie en strategisch beleid", "Organisatiebeleid", "Onderwijskundig beleid", "Cyclische evaluatie van de kwaliteit", "Betrouwbare evaluatie van de kwaliteit", "Borgen en bijsturen"];
  SV.KO_SHORT = ["Visie & strategie", "Organisatiebeleid", "Onderwijskundig beleid", "Cyclische evaluatie", "Betrouwbare evaluatie", "Borgen & bijsturen"];
  SV.OLP = ["Leef- en leerklimaat", "Leer- en ontwikkelingsgerichte didactiek", "Effectieve feedback", "Materiële leef- en leeromgeving", "Onderwijs en begeleiding op maat"];
  SV.OLP_SHORT = ["Leef- & leerklimaat", "Didactiek", "Feedback", "Materiële omgeving", "Begeleiding op maat"];
  SV.STEM_SECT = /SC ?6|STEM|exacte wetenschappen|inzake wiskunde|in technologie|Natuurwetenschappen in de eerste|DBK|technieken/i;
  SV.NON_OLP = /^(Kwaliteitsontwikkeling|Begeleidingsprincipes|Het personeelsbeleid|De rapportering|Personeelsbeleid|De leerlingenbegeleiding|Het omgaan met diversiteit|(De )?studiebekrachtiging)/i;

  // ---------- helpers
  SV.clamp = (x, a = 0, b = 100) => Math.max(a, Math.min(b, x));
  SV.mean = (a) => (a.length ? a.reduce((s, x) => s + x, 0) / a.length : null);
  SV.median = (a) => {
    if (!a.length) return null;
    const b = a.slice().sort((x, y) => x - y), h = b.length >> 1;
    return b.length % 2 ? b[h] : (b[h - 1] + b[h]) / 2;
  };
  /** Afstand in vogelvlucht, in meter. */
  SV.hav = (lat1, lon1, lat2, lon2) => {
    const rad = Math.PI / 180, dp = (lat2 - lat1) * rad, dl = (lon2 - lon1) * rad;
    const a = Math.sin(dp / 2) ** 2 + Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.sin(dl / 2) ** 2;
    return 2 * 6371000 * Math.asin(Math.sqrt(a));
  };
  SV.fmt = (x, d = 0) => (x == null || Number.isNaN(x) ? "–" : x.toLocaleString("nl-BE", { minimumFractionDigits: d, maximumFractionDigits: d }));
  SV.esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  SV.advBadge = (a) => (a ? `<span class="badge ${a}" title="Doorlichting: ${SV.ADV[a]}"><span class="dot"></span>${SV.ADV_ICON[a]}<span class="bt"> ${SV.ADV[a]}</span></span>` : "");
  // korte naam voor labels: zonder het algemene voorvoegsel ("Stedelijke Basisschool - ", "Vrije Basisschool ", ...),
  // zodat het herkenbare deel overblijft ("Mariavreugde", "De Wijze Eik Casierlaan")
  SV.kortNaam = (naam) => {
    const n = String(naam || "")
      .replace(/^(Stedelijke|Vrije|Gemeentelijke)\s+(Basisschool|Lagere School)\s*-?\s*/i, "")
      .replace(/^GO!\s+Basisschool\s+/i, "")
      .replace(/\s+[–-]\s+vestiging\s+/i, " · ")
      .replace("GO! atheneum + middenschool", "GO!").replace("Technisch Instituut", "TI").replace(/\bcampus\s+/i, "")
      .trim()
      // een lange ondertitel ("Kindcentrum Drakena - Een zorgzame speelleeromgeving") weglaten
      .replace(/^(.{6,}?) - .{12,}$/, (x, a) => (x.length > 34 ? a : x));
    return n.length < 3 || /^\d+$/.test(n) ? naam : n;
  };
  // korte omschrijving van een verslag voor tabellen: soort doorlichting en maand van het bezoek
  SV.verslagSoort = (type) => {
    const t = String(type || "").toLowerCase(), d = t.match(/(\d)-daagse/);
    return /op maat/.test(t) ? "doorlichting op maat" : d ? `${d[1]}-daagse doorlichting` : /brede/.test(t) ? "brede doorlichting"
      : /inspectie 2\.0/.test(t) ? "doorlichting (inspectie 2.0)" : /ronde 3/.test(t) ? "doorlichting ronde 3"
      : /erkenning/.test(t) ? "erkenningsdoorlichting" : String(type || "").replace(/\s*\([^)]*\)\s*$/, "");
  };
  SV.MAANDEN = ["jan.", "feb.", "mrt.", "apr.", "mei", "jun.", "jul.", "aug.", "sep.", "okt.", "nov.", "dec."];
  SV.verslagMaand = (v) => {
    const m = String(v.datum || "").match(/(\d{1,2})[/-](\d{1,2})[/-](\d{4})/);
    return m ? `${SV.MAANDEN[+m[2] - 1]} ${m[3]}` : v.schooljaar || "?";
  };
  SV.schoolUrl = (id) => `school.html?lijst=${SV.lijstKey}&id=${encodeURIComponent(id)}`;
  SV.INFO_SOORT = { opendeurdag: "Opendeurdag", infoavond: "Infoavond", infomoment: "Infomoment" };
  SV.isoToday = () => {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  };
  SV.fmtDag = (iso, kort) => {
    if (!iso) return "–";
    const [y, m, d] = iso.split("-").map(Number);
    return new Date(y, m - 1, d).toLocaleDateString("nl-BE", kort
      ? { weekday: "short", day: "numeric", month: "short" }
      : { weekday: "long", day: "numeric", month: "long", year: "numeric" });
  };
  SV.momenten = (s) => (s.infomomenten || []).slice().sort((a, b) => a.datum.localeCompare(b.datum) || String(a.plaats || "").localeCompare(String(b.plaats || "")));
  SV.komend = (s) => SV.momenten(s).filter((m) => m.datum >= SV.isoToday());
  SV.volgend = (s) => SV.komend(s)[0] || null;
  SV.momentKort = (m) => `${SV.fmtDag(m.datum, true)}${m.tijd ? " · " + m.tijd : ""}`;
  // "geen": de school zelf heeft geen 1ste graad; die zit dan meestal in een aparte middenschool
  SV.graadLabel = (s) => (s.middenschool ? `middenschool (enkel 1ste graad: ${s.eerste_graad})`
    : s.eerste_graad === "geen" ? "geen eigen 1ste graad (vaak een aparte middenschool)" : `1ste graad: ${s.eerste_graad}`);
  SV.KLEUTER = { ja: "met kleuterschool", elders: "kleuterschool op een andere vestiging", nee: "geen kleuterschool" };
  SV.methodeLabel = (s) => (s.methode ? (/methode|onderwijs$|GOVA|school$/i.test(s.methode) ? s.methode : s.methode + "school") : "");
  /** De korte extra regel onder de naam: graad (middelbaar) of methode en kleuterschool (lager). */
  SV.extraLabel = (s) => (s.niveau === "bao"
    ? [SV.methodeLabel(s), SV.KLEUTER[s.kleuter]].filter(Boolean).join(" · ")
    : SV.graadLabel(s));
  /** Reistijd: te voet voor de lagere school, met de fiets voor de middelbare. */
  SV.minutenVoor = (km, fietsMin) => (SV.isBao ? Math.round((km / D.wandel_kmu) * 60) : fietsMin ?? Math.round((km / D.fiets_kmu) * 60));
  SV.tijdWoord = SV.isBao ? "te voet" : "met de fiets";
  SV.bronLabel = (bron) => (!bron || bron === "Onderwijskiezer" ? "Onderwijskiezer" : "schoolwebsite");

  // ---------- tooltip
  let tip;
  SV.showTip = (ev, html) => {
    if (!tip) tip = document.getElementById("tip");
    tip.innerHTML = html; tip.hidden = false;
    const pad = 14, w = tip.offsetWidth, h = tip.offsetHeight;
    let x = ev.clientX + pad, y = ev.clientY + pad;
    if (x + w > innerWidth - 8) x = ev.clientX - w - pad;
    if (y + h > innerHeight - 8) y = ev.clientY - h - pad;
    tip.style.left = x + "px"; tip.style.top = y + "px";
  };
  SV.hideTip = () => { if (tip) tip.hidden = true; };
  // Op een aanraakscherm bestaat er geen "muis erover": tikken toont de uitleg, tikken ergens anders of
  // scrollen verbergt ze. Het tikken op een element met uitleg selecteert dan niet ook de rij eronder.
  let lastPointer = "mouse";
  addEventListener("pointerdown", (e) => { lastPointer = e.pointerType; }, true);
  addEventListener("click", () => { if (lastPointer !== "mouse") SV.hideTip(); });
  addEventListener("scroll", SV.hideTip, { passive: true });
  SV.bindTip = (el, fn) => {
    el.addEventListener("mousemove", (e) => { if (lastPointer === "mouse") SV.showTip(e, fn()); });
    el.addEventListener("mouseleave", SV.hideTip);
    el.addEventListener("click", (e) => {
      if (lastPointer === "mouse") return;
      e.stopPropagation();
      SV.showTip(e, fn());
    });
  };

  // ---------- vertrekadres + routes
  const ORIGIN_KEY = "sv_origin";
  SV.origin = () => {
    try { const o = JSON.parse(localStorage.getItem(ORIGIN_KEY)); if (o && o.lat) return o; } catch (e) { /* */ }
    return null; // geen standaardadres: de gebruiker moet eerst een adres ingeven
  };
  const routeStoreKey = (o) => `sv_routes::${o.lat.toFixed(5)},${o.lon.toFixed(5)}`;
  // De routes van één adres staan als één groot JSON-object in localStorage. Eén keer inlezen en in het
  // geheugen houden: anders wordt het bij elke schuifbeweging per school opnieuw geparsed.
  let memo = { key: null, st: null };
  addEventListener("storage", () => { memo = { key: null, st: null }; }); // ander tabblad schreef iets
  function loadStore(o) {
    const k = routeStoreKey(o);
    if (memo.key !== k) {
      let st = {};
      try { st = JSON.parse(localStorage.getItem(k)) || {}; } catch (e) { /* */ }
      memo = { key: k, st };
    }
    return memo.st;
  }
  function saveStore(o, st) {
    memo = { key: routeStoreKey(o), st };
    try { localStorage.setItem(routeStoreKey(o), JSON.stringify(st)); }
    catch (e) { // vol: oudere adressen opruimen
      Object.keys(localStorage).filter((k) => k.startsWith("sv_routes::") && k !== routeStoreKey(o)).forEach((k) => localStorage.removeItem(k));
      try { localStorage.setItem(routeStoreKey(o), JSON.stringify(st)); } catch (e2) { console.warn("opslag vol", e2); }
    }
  }
  /** Route voor school s naar campus ci (0 = hoofdcampus) vanaf het gekozen adres; null als nog niet berekend. */
  SV.route = (s, ci = 0) => {
    const o = SV.origin();
    if (!o) return null;
    return loadStore(o)[`${s.id}#${ci}`] || null;
  };
  /** De scholen waarvoor een echte route berekend wordt. Bij de lagere scholen (veel scholen, kleine afstanden)
   *  enkel de dichtstbijzijnde L.route_max; voor de andere blijft de afstand een schatting. */
  SV.routeTargets = (scholen) => {
    const n = SV.L.route_max, o = SV.origin();
    if (!n || !o || scholen.length <= n) return scholen;
    return scholen.map((s) => [SV.hav(o.lat, o.lon, s.lat, s.lon), s]).sort((a, b) => a[0] - b[0]).slice(0, n).map((x) => x[1]);
  };
  SV.missingRoutes = (scholen) => SV.routeTargets(scholen).filter((s) => !SV.route(s, 0));
  /** Klaar om te tonen: er is een server en een adres. Ontbrekende routes worden intussen geschat. */
  SV.ready = () => SV.hasServer && !!SV.origin();

  // ---------- schatting zolang de echte fietsroute er niet is
  // Gemeten op 121 routes rond Gent: de route is mediaan 1,25 × de afstand in vogelvlucht en de
  // gevoelsafstand ligt bij q = 1 nog 27 % hoger dan de afstand. Zodra er een paar echte routes vanaf
  // dit adres zijn, rekenen we met hun medianen.
  const EST = { omweg: 1.25, P: 0.27 };
  function estFactors(o) {
    const st = loadStore(o), om = [], pp = [];
    SV.L.scholen.forEach((s) => {
      const r = st[`${s.id}#0`];
      const h = SV.hav(o.lat, o.lon, s.lat, s.lon);
      if (!r || !r.km || h < 300) return;
      om.push((r.km * 1000) / h);
      pp.push((SV.gevoelKm(r, 1) - r.km) / r.km);
    });
    // begrensd: een paar vreemde eerste routes (grote omweg rond water of spoor) mogen de schatting niet ontsporen
    return om.length >= 3 ? { omweg: SV.clamp(SV.median(om), 1.05, 2), P: SV.clamp(SV.median(pp), 0, 1.5) } : EST;
  }
  /** "4,2 km · 18′", met ≈ ervoor als het een schatting is. */
  SV.kmLabel = (s) => (s.km == null ? "–" : `${s.est ? "≈ " : ""}${SV.fmt(s.km, 1)} km · ${s.minuten}′${SV.isBao ? " te voet" : ""}`);
  SV.updateGate = () => {
    const ok = SV.ready() && !SV.needChoice && SV.L.scholen.length > 0;
    document.body.classList.toggle("no-origin", !ok);
    document.body.classList.toggle("choose", !!SV.needChoice);
    if (!ok) SV.renderWelcome();
    return ok;
  };
  SV.computing = false;
  SV.renderWelcome = () => {
    const el = document.getElementById("welcome");
    if (!el) return;
    const o = SV.origin();
    if (SV.needChoice) {
      const so = D.niveaus.so.lijsten.map((k) => `<a class="chip pickchip" href="index.html?lijst=${k}">${SV.esc(D.lijsten[k].kort)}</a>`).join("");
      el.innerHTML = `<h2>Wat zoek je?</h2>
        <div class="choice">
          <a class="choicebtn" href="index.html?lijst=bao"><b>Lagere school</b><span>${SV.fmt(D.lijsten.bao.aantal)} lagere scholen in Vlaanderen en Brussel: doorlichting, afstand te voet of met de fiets, net, onderwijsmethode en kleuterschool.</span></a>
          <div class="choicebtn"><a href="index.html?lijst=${SV.lijstVoor("so")}"><b>Middelbare school</b><span>${SV.fmt((D.aantal_scholen || {}).so)} middelbare scholen in Vlaanderen en Brussel: doorlichting, studieaanbod voor wat je kind graag doet en de fietsroute.</span></a>
            <div class="chips">Interesse: ${so}</div></div>
        </div>
        <p class="muted small">Je kan later altijd wisselen bovenaan de pagina.</p>`;
      return;
    }
    const privacy = `<p class="muted small">Je adres wordt alleen in deze browser bewaard. Om het te vinden en de fietsroutes te berekenen, wordt het naar geo.api.vlaanderen.be (adressen), brouter.de (routes) en een OpenStreetMap-dienst (straatnamen) gestuurd.</p>`;
    if (!SV.hasServer) {
      el.innerHTML = `<h2>Start de site via de launcher</h2><p>Open een terminal in de projectmap en voer <code>python launcher.py</code> uit. Zonder de lokale server kunnen de fietsroutes niet berekend worden.</p>`;
    } else if (!o) {
      el.innerHTML = `<h2>Geef eerst je adres in</h2>
        <p>De ranking houdt rekening met de ${SV.isBao ? "weg" : "fietsroute"} van bij jou thuis naar elke school: de afstand, de reistijd en hoe veilig de route is.
        Vul daarom eerst rechtsboven je adres in (straat, huisnummer, gemeente) en klik op <b>Bereken</b>.
        De ranking verschijnt meteen, met een geschatte afstand; de echte fietsroutes komen er de eerste keer in 1 à 3 minuten bij.
        Je ziet de scholen binnen ${SV.straalKm()} km van je adres, overal in Vlaanderen en Brussel.</p>${privacy}`;
    } else if (SV.laadFout) {
      el.innerHTML = `<h2>De scholen konden niet geladen worden</h2><p>Probeer de pagina opnieuw te laden. (${SV.esc(SV.laadFout)})</p>`;
    } else if (!SV.L.scholen.length) {
      el.innerHTML = `<h2>Geen scholen gevonden</h2><p>Er staan geen scholen uit deze lijst binnen ${SV.straalKm()} km van <b>${SV.esc(o.label)}</b>.
        Kies een andere interesse bovenaan, of kijk of het adres klopt.</p>`;
    }
  };
  SV.hasServer = location.protocol.startsWith("http");
  /** Route via de lokale server berekenen en opslaan. */
  SV.fetchRoute = async (s, ci = 0, names = false) => {
    const o = SV.origin();
    const c = s.campussen[ci];
    const q = new URLSearchParams({ flat: o.lat, flon: o.lon, tlat: c.lat, tlon: c.lon, key: `${s.id}_${ci}`, names: names ? "1" : "0" });
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), 150000);
    let res;
    try { res = await fetch("/api/route?" + q, { signal: ctl.signal }); } finally { clearTimeout(timer); }
    const js = await res.json();
    if (!res.ok || js.fout) throw new Error(js.fout || res.statusText);
    js._ts = Date.now();
    const st = loadStore(o);
    const old = st[`${s.id}#${ci}`];
    // de fiche kan dezelfde route intussen mét straatnamen opgehaald hebben: die niet overschrijven
    if (!names && old && old.namen_geprobeerd) return old;
    st[`${s.id}#${ci}`] = js;
    saveStore(o, st);
    return js;
  };
  SV.computeAll = async (scholen, onProgress) => {
    const todo = SV.missingRoutes(scholen);
    let done = 0, errors = 0;
    const queue = [...todo];
    const worker = async () => {
      while (queue.length) {
        const s = queue.shift();
        let ok = false;
        try { await SV.fetchRoute(s, 0, false); ok = true; } catch (e) { errors++; console.warn(s.id, e); }
        done++; onProgress && onProgress(done, todo.length, ok ? s : null);
      }
    };
    await Promise.all([worker(), worker(), worker()]);
    return errors;
  };
  SV.setOrigin = (o) => { if (o) localStorage.setItem(ORIGIN_KEY, JSON.stringify({ label: o.label, lat: o.lat, lon: o.lon })); else localStorage.removeItem(ORIGIN_KEY); };

  // ---------- gewichten
  const W_KEY = SV.isBao ? "sv_weights::bao" : "sv_weights";
  SV.weights = () => {
    let w = {};
    try { w = JSON.parse(localStorage.getItem(W_KEY)) || {}; } catch (e) { /* */ }
    const out = {};
    SV.COMP.forEach((c) => { out[c.key] = w[c.key] ?? c.def; });
    out.q = w.q ?? 1;
    return out;
  };
  SV.saveWeights = (w) => localStorage.setItem(W_KEY, JSON.stringify(w));

  // ---------- shortlist (max. 4 scholen, per lijst)
  SV.SHORTLIST_MAX = 4;
  const shortKey = () => `sv_shortlist::${SV.lijstKey}`;
  SV.shortlist = () => {
    try {
      const ids = JSON.parse(localStorage.getItem(shortKey())) || [];
      const known = new Set(SV.L.scholen.map((s) => s.id));
      return ids.filter((id) => known.has(id)).slice(0, SV.SHORTLIST_MAX);
    } catch (e) { return []; }
  };
  SV.saveShortlist = (ids) => localStorage.setItem(shortKey(), JSON.stringify(ids.slice(0, SV.SHORTLIST_MAX)));
  SV.inShortlist = (id) => SV.shortlist().includes(id);
  SV.toggleShortlist = (id) => {
    const ids = SV.shortlist();
    const i = ids.indexOf(id);
    if (i >= 0) { ids.splice(i, 1); SV.saveShortlist(ids); return { ok: true, ids }; }
    if (ids.length >= SV.SHORTLIST_MAX) return { ok: false, ids, fout: `Je kan hoogstens ${SV.SHORTLIST_MAX} scholen vergelijken. Haal er eerst een van de shortlist.` };
    ids.push(id); SV.saveShortlist(ids); return { ok: true, ids };
  };

  // ---------- korte melding onderaan (in plaats van een alert-venster)
  let toastTimer;
  SV.toast = (msg) => {
    const el = document.getElementById("toast");
    if (!el) return;
    el.textContent = msg;
    el.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.hidden = true; }, 4000);
  };

  /** Balk onderaan het scherm met de scholen op de shortlist. onCompare: functie die de vergelijking opent
   *  (overzichtspagina); zonder onCompare linkt de knop naar de overzichtspagina (fiche). onChange: na wissen. */
  SV.renderShortBar = (onCompare, onChange) => {
    const bar = document.getElementById("shortBar");
    if (!bar) return;
    const schools = SV.shortlist().map((id) => SV.L.scholen.find((s) => s.id === id)).filter(Boolean);
    bar.hidden = !schools.length;
    document.body.classList.toggle("has-shortbar", schools.length > 0);
    if (!schools.length) { bar.innerHTML = ""; return; }
    const n = schools.length, kan = n >= 2;
    bar.innerHTML = `
      <span class="sb-n"><b>${n}</b>/${SV.SHORTLIST_MAX}<span class="sb-lbl"> op je shortlist</span></span>
      <span class="sb-chips">${schools.map((s) => `<span class="sb-chip" title="${SV.esc(s.naam)}">${SV.esc(s.naam)}<button type="button" data-unshort="${SV.esc(s.id)}" aria-label="${SV.esc(s.naam)} van de shortlist halen">×</button></span>`).join("")}</span>
      ${kan ? (onCompare ? `<button type="button" class="primary" id="sbGo">Vergelijk →</button>`
        : `<a class="primary btnlink" href="index.html?lijst=${SV.lijstKey}&vergelijk=1">Vergelijk →</a>`)
        : `<span class="muted small sb-hint">vink nog een school aan om te vergelijken</span>`}`;
    const go = document.getElementById("sbGo");
    if (go) go.onclick = onCompare;
    bar.querySelectorAll("[data-unshort]").forEach((b) => {
      b.onclick = () => { SV.toggleShortlist(b.dataset.unshort); SV.renderShortBar(onCompare, onChange); onChange && onChange(); };
    });
  };

  // ---------- agenda (.ics)
  const icsEsc = (t) => String(t ?? "").replace(/\\/g, "\\\\").replace(/;/g, "\\;").replace(/,/g, "\\,").replace(/\r?\n/g, "\\n");
  /** Regels van meer dan 75 bytes vouwen (RFC 5545). */
  const icsFold = (line) => {
    const enc = new TextEncoder();
    if (enc.encode(line).length <= 75) return line;
    const out = [];
    let cur = "", len = 0;
    for (const ch of line) {
      const n = enc.encode(ch).length;
      if (len + n > (out.length ? 74 : 75)) { out.push(cur); cur = ""; len = 0; }
      cur += ch; len += n;
    }
    out.push(cur);
    return out.join("\r\n ");
  };
  const ymd = (iso) => iso.replace(/-/g, "");
  const VTZ = ["BEGIN:VTIMEZONE", "TZID:Europe/Brussels",
    "BEGIN:DAYLIGHT", "TZOFFSETFROM:+0100", "TZOFFSETTO:+0200", "TZNAME:CEST", "DTSTART:19700329T020000", "RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU", "END:DAYLIGHT",
    "BEGIN:STANDARD", "TZOFFSETFROM:+0200", "TZOFFSETTO:+0100", "TZNAME:CET", "DTSTART:19701025T030000", "RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU", "END:STANDARD",
    "END:VTIMEZONE"];
  /** Een .ics-bestand met de gegeven momenten: items = [{ s: school, m: moment }]. Met een uur: een afspraak
   *  (zonder einduur 2 uur lang); zonder uur: een hele dag. */
  SV.ics = (items) => {
    const now = new Date().toISOString().replace(/[-:]/g, "").replace(/\.\d+/, "");
    const lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Waar doe ik mijn kind op school//NL", "CALSCALE:GREGORIAN", "METHOD:PUBLISH", ...VTZ];
    items.forEach(({ s, m }) => {
      const soort = SV.INFO_SOORT[m.soort] || m.soort || "Bezoek";
      const web = s.website || (s.fiche && s.fiche.website) || "";
      const t = /^(\d{1,2})\.(\d{2})(?: - (\d{1,2})\.(\d{2}))? uur$/.exec(m.tijd || "");
      // vaste UID per moment: twee keer importeren (apart en via de shortlist) geeft geen dubbele afspraak
      let h = 0;
      for (const ch of `${m.plaats || ""}|${m.soort || ""}`) h = (h * 31 + ch.codePointAt(0)) >>> 0;
      lines.push("BEGIN:VEVENT", `UID:${s.id}-${ymd(m.datum)}-${h.toString(36)}@schoolvergelijk`, `DTSTAMP:${now}`);
      if (t) {
        const sh = +t[1], sm = +t[2];
        let eh = t[3] != null ? +t[3] : sh + 2, em = t[3] != null ? +t[4] : sm;
        if (eh * 60 + em <= sh * 60 + sm || eh > 23) { eh = Math.min(sh + 2, 23); em = sh + 2 > 23 ? 59 : sm; }
        const hm = (h, mi) => `${String(h).padStart(2, "0")}${String(mi).padStart(2, "0")}00`;
        lines.push(`DTSTART;TZID=Europe/Brussels:${ymd(m.datum)}T${hm(sh, sm)}`, `DTEND;TZID=Europe/Brussels:${ymd(m.datum)}T${hm(eh, em)}`);
      } else {
        const [y, mo, d] = m.datum.split("-").map(Number);
        const nxt = new Date(Date.UTC(y, mo - 1, d + 1)).toISOString().slice(0, 10);
        lines.push(`DTSTART;VALUE=DATE:${ymd(m.datum)}`, `DTEND;VALUE=DATE:${ymd(nxt)}`);
      }
      const desc = [`${soort} van ${s.naam}.`, m.tijd && !t ? `Tijd: ${m.tijd}.` : "", web ? `Website: ${web}` : "",
        `Bron: ${SV.bronLabel(m.bron)}. Data kunnen wijzigen; kijk ook op de website van de school.`].filter(Boolean).join("\n");
      lines.push(`SUMMARY:${icsEsc(`${soort} ${s.naam}`)}`, `LOCATION:${icsEsc(m.plaats || s.adres || "")}`, `DESCRIPTION:${icsEsc(desc)}`);
      if (web) lines.push(`URL:${web.startsWith("http") ? web : "https://" + web}`);
      lines.push("END:VEVENT");
    });
    lines.push("END:VCALENDAR");
    return lines.map(icsFold).join("\r\n") + "\r\n";
  };
  SV.downloadIcs = (items, naam) => {
    if (!items.length) { SV.toast("Geen bezoekmomenten om in je agenda te zetten."); return; }
    const url = URL.createObjectURL(new Blob([SV.ics(items)], { type: "text/calendar;charset=utf-8" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = (naam || "bezoekmomenten").replace(/[^\w.-]+/g, "-").replace(/^-+|-+$/g, "").toLowerCase() + ".ics";
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  };

  // ---------- kleur volgens totaalscore (kaart): één blauwe tint, licht = lager, donker = hoger
  SV.SCORE_STAPPEN = [
    { min: 80, bg: "#0e3d7e", ink: "#fff", label: "80 of meer" },
    { min: 70, bg: "#1b64be", ink: "#fff", label: "70–79" },
    { min: 60, bg: "#257de0", ink: "#fff", label: "60–69" },
    { min: 50, bg: "#519ced", ink: "#0b0b0b", label: "50–59" },
    { min: -1, bg: "#84b9f3", ink: "#0b0b0b", label: "onder 50" },
  ];
  SV.scoreStap = (total) => SV.SCORE_STAPPEN.find((x) => (total ?? 0) >= x.min);

  // ---------- scores
  SV.gevoelKm = (r, q) => {
    if (!r) return null;
    let m = 0;
    for (const c of Object.keys(D.penalty)) m += (r.meter[c] || 0) * (1 + q * D.penalty[c]);
    m += (r.kasseien_m || 0) * D.kas_penalty * q;
    return m / 1000;
  };
  /** Routescore uit een gevoelsafstand in km: ≤ fiets_ok_km (2,5 km; lager: 0,8 km) = 100, daarna lager tot 0 bij
   *  SV.schaalKm: de gevoelsafstand van de verste school in je lijst, maar minstens fiets_max_km (20 km; lager: 5 km).
   *  In de stad blijft de score zo zoals hij was; op het platteland, waar alle scholen verder liggen, maakt de
   *  afstand ook dan nog verschil. */
  SV.okKm = SV.L.fiets_ok_km ?? 2.5;
  SV.schaalKm = SV.L.fiets_max_km;
  SV.fietsScore = (g, max = SV.schaalKm) => (g == null ? null : SV.clamp(((max - g) / (max - SV.okKm)) * 100));
  /** De afstandsfilter van de ranking ("99" = alle, "nN" = de N dichtstbij, een getal = max. km). De keuze blijft
   *  bewaard tijdens het bezoek, zodat de fiche met dezelfde lijst rekent als de ranking. */
  const kmKey = () => `sv_km::${SV.lijstKey}`;
  SV.afstandKeuze = () => {
    try { const v = sessionStorage.getItem(kmKey()); if (v) return v; } catch (e) { /* */ }
    return String(SV.L.km_standaard ?? 99);
  };
  SV.bewaarAfstand = (v) => { try { sessionStorage.setItem(kmKey(), v); } catch (e) { /* */ } };
  /** De scholen die binnen de afstandsfilter vallen (nadat hun afstand berekend is). */
  SV.binnenAfstand = (scholen, keuze = SV.afstandKeuze()) => {
    const dichtst = keuze.startsWith("n") ? +keuze.slice(1) : 0;
    const maxKm = dichtst ? Infinity : +keuze || Infinity;
    let uit = scholen.filter((s) => !s.buitenRegio && (s.km == null || s.km <= maxKm));
    if (dichtst && uit.length > dichtst) {
      const km = (s) => (s.km == null ? Infinity : s.km);
      uit = [...uit].sort((a, b) => km(a) - km(b)).slice(0, dichtst);
    }
    return uit;
  };
  SV.derive = (s) => {
    const R = s.verslag.ratings || [];
    s.hasRatings = R.length > 0;
    s.inspMean = SV.mean(R.map((r) => r.score));
    s.koMean = SV.mean(R.filter((r) => r.sectie === "Kwaliteitsontwikkeling").map((r) => r.score));
    const olpR = R.filter((r) => !SV.NON_OLP.test(r.sectie));
    s.olpMean = SV.mean(olpR.map((r) => r.score));
    s.stemSections = [...new Set(olpR.filter((r) => SV.STEM_SECT.test(r.sectie)).map((r) => r.sectie))];
    s.stemMean = SV.mean(olpR.filter((r) => SV.STEM_SECT.test(r.sectie)).map((r) => r.score));
    const adv = s.verslag.advies;
    // Verslagen van 2018–2023 (inspectie 2.0, brede doorlichting) hebben geen schaal, maar elke aanbeveling zegt hoe
    // een kwaliteitsgebied ervoor staat: 'kwaliteit borgen' = 3 (volgens de verwachting), 'ontwikkelkansen benutten'
    // = 2 (benadert), 'tekorten wegwerken' = 1 (beneden). Het gemiddelde daarvan telt als schaalgemiddelde.
    const T = s.verslag.telling;
    const nT = T ? T.borgen + T.kansen + T.tekorten : 0;
    s.fromAanb = !s.hasRatings && nT >= 3;
    if (s.fromAanb) s.inspMean = (3 * T.borgen + 2 * T.kansen + T.tekorten) / nT;
    s.scored = s.hasRatings || s.fromAanb;
    // nog oudere verslagen (zonder schaal of aanbevelingen) krijgen hieronder de neutrale waarde van de lijst
    s.sInsp = s.scored ? SV.clamp(((s.inspMean - 1) / 3) * 100 + (adv === "gunstig" ? 8 : adv === "ongunstig" ? -20 : 0)) : null;
    s.sAanbod = s.aanbod_score ?? null;
    s.tech = /technisch/i.test(s.naam) && SV.lijstKey === "stem";
    s.old = !s.scored;
    s.jaar = (s.verslag.datum || "").slice(-4);
  };
  // Neutraal = de mediaan van de scholen mét een nieuw verslag in deze lijst (over heel Vlaanderen, berekend bij
  // het bouwen van de data): een school die lang niet doorgelicht is, scoort dan als een doorsnee school, niet
  // lager. −8 bij een beperkt gunstig advies (gunstig met tekorten), −20 bij een ongunstig advies.
  SV.neutralInsp = SV.L.neutraal ?? 45;
  SV.OLD_ADV = { gunstig: 0, gunstig_met_tekorten: -8, ongunstig: -20 };
  const afwerken = (s) => {
    SV.derive(s);
    if (!s.scored) s.sInsp = SV.clamp(SV.neutralInsp + (SV.OLD_ADV[s.verslag.advies] || 0));
    return s;
  };

  // ---------- scholen rond het adres laden
  // De scholen staan per tegel in web/regio/<niveau>_<tegel>.json. De pagina laadt enkel de tegels binnen de
  // straal rond het vertrekadres (middelbaar 25 km, lager 10 km) en houdt de scholen binnen die straal.
  SV.tegelsVoor = (o) => {
    const T = D.tegels && D.tegels[SV.niveau];
    if (!T || !o) return [];
    const [gl, gn] = T.grootte, r = T.straal_km;
    const dLat = r / 111.2, dLon = r / (111.2 * Math.cos((o.lat * Math.PI) / 180));
    const have = new Set(T.bestanden), out = [];
    for (let i = Math.floor((o.lat - dLat) / gl); i <= Math.floor((o.lat + dLat) / gl); i++)
      for (let j = Math.floor((o.lon - dLon) / gn); j <= Math.floor((o.lon + dLon) / gn); j++)
        if (have.has(`${i}_${j}`)) out.push(`${i}_${j}`);
    return out;
  };
  SV.straalKm = () => (D.tegels && D.tegels[SV.niveau] ? D.tegels[SV.niveau].straal_km : 25);
  SV.geladen = null;   // de tegels die nu geladen zijn ("" = geen)
  async function laad() {
    const o = SV.origin();
    const keys = SV.needChoice || !SV.hasServer ? [] : SV.tegelsVoor(o);
    const v = encodeURIComponent(D.versie || D.gegenereerd || "");
    const delen = await Promise.all(keys.map(async (k) => {
      const res = await fetch(`regio/${SV.niveau}_${k}.json?v=${v}`);
      if (!res.ok) throw new Error(`regio ${k}: ${res.status}`);
      return res.json();
    }));
    const entries = [];
    delen.forEach((d) => {
      Object.assign(D.scholen, d.scholen);
      (d.lijsten[SV.lijstKey] || []).forEach((e) => entries.push(e));
    });
    Object.values(D.scholen).forEach(unpack);
    const R = SV.straalKm() * 1000;
    SV.L.scholen = entries.map((e) => Object.assign({}, D.scholen[e.id], e))
      .filter((s) => s.naam && o && SV.hav(o.lat, o.lon, s.lat, s.lon) <= R)
      .map(afwerken);
    SV.geladen = keys.join(",");
  }
  /** Een school uit haar fiche toevoegen (de fiche van een school buiten de geladen regio). */
  SV.voegToe = (licht, entry) => {
    if (!licht || SV.L.scholen.some((s) => s.id === licht.id)) return SV.L.scholen.find((s) => s.id === licht?.id);
    D.scholen[licht.id] = unpack(licht);
    const s = afwerken(Object.assign({}, licht, entry || {}));
    s.buitenRegio = true;
    SV.L.scholen.push(s);
    return s;
  };
  /** Laadt de scholen rond het adres en start dan de pagina (fn). Lukt het laden niet, dan start de pagina
   *  toch, zonder scholen, met een melding. */
  SV.start = (fn) => {
    laad().catch((e) => { console.error(e); SV.laadFout = String(e.message || e); }).then(fn);
  };

  /** Scoort de scholen met de huidige gewichten en het gekozen adres. Zonder berekende route wordt de
   *  afstand geschat uit de vogelvlucht (s.est = true). kies(scholen) geeft de scholen van je lijst (standaard:
   *  de afstandsfilter); de verste daarvan bepaalt waar de routescore 0 wordt. Het resultaat draagt die lijst
   *  als .gekozen (een Set). */
  SV.score = (scholen, w, kies = SV.binnenAfstand) => {
    const tot = SV.COMP.reduce((a, c) => a + w[c.key], 0) || 1;
    const o = SV.origin();
    const f = o ? estFactors(o) : null;
    const targets = new Set(SV.routeTargets(scholen).map((s) => s.id));
    scholen.forEach((s) => {
      const r = SV.route(s, 0);
      s.r = r;
      s.est = !r && !!f;
      s.geenRoute = !targets.has(s.id); // valt buiten de scholen waarvoor een route berekend wordt
      if (r) {
        s.km = r.km; s.minuten = SV.minutenVoor(r.km, r.minuten); s.gevoel = SV.gevoelKm(r, w.q);
      } else if (f) {
        s.km = (SV.hav(o.lat, o.lon, s.lat, s.lon) * f.omweg) / 1000;
        s.minuten = SV.minutenVoor(s.km);
        s.gevoel = s.km * (1 + w.q * f.P);
      } else {
        s.km = s.minuten = s.gevoel = null;
      }
    });
    const gekozen = new Set(kies(scholen));
    const verste = Math.max(0, ...[...gekozen].map((s) => s.gevoel ?? 0));
    SV.schaalKm = Math.max(SV.L.fiets_max_km, verste);
    const list = scholen.map((s) => {
      s.sFiets = SV.fietsScore(s.gevoel);
      const val = { insp: s.sInsp, aanbod: s.sAanbod ?? 0, fiets: s.sFiets ?? 0 };
      const parts = {};
      let total = 0;
      SV.COMP.forEach((c) => { parts[c.key] = (val[c.key] * w[c.key]) / tot; total += parts[c.key]; });
      return { s, parts, total };
    }).sort((a, b) => b.total - a.total);
    list.forEach((x, i) => { x.s.rank = i + 1; x.s.total = x.total; x.s.parts = x.parts; });
    list.gekozen = gekozen;
    return list;
  };

  // ---------- header met tabs + adresvak
  SV.renderHeader = (active, onOriginChange) => {
    const el = document.getElementById("hdr");
    const o = SV.origin();
    const tab = new URLSearchParams(location.search).get("tab");
    const tabQ = tab ? `&tab=${encodeURIComponent(tab)}` : "";
    // bovenaan: lagere of middelbare school; voor de middelbare school daaronder de interesses
    const niveaus = Object.entries(D.niveaus).sort(([a], [b]) => (a === "bao" ? -1 : b === "bao" ? 1 : 0)).map(([n, N]) =>
      `<a class="niv${!SV.needChoice && SV.niveau === n ? " on" : ""}" href="index.html?lijst=${SV.niveau === n ? active : SV.lijstVoor(n)}">${SV.esc(N.titel)}</a>`).join("");
    const tabs = SV.needChoice || SV.isBao ? "" : `<span class="tabs-lbl muted small">Interesse:</span>` + D.niveaus.so.lijsten.map((k) =>
      `<a class="tab${active === k ? " on" : ""}" href="index.html?lijst=${k}${tabQ}" title="${SV.esc(D.lijsten[k].titel)}">${SV.esc(D.lijsten[k].kort)}</a>`).join("");
    const tagline = SV.needChoice ? "Lagere en middelbare scholen in Vlaanderen en Brussel vergelijken"
      : SV.isBao ? "Lagere scholen in Vlaanderen en Brussel vergelijken" : "Middelbare scholen in Vlaanderen en Brussel vergelijken";
    el.innerHTML = `
      <div class="top">
        <div>
          <h1 class="sitename">Waar doe ik mijn kind op school?</h1>
          <div class="tagline muted small">${tagline}</div>
          <nav class="niveaus" aria-label="Soort school">${niveaus}</nav>
          ${tabs ? `<nav class="tabs" aria-label="Interesse">${tabs}</nav>` : ""}
        </div>
        <div class="addr${o ? " has-o" : ""}">
          <label for="addrIn">Vertrekadres</label>
          <div class="addr-row">
            <input id="addrIn" list="addrList" autocomplete="off" placeholder="Straat nr, gemeente" value="${SV.esc(o ? o.label : "")}">
            <datalist id="addrList"></datalist>
            <button id="addrGo" class="primary">Bereken</button>
            <button id="themeBtn" class="ghost" title="Licht/donker">◐</button>
          </div>
          <div class="addr-status muted small" id="addrStatus" aria-live="polite"></div>
          <div class="progress" id="addrProg" hidden><div></div></div>
        </div>
      </div>`;
    document.getElementById("themeBtn").onclick = () => { SV.toggleTheme(); onOriginChange && onOriginChange("theme"); };
    const inp = document.getElementById("addrIn"), dl = document.getElementById("addrList"), status = document.getElementById("addrStatus");
    let t;
    inp.addEventListener("input", () => {
      clearTimeout(t);
      if (!SV.hasServer || inp.value.length < 3) return;
      t = setTimeout(async () => {
        try {
          const res = await fetch("/api/suggest?q=" + encodeURIComponent(inp.value));
          const arr = await res.json();
          dl.innerHTML = arr.map((x) => `<option value="${SV.esc(x)}">`).join("");
        } catch (e) { /* */ }
      }, 250);
    });
    const go = async () => {
      if (SV.computing && SV.origin() && inp.value.trim() === SV.origin().label) return; // loopt al
      if (!SV.hasServer) { status.innerHTML = "Een eigen adres werkt alleen via <b>python launcher.py</b>."; return; }
      if (!inp.value.trim()) return;
      status.textContent = "Adres zoeken…";
      try {
        const res = await fetch("/api/geocode?q=" + encodeURIComponent(inp.value.trim()));
        const g = await res.json();
        if (!res.ok || g.fout) throw new Error(g.fout || "niet gevonden");
        SV.setOrigin(g);
        // een ander adres = andere scholen in de buurt: de pagina opnieuw laden (met de scholen rond het nieuwe
        // adres); de routes komen er daarna op de achtergrond bij
        if (!SV.needChoice) { status.textContent = "Scholen in de buurt laden…"; location.reload(); return; }
        onOriginChange && onOriginChange("origin");
      } catch (e) { status.textContent = "Fout: " + e.message; }
    };
    document.getElementById("addrGo").onclick = go;
    inp.addEventListener("keydown", (e) => { if (e.key === "Enter") go(); });
    if (!o) { el.querySelector(".addr").classList.add("attn"); setTimeout(() => inp.focus(), 0); }
    SV._onOriginChange = onOriginChange;
    SV.renderStatus();
  };
  /** Statusregel en voortgangsbalk onder het adresvak. Zoekt de elementen telkens opnieuw op: de header
   *  kan intussen opnieuw opgebouwd zijn. */
  SV.renderStatus = () => {
    const status = document.getElementById("addrStatus"), prog = document.getElementById("addrProg");
    if (!status) return;
    const o = SV.origin(), p = SV.progress;
    if (prog) {
      prog.hidden = !SV.computing;
      if (SV.computing && p) prog.firstElementChild.style.width = (p.n ? Math.round((p.done / p.n) * 100) : 0) + "%";
    }
    if (!o) { status.innerHTML = "<b>Geef je adres in om te starten.</b>"; return; }
    if (SV.needChoice) { // nog geen lijst gekozen: geen routes om te tellen
      status.innerHTML = `Vertrekadres <b>${SV.esc(o.label)}</b> · <a href="#" id="addrReset">adres wissen</a>`;
      document.getElementById("addrReset").onclick = (e) => { e.preventDefault(); SV.setOrigin(null); SV._onOriginChange && SV._onOriginChange("origin"); };
      return;
    }
    if (SV.computing && p && p.wait) {
      status.innerHTML = `Routeserver even druk: ${p.wait} ${p.wait === 1 ? "route wordt" : "routes worden"} zo meteen opnieuw geprobeerd… · afstanden met ≈ zijn nog een schatting`;
      return;
    }
    if (SV.computing && p) {
      status.innerHTML = `${SV.isBao ? "Routes" : "Fietsroutes"} berekenen vanaf <b>${SV.esc(o.label)}</b>… ${p.done}/${p.n} · afstanden met ≈ zijn nog een schatting`;
      return;
    }
    const missing = SV.hasServer ? SV.missingRoutes(SV.L.scholen).length : 0;
    status.innerHTML = `<span class="pin-ico" aria-hidden="true">📍</span>Routes vanaf <b>${SV.esc(o.label)}</b>`
      + (missing ? ` · ${missing} ${missing === 1 ? "route" : "routes"} niet berekend (≈ = schatting) · <a href="#" id="addrRetry">opnieuw proberen</a>` : "")
      + `<span class="addr-edit-w"> · <a href="#" class="addr-edit">wijzig</a></span> · <a href="#" id="addrReset">adres wissen</a>`;
    const rs = document.getElementById("addrReset");
    if (rs) rs.onclick = (e) => { e.preventDefault(); SV.setOrigin(null); SV._onOriginChange && SV._onOriginChange("origin"); };
    const rt = document.getElementById("addrRetry");
    if (rt) rt.onclick = (e) => { e.preventDefault(); SV.ensureRoutes(); };
    // gsm: het adresvak is ingeklapt tot deze statusregel; "wijzig" klapt het open
    const ed = status.querySelector(".addr-edit");
    if (ed) ed.onclick = (e) => {
      e.preventDefault();
      const box = status.closest(".addr");
      box.classList.toggle("open");
      if (box.classList.contains("open")) document.getElementById("addrIn").focus();
    };
  };
  /** Berekent ontbrekende routes voor de huidige lijst op de achtergrond. Na elke route wordt SV.onRoute(s)
   *  aangeroepen (als de pagina die zet), op het einde onDone("routes"). Loopt er al een berekening, dan
   *  wordt enkel de callback vervangen; na afloop wordt opnieuw gecontroleerd (bv. als het adres wijzigde). */
  SV.ensureRoutes = async (onDone) => {
    if (onDone) SV._onDone = onDone;
    if (SV.needChoice) return; // nog geen lijst gekozen
    if (SV.computing) { SV.renderStatus(); return; }
    let ran = false, errors = 0;
    // Een mislukte route is bijna altijd een drukke routeserver: niet meteen opnieuw proberen, maar even wachten.
    const PAUSE = [0, 6000, 20000, 45000];
    for (let pass = 0; pass < PAUSE.length; pass++) {
      let missing = SV.missingRoutes(SV.L.scholen);
      if (!SV.origin() || !missing.length || !SV.hasServer) break;
      if (errors && PAUSE[pass]) {
        SV.computing = true;
        SV.progress = { done: 0, n: missing.length, wait: missing.length };
        SV.renderStatus();
        await new Promise((r) => setTimeout(r, PAUSE[pass]));
        missing = SV.missingRoutes(SV.L.scholen);   // het adres kan intussen veranderd zijn
        if (!SV.origin() || !missing.length) { SV.computing = false; break; }
      }
      ran = true;
      SV.computing = true;
      SV.progress = { done: 0, n: missing.length };
      SV.renderStatus();
      errors = await SV.computeAll(SV.L.scholen, (d, n, s) => {
        SV.progress = { done: d, n };
        SV.renderStatus();
        if (s && SV.onRoute) SV.onRoute(s);
      });
      SV.computing = false;
    }
    SV.renderStatus();
    if (ran && SV._onDone) SV._onDone("routes");
  };
})();
