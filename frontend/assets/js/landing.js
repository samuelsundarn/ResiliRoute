(() => {
  const { $, $$, api, createMap, splitWords, smoothScroll, reveal, demoTrips, reduced, fmt } = RR;
  splitWords($("#heroTitle"));
  smoothScroll();
  reveal();
  addEventListener("scroll", () => {
    $(".nav").classList.toggle("scrolled", scrollY > 10);
    const r = $("#story").getBoundingClientRect();
    $(".nav").classList.toggle("dark", r.top < 60 && r.bottom > 60);
  }, { passive: true });

  let trips = demoTrips(), nodes = null;
  const heroMap = createMap($("#heroMap"), { landOpacity: 0.16, nodeFill: "#0D2AF2", nodeStroke: "#F4F6FF", labelColor: "#0A1A66", calmOpacity: 0.5, railColor: "#8C9BEA" });
  const storyMap = createMap($("#storyMap"), { landOpacity: 0.55, dot: 14, dotR: 2, nodeFill: "#fff", nodeStroke: "#070F35", labelColor: "#C3CBF2", calmOpacity: 0.5 });

  function stagger(svgSel) {
    const svg = $(svgSel); const dots = $$(".map-land circle", svg);
    const [dx, dy] = heroMap.proj(28.56, 77.1);
    dots.forEach((c) => { const d = Math.hypot(c.cx.baseVal.value - dx, c.cy.baseVal.value - dy); c.style.setProperty("--d", (0.25 + d / 900).toFixed(2) + "s"); });
  }
  stagger("#heroMap");

  function initMaps() {
    heroMap.setNodes(nodes); storyMap.setNodes(nodes);
    heroMap.setTrips(trips.map((t) => ({ ...t, status: "on_time" })));
    storyMap.setTrips(trips.map((t) => ({ ...t, status: "on_time" })));
    stagger("#heroMap");
    const [dx, dy] = heroMap.proj(28.56, 77.1);
    Object.values(heroMap.arcs()).forEach((a) => {
      a.el.style.opacity = 0;
      const b = a.el.getBBox(); const d = Math.hypot(b.x + b.width / 2 - dx, b.y + b.height / 2 - dy);
      a.el.style.transitionDelay = (1.1 + d / 700).toFixed(2) + "s";
    });
    requestAnimationFrame(() => requestAnimationFrame(() => {
      $(".hero-map").classList.add("ready");
      Object.values(heroMap.arcs()).forEach((a) => (a.el.style.opacity = 0.5));
    }));
    setTimeout(() => heroMap.animateMovers(26), 1200);
    storyMap.animateMovers(18);
    applyStep(0, true);
  }

  api("/api/state").then((s) => {
    nodes = s.nodes; trips = s.trips;
    const t = s.totals;
    $("#heroMeta").textContent = `Demo network: ${t.flights} flights, ${t.trains} trains, ${fmt(t.pax)} bookings and ${t.crews} crew rosters around Delhi.`;
    initMaps(); board(s.trips);
  }).catch(() => { initMaps(); board(null); });

  /* departures board in the hero */
  function board(list) {
    const el = $("#heroBoard");
    const rows = (list || []).filter((t) => t.orig === "DEL" && t.mode === "flight").sort((a, b) => a.dep - b.dep).slice(0, 12);
    if (!rows.length) { el.remove(); return; }
    let i = 0;
    const late = new Set([2, 5, 7, 9]);
    const render = () => {
      el.innerHTML = rows.slice(i, i + 4).concat(rows.slice(0, Math.max(0, i + 4 - rows.length))).map((t, k) => {
        const isLate = late.has((i + k) % rows.length) && i > 0;
        return `<div class="board-row"><b class="flip num">${t.label}</b><span class="flip">${t.dest}</span><span class="st ${isLate ? "late" : ""} flip">${isLate ? "Delayed" : t.dep_s}</span></div>`;
      }).join("");
      i = (i + 1) % rows.length;
    };
    render(); setInterval(render, 2600);
  }

  /* scroll story */
  const STEP = [
    { clock: "16:40", stats: [["54 dBZ", "radar reflectivity", "warn"], ["68 km/h", "gusts at the airfield", "warn"], ["95 min", "expected runway closure", "alert"]] },
    { clock: "16:41", stats: [["40", "trips disrupted", "alert"], ["4,588", "travellers affected", "alert"], ["88", "connections at risk", "warn"], ["15", "crews near duty limit", "warn"]] },
    { clock: "16:42", stats: [["3", "recovery plans", ""], ["94%", "protected same day (best plan)", "good"], ["82%", "confidence", "good"]] },
    { clock: "16:43", stats: [["1", "human decision", "good"], ["0", "actions taken before approval", ""]] },
    { clock: "16:44", stats: [["2,555", "messages sent", "good"], ["4", "languages", ""], ["36%", "self-served within 20 min", "good"]] },
    { clock: "17:30", stats: [["−45 min", "closure shortened", "good"], ["Auto", "re-plan triggered", ""]] },
  ];
  const inWindow = (t) => (t.orig === "DEL" || t.dest === "DEL") && t.mode === "flight" && ((t.dep >= 990 && t.dep <= 1240) || (t.arr >= 1010 && t.arr <= 1240));
  const hash = (s) => [...s].reduce((a, c) => (a * 31 + c.charCodeAt(0)) >>> 0, 7);
  function statusFor(t, step) {
    if (t.mode === "train") return step >= 2 && ["JP", "CDG"].includes(t.dest) && t.dep > 1020 ? "rail_shift" : "on_time";
    if (!inWindow(t)) return "on_time";
    if (step === 0) return "on_time";
    if (step >= 2 && t.orig === "DEL" && ["JAI", "IXC"].includes(t.dest)) return "rail_shift";
    if (step >= 2 && hash(t.id) % 11 === 0) return "consolidated";
    if (step >= 5 && hash(t.id) % 3 !== 0) return "on_time";
    return "delayed";
  }
  let current = -1;
  function applyStep(i, force) {
    if (i === current && !force) return;
    current = i;
    $$(".step").forEach((s) => s.classList.toggle("active", +s.dataset.step === i));
    const s = STEP[i];
    $("#hudClock").textContent = s.clock;
    $("#hudStats").innerHTML = s.stats.map(([b, l, c], k) => `<div class="hud-stat ${c}" style="--i:${k}"><b class="num">${b}</b><span>${l}</span></div>`).join("");
    storyMap.storm(i >= 0 && i < 5, i >= 1);
    storyMap.paint(trips.map((t) => ({ ...t, status: statusFor(t, i) })));
    if (i === 1) storyMap.highlight(trips.filter((t) => statusFor(t, 1) !== "on_time").map((t) => t.id));
    else storyMap.highlight([]);
    if (i === 3) storyMap.ripple("DEL", "#FFFFFF", 2);
    if (i === 4) { storyMap.ripple("DEL", "#D7F12C", 4); ["BOM", "BLR", "MAA", "HYD", "JAI", "CCU"].forEach((n, k) => setTimeout(() => storyMap.ripple(n, "#D7F12C", 1), 300 + k * 160)); }
  }
  const steps = $$(".step");
  function onScroll() {
    const mid = innerHeight * 0.55;
    let best = 0;
    steps.forEach((s, i) => { if (s.getBoundingClientRect().top < mid) best = i; });
    applyStep(best);
    const st = $("#story").getBoundingClientRect();
    const p = Math.min(1, Math.max(0, -st.top / (st.height - innerHeight)));
    $("#storyBar").style.width = (p * 100).toFixed(1) + "%";
    // relay line draws as the agents section scrolls in
    const r = $("#relay").getBoundingClientRect();
    const q = Math.min(1, Math.max(0, (innerHeight * 0.85 - r.top) / (innerHeight * 0.6)));
    $("#relayPath").style.setProperty("--off", (1000 * (1 - q)).toFixed(0));
    $$(".agent").forEach((a, k) => a.classList.toggle("lit", q > (k + 0.5) / 5));
  }
  addEventListener("scroll", onScroll, { passive: true });
  onScroll();
})();
