(() => {
  const { $, $$, api, el, esc, toast, fmt, countTo, createMap } = RR;
  const AG = {
    Supervisor: ["S", "#FFFFFF"], Sentinel: ["Se", "#FFB020"], Ripple: ["R", "#FF8C9A"], Pathfinder: ["P", "#D7F12C"],
    Fixer: ["F", "#7CE0C3"], Herald: ["H", "#8FA2FF"], Vision: ["V", "#F3A6FF"],
  };
  const STAGES = { detecting: 0, assessing: 1, planning: 2, awaiting_approval: 3, executing: 4, recovering: 5 };
  const LANG = { en: "English", hi: "हिन्दी", ta: "தமிழ்", te: "తెలుగు" };
  const CH = { whatsapp: "WhatsApp", sms: "SMS", app: "App push", email: "Email" };
  let S = null, tab = "trips", mapReady = false, weights = null, selfCount = 0, asking = false;
  const map = createMap($("#netMap"), { landOpacity: 0.5, dot: 14, dotR: 1.9, nodeFill: "#fff", nodeStroke: "#0C1748", labelColor: "#9AA6E0", calmOpacity: 0.38, railColor: "#7F8DD6",
    zoomable: true, onNode: (id) => openNode(id), onZoom: () => zoomUI(true) });
  let nodeOpen = null, disOpen = false;

  /* ------------------------------------------------------------ state */
  let pending = false;
  async function refresh() {
    if (pending) return; pending = true;
    try { S = await api("/api/state"); render(); } catch (e) { console.warn(e); }
    setTimeout(() => (pending = false), 120);
  }
  let rt;
  const refreshSoon = () => { clearTimeout(rt); rt = setTimeout(refresh, 150); };

  RR.stream((e) => {
    pill("#pillStream", "ok");
    if (e.type === "agent") addFeed(e, true);
    else if (e.type === "state") refreshSoon();
    else if (e.type === "telemetry") { renderGauges(e.weather); renderAssets(e.assets); }
    else if (e.type === "stage") { renderStepper(e.stage); if (S) { S.stage = e.stage; renderDecision(); } }
    else if (e.type === "selfservice") { selfCount = e.count; const n = $("#ssCount"); if (n) countTo(n, e.count, { dur: 600 }); if (e.item) addSS(e.item); }
    else if (e.type === "reset") { $("#feed").innerHTML = ""; mapReady = false; refreshSoon(); }
  });

  /* ------------------------------------------------------------ render */
  function render() {
    $("#simClock").textContent = S.now_s;
    $("#netId").textContent = S.seed && S.seed !== 42 ? `· network #${S.seed}` : "";
    renderPills(); renderStepper(S.stage); renderIncidents(); renderGauges(S.weather_sim); renderWxLive(); renderAssets(S.assets);
    renderMap(); renderCap(); renderDisruptions(); renderKpis(); renderData(); renderDecision();
    if (!$("#feed").children.length) { if (S.feed.length) S.feed.forEach((m) => addFeed(m, false)); else feedEmpty(); }
    Crowd.update(S.crowd.zones); renderAdvice();
  }

  function pill(sel, cls) { const p = $(sel); p.classList.remove("ok", "warn", "off"); p.classList.add(cls); }
  function renderPills() {
    const g = S.flags.gemini, w = S.flags.weather;
    const sw = $("#liveSw");
    sw.checked = !!S.flags.live; sw.disabled = !S.flags.has_keys;
    $("#liveSwT").textContent = !S.flags.has_keys ? "Demo mode (no keys)" : S.flags.live ? "Live AI" : "Demo mode";
    pill("#pillGemini", g === "live" ? "ok" : ["no-key", "offline", "demo"].includes(g) ? "off" : "warn");
    $("#pillGemini").title = g === "live" ? `Gemini live (${S.flags.gemini_model})` : g === "demo" ? "Demo mode: built-in explainer and parser" : g === "no-key" ? "No Gemini key: using the built-in explainer" : g === "offline" ? "Gemini: waiting for the first call" : `Gemini: ${g}. ${S.flags.gemini_error || ""}`;
    pill("#pillWeather", w === "live" ? "ok" : ["no-key", "demo", "simulated"].includes(w) ? "off" : "warn");
    $("#pillWeather").title = w === "live" ? "OpenWeatherMap live" : w === "demo" ? "Demo mode: simulated weather" : w === "no-key" ? "No weather key: simulated nowcast only" : `Weather: ${S.flags.weather_error || w}`;
  }
  function renderStepper(stage) {
    const i = STAGES[stage] ?? -1;
    $$("#stepper li").forEach((li, k) => { li.classList.toggle("done", k < i || (stage === "recovering" && k <= 5)); li.classList.toggle("now", k === i && stage !== "recovering"); });
  }
  function renderIncidents() {
    const ids = S.disruptions.map((d) => d.id);
    $$(".incident").forEach((b) => b.classList.toggle("fired", ids.includes(b.dataset.ev)));
  }
  function renderWxCities() {
    const c = S.city_weather || [];
    $("#wxCities").innerHTML = c.map((w) => `<div class="wx-city"><b>${esc(w.city)} now</b> ${w.temp}°C, ${esc(w.desc.toLowerCase())}, wind ${w.wind_kmh} km/h, visibility ${w.visibility_km} km<br><small>OpenWeatherMap, live · named in your report</small></div>`).join("");
  }
  function renderWxLive() {
    renderWxCities();
    const w = S.weather_live;
    $("#wxLive").innerHTML = w
      ? `<b>Delhi now</b> ${w.temp}°C, ${esc(w.desc.toLowerCase())}, wind ${w.wind_kmh} km/h, visibility ${w.visibility_km} km<br><small>OpenWeatherMap, live</small>`
      : `<b>Delhi now</b> live observation unavailable<br><small>${S.flags.weather === "no-key" ? "Add a free OpenWeatherMap key to show live conditions" : esc(S.flags.weather_error || "connecting")}. The nowcast below is simulated.</small>`;
  }
  function renderGauges(w) {
    if (!w) return;
    const g = [["Reflectivity", w.dbz, "dBZ", 60, 45], ["Gusts", w.gust, "km/h", 80, 55], ["Rain rate", w.rain, "mm/h", 50, 25], ["Lightning", w.lightning, "/10 min", 60, 20]];
    $("#gauges").innerHTML = g.map(([n, v, u, max, warn]) => {
      const c = v >= warn ? "var(--coral)" : v >= warn * 0.7 ? "var(--amber)" : "var(--blue)";
      return `<div class="gauge"><span>${n}</span><b class="num">${Math.round(v)}</b> <small>${u}</small><i style="--p:${Math.min(100, (v / max) * 100)}%;--c:${c}"></i></div>`;
    }).join("");
  }
  function renderAssets(list) {
    if (!list) return;
    const ul = $("#assets");
    if (ul.children.length !== list.length) ul.innerHTML = list.map((a) => `<li class="asset" data-a="${a.id}"><span class="an">${esc(a.name)}</span><span class="av"></span><span class="hb"></span></li>`).join("");
    list.forEach((a) => {
      const li = $(`[data-a="${a.id}"]`, ul); if (!li) return;
      li.classList.toggle("alarm", !!a.alarm); li.classList.toggle("mid", !a.alarm && a.health < 60);
      $(".av", li).textContent = `${a.value} ${a.unit}  ·  ${a.health}%`;
      li.style.setProperty("--h", a.health + "%");
      li.title = `${a.metric}: ${a.value} ${a.unit}`;
    });
  }

  let rip;
  function renderMap() {
    if (!mapReady) { map.setNodes(S.nodes); map.setTrips(S.trips); map.animateMovers(24); mapReady = true; }
    else map.paint(S.trips);
    if (nodeOpen) drawNode(nodeOpen, null, false);
    const ids = S.disruptions.map((d) => d.id);
    const stormOn = ids.includes("storm") && S.weather_sim.state !== "clearing";
    map.storm(stormOn || S.weather_sim.state === "severe", true);
    clearInterval(rip);
    const customs = S.disruptions.filter((d) => d.custom && d.node);
    if (ids.includes("ils") || ids.includes("signal") || customs.length) rip = setInterval(() => {
      if (ids.includes("ils")) map.ripple("DEL", "#FF5A6E", 1);
      if (ids.includes("signal")) map.ripple("JP", "#FFB020", 1);
      customs.forEach((d) => map.ripple(d.node, d.kind === "rail" ? "#FFB020" : "#FF5A6E", 1));
    }, 2600);
    $("#mapHint").style.opacity = S.stage === "monitoring" && !S.disruptions.length ? 1 : 0;
  }
  function renderCap() {
    const c = S.capacity; if (!c) return;
    const max = 6;
    const closed = c.filter((x) => x.cap === 0).length;
    $("#capChart").innerHTML = `<figcaption>Delhi runway slots per 15 min <span>${closed ? `closed ${closed * 15} min` : "normal"}</span></figcaption>
      <div class="cap-bars">${c.map((x) => `<div class="cap-b" title="${x.t}: ${x.cap} slots, ${x.demand} scheduled"><i class="${x.cap === 0 ? "zero" : x.cap < 4 ? "low" : ""}" style="--c:${(x.cap / max) * 100}%"></i><u style="--d:${Math.min(100, (x.demand / max) * 100)}%"></u></div>`).join("")}</div>
      <div class="cap-ax"><span>${c[0].t}</span><span>${c[Math.floor(c.length / 2)].t}</span><span>${c[c.length - 1].t}</span></div>
      <div class="cap-k"><span><i></i>Capacity</span><span><u></u>Scheduled movements</span></div>`;
  }
  function renderDisruptions() {
    const list = S.disruptions, show = disOpen ? list : list.slice(0, 2);
    $("#disruptions").innerHTML = show.map((d) => `<div class="dis ${d.severity === "HIGH" ? "" : "med"}" title="${esc(d.label)} ${d.from}–${d.to}"><b>${esc(d.label)}</b> ${d.from}–${d.to}</div>`).join("") +
      (list.length > 2 ? `<button class="dis-more" id="disMore">${disOpen ? "Show fewer" : `+${list.length - 2} more`}</button>` : "");
    const m = $("#disMore"); if (m) m.onclick = () => { disOpen = !disOpen; renderDisruptions(); };
  }

  /* map zoom: click a city to zoom in and see its trips and live weather */
  function zoomUI(on) {
    $(".map-panel").classList.toggle("zoom-on", on);
    $("#zoomOut").hidden = !on;
    if (!on) { $("#nodeCard").hidden = true; nodeOpen = null; map.highlight([]); }
  }
  $("#zoomOut").addEventListener("click", (e) => { e.stopPropagation(); map.reset(); zoomUI(false); });
  $("#mapFull").addEventListener("click", (e) => {
    e.stopPropagation();
    const on = !$(".map-panel").classList.contains("full");
    $(".map-panel").classList.toggle("full", on);
    $("#mapFull").textContent = on ? "Close" : "Expand"; $("#mapFull").setAttribute("aria-pressed", on);
  });
  addEventListener("keydown", (e) => { if (e.key === "Escape" && $(".map-panel").classList.contains("full")) $("#mapFull").click(); });
  async function openNode(id) {
    map.zoomNode(id, 3.2); zoomUI(true); nodeOpen = id;
    drawNode(id, null, true);
    let wx = null;
    try { wx = await api("/api/weather?code=" + id); } catch (e) {}
    if (nodeOpen === id) drawNode(id, wx && !wx.error ? wx : null, false);
  }
  function drawNode(id, wx, loading) {
    const n = S.nodes.find((x) => x.id === id); if (!n) return;
    const trips = S.trips.filter((t) => t.orig === id || t.dest === id).sort((a, b) => (a.orig === id ? a.dep : a.arr) - (b.orig === id ? b.dep : b.arr));
    const bad = trips.filter((t) => t.status !== "on_time").length;
    const dis = S.disruptions.filter((d) => d.node === id || (id === "DEL" && d.kind === "airport" && !d.custom));
    const wxHtml = wx ? `<div class="nc-wx"><b>${wx.temp}°C</b>${esc(wx.desc)}<br>Wind ${wx.wind_kmh} km/h · gusts ${wx.gust_kmh} km/h · visibility ${wx.visibility_km} km · humidity ${wx.humidity}%<br><small>OpenWeatherMap, live</small></div>`
      : `<div class="nc-wx">${loading ? "Fetching live weather…" : S.flags.live ? "Live weather unavailable for this city right now." : "Demo mode: live weather is off."}</div>`;
    $("#nodeCard").innerHTML = `<h3>${esc(n.name)} <small style="color:var(--muted);font:500 13px var(--body)">${id}</small></h3>
      <p class="sub">${n.kind === "station" ? "Rail station" : "Airport"}${dis.length ? " · " + dis.map((d) => esc(d.label)).join("; ") : ""}</p>${wxHtml}
      <div class="nc-stats"><div><b>${trips.length}</b><span>trips today</span></div><div><b style="color:${bad ? "#FF8C9A" : "#fff"}">${bad}</b><span>disrupted</span></div><div><b>${fmt(trips.reduce((a, t) => a + t.booked, 0))}</b><span>booked</span></div></div>
      <ul class="nc-list">${trips.slice(0, 40).map((t) => `<li><span>${t.mode === "train" ? "🚆 " : ""}${esc(t.label)} <small>${t.orig === id ? "to " + t.dest : "from " + t.orig}</small></span><small>${t.orig === id ? t.dep_s + (t.est_dep_s !== t.dep_s && t.est_dep_s !== "-" ? " → " + t.est_dep_s : "") : t.arr_s + (t.est_arr_s !== t.arr_s && t.est_arr_s !== "-" ? " → " + t.est_arr_s : "")}</small><span class="st ${t.status}">${t.status.replace("_", " ")}</span></li>`).join("") || "<li>No trips today</li>"}</ul>`;
    $("#nodeCard").hidden = false;
    const ids = trips.map((t) => t.id); map.highlight(ids);
  }
  function renderKpis() {
    const m = (S.approved && S.approved.metrics) || (S.impact && S.impact.metrics) || {};
    const wo = S.workorders.filter((w) => w.status !== "Completed").length;
    $$("#kpis .kpi").forEach((k) => {
      const b = $("b", k), key = b.dataset.k;
      const v = key === "wo" ? wo : m[key] || 0;
      if (+b.dataset.v !== v) { k.classList.remove("bump"); void k.offsetWidth; k.classList.add("bump"); }
      countTo(b, v);
      k.classList.toggle("hot", v > 0 && key !== "wo" && !S.approved);
    });
  }

  /* ------------------------------------------------------------ agent feed */
  function feedEmpty() { $("#feed").innerHTML = `<li class="feed-empty">Agents are watching the feeds. Trigger an event on the left and each agent will report here as it works.</li>`; }
  function addFeed(m, live) {
    const f = $("#feed"); const e = $(".feed-empty", f); if (e) e.remove();
    const [ab, col] = AG[m.agent] || ["?", "#fff"];
    const li = el("li", { class: "fi " + (m.level || "") },
      el("span", { class: "av", style: `background:${col}` }, ab),
      el("div", {}, el("div", { class: "meta", html: `<b>${esc(m.agent)}</b>${esc(m.t || "")}` }), el("p", {}, m.text)));
    f.append(li);
    while (f.children.length > 140) f.firstChild.remove();
    f.scrollTo({ top: f.scrollHeight, behavior: live ? "smooth" : "auto" });
    if (live && (m.level === "alert" && m.agent === "Sentinel")) toast("Disruption detected", m.text.slice(0, 120), "alert");
  }

  /* ------------------------------------------------------------ data tabs */
  $("#dtabs").addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    tab = b.dataset.t; $$("#dtabs button").forEach((x) => x.setAttribute("aria-selected", x === b)); renderData();
  });
  const tags = (p) => (p.tier === "Platinum" ? `<span class="tag plat">Platinum</span>` : p.tier === "Gold" ? `<span class="tag gold">Gold</span>` : "") + (p.need ? `<span class="tag need">${esc(p.need)}</span>` : "") + (p.conn ? `<span class="tag">Connecting</span>` : "");
  function renderData() {
    const b = $("#dbody");
    const imp = S.impact;
    if (tab === "trips") {
      const rows = [...S.trips].sort((a, c) => (a.status === "on_time") - (c.status === "on_time") || (c.delay || 0) - (a.delay || 0) || a.dep - c.dep);
      b.innerHTML = `<table class="t"><thead><tr><th>Trip</th><th>Route</th><th>Sched</th><th>Est.</th><th>Delay</th><th>Status</th><th>Load</th></tr></thead><tbody>${rows.map((t) =>
        `<tr><td>${t.mode === "train" ? "🚆 " : ""}${esc(t.label)}</td><td>${t.orig}→${t.dest}</td><td>${t.dep_s}</td><td>${t.est_dep_s}</td><td>${t.delay ? t.delay + "m" : t.status === "on_time" ? "–" : ""}</td><td><span class="st ${t.status}">${t.status.replace("_", " ")}</span></td><td>${Math.round((t.booked / t.cap) * 100)}%</td></tr>`).join("")}</tbody></table>`;
    } else if (tab === "priority") {
      b.innerHTML = !imp ? empty("Priority travellers appear here once Ripple has assessed an event.") :
        `<table class="t"><thead><tr><th>Traveller</th><th>PNR</th><th>Trip</th><th>Delay</th><th>Lang</th></tr></thead><tbody>${imp.priority.map((p) =>
          `<tr><td>${esc(p.name)} ${tags(p)}</td><td><a href="/traveller?pnr=${p.pnr}" target="_blank" rel="noopener">${p.pnr}</a></td><td>${esc(p.trip)} → ${p.dest}</td><td>${p.delay == null ? "cancelled" : p.delay + "m"}</td><td>${LANG[p.lang]}</td></tr>`).join("")}</tbody></table>
          <p class="empty">Showing ${imp.priority.length} of ${fmt(imp.priority_total)} priority travellers, special needs first.</p>`;
    } else if (tab === "crew") {
      b.innerHTML = !imp || !imp.crew.length ? empty("No crew duty-limit breaches.") :
        `<table class="t"><thead><tr><th>Crew</th><th>Commander</th><th>Trip</th><th>Over limit</th><th>Limit</th><th>Pax</th></tr></thead><tbody>${imp.crew.map((c) =>
          `<tr><td>${c.crew}</td><td>${esc(c.captain)}</td><td>${esc(c.trip)}</td><td style="color:#FF97A4">+${c.over} min</td><td>${Math.floor(c.limit / 60)}h${String(c.limit % 60).padStart(2, "0")}</td><td>${c.pax}</td></tr>`).join("")}</tbody></table>
          <p class="empty">Limits follow a simplified FDTL flight-duty-period model (13 h, minus 30 min per landing beyond two).</p>`;
    } else if (tab === "missed") {
      b.innerHTML = !imp || !imp.missed.length ? empty("No connections at risk.") :
        `<table class="t"><thead><tr><th>Traveller</th><th>PNR</th><th>Inbound</th><th>Onward</th><th>Short by</th></tr></thead><tbody>${imp.missed.map((m) =>
          `<tr><td>${esc(m.name)}</td><td><a href="/traveller?pnr=${m.pnr}" target="_blank" rel="noopener">${m.pnr}</a></td><td>${esc(m.from)}</td><td>${esc(m.to)} → ${m.dest}</td><td>${m.short > 0 ? m.short + " min" : "cancelled"}</td></tr>`).join("")}</tbody></table>`;
    } else if (tab === "wo") {
      b.innerHTML = !S.workorders.length ? empty("Fixer raises work orders automatically when an asset fails or needs inspection.") : S.workorders.map(woCard).join("");
    } else if (tab === "audit") {
      b.innerHTML = !S.audit.length ? empty("Every detection, approval, override and traveller choice is logged here.") :
        `<table class="t"><thead><tr><th>Sim</th><th>Wall</th><th>Who</th><th>What</th><th>Detail</th></tr></thead><tbody>${[...S.audit].reverse().map((a) =>
          `<tr><td>${a.t}</td><td>${a.wall}</td><td>${esc(a.actor)}</td><td>${esc(a.action)}</td><td>${esc(a.detail)}</td></tr>`).join("")}</tbody></table>`;
    }
  }
  const empty = (t) => `<p class="empty">${t}</p>`;
  function woCard(w) {
    const flow = ["Assigned", "En route", "In progress", "Testing", "Completed"];
    const st = w.status.startsWith("In progress") ? "In progress" : w.status;
    const p50 = Math.round((w.repair.p50 / w.repair.p90) * 100);
    return `<div class="wo"><div class="wo-h"><b>${w.id} · ${esc(w.title)}</b><span class="pri">${w.priority}</span></div>
      <p>${esc(w.diagnosis.diagnosis)} <span class="src ${w.source === "gemini" ? "g" : ""}">${w.source === "gemini" ? "Gemini diagnosis" : "Rule-based diagnosis"}</span></p>
      <p><b>First action:</b> ${esc(w.diagnosis.first_action)}<br><b>Team:</b> ${esc(w.skill)} · <b>Parts:</b> ${esc(w.parts.join(", "))}</p>
      <div class="win" title="Repair window"><div class="p90" style="width:100%"></div><div class="p50" style="width:${p50}%"></div><div class="prog" style="width:${w.progress}%"></div>
        <span style="left:8px">Start ${w.start_s}</span><span style="left:calc(${p50}% - 70px)">P50 ${w.p50_s}</span><span style="right:8px">P90 ${w.p90_s}</span></div>
      <div class="wo-steps">${flow.map((f) => `<span class="${flow.indexOf(f) <= flow.indexOf(st) ? "on" : ""}">${f}</span>`).join("")}</div>
      <div class="wo-foot"><span>Estimated from ${w.repair.k} similar past repairs (k-NN). ${esc(w.status)}</span>
      ${w.status !== "Completed" ? `<button class="btn btn-lime small" data-wo="${w.id}">${st === "Testing" || w.status.includes("delayed") ? "Mark repaired" : "Advance status"}</button>` : ""}</div></div>`;
  }
  $("#dbody").addEventListener("click", async (e) => {
    const b = e.target.closest("[data-wo]"); if (!b) return;
    b.disabled = true; await api(`/api/workorder/${b.dataset.wo}/advance`, {}); refreshSoon();
  });

  /* ------------------------------------------------------------ decision panel */
  function renderDecision() {
    const d = $("#decision"), st = S.stage;
    if (st === "monitoring" && !S.options.length) {
      d.dataset.work = "";
      d.innerHTML = `<div class="idle"><h2>All quiet at Delhi.</h2><p>${S.totals.flights} flights, ${S.totals.trains} trains, ${fmt(S.totals.pax)} bookings and ${S.totals.crews} crews are being watched. When something breaks, the recovery plan appears here for your approval.</p>
        <ol><li>Pick an event on the left.</li><li>Watch the agents assess and plan.</li><li>Approve a plan; travellers are told instantly.</li><li>Change the conditions to see it re-plan.</li></ol></div>`;
      return;
    }
    if (["detecting", "assessing", "planning"].includes(st) || (st === "executing" && !S.notifications.summary)) {
      if (d.dataset.work === st) return;  // keep the animation running between refreshes
      d.dataset.work = st;
      d.innerHTML = workingArt(st);
      return;
    }
    d.dataset.work = "";
    if (st === "awaiting_approval") return renderOptions(d);
    renderExecuted(d);
  }

  /* animated "agent at work" illustration */
  const WORK = {
    detecting: { agent: "Sentinel", col: "#FFB020", head: "Sentinel is confirming the disruption", chips: ["54 dBZ", "gusts 68 km/h", "RWY 29", "health 12%"],
      steps: ["Reading weather, status and asset feeds", "Checking thresholds", "Declaring the disruption"] },
    assessing: { agent: "Ripple", col: "#FF8C9A", head: "Ripple is simulating the cascade", chips: ["20k bookings", "slots / 15 min", "MCT 60", "FDTL", "rotations"],
      steps: ["Re-queuing runway slots", "Following aircraft rotations", "Checking connections and crew duty"] },
    planning: { agent: "Pathfinder", col: "#D7F12C", head: "Pathfinder is solving recovery options", chips: ["Option A", "Option B", "Option C", "seats", "₹ cost", "confidence"],
      steps: ["Building three strategies", "Rebooking priority travellers first", "Scoring and explaining trade-offs"] },
    executing: { agent: "Herald", col: "#8FA2FF", head: "Herald is notifying travellers", chips: ["WhatsApp", "SMS", "हिन्दी", "தமிழ்", "తెలుగు", "App push"],
      steps: ["Writing messages in each language", "Holding a seat for each traveller", "Sending to every channel"] },
  };
  function workingArt(st) {
    const w = WORK[st] || WORK.planning;
    const chips = w.chips.map((c, i) => `<span class="wchip" style="--i:${i};--x:${(i % 3) * 30 + 8}%">${esc(c)}</span>`).join("");
    return `<div class="work" style="--ac:${w.col}">
      <p class="d-kicker">Agents at work</p><p class="d-head">${w.head}…</p>
      <div class="work-stage">${chips}
        <svg class="bot" viewBox="0 0 320 230" aria-hidden="true">
          <ellipse cx="160" cy="214" rx="120" ry="10" fill="#050A26"/>
          <g class="bot-body">
            <line x1="160" y1="26" x2="160" y2="44" stroke="#9AA6E0" stroke-width="3"/>
            <circle class="antenna" cx="160" cy="22" r="7" fill="var(--ac)"/>
            <rect x="112" y="42" width="96" height="70" rx="22" fill="#E9EDFF"/>
            <rect x="124" y="56" width="72" height="40" rx="14" fill="#0C1748"/>
            <g class="eyes"><ellipse class="eye" cx="146" cy="76" rx="6" ry="7" fill="var(--ac)"/><ellipse class="eye" cx="174" cy="76" rx="6" ry="7" fill="var(--ac)"/></g>
            <rect x="128" y="112" width="64" height="44" rx="14" fill="#C9D2FF"/>
            <circle cx="160" cy="132" r="7" fill="var(--ac)" class="core"/>
          </g>
          <g class="arm arm-l"><path d="M130 128 Q102 150 112 168" stroke="#C9D2FF" stroke-width="10" fill="none" stroke-linecap="round"/></g>
          <g class="arm arm-r"><path d="M190 128 Q218 150 208 168" stroke="#C9D2FF" stroke-width="10" fill="none" stroke-linecap="round"/></g>
          <path d="M60 172 H260 L276 204 H44 Z" fill="#22307A"/>
          <g class="keys">${Array.from({ length: 12 }, (_, i) => `<rect class="key" style="--k:${i}" x="${70 + (i % 6) * 30}" y="${178 + Math.floor(i / 6) * 11}" width="24" height="7" rx="2" fill="#3A4AA8"/>`).join("")}</g>
          <g class="screen" transform="translate(222 40)">
            <rect width="88" height="70" rx="10" fill="#0C1748" stroke="var(--ac)" stroke-opacity=".5"/>
            ${[0, 1, 2, 3, 4].map((i) => `<rect class="sbar" style="--b:${i}" x="${10 + i * 15}" y="16" width="10" height="44" rx="2" fill="var(--ac)"/>`).join("")}
            <polyline class="sline" points="8,52 24,40 40,46 56,26 72,32 82,18" fill="none" stroke="#fff" stroke-width="2"/>
          </g>
          <g class="glass" transform="translate(28 46)"><circle r="20" fill="none" stroke="#E9EDFF" stroke-width="5"/><line x1="14" y1="14" x2="30" y2="30" stroke="#E9EDFF" stroke-width="6" stroke-linecap="round"/>
            <circle r="14" fill="var(--ac)" opacity=".15"/></g>
        </svg>
      </div>
      <ol class="work-steps">${w.steps.map((s, i) => `<li style="--i:${i}">${esc(s)}</li>`).join("")}</ol>
      <p class="work-agent"><span style="background:${w.col}">${(AG[w.agent] || ["?"])[0]}</span>${w.agent} is working. Follow each step live in Agent activity.</p></div>`;
  }

  function metricBest(key, lowGood) {
    const vals = S.options.map((o) => o.metrics[key]);
    return lowGood ? Math.min(...vals) : Math.max(...vals);
  }
  function renderOptions(d) {
    const ex = S.explanation || {};
    const rep = S.replan;
    const cur = S.approved;
    let html = "";
    if (rep) {
      html += `<div class="replan"><b>Conditions changed.</b> ${esc(rep.reason || "")}`;
      if (rep.delta) html += `<table>${rep.delta.map((x) => { const better = x.label.includes("Protected") ? x.new > x.old : x.new < x.old; const same = x.new === x.old;
        return `<tr><td>${x.label}</td><td>${x.old} → <b class="${same ? "" : better ? "down" : "up"}">${x.new}</b></td></tr>`; }).join("")}</table><p style="margin:8px 0 0;font-size:12.5px">Figures for your active Option ${rep.option} under the new conditions. Approve to update the plan.</p>`;
      html += `</div>`;
    }
    if (cur) html += `<p class="d-kicker">Active plan: Option ${cur.option}, ${esc(cur.name)}, approved ${cur.t} by ${esc(cur.controller)}</p>`;
    html += `<p class="d-kicker">Recommendation <span class="src ${ex.source === "gemini" ? "g" : ""}">${ex.source === "gemini" ? "Explained by Gemini" : "Built-in explainer"}</span></p>
      <p class="d-head">${esc(ex.headline || "")}</p><p class="d-rat">${esc(ex.rationale || "")}</p>
      <details class="weights" id="wts"><summary>Adjust what matters most</summary>${["cost", "delay", "protect", "crew"].map((k) => {
        const lab = { cost: "Cost", delay: "Flight delay", protect: "Passengers", crew: "Crew legality" }[k];
        const v = Math.round(((weights || S.weights)[k]) * 100);
        return `<div class="wrow"><span>${lab}</span><input type="range" min="0" max="100" value="${v}" data-w="${k}" aria-label="${lab} weight"><span class="num">${v}</span></div>`;
      }).join("")}</details><div class="opts" id="opts"></div>`;
    html += askBox();
    if (ex.risks) html += `<div class="risks"><b>Risks.</b> ${ex.risks.map(esc).join(" ")}${ex.watch ? `<br><b>Watching:</b> ${esc(ex.watch)}` : ""}</div>`;
    d.innerHTML = html;
    drawOptionCards();
    $$("#wts input").forEach((i) => i.addEventListener("input", onWeight));
    bindAsk();
  }
  function drawOptionCards() {
    const box = $("#opts"); if (!box) return;
    const rec = S.recommended;
    const sorted = [...S.options].sort((a, b) => (b.id === rec) - (a.id === rec) || b.score - a.score);
    const first = {}; $$(".opt", box).forEach((n) => (first[n.dataset.o] = n.getBoundingClientRect().top));
    box.innerHTML = sorted.map((o, i) => {
      const m = o.metrics, ex = (S.explanation && S.explanation.tradeoffs && S.explanation.tradeoffs[o.id]) || { pros: [], cons: [] };
      const cell = (k, label, val, low) => `<div class="m ${m[k] === metricBest(k, low) ? "best" : ""}"><b>${val}</b><span>${label}</span></div>`;
      const c = Math.round(o.confidence * 100);
      return `<article class="opt ${o.id === rec ? "rec" : ""}" data-o="${o.id}">
        <div class="opt-h"><span class="opt-id">${o.id}</span><span class="opt-n">${esc(o.name)}${o.id === rec ? "<small>Recommended</small>" : ""}</span>
          <svg class="cring" viewBox="0 0 56 56" aria-label="Confidence ${c}%"><circle class="bg" cx="28" cy="28" r="23"/><circle class="fg" cx="28" cy="28" r="23" pathLength="100" stroke-dasharray="${c} 100"/><text x="28" y="33" text-anchor="middle">${c}%</text></svg></div>
        <p class="opt-d">${esc(o.desc)}</p>
        <div class="mgrid">${cell("cost_lakh", "Cost", "₹" + m.cost_lakh + "L", true)}${cell("protected_pct", "Protected same day", m.protected_pct + "%", false)}${cell("missed_connections", "Missed connections", m.missed_connections, true)}
          ${cell("crew_unresolved", "Crew breaches left", m.crew_unresolved, true)}${cell("avg_delay", "Avg delay / traveller", m.avg_delay + "m", true)}${cell("flight_delay_min", "Flight delay (min)", fmt(m.flight_delay_min), true)}</div>
        <div class="pc"><div class="pro"><b>Gains</b><ul>${ex.pros.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div><div class="con"><b>Costs</b><ul>${ex.cons.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div></div>
        <details class="factors-mini"><summary>Why ${c}% confidence</summary><ul style="list-style:none;padding:0;margin:6px 0 0">${o.factors.map((f) => `<li><span>${esc(f.label)}</span><span class="num ${f.impact < 0 ? "up" : "down"}">${f.impact > 0 ? "+" : ""}${Math.round(f.impact * 100)}</span></li>`).join("")}</ul></details>
        <div class="opt-foot"><button class="btn ${o.id === rec ? "btn-lime" : "btn-ghost"} small" data-review="${o.id}">Review & approve</button></div></article>`;
    }).join("");
    // FLIP reorder animation
    $$(".opt", box).forEach((n) => {
      const f = first[n.dataset.o]; if (f == null) return;
      const dy = f - n.getBoundingClientRect().top; if (!dy) return;
      n.style.transition = "none"; n.style.transform = `translateY(${dy}px)`;
      requestAnimationFrame(() => { n.style.transition = ""; n.style.transform = ""; });
    });
  }
  let wt;
  function onWeight(e) {
    e.target.nextElementSibling.textContent = e.target.value;
    weights = {}; $$("#wts input").forEach((i) => (weights[i.dataset.w] = +i.value / 100));
    clearTimeout(wt);
    wt = setTimeout(async () => {
      const r = await api("/api/rank", weights);
      if (!r.recommended) return;
      S.recommended = r.recommended; S.options.forEach((o) => (o.score = r.scores[o.id]));
      drawOptionCards();
    }, 180);
  }
  $("#decision").addEventListener("click", (e) => { const b = e.target.closest("[data-review]"); if (b) openApprove(b.dataset.review); });

  function renderExecuted(d) {
    const a = S.approved, n = S.notifications.summary;
    if (!a) { d.innerHTML = ""; return; }
    const m = a.metrics;
    let html = `<div class="approved-card"><span class="k">Approved ${a.t} by ${esc(a.controller)}${a.override ? " (with override)" : ""}</span><h3>Option ${a.option}: ${esc(a.name)}</h3>
      <p>₹${m.cost_lakh}L, ${m.protected_pct}% protected same day, ${m.missed_connections} missed connections, ${m.by_rail} moved to rail. Confidence ${Math.round(a.confidence * 100)}%.${a.reason ? ` Reason: “${esc(a.reason)}”` : ""}</p></div>`;
    if (n) {
      const tot = n.total;
      const chs = Object.entries(n.by_channel).sort((x, y) => y[1] - x[1]);
      const lgs = Object.entries(n.by_lang).sort((x, y) => y[1] - x[1]);
      html += `<div class="herald"><h2>Travellers notified</h2>
        <div class="bigs"><div class="big"><b class="num" id="nTot">0</b><span>personalised messages</span></div><div class="big lime"><b class="num" id="ssCount">0</b><span>self-served so far</span></div></div>
        <div class="bars">${chs.map(([k, v]) => `<div class="bar"><span>${CH[k] || k}</span><i style="--w:${((v / tot) * 100).toFixed(1)}%"></i><span>${fmt(v)}</span></div>`).join("")}</div>
        <div class="bars">${lgs.map(([k, v]) => `<div class="bar"><span>${LANG[k]}</span><i style="--w:${((v / tot) * 100).toFixed(1)}%"></i><span>${fmt(v)}</span></div>`).join("")}</div>
        <div class="ss"><span>Latest self-service</span><ul id="ssList">${(S.selfservice.recent || []).slice(0, 3).map(ssItem).join("") || "<li>Choices from the app and kiosk appear here</li>"}</ul></div>
        <h2>What travellers received</h2><div class="msgs">${S.notifications.samples.map((s, i) =>
          `<div class="msg" style="--i:${i}"><div class="msg-h"><span>${esc(s.name)} · ${CH[s.channel] || s.channel} · ${LANG[s.lang]}${s.personalised ? ' · <span class="ai">Gemini-personalised</span>' : ""}</span><a href="/traveller?pnr=${s.pnr}" target="_blank" rel="noopener">Open as traveller</a></div>${esc(s.text)}</div>`).join("")}</div></div>`;
    }
    d.innerHTML = html;
    if (n) { countTo($("#nTot"), n.total, { dur: 1400 }); countTo($("#ssCount"), S.selfservice.count || selfCount, { dur: 900 }); }
  }
  const ssItem = (i) => `<li>${esc(i.name)} → ${esc(i.choice)} <small>(${esc(i.via)})</small></li>`;
  function addSS(item) { const ul = $("#ssList"); if (!ul) return; if (!(S.selfservice.recent || []).length && ul.children.length === 1 && !ul.querySelector("small")) ul.innerHTML = ""; ul.insertAdjacentHTML("afterbegin", ssItem(item)); while (ul.children.length > 3) ul.lastChild.remove(); toast("Traveller self-served", `${item.name}: ${item.choice} via ${item.via}`, "success", 3000); }

  /* ------------------------------------------------------------ ask the plan (what-if) */
  function askExamples() {
    const c = S.options.find((o) => o.id === "C") || S.options[0];
    const kept = c && c.actions.find((a) => a.kind === "rail" || a.kind === "cancel");
    const ex = [];
    if (kept) ex.push(`What if we keep ${kept.text.match(/RR \d+/)[0]} flying?`);
    ex.push(S.disruptions.some((d) => d.kind === "airport") ? "What if it lasts 1 hour longer?" : "What if the delay lasts 1 hour longer?");
    ex.push("Why not Option A?", "What if we use no standby crews?");
    return ex;
  }
  function askBox() {
    const w = S.whatif;
    let ans = "";
    if (asking) ans = `<p class="thinking">Pathfinder is re-running the simulation…</p>`;
    else if (w) {
      ans = `<div class="ans"><p class="q">“${esc(w.question)}” <span class="src ${w.source === "gemini" ? "g" : ""}">${w.source === "gemini" ? "Understood by Gemini" : "Rule parser"}</span></p><p class="a">${esc(w.answer)}</p>`;
      if (w.table) {
        ans += `<table>${w.table.map((r) => { const same = r.new === r.old; const good = r.low_good == null ? null : (r.new < r.old) === r.low_good;
          return `<tr><td>${esc(r.label)}</td><td>${r.old}</td><td><b class="${same || good == null ? "" : good ? "down" : "up"}">${r.new}</b></td></tr>`; }).join("")}</table>
          <p class="chg">Simulated change on Option ${w.base}: ${esc(w.changes.join("; "))}</p>`;
        if (w.adoptable) ans += `<div class="row"><span class="d-kicker">Like it? Add it to the plans.</span><button class="btn btn-lime small" id="adoptBtn">Add as Option D</button></div>`;
        else if (w.condition) ans += `<p class="d-kicker" style="margin-top:8px">This changes the conditions, not your actions, so it's a stress test rather than a plan.</p>`;
        else if (w.adopted) ans += `<p class="d-kicker" style="margin-top:8px">Added as Option D.</p>`;
      }
      ans += `</div>`;
    }
    return `<section class="ask" id="askBox"><h3>Ask Pathfinder</h3><p class="hint">Ask in plain words. Questions that change an action or a condition are re-simulated, not guessed.</p>
      <form id="askForm"><input id="askQ" autocomplete="off" placeholder="What if we keep RR 214 flying?" aria-label="Ask a what-if question"><button class="btn btn-lime small">Ask</button></form>
      <div class="ask-ex">${askExamples().map((q) => `<button type="button">${esc(q)}</button>`).join("")}</div>${ans}</section>`;
  }
  function bindAsk() {
    const f = $("#askForm"); if (!f) return;
    f.addEventListener("submit", (e) => { e.preventDefault(); const q = $("#askQ").value.trim(); if (q) ask(q); });
    $$(".ask-ex button").forEach((b) => b.addEventListener("click", () => ask(b.textContent)));
    const ad = $("#adoptBtn");
    if (ad) ad.addEventListener("click", async () => { ad.disabled = true; await api("/api/ask/adopt", {}); toast("Option D added", "Your variant is now ranked with the others.", "success"); });
  }
  function redrawAsk() { const box = $("#askBox"); if (!box) return; box.outerHTML = askBox(); bindAsk(); }
  async function ask(q) {
    asking = true; redrawAsk();
    try {
      const r = await api("/api/ask", { question: q, option: S.recommended });
      if (r.error) toast("Nothing to ask about yet", r.error, "warn"); else S.whatif = r;
    } finally { asking = false; redrawAsk(); const b = $("#askBox"); if (b) b.scrollIntoView({ behavior: "smooth", block: "nearest" }); }
  }

  /* ------------------------------------------------------------ approval dialog */
  const dlg = $("#approveDlg");
  let apOpt = null, base = null;
  function openApprove(id) {
    apOpt = S.options.find((o) => o.id === id); base = apOpt.metrics;
    $("#apKicker").textContent = id === S.recommended ? "Review the recommended plan" : "Review an alternative plan (override)";
    $("#apTitle").textContent = `Option ${id}: ${apOpt.name}`;
    $("#apActions").innerHTML = apOpt.actions.map((a) => `<li><label class="${a.locked ? "locked" : ""}"><input type="checkbox" checked ${a.locked ? "disabled" : ""} data-act="${a.id}"><span>${esc(a.text)}</span></label></li>`).join("");
    $("#apReason").value = "";
    drawApMetrics(base, apOpt.confidence);
    reasonHint();
    dlg.showModal();
  }
  function drawApMetrics(m, conf) {
    const d = (k, low, unit = "") => { const v = m[k], b = base[k]; if (v === b) return ""; const better = low ? v < b : v > b; return `<i class="${better ? "down" : "up"}" style="color:${better ? "#2E8B2E" : "#C2283C"}">${v > b ? "+" : ""}${Math.round((v - b) * 10) / 10}${unit}</i>`; };
    $("#apMetrics").innerHTML = [
      ["₹" + m.cost_lakh + "L", "Cost", d("cost_lakh", true)], [m.protected_pct + "%", "Protected", d("protected_pct", false)],
      [m.missed_connections, "Missed conn.", d("missed_connections", true)], [Math.round(conf * 100) + "%", "Confidence", ""],
    ].map(([v, l, dd]) => `<div class="ap-m"><b>${v}</b><span>${l}</span> ${dd}</div>`).join("");
  }
  const excluded = () => $$("#apActions input:not(:checked)").map((i) => i.dataset.act);
  function reasonHint() {
    const need = excluded().length || (apOpt && apOpt.id !== S.recommended);
    const h = $("#apReasonHint"); h.textContent = need ? "(required for an override)" : "(optional)"; h.classList.toggle("req", !!need);
    return need;
  }
  let pt;
  $("#apActions").addEventListener("change", (e) => {
    e.target.closest("label").classList.toggle("off", !e.target.checked);
    reasonHint();
    clearTimeout(pt);
    pt = setTimeout(async () => { const r = await api("/api/preview", { option: apOpt.id, excluded: excluded() }); if (r.metrics) drawApMetrics(r.metrics, r.confidence); }, 150);
  });
  // hold-to-approve
  const hold = $("#holdBtn"); let ht;
  const startHold = (e) => {
    if (e.type === "keydown" && !(e.key === "Enter" || e.key === " ")) return;
    if (e.type === "keydown") { e.preventDefault(); if (e.repeat) return; }
    if (reasonHint() && !$("#apReason").value.trim()) { $("#apReason").focus(); toast("Add a reason", "Overrides need a short reason for the audit trail.", "warn"); return; }
    hold.classList.add("holding"); ht = setTimeout(doApprove, 1000);
  };
  const endHold = () => { hold.classList.remove("holding"); clearTimeout(ht); };
  hold.addEventListener("pointerdown", startHold); hold.addEventListener("keydown", startHold);
  ["pointerup", "pointerleave", "keyup"].forEach((ev) => hold.addEventListener(ev, endHold));
  async function doApprove() {
    hold.classList.remove("holding");
    const r = await api("/api/approve", { option: apOpt.id, excluded: excluded(), reason: $("#apReason").value.trim(), controller: $("#apController").value.trim() || "Controller" });
    dlg.close();
    if (r.ok) toast(`Option ${apOpt.id} approved`, "Executing the plan and notifying travellers.", "success");
    else toast("Could not approve", r.msg, "warn");
  }

  /* ------------------------------------------------------------ simulator + views */
  $$("[data-ev]").forEach((b) => b.addEventListener("click", async () => {
    const r = await api("/api/scenario", { name: b.dataset.ev });
    if (!r.ok) toast("Already running", "That event is already active. Reset the demo to run it again.", "warn");
    else if (b.classList.contains("incident")) toast("Event injected", `${$("b", b).textContent}: watch Sentinel pick it up from the live feed.`, "info", 2800);
  }));
  $("#liveSw").addEventListener("change", async (e) => {
    const on = e.target.checked;
    await api("/api/live", { on });
    toast(on ? "Live AI on" : "Demo mode on", on ? "Using Gemini and live weather with your keys." : "No external calls: built-in explainer, parser and simulated weather.", "info", 2600);
    if (on) setTimeout(refreshSoon, 2500);
  });
  $("#customForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const t = $("#customText").value.trim();
    if (!t) { $("#customText").focus(); return; }
    $("#customBtn").disabled = true;
    await api("/api/custom", { text: t });
    toast("Report sent to Sentinel", "Turning your words into structured events, then simulating.", "info", 2600);
    setTimeout(() => ($("#customBtn").disabled = false), 1500);
  });
  $("#examples").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { $("#customText").value = b.textContent; $("#customText").focus(); } });
  $("#newDayBtn").addEventListener("click", async () => {
    const r = await api("/api/newday", {}); $("#feed").innerHTML = ""; weights = null; mapReady = false;
    toast("New day generated", `Network #${r.seed}: a fresh schedule, bookings and crew rosters.`, "info", 2600);
  });
  $("#resetBtn").addEventListener("click", async () => { await api("/api/reset", {}); $("#feed").innerHTML = ""; weights = null; toast("Demo reset", "All flights back on schedule.", "info", 2000); });
  $$(".map-tabs button").forEach((b) => b.addEventListener("click", () => {
    $$(".map-tabs button").forEach((x) => x.setAttribute("aria-selected", x === b));
    const cams = b.dataset.view === "cams";
    $("#viewMap").hidden = cams; $("#viewCams").hidden = !cams;
    $(".map-panel").classList.toggle("cams-on", cams);
    if (cams) { if (!$("#cams").children.length) Crowd.mount($("#cams"), S.crowd.zones); Crowd.start(); } else Crowd.stop();
  }));
  function renderAdvice() { $("#camAdvice").innerHTML = S.crowd.advice.map((a) => `<li>${esc(a)}</li>`).join(""); }

  /* ------------------------------------------------------------ vision (webcam / upload -> Gemini) */
  async function analyse(dataUrl) {
    $("#visionOut").innerHTML = "Vision agent is looking…";
    const r = await api("/api/vision", { image: dataUrl, zone: "Live camera" });
    if (r.source === "gemini-vision") {
      $("#visionOut").innerHTML = `<b>${r.people} people, ${esc(r.density)} density</b>, queue ~${r.queue_minutes} min.<br>${esc(r.observation || "")}<br><b>Do:</b> ${esc(r.recommendation || "")}`;
    } else {
      const est = await localEstimate(dataUrl);
      $("#visionOut").innerHTML = `Gemini Vision isn't available (${S.flags.gemini === "no-key" ? "no API key" : "offline"}). Local estimate from image texture: <b>${est}</b> activity level. Add a Gemini key for real people counting.`;
    }
  }
  function localEstimate(url) {
    return new Promise((res) => { const img = new Image(); img.onload = () => {
      const c = document.createElement("canvas"); c.width = 64; c.height = 48; const x = c.getContext("2d"); x.drawImage(img, 0, 0, 64, 48);
      const d = x.getImageData(0, 0, 64, 48).data; let e = 0; for (let i = 4; i < d.length; i += 4) e += Math.abs(d[i] - d[i - 4]);
      const v = e / (64 * 48); res(v > 28 ? "high" : v > 16 ? "moderate" : "low"); }; img.src = url; });
  }
  $("#camBtn").addEventListener("click", async () => {
    const v = $("#camVideo");
    try {
      const st = await navigator.mediaDevices.getUserMedia({ video: { width: 960 } });
      v.srcObject = st; v.hidden = false; await v.play();
      setTimeout(() => {
        const c = document.createElement("canvas"); c.width = v.videoWidth; c.height = v.videoHeight; c.getContext("2d").drawImage(v, 0, 0);
        st.getTracks().forEach((t) => t.stop()); v.hidden = true;
        analyse(c.toDataURL("image/jpeg", 0.8));
      }, 1400);
    } catch (e) { toast("Camera unavailable", "Allow camera access, or upload a photo instead.", "warn"); }
  });
  $("#camFile").addEventListener("change", (e) => {
    const f = e.target.files[0]; if (!f) return;
    const r = new FileReader(); r.onload = () => {
      const img = new Image(); img.onload = () => { const s = Math.min(1, 1024 / img.width); const c = document.createElement("canvas"); c.width = img.width * s; c.height = img.height * s; c.getContext("2d").drawImage(img, 0, 0, c.width, c.height); analyse(c.toDataURL("image/jpeg", 0.85)); };
      img.src = r.result; }; r.readAsDataURL(f);
  });

  api("/api/health").then((h) => { $("#brand").title = "ResiliRoute build " + h.build; }).catch(() => {});
  refresh();
})();
