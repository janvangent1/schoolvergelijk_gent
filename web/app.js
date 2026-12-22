/* Overzichtspagina: ranking, kaart, routevergelijking, matrix en scatter. */
(function () {
  "use strict";
  const SV = window.SV;
  if (!SV || !SV.D) { document.body.innerHTML = "<p style='padding:2em'>data.js ontbreekt – draai eerst <code>python build_data.py</code>.</p>"; return; }
  const { D, COMP, RCATS, LV, ADV, esc, fmt, mean, bindTip, advBadge } = SV;
  const LJ = SV.L;
  const isIW = SV.lijstKey === "iw";
  document.title = `${LJ.titel} – Woar stéék ek mijne klêne op schol`;

  // ---------- controls opbouwen
  document.getElementById("lijstUitleg").textContent = LJ.uitleg;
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
  document.getElementById("noteMax").textContent = LJ.fiets_max_km;
  document.getElementById("noteNeutral").textContent = fmt(SV.neutralInsp);
  document.getElementById("noteNeutralNeg").textContent = fmt(SV.clamp(SV.neutralInsp - 20));
  document.getElementById("noteAanbod").innerHTML = isIW
    ? "<b>IW-aanbod</b>: 60 punten voor Technologische wetenschappen, plus punten voor 2A STEM-wetenschappen/-technieken en verwante richtingen (elektromechanica, industriële ICT, informatica, biotechnologie) (Onderwijsaanbod Vlaanderen)."
    : "<b>STEM-aanbod</b>: punten voor Wetenschappen-wiskunde, de andere wiskunderichtingen, Natuurwetenschappen, 2A STEM-wetenschappen en technologische of biotechnologische STEM-richtingen (Onderwijsaanbod Vlaanderen).";

  const state = { sel: SV.params.get("sel") };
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
    const maxKm = +document.getElementById("f_km").value;
    const showTech = document.getElementById("f_tech").checked;
    const onlyA = document.getElementById("f_a").checked;
    const showOld = document.getElementById("f_old").checked;
    const onlyG1 = document.getElementById("f_g1").checked;
    const all = SV.score(LJ.scholen, w);
    const list = all.filter(({ s }) => (s.km == null || s.km <= maxKm) && (showTech || !s.tech) && (showOld || !s.old)
      && (!onlyA || s.eerste_graad !== "A+B") && (!onlyG1 || s.eerste_graad !== "geen"));
    list.forEach((x, i) => { x.s.rank = i + 1; });
    LJ.scholen.forEach((s) => { if (!list.find((x) => x.s === s)) s.rank = null; });
    return list;
  }

  // ---------- legends
  document.getElementById("rankLegend").innerHTML = COMP.map((c) => `<span><i style="background:var(${c.color})"></i>${esc(c.label)}</span>`).join("");
  const rl = RCATS.map((c) => `<span><i style="background:var(--r-${c.key})"></i>${c.label}</span>`).join("");
  document.getElementById("routeLegend2").innerHTML = rl;
  document.getElementById("mapLegend").innerHTML = rl.replace(/<i style/g, '<i class="ln" style') + `<span><i class="ln dashed"></i>Kasseien / onverhard</span>`;
  document.getElementById("levelLegend").innerHTML = [1, 2, 3, 4].map((l) => `<span><i class="lv${l}" style="width:12px;height:12px"></i>${LV[l]}</span>`).join("");

  // ---------- ranking
  function renderRanking(list) {
    const el = document.getElementById("ranking");
    el.innerHTML = "";
    el.classList.toggle("iw", isIW);
    list.forEach((x) => {
      const s = x.s;
      const row = document.createElement("div");
      // est = fietsroute nog niet berekend (afstand en score zijn een schatting): grijs tonen;
      // arrived = de route is net binnengekomen: kort laten oplichten naar de normale kleuren
      row.className = "rrow" + (state.sel === s.id ? " sel" : "") + (s.est ? " est" : "") + (arrived.has(s.id) ? " arrived" : "");
      if (s.est) row.title = SV.computing ? "Fietsroute wordt nog berekend: afstand en score zijn een schatting" : "Fietsroute kon niet berekend worden: afstand en score zijn een schatting";
      row.setAttribute("role", "row");
      const segs = COMP.map((c) => `<div class="seg" style="width:${x.parts[c.key]}%;background:var(${c.color})"></div>`).join("");
      const picked = SV.inShortlist(s.id);
      const nxt = SV.volgend(s);
      row.innerHTML = `
        <label class="pick" title="Zet op de shortlist"><input type="checkbox" data-short="${esc(s.id)}"${picked ? " checked" : ""} aria-label="Vergelijk ${esc(s.naam)}"></label>
        <div class="rk">${s.rank}</div>
        <div class="nm" title="${esc(s.naam)}">${esc(s.naam)}<small>${esc(s.adres)} · ${esc(s.net)} · ${esc(SV.graadLabel(s))}</small>${nxt ? `<small class="wanneer">volgende: ${esc(SV.momentKort(nxt))} · ${esc(SV.INFO_SOORT[nxt.soort] || nxt.soort)}</small>` : `<small>geen komend bezoekmoment bekend</small>`}</div>
        <div class="bar"><div class="track"></div>${segs}</div>
        <div class="tot">${fmt(x.total)}</div>
        <div class="adv">${advBadge(s.verslag.advies)}</div>
        <div class="km"${s.est ? ' title="Schatting: de fietsroute is nog niet berekend"' : ""}>${SV.kmLabel(s)}</div>
        <a class="more" href="${SV.schoolUrl(s.id)}">Fiche →</a>`;
      row.onclick = (e) => { if (!e.target.closest("a, label.pick, input")) select(s.id, true); };
      row.querySelector("input[data-short]").onchange = (e) => {
        const res = SV.toggleShortlist(s.id);
        if (!res.ok) { e.target.checked = false; alert(res.fout); return; }
        renderShortlist();
      };
      bindTip(row.querySelector(".bar"), () => `<b>${esc(s.naam)}</b> – totaal ${fmt(x.total)}
        ${COMP.map((c) => `<div class="row"><span><i style="background:var(${c.color})"></i>${esc(c.label)}</span><span>${fmt(x.parts[c.key], 1)} <span class="muted">(score ${fmt(comp(s, c.key))}${c.key === "fiets" && s.est ? ", geschat" : ""})</span></span></div>`).join("")}`);
      el.appendChild(row);
    });
    if (!list.length) el.innerHTML = `<p class="muted">Geen scholen binnen deze filter.</p>`;
  }
  const comp = (s, k) => ({ insp: s.sInsp, aanbod: s.sAanbod, fiets: s.sFiets }[k]);

  function renderShortlist() {
    const card = document.getElementById("shortlistCard");
    const el = document.getElementById("shortlist");
    const ids = SV.shortlist();
    const schools = ids.map((id) => LJ.scholen.find((s) => s.id === id)).filter(Boolean);
    card.hidden = schools.length < 2;
    if (schools.length < 2) { el.innerHTML = ""; return; }
    const cell = (label, vals) => `<tr><th>${label}</th>${vals.map((v) => `<td>${v}</td>`).join("")}</tr>`;
    el.innerHTML = `<table class="short">
      <thead><tr><th></th>${schools.map((s) => `<th><a href="${SV.schoolUrl(s.id)}">${esc(s.naam)}</a></th>`).join("")}</tr></thead>
      <tbody>
        ${cell("Rang", schools.map((s) => s.rank != null ? "#" + s.rank : "buiten filter"))}
        ${cell("Totaalscore", schools.map((s) => fmt(s.total)))}
        ${cell("Inspectie", schools.map((s) => fmt(s.sInsp)))}
        ${cell(esc(LJ.aanbod_label), schools.map((s) => fmt(s.sAanbod)))}
        ${cell("Fietsroute", schools.map((s) => SV.kmLabel(s)))}
        ${cell("Gevoelsafstand", schools.map((s) => s.gevoel != null ? (s.est ? "≈ " : "") + fmt(s.gevoel, 1) + " km" : "–"))}
        ${cell("Afgescheiden fietspad", schools.map((s) => s.r ? fmt(s.r.aandeel.afgescheiden) + " %" : "–"))}
        ${cell("Advies", schools.map((s) => advBadge(s.verslag.advies) || "–"))}
        ${cell("Richtingen", schools.map((s) => `<div class="chips">${s.aanbod_richtingen.map((t) => `<span class="chip stem">${esc(t)}</span>`).join("") || "–"}</div>`))}
        ${cell("Volgend bezoek", schools.map((s) => { const m = SV.volgend(s); return m ? `${esc(SV.momentKort(m))}<br><span class="muted">${esc(SV.INFO_SOORT[m.soort] || m.soort)}</span>` : "–"; }))}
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
  function drawMap() {
    if (!map) return;
    Object.values(layers).forEach((l) => l.clearLayers());
    const o = SV.origin();
    if (homeMarker) homeMarker.remove();
    homeMarker = L.marker([o.lat, o.lon], {
      icon: L.divIcon({ className: "", html: `<div class="home-pin">⌂ Vertrek</div>`, iconSize: [70, 20], iconAnchor: [35, 10] }), zIndexOffset: 1000,
    }).addTo(map).bindTooltip(esc(o.label));
    const all = document.getElementById("t_all").checked;
    const visible = LJ.scholen.filter((s) => s.rank != null);
    visible.forEach((s) => {
      if (s.id === state.sel || !s.r) return;
      if (all) routeLines(s, s.r, { weight: 3, opacity: 0.55 }).forEach((l) => layers.routes.addLayer(l));
      else {
        const pl = L.polyline(s.r.lijnen.flatMap((l) => l.pts), { color: SV.css("--text-secondary"), weight: 2, opacity: 0.35 });
        pl.on("click", () => select(s.id, false));
        layers.routes.addLayer(pl);
      }
    });
    const sel = LJ.scholen.find((s) => s.id === state.sel);
    if (sel && sel.r) {
      routeLines(sel, sel.r, { weight: 6, opacity: 0.95 }).forEach((l) => layers.sel.addLayer(l));
      if (document.getElementById("t_kas").checked)
        sel.r.kasseien_lijnen.forEach((pts) => layers.kas.addLayer(L.polyline(pts, { color: "#191919", weight: 2, dashArray: "4 4", opacity: 0.9, interactive: false })));
      document.getElementById("mapTitle").textContent = "→ " + sel.naam;
    }
    visible.forEach((s) => {
      const m = L.marker([s.lat, s.lon], {
        icon: L.divIcon({ className: "", html: `<div class="school-pin${s.id === state.sel ? " sel" : ""}">${s.rank}</div>`, iconSize: [24, 24], iconAnchor: [12, 12] }),
        zIndexOffset: s.id === state.sel ? 900 : 0,
      });
      m.bindTooltip(`<b>#${s.rank} ${esc(s.naam)}</b>${s.r ? `<br>${fmt(s.r.km, 1)} km · ±${s.r.minuten} min` : ""}`);
      m.on("click", () => select(s.id, false));
      layers.pins.addLayer(m);
    });
  }
  function fitSelected() {
    const sel = LJ.scholen.find((s) => s.id === state.sel);
    if (!sel || !sel.r || !map) return;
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
      <div class="muted small">${esc(s.adres)} · ${esc(s.net)} · doorlichting ${esc(v.datum || "?")}${v.leerlingenbegeleiding ? " · leerlingenbegeleiding: <b>" + esc(v.leerlingenbegeleiding) + "</b>" : ""}</div>
      ${v.advies === "ongunstig" ? `<div class="warnbox"><b>Ongunstig advies</b>: de inspectie vond belangrijke tekorten; de school werkt eraan onder externe begeleiding.</div>` : ""}
      ${r ? `<div class="kv">
        <div><b>${fmt(r.km, 1)} km</b><span>fietsroute (±${r.minuten} min)</span></div>
        <div><b>${fmt(s.gevoel, 1)} km</b><span>gevoelsafstand</span></div>
        <div><b>${fmt(r.aandeel.afgescheiden)} %</b><span>afgescheiden fietspad</span></div>
        <div><b>${fmt(r.kasseien_m)} m</b><span>kasseien / onverhard</span></div>
      </div><div class="stackbar">${bar}</div>${r.via ? `<div class="muted small">↪ route loopt via de doorsteek ${esc(r.via)} (${fmt(r.direct_km, 1)} km zonder doorsteek)</div>` : ""}` : `<p class="muted">${SV.computing ? "De fietsroute wordt berekend…" : "De fietsroute kon niet berekend worden."} Voorlopig geschat op ≈ ${fmt(s.km, 1)} km (gevoelsafstand ≈ ${fmt(s.gevoel, 1)} km).</p>`}
      <div class="kv">
        <div><b>${fmt(s.sInsp)}</b><span>inspectiescore</span></div>
        <div><b>${s.koMean ? fmt(s.koMean, 1) : "–"}</b><span>kwaliteitsontw. (1–4)</span></div>
        <div><b>${s.olpMean ? fmt(s.olpMean, 1) : "–"}</b><span>onderwijspraktijk (1–4)</span></div>
        <div><b>${fmt(s.sAanbod)}</b><span>${esc(LJ.aanbod_label)}</span></div>
      </div>
      ${sects.length ? `<h3>Beoordelingen</h3><div class="sectlist">${sects.map((x) => `<div><span class="t">${SV.STEM_SECT.test(x) ? "🔬 " : ""}${esc(x)}</span><span class="minis">${minis(x)}</span></div>`).join("")}</div>`
        : `<div class="infobox">Verslag van ${esc(v.datum || "?")} in het oude formaat, zonder schaalscores.</div>`}
      <h3>Relevante richtingen</h3>
      <div class="chips">${s.aanbod_richtingen.map((t) => `<span class="chip stem">${esc(t)}</span>`).join("") || '<span class="muted">geen</span>'}</div>
      ${renderBezoekDetail(s)}
      <a class="bigbtn" href="${SV.schoolUrl(s.id)}">Volledige fiche: doorlichting, routebeschrijving, campussen, aanbod →</a>`;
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
        <div class="st">${fmt(r.km, 1)} km · ${r.minuten}′ · gevoel ${fmt(s.gevoel, 1)} km</div>
        <div class="sc"><b>${fmt(s.sFiets)}</b></div>`;
      row.onclick = () => select(s.id, true);
      bindTip(row.querySelector(".rbtrack"), () => `<b>${esc(s.naam)}</b>${r.via ? `<br><span class="muted">via ${esc(r.via)}</span>` : ""}
        ${RCATS.map((c) => `<div class="row"><span><i style="background:var(--r-${c.key})"></i>${c.label}</span><span>${fmt(r.meter[c.key])} m · ${fmt(r.aandeel[c.key], 0)} %</span></div>`).join("")}
        <div class="row"><span>Kasseien / onverhard</span><span>${fmt(r.kasseien_m)} m</span></div>
        <div class="row"><span>Verkeerslichten · oversteken</span><span>${r.verkeerslichten ?? "–"} · ${r.oversteken ?? "–"}</span></div>
        <div class="row"><span>Gevoelsafstand</span><span>${fmt(s.gevoel, 2)} km</span></div>
        <div class="row"><span>Fietsroutescore</span><span>${fmt(s.sFiets)} / 100</span></div>`);
      el.appendChild(row);
    });
    el.insertAdjacentHTML("afterbegin", `<div class="rb head"><div></div><div class="muted small">balklengte = afstand</div><div class="st muted small">afstand · tijd · gevoelsafstand</div><div class="sc muted small">score</div></div>`);
  }

  // ---------- matrix
  function renderMatrix(list) {
    const t = document.getElementById("matrix");
    let h = `<thead><tr><th></th><th class="grp" colspan="6">Kwaliteitsontwikkeling</th><th class="gap"></th><th class="grp">Begel.</th><th class="gap"></th><th class="grp" colspan="5">Onderwijsleerpraktijk (gem.)</th><th class="gap"></th><th class="grp">STEM</th></tr>
      <tr><th>School</th>${SV.KO_SHORT.map((x) => `<th class="v">${x}</th>`).join("")}<th class="gap"></th><th class="v">Begeleidingsprincipes</th><th class="gap"></th>${SV.OLP_SHORT.map((x) => `<th class="v">${x}</th>`).join("")}<th class="gap"></th><th class="v">STEM/techniek</th></tr></thead><tbody>`;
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
      const note = s.hasRatings ? "" : ` <span class="muted">(verslag ${esc(s.jaar)}, geen schaal)</span>`;
      h += `<tr class="${s.id === state.sel ? "sel" : ""}" data-id="${s.id}"><td class="nm">${s.rank}. <a href="${SV.schoolUrl(s.id)}">${esc(s.naam)}</a>${note}</td>${ko.join("")}<td class="gap"></td>${beg}<td class="gap"></td>${olp.join("")}<td class="gap"></td>${stem}</tr>`;
    });
    t.innerHTML = h + "</tbody>";
    t.querySelectorAll("td[data-tip]").forEach((td) => {
      const s = LJ.scholen.find((x) => x.id === td.parentElement.dataset.id);
      bindTip(td, () => `<b>${esc(s.naam)}</b><br>${td.dataset.tip}`);
    });
  }

  // ---------- scatter
  function renderScatter(list) {
    const el = document.getElementById("scatter");
    const Wd = 620, H = 380, m = { l: 44, r: 16, t: 14, b: 40 };
    const pts = list.map((x) => x.s).filter((s) => s.r);
    const xMax = Math.max(LJ.fiets_max_km, Math.ceil(Math.max(...pts.map((s) => s.gevoel), 1)));
    const x = (v) => m.l + (v / xMax) * (Wd - m.l - m.r);
    const y = (v) => H - m.b - (v / 100) * (H - m.t - m.b);
    let g = "";
    for (let v = 0; v <= 100; v += 25) g += `<line x1="${m.l}" x2="${Wd - m.r}" y1="${y(v)}" y2="${y(v)}" stroke="var(--grid)"/><text x="${m.l - 6}" y="${y(v) + 4}" text-anchor="end">${v}</text>`;
    for (let v = 0; v <= xMax; v += 2) g += `<text x="${x(v)}" y="${H - m.b + 16}" text-anchor="middle">${v}</text>`;
    g += `<line x1="${m.l}" x2="${Wd - m.r}" y1="${y(0)}" y2="${y(0)}" stroke="var(--axis)"/>`;
    g += `<text x="${(m.l + Wd - m.r) / 2}" y="${H - 6}" text-anchor="middle">gevoelsafstand fietsroute (km)</text>`;
    g += `<text transform="translate(12 ${(m.t + H - m.b) / 2}) rotate(-90)" text-anchor="middle">inspectiescore</text>`;
    const col = { gunstig: "var(--good)", gunstig_met_tekorten: "var(--warning)", ongunstig: "var(--critical)" };
    pts.forEach((s) => {
      const cx = x(s.gevoel), cy = y(s.sInsp);
      g += `<circle data-id="${s.id}" cx="${cx}" cy="${cy}" r="${s.id === state.sel ? 9 : 7}" fill="${s.hasRatings ? col[s.verslag.advies] : "var(--page)"}" stroke="${s.hasRatings ? "var(--surface-1)" : col[s.verslag.advies] || "var(--text-secondary)"}" stroke-width="2"/>`;
    });
    const labelIds = new Set(list.slice(0, 4).map((r) => r.s.id).concat(state.sel ? [state.sel] : []));
    const placed = [];
    pts.filter((s) => labelIds.has(s.id)).sort((a, b) => b.sInsp - a.sInsp).forEach((s) => {
      const name = s.naam.replace(/ \(.*\)/, "").replace(/ – .*/, "").replace("Technisch Instituut", "TI").replace("campus ", "").replace("GO! atheneum + middenschool", "GO!").slice(0, 26);
      const cx = x(s.gevoel), w = name.length * 6, cy = y(s.sInsp);
      const right = cx + 12 + w < Wd - m.r;
      const lx = right ? cx + 11 : cx - 11 - w;
      let ly = cy + 4, moved = true;
      while (moved) { moved = false; for (const p of placed) if (Math.abs(p.y - ly) < 13 && lx < p.x + p.w && lx + w > p.x) { ly = p.y + 13; moved = true; } }
      placed.push({ x: lx, y: ly, w });
      if (Math.abs(ly - (cy + 4)) > 2) g += `<line x1="${cx}" y1="${cy}" x2="${right ? lx - 2 : lx + w + 2}" y2="${ly - 4}" stroke="var(--axis)"/>`;
      g += `<text class="lbl" x="${lx}" y="${ly}">${esc(name)}</text>`;
    });
    el.innerHTML = `<svg viewBox="0 0 ${Wd} ${H}" role="img" aria-label="Inspectiescore tegenover gevoelsafstand">${g}</svg>
      <div class="legend" style="margin-top:6px"><span><i style="background:var(--good)"></i>✓ Gunstig</span><span><i style="background:var(--warning)"></i>! Gunstig met tekorten</span><span><i style="background:var(--critical)"></i>✕ Ongunstig</span><span><i style="border:2px solid var(--text-secondary);background:var(--page)"></i>oud verslag</span></div>`;
    el.querySelectorAll("circle[data-id]").forEach((c) => {
      const s = LJ.scholen.find((z) => z.id === c.dataset.id);
      bindTip(c, () => `<b>#${s.rank} ${esc(s.naam)}</b><div class="row"><span>Inspectiescore</span><span>${fmt(s.sInsp)}</span></div><div class="row"><span>Fietsroute</span><span>${fmt(s.r.km, 1)} km (gevoel ${fmt(s.gevoel, 1)})</span></div><div class="row"><span>Advies</span><span>${ADV[s.verslag.advies] || "–"}</span></div>`);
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

  function renderKalender() {
    const el = document.getElementById("kalender");
    const bron = document.getElementById("bezoekBron");
    if (bron) bron.innerHTML = `Bron: <a href="https://www.onderwijskiezer.be/v2/secundair/sec_scholen_infomomenten.php" target="_blank" rel="noopener">Onderwijskiezer</a>`;
    const perDag = {};
    LJ.scholen.forEach((s) => {
      SV.komend(s).forEach((m) => {
        (perDag[m.datum] ||= []).push({ s, m });
      });
    });
    const dagen = Object.keys(perDag).sort();
    if (!dagen.length) {
      el.innerHTML = `<p class="muted">Nog geen komende infomomenten bekend voor deze lijst.</p>`;
      return;
    }
    el.innerHTML = dagen.map((dag) => {
      const items = perDag[dag];
      return `<div class="kdag"><div class="kd">${esc(SV.fmtDag(dag))}<small>${items.length} ${items.length === 1 ? "school" : "scholen"}</small></div><div>${
        items.map(({ s, m }) => `<div class="kmoment"><a href="${SV.schoolUrl(s.id)}">${esc(s.naam)}</a><span class="ksoort ${esc(m.soort)}">${esc(SV.INFO_SOORT[m.soort] || m.soort)}</span><span class="muted small">${esc(m.tijd || "")}${m.plaats && m.plaats !== s.adres ? " · " + esc(m.plaats) : ""}</span></div>`).join("")
      }</div></div>`;
    }).join("");
  }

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
    if (view === "ranking" && SV.ready()) {
      if (!map) initMap();
      else map.invalidateSize();
      drawMap();
      fitSelected();
    }
  }

  // ---------- orchestratie
  let current = [];
  function renderAll() {
    if (!SV.ready()) return;
    current = scored();
    if (!state.sel || !current.find((x) => x.s.id === state.sel)) state.sel = current[0] ? current[0].s.id : null;
    renderRanking(current); renderShortlist(); renderRouteBars(current); renderMatrix(current); renderScatter(current); renderDetail(); drawMap();
  }
  function select(id, fit) {
    state.sel = id;
    renderRanking(current); renderShortlist(); renderRouteBars(current); renderMatrix(current); renderScatter(current); renderDetail(); drawMap(); fitSelected();
    if (fit && innerWidth < 960) document.getElementById("map").scrollIntoView({ behavior: "smooth", block: "center" });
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
      if (kind === "origin") { const o = SV.origin(); map.setView([o.lat, o.lon], 12); fitSelected(); }
    }
  }

  COMP.forEach((c) => document.getElementById("w_" + c.key).addEventListener("input", renderAll));
  document.getElementById("w_q").addEventListener("input", renderAll);
  ["f_km", "f_tech", "f_a", "f_g1", "f_old"].forEach((id) => document.getElementById(id).addEventListener("change", renderAll));
  document.getElementById("resetBtn").onclick = () => {
    COMP.forEach((c) => { document.getElementById("w_" + c.key).value = c.def; });
    document.getElementById("w_q").value = 1; renderAll();
  };
  document.getElementById("shortClear").onclick = () => { SV.saveShortlist([]); renderAll(); };
  document.getElementById("sources").innerHTML = `Bronnen: <a href="https://data-onderwijs.vlaanderen.be/onderwijsaanbod/" target="_blank" rel="noopener">Onderwijsaanbod Vlaanderen</a> (doorlichtingsverslagen, studieaanbod), <a href="https://www.onderwijskiezer.be/v2/secundair/sec_scholen_infomomenten.php" target="_blank" rel="noopener">Onderwijskiezer</a> (infomomenten), <a href="https://brouter.de" target="_blank" rel="noopener">BRouter</a> en © OpenStreetMap-bijdragers (fietsroutes), geo.api.vlaanderen.be (adressen).`;
  document.getElementById("foot").textContent = `Data opgehaald op ${D.gegenereerd} · ververs met: python launcher.py --rebuild`;

  renderKalender();
  document.getElementById("viewTabs").addEventListener("click", (e) => {
    const btn = e.target.closest(".viewtab");
    if (btn) showView(btn.dataset.view);
  });
  showView(viewFromUrl());
  SV.renderHeader(SV.lijstKey, onOrigin);
  if (SV.updateGate()) {
    renderAll();
    showView(document.body.dataset.view || "ranking");
  }
  SV.ensureRoutes(onOrigin);
})();
