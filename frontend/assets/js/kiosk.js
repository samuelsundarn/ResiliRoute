(() => {
  const { $, $$, api, esc, el } = RR;
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  const LOC = { en: "en-IN", hi: "hi-IN", ta: "ta-IN", te: "te-IN" };
  const UI = {
    en: { title: "Tap the circle and tell me your PNR.", ready: "Ready", listening: "Listening…", thinking: "Thinking…", speaking: "Speaking…", quick: ["Move me to a train", "Book the next flight", "Yes, confirm", "I want a refund"], nosr: "Voice input needs Chrome or Edge. You can type instead." },
    hi: { title: "गोले को दबाएँ और अपना PNR बताएँ।", ready: "तैयार", listening: "सुन रहा हूँ…", thinking: "सोच रहा हूँ…", speaking: "बोल रहा हूँ…", quick: ["मुझे ट्रेन में भेजिए", "अगली उड़ान बुक करें", "हाँ, पक्का करें", "मुझे रिफंड चाहिए"], nosr: "आवाज़ के लिए Chrome या Edge चाहिए। आप टाइप कर सकते हैं।" },
    ta: { title: "வட்டத்தைத் தொட்டு உங்கள் PNR சொல்லுங்கள்.", ready: "தயார்", listening: "கேட்கிறேன்…", thinking: "யோசிக்கிறேன்…", speaking: "பேசுகிறேன்…", quick: ["ரயிலுக்கு மாற்றுங்கள்", "அடுத்த விமானம்", "ஆம், உறுதி செய்", "பணம் திரும்ப வேண்டும்"], nosr: "குரலுக்கு Chrome அல்லது Edge தேவை. தட்டச்சு செய்யலாம்." },
    te: { title: "వృత్తాన్ని తాకి మీ PNR చెప్పండి.", ready: "సిద్ధం", listening: "వింటున్నాను…", thinking: "ఆలోచిస్తున్నాను…", speaking: "మాట్లాడుతున్నాను…", quick: ["నన్ను రైలుకు మార్చండి", "తదుపరి విమానం బుక్ చేయండి", "అవును, నిర్ధారించండి", "నాకు రీఫండ్ కావాలి"], nosr: "వాయిస్ కోసం Chrome లేదా Edge కావాలి. టైప్ చేయవచ్చు." },
  };
  let lang = "en";
  const session = Math.random().toString(36).slice(2);
  const orb = $("#orb");

  function setState(s) {
    orb.className = "orb " + s;
    $("#kState").textContent = UI[lang][s === "idle" ? "ready" : s] || "";
  }
  function setLang(l) {
    lang = l;
    $$("#langs button").forEach((b) => b.setAttribute("aria-pressed", b.dataset.l === l));
    document.documentElement.lang = l;
    $("#kTitle").textContent = UI[l].title;
    $("#quick").innerHTML = UI[l].quick.map((q) => `<button type="button">${esc(q)}</button>`).join("");
    if (!SR) $("#kNote").textContent = UI[l].nosr;
    setState("idle");
  }
  $("#langs").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { setLang(b.dataset.l); send(""); } });
  $("#quick").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) send(b.textContent); });
  $("#kForm").addEventListener("submit", (e) => { e.preventDefault(); const v = $("#kText").value.trim(); if (v) { $("#kText").value = ""; send(v); } });

  function bubble(text, who, meta) {
    const li = el("li", { class: who }, text);
    if (meta) li.append(el("small", {}, meta));
    $("#chat").append(li);
    $("#chat").scrollTo({ top: $("#chat").scrollHeight, behavior: "smooth" });
  }

  async function send(text) {
    if (text) bubble(text, "me");
    setState("thinking");
    let r;
    try { r = await api("/api/kiosk", { session, lang, text }); } catch (e) { setState("idle"); return; }
    bubble(r.reply, "bot", r.source === "gemini" ? "Answered with Gemini" : "Answered by the built-in assistant");
    card(r);
    speak(r.reply);
  }

  function card(r) {
    const c = $("#kCard");
    const a = r.action;
    if (!r.pnr) { c.hidden = true; return; }
    c.hidden = false;
    if (a && a.type === "confirmed" && a.ticket) {
      c.innerHTML = `<div class="row"><span>Confirmed for ${esc(r.name)}</span><b>${esc(a.ticket.label)}</b></div><div class="row"><span>${a.ticket.orig} → ${a.ticket.dest}</span><b>${a.ticket.est_dep_s}</b></div>`;
    } else if (a && a.type === "refund") {
      c.innerHTML = `<div class="row"><span>Refund started for ${esc(r.name)}</span><b>PNR ${r.pnr}</b></div>`;
    } else if (a && a.option && a.option.label) {
      c.innerHTML = `<div class="row"><span>Offer for ${esc(r.name)} (PNR ${r.pnr})</span><b>${esc(a.option.label)}</b></div><div class="row"><span>${a.option.orig} → ${a.option.dest}</span><b>${a.option.est_dep_s}</b></div>`;
    } else {
      const l = r.legs && r.legs[r.legs.length - 1];
      c.innerHTML = l ? `<div class="row"><span>${esc(r.name)} · PNR ${r.pnr}</span><b>${esc(l.label)}</b></div><div class="row"><span>${l.orig} → ${l.dest}</span><b>${l.est_dep_s}</b></div>` : "";
    }
  }

  /* ---------------------------------------------------------------- speaking (with barge-in) */
  let audioEl = null, ttsAbort = null, speaking = false, lastInputVoice = false;
  const NOVOICE = {
    en: "No English voice on this computer.",
    hi: "No Hindi voice on this computer.",
    ta: "This computer has no Tamil voice and Gemini speech is unavailable (turn on Live AI in the control room, or add Tamil in Windows Settings > Time & language > Speech).",
    te: "This computer has no Telugu voice and Gemini speech is unavailable (turn on Live AI in the control room, or add Telugu in Windows Settings > Time & language > Speech).",
  };
  const stopBtn = $("#stopBtn");
  function setSpeaking(on) {
    speaking = on; stopBtn.hidden = !on;
    if (on) { setState("speaking"); startVAD(); } else stopVAD();
  }
  function stopSpeaking() {
    if (ttsAbort) { ttsAbort.abort(); ttsAbort = null; }
    if (audioEl) { audioEl.onended = audioEl.onerror = null; audioEl.pause(); audioEl = null; }
    if ("speechSynthesis" in window) speechSynthesis.cancel();
    if (speaking || !stopBtn.hidden) { setSpeaking(false); if (!listening) setState("idle"); }
  }
  function doneSpeaking() {
    setSpeaking(false); setState("idle");
    if ($("#handsFree").checked && lastInputVoice && SR) setTimeout(() => { if (!listening && !speaking) startListening(); }, 350);
  }
  stopBtn.addEventListener("click", () => { stopSpeaking(); $("#kNote").textContent = ""; });
  addEventListener("keydown", (e) => { if (e.key === "Escape") stopSpeaking(); });

  async function cloudSpeak(text) {
    stopBtn.hidden = false; setState("thinking");
    ttsAbort = new AbortController();
    try {
      const r = await fetch("/api/tts", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text, lang }), signal: ttsAbort.signal });
      if (!r.ok) throw new Error("tts " + r.status);
      const blob = await r.blob();
      if (listening) { stopBtn.hidden = true; return; }  // the traveller started talking while audio was being prepared
      const url = URL.createObjectURL(blob);
      audioEl = new Audio(url);
      audioEl.onplay = () => setSpeaking(true);
      audioEl.onended = audioEl.onerror = () => { URL.revokeObjectURL(url); audioEl = null; doneSpeaking(); };
      await audioEl.play();
      $("#kNote").textContent = "";
    } catch (e) {
      stopBtn.hidden = true;
      if (e.name !== "AbortError") { setState("idle"); $("#kNote").textContent = NOVOICE[lang]; }
    } finally { ttsAbort = null; }
  }
  function speak(text) {
    if (listening) return;  // never talk over the traveller
    stopSpeaking();
    const voices = "speechSynthesis" in window ? speechSynthesis.getVoices() : [];
    const v = voices.find((x) => x.lang && x.lang.toLowerCase().replace("_", "-").startsWith(lang));
    if (!v) return cloudSpeak(text);  // Tamil / Telugu usually have no Windows voice: use Gemini speech
    const u = new SpeechSynthesisUtterance(text);
    u.lang = LOC[lang]; u.voice = v; u.rate = 1.02;
    u.onstart = () => setSpeaking(true);
    u.onend = () => { if (speaking) doneSpeaking(); };
    u.onerror = () => { if (speaking) { setSpeaking(false); setState("idle"); } };
    speechSynthesis.speak(u);
  }

  /* ---------------------------------------------------------------- microphone: level meter + voice-activity barge-in */
  let actx, analyser, mic, levelRaf, vadRaf, noise = 0.02;
  async function ensureMic() {
    if (mic) return true;
    try {
      mic = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
      actx = new (window.AudioContext || window.webkitAudioContext)();
      analyser = actx.createAnalyser(); analyser.fftSize = 512;
      actx.createMediaStreamSource(mic).connect(analyser);
      return true;
    } catch (e) { return false; }
  }
  function rms() {
    const buf = new Float32Array(analyser.fftSize); analyser.getFloatTimeDomainData(buf);
    let s = 0; for (const x of buf) s += x * x; return Math.sqrt(s / buf.length);
  }
  function startMeter() {
    if (!analyser) return;
    const rings = $$(".orb-ring");
    const tick = () => {
      const lvl = Math.min(1, rms() * 6);
      rings.forEach((r, i) => r.style.setProperty("--s", (0.72 + lvl * (0.9 + i * 0.35)).toFixed(3)));
      levelRaf = requestAnimationFrame(tick);
    };
    tick();
  }
  function stopMeter() { cancelAnimationFrame(levelRaf); $$(".orb-ring").forEach((r) => r.style.removeProperty("--s")); }
  // While the kiosk talks, keep listening for the traveller's voice. Echo cancellation removes most of our own audio;
  // a short sustained burst well above the room's noise floor means the traveller is speaking: stop and listen.
  function startVAD() {
    cancelAnimationFrame(vadRaf);
    if (!$("#handsFree").checked || !lastInputVoice || !analyser || !SR) return;
    let above = 0; const t0 = performance.now();
    const tick = () => {
      const v = rms();
      if (performance.now() - t0 < 400) noise = noise * 0.9 + v * 0.1;  // calibrate on the first moments
      const thr = Math.max(0.045, noise * 4);
      above = v > thr ? above + 1 : Math.max(0, above - 1);
      if (above > 9) { $("#kNote").textContent = ""; stopSpeaking(); startListening(); return; }
      vadRaf = requestAnimationFrame(tick);
    };
    vadRaf = requestAnimationFrame(tick);
  }
  function stopVAD() { cancelAnimationFrame(vadRaf); }

  /* ---------------------------------------------------------------- listening */
  let rec, listening = false, liveBubble = null;
  async function startListening() {
    if (!SR) { $("#kText").focus(); return; }
    if (listening) return;
    stopSpeaking();
    await ensureMic();
    rec = new SR();
    rec.lang = LOC[lang]; rec.interimResults = true; rec.maxAlternatives = 1;
    let finalText = "";
    rec.onstart = () => { listening = true; setState("listening"); startMeter(); };
    rec.onresult = (e) => {
      let interim = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        if (e.results[i].isFinal) finalText += e.results[i][0].transcript; else interim += e.results[i][0].transcript;
      }
      const t = (finalText + interim).trim();
      if (t) {
        if (!liveBubble) { liveBubble = el("li", { class: "me live" }); $("#chat").append(liveBubble); }
        liveBubble.textContent = t;
        $("#chat").scrollTo({ top: $("#chat").scrollHeight });
      }
    };
    rec.onerror = (e) => { if (e.error === "not-allowed") $("#kNote").textContent = "Microphone permission was blocked. Allow it in the address bar, or type instead."; };
    rec.onend = () => {
      listening = false; stopMeter(); setState("idle");
      if (liveBubble) { liveBubble.remove(); liveBubble = null; }
      if (finalText.trim()) { lastInputVoice = true; send(finalText.trim()); }
    };
    rec.start();
  }
  orb.addEventListener("click", () => {
    if (listening) { rec.stop(); return; }
    lastInputVoice = true;
    startListening();  // tapping while the kiosk talks interrupts it
  });
  $("#kForm").addEventListener("submit", () => { lastInputVoice = false; stopSpeaking(); }, true);
  $("#quick").addEventListener("click", () => { lastInputVoice = false; stopSpeaking(); }, true);

  if ("speechSynthesis" in window) { speechSynthesis.getVoices(); speechSynthesis.onvoiceschanged = () => speechSynthesis.getVoices(); }
  setLang("en");
  send("");
})();
