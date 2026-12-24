/* Schoolfiche: alle details van één school. */
(function () {
  "use strict";
  const SV = window.SV;
  if (!SV || !SV.D) { document.body.innerHTML = "<p style='padding:2em'>data.js ontbreekt – draai eerst <code>python build_data.py</code>.</p>"; return; }
  const { D, COMP, RCATS, LV, LV_SHORT, ADV, esc, fmt, mean, bindTip, advBadge } = SV;
  const LJ = SV.L;
  const BAO = SV.isBao;
  const id = SV.params.get("id");
  /** Doorlichtingstekst, verslagen, aanbod en contact staan per school in fiche/<id>.json. Daar staat ook de school
   *  zelf (licht) en haar plaats in de lijsten: zo werkt de fiche ook voor een school buiten de regio rond het adres. */
  const fiche = fetch(`fiche/${encodeURIComponent(id || "")}.json?v=${encodeURIComponent(D.versie || D.gegenereerd || "")}`)
    .then((res) => { if (!res.ok) throw new Error(res.statusText); return res.json(); })
    .catch((e) => { console.warn("fiche niet geladen", e); return null; });
  SV.needChoice = false; // de fiche toont altijd een school
  SV.start(() => fiche.then(main));
  function main(z) {
  if (z && z.licht && !LJ.scholen.some((x) => x.id === id)) SV.voegToe(z.licht, (z.lijsten || {})[SV.lijstKey] || { id });
  const s = LJ.scholen.find((x) => x.id === id);
  if (!s) {
    document.getElementById("hdr").innerHTML = "";
    document.querySelector("main, .viz-root, body").insertAdjacentHTML("afterbegin", `<p style="padding:2em">Deze school staat niet (meer) in de lijst. <a href="index.html">Terug naar het overzicht</a>.</p>`);
    return;
  }
  const relevant = new Set((s.aanbod_richtingen || []).map((x) => x.replace(" (2e graad)", "")));
  document.title = s.naam + " – Woar stéék ek mijne klêne op schol";
  // lagere school: geen infomomenten of studieaanbod, wel methode, kleuterschool en aanmelden
  const DELEN = BAO ? ["school", "route", "doorlichting"] : ["bezoek", "route", "doorlichting", "aanbod"];
  const DEEL_LABEL = { bezoek: "Bezoeken", school: "School & aanmelden", route: BAO ? "Route" : "Fietsroute", doorlichting: "Doorlichting", aanbod: "Aanbod" };
  const state = { ci: 0, route: null, loading: false, deel: DELEN.includes(SV.params.get("deel")) ? SV.params.get("deel") : DELEN[0] };
  let map, mapLayers;

  // ---------- gemiddelden over de lijst (ter vergelijking)
  function critValues(sc, sel) {
    const R = sc.verslag.ratings || [];
    return mean(R.filter(sel).map((x) => x.score));
  }
  const ROWS = [
    ...SV.KO.map((k, i) => ({ grp: "Kwaliteitsontwikkeling", label: SV.KO_SHORT[i], sel: (x) => x.sectie === "Kwaliteitsontwikkeling" && x.criterium === k })),
    { grp: "Begeleiding", label: "Begeleidingsprincipes", sel: (x) => x.sectie === "Begeleidingsprincipes" },
    ...SV.OLP.map((k, i) => ({ grp: "Onderwijsleerpraktijk", label: SV.OLP_SHORT[i], sel: (x) => !SV.NON_OLP.test(x.sectie) && x.criterium === k })),
    ...(SV.stemLike ? [{ grp: "Onderwijsleerpraktijk", label: "STEM/techniek-vakken", sel: (x) => !SV.NON_OLP.test(x.sectie) && SV.STEM_SECT.test(x.sectie) }] : []),
  ];

  // ---------- render
  /** Afstand in vogelvlucht (km) als de school verder ligt dan de scholen rond het adres, anders null. */
  function verKm() {
    const o = SV.origin();
    return s.buitenRegio && o ? SV.hav(o.lat, o.lon, s.lat, s.lon) / 1000 : null;
  }
  function scoresHtml() {
    const e = s.est ? "≈ " : "";
    const ver = verKm();
    if (ver != null) // geen rang of fietsroute: de school staat niet in de ranking rond het adres
      return `
          <div><b>–</b><span>niet in je ranking (verder dan ${SV.straalKm()} km)</span></div>
          ${COMP.filter((c) => c.key !== "fiets").map((c) => `<div><b><i class="sw" style="background:var(${c.color})"></i>${fmt({ insp: s.sInsp, aanbod: s.sAanbod }[c.key])}</b><span>${esc(c.label)}</span></div>`).join("")}
          <div><b>${fmt(ver, 0)} km</b><span>in vogelvlucht van je adres</span></div>`;
    return `
          <div><b>#${s.rank} · ${fmt(s.total)}</b><span>rang · totaalscore</span></div>
          ${COMP.map((c) => `<div><b><i class="sw" style="background:var(${c.color})"></i>${c.key === "fiets" ? e : ""}${fmt({ insp: s.sInsp, aanbod: s.sAanbod, fiets: s.sFiets }[c.key])}</b><span>${esc(c.label)}</span></div>`).join("")}
          <div><b>${s.km != null ? e + fmt(s.km, 1) + " km" : "…"}</b><span>${BAO ? "route" : "fietsroute"} (±${s.minuten ?? "?"} min${BAO ? " te voet" : ""})${s.est ? ", geschat" : ""}</span></div>
          <div><b>${e}${fmt(s.gevoel, 1)} km</b><span>gevoelsafstand</span></div>`;
  }
  /** Na de achtergrondberekening: enkel rang en scores bijwerken, de rest van de fiche laten staan. */
  function updateScores() {
    const el = document.getElementById("ficheScores");
    if (!el) return false;
    SV.score(LJ.scholen, SV.weights());
    el.innerHTML = scoresHtml();
    return true;
  }
  function render() {
    const w = SV.weights();
    SV.score(LJ.scholen, w);
    const v = s.verslag;
    const f = s.fiche || {};
    const web = f.website ? (f.website.startsWith("http") ? f.website : "https://" + f.website) : null;
    const el = document.getElementById("fiche");
    el.innerHTML = `
      <div class="crumbs"><a href="index.html?lijst=${SV.lijstKey}&sel=${encodeURIComponent(s.id)}">← terug naar ${esc(LJ.titel)}</a></div>
      <section class="card">
        <div class="card-head"><h1 class="fiche-title">${esc(s.naam)}</h1>${advBadge(v.advies)}</div>
        <div class="muted">${esc(s.adres)} · ${esc(s.net)}${SV.extraLabel(s) ? " · " + esc(SV.extraLabel(s)) : ""}</div>
        <div class="contact">
          ${f.telefoon ? `<span>☎ ${esc(f.telefoon)}</span>` : ""}
          ${web ? `<a href="${esc(web)}" target="_blank" rel="noopener">🌐 ${esc(f.website)}</a>` : ""}
          ${f["e-mail"] ? `<a href="mailto:${esc(f["e-mail"])}">✉ ${esc(f["e-mail"])}</a>` : ""}
          <a href="${s.onderwijsaanbod_url}" target="_blank" rel="noopener">Onderwijsaanbod-fiche</a>
        </div>
        <details class="facts-det" id="factsDet"${matchMedia("(max-width: 760px)").matches ? "" : " open"}>
        <summary>Directie, bestuur, CLB en instellingsnummer</summary>
        <div class="facts">
          ${f.directeur ? `<div><span>Directie</span>${esc(f.directeur)}</div>` : ""}
          ${f.bestuur ? `<div><span>Bestuur</span>${esc(f.bestuur)}</div>` : ""}
          ${f.scholengemeenschap ? `<div><span>Scholengemeenschap</span>${esc(f.scholengemeenschap)}</div>` : ""}
          ${f.clb ? `<div><span>CLB</span>${esc(f.clb)}</div>` : ""}
          ${f.leersteuncentrum ? `<div><span>Leersteuncentrum</span>${esc(f.leersteuncentrum)}</div>` : ""}
          <div><span>Instellingsnummer(s)</span>${s.nummers.join(", ")}</div>
        </div>
        </details>
        <div class="kv kv6" id="ficheScores">${scoresHtml()}</div>
        <div class="muted small">Scores met de gewichten van de overzichtspagina, vanaf <b>${esc(SV.origin().label)}</b>.</div>
        <div class="short-actions">
          <button type="button" class="ghost" id="shortBtn">${SV.inShortlist(s.id) ? "Van shortlist halen" : "Op shortlist zetten"}</button>
          <span class="muted small" id="shortHint">${SV.shortlist().length} van ${SV.SHORTLIST_MAX} scholen op de shortlist</span>
        </div>
        <nav class="viewtabs" id="ficheTabs" aria-label="Onderdelen van de fiche">
          ${DELEN.map((d) => `<button type="button" class="viewtab" data-deel="${d}">${DEEL_LABEL[d]}</button>`).join("")}
        </nav>
      </section>

      ${BAO ? `<section class="card viewpanel" id="school" data-deel="school">
        <div class="card-head"><h2>School en aanmelden</h2></div>
        ${renderSchool()}
      </section>` : `<section class="card viewpanel" id="bezoek" data-deel="bezoek">
        <div class="card-head"><h2>Infomomenten en opendeurdagen</h2>
          <a href="${esc(s.infomomenten_url || "https://www.onderwijskiezer.be/v2/secundair/sec_scholen_infomomenten.php")}" target="_blank" rel="noopener">Onderwijskiezer</a>
        </div>
        ${renderBezoek()}
      </section>`}

      <section class="card viewpanel" id="route" data-deel="route">
        <div class="card-head"><h2>${BAO ? "Route naar school" : "Fietsroute"}</h2>
          <div class="campus-pick">${s.campussen.length > 1 ? `Naar campus: <select id="campusSel">${s.campussen.map((c, i) => `<option value="${i}"${i === state.ci ? " selected" : ""}>${esc(c.adres)}${c.hoofd ? " (hoofdcampus)" : ""}${c.partner ? " (partnerschool)" : ""}</option>`).join("")}</select>` : esc(s.campussen[0].adres)}</div>
        </div>
        <div id="routeBody"></div>
      </section>

      <section class="card viewpanel" id="doorlichting" data-deel="doorlichting">
        <div class="card-head"><h2>Doorlichting door de onderwijsinspectie</h2>${advBadge(v.advies)}</div>
        ${renderDoorlichting()}
      </section>

      ${BAO ? "" : `<section class="card viewpanel" id="aanbod" data-deel="aanbod">
        <div class="card-head"><h2>Studieaanbod &amp; campussen</h2>${LJ.aanbod_label ? `<span class="muted small">gemarkeerd = relevant voor ${esc(LJ.aanbod_label)}</span>` : ""}</div>
        ${renderAanbod()}
      </section>`}`;
    const cs = document.getElementById("campusSel");
    if (cs) cs.onchange = () => { state.ci = +cs.value; loadRoute(); };
    const sb = document.getElementById("shortBtn");
    if (sb) sb.onclick = () => {
      const res = SV.toggleShortlist(s.id);
      if (!res.ok) { SV.toast(res.fout); return; }
      shortChanged();
    };
    SV.renderShortBar(null, shortChanged);
    el.querySelectorAll(".dot-row").forEach((row) => bindTip(row, () => row.dataset.tip));
    document.getElementById("ficheTabs").onclick = (e) => {
      const btn = e.target.closest(".viewtab");
      if (btn) showDeel(btn.dataset.deel);
    };
    showDeel(state.deel);
    renderRoute();
  }

  function shortChanged() {
    const sb = document.getElementById("shortBtn");
    if (sb) sb.textContent = SV.inShortlist(s.id) ? "Van shortlist halen" : "Op shortlist zetten";
    const h = document.getElementById("shortHint");
    if (h) h.textContent = `${SV.shortlist().length} van ${SV.SHORTLIST_MAX} scholen op de shortlist`;
    SV.renderShortBar(null, shortChanged);
  }
  function showDeel(deel) {
    if (!DELEN.includes(deel)) deel = DELEN[0];
    state.deel = deel;
    document.querySelectorAll("#ficheTabs .viewtab").forEach((b) => b.classList.toggle("on", b.dataset.deel === deel));
    document.querySelectorAll("#fiche .viewpanel").forEach((p) => { p.hidden = p.dataset.deel !== deel; });
    const url = new URL(location.href);
    if (deel === DELEN[0]) url.searchParams.delete("deel");
    else url.searchParams.set("deel", deel);
    history.replaceState(null, "", url);
    if (deel === "route") {
      renderRoute();
      if (map) map.invalidateSize();
    }
  }

  function renderSchool() {
    const f = s.fiche || {};
    const web = f.website ? (f.website.startsWith("http") ? f.website : "https://" + f.website) : null;
    const vest = s.campussen.map((c, i) => {
      const r = i === 0 ? s.r : SV.route(s, i);
      return `<li><b>${esc(c.adres)}</b>${c.hoofd ? ' <span class="chip">hoofdvestiging</span>' : ""} <span class="muted small">· ${r ? `${fmt(r.km, 1)} km` : "route nog niet berekend"} · <a href="#route" data-ci="${i}" class="to-route">toon route</a></span></li>`;
    }).join("");
    return `<div class="facts">
        <div><span>Onderwijsmethode</span>${s.methode ? `<b>${esc(SV.methodeLabel(s))}</b>` : "geen specifieke methode geregistreerd"}</div>
        <div><span>Kleuterschool</span>${esc(SV.KLEUTER[s.kleuter] || "–")}${s.kleuter === "nee" && s.lager_alleen ? " (autonome lagere school)" : ""}</div>
        <div><span>Onderwijsnet</span>${esc(s.net)}${f.onderwijsnet ? ` <span class="muted small">(${esc(f.onderwijsnet)})</span>` : ""}</div>
      </div>
      <h3>Aanmelden en inschrijven</h3>
      ${s.gent ? `<p>Voor een lagere school in Gent meld je je kind eerst centraal aan, in de aanmeldperiode, via
        <a href="${esc(D.aanmelden_bao)}" target="_blank" rel="noopener">Kies een school regio Gent</a>. Meer uitleg:
        <a href="${esc(D.aanmelden_bao_info)}" target="_blank" rel="noopener">stad.gent</a>.</p>`
        : `<p>In veel gemeenten meld je je kind eerst aan, in een vaste periode en via één website voor de scholen van de buurt; elders schrijf je
        rechtstreeks in bij de school. Vraag het aan de school, of lees de <a href="${esc(D.aanmelden_info)}" target="_blank" rel="noopener">uitleg op vlaanderen.be</a>.</p>`}
      <p>Een rondleiding of infomoment vraag je bij de school zelf${web ? `: <a href="${esc(web)}" target="_blank" rel="noopener">${esc(f.website)}</a>` : ""}${f.telefoon ? ` of via ${esc(f.telefoon)}` : ""}.</p>
      <h3>${s.campussen.length > 1 ? "Vestigingen" : "Vestiging"}</h3>
      <ul class="aanb">${vest}</ul>`;
  }

  function renderBezoek() {
    const alle = SV.momenten(s);
    const web = (s.fiche && s.fiche.website) ? (s.fiche.website.startsWith("http") ? s.fiche.website : "https://" + s.fiche.website) : null;
    if (!alle.length) {
      return `<p class="muted">Nog geen infomomenten of opendeurdagen bekend op Onderwijskiezer of de schoolwebsite.${web ? ` Kijk op <a href="${esc(web)}" target="_blank" rel="noopener">${esc(s.fiche.website)}</a>.` : ""}</p>`;
    }
    const vandaag = SV.isoToday();
    const komend = SV.komend(s).length;
    return `<div class="bezoek-top"><p class="muted small">Check de schoolwebsite: data kunnen wijzigen. Voorbije momenten staan lichter.</p>
      ${komend ? `<button type="button" class="ghost" data-ics-alle>📅 ${komend === 1 ? "Dit moment" : `Alle ${komend} komende momenten`} in je agenda</button>` : ""}</div>
      <div class="momentlijst">${alle.map((m, i) => {
        const bron = SV.bronLabel(m.bron);
        const bronLink = m.bron && m.bron !== "Onderwijskiezer" ? `<a href="${esc(m.bron)}" target="_blank" rel="noopener">${esc(bron)}</a>` : esc(bron);
        const agenda = m.datum >= vandaag ? ` · <button type="button" class="linkbtn" data-ics="${i}">+ agenda</button>` : "";
        return `<div class="moment${m.datum < vandaag ? " voorbij" : ""}"><span>${esc(SV.fmtDag(m.datum))}${m.tijd ? " · " + esc(m.tijd) : ""}</span><span>${esc(SV.INFO_SOORT[m.soort] || m.soort)}</span><span class="muted">${m.plaats ? esc(m.plaats) + " · " : ""}${bronLink}${agenda}</span></div>`;
      }).join("")}</div>`;
  }

  // ---------- doorlichting
  function renderDoorlichting() {
    const v = s.verslag;
    const meta = `
      <div class="facts">
        <div><span>Periode</span>${v.periode ? esc(v.periode[0]) + " – " + esc(v.periode[1]) : esc(v.datum || "?")}</div>
        <div><span>Type</span>${esc(v.type || "")} (${esc(v.schooljaar || "")})</div>
        <div><span>Leerlingenbegeleiding</span>${v.leerlingenbegeleiding ? `<b class="${/neg/i.test(v.leerlingenbegeleiding) ? "neg" : "pos"}">${esc(v.leerlingenbegeleiding)}</b>` : "–"}</div>
        <div><span>Gelijke onderwijskansen</span>${esc(v.gok || "–")}</div>
        ${v.scope && v.scope.length ? `<div><span>Doorgelichte eenheid</span>${v.scope.map(esc).join("; ")}</div>` : ""}
      </div>`;
    // bij een latere opvolging hoort de tekst van het verslag bij het advies van toen, niet bij het huidige
    const advVerslag = v.opvolging ? v.advies_doorlichting : v.advies;
    const advies = (v.advies_tekst ? `<div class="${advVerslag === "ongunstig" ? "warnbox" : "infobox"}"><b>${esc(ADV[advVerslag] || "Advies")}</b>: ${esc(v.advies_tekst)}${v.addendum ? `<br><br><i>Addendum:</i> ${esc(v.addendum)}` : ""}</div>` : "")
      + (v.opvolging ? `<div class="infobox">Bij de <a href="${v.opvolging.url}" target="_blank" rel="noopener">opvolging in ${esc(v.opvolging.schooljaar || v.opvolging.datum || "")}</a> gaf de inspectie <b>${esc((ADV[v.opvolging.advies] || "een advies").toLowerCase())}</b>${advVerslag && advVerslag !== v.opvolging.advies ? ` (bij de doorlichting zelf: ${esc((ADV[advVerslag] || "?").toLowerCase())})` : ""}. De ranking gebruikt dat recentere advies.</div>` : "")
      + (v.advies_uit ? `<p class="muted small">Dit verslag vermeldt zelf geen advies; het advies komt uit het <a href="${v.advies_uit.url}" target="_blank" rel="noopener">bijhorende verslag</a> van dezelfde doorlichting.</p>` : "");
    if (!v.id) return `<div class="infobox">Er is voor deze school geen doorlichtingsverslag gevonden op Onderwijsaanbod. In de ranking krijgt ze daarom de neutrale inspectiescore (de mediaan van de lijst).</div>`;
    const T = v.telling || {};
    const uitTabel = v.scores_uit === "samenvatting" ? `<p class="muted small">Dit verslag (${esc(v.datum || "?")}) vermeldt de niveaus enkel in de samenvattende tabel achteraan; de scores hieronder komen uit die tabel.</p>` : "";
    const oud = s.fromAanb ? `<div class="infobox">Dit verslag (${esc(v.datum || "?")}) heeft nog geen schaalscores. De inspectiescore is daarom afgeleid uit de aanbevelingen: ${T.borgen} keer <i>kwaliteit borgen</i> (telt als 3 op 4), ${T.kansen} keer <i>ontwikkelkansen benutten</i> (2 op 4) en ${T.tekorten} keer <i>tekorten wegwerken</i> (1 op 4), gemiddeld ${SV.fmt(s.inspMean, 1)}. Open de PDF voor de volledige tekst.</div>`
      : !s.hasRatings ? `<div class="infobox">Dit verslag (${esc(v.datum || "?")}) gebruikt het oude formaat zonder schaalscores. Open de PDF voor de volledige tekst. Een nieuwe doorlichting volgt normaal binnenkort; vraag ernaar ${BAO ? "bij de school" : "op de infodag"}.</div>` : "";

    // vergelijking met de andere scholen
    let dots = "";
    if (s.hasRatings) {
      const others = LJ.scholen.filter((x) => x.hasRatings);
      const X = (val) => ((val - 1) / 3) * 100;
      let lastGrp = "";
      dots = `<h3>Vergelijking met de andere scholen in deze lijst</h3>
        <div class="legend"><span><i style="background:var(--series-1);border-radius:50%"></i>${esc(s.naam)}</span><span><i style="background:var(--text-secondary);width:3px"></i>gemiddelde lijst</span><span><i style="background:var(--grid);width:18px;height:6px"></i>spreiding (min–max)</span></div>
        <div class="dotplot"><div class="dot-axis"><span></span><div>${[1, 2, 3, 4].map((l) => `<em style="left:${X(l)}%">${LV_SHORT[l]}</em>`).join("")}</div></div>
        ${ROWS.map((row) => {
          const val = critValues(s, row.sel);
          const vals = others.map((o) => critValues(o, row.sel)).filter((x) => x != null);
          const avg = mean(vals);
          const head = row.grp !== lastGrp ? `<div class="dot-grp">${esc(row.grp)}</div>` : "";
          lastGrp = row.grp;
          if (!vals.length) return head;
          const tipTxt = `<b>${esc(row.label)}</b><div class="row"><span>${esc(s.naam)}</span><span>${val == null ? "niet onderzocht" : fmt(val, 1)}</span></div><div class="row"><span>Gemiddelde (${vals.length} scholen)</span><span>${fmt(avg, 2)}</span></div>`;
          return `${head}<div class="dot-row" data-tip="${esc(tipTxt)}"><span class="dl">${esc(row.label)}</span><div class="dt">
            <div class="rng" style="left:${X(Math.min(...vals))}%;width:${X(Math.max(...vals)) - X(Math.min(...vals))}%"></div>
            <div class="avg" style="left:${X(avg)}%"></div>
            ${val != null ? `<div class="me" style="left:${X(val)}%"></div>` : `<div class="na">niet onderzocht</div>`}
          </div></div>`;
        }).join("")}</div>`;
    }

    // secties met tekst
    const bySect = new Map();
    (v.ratings || []).forEach((x) => { if (!bySect.has(x.sectie)) bySect.set(x.sectie, []); bySect.get(x.sectie).push(x); });
    const sects = [...bySect.entries()].map(([name, items], i) => {
      const isStem = SV.stemLike && SV.STEM_SECT.test(name);
      const mini = items.map((x) => `<span class="lv lv${x.score}" title="${esc(x.criterium)}: ${LV[x.score]}">${x.score}</span>`).join("");
      const body = items.map((x) => `<div class="crit"><div><span class="lv lv${x.score}">${LV_SHORT[x.score]}</span></div><div><b>${esc(x.criterium)}</b><p>${esc(x.tekst)}</p></div></div>`).join("");
      return `<details class="sect"${isStem || i === 0 ? " open" : ""}><summary><span class="t">${isStem ? "🔬 " : ""}${esc(name)}</span><span class="minis">${mini}</span></summary>${body}</details>`;
    }).join("");
    const inbr = v.inbreuken && v.inbreuken.length
      ? `<h3>Regelgeving: hier moet de school aan werken</h3><ul class="aanb">${v.inbreuken.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>`
      : s.hasRatings ? `<h3>Regelgeving</h3><p class="muted small">Geen inbreuken op de regelgeving vermeld.</p>` : "";
    const aanb = v.aanbevelingen && v.aanbevelingen.length ? `<h3>Aanbevelingen van de inspectie</h3><ul class="aanb">${v.aanbevelingen.map((a) => `<li>${esc(a)}</li>`).join("")}</ul>` : "";
    const extra = (s.extra_verslagen || []).map((e) => `<li><a href="${e.url}" target="_blank" rel="noopener">${esc(e.datum || e.schooljaar)} – ${esc(e.type)}</a> ${advBadge(e.advies)}</li>`).join("");
    const hist = (s.historiek || []).map((h) => `<li><a href="${h.url}" target="_blank" rel="noopener">${esc(h.schooljaar)} – ${esc(h.titel)}</a>${h.id === v.id ? " <b>(dit verslag)</b>" : ""}</li>`).join("");
    return `${meta}${advies}${oud}${uitTabel}
      <div class="links"><a class="bigbtn" href="${v.url}" target="_blank" rel="noopener">📄 Open het volledige verslag (PDF)</a></div>
      ${dots}
      ${sects ? `<h3>Beoordelingen per onderdeel</h3><p class="muted small">Klik een onderdeel open voor de tekst van de inspectie.${SV.stemLike ? " 🔬 = wiskunde, wetenschappen, techniek of STEM." : ""}</p>${sects}` : ""}
      ${inbr}${aanb}
      ${extra ? `<h3>Bijkomend verslag</h3><p class="muted small">Een ander deel van de school (bv. een andere vestiging of graad) werd in hetzelfde schooljaar apart doorgelicht. De ranking telt de scores van alle verslagen samen en gebruikt het strengste advies.</p><ul class="aanb">${extra}</ul>` : ""}
      ${hist ? `<details class="sect"><summary><span class="t">Alle verslagen van deze school (${s.historiek.length})</span></summary><ul class="aanb">${hist}</ul></details>` : ""}`;
  }

  // ---------- aanbod per campus
  function renderAanbod() {
    return `<div class="campus-grid">${s.campussen.map((c, i) => {
      const r = i === 0 ? s.r : SV.route(s, i);
      const groups = (c.groepen || []).length ? c.groepen.map((g) => {
        let dom = null;
        const rows = g.rijen.map((row) => {
          const head = row.domein && row.domein !== dom ? `<tr class="dom"><td colspan="${1 + g.kolommen.length}">${esc(row.domein)}</td></tr>` : "";
          dom = row.domein;
          const hl = relevant.has(row.richting) || (SV.stemLike && /^2A Stem/i.test(row.richting)) ? " hl" : "";
          return `${head}<tr class="${hl}"><td>${esc(row.richting)}</td>${row.waarden.map((x) => `<td class="c">${esc(x)}</td>`).join("")}</tr>`;
        }).join("");
        return `<table class="aanbod"><thead><tr><th>${esc(g.titel)}</th>${g.kolommen.map((k) => `<th class="c">${esc(k)}</th>`).join("")}</tr></thead><tbody>${rows}</tbody></table>`;
      }).join("") : `<p class="muted small">Geen opleidingen geregistreerd op deze vestiging.</p>`;
      return `<div class="campus">
        <div class="campus-h"><b>${esc(c.adres)}</b>${c.hoofd ? ' <span class="chip">hoofdcampus</span>' : ""}${c.partner ? ' <span class="chip">partnerschool (1ste graad)</span>' : ""}
          <div class="muted small">${r ? `${fmt(r.km, 1)} km fietsen · ±${r.minuten} min` : "route nog niet berekend"} · <a href="#route" data-ci="${i}" class="to-route">toon route</a></div></div>
        ${groups}</div>`;
    }).join("")}</div>`;
  }

  // ---------- route
  async function loadRoute() {
    const o = SV.origin();
    const ci = state.ci;
    if (verKm() != null) { renderRoute(); return; } // geen fietsroute van tientallen km vragen aan brouter.de
    let r = SV.route(s, ci);
    // meteen tonen wat er al is (de route zonder straatnamen komt van de overzichtspagina)
    state.route = r;
    const needNames = r && !(r.stappen || []).some((x) => x.naam) && (!r.namen_geprobeerd || Date.now() - (r._ts || 0) > 10 * 60 * 1000);
    state.loading = !r && !!o && SV.hasServer;
    state.namesLoading = !!needNames && SV.hasServer;
    renderRoute();
    if (!o || !SV.hasServer || (r && !needNames)) return;
    // route (opnieuw) halen met straatnamen; de route zelf staat al in de cache van de server
    let r2 = null;
    try { r2 = await SV.fetchRoute(s, ci, true); } catch (e) { console.warn(e); }
    if (state.ci !== ci) return; // intussen andere campus gekozen
    state.loading = false; state.namesLoading = false;
    state.route = r2 || r;
    state.failed = !state.route;
    renderRoute();
    const cs = document.getElementById("campusSel");
    if (cs) cs.value = state.ci;
  }

  function renderRoute() {
    const body = document.getElementById("routeBody");
    if (!body) return;
    const r = state.route;
    const c = s.campussen[state.ci];
    const o = SV.origin();
    if (verKm() != null) {
      body.innerHTML = `<p class="muted">Deze school ligt ${fmt(verKm(), 0)} km in vogelvlucht van ${esc(o.label)}, verder dan de ${SV.straalKm()} km van de ranking. Daarom wordt er geen ${BAO ? "route" : "fietsroute"} berekend.</p>`;
      return;
    }
    if (!r) {
      body.innerHTML = state.loading
        ? `<p class="muted">Route berekenen vanaf ${esc(o.label)}… (dit kan bij een drukke routeserver een minuut duren)</p>`
        : `<p class="muted">Geen route beschikbaar${SV.hasServer ? ". De routeserver antwoordde niet; herlaad de pagina om het opnieuw te proberen" : " (start de pagina via python launcher.py)"}.</p>`;
      return;
    }
    const q = SV.weights().q;
    const gevoel = SV.gevoelKm(r, q);
    const steps = r.stappen || [];
    let cum = 0;
    const rows = steps.map((st, i) => {
      const from = cum; cum += st.m;
      const catBar = SV.RCATS.filter((k) => st.cats && st.cats[k.key]).map((k) => `<div style="width:${(st.cats[k.key] / st.m) * 100}%;background:var(--r-${k.key})"></div>`).join("");
      const cat = RCATS.find((k) => k.key === st.cat);
      return `<tr data-i="${i}"><td class="c muted">${i + 1}</td><td>${st.naam ? esc(st.naam) : '<span class="muted">pad / straat zonder naam</span>'}</td>
        <td><div class="stackbar mini">${catBar}</div><span class="small">${esc(cat.label)}</span></td>
        <td class="c">${fmt(st.m)} m</td><td class="c muted">${fmt(from / 1000, 1)} km</td><td class="c">${st.kas ? fmt(st.kas) + " m" : ""}</td></tr>`;
    }).join("");
    const gmaps = `https://www.google.com/maps/dir/?api=1&origin=${o.lat},${o.lon}&destination=${c.lat},${c.lon}&travelmode=${BAO ? "walking" : "bicycling"}`;
    const bweb = `https://brouter.de/brouter-web/#map=14/${c.lat}/${c.lon}/standard&lonlats=${o.lon},${o.lat};${c.lon},${c.lat}&profile=trekking`;
    body.innerHTML = `
      <div class="kv kv6">
        <div><b>${fmt(r.km, 1)} km</b><span>afstand</span></div>
        ${BAO ? `<div><b>±${SV.minutenVoor(r.km)} min</b><span>te voet (${fmt(D.wandel_kmu, 1)} km/u) · fiets ±${r.minuten} min</span></div>` : `<div><b>±${r.minuten} min</b><span>aan ${D.fiets_kmu} km/u</span></div>`}
        <div><b>${fmt(gevoel, 1)} km</b><span>gevoelsafstand</span></div>
        <div><b>${fmt(r.aandeel.afgescheiden)} %</b><span>afgescheiden fietspad</span></div>
        <div><b>${r.verkeerslichten ?? "–"} · ${r.oversteken ?? "–"}</b><span>verkeerslichten · oversteekplaatsen</span></div>
        <div><b>${fmt(r.kasseien_m)} m</b><span>kasseien / onverhard</span></div>
      </div>
      ${r.via ? `<div class="infobox">↪ Deze route loopt via de doorsteek <b>${esc(r.via)}</b>. Zonder doorsteek is het ${fmt(r.direct_km, 1)} km.</div>` : ""}
      <div class="route-grid">
        <div>
          <div id="rmap"></div>
          <div class="legend route-legend">${RCATS.map((k) => `<span><i class="ln" style="background:var(--r-${k.key})"></i>${k.label}</span>`).join("")}<span><i class="ln dashed"></i>Kasseien / onverhard</span></div>
          <div class="links"><a href="${gmaps}" target="_blank" rel="noopener">Open in Google Maps</a><a href="${bweb}" target="_blank" rel="noopener">Open in BRouter-web</a></div>
        </div>
        <div>
          <h3>Routeprofiel: van vertrek tot school</h3>
          <div id="strip" class="strip"></div>
          <h3>Verdeling</h3>
          ${RCATS.map((k) => `<div class="distrow"><span><i class="sw" style="background:var(--r-${k.key})"></i>${k.label}</span><div class="distbar"><div style="width:${r.aandeel[k.key]}%;background:var(--r-${k.key})"></div></div><span class="c">${fmt(r.meter[k.key])} m</span></div>`).join("")}
        </div>
      </div>
      ${state.namesLoading ? `<h3>Routebeschrijving</h3><p class="muted small">Straatnamen worden opgehaald bij OpenStreetMap…</p>` : ""}
      ${steps.length && !state.namesLoading ? `<h3>Routebeschrijving</h3><p class="muted small">${steps.some((x) => x.naam) ? "Straatnamen uit OpenStreetMap (een fietspad langs een straat krijgt de naam van die straat). Klik een rij om in te zoomen." : "De straatnamen konden niet opgehaald worden (de OpenStreetMap-dienst is druk); herlaad de pagina over 10 minuten om het opnieuw te proberen. Het type weg per stuk klopt wel."}</p>
      <div class="steps-wrap"><table class="steps"><thead><tr><th class="c">#</th><th>Straat</th><th>Type</th><th class="c">Lengte</th><th class="c">Vanaf km</th><th class="c">Kasseien</th></tr></thead><tbody>${rows}</tbody></table></div>` : ""}`;
    drawRouteMap(r, c, o);
    drawStrip(r, steps);
    body.querySelectorAll("table.steps tr[data-i]").forEach((tr) => {
      tr.onclick = () => { const st = steps[+tr.dataset.i]; if (map && st.start) map.setView(st.start, 17); };
    });
  }

  function drawRouteMap(r, c, o) {
    if (map) { map.remove(); map = null; }
    map = L.map("rmap", { scrollWheelZoom: false });
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> · BRouter' }).addTo(map);
    r.lijnen.forEach((l) => {
      L.polyline(l.pts, { color: "#ffffff", weight: 9, opacity: 0.9, interactive: false }).addTo(map);
      const cat = RCATS.find((k) => k.key === l.cat);
      L.polyline(l.pts, { color: SV.css("--r-" + l.cat), weight: 6, opacity: 0.95 }).bindTooltip(`<b>${esc(cat.label)}</b><br>${fmt(l.m)} m`, { sticky: true }).addTo(map);
    });
    (r.kasseien_lijnen || []).forEach((pts) => L.polyline(pts, { color: "#191919", weight: 2, dashArray: "4 4", interactive: false }).addTo(map));
    L.marker([o.lat, o.lon], { icon: L.divIcon({ className: "", html: `<div class="home-pin">⌂ Vertrek</div>`, iconSize: [70, 20], iconAnchor: [35, 10] }) }).addTo(map).bindTooltip(esc(o.label));
    s.campussen.forEach((cc, i) => {
      L.marker([cc.lat, cc.lon], { icon: L.divIcon({ className: "", html: `<div class="school-pin${i === state.ci ? " sel" : ""}">${i + 1}</div>`, iconSize: [24, 24], iconAnchor: [12, 12] }), zIndexOffset: i === state.ci ? 900 : 0 })
        .addTo(map).bindTooltip(`${esc(cc.adres)}${cc.hoofd ? " (hoofdcampus)" : ""}`).on("click", () => { state.ci = i; loadRoute(); });
    });
    (r.stappen || []).forEach((st, i) => {
      if (!st.naam || st.m < 150 || !st.start) return;
      L.circleMarker(st.start, { radius: 4, color: "#191919", weight: 1, fillColor: "#ffffff", fillOpacity: 1 }).addTo(map).bindTooltip(`${i + 1}. ${esc(st.naam)} (${fmt(st.m)} m)`);
    });
    map.fitBounds(L.latLngBounds(r.lijnen.flatMap((l) => l.pts)).pad(0.12));
  }

  function drawStrip(r, steps) {
    const el = document.getElementById("strip");
    const W = 640, barY = 58, barH = 16;
    const tot = r.lijnen.reduce((a, l) => a + l.m, 0) || 1;
    const X = (m) => 10 + (m / tot) * (W - 20);
    let g = "", acc = 0;
    r.lijnen.forEach((l) => {
      const x0 = X(acc), x1 = X(acc + l.m);
      g += `<rect x="${x0}" y="${barY}" width="${Math.max(0.5, x1 - x0 - 0.6)}" height="${barH}" fill="var(--r-${l.cat})"><title>${esc(RCATS.find((k) => k.key === l.cat).label)} – ${fmt(l.m)} m</title></rect>`;
      acc += l.m;
    });
    // kasseien als streepjes onder de balk is niet beschikbaar per lijn; toon km-ticks
    for (let km = 0; km <= tot / 1000; km += 1) g += `<line x1="${X(km * 1000)}" x2="${X(km * 1000)}" y1="${barY + barH}" y2="${barY + barH + 5}" stroke="var(--axis)"/><text x="${X(km * 1000)}" y="${barY + barH + 17}" text-anchor="middle">${km}</text>`;
    g += `<text x="10" y="${barY + barH + 32}">vertrek</text><text x="${W - 10}" y="${barY + barH + 32}" text-anchor="end">school</text>`;
    // straatnamen boven de balk, in 3 rijen zonder overlap
    const rowsEnd = [-1e9, -1e9, -1e9];
    let c = 0;
    steps.forEach((st) => {
      const x0 = X(c); c += st.m;
      if (!st.naam || st.m < tot * 0.04) return;
      const label = st.naam.length > 24 ? st.naam.slice(0, 23) + "…" : st.naam;
      const w = label.length * 5.6;
      const ri = rowsEnd.findIndex((end) => x0 > end + 4);
      if (ri < 0) return;
      rowsEnd[ri] = x0 + w;
      const y = 14 + ri * 14;
      g += `<line x1="${x0}" x2="${x0}" y1="${y + 3}" y2="${barY}" stroke="var(--axis)" stroke-dasharray="2 2"/><text class="lbl" x="${x0 + 2}" y="${y}">${esc(label)}</text>`;
    });
    el.innerHTML = `<svg viewBox="0 0 ${W} ${barY + barH + 40}" role="img" aria-label="Routeprofiel">${g}</svg>`;
  }

  // ---------- init
  function onOrigin(kind) {
    if (kind === "routes" && updateScores()) return;
    if (kind !== "routes") SV.renderHeader(SV.lijstKey, onOrigin);
    if (!SV.updateGate()) return; // nog geen adres
    render();
    loadRoute();
  }
  document.addEventListener("click", (e) => {
    const ics = e.target.closest("[data-ics], [data-ics-alle]");
    if (ics) {
      const momenten = ics.hasAttribute("data-ics-alle") ? SV.komend(s) : [SV.momenten(s)[+ics.dataset.ics]];
      SV.downloadIcs(momenten.filter(Boolean).map((m) => ({ s, m })), ics.hasAttribute("data-ics-alle") ? `bezoekmomenten ${s.naam}` : `${momenten[0].soort} ${s.naam} ${momenten[0].datum}`);
      return;
    }
    const a = e.target.closest("a.to-route");
    if (a) { state.ci = +a.dataset.ci; showDeel("route"); loadRoute(); }
  });
  function loadFiche() {
    if (z) {
      ["verslag", "extra_verslagen", "historiek", "aanbod", "fiche"].forEach((k) => { if (z[k] !== undefined) s[k] = z[k]; });
      (z.campussen || []).forEach((c, i) => { if (s.campussen[i]) Object.assign(s.campussen[i], c); });
    } else {
      s.fiche = s.fiche || { website: s.website };
    }
    return Promise.resolve();
  }
  SV.needChoice = false; // de fiche toont altijd een school
  SV.renderHeader(SV.lijstKey, onOrigin);
  loadFiche().then(() => {
    if (SV.updateGate()) { render(); loadRoute(); }
    SV.ensureRoutes(onOrigin);
  });
  }
})();
