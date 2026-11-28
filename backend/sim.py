"""Simulation core: slot-constrained schedule estimation, cascade impact, rebooking and recovery options.

Deterministic and explainable: the optimiser decides feasibility, the LLM only explains.
"""
from data import RAIL_EQUIV, hhmm

BASE_SLOTS = 5          # DEL runway movements available to our operators per 15-minute bucket
TURN = 45               # minimum aircraft turnaround (min)
MCT = 60                # minimum connection time at DEL (min)
RAIL_TRANSFER = 75      # airport -> New Delhi station transfer (min)
RAIL_SHIFT_OK = {"JAI", "IXC"}  # destinations where the train is under ~4.5 h
TIER_RANK = {"Platinum": 0, "Gold": 1, "Silver": 3, "-": 4}

COST = {
    "delay_min_jet": 1100, "delay_min_atr": 500, "meal": 350, "hotel": 4500, "rebook": 500, "rail": 1100,
    "cancel_jet": 80000, "cancel_atr": 40000, "railshift": 60000, "reserve": 45000, "crew_breach": 350000,
}


def airport_factor(disruptions, t, site="DEL"):
    f = 1.0
    for d in disruptions:
        if d["kind"] != "airport" or d.get("site", "DEL") != site:
            continue
        for s, e, fac in d["windows"]:
            if s <= t < e:
                f = min(f, fac)
    return f


def outstation_delay(disruptions, code, t):
    """Ground / airborne delay at a non-hub airport whose capacity is reduced (simple queue approximation)."""
    best = 0
    for d in disruptions:
        if d["kind"] != "airport" or d.get("site", "DEL") == "DEL" or d["site"] != code:
            continue
        for s, e, fac in d["windows"]:
            if s <= t < e:
                best = max(best, int(min(240, (e - t) * (1 - fac) * 0.8 + 10)))
    return best


def rail_delay(disruptions, trip):
    best = 0
    for d in disruptions:
        if d["kind"] == "rail" and trip["dest"] in d["routes"]:
            s, e = d["start"], d["end"]
            if d.get("delay") is not None:
                if s - trip["block"] <= trip["dep"] <= e:
                    best = max(best, int(d["delay"]))
                continue
            if s - 200 <= trip["dep"] <= e:
                best = max(best, int(min(160, max(30, (e - trip["dep"]) * 0.7 + 25))))
    return best


def prio_score(world, tid):
    """Slot priority: protect connections, premium/special-needs travellers and crews close to duty limits."""
    t = world["trips"][tid]
    s = t["booked"] * 0.08
    s += world["conn_count"].get(tid, 0) * 2.0 + world["prio_count"].get(tid, 0) * 3.0
    c = world["crews"][t["crew"]]
    margin = c["limit"] - (t["arr"] + 30 - c["duty_start"])
    if margin < 90:
        s += 40
    return s


def estimate(world, disruptions, cancelled, slot_priority):
    trips = world["trips"]
    est = {}
    moves = []
    for tid, t in trips.items():
        if t["mode"] != "flight" or tid in cancelled:
            continue
        if t["dest"] == "DEL":
            moves.append({"id": tid, "kind": "arr", "ready": t["arr"] + outstation_delay(disruptions, t["orig"], t["dep"])})
        elif t["orig"] == "DEL":
            moves.append({"id": tid, "kind": "dep", "ready": None if (t["inbound"] and t["inbound"] not in cancelled) else t["dep"]})
        else:
            dd = max(outstation_delay(disruptions, t["orig"], t["dep"]), outstation_delay(disruptions, t["dest"], t["arr"]))
            est[tid] = {"dep": t["dep"] + dd, "arr": t["arr"] + dd}
    by_inbound = {trips[m["id"]]["inbound"]: m for m in moves if m["kind"] == "dep" and trips[m["id"]]["inbound"]}
    pending = list(moves)
    b = (min(m["ready"] for m in moves if m["ready"] is not None) // 15) * 15
    guard = 0
    while pending and guard < 400:
        guard += 1
        cap = int(round(BASE_SLOTS * airport_factor(disruptions, b)))
        ready = [m for m in pending if m["ready"] is not None and m["ready"] < b + 15]
        if slot_priority:
            ready.sort(key=lambda m: (-prio_score(world, m["id"]), m["ready"]))
        else:
            ready.sort(key=lambda m: m["ready"])
        for m in ready[:cap]:
            slot = max(m["ready"], b)
            t = trips[m["id"]]
            if m["kind"] == "arr":
                est[m["id"]] = {"dep": t["dep"] + (slot - t["arr"]), "arr": slot}
                dm = by_inbound.get(m["id"])
                if dm is not None:
                    dt = trips[dm["id"]]
                    dm["ready"] = max(dt["dep"], slot + TURN)
            else:
                extra = outstation_delay(disruptions, t["dest"], slot + t["block"])
                est[m["id"]] = {"dep": slot + extra, "arr": slot + t["block"] + extra}
            pending.remove(m)
        b += 15
    for tid, t in trips.items():
        if t["mode"] == "train":
            d = rail_delay(disruptions, t)
            est[tid] = {"dep": t["dep"] + d, "arr": t["arr"] + d}
    for tid in cancelled:
        est[tid] = {"dep": None, "arr": None, "cancelled": True}
    for tid, e in est.items():
        t = trips[tid]
        if e.get("cancelled"):
            e["delay"], e["status"] = None, "cancelled"
        else:
            e["delay"] = max(0, e["arr"] - t["arr"])
            e["status"] = "delayed" if e["delay"] >= 15 else "on_time"
    return est


def crew_check(world, est, now, reserve_block, assign_reserves):
    trips, crews = world["trips"], world["crews"]
    breaches = []
    for tid, t in trips.items():
        e = est[tid]
        if e.get("cancelled"):
            continue
        c = crews[t["crew"]]
        used = e["arr"] + 30 - c["duty_start"]
        if used > c["limit"] and e["delay"] > 0:
            breaches.append({"trip": tid, "crew": c["id"], "over": int(used - c["limit"]), "pax": t["booked"],
                             "type": t["type"], "mode": t["mode"]})
    breaches.sort(key=lambda x: -x["pax"])
    assigned = {}
    if assign_reserves:
        free = [r for r in world["reserves"]]
        for br in breaches:
            if br["mode"] != "flight" or br["trip"] in reserve_block:
                continue
            e = est[br["trip"]]
            if e["dep"] < now + 90:
                continue  # 90-minute call-out notice
            need = "ATR72" if br["type"] == "ATR72" else "A320"
            pick = next((r for r in free if crews[r].get("rating") == need), None)
            if pick:
                free.remove(pick)
                assigned[br["trip"]] = pick
    unresolved = [b for b in breaches if b["trip"] not in assigned]
    return breaches, assigned, unresolved


def rebook(world, est, cancelled, rail_shift, allow_rail, blocked_dests):
    trips, pax = world["trips"], world["pax"]
    seats = {tid: (t["cap"] - t["booked"]) for tid, t in trips.items() if tid not in cancelled}
    for tid, t in trips.items():
        if t["mode"] == "flight" and t["dest"] in blocked_dests and t["orig"] == "DEL":
            seats[tid] = 0
    needs = []
    missed = 0
    for p in pax.values():
        legs = p["legs"]
        if len(legs) == 1:
            l = legs[0]
            if l in cancelled:
                t = trips[l]
                needs.append((p, t["orig"], t["dest"], t["dep"], t["arr"], l in rail_shift))
        else:
            l1, l2 = legs
            e1, e2 = est[l1], est[l2]
            t2 = trips[l2]
            if e1.get("cancelled"):
                continue
            if l2 in cancelled:
                needs.append((p, "DEL", t2["dest"], e1["arr"] + MCT, t2["arr"], l2 in rail_shift))
            elif e1["arr"] + MCT > e2["dep"]:
                missed += 1
                needs.append((p, "DEL", t2["dest"], e1["arr"] + MCT, t2["arr"], False))

    def rank(n):
        p = n[0]
        return (0 if p["need"] else 1, TIER_RANK[p["tier"]], 0 if len(p["legs"]) > 1 else 1, n[3])

    needs.sort(key=rank)
    # candidate index by (orig, dest)
    idx = {}
    for tid, t in trips.items():
        if tid in cancelled:
            continue
        idx.setdefault((t["orig"], t["dest"]), []).append(tid)
    assign = {}
    used_trip = {}
    for p, loc, dst, earliest, sched_arr, prefer_rail in needs:
        cands = []
        for tid in idx.get((loc, dst), []):
            e = est[tid]
            if e["dep"] >= earliest and seats.get(tid, 0) > 0:
                cands.append((e["arr"], tid))
        rail_c = []
        if (allow_rail or prefer_rail) and loc in RAIL_EQUIV and dst in RAIL_EQUIV:
            for tid in idx.get((RAIL_EQUIV[loc], RAIL_EQUIV[dst]), []):
                e = est[tid]
                if e["dep"] >= earliest + RAIL_TRANSFER and seats.get(tid, 0) > 0:
                    rail_c.append((e["arr"], tid))
        pool = (sorted(rail_c) or sorted(cands)) if prefer_rail else sorted(cands + rail_c)
        if pool:
            arr, tid = pool[0]
            seats[tid] -= 1
            used_trip[tid] = used_trip.get(tid, 0) + 1
            assign[p["id"]] = {"trip": tid, "arr": arr, "delay": max(0, arr - sched_arr), "mode": trips[tid]["mode"],
                               "orig_trip": p["legs"][-1] if len(p["legs"]) > 1 else p["legs"][0]}
        else:
            assign[p["id"]] = {"trip": None, "arr": None, "delay": 720, "mode": None,
                               "orig_trip": p["legs"][-1] if len(p["legs"]) > 1 else p["legs"][0]}
    util = []
    for tid, n in used_trip.items():
        t = trips[tid]
        util.append((t["booked"] + n) / t["cap"])
    return assign, missed, (sum(util) / len(util) if util else 0.0), len(needs)


def simulate(world, disruptions, now, spec, blocked_dests=()):
    cancelled = set(spec.get("cancel", ())) | set(spec.get("rail", ()))
    rail_shift = set(spec.get("rail", ()))
    est = estimate(world, disruptions, cancelled, spec.get("slot_priority", False))
    breaches, reserves, unresolved = crew_check(world, est, now, set(spec.get("reserve_block", ())),
                                                spec.get("reserves", True))
    assign, missed, util, n_needs = rebook(world, est, cancelled, rail_shift, spec.get("allow_rail", False),
                                           set(blocked_dests))
    trips, pax = world["trips"], world["pax"]
    # passenger outcomes
    tot_delay, affected, prio_aff, unprot, by_rail, meals = 0, 0, 0, 0, 0, 0
    for p in pax.values():
        a = assign.get(p["id"])
        if a:
            d = a["delay"]
            if a["trip"] is None:
                unprot += 1
            elif a["mode"] == "train":
                by_rail += 1
        else:
            last = p["legs"][-1]
            d = est[last]["delay"] or 0
        if d >= 15 or a:
            affected += 1
            tot_delay += d
            if p["tier"] in ("Platinum", "Gold") or p["need"]:
                prio_aff += 1
            if d >= 120:
                meals += 1
    trips_aff = [tid for tid, e in est.items() if e["status"] != "on_time"]
    delay_cost = 0
    for tid, e in est.items():
        t = trips[tid]
        if t["mode"] == "flight" and not e.get("cancelled"):
            delay_cost += e["delay"] * (COST["delay_min_atr"] if t["type"] == "ATR72" else COST["delay_min_jet"])
    cancel_cost = sum(COST["railshift"] if t in rail_shift else COST["cancel_atr"] if trips[t]["type"] == "ATR72"
                      else COST["cancel_jet"] for t in cancelled)
    rebooked = sum(1 for a in assign.values() if a["trip"])
    cost = (delay_cost + cancel_cost + meals * COST["meal"] + unprot * COST["hotel"] + rebooked * COST["rebook"] +
            by_rail * COST["rail"] + len(reserves) * COST["reserve"] + len(unresolved) * COST["crew_breach"])
    flights_delayed = sum(1 for tid in trips_aff if trips[tid]["mode"] == "flight")
    metrics = {
        "cost_lakh": round(cost / 1e5, 1),
        "flight_delay_min": sum(e["delay"] for tid, e in est.items() if trips[tid]["mode"] == "flight" and not e.get("cancelled")),
        "avg_delay": int(tot_delay / affected) if affected else 0,
        "pax_affected": affected,
        "priority_affected": prio_aff,
        "missed_connections": missed,
        "rebooked": rebooked,
        "by_rail": by_rail,
        "unprotected": unprot,
        "protected_pct": round(100 * rebooked / n_needs, 1) if n_needs else 100.0,
        "crew_breaches": len(breaches),
        "crew_unresolved": len(unresolved),
        "reserves_used": len(reserves),
        "cancelled": len(cancelled),
        "trips_affected": len(trips_aff),
        "flights_delayed": flights_delayed,
        "rebook_util": round(util, 3),
        "delay_minutes": tot_delay,
    }
    return {"est": est, "metrics": metrics, "breaches": breaches, "reserves": reserves, "unresolved": unresolved,
            "assign": assign, "cancelled": cancelled, "rail_shift": rail_shift}


def confidence(world, disruptions, res, spec, uncert):
    """Explainable confidence: start high, subtract for each uncertainty the plan depends on."""
    factors = []
    c = 0.93
    m = res["metrics"]
    storm = next((d for d in disruptions if d.get("id") == "storm" or d.get("weather")), None)
    if storm:
        dep = 0.11 if not spec.get("cancel") else 0.06 if not spec.get("rail") else 0.045
        dep *= uncert.get("weather", 1.0)
        c -= dep
        factors.append({"label": "Storm end-time uncertainty", "impact": -round(dep, 3)})
    for d in disruptions:
        if d.get("repair"):
            r = d["repair"]
            spread = (r["p90"] - r["p50"]) / max(r["p90"], 1)
            uses = 1.0 if d["kind"] == "airport" else (1.0 if any(
                world["trips"][t]["dest"] == "JAI" for t in spec.get("rail", ())) else 0.3)
            pen = 0.14 * spread * uses
            c -= pen
            factors.append({"label": "Repair window spread (%s)" % d["label"], "impact": -round(pen, 3)})
    if m["rebook_util"] > 0.93:
        pen = min(0.08, (m["rebook_util"] - 0.93) * 1.2)
        c -= pen
        factors.append({"label": "Tight seat inventory on rebooking targets", "impact": -round(pen, 3)})
    if m["crew_unresolved"]:
        pen = min(0.12, 0.025 * m["crew_unresolved"])
        c -= pen
        factors.append({"label": "%d crew duty-limit breaches unresolved" % m["crew_unresolved"], "impact": -round(pen, 3)})
    if m["rebooked"] + m["unprotected"]:
        ratio = m["unprotected"] / (m["rebooked"] + m["unprotected"])
        if ratio > 0:
            pen = min(0.12, ratio * 0.25)
            c -= pen
            factors.append({"label": "Travellers without same-day option", "impact": -round(pen, 3)})
    if spec.get("slot_priority"):
        c += 0.02
        factors.append({"label": "Deterministic slot plan (CDM-style)", "impact": 0.02})
    return round(max(0.42, min(0.96, c)), 2), factors


def window_of(disruptions):
    s, e = None, None
    for d in disruptions:
        if d["kind"] == "airport" and d.get("site", "DEL") == "DEL":
            for ws, we, _ in d["windows"]:
                s = ws if s is None else min(s, ws)
                e = we if e is None else max(e, we)
    return s, e


def build_options(world, disruptions, now, blocked_dests=(), uncert=None):
    uncert = uncert or {}
    trips = world["trips"]
    s, e = window_of(disruptions)
    has_airport = s is not None
    specs = []
    # A: hold & absorb
    specs.append(("A", "Hold & Absorb", "Keep every flight, absorb delay in the slot queue, rebook missed connections.",
                  {"cancel": [], "rail": [], "slot_priority": False, "allow_rail": False, "reserves": True}))
    # B: thin & protect (consolidate low-load duplicates, priority slot sequencing)
    cons = []
    if has_airport:
        base = simulate(world, disruptions, now, {"cancel": [], "slot_priority": True}, blocked_dests)
        dels = [t for t in trips.values() if t["mode"] == "flight" and t["orig"] == "DEL" and s - 30 <= t["dep"] <= e + 150]
        dels.sort(key=lambda t: t["booked"] / t["cap"])
        taken = set()
        for t in dels:
            if len(cons) >= 3:
                break
            if t["booked"] / t["cap"] > 0.78 or t["dest"] in blocked_dests or t["dest"] in RAIL_SHIFT_OK:
                continue
            sib = [x for x in trips.values() if x["mode"] == "flight" and x["orig"] == "DEL" and x["dest"] == t["dest"]
                   and x["id"] != t["id"] and x["id"] not in taken and 0 <= x["dep"] - t["dep"] <= 240]
            if sib and sum(x["cap"] - x["booked"] for x in sib) >= t["booked"] * 0.8:
                cons.append(t["id"])
                taken.add(t["id"])
                taken.update(x["id"] for x in sib)
    specs.append(("B", "Thin & Protect", "Consolidate low-load duplicate flights, give scarce runway slots to flights "
                  "carrying connections, premium and special-needs travellers.",
                  {"cancel": cons, "rail": [], "slot_priority": True, "allow_rail": False, "reserves": True}))
    # C: multimodal
    rail = []
    if has_airport:
        for t in trips.values():
            if (t["mode"] == "flight" and t["orig"] == "DEL" and t["dest"] in RAIL_SHIFT_OK and t["id"] not in cons
                    and s - 30 <= t["dep"] <= e + 150):
                st = RAIL_EQUIV[t["dest"]]
                free = sum(x["cap"] - x["booked"] for x in trips.values() if x["mode"] == "train" and x["dest"] == st
                           and t["dep"] + RAIL_TRANSFER <= x["dep"] <= t["dep"] + 300)
                if free >= t["booked"] * 0.9:
                    rail.append(t["id"])
    specs.append(("C", "Multimodal Shift", "Move short-haul passengers (Jaipur, Lucknow, Chandigarh) to rail, freeing "
                  "slots for long-haul flights, plus consolidation and priority sequencing.",
                  {"cancel": cons, "rail": rail, "slot_priority": True, "allow_rail": True, "reserves": True}))
    out = []
    for oid, name, desc, spec in specs:
        res = simulate(world, disruptions, now, spec, blocked_dests)
        conf, factors = confidence(world, disruptions, res, spec, uncert)
        out.append({"id": oid, "name": name, "desc": desc, "spec": spec, "metrics": res["metrics"],
                    "confidence": conf, "factors": factors, "actions": actions_for(world, spec, res),
                    "_res": res})
    return out


def actions_for(world, spec, res):
    trips = world["trips"]
    acts = []
    for tid in spec.get("cancel", ()):
        t = trips[tid]
        acts.append({"id": "cx-" + tid, "kind": "cancel", "trip": tid,
                     "text": "Consolidate %s DEL→%s (%d pax, %d%% load) into later same-route flight" % (
                         t["label"], t["dest"], t["booked"], 100 * t["booked"] // t["cap"])})
    for tid in spec.get("rail", ()):
        t = trips[tid]
        n = sum(1 for a in res["assign"].values() if a["orig_trip"] == tid and a["mode"] == "train")
        acts.append({"id": "rl-" + tid, "kind": "rail", "trip": tid,
                     "text": "Shift %s DEL→%s to rail: %d of %d pax on trains from New Delhi" % (
                         t["label"], t["dest"], n, t["booked"])})
    for tid, rid in res["reserves"].items():
        t = trips[tid]
        acts.append({"id": "rs-" + tid, "kind": "reserve", "trip": tid, "crew": rid,
                     "text": "Call out reserve crew %s for %s (duty-limit breach)" % (rid, t["label"])})
    if spec.get("slot_priority"):
        acts.append({"id": "slots", "kind": "slots",
                     "text": "Re-sequence DEL runway slots by connections, priority travellers and crew margin"})
    m = res["metrics"]
    acts.append({"id": "rebook", "kind": "rebook", "locked": True,
                 "text": "Rebook %d disrupted travellers (special needs & premium first), %d via rail" % (
                     m["rebooked"], m["by_rail"])})
    return acts


def apply_overrides(spec, excluded):
    spec = {k: (list(v) if isinstance(v, (list, set, tuple)) else v) for k, v in spec.items()}
    ex = set(excluded or ())
    spec["cancel"] = [t for t in spec.get("cancel", []) if "cx-" + t not in ex]
    spec["rail"] = [t for t in spec.get("rail", []) if "rl-" + t not in ex]
    spec["reserve_block"] = [x[3:] for x in ex if x.startswith("rs-")]
    if "slots" in ex:
        spec["slot_priority"] = False
    return spec


def summarize_trips(world, est):
    out = []
    for tid, t in world["trips"].items():
        e = est.get(tid, {"dep": t["dep"], "arr": t["arr"], "delay": 0, "status": "on_time"})
        out.append({"id": tid, "label": t["label"], "mode": t["mode"], "orig": t["orig"], "dest": t["dest"],
                    "dep": t["dep"], "arr": t["arr"], "dep_s": hhmm(t["dep"]), "arr_s": hhmm(t["arr"]),
                    "est_dep": e["dep"], "est_arr": e["arr"],
                    "est_dep_s": hhmm(e["dep"]) if e["dep"] is not None else "-",
                    "est_arr_s": hhmm(e["arr"]) if e["arr"] is not None else "-",
                    "delay": e["delay"], "status": e["status"], "type": t["type"], "cap": t["cap"],
                    "booked": t["booked"], "crew": t["crew"]})
    return out
