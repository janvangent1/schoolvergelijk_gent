/* Gedeelde logica: data, gekozen adres, routes, scores, hulpfuncties, header. */
(function () {
  "use strict";
  const D = window.SCHOOL_DATA;
  const SV = (window.SV = { D });
  if (!D) return;

  // ---------- thema
  const root = document.documentElement;
  root.dataset.theme = localStorage.getItem("theme") || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  SV.toggleTheme = () => {
    root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
    localStorage.setItem("theme", root.dataset.theme);
  };
  SV.css = (v) => getComputedStyle(document.querySelector(".viz-root")).getPropertyValue(v).trim();

  // ---------- lijst
  const params = new URLSearchParams(location.search);
  SV.params = params;
  SV.lijstKey = D.lijsten[params.get("lijst")] ? params.get("lijst") : "stem";
  SV.L = D.lijsten[SV.lijstKey];

  // ---------- constanten
  SV.COMP = [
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
  SV.NON_OLP = /^(Kwaliteitsontwikkeling|Begeleidingsprincipes|Het personeelsbeleid|De rapportering|Personeelsbeleid)/i;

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
  SV.advBadge = (a) => (a ? `<span class="badge ${a}"><span class="dot"></span>${SV.ADV_ICON[a]} ${SV.ADV[a]}</span>` : "");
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
  SV.graadLabel = (s) => (s.eerste_graad === "geen" ? "geen eigen 1ste graad (vaak een aparte middenschool)" : `1ste graad: ${s.eerste_graad}`);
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
  SV.missingRoutes = (scholen) => scholen.filter((s) => !SV.route(s, 0));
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
  SV.kmLabel = (s) => (s.km == null ? "–" : `${s.est ? "≈ " : ""}${SV.fmt(s.km, 1)} km · ${s.minuten}′`);
  SV.updateGate = () => {
    const ok = SV.ready();
    document.body.classList.toggle("no-origin", !ok);
    if (!ok) SV.renderWelcome();
    return ok;
  };
  SV.computing = false;
  SV.renderWelcome = () => {
    const el = document.getElementById("welcome");
    if (!el) return;
    const o = SV.origin();
    const privacy = `<p class="muted small">Je adres wordt alleen in deze browser bewaard. Om het te vinden en de fietsroutes te berekenen, wordt het naar geo.api.vlaanderen.be (adressen), brouter.de (routes) en een OpenStreetMap-dienst (straatnamen) gestuurd.</p>`;
    if (!SV.hasServer) {
      el.innerHTML = `<h2>Start de site via de launcher</h2><p>Open een terminal in de projectmap en voer <code>python launcher.py</code> uit. Zonder de lokale server kunnen de fietsroutes niet berekend worden.</p>`;
    } else if (!o) {
      el.innerHTML = `<h2>Geef eerst je adres in</h2>
        <p>De ranking houdt rekening met de fietsroute van bij jou thuis naar elke school: de afstand, de reistijd en hoe veilig de route is.
        Vul daarom eerst rechtsboven je adres in (straat, huisnummer, gemeente) en klik op <b>Bereken</b>.
        De ranking verschijnt meteen, met een geschatte afstand; de echte fietsroutes komen er de eerste keer in 1 à 3 minuten bij.</p>${privacy}`;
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
  const W_KEY = "sv_weights";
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
    if (ids.length >= SV.SHORTLIST_MAX) return { ok: false, ids, fout: `Je kan hoogstens ${SV.SHORTLIST_MAX} scholen vergelijken.` };
    ids.push(id); SV.saveShortlist(ids); return { ok: true, ids };
  };

  // ---------- scores
  SV.gevoelKm = (r, q) => {
    if (!r) return null;
    let m = 0;
    for (const c of Object.keys(D.penalty)) m += (r.meter[c] || 0) * (1 + q * D.penalty[c]);
    m += (r.kasseien_m || 0) * D.kas_penalty * q;
    return m / 1000;
  };
  /** Fietsscore uit een gevoelsafstand in km: ≤ 2,5 km = 100, fiets_max_km of meer = 0. */
  SV.fietsScore = (g) => (g == null ? null : SV.clamp(((SV.L.fiets_max_km - g) / (SV.L.fiets_max_km - 2.5)) * 100));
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
    // oude verslagen (zonder schaal) krijgen hieronder de neutrale waarde van de lijst
    s.sInsp = s.hasRatings ? SV.clamp(((s.inspMean - 1) / 3) * 100 + (adv === "gunstig" ? 8 : adv === "ongunstig" ? -20 : 0)) : null;
    s.sAanbod = s.aanbod_score;
    s.tech = /technisch/i.test(s.naam) && SV.lijstKey === "stem";
    s.old = !s.hasRatings;
    s.jaar = (s.verslag.datum || "").slice(-4);
  };
  SV.L.scholen.forEach(SV.derive);
  // Neutraal = de mediaan van de scholen mét een nieuw verslag in deze lijst: een school die lang niet
  // doorgelicht is, scoort dan als een doorsnee school, niet lager. −20 bij een ongunstig advies.
  SV.neutralInsp = SV.median(SV.L.scholen.filter((s) => s.hasRatings).map((s) => s.sInsp)) ?? 45;
  SV.L.scholen.forEach((s) => {
    if (!s.hasRatings) s.sInsp = SV.clamp(SV.neutralInsp + (s.verslag.advies === "ongunstig" ? -20 : 0));
  });

  /** Scoort de scholen met de huidige gewichten en het gekozen adres. Zonder berekende route wordt de
   *  afstand geschat uit de vogelvlucht (s.est = true). */
  SV.score = (scholen, w) => {
    const tot = SV.COMP.reduce((a, c) => a + w[c.key], 0) || 1;
    const o = SV.origin();
    const f = o ? estFactors(o) : null;
    const list = scholen.map((s) => {
      const r = SV.route(s, 0);
      s.r = r;
      s.est = !r && !!f;
      if (r) {
        s.km = r.km; s.minuten = r.minuten; s.gevoel = SV.gevoelKm(r, w.q);
      } else if (f) {
        s.km = (SV.hav(o.lat, o.lon, s.lat, s.lon) * f.omweg) / 1000;
        s.minuten = Math.round((s.km / D.fiets_kmu) * 60);
        s.gevoel = s.km * (1 + w.q * f.P);
      } else {
        s.km = s.minuten = s.gevoel = null;
      }
      s.sFiets = SV.fietsScore(s.gevoel);
      const sf = s.sFiets ?? 0;
      const parts = { insp: (s.sInsp * w.insp) / tot, aanbod: (s.sAanbod * w.aanbod) / tot, fiets: (sf * w.fiets) / tot };
      return { s, parts, total: parts.insp + parts.aanbod + parts.fiets };
    }).sort((a, b) => b.total - a.total);
    list.forEach((x, i) => { x.s.rank = i + 1; x.s.total = x.total; x.s.parts = x.parts; });
    return list;
  };

  // ---------- header met tabs + adresvak
  SV.renderHeader = (active, onOriginChange) => {
    const el = document.getElementById("hdr");
    const o = SV.origin();
    const tab = new URLSearchParams(location.search).get("tab");
    const tabQ = tab ? `&tab=${encodeURIComponent(tab)}` : "";
    const tabs = Object.entries(D.lijsten).map(([k, L]) =>
      `<a class="tab${active === k ? " on" : ""}" href="index.html?lijst=${k}${tabQ}">${SV.esc(L.titel)}</a>`).join("");
    el.innerHTML = `
      <div class="top">
        <div>
          <h1 class="sitename">Woar stéék ek mijne klêne op schol</h1>
          <div class="tagline muted small">Gents voor: waar doe ik mijn kind op school? · middelbare scholen in Gent en omgeving vergelijken</div>
          <nav class="tabs">${tabs}</nav>
        </div>
        <div class="addr">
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
        // meteen tonen (met geschatte afstanden); de routes komen er op de achtergrond bij
        onOriginChange && onOriginChange("origin");
        SV.ensureRoutes(onOriginChange);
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
    if (SV.computing && p) {
      status.innerHTML = `Fietsroutes berekenen vanaf <b>${SV.esc(o.label)}</b>… ${p.done}/${p.n} · afstanden met ≈ zijn nog een schatting`;
      return;
    }
    const missing = SV.hasServer ? SV.missingRoutes(SV.L.scholen).length : 0;
    status.innerHTML = `Routes vanaf <b>${SV.esc(o.label)}</b>`
      + (missing ? ` · ${missing} ${missing === 1 ? "route" : "routes"} niet berekend (≈ = schatting) · <a href="#" id="addrRetry">opnieuw proberen</a>` : "")
      + ` · <a href="#" id="addrReset">adres wissen</a>`;
    const rs = document.getElementById("addrReset");
    if (rs) rs.onclick = (e) => { e.preventDefault(); SV.setOrigin(null); SV._onOriginChange && SV._onOriginChange("origin"); };
    const rt = document.getElementById("addrRetry");
    if (rt) rt.onclick = (e) => { e.preventDefault(); SV.ensureRoutes(); };
  };
  /** Berekent ontbrekende routes voor de huidige lijst op de achtergrond. Na elke route wordt SV.onRoute(s)
   *  aangeroepen (als de pagina die zet), op het einde onDone("routes"). Loopt er al een berekening, dan
   *  wordt enkel de callback vervangen; na afloop wordt opnieuw gecontroleerd (bv. als het adres wijzigde). */
  SV.ensureRoutes = async (onDone) => {
    if (onDone) SV._onDone = onDone;
    if (SV.computing) { SV.renderStatus(); return; }
    let ran = false;
    for (let pass = 0; pass < 3; pass++) {
      const missing = SV.missingRoutes(SV.L.scholen);
      if (!SV.origin() || !missing.length || !SV.hasServer) break;
      ran = true;
      SV.computing = true;
      SV.progress = { done: 0, n: missing.length };
      SV.renderStatus();
      await SV.computeAll(SV.L.scholen, (d, n, s) => {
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
