/* Overzichtspagina: ranking, kaart, routevergelijking, matrix en scatter. */
(function () {
  "use strict";
  const SV = window.SV;
  if (!SV || !SV.D) { document.body.innerHTML = "<p style='padding:2em'>data.js ontbreekt – draai eerst <code>python build_data.py</code>.</p>"; return; }
  // eerst de scholen rond het adres laden (web/regio/), dan de pagina opbouwen
  SV.start(main);
  function main() {
  const { D, COMP, RCATS, LV, ADV, esc, fmt, mean, bindTip, advBadge } = SV;
  const LJ = SV.L;
  const BAO = SV.isBao;
  document.title = SV.needChoice ? "Waar doe ik mijn kind op school?" : `${LJ.titel} – Waar doe ik mijn kind op school?`;

  // ---------- controls opbouwen
  document.getElementById("lijstUitleg").textContent = SV.needChoice ? "" : LJ.uitleg;
  // gsm: de uitleg staat ingekort op twee regels; tikken toont alles
  document.getElementById("lijstUitleg").onclick = (e) => e.currentTarget.classList.toggle("open");
  // afstandsfilter per lijst (lagere school: wandelafstanden)
  const kmSel = document.getElementById("f_km");
  // "nN" = de N dichtstbijzijnde scholen (na de andere filters), een getal = maximale afstand in km
  kmSel.innerHTML = `<option value="99">alle</option>`
    + (LJ.dichtst_opties || []).map((n) => `<option value="n${n}">${n} dichtstbij</option>`).join("")
    + (LJ.km_opties || [5, 6, 8, 12, 16, 20]).map((k) => `<option value="${k}">≤ ${k} km</option>`).join("");
  kmSel.value = SV.afstandKeuze();
  if (!kmSel.value) kmSel.value = String(LJ.km_standaard ?? 99);
  if (!kmSel.value) kmSel.value = "99";
  document.getElementById("f_km_lbl").firstChild.textContent = "Afstand ";
  if (BAO) document.getElementById("qLbl").textContent = "Kwaliteit van de route telt";
  // filters voor de lagere school: net, onderwijsmethode, kleuterschool
  const opts = (vals) => [...new Set(vals.filter(Boolean))].sort((a, b) => a.localeCompare(b, "nl"));
  document.querySelectorAll(".f-bao").forEach((el) => { el.hidden = !BAO; });
  if (BAO) {
    document.getElementById("f_net").innerHTML = `<option value="">alle netten</option>` + opts(LJ.scholen.map((s) => s.net)).map((n) => `<option>${esc(n)}</option>`).join("");
    document.getElementById("f_meth").innerHTML = `<option value="">alle scholen</option><option value="*">enkel methodescholen</option><option value="-">geen specifieke methode</option>`
      + opts(LJ.scholen.map((s) => s.methode)).map((m) => `<option value="${esc(m)}">${esc(m)}</option>`).join("");
  }
  const W = SV.weights();
  document.getElementById("sliders").innerHTML = COMP.map((c) => `
    <label class="sl"><span><i class="sw" style="background:var(${c.color})"></i>${esc(c.label)}</span>
    <input type="range" id="w_${c.key}" min="0" max="100" value="${W[c.key]}"><output></output></label>`).join("");
  document.getElementById("w_q").value = W.q;
  // filters alleen tonen als ze in deze lijst iets doen; met de muis erover zie je welke scholen het zijn
  const filterLabel = (id, scholen, uitleg) => {
    const el = document.getElementById(id);
    el.hidden = !scholen.length;
    el.title = scholen.length ? `${uitleg}: ${scholen.map((s) => s.naam).join(", ")}` : "";
  };
  filterLabel("f_tech_l", LJ.scholen.filter((s) => s.tech), "Technische scholen in deze lijst");
  filterLabel("f_a_l", LJ.scholen.filter((s) => s.eerste_graad === "A+B"), "Scholen met ook een B-stroom");
  filterLabel("f_g1_l", LJ.scholen.filter((s) => s.eerste_graad === "geen"), "Zonder eigen 1ste graad");
  document.getElementById("noteMin").textContent = fmt(LJ.fiets_max_km);
  document.getElementById("noteOk").textContent = fmt(SV.okKm, 1);
  document.getElementById("noteNeutral").textContent = fmt(SV.neutralInsp);
  document.getElementById("noteNeutralNeg").textContent = fmt(SV.clamp(SV.neutralInsp - 20));
  const noteA = document.getElementById("noteAanbod");
  noteA.hidden = !SV.heeftAanbod;
  noteA.innerHTML = SV.heeftAanbod ? LJ.aanbod_uitleg || "" : "";
  document.getElementById("noteBao").hidden = !BAO;
  document.getElementById("noteStem").hidden = !SV.stemLike;

  const state = { sel: SV.params.get("sel"), mapMode: "route" };
  const NARROW = matchMedia("(max-width: 760px)");   // gsm: inklapbare rijen, ingeklapte gewichten
  const WIDE = matchMedia("(min-width: 1180px)");    // kaart en detail naast de ranking
  const openRows = new Set();
  // het paneel met gewichten en filters staat op een gsm standaard dicht
  document.getElementById("ctlDet").open = !NARROW.matches;
  function readWeights() {
    const w = {};
    COMP.forEach((c) => { w[c.key] = +document.getElementById("w_" + c.key).value; });
    w.q = +document.getElementById("w_q").value;
    const tot = COMP.reduce((a, c) => a + w[c.key], 0) || 1;
    COMP.forEach((c) => { document.getElementById("w_" + c.key).nextElementSibling.textContent = Math.round((w[c.key] / tot) * 100) + " %"; });
    document.getElementById("w_q_out").textContent = w.q === 0 ? "uit" : "×" + fmt(w.q, 2);
    SV.saveWeights(w);
    return w;
  }
  function scored() {
    const w = readWeights();
    const kmVal = document.getElementById("f_km").value;
    SV.bewaarAfstand(kmVal);
    const showTech = document.getElementById("f_tech").checked;
    const onlyA = document.getElementById("f_a").checked;
    const showOld = document.getElementById("f_old").checked;
    const onlyG1 = document.getElementById("f_g1").checked;
    const net = BAO ? document.getElementById("f_net").value : "";
    const meth = BAO ? document.getElementById("f_meth").value : "";
    const kleuter = BAO && document.getElementById("f_kl").checked;
    // je lijst: eerst de andere filters, dan de afstandsfilter (de N dichtstbij tellen na de andere filters);
    // de verste school van die lijst bepaalt waar de routescore 0 wordt
    const kies = (scholen) => SV.binnenAfstand(scholen.filter((s) => (showTech || !s.tech) && (showOld || !s.old)
      && (!onlyA || s.eerste_graad !== "A+B") && (!onlyG1 || s.eerste_graad !== "geen")
      && (!net || s.net === net) && (!kleuter || s.kleuter === "ja")
      && (!meth || (meth === "*" ? !!s.methode : meth === "-" ? !s.methode : s.methode === meth))), kmVal);
    const all = SV.score(LJ.scholen, w, kies);
    const list = all.filter(({ s }) => all.gekozen.has(s));
    list.forEach((x, i) => { x.s.rank = i + 1; });
    LJ.scholen.forEach((s) => { if (!list.find((x) => x.s === s)) s.rank = null; });
    return list;
  }

  // ---------- legends
  document.getElementById("rankLegend").innerHTML = COMP.map((c) => `<span><i style="background:var(${c.color})"></i>${esc(c.label)}</span>`).join("")
    + `<span class="adv-lg" title="Advies van de laatste doorlichting">✓ gunstig · ! met tekorten · ✕ ongunstig</span>`;
  const rl = RCATS.map((c) => `<span><i style="background:var(--r-${c.key})"></i>${c.label}</span>`).join("");
  document.getElementById("routeLegend2").innerHTML = rl;
  document.getElementById("levelLegend").innerHTML = [1, 2, 3, 4].map((l) => `<span><i class="lv${l}" style="width:12px;height:12px"></i>${LV[l]}</span>`).join("");

  // ---------- ranking
  function renderRanking(list) {
    const el = document.getElementById("ranking");
    el.innerHTML = "";
    list.forEach((x) => {
      const s = x.s;
      const row = document.createElement("div");
      // est = fietsroute nog niet berekend (afstand en score zijn een schatting): grijs tonen;
      // arrived = de route is net binnengekomen: kort laten oplichten naar de normale kleuren
      row.className = "rrow" + (state.sel === s.id ? " sel" : "") + (s.est ? " est" : "") + (arrived.has(s.id) ? " arrived" : "");
      if (s.est) row.title = s.geenRoute ? `Afstand geschat uit de vogelvlucht: enkel voor de ${LJ.route_max} dichtstbijzijnde scholen wordt de echte route berekend`
        : SV.computing ? "Route wordt nog berekend: afstand en score zijn een schatting" : "Route kon niet berekend worden: afstand en score zijn een schatting";
      row.setAttribute("role", "row");
      const segs = COMP.map((c) => `<div class="seg" style="width:${x.parts[c.key]}%;background:var(${c.color})"></div>`).join("");
      const picked = SV.inShortlist(s.id);
      const nxt = SV.volgend(s);
      row.innerHTML = `
        <label class="pick" title="Zet op de shortlist"><input type="checkbox" data-short="${esc(s.id)}"${picked ? " checked" : ""} aria-label="Vergelijk ${esc(s.naam)}"></label>
        <div class="rk">${s.rank}</div>
        <div class="nm" title="${esc(s.naam)}">${esc(s.naam)}<small>${esc(s.adres)} · ${esc(s.net)} · ${esc(SV.extraLabel(s))}</small>${BAO ? "" : nxt ? `<small class="wanneer">volgende: ${esc(SV.momentKort(nxt))} · ${esc(SV.INFO_SOORT[nxt.soort] || nxt.soort)}</small>` : `<small>geen komend bezoekmoment bekend</small>`}</div>
        <div class="bar"><div class="track"></div>${segs}</div>
        <div class="tot">${fmt(x.total)}</div>
        <div class="adv">${advBadge(s.verslag.advies)}</div>
        <div class="km"${s.est ? ' title="Schatting: de fietsroute is nog niet berekend"' : ""}>${SV.kmLabel(s)}</div>
        <a class="more" href="${SV.schoolUrl(s.id)}">Fiche →</a>
        <div class="acts"><button type="button" class="ghost" data-act="kaart">Toon op de kaart</button><a class="primary btnlink" href="${SV.schoolUrl(s.id)}">Fiche →</a></div>`;
      if (openRows.has(s.id)) row.classList.add("open");
      row.setAttribute("aria-expanded", openRows.has(s.id) ? "true" : "false");
      row.onclick = (e) => {
        if (e.target.closest("a, label.pick, input")) return;
        if (e.target.closest("[data-act=kaart]")) { select(s.id, true); return; }
        // gsm: tikken klapt de rij open (adres, bezoekmoment, knoppen); breder scherm: meteen selecteren
        if (NARROW.matches) {
          const open = row.classList.toggle("open");
          row.setAttribute("aria-expanded", String(open));
          if (open) openRows.add(s.id); else openRows.delete(s.id);
          return;
        }
        select(s.id, true);
      };
      row.querySelector("input[data-short]").onchange = (e) => {
        const res = SV.toggleShortlist(s.id);
        if (!res.ok) { e.target.checked = false; SV.toast(res.fout); return; }
        renderShortlist();
      };
      bindTip(row.querySelector(".bar"), () => `<b>${esc(s.naam)}</b> – totaal ${fmt(x.total)}
        ${COMP.map((c) => `<div class="row"><span><i style="background:var(${c.color})"></i>${esc(c.label)}</span><span>${fmt(x.parts[c.key], 1)} <span class="muted">(score ${fmt(comp(s, c.key))}${c.key === "fiets" && s.est ? ", geschat" : ""})</span></span></div>`).join("")}`);
      el.appendChild(row);
    });
    if (!list.length) el.innerHTML = `<p class="muted">Geen scholen binnen deze filter.</p>`;
    const n = LJ.scholen.length;
    document.getElementById("rankCount").textContent = list.length === n ? `${n} scholen` : `${list.length} van ${n} scholen`;
    renderCtlSum();
  }
  /** De samenvatting naast "Wat vind je belangrijk?": zichtbaar als het paneel ingeklapt is (gsm). */
  function renderCtlSum() {
    const w = SV.weights();
    const tot = COMP.reduce((a, c) => a + w[c.key], 0) || 1;
    const parts = COMP.map((c) => `${c.label.replace(/ \(.*\)/, "").replace("\u00ad", "")} ${Math.round((w[c.key] / tot) * 100)} %`);
    const km = document.getElementById("f_km");
    if (km.value !== "99") parts.push(km.selectedOptions[0].textContent);
    const extra = ["f_a", "f_g1", "f_kl"].filter((id) => document.getElementById(id).checked).length
      + ["f_tech", "f_old"].filter((id) => !document.getElementById(id).checked && !document.getElementById(id).closest("label").hidden).length
      + (BAO ? ["f_net", "f_meth"].filter((id) => document.getElementById(id).value).length : 0);
    if (extra) parts.push(`${extra} ${extra === 1 ? "filter" : "filters"}`);
    document.getElementById("ctlSum").textContent = parts.join(" · ");
  }
  const comp = (s, k) => ({ insp: s.sInsp, aanbod: s.sAanbod, fiets: s.sFiets }[k]);

  function shortSchools() {
    return SV.shortlist().map((id) => LJ.scholen.find((s) => s.id === id)).filter(Boolean);
  }
  const dlg = document.getElementById("shortDlg");
  function openCompare() {
    renderShortlist();
    if (shortSchools().length < 2) return;
    if (dlg.showModal) dlg.showModal(); else dlg.setAttribute("open", "");
  }
  function renderShortlist() {
    SV.renderShortBar(openCompare, () => { renderRanking(current); renderShortlist(); renderKalender(); });
    const el = document.getElementById("shortlist");
    const schools = shortSchools();
    if (schools.length < 2) { el.innerHTML = ""; if (dlg.open) dlg.close(); return; }
    const cell = (label, vals) => `<tr><th>${label}</th>${vals.map((v) => `<td>${v}</td>`).join("")}</tr>`;
    el.innerHTML = `<table class="short">
      <thead><tr><th></th>${schools.map((s) => `<th><a href="${SV.schoolUrl(s.id)}">${esc(s.naam)}</a></th>`).join("")}</tr></thead>
      <tbody>
        ${cell("Rang", schools.map((s) => s.rank != null ? "#" + s.rank : "buiten filter"))}
        ${cell("Totaalscore", schools.map((s) => fmt(s.total)))}
        ${cell("Inspectie", schools.map((s) => fmt(s.sInsp)))}
        ${SV.heeftAanbod ? cell(esc(LJ.aanbod_label), schools.map((s) => fmt(s.sAanbod))) : ""}
        ${cell(BAO ? "Afstand" : "Fietsroute", schools.map((s) => SV.kmLabel(s)))}
        ${cell("Gevoelsafstand", schools.map((s) => s.gevoel != null ? (s.est ? "≈ " : "") + fmt(s.gevoel, 1) + " km" : "–"))}
        ${cell("Afgescheiden fietspad", schools.map((s) => s.r ? fmt(s.r.aandeel.afgescheiden) + " %" : "–"))}
        ${cell("Advies", schools.map((s) => advBadge(s.verslag.advies) || "–"))}
        ${BAO ? cell("Net", schools.map((s) => esc(s.net))) + cell("Methode", schools.map((s) => esc(s.methode || "–"))) + cell("Kleuterschool", schools.map((s) => esc(SV.KLEUTER[s.kleuter] || "–")))
          : cell("Richtingen", schools.map((s) => `<div class="chips">${(s.aanbod_richtingen || []).map((t) => `<span class="chip stem">${esc(t)}</span>`).join("") || "–"}</div>`))
          + cell("Volgend bezoek", schools.map((s) => { const m = SV.volgend(s); return m ? `${esc(SV.momentKort(m))}<br><span class="muted">${esc(SV.INFO_SOORT[m.soort] || m.soort)}</span>` : "–"; }))}
        ${cell("", schools.map((s) => `<a href="${SV.schoolUrl(s.id)}">Fiche →</a>`))}
      </tbody>
    </table>`;
  }

  // ---------- kaart
  let map, layers = {}, homeMarker;
  function initMap() {
    const o = SV.origin();
    map = L.map("map", { scrollWheelZoom: false }).setView([o.lat, o.lon], 12);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19, attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> · routes: BRouter',
    }).addTo(map);
    ["routes", "kas", "sel", "pins"].forEach((k) => { layers[k] = L.layerGroup().addTo(map); });
    document.getElementById("t_all").onchange = drawMap;
    document.getElementById("t_kas").onchange = drawMap;
  }
  function routeLines(s, r, opts) {
    const out = [];
    r.lijnen.forEach((l) => {
      const cat = RCATS.find((c) => c.key === l.cat);
      out.push(L.polyline(l.pts, { color: "#ffffff", weight: opts.weight + 3, opacity: opts.opacity, interactive: false }));
      const line = L.polyline(l.pts, { color: SV.css("--r-" + l.cat), weight: opts.weight, opacity: opts.opacity });
      line.bindTooltip(`<b>${esc(cat.label)}</b><br>${fmt(l.m)} m · ${esc(s.naam)}`, { sticky: true });
      line.on("click", () => select(s.id, false));
      out.push(line);
    });
    return out;
  }
  const ROUTE_LEGEND = RCATS.map((c) => `<span><i class="ln" style="background:var(--r-${c.key})"></i>${c.label}</span>`).join("") + `<span><i class="ln dashed"></i>Kasseien / onverhard</span>`;
  const SCORE_LEGEND = `<span class="muted">Totaalscore:</span>` + SV.SCORE_STAPPEN.map((x) => `<span><i class="dotlg" style="background:${x.bg}"></i>${x.label}</span>`).join("")
    + `<span class="muted">· het cijfer is de rang</span>`;
  function pinHtml(s, big) {
    const st = SV.scoreStap(s.total);
    const sel = s.id === state.sel;
    return `<div class="school-pin${sel ? " sel" : ""}${big ? " big" : ""}" style="background:${st.bg};color:${st.ink}">${s.rank}</div>`;
  }
  function pinTip(s) {
    const nxt = BAO ? null : SV.volgend(s);
    return `<b>#${s.rank} ${esc(s.naam)}</b><br>totaalscore <b>${fmt(s.total)}</b>${s.km != null ? ` · ${SV.kmLabel(s)}` : ""}`
      + `${s.verslag.advies ? `<br>${SV.ADV_ICON[s.verslag.advies]} ${ADV[s.verslag.advies]}` : ""}`
      + `${BAO ? (SV.extraLabel(s) ? `<br>${esc(SV.extraLabel(s))}` : "") : nxt ? `<br>volgende: ${esc(SV.momentKort(nxt))}` : ""}`;
  }
  function drawMap() {
    if (!map) return;
    Object.values(layers).forEach((l) => l.clearLayers());
    const o = SV.origin();
    if (homeMarker) homeMarker.remove();
    homeMarker = L.marker([o.lat, o.lon], {
      icon: L.divIcon({ className: "", html: `<div class="home-pin">⌂ Vertrek</div>`, iconSize: [70, 20], iconAnchor: [35, 10] }), zIndexOffset: 1000,
    }).addTo(map).bindTooltip(esc(o.label));
    const alle = state.mapMode === "alle";
    const all = document.getElementById("t_all").checked;
    const visible = LJ.scholen.filter((s) => s.rank != null);
    if (!alle) visible.forEach((s) => {
      if (s.id === state.sel || !s.r) return;
      if (all) routeLines(s, s.r, { weight: 3, opacity: 0.55 }).forEach((l) => layers.routes.addLayer(l));
      else {
        const pl = L.polyline(s.r.lijnen.flatMap((l) => l.pts), { color: SV.css("--text-secondary"), weight: 2, opacity: 0.35 });
        pl.on("click", () => select(s.id, false));
        layers.routes.addLayer(pl);
      }
    });
    const sel = LJ.scholen.find((s) => s.id === state.sel);
    if (sel && sel.r && !alle) {
      routeLines(sel, sel.r, { weight: 6, opacity: 0.95 }).forEach((l) => layers.sel.addLayer(l));
      if (document.getElementById("t_kas").checked)
        sel.r.kasseien_lijnen.forEach((pts) => layers.kas.addLayer(L.polyline(pts, { color: "#191919", weight: 2, dashArray: "4 4", opacity: 0.9, interactive: false })));
    }
    document.getElementById("mapTitle").innerHTML = alle
      ? `${visible.length} scholen · de kleur toont de totaalscore met je huidige gewichten`
      : sel ? `${BAO ? "Route" : "Fietsroute"} naar <b>${esc(sel.naam)}</b>` : "";
    document.getElementById("mapLegend").innerHTML = alle ? SCORE_LEGEND : ROUTE_LEGEND;
    document.getElementById("routeToggles").hidden = alle;
    // beste scholen bovenaan tekenen
    visible.slice().sort((x, y) => y.rank - x.rank).forEach((s) => {
      const big = alle;
      const sz = big ? 28 : 24;
      const m = L.marker([s.lat, s.lon], {
        icon: L.divIcon({ className: "", html: pinHtml(s, big), iconSize: [sz, sz], iconAnchor: [sz / 2, sz / 2] }),
        zIndexOffset: s.id === state.sel ? 900 : 0, riseOnHover: true,
      });
      m.bindTooltip(pinTip(s), { direction: "top", offset: [0, -sz / 2] });
      m.on("click", () => select(s.id, false));
      layers.pins.addLayer(m);
    });
  }
  /** Kaart passend zetten: de route van de geselecteerde school, of alle getoonde scholen plus het vertrekpunt. */
  function fitMap() {
    if (!map) return;
    if (state.mapMode !== "alle") { fitSelected(); return; }
    const o = SV.origin();
    const pts = LJ.scholen.filter((s) => s.rank != null).map((s) => [s.lat, s.lon]).concat(o ? [[o.lat, o.lon]] : []);
    if (pts.length) map.fitBounds(L.latLngBounds(pts).pad(0.08));
  }
  function setMapMode(mode) {
    state.mapMode = mode;
    document.querySelectorAll("[data-mapmode]").forEach((b) => {
      b.classList.toggle("on", b.dataset.mapmode === mode);
      b.setAttribute("aria-pressed", String(b.dataset.mapmode === mode));
    });
    drawMap(); fitMap();
  }
  document.querySelectorAll("[data-mapmode]").forEach((b) => { b.onclick = () => setMapMode(b.dataset.mapmode); });
  function fitSelected() {
    const sel = LJ.scholen.find((s) => s.id === state.sel);
    if (!sel || !sel.r || !map || state.mapMode === "alle") return;
    map.fitBounds(L.latLngBounds(sel.r.lijnen.flatMap((l) => l.pts)).pad(0.15));
  }

  // ---------- samenvatting rechts
  function renderDetail() {
    const el = document.getElementById("detail");
    const s = LJ.scholen.find((x) => x.id === state.sel);
    if (!s) { el.innerHTML = `<p class="muted">Klik een school in de ranking of op de kaart.</p>`; return; }
    const v = s.verslag, r = s.r;
    const bar = r ? RCATS.filter((c) => r.aandeel[c.key] > 0).map((c) => `<div style="width:${r.aandeel[c.key]}%;background:var(--r-${c.key})" title="${c.label}: ${fmt(r.aandeel[c.key], 0)} %"></div>`).join("") : "";
    const minis = (sect) => (v.ratings || []).filter((x) => x.sectie === sect).map((x) => `<span class="lv lv${x.score}" title="${esc(x.criterium)}: ${LV[x.score]}">${x.score}</span>`).join("");
    const sects = [...new Set((v.ratings || []).map((x) => x.sectie))];
    el.innerHTML = `
      <div class="card-head"><h2>${s.rank ? "#" + s.rank + " " : ""}${esc(s.naam)}</h2>${advBadge(v.advies)}</div>
      <div class="muted small">${esc(s.adres)} · ${esc(s.net)}${BAO && SV.extraLabel(s) ? " · " + esc(SV.extraLabel(s)) : ""} · ${v.id ? "doorlichting " + esc(v.datum || "?") : "geen doorlichtingsverslag gevonden"}${v.leerlingenbegeleiding ? " · leerlingenbegeleiding: <b>" + esc(v.leerlingenbegeleiding) + "</b>" : ""}</div>
      ${v.advies === "ongunstig" ? `<div class="warnbox"><b>Ongunstig advies</b>: de inspectie vond belangrijke tekorten; de school werkt eraan onder externe begeleiding.</div>` : ""}
      ${r ? `<div class="kv">
        <div><b>${fmt(r.km, 1)} km</b><span>${BAO ? `route (±${s.minuten} min te voet, ±${r.minuten} min fietsen)` : `fietsroute (±${r.minuten} min)`}</span></div>
        <div><b>${fmt(s.gevoel, 1)} km</b><span>gevoelsafstand</span></div>
        <div><b>${fmt(r.aandeel.afgescheiden)} %</b><span>afgescheiden fietspad</span></div>
        <div><b>${fmt(r.kasseien_m)} m</b><span>kasseien / onverhard</span></div>
      </div><div class="stackbar">${bar}</div>${r.via ? `<div class="muted small">↪ route loopt via de doorsteek ${esc(r.via)} (${fmt(r.direct_km, 1)} km zonder doorsteek)</div>` : ""}` : `<p class="muted">${s.geenRoute ? `De route wordt enkel berekend voor de ${LJ.route_max} dichtstbijzijnde scholen.` : SV.computing ? "De route wordt berekend…" : "De route kon niet berekend worden."} Voorlopig geschat op ≈ ${fmt(s.km, 1)} km (gevoelsafstand ≈ ${fmt(s.gevoel, 1)} km).</p>`}
      <div class="kv">
        <div><b>${fmt(s.sInsp)}</b><span>inspectiescore</span></div>
        <div><b>${s.koMean ? fmt(s.koMean, 1) : "–"}</b><span>kwaliteitsontw. (1–4)</span></div>
        <div><b>${s.olpMean ? fmt(s.olpMean, 1) : "–"}</b><span>onderwijspraktijk (1–4)</span></div>
        ${BAO ? `<div><b>${esc(s.methode || "geen")}</b><span>onderwijsmethode</span></div>` : SV.heeftAanbod ? `<div><b>${fmt(s.sAanbod)}</b><span>${esc(LJ.aanbod_label)}</span></div>` : ""}
      </div>
      ${sects.length ? `<h3>Beoordelingen</h3><div class="sectlist">${sects.map((x) => `<div><span class="t">${SV.STEM_SECT.test(x) ? "🔬 " : ""}${esc(x)}</span><span class="minis">${minis(x)}</span></div>`).join("")}</div>`
        : v.id ? `<div class="infobox">Verslag van ${esc(v.datum || "?")} in het oude formaat, zonder schaalscores.</div>`
        : `<div class="infobox">Geen doorlichtingsverslag gevonden; de school krijgt de neutrale score.</div>`}
      ${BAO ? `<h3>School</h3><div class="chips">${[s.net, SV.methodeLabel(s), SV.KLEUTER[s.kleuter]].filter(Boolean).map((t) => `<span class="chip">${esc(t)}</span>`).join("")}</div>
        <p class="muted small">${s.gent ? `Aanmelden voor een school in Gent gaat centraal via <a href="${esc(D.aanmelden_bao)}" target="_blank" rel="noopener">Kies een school regio Gent</a>.`
          : `Vraag de school of je je kind eerst moet aanmelden, en via welke website (<a href="${esc(D.aanmelden_info)}" target="_blank" rel="noopener">uitleg op vlaanderen.be</a>).`}</p>`
      : !SV.heeftAanbod ? renderBezoekDetail(s) : `<h3>Relevante richtingen</h3>
      <div class="chips">${(s.aanbod_richtingen || []).map((t) => `<span class="chip stem">${esc(t)}</span>`).join("") || '<span class="muted">geen</span>'}</div>
      ${renderBezoekDetail(s)}`}
      <a class="bigbtn" href="${SV.schoolUrl(s.id)}">Volledige fiche: doorlichting, ${BAO ? "route, vestigingen, inschrijven" : "routebeschrijving, campussen, aanbod"} →</a>`;
  }

  // ---------- routebalken
  function renderRouteBars(list) {
    const el = document.getElementById("routeBars");
    const rows = list.map((x) => x.s).filter((s) => s.r).sort((a, b) => b.sFiets - a.sFiets);
    el.innerHTML = "";
    rows.forEach((s) => {
      const r = s.r;
      const row = document.createElement("div");
      row.className = "rb" + (s.id === state.sel ? " sel" : "");
      // balklengte = werkelijke afstand (schaal = langste route), kleur = type
      const maxKm = Math.max(...rows.map((x) => x.r.km));
      const w = (r.km / maxKm) * 100;
      row.innerHTML = `<div class="nm">${esc(s.naam)}</div>
        <div class="rbtrack"><div class="stackbar" style="width:${w}%">${RCATS.filter((c) => r.aandeel[c.key] > 0).map((c) => `<div style="width:${r.aandeel[c.key]}%;background:var(--r-${c.key})"></div>`).join("")}</div></div>
        <div class="st">${fmt(r.km, 1)} km · ${s.minuten}′${BAO ? " te voet" : ""} · gevoel ${fmt(s.gevoel, 1)} km</div>
        <div class="sc"><b>${fmt(s.sFiets)}</b></div>`;
      row.onclick = () => select(s.id, true);
      bindTip(row.querySelector(".rbtrack"), () => `<b>${esc(s.naam)}</b>${r.via ? `<br><span class="muted">via ${esc(r.via)}</span>` : ""}
        ${RCATS.map((c) => `<div class="row"><span><i style="background:var(--r-${c.key})"></i>${c.label}</span><span>${fmt(r.meter[c.key])} m · ${fmt(r.aandeel[c.key], 0)} %</span></div>`).join("")}
        <div class="row"><span>Kasseien / onverhard</span><span>${fmt(r.kasseien_m)} m</span></div>
        <div class="row"><span>Verkeerslichten · oversteken</span><span>${r.verkeerslichten ?? "–"} · ${r.oversteken ?? "–"}</span></div>
        <div class="row"><span>Gevoelsafstand</span><span>${fmt(s.gevoel, 2)} km</span></div>
        <div class="row"><span>Routescore</span><span>${fmt(s.sFiets)} / 100</span></div>`);
      el.appendChild(row);
    });
    el.insertAdjacentHTML("afterbegin", `<div class="rb head"><div></div><div class="muted small">balklengte = afstand</div><div class="st muted small">afstand · tijd · gevoelsafstand</div><div class="sc muted small">score</div></div>`);
  }

  // ---------- matrix
  const STEMCOL = SV.stemLike;
  // waar de scores van een school vandaan komen: soort doorlichting, maand (link naar de PDF), en wat erbij komt
  const NU_JAAR = new Date().getFullYear();
  function bronCel(s) {
    const v = s.verslag;
    if (!v.id) return `<td class="vs"><span class="muted">geen verslag</span></td>`;
    const jaar = +(String(v.datum || "").slice(-4) || String(v.schooljaar || "").slice(0, 4));
    const oud = jaar && NU_JAAR - jaar >= 6;
    const extra = [];
    if (v.opvolging) extra.push(`opvolging ${esc(v.opvolging.schooljaar || "")}`);
    (v.extra || []).forEach((e) => extra.push(`+ <a href="${e.url}" target="_blank" rel="noopener">${esc(SV.verslagMaand(e))}</a>`));
    if (!s.hasRatings) extra.push(s.fromAanb ? "score uit de aanbevelingen" : "geen schaal: neutrale score");
    const tip = `${esc(v.type || "")}${v.datum ? ", bezoek " + esc(v.datum) : ""}${oud ? ` – ${NU_JAAR - jaar} jaar oud` : ""}`;
    return `<td class="vs${oud ? " oud" : ""}" title="${tip}"><a href="${v.url}" target="_blank" rel="noopener">${esc(SV.verslagMaand(v))}</a>`
      + ` <span class="muted">${esc(SV.verslagSoort(v.type))}</span>${extra.length ? `<br><span class="muted">${extra.join(" · ")}</span>` : ""}</td>`;
  }
  function renderMatrix(list) {
    const t = document.getElementById("matrix");
    let h = `<thead><tr><th></th><th class="vs-h"></th><th class="grp" colspan="6">Kwaliteitsontwikkeling</th><th class="gap"></th><th class="grp">Begel.</th><th class="gap"></th><th class="grp" colspan="5">Onderwijsleerpraktijk (gem.)</th>${STEMCOL ? `<th class="gap"></th><th class="grp">STEM</th>` : ""}</tr>
      <tr><th>School</th><th class="vs-h">Verslag</th>${SV.KO_SHORT.map((x) => `<th class="v">${x}</th>`).join("")}<th class="gap"></th><th class="v">Begeleidingsprincipes</th><th class="gap"></th>${SV.OLP_SHORT.map((x) => `<th class="v">${x}</th>`).join("")}${STEMCOL ? `<th class="gap"></th><th class="v">STEM/techniek</th>` : ""}</tr></thead><tbody>`;
    list.map((x) => x.s).forEach((s) => {
      const R = s.verslag.ratings || [];
      const cell = (vals, label) => {
        const m = mean(vals);
        if (m == null) return `<td class="na" data-tip="${esc(label)}: niet onderzocht">–</td>`;
        const l = Math.round(m);
        return `<td class="lv${l}" data-tip="${esc(label)}: ${fmt(m, 1)} – ${LV[l]}">${Number.isInteger(m) ? m : fmt(m, 1)}</td>`;
      };
      const ko = SV.KO.map((k, i) => cell(R.filter((x) => x.sectie === "Kwaliteitsontwikkeling" && x.criterium === k).map((x) => x.score), SV.KO_SHORT[i]));
      const beg = cell(R.filter((x) => x.sectie === "Begeleidingsprincipes").map((x) => x.score), "Begeleidingsprincipes");
      const olp = SV.OLP.map((k, i) => cell(R.filter((x) => !SV.NON_OLP.test(x.sectie) && x.criterium === k).map((x) => x.score), SV.OLP_SHORT[i]));
      const stem = cell(R.filter((x) => !SV.NON_OLP.test(x.sectie) && SV.STEM_SECT.test(x.sectie)).map((x) => x.score), "STEM/techniek (" + (s.stemSections.join("; ") || "geen onderzocht") + ")");
      h += `<tr class="${s.id === state.sel ? "sel" : ""}" data-id="${s.id}"><td class="nm">${s.rank}. <a href="${SV.schoolUrl(s.id)}">${esc(s.naam)}</a></td>${bronCel(s)}${ko.join("")}<td class="gap"></td>${beg}<td class="gap"></td>${olp.join("")}${STEMCOL ? `<td class="gap"></td>${stem}` : ""}</tr>`;
    });
    t.innerHTML = h + "</tbody>";
    t.querySelectorAll("td[data-tip]").forEach((td) => {
      const s = LJ.scholen.find((x) => x.id === td.parentElement.dataset.id);
      bindTip(td, () => `<b>${esc(s.naam)}</b><br>${td.dataset.tip}`);
    });
  }

  // ---------- scatter
  let scatterW = 0;
  if (window.ResizeObserver) {
    // opnieuw tekenen als de breedte merkbaar verandert (draaien van de gsm, of de tab Vergelijking wordt zichtbaar)
    new ResizeObserver(() => {
      const w = document.getElementById("scatter").clientWidth;
      if (w && Math.abs(w - scatterW) > 24 && current.length) renderScatter(current);
    }).observe(document.getElementById("scatter"));
  }
  function renderScatter(list) {
    const el = document.getElementById("scatter");
    // op de werkelijke breedte tekenen (niet verschalen), zodat de tekst ook op een gsm 11 px blijft
    const bw = el.clientWidth || 620;
    scatterW = bw;
    const Wd = Math.max(340, Math.min(960, bw)), H = Wd < 520 ? 340 : 380, m = { l: 44, r: 16, t: 14, b: 40 };
    const pts = list.map((x) => x.s).filter((s) => s.r);
    const xMax = Math.max(Math.ceil(SV.schaalKm), Math.ceil(Math.max(...pts.map((s) => s.gevoel), 1)));
    const x = (v) => m.l + (v / xMax) * (Wd - m.l - m.r);
    const y = (v) => H - m.b - (v / 100) * (H - m.t - m.b);
    let g = "";
    for (let v = 0; v <= 100; v += 25) g += `<line x1="${m.l}" x2="${Wd - m.r}" y1="${y(v)}" y2="${y(v)}" stroke="var(--grid)"/><text x="${m.l - 6}" y="${y(v) + 4}" text-anchor="end">${v}</text>`;
    const step = xMax <= 6 ? 1 : 2;
    for (let v = 0; v <= xMax; v += step) g += `<text x="${x(v)}" y="${H - m.b + 16}" text-anchor="middle">${v}</text>`;
    g += `<line x1="${m.l}" x2="${Wd - m.r}" y1="${y(0)}" y2="${y(0)}" stroke="var(--axis)"/>`;
    g += `<text x="${(m.l + Wd - m.r) / 2}" y="${H - 6}" text-anchor="middle">gevoelsafstand ${BAO ? "route" : "fietsroute"} (km)</text>`;
    g += `<text transform="translate(12 ${(m.t + H - m.b) / 2}) rotate(-90)" text-anchor="middle">inspectiescore</text>`;
    const col = { gunstig: "var(--good)", gunstig_met_tekorten: "var(--warning)", ongunstig: "var(--critical)" };
    const ink = { gunstig: "#fff", gunstig_met_tekorten: "#3a2a00", ongunstig: "#fff" };
    // elk punt draagt zijn rang (zoals op de kaart), zodat ook punten zonder naam herkenbaar zijn; de beste eerst
    // tekenen zou ze onder de rest leggen, dus de beste als laatste
    const R = (s) => (s.id === state.sel ? 11 : 9);
    [...pts].sort((a, b) => b.rank - a.rank).forEach((s) => {
      const cx = x(s.gevoel), cy = y(s.sInsp), adv = s.verslag.advies;
      const fill = s.scored ? col[adv] || "var(--text-secondary)" : "var(--page)";
      const stroke = s.id === state.sel ? "var(--text-primary)" : s.scored ? "var(--surface-1)" : col[adv] || "var(--text-secondary)";
      g += `<g class="pt" data-id="${s.id}"><circle cx="${cx}" cy="${cy}" r="${R(s)}" fill="${fill}" stroke="${stroke}" stroke-width="2"/>`
        + `<text class="rk" x="${cx}" y="${cy + 3.5}" text-anchor="middle" style="fill:${s.scored ? ink[adv] || "#fff" : "var(--text-primary)"}">${s.rank}</text></g>`;
    });
    // namen: zoveel als er passen zonder te botsen, in volgorde van de ranking; de top 3 en de gekozen school altijd
    // (desnoods met een verbindingslijn)
    const meet = document.createElement("canvas").getContext("2d");
    meet.font = `11px ${getComputedStyle(el).fontFamily}`;
    const boxes = pts.map((s) => ({ x: x(s.gevoel) - R(s), y: y(s.sInsp) - R(s), w: 2 * R(s), h: 2 * R(s) }));
    const botst = (b) => b.x < m.l || b.x + b.w > Wd - m.r || b.y < 0 || b.y + b.h > H - m.b
      || boxes.some((o) => b.x < o.x + o.w && b.x + b.w > o.x && b.y < o.y + o.h && b.y + b.h > o.y);
    const verplicht = new Set(list.slice(0, 3).map((r) => r.s.id).concat(state.sel ? [state.sel] : []));
    [...pts].sort((a, b) => (verplicht.has(b.id) - verplicht.has(a.id)) || a.rank - b.rank).forEach((s) => {
      let name = SV.kortNaam(s.naam);
      if (name.length > 34) name = name.slice(0, 33).trimEnd() + "…";
      const pre = `${s.rank} · `;
      const cx = x(s.gevoel), cy = y(s.sInsp), r = R(s) + 3, w = meet.measureText(pre + name).width, h = 13;
      const kand = [[cx + r, cy - h / 2], [cx - r - w, cy - h / 2], [cx - w / 2, cy - r - h], [cx - w / 2, cy + r],
                    [cx + r - 4, cy - r - h + 2], [cx + r - 4, cy + r - 2], [cx - r - w + 4, cy - r - h + 2], [cx - r - w + 4, cy + r - 2]];
      let pos = kand.map(([bx, by]) => ({ x: bx, y: by, w, h })).find((b) => !botst(b));
      let lijn = false;
      if (!pos && verplicht.has(s.id)) {
        // verder weg zoeken, met een lijntje naar het punt
        for (let d = 2; d <= 8 && !pos; d++) {
          pos = [[cx + r, cy - h / 2 + d * h], [cx + r, cy - h / 2 - d * h], [cx - r - w, cy - h / 2 + d * h], [cx - r - w, cy - h / 2 - d * h]]
            .map(([bx, by]) => ({ x: bx + 8, y: by, w, h })).find((b) => !botst(b));
        }
        lijn = !!pos;
      }
      if (!pos) return;
      boxes.push(pos);
      if (lijn) g += `<line x1="${cx}" y1="${cy}" x2="${pos.x < cx ? pos.x + w : pos.x}" y2="${pos.y + h / 2}" stroke="var(--axis)"/>`;
      g += `<text class="lbl" data-id="${s.id}" x="${pos.x}" y="${pos.y + 10}"><tspan class="lr">${pre}</tspan>${esc(name)}</text>`;
    });
    el.innerHTML = `<svg viewBox="0 0 ${Wd} ${H}" role="img" aria-label="Inspectiescore tegenover gevoelsafstand">${g}</svg>
      <div class="legend" style="margin-top:6px"><span><i style="background:var(--good)"></i>✓ Gunstig</span><span><i style="background:var(--warning)"></i>! Gunstig met tekorten</span><span><i style="background:var(--critical)"></i>✕ Ongunstig</span><span><i style="border:2px solid var(--text-secondary);background:var(--page)"></i>oud verslag</span><span class="muted">· het cijfer is de rang</span></div>`;
    el.querySelectorAll("[data-id]").forEach((c) => {
      const s = LJ.scholen.find((z) => z.id === c.dataset.id);
      bindTip(c, () => `<b>#${s.rank} ${esc(s.naam)}</b><div class="row"><span>Inspectiescore</span><span>${fmt(s.sInsp)}</span></div><div class="row"><span>Route</span><span>${fmt(s.r.km, 1)} km (gevoel ${fmt(s.gevoel, 1)})</span></div><div class="row"><span>Advies</span><span>${ADV[s.verslag.advies] || "–"}</span></div>`);
      c.onclick = () => select(s.id, true);
    });
  }

  function renderBezoekDetail(s) {
    const komend = SV.komend(s);
    if (!komend.length) return `<h3>Bezoek de school</h3><p class="muted small">Nog geen komend infomoment of opendeurdag bekend. Kijk op de schoolwebsite.</p>`;
    return `<h3>Bezoek de school</h3><div class="momentlijst">${komend.slice(0, 4).map((m) =>
      `<div class="moment"><span>${esc(SV.fmtDag(m.datum))}</span><span>${esc(SV.INFO_SOORT[m.soort] || m.soort)}</span><span class="muted">${esc(m.tijd || "")}${m.plaats ? " · " + esc(m.plaats) : ""}</span></div>`
    ).join("")}</div>`;
  }

  function renderAanmelden() {
    document.getElementById("bezoekTitel").textContent = "Aanmelden en inschrijven";
    document.getElementById("bezoekIntro").hidden = true;
    document.getElementById("bezoekBron").innerHTML = "";
    const methodes = {};
    LJ.scholen.forEach((s) => { if (s.methode) (methodes[s.methode] ||= []).push(s); });
    const gent = LJ.scholen.some((s) => s.gent);
    document.getElementById("kalender").innerHTML = `
      <p>In veel steden en gemeenten meld je je kind voor een lagere school eerst <b>aan</b>, in een vaste aanmeldperiode en via
        één website voor alle scholen van de buurt. Je geeft er meerdere scholen op in volgorde van voorkeur; daarna krijg je een
        school toegewezen en schrijf je in. Broers en zussen en kinderen van personeel krijgen voorrang in een eigen, eerdere periode.
        Elders schrijf je rechtstreeks in bij de school. Vraag het aan de school, of lees de
        <a href="${esc(D.aanmelden_info)}" target="_blank" rel="noopener">uitleg op vlaanderen.be</a>.</p>
      ${gent ? `<p>Voor een school in <b>Gent</b> gaat het aanmelden via <a href="${esc(D.aanmelden_bao)}" target="_blank" rel="noopener">Kies een school regio Gent</a>
        (<a href="${esc(D.aanmelden_bao_info)}" target="_blank" rel="noopener">uitleg op stad.gent</a>).</p>` : ""}
      <p>Een rondleiding of infomoment vraag je bij de school zelf (zie de website op de fiche).</p>
      <p class="muted small">De regels en periodes kunnen elk jaar wijzigen: kijk altijd op de officiële site. Methodescholen in deze lijst: ${Object.entries(methodes).sort().map(([m, a]) => `${esc(m)} (${a.length})`).join(", ") || "geen"}.</p>`;
  }
  /** De momenten die de Bezoeken-tab toont, volgens de keuzes bovenaan die tab. */
  function kalenderItems() {
    const wie = document.getElementById("k_wie").value;
    const soort = document.getElementById("k_soort").value;
    let scholen = LJ.scholen;
    if (wie === "filter") { const ok = new Set(scored().map((x) => x.s.id)); scholen = scholen.filter((s) => ok.has(s.id)); }
    else if (wie === "short") { const ok = new Set(SV.shortlist()); scholen = scholen.filter((s) => ok.has(s.id)); }
    const items = [];
    scholen.forEach((s) => SV.komend(s).forEach((m) => {
      if (!soort || (soort === "opendeurdag" ? m.soort === "opendeurdag" : m.soort !== "opendeurdag")) items.push({ s, m });
    }));
    return items.sort((x, y) => x.m.datum.localeCompare(y.m.datum) || (x.s.rank ?? 999) - (y.s.rank ?? 999));
  }
  let kItems = [];
  function renderKalender() {
    if (BAO) { renderAanmelden(); return; }
    const el = document.getElementById("kalender");
    const bron = document.getElementById("bezoekBron");
    if (bron) bron.innerHTML = `Bron: <a href="https://www.onderwijskiezer.be/v2/secundair/sec_scholen_infomomenten.php" target="_blank" rel="noopener">Onderwijskiezer</a>`;
    kItems = kalenderItems();
    const nScholen = new Set(kItems.map((x) => x.s.id)).size;
    document.getElementById("k_count").textContent = kItems.length ? `${kItems.length} ${kItems.length === 1 ? "moment" : "momenten"} bij ${nScholen} ${nScholen === 1 ? "school" : "scholen"}` : "";
    document.getElementById("k_ics").disabled = !kItems.length;
    const perDag = {};
    kItems.forEach((x, i) => { (perDag[x.m.datum] ||= []).push([x, i]); });
    const dagen = Object.keys(perDag).sort();
    if (!dagen.length) {
      const wie = document.getElementById("k_wie").value;
      el.innerHTML = `<p class="muted">${wie === "short" && !SV.shortlist().length ? "Je shortlist is nog leeg: vink in de ranking scholen aan."
        : "Geen komende momenten bekend voor deze keuze."}</p>`;
      return;
    }
    el.innerHTML = dagen.map((dag) => {
      const items = perDag[dag];
      return `<div class="kdag"><div class="kd">${esc(SV.fmtDag(dag))}<small>${items.length} ${items.length === 1 ? "school" : "scholen"}</small></div><div>${
        items.map(([{ s, m }, i]) => {
          // twee campussen van dezelfde school op één dag: de plaats maakt het verschil
          const plaats = m.plaats && m.plaats !== s.adres ? m.plaats : "";
          return `<div class="kmoment"><a href="${SV.schoolUrl(s.id)}">${esc(s.naam)}</a><span class="ksoort ${esc(m.soort)}">${esc(SV.INFO_SOORT[m.soort] || m.soort)}</span><span class="muted small">${esc(m.tijd || "")}${plaats ? (m.tijd ? " · " : "") + esc(plaats) : ""}</span>${s.km != null ? `<span class="muted small kkm">${SV.kmLabel(s)}</span>` : ""}<button type="button" class="linkbtn small" data-ics="${i}" title="Dit moment in je agenda zetten (.ics)">+ agenda</button></div>`;
        }).join("")
      }</div></div>`;
    }).join("");
  }
  document.getElementById("kalender").addEventListener("click", (e) => {
    const b = e.target.closest("[data-ics]");
    if (!b) return;
    const x = kItems[+b.dataset.ics];
    if (x) SV.downloadIcs([x], `${x.m.soort} ${x.s.naam} ${x.m.datum}`);
  });
  ["k_wie", "k_soort"].forEach((id) => document.getElementById(id).addEventListener("change", renderKalender));
  document.getElementById("k_ics").onclick = () => SV.downloadIcs(kItems, `bezoekmomenten ${LJ.kort || SV.lijstKey}`);
  document.getElementById("kFilters").hidden = BAO;

  // ---------- tabs: ranking / bezoeken / vergelijking
  const VIEWS = ["ranking", "bezoeken", "vergelijking"];
  function viewFromUrl() {
    const t = new URLSearchParams(location.search).get("tab");
    return VIEWS.includes(t) ? t : "ranking";
  }
  function showView(view) {
    if (!VIEWS.includes(view)) view = "ranking";
    document.body.dataset.view = view;
    document.querySelectorAll("#viewTabs .viewtab").forEach((b) => b.classList.toggle("on", b.dataset.view === view));
    document.querySelectorAll(".viewpanel").forEach((p) => { p.hidden = p.dataset.view !== view; });
    const url = new URL(location.href);
    if (view === "ranking") url.searchParams.delete("tab");
    else url.searchParams.set("tab", view);
    history.replaceState(null, "", url);
    if (view === "bezoeken") renderKalender();
    if (view === "ranking" && SV.ready()) {
      if (!map) initMap();
      else map.invalidateSize();
      drawMap();
      fitMap();
    }
  }

  // ---------- orchestratie
  let current = [];
  function renderAll() {
    if (!SV.ready()) return;
    current = scored();
    document.getElementById("noteMax").textContent = fmt(SV.schaalKm, 1);
    if (!state.sel || !current.find((x) => x.s.id === state.sel)) state.sel = current[0] ? current[0].s.id : null;
    renderRanking(current); renderShortlist(); renderRouteBars(current); renderMatrix(current); renderScatter(current); renderDetail(); drawMap();
    if (document.body.dataset.view === "bezoeken") renderKalender();
  }
  function select(id, fit) {
    state.sel = id;
    renderRanking(current); renderShortlist(); renderRouteBars(current); renderMatrix(current); renderScatter(current); renderDetail(); drawMap(); fitSelected();
    const s = LJ.scholen.find((x) => x.id === id);
    if (map && s && state.mapMode === "alle" && !map.getBounds().contains([s.lat, s.lon])) map.panTo([s.lat, s.lon]);
    if (fit && !WIDE.matches) document.getElementById("map").scrollIntoView({ behavior: "smooth", block: "center" });
  }
  /** Een route is binnen: hoogstens één keer per frame alles opnieuw tekenen. Is het de route van de
   *  geselecteerde school, dan de kaart erop inzoomen. */
  let routeFrame = false, fitNext = false;
  const arrived = new Set(); // scholen waarvan de route sinds de vorige tekening binnenkwam
  SV.onRoute = (s) => {
    if (s.id === state.sel) fitNext = true;
    arrived.add(s.id);
    if (routeFrame) return;
    routeFrame = true;
    requestAnimationFrame(() => {
      routeFrame = false;
      renderAll();
      arrived.clear();
      if (fitNext && document.body.dataset.view === "ranking") fitSelected();
      fitNext = false;
    });
  };
  function onOrigin(kind) {
    // "routes" = de achtergrondberekening is klaar; de header niet opnieuw opbouwen (het adresvak kan in gebruik zijn)
    if (kind === "routes" && routeFrame) return; // de laatste route wordt zo meteen al getekend (met oplichten)
    if (kind !== "routes") SV.renderHeader(SV.lijstKey, onOrigin);
    if (!SV.updateGate()) return; // nog geen adres
    renderAll();
    if (document.body.dataset.view === "ranking") {
      if (!map) initMap(); else map.invalidateSize();
      if (kind === "origin") { const o = SV.origin(); map.setView([o.lat, o.lon], 12); fitMap(); }
    }
  }

  COMP.forEach((c) => document.getElementById("w_" + c.key).addEventListener("input", renderAll));
  document.getElementById("w_q").addEventListener("input", renderAll);
  ["f_km", "f_tech", "f_a", "f_g1", "f_old", "f_net", "f_meth", "f_kl"].forEach((id) => document.getElementById(id).addEventListener("change", renderAll));
  document.getElementById("resetBtn").onclick = () => {
    COMP.forEach((c) => { document.getElementById("w_" + c.key).value = c.def; });
    document.getElementById("w_q").value = 1; renderAll();
  };
  document.getElementById("shortClear").onclick = () => { SV.saveShortlist([]); dlg.close(); renderAll(); renderKalender(); };
  document.getElementById("shortClose").onclick = () => dlg.close();
  dlg.addEventListener("click", (e) => { if (e.target === dlg) dlg.close(); }); // klik naast het venster
  document.getElementById("shortIcs").onclick = () => {
    const items = shortSchools().flatMap((s) => SV.komend(s).map((m) => ({ s, m })));
    SV.downloadIcs(items, "bezoekmomenten-shortlist");
  };
  document.getElementById("sources").innerHTML = `Bronnen: <a href="https://data-onderwijs.vlaanderen.be/onderwijsaanbod/" target="_blank" rel="noopener">Onderwijsaanbod Vlaanderen</a> (scholenregister, doorlichtingsverslagen, studieaanbod, onderwijsmethode), ${BAO ? "" : `<a href="https://www.onderwijskiezer.be/v2/secundair/sec_scholen_infomomenten.php" target="_blank" rel="noopener">Onderwijskiezer</a> (infomomenten), `}<a href="https://brouter.de" target="_blank" rel="noopener">BRouter</a> en © OpenStreetMap-bijdragers (fietsroutes), geo.api.vlaanderen.be (adressen). Gegevens van ${esc(D.gegenereerd)}.`;

  renderKalender();
  document.querySelector('#viewTabs [data-view="bezoeken"]').textContent = BAO ? "Aanmelden" : "Bezoeken";
  document.getElementById("rbTitel").textContent = BAO ? "Routes vergeleken" : "Fietsroutes vergeleken";
  document.getElementById("viewTabs").hidden = SV.needChoice;
  document.getElementById("viewTabs").addEventListener("click", (e) => {
    const btn = e.target.closest(".viewtab");
    if (btn) showView(btn.dataset.view);
  });
  showView(viewFromUrl());
  SV.renderHeader(SV.lijstKey, onOrigin);
  if (SV.updateGate()) {
    renderAll();
    showView(document.body.dataset.view || "ranking");
    // vanaf de fiche: "Vergelijk →" opent meteen de shortlist
    if (SV.params.get("vergelijk")) {
      const url = new URL(location.href);
      url.searchParams.delete("vergelijk");
      history.replaceState(null, "", url);
      openCompare();
    }
  }
  SV.ensureRoutes(onOrigin);
  }
})();
