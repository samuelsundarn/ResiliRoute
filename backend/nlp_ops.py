"""Natural-language layer: turns an operator's free-text report or a what-if question into a structured,
validated spec that the deterministic simulator can run. Gemini first; a rule-based parser as fallback.
Every value is validated against the real network so the LLM can never invent airports, routes or flights."""
import json
import re

import llm
from data import AIRPORTS, STATIONS, RAIL_EQUIV, hhmm, to_min

CITY = {
    "delhi": "DEL", "new delhi": "DEL", "mumbai": "BOM", "bombay": "BOM", "bengaluru": "BLR", "bangalore": "BLR",
    "chennai": "MAA", "madras": "MAA", "hyderabad": "HYD", "kolkata": "CCU", "calcutta": "CCU", "jaipur": "JAI",
    "lucknow": "LKO", "ahmedabad": "AMD", "pune": "PNQ", "goa": "GOI", "kochi": "COK", "cochin": "COK",
    "chandigarh": "IXC", "amritsar": "ATQ", "varanasi": "VNS",
}
RAIL_CITY = {"jaipur": "JP", "agra": "AGC", "lucknow": "LJN", "chandigarh": "CDG", "kanpur": "CNB"}
ASSETS = {"DEL-ILS-29": "ils", "RL-SIG-REW-42": "signal"}
CATS = ("storm", "fog", "ils", "signal", "strike", "other")


def _clock(s, default):
    try:
        if isinstance(s, (int, float)):
            return int(s)
        m = re.match(r"^\s*(\d{1,2})[:.](\d{2})\s*$", str(s))
        if m:
            return int(m.group(1)) * 60 + int(m.group(2))
    except Exception:
        pass
    return default


# ---------------------------------------------------------------------------- disruption reports
def parse_disruption(text, now):
    rail_routes = {v: STATIONS[v][0] for v in ("JP", "AGC", "LJN", "CDG", "CNB")}
    prompt = (
        "You convert an operations controller's free-text disruption report into JSON for a simulator. "
        "Current time is %s IST (24h). Hub is DEL (Delhi). Airports: %s. Rail routes all start at New Delhi "
        "station (NDLS) and go to: %s. Assets that can fail: DEL-ILS-29 (ILS landing system runway 29), "
        "RL-SIG-REW-42 (rail signal near Rewari on the Jaipur line). Report: %r.\n"
        "Return JSON: {\"title\": short label (max 6 words), \"category\": one of %s, \"severity\": HIGH|MED|LOW, "
        "\"airports\": [{\"code\": airport code, \"start\": \"HH:MM\", \"end\": \"HH:MM\", \"capacity_pct\": 0-100 "
        "(0 = closed; fog ~40, heavy rain ~60, thunderstorm overhead 0)}], \"rail\": [{\"to\": route code, "
        "\"start\": \"HH:MM\", \"end\": \"HH:MM\", \"delay_min\": int}], \"assets\": [asset ids], \"sold_out\": "
        "[airport codes whose remaining flights from Delhi are sold out], \"summary\": one sentence}. "
        "If no time is given, start 20 minutes from now and last 2 hours. Use only codes listed." % (
            hhmm(now), ", ".join("%s=%s" % (k, v[0]) for k, v in AIRPORTS.items()),
            ", ".join("%s=%s" % (k, v) for k, v in rail_routes.items()), "|".join(CATS), text))
    out = llm.gemini(prompt, timeout=20)
    source = "gemini"
    if not isinstance(out, dict):
        out = _rule_parse(text, now)
        source = "rules"
    return _validate(out, now, text), source


def _validate(o, now, text):
    s0, e0 = now + 20, now + 140
    res = {"title": str(o.get("title") or "Reported disruption")[:60],
           "category": o.get("category") if o.get("category") in CATS else "other",
           "severity": o.get("severity") if o.get("severity") in ("HIGH", "MED", "LOW") else "MED",
           "summary": str(o.get("summary") or text)[:200], "airports": [], "rail": [], "assets": [], "sold_out": []}
    for a in o.get("airports") or []:
        code = str(a.get("code", "")).upper()
        if code not in AIRPORTS:
            continue
        s = _clock(a.get("start"), s0)
        e = _clock(a.get("end"), s + 120)
        if e <= s:
            e += 1440 if e + 1440 - s <= 720 else 120
        cap = a.get("capacity_pct")
        try:
            cap = 50 if cap is None else max(0, min(100, int(cap)))
        except (TypeError, ValueError):
            cap = 50
        res["airports"].append({"code": code, "start": s, "end": e, "capacity_pct": cap})
    for r in o.get("rail") or []:
        to = str(r.get("to", "")).upper()
        if to not in ("JP", "AGC", "LJN", "CDG", "CNB"):
            continue
        s = _clock(r.get("start"), s0)
        e = _clock(r.get("end"), s + 180)
        res["rail"].append({"to": to, "start": s, "end": max(e, s + 30),
                            "delay_min": max(10, min(360, int(r.get("delay_min", 60) or 60)))})
    res["assets"] = [a for a in (o.get("assets") or []) if a in ASSETS]
    res["sold_out"] = [c for c in (o.get("sold_out") or []) if str(c).upper() in AIRPORTS and c != "DEL"]
    return res


def _times(text):
    out = []
    for m in re.finditer(r"\b(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?", text, re.I):
        h = int(m.group(1))
        if h > 23:
            continue
        mi = int(m.group(2) or 0)
        ap = (m.group(3) or "").lower().replace(".", "")
        if not m.group(2) and not ap and not re.search(r"\b(to|till|until|from|at|-)\s*$", text[:m.start()], re.I) \
                and not re.match(r"\s*(to|-|till|until)", text[m.end():], re.I):
            continue  # a bare number like "2 hours"
        out.append([h, mi, ap])
    if any(t[2] == "pm" for t in out):
        for t in out:
            if not t[2] and t[0] < 12:
                t[2] = "pm"
    mins = []
    for h, mi, ap in out:
        if ap == "pm" and h < 12:
            h += 12
        if ap == "am" and h == 12:
            h = 0
        mins.append(h * 60 + mi)
    return mins


def _rule_parse(text, now):
    low = text.lower()
    cat = ("fog" if re.search(r"\bfog|visibility", low) else "storm" if re.search(r"storm|thunder|\brain\b|\bgust|cyclone", low)
           else "strike" if re.search(r"\bstrike", low) else "ils" if re.search(r"\bils\b", low)
           else "signal" if "signal" in low else "other")
    out = {"title": "", "category": cat, "severity": "HIGH" if re.search(r"clos|shut|severe|storm|thunder", low) else "MED",
           "airports": [], "rail": [], "assets": [], "sold_out": [], "summary": text}
    clauses = re.split(r"\band\b|;|,|\balso\b", text, flags=re.I)
    for cl in clauses:
        c = cl.lower()
        ts = _times(cl) or _times(text)
        s = ts[0] if ts else now + 20
        e = ts[1] if len(ts) > 1 else s + 120
        if re.search(r"train|rail|express|shatabdi|intercity", c):
            hours = re.search(r"(\d+(?:\.\d+)?)\s*(?:hours?|hrs?|h)\b", c)
            mins = re.search(r"(\d+)\s*(?:minutes?|mins?)\b", c)
            delay = int(float(hours.group(1)) * 60) if hours else int(mins.group(1)) if mins else 90
            for city, st in RAIL_CITY.items():
                if city in c:
                    out["rail"].append({"to": st, "start": hhmm(min(s, now)), "end": hhmm(max(e, now + 180)), "delay_min": delay})
            continue
        if "sold out" in c or "sell out" in c:
            out["sold_out"] += [code for city, code in CITY.items() if city in c and code != "DEL"]
            continue
        if "ils" in c:
            out["assets"].append("DEL-ILS-29")
        if "signal" in c and "rewari" in c:
            out["assets"].append("RL-SIG-REW-42")
        pct = re.search(r"(\d{1,3})\s*%", c)
        cap = int(pct.group(1)) if pct else 50 if "half" in c else 0 if re.search(r"clos|shut", c) else (
            40 if "fog" in c else 30 if re.search(r"storm|thunder", c) else 60 if re.search(r"\brain\b", c) else 50)
        codes = [code for city, code in CITY.items() if re.search(r"\b%s\b" % city, c)]
        codes += [w for w in re.findall(r"\b[A-Z]{3}\b", cl) if w in AIRPORTS]
        for code in dict.fromkeys(codes):
            out["airports"].append({"code": code, "start": hhmm(s), "end": hhmm(e), "capacity_pct": cap})
    if not out["airports"] and not out["rail"] and re.search(r"airport|runway|flight", low):
        out["airports"].append({"code": "DEL", "start": hhmm(now + 20), "end": hhmm(now + 140), "capacity_pct": 50})
    names = [AIRPORTS[a["code"]][0] for a in out["airports"]] + [STATIONS[r["to"]][0] for r in out["rail"]]
    out["title"] = "%s: %s" % (cat.capitalize(), ", ".join(dict.fromkeys(names)) or "network")
    return out


# ---------------------------------------------------------------------------- what-if questions
def parse_whatif(question, option, opts_brief, labels):
    prompt = (
        "You turn an airline operations controller's question about a recovery plan into a JSON what-if for a "
        "simulator. Current option: %s. Other options: %s. Flight labels look like 'RR 214'. Question: %r.\n"
        "Return JSON {\"type\": \"whatif\" if the question changes an action or a condition, else \"explain\", "
        "\"base_option\": option id, \"keep\": [flight labels to keep flying / not cancel], \"cancel\": [flight "
        "labels to cancel], \"to_rail\": [flight labels whose passengers should go by train], \"slot_priority\": "
        "true/false/null, \"reserves\": true/false/null (use of standby crews), \"extend_min\": minutes the "
        "disruption lasts longer (negative = ends earlier, 0 if unchanged), \"capacity_pct\": null or new "
        "capacity percent during the disruption}." % (json.dumps(option), json.dumps(opts_brief), question))
    out = llm.gemini(prompt, timeout=20)
    source = "gemini"
    if not isinstance(out, dict):
        out = _rule_whatif(question, option)
        source = "rules"
    norm = lambda xs: [labels[k] for k in (re.sub(r"\s+", "", str(x)).upper() for x in (xs or [])) if k in labels]
    w = {"type": out.get("type") if out.get("type") in ("whatif", "explain") else "explain",
         "base_option": out.get("base_option") if out.get("base_option") in [o["id"] for o in opts_brief] else option["id"],
         "keep": norm(out.get("keep")), "cancel": norm(out.get("cancel")), "to_rail": norm(out.get("to_rail")),
         "slot_priority": out.get("slot_priority") if isinstance(out.get("slot_priority"), bool) else None,
         "reserves": out.get("reserves") if isinstance(out.get("reserves"), bool) else None,
         "extend_min": int(out.get("extend_min") or 0), "capacity_pct": out.get("capacity_pct")}
    if w["capacity_pct"] is not None:
        try:
            w["capacity_pct"] = max(0, min(100, int(w["capacity_pct"])))
        except Exception:
            w["capacity_pct"] = None
    if any([w["keep"], w["cancel"], w["to_rail"], w["slot_priority"] is not None, w["reserves"] is not None,
            w["extend_min"], w["capacity_pct"] is not None]):
        w["type"] = "whatif"
    return w, source


def _rule_whatif(q, option):
    low = q.lower()
    flights = ["RR%s" % n for n in re.findall(r"\bRR\s?(\d{3})\b", q, re.I)]
    out = {"type": "explain", "base_option": option["id"], "keep": [], "cancel": [], "to_rail": [], "slot_priority": None,
           "reserves": None, "extend_min": 0, "capacity_pct": None}
    m = re.search(r"\boption\s+([abcd])\b", low)
    if m:
        out["base_option"] = m.group(1).upper()
    if flights:
        if re.search(r"keep|fly|operate|don.?t cancel|not cancel|reinstate", low):
            out["keep"] = flights
        elif re.search(r"train|rail", low):
            out["to_rail"] = flights
        elif re.search(r"cancel|drop|consolidat", low):
            out["cancel"] = flights
    if re.search(r"(no|without)\s+(standby|reserve)", low):
        out["reserves"] = False
    if re.search(r"(no|without)\s+(slot|priorit|sequenc)", low):
        out["slot_priority"] = False
    h = re.search(r"(\d+(?:\.\d+)?)\s*(hour|hr|h)\b", low)
    mi = re.search(r"(\d+)\s*(minute|min)\b", low)
    amount = int(float(h.group(1)) * 60) if h else int(mi.group(1)) if mi else 60
    if re.search(r"longer|extend|last.*more|delayed further|later than", low):
        out["extend_min"] = amount
    elif re.search(r"shorter|earlier|clears|ends sooner|sooner", low):
        out["extend_min"] = -amount
    pct = re.search(r"(\d{1,3})\s*%", low)
    if pct and re.search(r"capacity|slots|rate", low):
        out["capacity_pct"] = int(pct.group(1))
    if any([out["keep"], out["cancel"], out["to_rail"], out["reserves"] is not None, out["slot_priority"] is not None,
            out["extend_min"], out["capacity_pct"] is not None]):
        out["type"] = "whatif"
    return out


def rail_ok(dest):
    return dest in RAIL_EQUIV
