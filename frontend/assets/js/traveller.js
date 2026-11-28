(() => {
  const { $, api, esc } = RR;
  const scr = $("#screen");
  const T = {
    en: { find: "Find your trip", findSub: "Enter the 6-character PNR from your ticket.", go: "Open", nf: "We couldn't find that PNR. Check the letters and try again.", pick: "Or open a traveller from the demo", msg: "Message from your airline", trip: "Your journey", opts: "Your options", rec: "Held for you", alt: "Free change", rail: "By train", keep: "Your booking", refund: "Refund", sure: "Confirm this change?", yes: "Confirm", no: "Back", passK: "You're confirmed", passNote: "Your new boarding pass is also on WhatsApp. Nothing else to do.", calm: "All good", calmSub: "Your journey is running on time.", back: "Back", dep: "Departs", seat: "Seat", gate: "Gate", refunded: "Refund started", refundNote: "The unused part of your ticket will be refunded to your original payment in 5–7 days." },
    hi: { find: "अपनी यात्रा खोजें", findSub: "टिकट से 6 अक्षरों का PNR डालें।", go: "खोलें", nf: "यह PNR नहीं मिला। अक्षर जाँचकर फिर कोशिश करें।", pick: "या डेमो से कोई यात्री चुनें", msg: "आपकी एयरलाइन का संदेश", trip: "आपकी यात्रा", opts: "आपके विकल्प", rec: "आपके लिए रोका गया", alt: "मुफ़्त बदलाव", rail: "ट्रेन से", keep: "आपकी बुकिंग", refund: "रिफंड", sure: "यह बदलाव पक्का करें?", yes: "पक्का करें", no: "वापस", passK: "आपकी बुकिंग पक्की है", passNote: "नया बोर्डिंग पास WhatsApp पर भी भेजा गया है।", calm: "सब ठीक है", calmSub: "आपकी यात्रा समय पर है।", back: "वापस", dep: "प्रस्थान", seat: "सीट", gate: "गेट", refunded: "रिफंड शुरू", refundNote: "अप्रयुक्त टिकट का पैसा 5–7 दिनों में वापस आएगा।" },
    ta: { find: "உங்கள் பயணத்தைத் தேடுங்கள்", findSub: "டிக்கெட்டில் உள்ள 6 எழுத்து PNR ஐ உள்ளிடுங்கள்.", go: "திற", nf: "அந்த PNR கிடைக்கவில்லை. மீண்டும் முயற்சிக்கவும்.", pick: "அல்லது டெமோ பயணியைத் தேர்வு செய்யுங்கள்", msg: "உங்கள் விமான நிறுவனத்தின் செய்தி", trip: "உங்கள் பயணம்", opts: "உங்கள் விருப்பங்கள்", rec: "உங்களுக்காக வைக்கப்பட்டது", alt: "இலவச மாற்றம்", rail: "ரயிலில்", keep: "உங்கள் முன்பதிவு", refund: "பணம் திரும்ப", sure: "இந்த மாற்றத்தை உறுதி செய்யவா?", yes: "உறுதி செய்", no: "பின்செல்", passK: "உறுதி செய்யப்பட்டது", passNote: "புதிய போர்டிங் பாஸ் WhatsApp இலும் அனுப்பப்பட்டது.", calm: "எல்லாம் சரி", calmSub: "உங்கள் பயணம் சரியான நேரத்தில் உள்ளது.", back: "பின்செல்", dep: "புறப்பாடு", seat: "இருக்கை", gate: "கேட்", refunded: "பணம் திரும்ப தொடங்கியது", refundNote: "5–7 நாட்களில் உங்கள் கணக்கில் வரும்." },
    te: { find: "మీ ప్రయాణం వెతకండి", findSub: "టికెట్‌లోని 6 అక్షరాల PNR నమోదు చేయండి.", go: "తెరవండి", nf: "ఆ PNR దొరకలేదు. మళ్ళీ ప్రయత్నించండి.", pick: "లేదా డెమో నుండి ప్రయాణికుడిని ఎంచుకోండి", msg: "మీ ఎయిర్‌లైన్ సందేశం", trip: "మీ ప్రయాణం", opts: "మీ ఎంపికలు", rec: "మీ కోసం ఉంచాము", alt: "ఉచిత మార్పు", rail: "రైలులో", keep: "మీ బుకింగ్", refund: "రీఫండ్", sure: "ఈ మార్పును నిర్ధారించాలా?", yes: "నిర్ధారించండి", no: "వెనక్కి", passK: "ఖరారు అయింది", passNote: "కొత్త బోర్డింగ్ పాస్ WhatsApp లో కూడా పంపాము.", calm: "అంతా బాగుంది", calmSub: "మీ ప్రయాణం సమయానికే ఉంది.", back: "వెనక్కి", dep: "బయలుదేరు", seat: "సీటు", gate: "గేట్", refunded: "రీఫండ్ ప్రారంభం", refundNote: "5–7 రోజుల్లో మీ ఖాతాకు వస్తుంది." },
  };
  const LN = { en: "EN", hi: "हि", ta: "த", te: "తె" };
  let lang = "en", data = null;
  const t = (k) => (T[lang] || T.en)[k];

  async function findScreen(err) {
    scr.innerHTML = `<div class="pane"><h2>${t("find")}</h2><p class="sub">${t("findSub")}</p>
      <form class="field" id="f"><input id="pnr" maxlength="6" autocomplete="off" aria-label="PNR" placeholder="ABC123"><button class="btn btn-blue">${t("go")}</button></form>
      <p class="err" role="alert">${err ? t("nf") : ""}</p><p class="sub" style="margin:10px 0 4px">${t("pick")}</p><div class="who" id="who"></div></div>`;
    $("#f").addEventListener("submit", (e) => { e.preventDefault(); open($("#pnr").value); });
    const list = await api("/api/sample-pnrs");
    $("#who").innerHTML = list.map((p) => `<button data-p="${p.pnr}"><span><b>${esc(p.name)}</b><small>${langName(p.lang)}${p.tier !== "-" ? " · " + p.tier : ""}${p.need ? " · " + esc(p.need) : ""}</small></span><span class="pnr">${p.pnr}</span></button>`).join("");
    $("#who").addEventListener("click", (e) => { const b = e.target.closest("[data-p]"); if (b) open(b.dataset.p); });
  }
  const langName = (l) => ({ en: "English", hi: "हिन्दी", ta: "தமிழ்", te: "తెలుగు" }[l]);

  async function open(pnr) {
    pnr = (pnr || "").trim().toUpperCase();
    const r = await fetch("/api/traveller/" + encodeURIComponent(pnr));
    if (!r.ok) return findScreen(true);
    data = await r.json();
    lang = data.lang;
    history.replaceState(null, "", "?pnr=" + pnr);
    booking();
  }

  function legHtml(l) {
    const late = l.status !== "on_time";
    return `<div class="leg"><div class="c">${l.orig}<small>${esc(l.orig_name)}</small></div>
      <div class="mid"><b>${esc(l.label)}</b>${l.mode === "train" ? "🚆" : "✈"} ${late && l.est_dep_s !== "-" ? `<s>${l.dep_s}</s> ${l.est_dep_s}` : l.dep_s}<br><span class="badge ${l.status}">${l.status.replace("_", " ")}</span></div>
      <div class="c r">${l.dest}<small>${esc(l.dest_name)}</small></div></div>`;
  }
  function booking() {
    const d = data, n = d.notification;
    const affected = n || d.legs.some((l) => l.status !== "on_time");
    const kinds = { recommended: t("rec"), alternative: t("alt"), rail: t("rail"), keep: t("keep"), refund: t("refund") };
    scr.innerHTML = `<div class="pane"><div class="top"><button class="back" id="bk">‹ ${t("back")}</button>
      <div class="langs" role="group" aria-label="Language">${Object.keys(T).map((l) => `<button aria-pressed="${l === lang}" data-l="${l}">${LN[l]}</button>`).join("")}</div></div>
      <h2>${esc(d.name.split(" ")[0])}, ${t("trip").toLowerCase()}</h2><p class="sub">PNR ${d.pnr}${d.tier !== "-" ? " · " + d.tier : ""}${d.need ? " · " + esc(d.need) : ""}</p>
      ${n ? `<div class="bubble"><div class="from"><span>${t("msg")}</span><span>${n.channel}</span></div>${esc(n.text)}</div>` : ""}
      <div class="journey">${d.legs.map(legHtml).join("")}</div>
      ${affected ? `<p class="opts-t">${t("opts")}</p>${d.options.map((o, i) => o.kind === "refund"
        ? `<button class="optc" style="--i:${i}" data-o="REFUND"><span><span class="k">${kinds.refund}</span><br><b>${esc(o.label)}</b></span><span class="t">₹</span><small>${esc(o.note)}</small></button>`
        : `<button class="optc ${o.kind}" style="--i:${i}" data-o="${o.id}"><span><span class="k">${kinds[o.kind]}</span><br><b>${esc(o.label)}</b> ${o.orig}→${o.dest}</span><span class="t">${o.est_dep_s}</span><small>${t("dep")} ${o.est_dep_s}, ${esc(o.note)}</small></button>`).join("")}`
        : `<div class="calm"><b>${t("calm")}</b>${t("calmSub")}</div>`}</div>`;
    $("#bk").onclick = () => findScreen();
    scr.querySelectorAll("[data-l]").forEach((b) => (b.onclick = () => { lang = b.dataset.l; booking(); }));
    scr.querySelectorAll("[data-o]").forEach((b) => (b.onclick = () => confirm(b.dataset.o)));
    scr.scrollTop = 0;
  }

  function confirm(id) {
    const o = data.options.find((x) => (x.id || "REFUND") === id);
    const bg = document.createElement("div"); bg.className = "sheet-bg";
    const sh = document.createElement("div"); sh.className = "sheet"; sh.setAttribute("role", "dialog");
    sh.innerHTML = `<h3>${t("sure")}</h3><p>${id === "REFUND" ? t("refundNote") : `${esc(o.label)}, ${o.orig}→${o.dest}, ${t("dep")} ${o.est_dep_s}`}</p>
      <div class="row"><button class="btn btn-ghost" id="no">${t("no")}</button><button class="btn btn-blue" id="yes">${t("yes")}</button></div>`;
    scr.append(bg, sh);
    const close = () => { bg.remove(); sh.remove(); };
    bg.onclick = close; sh.querySelector("#no").onclick = close;
    sh.querySelector("#yes").onclick = async () => {
      const r = await api(`/api/traveller/${data.pnr}/choose`, { trip: id, channel: "traveller app" });
      close(); pass(r);
    };
    sh.querySelector("#yes").focus();
  }

  function qr(seed) {
    let h = 2166136261; for (const c of seed) h = Math.imul(h ^ c.charCodeAt(0), 16777619);
    const N = 21; let cells = "";
    const finder = (x, y) => (x < 7 && y < 7) || (x >= N - 7 && y < 7) || (x < 7 && y >= N - 7);
    for (let y = 0; y < N; y++) for (let x = 0; x < N; x++) {
      let on;
      if (finder(x, y)) { const fx = x >= N - 7 ? x - (N - 7) : x, fy = y >= N - 7 ? y - (N - 7) : y; on = fx === 0 || fx === 6 || fy === 0 || fy === 6 || (fx > 1 && fx < 5 && fy > 1 && fy < 5); }
      else { h ^= h << 13; h ^= h >>> 17; h ^= h << 5; on = (h >>> 0) % 2 === 0; }
      if (on) cells += `<rect x="${x}" y="${y}" width="1" height="1"/>`;
    }
    return `<svg viewBox="-1 -1 23 23" fill="#0A1A66" aria-label="Boarding pass code">${cells}</svg>`;
  }
  function pass(r) {
    const tk = r && r.ticket;
    if (!tk) {
      scr.innerHTML = `<div class="pane"><div class="calm"><b>${t("refunded")}</b>${t("refundNote")}</div><button class="btn btn-ghost" style="color:var(--ink);width:100%" id="bk">${t("back")}</button></div>`;
      $("#bk").onclick = () => open(data.pnr); return;
    }
    const seat = 4 + (data.pnr.charCodeAt(0) % 26) + ["A", "C", "D", "F"][data.pnr.charCodeAt(1) % 4];
    scr.innerHTML = `<div class="pane"><div class="pass"><div class="pass-top"><span class="k">${t("passK")}</span>
      <h3>${tk.orig} → ${tk.dest}</h3><span>${esc(tk.label)} · ${esc(data.name)}</span>
      <div class="pass-grid"><span>${t("dep")}<b>${tk.est_dep_s}</b></span><span>${tk.mode === "train" ? "Coach" : t("gate")}<b>${tk.mode === "train" ? "C3" : "4" + (data.pnr.charCodeAt(2) % 8 + 1)}</b></span><span>${t("seat")}<b>${seat}</b></span></div></div>
      <div class="pass-cut"></div><div class="pass-qr">${qr(data.pnr + tk.id)}</div></div>
      <p class="done-note">${t("passNote")}</p><button class="btn btn-ghost" style="color:var(--ink);width:100%" id="bk">${t("back")}</button></div>`;
    $("#bk").onclick = () => open(data.pnr);
  }

  const q = new URLSearchParams(location.search).get("pnr");
  q ? open(q) : findScreen();
})();
