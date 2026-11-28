/* ResiliRoute shared runtime: API, live stream, motion utilities and the India network map. */
const RR = (() => {
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;

  async function api(path, body) {
    const opt = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
    const r = await fetch(path, opt);
    return r.json();
  }

  function stream(onEvent) {
    let es;
    const open = () => {
      es = new EventSource("/api/stream");
      es.onmessage = (m) => { try { onEvent(JSON.parse(m.data)); } catch (e) { console.warn(e); } };
      es.onerror = () => { es.close(); setTimeout(open, 1500); };
    };
    open();
  }

  function el(tag, attrs = {}, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (k === "class") n.className = v;
      else if (k === "html") n.innerHTML = v;
      else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
      else if (v !== false && v != null) n.setAttribute(k, v);
    }
    for (const k of kids.flat()) if (k != null) n.append(k.nodeType ? k : document.createTextNode(k));
    return n;
  }
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  function toast(title, text = "", level = "info", ms = 4200) {
    let box = $(".toasts");
    if (!box) { box = el("div", { class: "toasts", role: "status", "aria-live": "polite" }); document.body.append(box); }
    const t = el("div", { class: "toast" }, el("span", { class: "dot " + level }), el("div", {}, el("b", {}, title), text));
    box.append(t);
    setTimeout(() => { t.classList.add("out"); setTimeout(() => t.remove(), 400); }, ms);
  }

  const fmt = (n) => (n == null ? "–" : Number(n).toLocaleString("en-IN"));
  function countTo(node, to, { dur = 900, dec = 0, prefix = "", suffix = "" } = {}) {
    const from = parseFloat(node.dataset.v || "0");
    node.dataset.v = to;
    if (reduced || from === to) { node.textContent = prefix + (dec ? Number(to).toFixed(dec) : fmt(Math.round(to))) + suffix; return; }
    const t0 = performance.now();
    const step = (t) => {
      const p = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - p, 4);
      const v = from + (to - from) * e;
      node.textContent = prefix + (dec ? v.toFixed(dec) : fmt(Math.round(v))) + suffix;
      if (p < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }

  /* Smooth inertial scrolling (Lenis-style, keeps native scroll so sticky + anchors work) */
  function smoothScroll() {
    if (reduced || matchMedia("(pointer: coarse)").matches) return;
    let target = scrollY, current = scrollY, running = false;
    const max = () => document.documentElement.scrollHeight - innerHeight;
    addEventListener("wheel", (e) => {
      if (e.ctrlKey || e.defaultPrevented) return;
      let n = e.target; while (n && n !== document.body) { if (n.dataset && n.dataset.nativeScroll !== undefined) return; n = n.parentNode; }
      e.preventDefault();
      target = Math.max(0, Math.min(max(), target + e.deltaY * (e.deltaMode === 1 ? 32 : 1)));
      if (!running) { running = true; current = scrollY; requestAnimationFrame(loop); }
    }, { passive: false });
    addEventListener("scroll", () => { if (!running) { target = current = scrollY; } }, { passive: true });
    function loop() {
      current += (target - current) * 0.09;
      if (Math.abs(target - current) < 0.4) { current = target; running = false; }
      scrollTo(0, current);
      if (running) requestAnimationFrame(loop);
    }
    $$('a[href^="#"]').forEach((a) => a.addEventListener("click", (e) => {
      const t = $(a.getAttribute("href")); if (!t) return;
      e.preventDefault(); target = Math.min(max(), t.getBoundingClientRect().top + scrollY - 20);
      if (!running) { running = true; current = scrollY; requestAnimationFrame(loop); }
    }));
  }

  function reveal(root = document) {
    const io = new IntersectionObserver((es) => es.forEach((e) => {
      if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); }
    }), { threshold: 0.18, rootMargin: "0px 0px -6% 0px" });
    $$("[data-reveal]", root).forEach((n) => io.observe(n));
  }

  function splitWords(node) {
    const words = node.textContent.trim().split(/\s+/);
    node.innerHTML = words.map((w, i) => `<span class="w"><span style="--i:${i}">${esc(w)}</span></span>`).join(" ");
  }

  /* ---------------------------------------------------------------- India network map */
  const INDIA = [[68.2,23.7],[68.8,22.3],[70.0,20.9],[72.6,21.1],[72.8,19.0],[73.4,16.5],[74.0,14.8],[74.8,12.9],[75.8,11.0],[76.3,9.5],[77.5,8.1],[78.2,8.9],[79.3,10.3],[79.9,11.5],[80.3,13.1],[80.1,15.2],[81.3,16.3],[82.3,17.0],[83.3,17.7],[84.8,19.2],[86.4,20.0],[87.0,21.5],[88.2,21.7],[89.0,21.9],[88.8,23.5],[88.6,24.3],[88.1,24.7],[88.4,26.2],[89.8,26.0],[92.2,25.2],[92.4,24.0],[93.4,23.0],[94.2,23.9],[95.1,26.3],[96.9,27.4],[95.9,28.6],[94.2,29.1],[92.3,27.8],[91.6,27.0],[89.8,26.9],[88.9,27.3],[88.2,27.9],[88.1,26.6],[86.0,26.5],[84.1,27.3],[82.4,27.6],[80.9,28.6],[80.1,28.9],[79.0,30.1],[78.5,31.3],[79.3,32.5],[78.5,34.6],[77.0,35.6],[75.0,36.0],[73.9,34.7],[74.2,33.4],[74.6,32.5],[75.3,32.2],[74.5,31.0],[73.8,30.1],[73.2,29.0],[71.9,27.9],[70.4,27.8],[69.6,27.0],[70.2,25.8],[71.0,24.6],[69.3,24.3]];
  const LON0 = 67.5, LAT0 = 37, K = 33, CX = Math.cos(22 * Math.PI / 180);
  const proj = (lat, lon) => [(lon - LON0) * K * CX, (LAT0 - lat) * K];
  const inPoly = (x, y, poly) => {
    let c = false;
    for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
      const [xi, yi] = poly[i], [xj, yj] = poly[j];
      if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) c = !c;
    }
    return c;
  };
  const NS = "http://www.w3.org/2000/svg";
  const sv = (tag, attrs = {}) => { const n = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v); return n; };

  const DEFAULT_NODES = [
    ["DEL", 28.5562, 77.1, "airport", "Delhi"], ["BOM", 19.0896, 72.8656, "airport", "Mumbai"], ["BLR", 13.1986, 77.7066, "airport", "Bengaluru"],
    ["MAA", 12.9941, 80.1709, "airport", "Chennai"], ["HYD", 17.2403, 78.4294, "airport", "Hyderabad"], ["CCU", 22.6547, 88.4467, "airport", "Kolkata"],
    ["JAI", 26.8242, 75.8122, "airport", "Jaipur"], ["LKO", 26.7606, 80.8893, "airport", "Lucknow"], ["AMD", 23.0772, 72.6347, "airport", "Ahmedabad"],
    ["PNQ", 18.5822, 73.9197, "airport", "Pune"], ["GOI", 15.3808, 73.8314, "airport", "Goa"], ["COK", 10.152, 76.4019, "airport", "Kochi"],
    ["IXC", 30.6735, 76.7885, "airport", "Chandigarh"], ["ATQ", 31.7096, 74.7973, "airport", "Amritsar"], ["VNS", 25.4524, 82.8593, "airport", "Varanasi"],
    ["NDLS", 28.643, 77.2194, "station", "New Delhi Rly"], ["JP", 26.9196, 75.7878, "station", "Jaipur Jn"], ["AGC", 27.159, 77.9902, "station", "Agra Cantt"],
    ["LJN", 26.8317, 80.9157, "station", "Lucknow Jn"], ["CDG", 30.7046, 76.8213, "station", "Chandigarh Rly"], ["CNB", 26.4542, 80.3511, "station", "Kanpur"],
  ].map(([id, lat, lon, kind, name]) => ({ id, lat, lon, kind, name }));

  const STATUS_COLOR = { on_time: "#5E78FF", delayed: "#FFB020", cancelled: "#FF5A6E", consolidated: "#FF5A6E", rail_shift: "#D7F12C", recovered: "#D7F12C" };

  function createMap(svg, opts = {}) {
    const W = 30 * K * CX, H = 31 * K;
    const home = [-10, -10, W + 20, H + 20];
    let vb = home.slice(), zoomed = false, vbRaf;
    svg.setAttribute("viewBox", home.join(" "));
    svg.classList.add("map-svg");
    svg.innerHTML = "";
    const defs = sv("defs");
    defs.innerHTML = `
      <radialGradient id="stormGrad"><stop offset="0" stop-color="#FF5A6E" stop-opacity=".55"/><stop offset=".45" stop-color="#FFB020" stop-opacity=".25"/><stop offset="1" stop-color="#FFB020" stop-opacity="0"/></radialGradient>
      <radialGradient id="hubGlow"><stop offset="0" stop-color="#D7F12C" stop-opacity=".5"/><stop offset="1" stop-color="#D7F12C" stop-opacity="0"/></radialGradient>
      <filter id="soft" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="3"/></filter>`;
    svg.append(defs);
    const land = sv("g", { class: "map-land", fill: opts.landColor || "currentColor", opacity: opts.landOpacity ?? 0.22 });
    const polyXY = INDIA.map(([lo, la]) => proj(la, lo));
    const step = opts.dot || 15;
    for (let y = 0; y < H; y += step) for (let x = (y / step) % 2 ? step / 2 : 0; x < W; x += step) {
      if (inPoly(x, y, polyXY)) land.append(sv("circle", { cx: x.toFixed(1), cy: y.toFixed(1), r: opts.dotR || 2.1 }));
    }
    svg.append(land);
    const gStorm = sv("g", { class: "storm-cell", opacity: 0 });
    const [dx, dy] = proj(28.56, 77.1);
    gStorm.innerHTML = `<circle r="150" fill="url(#stormGrad)"/>
      <g class="ring"><circle r="92" fill="none" stroke="#FF5A6E" stroke-opacity=".55" stroke-width="2" stroke-dasharray="6 14"/></g>
      <g class="ring"><circle r="60" fill="none" stroke="#FFB020" stroke-opacity=".7" stroke-width="2" stroke-dasharray="20 10"/></g>`;
    const gArcs = sv("g", { class: "arcs" });
    const gRail = sv("g", { class: "rails" });
    const gMovers = sv("g", { class: "movers" });
    const gNodes = sv("g", { class: "nodes" });
    const gFx = sv("g", { class: "fx" });
    svg.append(gStorm, gRail, gArcs, gMovers, gNodes, gFx);
    let nodes = {}, arcs = {}, movers = [];

    function setNodes(list) {
      gNodes.innerHTML = ""; nodes = {};
      (list && list.length ? list : DEFAULT_NODES).forEach((n) => {
        const [x, y] = proj(n.lat, n.lon);
        nodes[n.id] = { ...n, x, y };
        const g = sv("g", { transform: `translate(${x.toFixed(1)},${y.toFixed(1)})`, "data-node": n.id });
        if (n.id === "DEL") {
          g.append(sv("circle", { r: 40, fill: "url(#hubGlow)" }));
          g.append(sv("circle", { r: 7, fill: "none", stroke: "#D7F12C", "stroke-width": 2, class: "pulse" }));
        }
        if (n.kind === "station") g.append(sv("rect", { x: -4, y: -4, width: 8, height: 8, rx: 2, fill: opts.stationFill || "#D7F12C", stroke: opts.nodeStroke || "#070F35", "stroke-width": 2 }));
        else g.append(sv("circle", { r: n.id === "DEL" ? 7 : 5, fill: opts.nodeFill || "#fff", stroke: opts.nodeStroke || "#070F35", "stroke-width": 2 }));
        if (opts.onNode) {
          g.style.cursor = "pointer";
          const hit = sv("circle", { r: 16, fill: "transparent" });
          hit.addEventListener("click", (e) => { e.stopPropagation(); opts.onNode(n.id); });
          g.append(hit);
        }
        const skipLabel = !zoomed && ["NDLS", "AGC", "CNB", "LJN", "CDG", "JP"].includes(n.id);
        if (opts.labels !== false && !skipLabel) {
          const t = sv("text", { class: "node-label", x: n.id === "DEL" ? 14 : 9, y: n.id === "DEL" ? -10 : 4, fill: opts.labelColor || "currentColor" });
          t.textContent = n.id; g.append(t);
        }
        gNodes.append(g);
      });
      const [sx, sy] = proj(28.56, 77.1);
      gStorm.setAttribute("transform", `translate(${sx - 190},${sy + 30})`);
    }
    function pathFor(a, b, bend = 0.18) {
      const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2, dx = b.x - a.x, dy = b.y - a.y;
      const cx = mx - dy * bend, cy = my + dx * bend;
      return `M${a.x.toFixed(1)},${a.y.toFixed(1)} Q${cx.toFixed(1)},${cy.toFixed(1)} ${b.x.toFixed(1)},${b.y.toFixed(1)}`;
    }
    function setTrips(trips) {
      gArcs.innerHTML = ""; gRail.innerHTML = ""; arcs = {};
      const seen = {};
      trips.forEach((t) => {
        const a = nodes[t.orig], b = nodes[t.dest];
        if (!a || !b) return;
        const key = t.orig + t.dest; seen[key] = (seen[key] || 0) + 1;
        const bend = t.mode === "train" ? 0.02 + seen[key] * 0.015 : 0.12 + seen[key] * 0.035;
        const p = sv("path", { d: pathFor(a, b, bend), class: "arc", "data-trip": t.id, "stroke-width": t.mode === "train" ? 2 : 1.4 });
        (t.mode === "train" ? gRail : gArcs).append(p);
        arcs[t.id] = { el: p, trip: t };
      });
      paint(trips);
    }
    function paint(trips) {
      trips.forEach((t) => {
        const a = arcs[t.id]; if (!a) return;
        a.trip = t;
        const c = STATUS_COLOR[t.status] || STATUS_COLOR.on_time;
        a.el.setAttribute("stroke", t.mode === "train" && t.status === "on_time" ? (opts.railColor || "#9BA8E8") : c);
        const bad = t.status !== "on_time";
        a.el.style.opacity = bad ? 0.95 : (t.mode === "train" ? 0.5 : opts.calmOpacity ?? 0.42);
        a.el.setAttribute("stroke-width", bad ? (t.mode === "train" ? 2.6 : 2.2) : (t.mode === "train" ? 2 : 1.3));
        a.el.classList.toggle("flow", t.mode === "train" || t.status === "rail_shift");
        a.el.setAttribute("stroke-dasharray", t.status === "cancelled" || t.status === "consolidated" ? "4 6" : "");
        if (t.mode === "train" || t.status === "rail_shift") a.el.removeAttribute("stroke-dasharray");
      });
    }
    function storm(on, near = true) {
      const [sx, sy] = proj(28.56, 77.1);
      gStorm.setAttribute("opacity", on ? 1 : 0);
      gStorm.setAttribute("transform", on && near ? `translate(${sx},${sy})` : `translate(${sx - 190},${sy + 30})`);
    }
    function ripple(id, color = "#D7F12C", n = 3) {
      const nd = nodes[id]; if (!nd || reduced) return;
      for (let i = 0; i < n; i++) {
        const c = sv("circle", { cx: nd.x, cy: nd.y, r: 6, fill: "none", stroke: color, "stroke-width": 2 });
        c.style.transition = "r 1.6s cubic-bezier(.2,.8,.2,1), opacity 1.6s";
        gFx.append(c);
        setTimeout(() => { c.setAttribute("r", 120); c.style.opacity = 0; }, 30 + i * 280);
        setTimeout(() => c.remove(), 2000 + i * 280);
      }
    }
    // moving aircraft dots along active arcs
    let raf;
    function animateMovers(count = 22) {
      cancelAnimationFrame(raf); gMovers.innerHTML = ""; movers = [];
      const ids = Object.keys(arcs).filter((k) => arcs[k].trip.mode === "flight");
      for (let i = 0; i < Math.min(count, ids.length); i++) {
        const id = ids[Math.floor((i / count) * ids.length)];
        const c = sv("circle", { r: 2.6, fill: "#fff" });
        gMovers.append(c);
        movers.push({ id, c, t: Math.random(), v: 0.0009 + Math.random() * 0.0012 });
      }
      if (reduced) return;
      const tick = () => {
        movers.forEach((m) => {
          const a = arcs[m.id]; if (!a) return;
          const st = a.trip.status;
          if (st === "cancelled" || st === "consolidated" || st === "rail_shift") { m.c.setAttribute("opacity", 0); return; }
          const slow = st === "delayed" ? 0.25 : 1;
          m.t = (m.t + m.v * slow) % 1;
          const L = a.el.getTotalLength(); const p = a.el.getPointAtLength(m.t * L);
          m.c.setAttribute("cx", p.x); m.c.setAttribute("cy", p.y);
          m.c.setAttribute("fill", st === "delayed" ? "#FFB020" : "#fff");
          m.c.setAttribute("opacity", Math.sin(m.t * Math.PI));
        });
        raf = requestAnimationFrame(tick);
      };
      raf = requestAnimationFrame(tick);
    }
    function highlight(ids) {
      const set = new Set(ids || []);
      Object.entries(arcs).forEach(([id, a]) => a.el.classList.toggle("dim", set.size > 0 && !set.has(id)));
    }
    /* zoom: animate the viewBox towards a point */
    function animateVB(to, dur = 650) {
      cancelAnimationFrame(vbRaf);
      const from = vb.slice(), t0 = performance.now();
      const step = (t) => {
        const p = reduced ? 1 : Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - p, 3);
        vb = from.map((v, i) => v + (to[i] - v) * e);
        svg.setAttribute("viewBox", vb.map((v) => v.toFixed(1)).join(" "));
        if (p < 1) vbRaf = requestAnimationFrame(step);
      };
      vbRaf = requestAnimationFrame(step);
    }
    function zoomTo(x, y, scale = 3) {
      const w = home[2] / scale, h = home[3] / scale;
      zoomed = true;
      svg.classList.add("zoomed");
      svg.style.setProperty("--z", scale);
      animateVB([x - w / 2, y - h / 2, w, h]);
    }
    function zoomNode(id, scale = 3) { const n = nodes[id]; if (n) zoomTo(n.x, n.y, scale); }
    function reset() { zoomed = false; svg.classList.remove("zoomed"); svg.style.setProperty("--z", 1); animateVB(home); }
    if (opts.zoomable) {
      svg.addEventListener("click", (e) => {
        if (zoomed) return;
        const pt = svg.createSVGPoint(); pt.x = e.clientX; pt.y = e.clientY;
        const p = pt.matrixTransform(svg.getScreenCTM().inverse());
        zoomTo(p.x, p.y, 2.4);
        opts.onZoom && opts.onZoom(true);
      });
    }
    setNodes(opts.nodes);
    return { setNodes, setTrips, paint, storm, ripple, animateMovers, highlight, zoomTo, zoomNode, reset, isZoomed: () => zoomed, nodes: () => nodes, arcs: () => arcs, proj };
  }

  /* Synthetic network for the landing page if the API is unavailable */
  function demoTrips() {
    const out = []; const o = ["BOM", "BLR", "MAA", "HYD", "CCU", "JAI", "LKO", "AMD", "PNQ", "GOI", "COK", "IXC", "ATQ", "VNS"];
    o.forEach((x, i) => { out.push({ id: "a" + i, orig: x, dest: "DEL", mode: "flight", status: "on_time" }); out.push({ id: "b" + i, orig: "DEL", dest: x, mode: "flight", status: "on_time" }); });
    [["BOM", "BLR"], ["BLR", "CCU"], ["HYD", "BOM"], ["MAA", "HYD"], ["GOI", "BOM"], ["COK", "BLR"]].forEach(([a, b], i) => out.push({ id: "c" + i, orig: a, dest: b, mode: "flight", status: "on_time" }));
    ["JP", "AGC", "LJN", "CDG", "CNB"].forEach((s, i) => out.push({ id: "t" + i, orig: "NDLS", dest: s, mode: "train", status: "on_time" }));
    return out;
  }

  return { $, $$, api, stream, el, esc, toast, fmt, countTo, smoothScroll, reveal, splitWords, createMap, demoTrips, reduced, STATUS_COLOR };
})();
