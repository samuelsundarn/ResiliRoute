"""Multi-agent orchestration.

Supervisor coordinates five specialist agents:
  Sentinel   - watches weather / status / asset-health feeds and detects disruptions
  Ripple     - simulates the cascading impact (connections, crew duty limits, priority travellers)
  Pathfinder - builds recovery options with trade-offs and confidence scores
  Fixer      - triages infrastructure faults, raises work orders, estimates repair windows
  Herald     - personalised multilingual traveller notifications and self-service rebooking
Every agent message is streamed live to the controller console.
"""
import json
import math
import queue
import random
import re
import threading
import time

import config
import data
import i18n
import llm
import nlp_ops
import sim
from data import RAIL_EQUIV, hhmm, to_min

AGENTS = {
    "Supervisor": "Orchestrates agents, merges state, triggers re-planning",
    "Sentinel": "Detects disruptions from weather, status and asset-health feeds",
    "Ripple": "Simulates the cascading impact",
    "Pathfinder": "Generates recovery options with trade-offs",
    "Fixer": "Triages faults, raises work orders, estimates repair windows",
    "Herald": "Notifies travellers and handles self-service",
    "Vision": "Estimates crowd density from terminal cameras",
}

FAULTS = {
    "DEL-ILS-29": {
        "key": "ils", "title": "ILS localizer course-deviation alarm, RWY 29",
        "classification": "Navaid / localizer transmitter", "skill": "CNS engineer (ILS rated) x2",
        "causes": ["Transmitter module drift", "Water ingress at antenna feed", "Monitor false alarm"],
        "parts": ["LOC transmitter module", "Antenna feed cable kit"],
        "steps": ["Switch to standby transmitter and confirm monitor status", "Inspect antenna array & feed cables",
                  "Replace faulty module, run ground check", "Flight-check / NOTAM cancellation"],
        "impact": "CAT-I ILS unavailable on RWY 29 in haze. Arrivals switch to RNP approaches; movement rate cut by about 75%.",
        "base": 125, "factor": 0.25,
    },
    "RL-SIG-REW-42": {
        "key": "signal", "title": "Track-circuit failure, signal block Rewari km 42 (NDLS-JP)",
        "classification": "Signalling / track circuit", "skill": "S&T maintainer team x3",
        "causes": ["Failed track relay", "Broken rail bond / jumper", "Ballast water short after rain"],
        "parts": ["Track relay QN1", "Rail bond kit"],
        "steps": ["Caution order: trains pass signal at danger at 15 km/h", "Locate failure with track-circuit tester",
                  "Replace relay / rail bond", "Test and restore automatic signalling"],
        "impact": "Trains towards Jaipur run on paper line clear at caution speed. Expect 30-160 min delays.",
        "base": 110,
    },
    "DEL-RWY-29": {
        "key": "rwy", "title": "Post-storm runway inspection: FOD sweep & edge-light check, RWY 29/11",
        "classification": "Airfield / runway", "skill": "Airfield ops + electrical team",
        "causes": ["Debris after gusts", "Edge-light water ingress"],
        "parts": ["Edge-light units (spares)"],
        "steps": ["FOD sweep with friction tester", "Edge & centreline light check", "Release runway to ATC"],
        "impact": "Runway needs a 20-30 min inspection when the storm passes.",
        "base": 28,
    },
}


def _history(kind_seed, base):
    rnd = random.Random(kind_seed)
    rows = []
    for _ in range(180):
        bw, night, parts = rnd.random() < 0.35, rnd.random() < 0.4, rnd.random() < 0.7
        d = base * (1 + 0.45 * bw) * (1 + 0.2 * night) * (1 + 0.35 * (not parts)) * math.exp(rnd.gauss(0, 0.28))
        rows.append(((int(bw), int(night), int(parts)), d))
    return rows


def estimate_repair(asset_id, bad_weather, night, parts):
    """k-NN over synthetic repair history (features: weather, time of day, parts on site)."""
    f = FAULTS[asset_id]
    hist = _history(asset_id, f["base"])
    q = (int(bad_weather), int(night), int(parts))
    hist.sort(key=lambda r: (sum(abs(a - b) for a, b in zip(r[0], q)), r[1]))
    k = sorted(d for _, d in hist[:25])
    return {"p50": int(k[len(k) // 2]), "p90": int(k[int(len(k) * 0.9)]), "k": 25,
            "features": {"bad_weather": bool(bad_weather), "night": bool(night), "parts_on_site": bool(parts)}}


class Engine:
    def __init__(self):
        self.lock = threading.RLock()
        self.listeners = []
        self.busy = threading.Lock()
        self.q = queue.Queue()
        self.reset()
        threading.Thread(target=self._telemetry_loop, daemon=True).start()
        threading.Thread(target=self._worker, daemon=True).start()

    # ------------------------------------------------------------------ infra
    def reset(self, seed=None):
        with self.lock:
            self.seed = seed if seed is not None else getattr(self, "seed", data.SEED)
            self.world = data.generate(self.seed)
            cc, pc = {}, {}
            for p in self.world["pax"].values():
                if len(p["legs"]) > 1:
                    for l in p["legs"]:
                        cc[l] = cc.get(l, 0) + 1
                if p["tier"] in ("Platinum", "Gold") or p["need"]:
                    for l in p["legs"]:
                        pc[l] = pc.get(l, 0) + 1
            self.world["conn_count"], self.world["prio_count"] = cc, pc
            self.pnr_index = {p["pnr"]: pid for pid, p in self.world["pax"].items()}
            self.disruptions = []
            self.now = to_min("16:30")
            self.stage = "monitoring"
            self.options = []
            self.recommended = None
            self.explanation = None
            self.approved = None
            self.plan_res = None
            self.impact = None
            self.est = sim.estimate(self.world, [], set(), False)
            self.workorders = []
            self.notifications = {}
            self.notif_summary = None
            self.samples = []
            self.selfservice = {"count": 0, "auto": 0, "recent": []}
            self.replan = None
            self.audit = []
            self.feed = []
            self.blocked = set()
            self.faults = {}
            self.weather_sim = {"dbz": 18.0, "gust": 14.0, "rain": 0.0, "lightning": 0, "target": None,
                                "cell_km": 120.0, "state": "clear"}
            self.detected = set()
            self.uncert = {}
            self.version = getattr(self, "version", 0) + 1
            self.kiosk_sessions = {}
            self.whatif = None
            self._pending_whatif = None
            self.last_vision = None
            self.city_weather = {}
        self.push({"type": "reset"})
        self.push_state()

    def push(self, evt):
        dead = []
        for q in list(self.listeners):
            try:
                q.put_nowait(evt)
            except Exception:
                dead.append(q)
        for q in dead:
            if q in self.listeners:
                self.listeners.remove(q)

    def push_state(self):
        with self.lock:
            self.version += 1
        self.push({"type": "state", "version": self.version})

    def pause(self, s):
        time.sleep(s / max(0.1, config.DEMO_SPEED))

    def say(self, agent, text, level="info", pause=0.7, data_=None):
        msg = {"type": "agent", "agent": agent, "text": text, "level": level, "t": hhmm(self.now), "ts": time.time()}
        if data_:
            msg["data"] = data_
        with self.lock:
            self.feed.append(msg)
            self.feed = self.feed[-120:]
        self.push(msg)
        self.pause(pause)

    def log(self, actor, action, detail=""):
        with self.lock:
            self.audit.append({"t": hhmm(self.now), "wall": time.strftime("%H:%M:%S"), "actor": actor,
                               "action": action, "detail": detail})

    # ------------------------------------------------------------------ telemetry & detection
    def _telemetry_loop(self):
        rnd = random.Random(7)
        while True:
            time.sleep(1.2)
            trigger = []
            with self.lock:
                for a in self.world["assets"]:
                    f = self.faults.get(a["id"])
                    base = a["nominal"]
                    if f:
                        f["p"] = min(1.0, f["p"] + 0.22)
                        base = a["nominal"] + (f["target"] - a["nominal"]) * f["p"]
                    a["value"] = round(base + rnd.gauss(0, a["noise"]), 3 if a["nominal"] < 10 else 1)
                    span = abs(a["threshold"] - a["nominal"])
                    dist = (a["value"] - a["threshold"]) if a["low_bad"] else (a["threshold"] - a["value"])
                    a["health"] = int(max(3, min(99, 100 * dist / span if span else 99)))
                    bad = (a["value"] < a["threshold"]) if a["low_bad"] else (a["value"] > a["threshold"])
                    a["alarm"] = bad
                    if bad and f and a["id"] not in self.detected:
                        self.detected.add(a["id"])
                        trigger.append(("asset", a["id"]))
                w = self.weather_sim
                if w["target"]:
                    for k in ("dbz", "gust", "rain", "cell_km"):
                        w[k] += (w["target"][k] - w[k]) * 0.35
                    w["lightning"] = int(w["target"]["lightning"] * min(1, max(0, (w["dbz"] - 30) / 20)))
                    if w["dbz"] >= 45 and "storm" not in self.detected:
                        self.detected.add("storm")
                        trigger.append(("storm", None))
                wpub = {k: (round(v, 1) if isinstance(v, float) else v) for k, v in w.items() if k != "target"}
                assets = [{k: a[k] for k in ("id", "name", "value", "health", "alarm", "unit", "metric", "site", "kind")}
                          for a in self.world["assets"]]
            self.push({"type": "telemetry", "assets": assets, "weather": wpub})
            for kind, ident in trigger:
                self.q.put(("detect", kind, ident))

    def _worker(self):
        while True:
            job = self.q.get()
            try:
                if job[0] == "detect":
                    self._pipeline_detect(job[1], job[2])
                elif job[0] == "dynamic":
                    self._pipeline_dynamic(job[1])
                elif job[0] == "custom":
                    self._pipeline_custom(job[1])
                elif job[0] == "approve":
                    self._pipeline_execute(*job[1:])
            except Exception as e:  # keep the demo alive
                import traceback
                traceback.print_exc()
                self.say("Supervisor", "Recovered from an internal error: %s" % e, "warn", 0.1)

    # ------------------------------------------------------------------ scenario injection
    def inject(self, name):
        with self.lock:
            if name == "storm":
                if "storm" in self.detected or self.weather_sim["target"]:
                    return False
                self.weather_sim["target"] = {"dbz": 54.0, "gust": 68.0, "rain": 38.0, "lightning": 46, "cell_km": 6.0}
                self.weather_sim["state"] = "severe"
            elif name == "ils":
                if "DEL-ILS-29" in self.faults:
                    return False
                self.faults["DEL-ILS-29"] = {"p": 0.0, "target": 18.0}
            elif name == "signal":
                if "RL-SIG-REW-42" in self.faults:
                    return False
                self.faults["RL-SIG-REW-42"] = {"p": 0.0, "target": 38.0}
            elif name in ("storm_clears", "repair_slip", "seats_sold"):
                self.q.put(("dynamic", name))
            else:
                return False
        if name in ("storm", "ils", "signal"):
            src = {"storm": "weather nowcast feed", "ils": "asset-health stream", "signal": "asset-health stream"}[name]
            self.log("Simulator", "Injected event", "%s via %s" % (name, src))
        return True

    # ------------------------------------------------------------------ pipelines
    def _disruption_for_storm(self):
        s = max(self.now + 20, to_min("17:00"))
        return {"id": "storm", "kind": "airport", "site": "DEL", "label": "Thunderstorm over DEL",
                "severity": "HIGH", "windows": [(s, s + 15, 0.6), (s + 15, s + 110, 0.0), (s + 110, s + 160, 0.5)],
                "reason": "storm"}

    def _pipeline_detect(self, kind, ident):
        with self.busy:
            self.stage_set("detecting")
            if kind == "storm":
                self.now = max(self.now, to_min("16:40"))
                live = llm.weather()
                w = self.weather_sim
                self.say("Sentinel", "Weather nowcast threshold crossed: reflectivity %d dBZ, gusts %d km/h, "
                         "cell %d km west of DEL moving east." % (w["dbz"], w["gust"], max(4, w["cell_km"])), "alert", 0.9)
                if live:
                    self.say("Sentinel", "Cross-checked live observation (OpenWeatherMap): Delhi %s°C, %s, wind %d km/h, "
                             "visibility %s km." % (live["temp"], live["desc"].lower(), live["wind_kmh"],
                                                    live["visibility_km"]), "info", 0.6)
                d = self._disruption_for_storm()
                self.say("Sentinel", "Disruption declared: SEV-HIGH thunderstorm. RWY 29/11 expected closed %s-%s, "
                         "reduced rate until %s." % (hhmm(d["windows"][1][0]), hhmm(d["windows"][1][1]),
                                                     hhmm(d["windows"][2][1])), "alert", 0.8)
                with self.lock:
                    self.disruptions = [x for x in self.disruptions if x["id"] != "storm"] + [d]
                    self.uncert["weather"] = 1.0
                self.log("Sentinel", "Disruption detected", d["label"])
                self.say("Supervisor", "Dispatching Fixer (post-storm runway inspection) and Ripple (impact).", "info", 0.5)
                self._create_wo("DEL-RWY-29", start=d["windows"][2][0])
            else:
                f = FAULTS[ident]
                asset = next(a for a in self.world["assets"] if a["id"] == ident)
                self.now = max(self.now, to_min("16:45") if f["key"] == "ils" else to_min("16:50"))
                self.say("Sentinel", "Asset-health anomaly on %s: %s %s %s (threshold %s). Health %d%%." % (
                    asset["name"], asset["metric"].lower(), asset["value"], asset["unit"], asset["threshold"],
                    asset["health"]), "alert", 0.9)
                self.say("Supervisor", "Infrastructure fault. Routing to Fixer for triage before impact analysis.", "info", 0.5)
                wo = self._create_wo(ident)
                rep = wo["repair"]
                if f["key"] == "ils":
                    d = {"id": "ils", "kind": "airport", "site": "DEL", "label": "ILS RWY 29 outage", "severity": "MED",
                         "windows": [(self.now, self.now + rep["p50"], f["factor"])], "repair": rep, "reason": "ils",
                         "wo": wo["id"]}
                else:
                    d = {"id": "signal", "kind": "rail", "routes": ["JP"], "label": "Signal failure Rewari (NDLS-JP)",
                         "severity": "MED", "start": self.now, "end": self.now + rep["p50"], "repair": rep,
                         "reason": "signal", "wo": wo["id"]}
                with self.lock:
                    self.disruptions = [x for x in self.disruptions if x["id"] != d["id"]] + [d]
                self.log("Sentinel", "Disruption detected", d["label"])
            self._analyse_and_plan(trigger="detect")

    def _create_wo(self, asset_id, start=None):
        f = FAULTS[asset_id]
        storm = any(d["id"] == "storm" for d in self.disruptions) or self.weather_sim["state"] == "severe"
        night = self.now >= to_min("19:00")
        parts = asset_id != "RL-SIG-REW-42"
        rep = estimate_repair(asset_id, storm, night, parts)
        start = start or self.now
        wo = {"id": "WO-%d" % (1042 + len(self.workorders)), "asset": asset_id, "title": f["title"],
              "classification": f["classification"], "priority": "P1" if asset_id != "DEL-RWY-29" else "P2",
              "skill": f["skill"], "parts": f["parts"], "steps": f["steps"], "impact": f["impact"],
              "created": hhmm(self.now), "start": start, "start_s": hhmm(start), "repair": rep,
              "p50_s": hhmm(start + rep["p50"]), "p90_s": hhmm(start + rep["p90"]), "status": "Assigned", "progress": 0,
              "diagnosis": None, "source": "engine"}
        asset = next((a for a in self.world["assets"] if a["id"] == asset_id), None)
        prompt = ("You are a maintenance triage agent for an airport/rail operator. Asset: %s. Telemetry: %s = %s %s "
                  "(alarm threshold %s). Weather: %s. Candidate causes: %s. Return JSON {\"diagnosis\": one sentence "
                  "most likely cause and why, \"first_action\": one short imperative sentence, \"risk\": one short "
                  "sentence}." % (f["title"], asset["metric"] if asset else "-", asset["value"] if asset else "-",
                                  asset["unit"] if asset else "", asset["threshold"] if asset else "-",
                                  "thunderstorm" if storm else "fair", "; ".join(f["causes"])))
        self.say("Fixer", "Triage: %s. Classified as %s." % (f["title"], f["classification"]), "info", 0.6)
        out = llm.gemini(prompt)
        if isinstance(out, dict) and out.get("diagnosis"):
            wo["diagnosis"] = out
            wo["source"] = "gemini"
        else:
            wo["diagnosis"] = {"diagnosis": "Most likely %s, given the %s pattern and %s." % (
                f["causes"][0].lower(), "sudden" if asset_id != "DEL-RWY-29" else "post-storm",
                "active thunderstorm" if storm else "dry conditions"),
                "first_action": f["steps"][0], "risk": f["impact"]}
        with self.lock:
            self.workorders.append(wo)
        self.say("Fixer", "%s raised (%s, %s). Repair window P50 %s, P90 %s, from 25 similar past repairs "
                 "(k-NN on weather, time of day, parts on site)." % (wo["id"], wo["priority"], f["skill"], wo["p50_s"],
                                                                    wo["p90_s"]), "success", 0.8,
                 {"wo": wo["id"]})
        self.log("Fixer", "Work order created", "%s %s" % (wo["id"], f["title"]))
        self.push_state()
        return wo

    def stage_set(self, s):
        with self.lock:
            self.stage = s
        self.push({"type": "stage", "stage": s})

    def _analyse_and_plan(self, trigger="detect", reason_text=None):
        # ---------------- Ripple
        self.stage_set("assessing")
        self.say("Ripple", "Building the cascade graph: %d trips, %d bookings, %d crew pairings, %d aircraft rotations." % (
            len(self.world["trips"]), len(self.world["pax"]), len(self.world["crews"]),
            sum(1 for t in self.world["trips"].values() if t.get("inbound"))), "info", 0.8)
        with self.lock:
            dis = list(self.disruptions)
            base = sim.simulate(self.world, dis, self.now, {"reserves": False}, self.blocked)
            if self.approved:  # the approved plan stays live until a new decision
                cur = sim.simulate(self.world, dis, self.now, self.approved["spec"], self.blocked)
                self.est, self.plan_res = cur["est"], cur
            else:
                self.est = base["est"]
            self.impact = self._impact_view(base)
        self.push_state()
        m = base["metrics"]
        self.say("Ripple", "If we do nothing: %d trips disrupted, %s travellers affected, average delay %d min." % (
            m["trips_affected"], format(m["pax_affected"], ","), m["avg_delay"]), "alert", 0.9)
        self.say("Ripple", "%d connections at DEL will be missed, %d crews will breach FDTL duty limits, %d priority "
                 "travellers (premium / special needs) affected." % (m["missed_connections"], m["crew_breaches"],
                                                                     m["priority_affected"]), "alert", 0.9)
        # ---------------- Pathfinder
        self.stage_set("planning")
        self.say("Pathfinder", "Generating recovery options under slot, seat-inventory, MCT (60 min), rail-transfer and "
                 "crew-duty constraints...", "info", 0.9)
        with self.lock:
            opts = sim.build_options(self.world, dis, self.now, self.blocked, self.uncert)
        rec = self._recommend(opts)
        for o in opts:
            m = o["metrics"]
            self.say("Pathfinder", "Option %s, %s: cost Rs %sL, %d%% of disrupted travellers protected same day, "
                     "%d missed connections, %d crew breaches unresolved, confidence %d%%." % (
                         o["id"], o["name"], m["cost_lakh"], m["protected_pct"], m["missed_connections"],
                         m["crew_unresolved"], o["confidence"] * 100), "info", 0.6)
        self.say("Pathfinder", "Asking Gemini to explain the trade-offs for the controller..."
                 if llm.gemini_on() else "Writing trade-off explanation (Gemini offline, using built-in explainer)...",
                 "info", 0.2)
        expl = self._explain(opts, rec, reason_text)
        with self.lock:
            prev = self.approved
            self.whatif, self._pending_whatif = None, None
            self.options = opts
            self.recommended = rec
            self.explanation = expl
            if trigger != "detect" and prev:
                self.replan = self._delta(prev, opts, reason_text)
            elif trigger != "detect":
                self.replan = {"reason": reason_text, "delta": None}
        self.say("Pathfinder", "Recommended: Option %s (%s). %s" % (rec, next(o["name"] for o in opts if o["id"] == rec),
                                                                    expl.get("headline", "")), "success", 0.6)
        self.stage_set("awaiting_approval")
        self.say("Supervisor", "Plan ready. Waiting for controller approval. No action is taken without a human decision.",
                 "info", 0.1)
        self.push_state()

    def _impact_view(self, res):
        trips, pax, crews = self.world["trips"], self.world["pax"], self.world["crews"]
        prio = []
        missed = []
        for p in pax.values():
            last = p["legs"][-1]
            e = res["est"][last]
            hit = (e.get("cancelled") or (e["delay"] or 0) >= 15 or p["id"] in res["assign"])
            if not hit:
                continue
            if p["tier"] in ("Platinum", "Gold") or p["need"]:
                prio.append({"pnr": p["pnr"], "name": p["name"], "tier": p["tier"], "need": p["need"],
                             "trip": trips[last]["label"], "dest": trips[last]["dest"], "delay": e["delay"],
                             "lang": p["lang"], "conn": len(p["legs"]) > 1})
            if len(p["legs"]) > 1 and p["id"] in res["assign"]:
                l1, l2 = p["legs"]
                missed.append({"pnr": p["pnr"], "name": p["name"], "from": trips[l1]["label"], "to": trips[l2]["label"],
                               "dest": trips[l2]["dest"], "short": int(res["est"][l1]["arr"] + 60 - res["est"][l2]["dep"])})
        prio.sort(key=lambda x: (0 if x["need"] else 1, x["tier"] != "Platinum", -(x["delay"] or 0)))
        crew = []
        for b in res["breaches"]:
            c = crews[b["crew"]]
            t = trips[b["trip"]]
            crew.append({"crew": c["id"], "captain": c["captain"], "trip": t["label"], "over": b["over"],
                         "limit": c["limit"], "pax": t["booked"], "mode": t["mode"]})
        return {"metrics": res["metrics"], "priority": prio[:60], "priority_total": len(prio), "missed": missed[:60],
                "crew": crew}

    WEIGHTS = {"cost": 0.25, "delay": 0.2, "protect": 0.3, "crew": 0.25}

    def _recommend(self, opts, w=None):
        w = w or self.WEIGHTS
        keys = {"cost": lambda m: m["cost_lakh"], "delay": lambda m: m["flight_delay_min"],
                "protect": lambda m: m["missed_connections"] + m["unprotected"] * 2,
                "crew": lambda m: m["crew_unresolved"]}
        scores = {o["id"]: 0.0 for o in opts}
        for k, fn in keys.items():
            vals = [fn(o["metrics"]) for o in opts]
            lo, hi = min(vals), max(vals)
            for o, v in zip(opts, vals):
                scores[o["id"]] += w[k] * (1 - ((v - lo) / (hi - lo) if hi > lo else 0))
        for o in opts:
            o["score"] = round(scores[o["id"]] * 0.85 + o["confidence"] * 0.15, 3)
        return max(opts, key=lambda o: o["score"])["id"]

    def _explain(self, opts, rec, reason_text=None):
        brief = [{"id": o["id"], "name": o["name"], "confidence": o["confidence"], **{k: o["metrics"][k] for k in (
            "cost_lakh", "avg_delay", "flight_delay_min", "protected_pct", "missed_connections", "crew_unresolved",
            "cancelled", "by_rail", "unprotected", "priority_affected")}} for o in opts]
        dis = [d["label"] for d in self.disruptions]
        prompt = ("You are Pathfinder, an airline & rail operations recovery advisor. Disruptions: %s.%s Recovery options "
                  "(cost in INR lakh; avg_delay = minutes per affected traveller; flight_delay_min = total flight delay "
                  "minutes; protected_pct = disrupted travellers with a same-day option): %s. The scoring engine recommends "
                  "option %s. Write for a busy operations controller. Return JSON with keys: headline (max 18 words, why "
                  "%s), rationale (2 sentences), tradeoffs (object keyed by option id; each value has pros (array of 2 "
                  "short strings) and cons (array of 2 short strings)), risks (array of 2 short strings), "
                  "watch (one sentence: which new information would change the recommendation)." % (
                      "; ".join(dis), (" Update: " + reason_text) if reason_text else "", json.dumps(brief), rec, rec))
        out = llm.gemini(prompt)
        if isinstance(out, dict) and out.get("headline") and isinstance(out.get("tradeoffs"), dict):
            out["source"] = "gemini"
            return out
        return self._explain_fallback(opts, rec)

    def _explain_fallback(self, opts, rec):
        by = {o["id"]: o for o in opts}
        r = by[rec]
        m = r["metrics"]
        cheapest = min(opts, key=lambda o: o["metrics"]["cost_lakh"])
        safest = min(opts, key=lambda o: (o["metrics"]["crew_unresolved"], o["metrics"]["missed_connections"]))
        tr = {}
        for o in opts:
            om = o["metrics"]
            pros, cons = [], []
            if o is cheapest:
                pros.append("Lowest total cost (Rs %sL)" % om["cost_lakh"])
            if om["cancelled"] == 0:
                pros.append("No cancellations, so every booking flies")
            if om["by_rail"]:
                pros.append("%d short-haul travellers moved to rail, freeing runway slots" % om["by_rail"])
            if o is safest:
                pros.append("Fewest crew breaches and missed connections")
            if om["protected_pct"] >= max(x["metrics"]["protected_pct"] for x in opts):
                pros.append("Highest same-day protection (%s%%)" % om["protected_pct"])
            if om["crew_unresolved"] > 2:
                cons.append("%d crews breach duty limits, risking late cancellations" % om["crew_unresolved"])
            if om["avg_delay"] == max(x["metrics"]["avg_delay"] for x in opts):
                cons.append("Longest average journey delay (%d min)" % om["avg_delay"])
            if om["missed_connections"] == max(x["metrics"]["missed_connections"] for x in opts):
                cons.append("Most missed connections (%d)" % om["missed_connections"])
            if om["cancelled"]:
                cons.append("%d flights consolidated or replaced" % om["cancelled"])
            if om["cost_lakh"] == max(x["metrics"]["cost_lakh"] for x in opts):
                cons.append("Highest cost (Rs %sL)" % om["cost_lakh"])
            tr[o["id"]] = {"pros": (pros or ["Balanced outcome"])[:2], "cons": (cons or ["Moderate on every metric"])[:2]}
        return {"headline": "%s protects %s%% of disrupted travellers with %d unresolved crew breaches at Rs %sL." % (
            r["name"], m["protected_pct"], m["crew_unresolved"], m["cost_lakh"]),
            "rationale": "Option %s scores best across cost, flight delay, passenger protection and crew legality under "
                         "the current weights. Its confidence of %d%% reflects storm-timing and repair-window "
                         "uncertainty." % (rec, r["confidence"] * 100),
            "tradeoffs": tr,
            "risks": ["Storm may last longer than the nowcast and extend the closure",
                      "Seat inventory on late flights is tight for rebooking"],
            "watch": "An earlier runway reopening or a change in the repair ETA will trigger automatic re-planning.",
            "source": "engine"}

    def _delta(self, prev, opts, reason_text):
        old = prev["metrics"]
        same = next((o for o in opts if o["id"] == prev["option"]), None)
        if not same:
            return {"reason": reason_text, "delta": None}
        nm = same["metrics"]
        keys = [("cost_lakh", "Cost (Rs L)"), ("missed_connections", "Missed connections"),
                ("crew_unresolved", "Crew breaches"), ("protected_pct", "Protected %"), ("avg_delay", "Avg delay (min)")]
        return {"reason": reason_text, "option": prev["option"],
                "delta": [{"label": lab, "old": old[k], "new": nm[k]} for k, lab in keys],
                "recommended": self.recommended}

    # ------------------------------------------------------------------ approval & execution
    def preview(self, option_id, excluded):
        with self.lock:
            o = next((x for x in self.options if x["id"] == option_id), None)
            if not o:
                return None
            spec = sim.apply_overrides(o["spec"], excluded)
            res = sim.simulate(self.world, self.disruptions, self.now, spec, self.blocked)
            conf, factors = sim.confidence(self.world, self.disruptions, res, spec, self.uncert)
            return {"metrics": res["metrics"], "confidence": conf, "factors": factors}

    def approve(self, option_id, excluded, reason, controller):
        with self.lock:
            if self.stage != "awaiting_approval":
                return False, "No plan awaiting approval"
            o = next((x for x in self.options if x["id"] == option_id), None)
            if not o:
                return False, "Unknown option"
            self.stage = "executing"
        self.q.put(("approve", option_id, list(excluded or []), reason or "", controller or "Controller"))
        return True, "ok"

    def _pipeline_execute(self, option_id, excluded, reason, controller):
        with self.busy:
            with self.lock:
                o = next(x for x in self.options if x["id"] == option_id)
                spec = sim.apply_overrides(o["spec"], excluded)
                res = sim.simulate(self.world, self.disruptions, self.now, spec, self.blocked)
                conf, factors = sim.confidence(self.world, self.disruptions, res, spec, self.uncert)
                override = bool(excluded) or option_id != self.recommended
                self.approved = {"option": option_id, "name": o["name"], "excluded": excluded, "reason": reason,
                                 "controller": controller, "t": hhmm(self.now), "metrics": res["metrics"],
                                 "confidence": conf, "override": override, "spec": spec}
                self.plan_res = res
                self.est = res["est"]
                self.replan = None
            self.stage_set("executing")
            self.log(controller, "Approved plan" + (" with override" if override else ""),
                     "Option %s %s%s%s" % (option_id, o["name"],
                                           (", excluded: " + ", ".join(excluded)) if excluded else "",
                                           (", reason: " + reason) if reason else ""))
            self.say("Supervisor", "Controller %s approved Option %s%s. Executing." % (
                controller, option_id, " (override applied)" if override else ""), "success", 0.6)
            m = res["metrics"]
            if res["cancelled"]:
                self.say("Pathfinder", "Schedule updated: %d flights consolidated or replaced, %d slots re-sequenced, "
                         "%d reserve crews called out." % (len(res["cancelled"]), m["flights_delayed"], m["reserves_used"]),
                         "info", 0.6)
            self.push_state()
            self._herald(res)
            self.stage_set("recovering")
            self.say("Supervisor", "Recovery in progress. Watching feeds for changes; any new event triggers re-planning.",
                     "info", 0.1)
            self.push_state()
            threading.Thread(target=self._auto_selfservice, daemon=True).start()

    def _reason_key(self):
        reasons = [d.get("reason", d["id"]) for d in self.disruptions]
        for r in ("storm", "fog", "ils", "signal", "strike", "other"):
            if r in reasons:
                return r
        return "other"

    def _herald(self, res):
        self.say("Herald", "Composing personalised notifications in each traveller's language and channel...", "info", 0.7)
        trips, pax = self.world["trips"], self.world["pax"]
        reason = self._reason_key()
        notes = {}
        by_ch, by_lang, prio = {}, {}, 0
        for p in pax.values():
            a = res["assign"].get(p["id"])
            last = p["legs"][-1]
            e = res["est"][last]
            if a:
                kind = "none" if a["trip"] is None else ("rail" if a["mode"] == "train" and trips[a["orig_trip"]]["mode"] == "flight" else "rebooked")
            elif (e["delay"] or 0) >= 30:
                kind = "delayed"
            else:
                continue
            n = self._compose(p, kind, a, res, reason)
            notes[p["id"]] = n
            by_ch[p["channel"]] = by_ch.get(p["channel"], 0) + 1
            by_lang[p["lang"]] = by_lang.get(p["lang"], 0) + 1
            if p["tier"] in ("Platinum", "Gold") or p["need"]:
                prio += 1
        # personalised samples (Gemini) for a few priority travellers
        pr = [pax[pid] for pid in notes if pax[pid]["need"] or pax[pid]["tier"] == "Platinum"]
        pr.sort(key=lambda p: (p["lang"] == "en", p["need"] is None))
        picks = []
        seen_lang = set()
        for p in pr:
            if p["lang"] not in seen_lang:
                picks.append(p)
                seen_lang.add(p["lang"])
            if len(picks) == 4:
                break
        if llm.gemini_on() and picks:
            self.say("Herald", "Asking Gemini to personalise messages for %d priority travellers..." % len(picks), "info", 0.2)
            payload = [{"id": p["id"], "name": p["name"].split()[0], "language": i18n.LANGS[p["lang"]], "tier": p["tier"],
                        "special_need": p["need"], "base_message": notes[p["id"]]["text"]} for p in picks]
            out = llm.gemini("Rewrite each traveller message warmly and clearly in the given language (max 60 words), "
                             "keep every fact, flight/train number, time and link unchanged, acknowledge their tier or "
                             "special need with a concrete assistance promise (e.g. wheelchair at the gate, priority "
                             "lounge access). Return JSON {\"messages\": [{\"id\":..., \"text\":...}]}. Input: %s" %
                             json.dumps(payload, ensure_ascii=False))
            if isinstance(out, dict) and isinstance(out.get("messages"), list):
                for mmsg in out["messages"]:
                    if mmsg.get("id") in notes and mmsg.get("text"):
                        notes[mmsg["id"]]["text"] = mmsg["text"]
                        notes[mmsg["id"]]["personalised"] = "gemini"
        samples = []
        for p in picks:
            samples.append(self._sample(p, notes[p["id"]]))
        for kind in ("rail", "rebooked", "delayed", "none"):
            for pid, n in notes.items():
                if n["kind"] == kind and pid not in [s["pid"] for s in samples]:
                    samples.append(self._sample(pax[pid], n))
                    break
        with self.lock:
            self.notifications = notes
            self.samples = samples[:8]
            self.notif_summary = {"total": len(notes), "by_channel": by_ch, "by_lang": by_lang, "priority": prio,
                                  "t": hhmm(self.now)}
        self.push_state()
        self.say("Herald", "Sent %s notifications: %s. Languages: %s." % (
            format(len(notes), ","), ", ".join("%s %s" % (v, k) for k, v in sorted(by_ch.items(), key=lambda x: -x[1])),
            ", ".join("%s %s" % (i18n.LANGS[k], v) for k, v in sorted(by_lang.items(), key=lambda x: -x[1]))),
            "success", 0.6, {"summary": self.notif_summary})
        self.log("Herald", "Notifications dispatched", "%d travellers" % len(notes))

    def _sample(self, p, n):
        return {"pid": p["id"], "pnr": p["pnr"], "name": p["name"], "lang": p["lang"], "channel": p["channel"],
                "tier": p["tier"], "need": p["need"], "kind": n["kind"], "text": n["text"],
                "personalised": n.get("personalised")}

    def _compose(self, p, kind, a, res, reason):
        trips = self.world["trips"]
        lang = p["lang"]
        last = trips[p["legs"][-1]]
        first = trips[p["legs"][0]]
        link = "rr.link/%s" % p["pnr"]
        e_last = res["est"][last["id"]]
        status = i18n.STATUS["cancelled"][lang] if e_last.get("cancelled") else i18n.STATUS["missed"][lang]
        kw = {"name": p["name"].split()[0], "reason": i18n.REASON[reason][lang], "mode": i18n.MODE[last["mode"]][lang],
              "trip": last["label"], "orig": last["orig"], "dest": last["dest"], "status": status, "link": link}
        new_trip = None
        if kind in ("rebooked", "rail"):
            nt = trips[a["trip"]]
            new_trip = nt["id"]
            kw.update(new=nt["label"], time=hhmm(res["est"][nt["id"]]["dep"]))
            if len(p["legs"]) > 1 and not e_last.get("cancelled"):
                kw.update(trip=first["label"], orig=first["orig"], dest=last["dest"])
        elif kind == "delayed":
            if last["dep"] < self.now:  # already airborne: report the arrival time
                kw.update(time=hhmm(e_last["arr"]), old=hhmm(last["arr"]))
            else:
                kw.update(time=hhmm(e_last["dep"]), old=hhmm(last["dep"]))
        text = i18n.t(i18n.NOTIFY, kind, lang, **kw)
        return {"kind": kind, "text": text, "lang": lang, "channel": p["channel"], "new_trip": new_trip, "chosen": None}

    def _auto_selfservice(self):
        """Simulate travellers responding to notifications (self-service adoption curve)."""
        with self.lock:
            total = len(self.notifications)
        target = int(total * 0.36)
        for i in range(24):
            time.sleep(0.9)
            with self.lock:
                if self.stage not in ("recovering",):
                    return
                inc = int(target * (math.sin((i + 1) / 24 * math.pi / 2) ** 2)) - self.selfservice["auto"]
                self.selfservice["auto"] += max(0, inc)
                self.selfservice["count"] += max(0, inc)
            self.push({"type": "selfservice", "count": self.selfservice["count"]})

    # ------------------------------------------------------------------ dynamic re-planning
    def _pipeline_dynamic(self, name):
        with self.busy:
            if not self.disruptions:
                self.say("Sentinel", "No active disruption to update.", "warn", 0.1)
                return
            self.now += 20
            reason = None
            if name == "storm_clears":
                with self.lock:
                    d = next((x for x in self.disruptions if x["id"] == "storm"), None)
                if not d:
                    self.say("Sentinel", "No storm active.", "warn", 0.1)
                    return
                with self.lock:
                    w = d["windows"]
                    closed_end = max(w[1][0] + 30, w[1][1] - 45)
                    d["windows"] = [w[0], (w[1][0], closed_end, 0.0), (closed_end, closed_end + 25, 0.7)]
                    self.uncert["weather"] = 0.5
                    self.weather_sim["target"] = {"dbz": 22.0, "gust": 20.0, "rain": 2.0, "lightning": 0, "cell_km": 60.0}
                    self.weather_sim["state"] = "clearing"
                reason = "Storm cell weakening; runway reopening %s, 45 min earlier than forecast" % hhmm(closed_end)
                self.say("Sentinel", "Nowcast update: cell weakening fast. " + reason + ".", "success", 0.8)
            elif name.startswith("repair_slip") or name.startswith("repair_done"):
                wo_id = name.split(":", 1)[1] if ":" in name else None
                name = name.split(":", 1)[0]
                with self.lock:
                    d = next((x for x in self.disruptions if x.get("repair") and (wo_id is None or x.get("wo") == wo_id)), None)
                if not d:
                    self.say("Sentinel", "No infrastructure repair in progress.", "warn", 0.1)
                    return
                wo = next(w for w in self.workorders if w["id"] == d["wo"])
                with self.lock:
                    if name == "repair_slip":
                        extra = 60
                        wo["repair"] = dict(wo["repair"], p50=wo["repair"]["p50"] + extra, p90=wo["repair"]["p90"] + extra)
                        wo["status"] = "In progress, delayed (part from store)"
                        wo["progress"] = 35
                        reason = "%s repair ETA slipped by 60 min (spare part)" % d["label"]
                    else:
                        wo["repair"] = dict(wo["repair"], p50=max(10, self.now - wo["start"]), p90=max(15, self.now - wo["start"]))
                        wo["status"] = "Completed"
                        wo["progress"] = 100
                        self.faults.pop(wo["asset"], None)
                        reason = "%s repaired and restored to service" % d["label"]
                    wo["p50_s"] = hhmm(wo["start"] + wo["repair"]["p50"])
                    wo["p90_s"] = hhmm(wo["start"] + wo["repair"]["p90"])
                    d["repair"] = wo["repair"]
                    end = wo["start"] + wo["repair"]["p50"]
                    if d["kind"] == "airport":
                        d["windows"] = [(d["windows"][0][0], end, d["windows"][0][2])]
                    else:
                        d["end"] = end
                    if name == "repair_done":
                        self.disruptions = [x for x in self.disruptions if x is not d]
                self.say("Fixer", reason + (". New window P50 %s." % wo["p50_s"] if name == "repair_slip" else "."),
                         "warn" if name == "repair_slip" else "success", 0.8)
                if not self.disruptions:
                    with self.lock:
                        spec = self.approved["spec"] if self.approved else {}
                        res = sim.simulate(self.world, [], self.now, spec, self.blocked)
                        self.est = res["est"]
                        if self.approved:
                            self.plan_res = res
                        self.replan = None
                    self.log("Supervisor", "All disruptions cleared", reason)
                    self.say("Supervisor", "All disruptions cleared. Network back to normal operations; Herald keeps "
                             "travellers updated.", "success", 0.1)
                    self.stage_set("recovering" if self.approved else "monitoring")
                    self.push_state()
                    return
            elif name == "seats_sold":
                with self.lock:
                    self.blocked.add("BOM")
                reason = "Seat inventory on remaining DEL-BOM flights sold out (corporate group booking)"
                self.say("Sentinel", "Inventory feed: " + reason + ".", "warn", 0.8)
            self.log("Sentinel", "Conditions changed", reason or name)
            self.say("Supervisor", "Conditions changed. Triggering dynamic re-planning; the current plan stays active "
                     "until the controller approves a change.", "info", 0.6)
            self._analyse_and_plan(trigger="dynamic", reason_text=reason)

    def advance_wo(self, wo_id):
        with self.lock:
            wo = next((w for w in self.workorders if w["id"] == wo_id), None)
            if not wo:
                return False
            flow = ["Assigned", "En route", "In progress", "Testing"]
            if wo["status"] in flow and flow.index(wo["status"]) < len(flow) - 1:
                wo["status"] = flow[flow.index(wo["status"]) + 1]
                wo["progress"] = {"En route": 15, "In progress": 45, "Testing": 85}[wo["status"]]
                self.log("Fixer", "Work order updated", "%s -> %s" % (wo_id, wo["status"]))
                self.push_state()
                return True
        if wo["status"] == "Testing" or wo["status"].startswith("In progress, delayed"):
            if wo["asset"] in FAULTS and FAULTS[wo["asset"]]["key"] in ("ils", "signal"):
                self.q.put(("dynamic", "repair_done:" + wo_id))
            else:
                with self.lock:
                    wo["status"], wo["progress"] = "Completed", 100
                self.push_state()
            return True
        return False

    # ------------------------------------------------------------------ traveller self-service
    def traveller(self, pnr):
        with self.lock:
            pid = self.pnr_index.get((pnr or "").upper().strip())
            if not pid:
                return None
            p = self.world["pax"][pid]
            trips = self.world["trips"]
            est = self.est
            legs = [self._trip_view(trips[l], est) for l in p["legs"]]
            n = self.notifications.get(pid)
            return {"pnr": p["pnr"], "name": p["name"], "tier": p["tier"], "need": p["need"], "lang": p["lang"],
                    "channel": p["channel"], "phone": p["phone"], "legs": legs, "notification": n,
                    "options": self._pax_options(p), "stage": self.stage,
                    "reason": self._reason_key() if self.disruptions else None}

    def _trip_view(self, t, est):
        e = est.get(t["id"], {})
        return {"id": t["id"], "label": t["label"], "mode": t["mode"], "orig": t["orig"], "dest": t["dest"],
                "orig_name": data.node(t["orig"])[0], "dest_name": data.node(t["dest"])[0],
                "dep_s": hhmm(t["dep"]), "arr_s": hhmm(t["arr"]),
                "est_dep_s": hhmm(e["dep"]) if e.get("dep") is not None else "-",
                "est_arr_s": hhmm(e["arr"]) if e.get("arr") is not None else "-",
                "status": e.get("status", "on_time"), "delay": e.get("delay", 0)}

    def _pax_options(self, p):
        trips, est = self.world["trips"], self.est
        last = trips[p["legs"][-1]]
        n = self.notifications.get(p["id"])
        loc = "DEL" if len(p["legs"]) > 1 else last["orig"]
        e_last = est.get(last["id"], {})
        earliest = (est[p["legs"][0]]["arr"] + 60) if len(p["legs"]) > 1 and est[p["legs"][0]].get("arr") else last["dep"]
        opts = []
        if n and n.get("new_trip"):
            t = trips[n["new_trip"]]
            opts.append(dict(self._trip_view(t, est), kind="recommended", note="Already held for you"))
        elif not e_last.get("cancelled"):
            opts.append(dict(self._trip_view(last, est), kind="keep", note="Stay on your booking"))
        seen = {o["id"] for o in opts}
        alts = [t for t in trips.values() if t["orig"] == loc and t["dest"] == last["dest"] and t["id"] not in seen
                and not est.get(t["id"], {}).get("cancelled") and t["cap"] - t["booked"] > 0
                and est[t["id"]]["dep"] >= earliest and not (t["dest"] in self.blocked and t["orig"] == "DEL")]
        alts.sort(key=lambda t: est[t["id"]]["arr"])
        for t in alts[:2]:
            opts.append(dict(self._trip_view(t, est), kind="alternative", note="Free change"))
        if loc in RAIL_EQUIV and last["dest"] in RAIL_EQUIV:
            st = RAIL_EQUIV[last["dest"]]
            rails = [t for t in trips.values() if t["mode"] == "train" and t["dest"] == st and t["id"] not in seen
                     and t["cap"] - t["booked"] > 0 and est[t["id"]]["dep"] >= earliest + 75]
            rails.sort(key=lambda t: est[t["id"]]["arr"])
            for t in rails[:1]:
                opts.append(dict(self._trip_view(t, est), kind="rail", note="Shuttle from T3 Gate 6 included"))
        opts.append({"id": "REFUND", "kind": "refund", "label": "Full refund", "note": "Unused segment, 5-7 days"})
        return opts

    def choose(self, pnr, trip_id, channel="app"):
        with self.lock:
            pid = self.pnr_index.get((pnr or "").upper())
            if not pid:
                return None
            p = self.world["pax"][pid]
            n = self.notifications.get(pid) or {"kind": "self", "text": "", "lang": p["lang"], "channel": channel,
                                                 "new_trip": None}
            if trip_id != "REFUND" and trip_id in self.world["trips"]:
                old = n.get("new_trip")
                if old and old != trip_id and old in self.world["trips"]:
                    self.world["trips"][old]["booked"] -= 1
                if old != trip_id:
                    self.world["trips"][trip_id]["booked"] += 1
                n["new_trip"] = trip_id
            n["chosen"] = trip_id
            self.notifications[pid] = n
            self.selfservice["count"] += 1
            t = self.world["trips"].get(trip_id)
            item = {"pnr": p["pnr"], "name": p["name"], "choice": t["label"] if t else "Refund", "via": channel,
                    "t": time.strftime("%H:%M:%S")}
            self.selfservice["recent"] = ([item] + self.selfservice["recent"])[:12]
        self.push({"type": "selfservice", "count": self.selfservice["count"], "item": item})
        self.say("Herald", "%s (%s) self-served via %s: %s." % (p["name"], p["pnr"], channel, item["choice"]), "success", 0.05)
        self.log(p["name"], "Self-service choice", "%s -> %s via %s" % (p["pnr"], item["choice"], channel))
        ticket = None
        if t:
            ticket = self._trip_view(t, self.est)
        return {"ok": True, "ticket": ticket, "choice": item["choice"]}

    def sample_pnrs(self):
        with self.lock:
            out = []
            src = self.samples if self.samples else []
            for s in src:
                out.append({"pnr": s["pnr"], "name": s["name"], "lang": s["lang"], "tier": s["tier"], "need": s["need"],
                            "kind": s["kind"]})
            if len(out) < 6:
                for p in list(self.world["pax"].values())[::997]:
                    if len(out) >= 8:
                        break
                    out.append({"pnr": p["pnr"], "name": p["name"], "lang": p["lang"], "tier": p["tier"],
                                "need": p["need"], "kind": None})
            return out

    # ------------------------------------------------------------------ kiosk (voice / chat agent)
    def kiosk(self, session, lang, text):
        lang = lang if lang in i18n.LANGS else "en"
        s = self.kiosk_sessions.setdefault(session or "default", {"pnr": None, "offer": None})
        raw = text or ""
        norm = raw.lower()
        pnr = self._extract_pnr(raw)
        if pnr:
            s["pnr"] = pnr
        intent = self._intent(norm)
        reply, action = None, None
        if llm.gemini_on() and raw.strip():
            ctx = self.traveller(s["pnr"]) if s["pnr"] else None
            brief = None
            if ctx:
                brief = {"name": ctx["name"], "legs": ctx["legs"], "options": [
                    {k: o.get(k) for k in ("id", "kind", "label", "est_dep_s", "dest")} for o in ctx["options"]],
                    "offer_pending": s["offer"]}
            system = ("You are the voice of a travel-disruption help kiosk at Delhi airport. Always reply in %s only, "
                      "at most 45 words, plain spoken sentences (no lists, no markdown, no instructions, no stage directions), "
                      "friendly and concise because the reply is read aloud. Determine the traveller's intent among "
                      "[pnr, status, rebook, train, refund, confirm, help, other]. If a booking is known and they want to "
                      "change or go by train, offer the best matching option id from the context. If they confirm a "
                      "pending offer, say it's done. Return JSON {\"intent\": ..., \"option_id\": id or null, "
                      "\"reply\": the exact words to say}." % i18n.LANGS[lang])
            out = llm.gemini("Booking context: %s\nTraveller said: %s" % (
                json.dumps(brief, ensure_ascii=False) if brief else "none yet", raw), system=system)
            if isinstance(out, dict) and isinstance(out.get("reply"), str):
                r_ = re.sub(r"[*_#`]+", "", out["reply"]).strip()
                r_ = re.sub(r"^\s*(\(|\[)[^)\]]{0,80}(\)|\])\s*", "", r_)  # drop leading stage directions
                out["reply"] = r_
            if isinstance(out, dict) and out.get("reply"):
                intent = out.get("intent") or intent
                reply = out["reply"]
                if out.get("option_id") and intent in ("rebook", "train", "status"):
                    s["offer"] = out["option_id"]
        if not s["pnr"]:
            return {"reply": reply or i18n.t(i18n.KIOSK, "hello" if not pnr else "not_found", lang), "intent": intent,
                    "pnr": None, "source": "gemini" if reply else "engine"}
        ctx = self.traveller(s["pnr"])
        if not ctx:
            s["pnr"] = None
            return {"reply": i18n.t(i18n.KIOSK, "not_found", lang), "intent": "pnr", "pnr": None, "source": "engine"}
        opts = ctx["options"]
        if intent == "confirm" and s["offer"]:
            res = self.choose(s["pnr"], s["offer"], channel="voice kiosk")
            t = res.get("ticket") if res else None
            action = {"type": "confirmed", "ticket": t}
            if not reply:
                reply = i18n.t(i18n.KIOSK, "confirmed", lang, new=t["label"] if t else "", time=t["est_dep_s"] if t else "")
            s["offer"] = None
        elif intent == "refund":
            self.choose(s["pnr"], "REFUND", channel="voice kiosk")
            action = {"type": "refund"}
            reply = reply or i18n.t(i18n.KIOSK, "refund", lang)
        else:
            pick = None
            if intent == "train":
                pick = next((o for o in opts if o["kind"] == "rail"), None)
            if not pick:
                pick = next((o for o in opts if o["kind"] in ("recommended", "alternative")), None)
            if s["offer"] and not reply:
                pick = next((o for o in opts if o.get("id") == s["offer"]), pick)
            last = ctx["legs"][-1]
            n = ctx["notification"]
            if not reply and n and n.get("chosen") and n["chosen"] != "REFUND" and intent not in ("train", "rebook"):
                tv = self._trip_view(self.world["trips"][n["chosen"]], self.est)
                reply = i18n.t(i18n.KIOSK, "confirmed", lang, new=tv["label"], time=tv["est_dep_s"])
                pick = None
            if not reply:
                if last["status"] == "on_time" and not ctx["notification"]:
                    reply = i18n.t(i18n.KIOSK, "ok", lang)
                else:
                    offer = i18n.t(i18n.KIOSK, "offer", lang, new=pick["label"], time=pick["est_dep_s"]) if pick else \
                        i18n.t(i18n.KIOSK, "help", lang)
                    if intent == "train" and not any(o["kind"] == "rail" for o in opts):
                        offer = i18n.t(i18n.KIOSK, "no_train", lang, offer=offer)
                    st = {"cancelled": i18n.STATUS["cancelled"][lang]}.get(last["status"])
                    if not st:
                        st = {"en": "delayed to %s" % last["est_dep_s"], "hi": "%s तक लेट है" % last["est_dep_s"],
                              "ta": "%s வரை தாமதம்" % last["est_dep_s"], "te": "%s వరకు ఆలస్యం" % last["est_dep_s"]}[lang] \
                            if last["status"] == "delayed" else {"en": "on time", "hi": "समय पर है", "ta": "சரியான நேரத்தில்",
                                                                 "te": "సమయానికి ఉంది"}[lang]
                    reply = i18n.t(i18n.KIOSK, "status", lang, name=ctx["name"].split()[0],
                                   mode=i18n.MODE[last["mode"]][lang], trip=last["label"], dest=last["dest_name"],
                                   status=st, offer=offer)
            if pick and not s["offer"]:
                s["offer"] = pick["id"]
            action = {"type": "offer", "option": next((o for o in opts if o.get("id") == s["offer"]), None)}
        return {"reply": reply, "intent": intent, "pnr": s["pnr"], "name": ctx["name"], "action": action,
                "legs": ctx["legs"], "source": "gemini" if llm.gemini_on() and llm.STATUS["gemini"] == "live" else "engine"}

    def _extract_pnr(self, raw):
        up = raw.upper()
        for m in re.findall(r"\b[A-Z0-9]{6}\b", up):
            if m in self.pnr_index:
                return m
        compact = re.sub(r"[^A-Z0-9]", "", up)
        for i in range(len(compact) - 5):
            if compact[i:i + 6] in self.pnr_index:
                return compact[i:i + 6]
        return None

    def _intent(self, norm):
        for k in ("refund", "train", "yes", "rebook", "status"):
            if any(w in norm for w in i18n.KEYWORDS[k]):
                return "confirm" if k == "yes" else k
        return "status"

    # ------------------------------------------------------------------ vision
    def vision(self, image_b64, zone):
        out = llm.gemini("You are a terminal crowd-monitoring vision agent. Look at this camera frame. Count the people "
                         "visible (estimate if many), rate crowd density as one of [low, moderate, high, critical], "
                         "estimate queue wait in minutes if a queue is visible (else 0), and give one operational "
                         "recommendation for an airport/rail terminal manager. Return JSON {\"people\": int, "
                         "\"density\": str, \"queue_minutes\": int, \"observation\": str, \"recommendation\": str}.",
                         want_json=True, image_b64=image_b64, timeout=25)
        if isinstance(out, dict) and "people" in out:
            out["source"] = "gemini-vision"
            self.last_vision = out
            self.say("Vision", "Camera %s: %s people, density %s. %s" % (zone or "live", out.get("people"),
                                                                       out.get("density"), out.get("recommendation", "")),
                     "info", 0.05)
            return out
        return None

    def crowd(self):
        stage_mult = {"monitoring": 1.0, "detecting": 1.3, "assessing": 1.7, "planning": 2.1, "awaiting_approval": 2.4,
                      "executing": 2.0}.get(self.stage, 1.0)
        rail = bool(self.plan_res and self.plan_res["metrics"]["by_rail"])
        if self.stage == "recovering":
            n = max(1, len(self.notifications))
            stage_mult = max(1.05, 2.2 - 1.4 * min(1.0, self.selfservice["count"] / (n * 0.36 + 1)))
        zones = [
            {"id": "CAM-T3-07", "name": "T3 Transfer desk", "area": 160, "base": 34, "mult": stage_mult * 1.15},
            {"id": "CAM-T3-12", "name": "T3 Check-in row D", "area": 420, "base": 70, "mult": stage_mult},
            {"id": "CAM-T3-41", "name": "Gates 41-48 hold room", "area": 600, "base": 120, "mult": 0.8 + stage_mult * 0.5},
            {"id": "CAM-NDLS-01", "name": "New Delhi Rly concourse PF1", "area": 900, "base": 150,
             "mult": 1.0 + (0.9 if rail else 0.0)},
        ]
        for z in zones:
            z["people"] = int(z["base"] * z["mult"])
            dens = z["people"] / z["area"]
            z["density"] = round(dens, 2)
            z["level"] = "critical" if dens > 0.42 else "high" if dens > 0.3 else "moderate" if dens > 0.18 else "low"
            z["wait"] = int(max(0, (z["people"] - z["base"]) / 6))
        adv = []
        hot = [z for z in zones if z["level"] in ("high", "critical")]
        for z in hot:
            if "Transfer" in z["name"]:
                adv.append("Open 3 extra transfer desks and push self-service links to connecting travellers.")
            elif "Check-in" in z["name"]:
                adv.append("Redirect row D queue to kiosk zone B (2 min walk); voice kiosks have no queue.")
            elif "Rly" in z["name"]:
                adv.append("Rail shift active: add railway staff at PF1 and stagger airport shuttles every 15 min.")
            else:
                adv.append("Hold-room near capacity: open gates 44-46 lounge overflow.")
        return {"zones": zones, "advice": adv or ["All zones within comfortable levels."]}

    # ------------------------------------------------------------------ new day
    def new_day(self):
        seed = random.randint(1000, 99999)
        self.reset(seed)
        self.say("Supervisor", "New operating day generated (network #%d): %d flights, %d trains, %s bookings, "
                 "fresh crew rosters. Nothing below is pre-scripted." % (
                     seed, sum(1 for t in self.world["trips"].values() if t["mode"] == "flight"),
                     sum(1 for t in self.world["trips"].values() if t["mode"] == "train"),
                     format(len(self.world["pax"]), ",")), "info", 0.05)
        self.log("Supervisor", "New day generated", "seed %d" % seed)
        return seed

    # ------------------------------------------------------------------ free-text disruption reports
    def inject_custom(self, text):
        text = (text or "").strip()[:500]
        if not text:
            return False
        self.q.put(("custom", text))
        return True

    def _pipeline_custom(self, text):
        with self.busy:
            self.stage_set("detecting")
            self.say("Sentinel", "Operator report received: \u201c%s\u201d" % text, "alert", 0.4)
            self.say("Sentinel", "Converting the report into structured events%s..." % (
                " with Gemini" if llm.gemini_on() else " (rule-based parser, demo mode)"), "info", 0.2)
            p, source = nlp_ops.parse_disruption(text, self.now)
            n = len(p["airports"]) + len(p["rail"]) + len(p["assets"]) + len(p["sold_out"])
            if not n:
                self.say("Sentinel", "I couldn't find an airport, rail route or asset in that report. Try naming a "
                         "city and a time, e.g. 'Fog at Delhi 18:00-21:00 at 40% capacity'.", "warn", 0.1)
                self.stage_set("awaiting_approval" if self.options else ("recovering" if self.approved else "monitoring"))
                self.push_state()
                return
            k = len(self.disruptions)
            new = []
            for i, a in enumerate(p["airports"]):
                fac = a["capacity_pct"] / 100.0
                city = data.AIRPORTS[a["code"]][0]
                new.append({"id": "cx-%s-%d" % (a["code"], k + i), "kind": "airport", "site": a["code"], "custom": True,
                            "label": "%s at %s (%d%% capacity)" % (p["category"].capitalize(), city, a["capacity_pct"]),
                            "severity": p["severity"], "windows": [(a["start"], a["end"], fac)],
                            "weather": p["category"] in ("storm", "fog"), "reason": p["category"]})
                self.say("Sentinel", "Event: %s airport capacity %d%% from %s to %s." % (
                    city, a["capacity_pct"], hhmm(a["start"]), hhmm(a["end"])), "info", 0.35,
                    {"parsed": a, "source": source})
            for i, r in enumerate(p["rail"]):
                st = data.STATIONS[r["to"]][0]
                new.append({"id": "cr-%s-%d" % (r["to"], k + i), "kind": "rail", "routes": [r["to"]], "custom": True,
                            "label": "Rail delay New Delhi to %s (+%d min)" % (st, r["delay_min"]), "severity": p["severity"],
                            "start": r["start"], "end": r["end"], "delay": r["delay_min"], "reason": p["category"]})
                self.say("Sentinel", "Event: trains New Delhi to %s running %d min late, %s-%s." % (
                    st, r["delay_min"], hhmm(r["start"]), hhmm(r["end"])), "info", 0.35)
            with self.lock:
                self.disruptions += new
                for c in p["sold_out"]:
                    self.blocked.add(c.upper())
                if any(d.get("weather") for d in new):
                    self.uncert["weather"] = 1.0
            for code in dict.fromkeys([a["code"] for a in p["airports"]] + [r["to"] for r in p["rail"]]):
                self.city_wx(code, announce=True)
            self.push_state()
            for c in p["sold_out"]:
                self.say("Sentinel", "Event: remaining Delhi to %s seats sold out." % data.AIRPORTS[c.upper()][0], "info", 0.3)
            self.log("Controller", "Free-text disruption report", "%s -> %d events (%s)" % (text, n, source))
            self.say("Supervisor", "%d structured events from the report (%s). Every value was checked against "
                     "the live network before simulation." % (n, "Gemini" if source == "gemini" else "rule parser"),
                     "success", 0.4)
            for a in p["assets"]:
                self.inject(nlp_ops.ASSETS[a])
            if new or p["sold_out"]:
                self._analyse_and_plan(trigger="dynamic" if self.approved else "detect", reason_text=p["summary"])

    # ------------------------------------------------------------------ live weather per city
    def city_wx(self, code, announce=False):
        """Live OpenWeatherMap conditions for an airport or rail station code (cached 10 min)."""
        n = data.node(code)
        if not n:
            return None
        city = {"NDLS": "Delhi", "JP": "Jaipur", "AGC": "Agra", "LJN": "Lucknow", "CDG": "Chandigarh",
                "CNB": "Kanpur"}.get(code, n[0])
        w = llm.weather(n[1], n[2], city)
        if w:
            w = dict(w, code=code, city=city)
            with self.lock:
                if code != "DEL":
                    self.city_weather[code] = w
            if announce:
                self.say("Sentinel", "Live weather in %s (OpenWeatherMap): %s\u00b0C, %s, wind %d km/h, visibility %s km." % (
                    city, w["temp"], w["desc"].lower(), w["wind_kmh"], w["visibility_km"]), "info", 0.3)
        return w

    # ------------------------------------------------------------------ ask the plan (what-if)
    def ask(self, question, option_id):
        with self.lock:
            if not self.options:
                return {"error": "No plan yet. Simulate or describe a disruption first."}
            opt = next((o for o in self.options if o["id"] == option_id), None) or next(
                o for o in self.options if o["id"] == self.recommended)
            labels = {t["label"].replace(" ", "").upper(): tid for tid, t in self.world["trips"].items() if t["mode"] == "flight"}
            brief = lambda o: {"id": o["id"], "name": o["name"], "confidence": o["confidence"],
                               "actions": [a["text"] for a in o["actions"]][:12],
                               **{k: o["metrics"][k] for k in ("cost_lakh", "protected_pct", "missed_connections",
                                                               "crew_unresolved", "avg_delay", "by_rail", "cancelled")}}
            obrief = [brief(o) for o in self.options]
        w, source = nlp_ops.parse_whatif(question, brief(opt), obrief, labels)
        with self.lock:
            base = next((o for o in self.options if o["id"] == w["base_option"]), opt)
            spec = sim.apply_overrides(base["spec"], [])
            changes, notes = [], []
            trips = self.world["trips"]
            for tid in w["keep"]:
                if tid in spec["cancel"] or tid in spec["rail"]:
                    spec["cancel"] = [x for x in spec["cancel"] if x != tid]
                    spec["rail"] = [x for x in spec["rail"] if x != tid]
                    changes.append("keep %s flying" % trips[tid]["label"])
                else:
                    notes.append("%s already flies in Option %s" % (trips[tid]["label"], base["id"]))
            for tid in w["cancel"]:
                if tid not in spec["cancel"]:
                    spec["cancel"].append(tid)
                    changes.append("cancel %s and rebook its passengers" % trips[tid]["label"])
            for tid in w["to_rail"]:
                if trips[tid]["dest"] in data.RAIL_EQUIV and trips[tid]["orig"] == "DEL":
                    spec["cancel"] = [x for x in spec["cancel"] if x != tid]
                    if tid not in spec["rail"]:
                        spec["rail"].append(tid)
                    spec["allow_rail"] = True
                    changes.append("move %s passengers to rail" % trips[tid]["label"])
                else:
                    notes.append("%s has no rail alternative (only Jaipur and Chandigarh trains are fast enough)" % trips[tid]["label"])
            if w["slot_priority"] is not None:
                spec["slot_priority"] = w["slot_priority"]
                changes.append("%s priority slot sequencing" % ("use" if w["slot_priority"] else "no"))
            if w["reserves"] is not None:
                spec["reserves"] = w["reserves"]
                changes.append("%s standby crews" % ("use" if w["reserves"] else "no"))
            dis = [dict(d) for d in self.disruptions]
            cond = False
            if w["extend_min"]:
                cond = True
                for d in dis:
                    if d["kind"] == "airport":
                        ws = list(d["windows"])
                        s, e, f = ws[-1]
                        ws[-1] = (s, max(s + 15, e + w["extend_min"]), f)
                        if len(ws) > 1 and w["extend_min"] > 0:
                            s1, e1, f1 = ws[-2]
                            ws[-2] = (s1, e1 + w["extend_min"], f1)
                            ws[-1] = (ws[-1][0] + w["extend_min"], ws[-1][1], f)
                        d["windows"] = ws
                    else:
                        d["end"] = max(d["start"] + 15, d["end"] + w["extend_min"])
                changes.append("disruption %s %d min" % ("lasts" if w["extend_min"] > 0 else "ends", abs(w["extend_min"])) +
                               (" longer" if w["extend_min"] > 0 else " earlier"))
            if w["capacity_pct"] is not None:
                cond = True
                for d in dis:
                    if d["kind"] == "airport":
                        d["windows"] = [(s, e, w["capacity_pct"] / 100.0) for s, e, _ in d["windows"]]
                changes.append("airport capacity %d%% during the disruption" % w["capacity_pct"])
            res = sim.simulate(self.world, dis, self.now, spec, self.blocked)
            conf, factors = sim.confidence(self.world, dis, res, spec, self.uncert)
            before = base["metrics"]
        keys = [("cost_lakh", "Cost (Rs L)", True), ("protected_pct", "Protected same day %", False),
                ("missed_connections", "Missed connections", True), ("crew_unresolved", "Crew breaches left", True),
                ("avg_delay", "Avg delay (min)", True), ("by_rail", "Moved to rail", None)]
        table = [{"label": lab, "old": before[k], "new": res["metrics"][k], "low_good": lg} for k, lab, lg in keys]
        table.append({"label": "Confidence %", "old": int(base["confidence"] * 100), "new": int(conf * 100), "low_good": False})
        answer = None
        if not changes and notes:
            answer = " ".join(notes) + ", so the plan and its numbers stay the same."
            result = {"question": question, "type": "explain", "answer": answer, "source": source}
        elif w["type"] == "explain" and not changes:
            out = llm.gemini("You are Pathfinder, a recovery planner. Answer the controller's question in at most 3 short "
                             "sentences, using only these facts: %s. Question: %r. Return JSON {\"answer\": text}." % (
                                 json.dumps({"options": obrief, "recommended": self.recommended,
                                             "explanation": self.explanation}), question))
            answer = out.get("answer") if isinstance(out, dict) else None
            rec = next((o for o in obrief if o["id"] == self.recommended), None)
            if not answer and rec and base["id"] != rec["id"]:
                b = next(o for o in obrief if o["id"] == base["id"])
                answer = ("Option %s ranks below Option %s under the current weights: cost Rs %sL vs Rs %sL, %s%% vs %s%% "
                          "protected same day, %s vs %s missed connections, %s vs %s crew breaches left." % (
                              b["id"], rec["id"], b["cost_lakh"], rec["cost_lakh"], b["protected_pct"], rec["protected_pct"],
                              b["missed_connections"], rec["missed_connections"], b["crew_unresolved"], rec["crew_unresolved"]))
            if not answer:
                ex = self.explanation or {}
                tr = (ex.get("tradeoffs") or {}).get(base["id"], {})
                answer = "Option %s (%s): %s Gains: %s. Costs: %s." % (
                    base["id"], base["name"], ex.get("headline", ""), "; ".join(tr.get("pros", [])) or "n/a",
                    "; ".join(tr.get("cons", [])) or "n/a")
            result = {"question": question, "type": "explain", "answer": answer, "source": source}
        else:
            if not changes:
                changes = ["no change recognised; showing Option %s as is" % base["id"]]
            changes += notes
            facts = {"question": question, "base_option": base["id"], "changes": changes,
                     "before": {r["label"]: r["old"] for r in table}, "after": {r["label"]: r["new"] for r in table}}
            out = llm.gemini("You are Pathfinder. The simulator just re-ran a what-if. Explain the result to the "
                             "controller in 2-3 short sentences using only these numbers, and say whether you would "
                             "adopt it. Facts: %s. Return JSON {\"answer\": text}." % json.dumps(facts))
            answer = out.get("answer") if isinstance(out, dict) else None
            if not answer:
                d = {r["label"]: (r["old"], r["new"]) for r in table}
                better = sum(1 for r in table if r["low_good"] is not None and r["new"] != r["old"] and
                             ((r["new"] < r["old"]) == r["low_good"]))
                worse = sum(1 for r in table if r["low_good"] is not None and r["new"] != r["old"] and
                            ((r["new"] < r["old"]) != r["low_good"]))
                answer = ("Re-simulated (%s): cost Rs %sL \u2192 Rs %sL, same-day protection %s%% \u2192 %s%%, missed "
                          "connections %s \u2192 %s. %s" % (
                              "; ".join(changes), *d["Cost (Rs L)"], *d["Protected same day %"], *d["Missed connections"],
                              "Overall better: worth adopting." if better > worse else
                              "Overall worse: I would keep the current plan." if worse > better else "A trade-off."))
            result = {"question": question, "type": "whatif", "answer": answer, "changes": changes, "table": table,
                      "base": base["id"], "adoptable": bool(not cond and changes and "no change" not in changes[0]),
                      "condition": cond, "source": source}
            with self.lock:
                self._pending_whatif = {"spec": spec, "res": res, "conf": conf, "factors": factors, "base": base,
                                        "changes": changes}
        with self.lock:
            self.whatif = result
        self.say("Pathfinder", "What-if: \u201c%s\u201d \u2192 %s" % (question, answer), "info", 0.05)
        self.log("Controller", "Asked Pathfinder", question)
        return result

    def adopt_whatif(self):
        with self.lock:
            pw = getattr(self, "_pending_whatif", None)
            if not pw or self.stage != "awaiting_approval":
                return False
            self.options = [o for o in self.options if o["id"] != "D"]
            o = {"id": "D", "name": "Controller variant", "desc": "Option %s with: %s." % (pw["base"]["id"], "; ".join(pw["changes"])),
                 "spec": pw["spec"], "metrics": pw["res"]["metrics"], "confidence": pw["conf"], "factors": pw["factors"],
                 "actions": sim.actions_for(self.world, pw["spec"], pw["res"]), "_res": pw["res"]}
            self.options.append(o)
            self.recommended = self._recommend(self.options)
            if self.explanation and isinstance(self.explanation.get("tradeoffs"), dict):
                self.explanation["tradeoffs"]["D"] = {"pros": ["Built from your question: " + pw["changes"][0]],
                                                      "cons": ["Not reviewed by the explainer yet"]}
            self._pending_whatif = None
            self.whatif = dict(self.whatif or {}, adopted=True, adoptable=False)
        self.log("Controller", "Added what-if as Option D", "; ".join(pw["changes"]))
        self.say("Pathfinder", "Added your variant as Option D. It's ranked alongside A-C and can be approved.", "success", 0.05)
        self.push_state()
        return True

    # ------------------------------------------------------------------ snapshot
    def snapshot(self):
        with self.lock:
            trips = sim.summarize_trips(self.world, self.est)
            if self.plan_res:
                for t in trips:
                    if t["id"] in self.plan_res["rail_shift"]:
                        t["status"] = "rail_shift"
                    elif t["id"] in self.plan_res["cancelled"]:
                        t["status"] = "consolidated"
            nodes = [{"id": k, "name": v[0], "lat": v[1], "lon": v[2], "kind": "airport"} for k, v in data.AIRPORTS.items()]
            nodes += [{"id": k, "name": v[0], "lat": v[1], "lon": v[2], "kind": "station"} for k, v in data.STATIONS.items()]
            opts = []
            for o in self.options:
                opts.append({k: v for k, v in o.items() if not k.startswith("_") and k != "spec"})
            dis = []
            for d in self.disruptions:
                x = {"id": d["id"], "label": d["label"], "kind": d["kind"], "severity": d["severity"],
                     "node": d.get("site") if d["kind"] == "airport" else (d.get("routes") or [None])[0],
                     "custom": bool(d.get("custom"))}
                if d["kind"] == "airport":
                    x["from"] = hhmm(min(w[0] for w in d["windows"]))
                    x["to"] = hhmm(max(w[1] for w in d["windows"]))
                else:
                    x["from"], x["to"] = hhmm(d["start"]), hhmm(d["end"])
                dis.append(x)
            appr = None
            if self.approved:
                appr = {k: v for k, v in self.approved.items() if k != "spec"}
            return {
                "version": self.version, "stage": self.stage, "now": self.now, "now_s": hhmm(self.now),
                "flags": {"live": llm.LIVE["on"], "has_keys": bool(config.GEMINI_API_KEY or config.OPENWEATHER_API_KEY),
                          "gemini": ("demo" if not llm.LIVE["on"] else llm.STATUS["gemini"]) if config.GEMINI_API_KEY else "no-key",
                          "gemini_model": llm.STATUS["gemini_model"], "gemini_error": llm.STATUS["gemini_error"],
                          "weather": ("demo" if not llm.LIVE["on"] else llm.STATUS["weather"]) if config.OPENWEATHER_API_KEY else "no-key",
                          "weather_error": llm.STATUS["weather_error"]},
                "weather_live": llm._weather["data"] if llm.weather_on() else None,
                "city_weather": list(self.city_weather.values()) if llm.weather_on() else [], "weather_sim": {k: (round(v, 1) if isinstance(v, float) else v)
                                                                       for k, v in self.weather_sim.items() if k != "target"},
                "nodes": nodes, "trips": trips, "disruptions": dis,
                "assets": [{k: a[k] for k in ("id", "name", "value", "health", "unit", "metric", "site", "kind")}
                           | {"alarm": a.get("alarm", False)} for a in self.world["assets"]],
                "impact": self.impact, "options": opts, "recommended": self.recommended,
                "explanation": self.explanation, "approved": appr, "workorders": self.workorders,
                "notifications": {"summary": self.notif_summary, "samples": self.samples},
                "selfservice": self.selfservice, "replan": self.replan, "audit": self.audit[-40:],
                "feed": self.feed[-80:], "crowd": self.crowd(), "agents": AGENTS,
                "totals": {"flights": sum(1 for t in self.world["trips"].values() if t["mode"] == "flight"),
                           "trains": sum(1 for t in self.world["trips"].values() if t["mode"] == "train"),
                           "pax": len(self.world["pax"]), "crews": len(self.world["crews"])},
                "weights": self.WEIGHTS,
                "capacity": self._capacity(),
                "seed": self.seed, "whatif": self.whatif,
            }

    def _capacity(self):
        out = []
        trips = self.world["trips"]
        for b in range(to_min("16:00"), to_min("22:00"), 15):
            dem = sum(1 for t in trips.values() if t["mode"] == "flight" and (
                (t["dest"] == "DEL" and b <= t["arr"] < b + 15) or (t["orig"] == "DEL" and b <= t["dep"] < b + 15)))
            out.append({"t": hhmm(b), "cap": int(round(sim.BASE_SLOTS * sim.airport_factor(self.disruptions, b))),
                        "demand": dem})
        return out
