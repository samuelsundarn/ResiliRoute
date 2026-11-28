/* Simulated terminal CCTV feeds + grid-based density estimation (the Vision agent's view). */
const Crowd = (() => {
  const cams = [];
  let running = false, raf;

  function mount(root, zones) {
    root.innerHTML = "";
    cams.length = 0;
    zones.forEach((z, i) => {
      const box = RR.el("div", { class: "cam" });
      const cv = RR.el("canvas");
      const label = RR.el("div", { class: "cam-l", html: `<span class="rec"></span>${RR.esc(z.id)} · ${RR.esc(z.name)}` });
      const stat = RR.el("div", { class: "cam-s" });
      const hint = RR.el("div", { class: "cam-x" }, "Click to enlarge");
      box.append(cv, label, hint, stat);
      box.addEventListener("click", () => {
        const on = !(root.classList.contains("focus") && box.classList.contains("sel"));
        root.classList.toggle("focus", on);
        root.querySelectorAll(".cam").forEach((c) => c.classList.toggle("sel", on && c === box));
        hint.textContent = on ? "Click to show all cameras" : "Click to enlarge";
        requestAnimationFrame(() => { resize(); cams.forEach((c) => { c.people.forEach((p) => { p.x = Math.min(p.x, c.w - 4); }); }); });
      });
      root.append(box);
      const cam = { z, cv, stat, people: [], seed: i * 97 + 13, desks: i === 3 ? 0 : i === 2 ? 2 : 4 };
      cams.push(cam);
    });
    resize();
    update(zones);
  }

  function resize() {
    cams.forEach((c) => {
      const r = c.cv.getBoundingClientRect();
      const dpr = Math.min(2, devicePixelRatio || 1);
      c.w = Math.max(200, r.width); c.h = Math.max(120, r.height);
      c.cv.width = c.w * dpr; c.cv.height = c.h * dpr;
      c.ctx = c.cv.getContext("2d"); c.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    });
  }
  addEventListener("resize", () => cams.length && resize());

  function update(zones) {
    zones.forEach((z, i) => {
      const c = cams[i]; if (!c) return;
      c.z = z;
      c.target = Math.min(170, Math.round(z.people / 2.2));
      c.stat.innerHTML = `<span><b class="num">${z.people}</b> people<br><small>${z.density} p/m² · wait ~${z.wait} min</small></span><span class="lvl ${z.level}">${z.level}</span>`;
    });
  }

  function spawn(c) {
    const q = Math.random() < 0.65 && c.desks;
    const lane = Math.floor(Math.random() * Math.max(1, c.desks));
    return { x: Math.random() * c.w, y: c.h * (0.45 + Math.random() * 0.55), vx: 0, vy: 0, q, lane, k: Math.random(),
      hue: Math.random() < 0.5 ? "#D7F12C" : "#8FA2FF" };
  }

  function step(c, t) {
    const { ctx, w, h } = c; if (!ctx) return;
    while (c.people.length < c.target) c.people.push(spawn(c));
    if (c.people.length > c.target) c.people.splice(0, Math.min(2, c.people.length - c.target));
    ctx.fillStyle = "#050A26"; ctx.fillRect(0, 0, w, h);
    // floor perspective grid
    ctx.strokeStyle = "rgba(124,147,255,.08)"; ctx.lineWidth = 1;
    for (let i = 0; i <= 10; i++) { ctx.beginPath(); ctx.moveTo(w / 2 + (i - 5) * w * 0.04, h * 0.18); ctx.lineTo(w / 2 + (i - 5) * w * 0.22, h); ctx.stroke(); }
    for (let j = 1; j < 7; j++) { const y = h * 0.18 + (h * 0.82) * Math.pow(j / 7, 1.6); ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w, y); ctx.stroke(); }
    // desks
    const deskY = h * 0.22;
    for (let d = 0; d < c.desks; d++) {
      const x = w * ((d + 1) / (c.desks + 1));
      ctx.fillStyle = "#1B2A78"; ctx.fillRect(x - 18, deskY - 8, 36, 10);
    }
    // move people
    const grid = 8, rows = 5, cells = new Array(grid * rows).fill(0);
    c.people.forEach((p) => {
      let tx, ty;
      if (p.q) { tx = w * ((p.lane + 1) / (c.desks + 1)) + Math.sin(p.k * 40) * 4; ty = deskY + 14 + p.k * h * 0.7; }
      else { tx = p.x + Math.sin(t / 2000 + p.k * 9) * 30; ty = p.y + Math.cos(t / 2600 + p.k * 7) * 20; }
      p.vx += (tx - p.x) * 0.002; p.vy += (ty - p.y) * 0.002;
      p.vx *= 0.9; p.vy *= 0.9; p.x += p.vx; p.y += p.vy;
      p.x = Math.max(4, Math.min(w - 4, p.x)); p.y = Math.max(deskY + 6, Math.min(h - 4, p.y));
      const gx = Math.min(grid - 1, Math.floor((p.x / w) * grid)), gy = Math.min(rows - 1, Math.floor(((p.y - deskY) / (h - deskY)) * rows));
      cells[gy * grid + gx]++;
    });
    // density heatmap (what the vision agent "sees")
    const cw = w / grid, ch = (h - deskY) / rows;
    cells.forEach((n, i) => {
      if (!n) return;
      const a = Math.min(0.55, n / 26);
      ctx.fillStyle = n > 14 ? `rgba(255,90,110,${a})` : n > 8 ? `rgba(255,176,32,${a})` : `rgba(36,64,255,${a * 0.8})`;
      ctx.fillRect((i % grid) * cw, deskY + Math.floor(i / grid) * ch, cw - 1, ch - 1);
    });
    c.people.forEach((p) => {
      const s = 1.8 + ((p.y - deskY) / (h - deskY)) * 2.2;
      ctx.fillStyle = "rgba(0,0,0,.4)"; ctx.beginPath(); ctx.ellipse(p.x, p.y + s, s, s * 0.4, 0, 0, 7); ctx.fill();
      ctx.fillStyle = p.hue; ctx.beginPath(); ctx.arc(p.x, p.y, s, 0, 7); ctx.fill();
    });
    // timestamp + scanline
    ctx.fillStyle = "rgba(255,255,255,.55)"; ctx.font = "10px IBM Plex Sans, sans-serif";
    ctx.fillText(new Date().toLocaleTimeString("en-IN", { hour12: false }), w - 58, 16);
    const sy = (t / 18) % h; ctx.fillStyle = "rgba(255,255,255,.03)"; ctx.fillRect(0, sy, w, 2);
  }

  function loop(t) { cams.forEach((c) => step(c, t)); if (running) raf = requestAnimationFrame(loop); }
  function start() { if (running) return; running = true; resize(); raf = requestAnimationFrame(loop); }
  function stop() { running = false; cancelAnimationFrame(raf); }
  return { mount, update, start, stop, resize };
})();
