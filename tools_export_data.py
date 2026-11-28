import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "backend"))
import data, sim, agents
from data import hhmm, to_min
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from openpyxl.comments import Comment

w = data.generate()
cc, pc = {}, {}
for p in w["pax"].values():
    if len(p["legs"]) > 1:
        for l in p["legs"]: cc[l] = cc.get(l, 0) + 1
    if p["tier"] in ("Platinum", "Gold") or p["need"]:
        for l in p["legs"]: pc[l] = pc.get(l, 0) + 1
w["conn_count"], w["prio_count"] = cc, pc
trips, crews, pax = w["trips"], w["crews"], w["pax"]

F = "Arial"
HDR = PatternFill("solid", fgColor="0A1A66"); HF = Font(name=F, bold=True, color="FFFFFF")
BLUE = Font(name=F, color="0000FF"); BODY = Font(name=F); BOLD = Font(name=F, bold=True)
wb = Workbook()

def sheet(name, headers, rows, widths=None, inputs=()):
    ws = wb.create_sheet(name)
    ws.append(headers)
    for c in ws[1]:
        c.fill, c.font, c.alignment = HDR, HF, Alignment(vertical="center", wrap_text=True)
    for r in rows:
        ws.append(r)
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.font = BLUE if c.column in inputs else BODY
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    for i, h in enumerate(headers, 1):
        ws.column_dimensions[get_column_letter(i)].width = (widths or {}).get(i, max(10, min(34, len(str(h)) + 4)))
    ws.row_dimensions[1].height = 30
    return ws

# ---------------- Parameters
wsP = wb.active; wsP.title = "Parameters"
params = [
    ("Simulation constants", None, None),
    ("DEL runway slots per 15 min (normal)", sim.BASE_SLOTS, "Movements available to our operators per 15-minute bucket"),
    ("Minimum aircraft turnaround (min)", sim.TURN, "Inbound arrival + turn = earliest outbound departure"),
    ("Minimum connection time at DEL (min)", sim.MCT, "Connection breaks if arrival + MCT > onward departure"),
    ("Airport to New Delhi station transfer (min)", sim.RAIL_TRANSFER, "Used when rebooking onto trains"),
    ("Reserve crew call-out notice (min)", 90, "Reserve can only cover a flight departing 90+ min after 'now'"),
    ("Cost model (INR)", None, None),
] + [(k.replace("_", " "), v, "Per unit (see Calculation guide)") for k, v in sim.COST.items()] + [
    ("Recommendation weights", None, None),
] + [(k, v, "Share of the score; confidence adds 15%") for k, v in agents.Engine.WEIGHTS.items()] + [
    ("Confidence", None, None), ("Base confidence", 0.93, "Uncertainties are subtracted from this"),
    ("Data generation", None, None), ("Random seed", data.SEED, "Same seed = same network; 'New day' picks a random seed"),
]
wsP.append(["Parameter", "Value", "Meaning"])
for c in wsP[1]: c.fill, c.font = HDR, HF
for name, val, note in params:
    wsP.append([name, val, note])
    r = wsP.max_row
    if val is None:
        wsP.cell(r, 1).font = BOLD
    else:
        wsP.cell(r, 1).font = BODY; wsP.cell(r, 2).font = BLUE; wsP.cell(r, 3).font = BODY
wsP.column_dimensions["A"].width = 44; wsP.column_dimensions["B"].width = 12; wsP.column_dimensions["C"].width = 70

# ---------------- Locations
rows = [[k, v[0], "Airport", v[1], v[2], data.RAIL_EQUIV.get(k, "")] for k, v in data.AIRPORTS.items()]
rows += [[k, v[0], "Rail station", v[1], v[2], ""] for k, v in data.STATIONS.items()]
sheet("Locations", ["Code", "Name", "Type", "Latitude", "Longitude", "Rail station in same city"], rows, {2: 18, 6: 24})

# ---------------- Flights / Trains
def trip_rows(mode):
    out = []
    for t in sorted((t for t in trips.values() if t["mode"] == mode), key=lambda t: t["dep"]):
        out.append([t["id"], t["label"], t["orig"], t["dest"], hhmm(t["dep"]), hhmm(t["arr"]), t["block"], t["type"],
                    t["cap"], t["booked"], None, t.get("inbound") or "", t["crew"], t["dist"],
                    cc.get(t["id"], 0), pc.get(t["id"], 0)])
    return out
hdr = ["Trip ID", "Label", "From", "To", "Sched dep", "Sched arr", "Block (min)", "Equipment", "Capacity", "Booked",
       "Load factor", "Inbound aircraft (rotation)", "Crew ID", "Distance (km)", "Connecting pax", "Priority pax"]
for nm, mode in (("Flights", "flight"), ("Trains", "train")):
    ws = sheet(nm, hdr, trip_rows(mode), {2: 24 if mode == "train" else 12, 12: 16})
    for r in range(2, ws.max_row + 1):
        ws.cell(r, 11).value = "=IFERROR(J%d/I%d,0)" % (r, r); ws.cell(r, 11).number_format = "0.0%"
    n = ws.max_row
    ws.cell(n + 2, 1, "Total").font = BOLD
    for col in (9, 10, 15, 16):
        L = get_column_letter(col)
        ws.cell(n + 2, col, "=SUM(%s2:%s%d)" % (L, L, n)).font = BOLD
    ws.cell(n + 2, 11, "=IFERROR(J%d/I%d,0)" % (n + 2, n + 2)).number_format = "0.0%"

# ---------------- Crew
rows = []
for c in crews.values():
    t = trips.get(c["trip"]) if c["trip"] else None
    rows.append([c["id"], c["trip"] or "standby", t["label"] if t else "", c["captain"], c["fo"], c["cabin"],
                 hhmm(c["duty_start"]) if c["duty_start"] is not None else "on call", c["duty_start"] if c["duty_start"] is not None else "",
                 c["limit"], c["landings"], t["arr"] if t else "", None, None, c.get("rating", "")])
ws = sheet("Crew", ["Crew ID", "Trip", "Trip label", "Commander", "Second", "Cabin crew", "Duty start", "Duty start (min)",
                    "Duty limit (min)", "Landings", "Sched arrival (min)", "Sched duty used (min)", "Margin before breach (min)", "Reserve rating"],
           rows, {3: 22, 4: 26, 5: 26})
for r in range(2, ws.max_row + 1):
    ws.cell(r, 12).value = '=IF(OR(H%d="",K%d=""),"",K%d+30-H%d)' % (r, r, r, r)
    ws.cell(r, 13).value = '=IF(L%d="","",I%d-L%d)' % (r, r, r)
ws.cell(1, 12).comment = Comment("Arrival + 30 min post-flight duties - duty start", "ResiliRoute")
ws.cell(1, 13).comment = Comment("Minutes of delay this crew can absorb before breaching its FDTL limit", "ResiliRoute")

# ---------------- Bookings
rows = []
for p in pax.values():
    l = p["legs"]
    rows.append([p["pnr"], p["name"], p["tier"], p["need"] or "", p["lang"], p["channel"], l[0], trips[l[0]]["label"],
                 l[1] if len(l) > 1 else "", trips[l[1]]["label"] if len(l) > 1 else "", "Yes" if len(l) > 1 else "No",
                 trips[l[0]]["orig"], trips[l[-1]]["dest"]])
sheet("Bookings", ["PNR", "Name", "Tier", "Special need", "Language", "Channel", "Leg 1 trip", "Leg 1 label", "Leg 2 trip",
                   "Leg 2 label", "Connecting", "Origin", "Final destination"], rows, {2: 24, 4: 20, 8: 24, 10: 14})

# ---------------- Assets + repair history
rows = [[a["id"], a["name"], a["site"], a["kind"], a["metric"], a["unit"], a["nominal"], a["noise"], a["threshold"],
         "Below" if a["low_bad"] else "Above"] for a in w["assets"]]
sheet("Assets", ["Asset ID", "Name", "Site", "Kind", "Telemetry metric", "Unit", "Nominal", "Noise (1 sd)", "Alarm threshold",
                 "Alarm when value is"], rows, {2: 28, 5: 24})
rows = []
for aid in ("DEL-ILS-29", "RL-SIG-REW-42", "DEL-RWY-29"):
    for (bw, night, parts), d in agents._history(aid, agents.FAULTS[aid]["base"]):
        rows.append([aid, "Yes" if bw else "No", "Yes" if night else "No", "Yes" if parts else "No", round(d, 1)])
sheet("Repair history", ["Asset ID", "Bad weather", "Night", "Parts on site", "Repair time (min)"], rows, {1: 18})

# ---------------- Storm scenario: capacity, impact, options
storm = {"id": "storm", "kind": "airport", "site": "DEL", "label": "Thunderstorm over DEL", "severity": "HIGH",
         "windows": [(to_min("17:00"), to_min("17:15"), 0.6), (to_min("17:15"), to_min("18:50"), 0.0), (to_min("18:50"), to_min("19:40"), 0.5)],
         "reason": "storm"}
now = to_min("16:40")
rows = []
for b in range(to_min("16:00"), to_min("22:00"), 15):
    dem = sum(1 for t in trips.values() if t["mode"] == "flight" and ((t["dest"] == "DEL" and b <= t["arr"] < b + 15) or (t["orig"] == "DEL" and b <= t["dep"] < b + 15)))
    rows.append([hhmm(b), sim.airport_factor([storm], b), None, dem])
ws = sheet("Storm capacity", ["15-min bucket", "Capacity factor", "Slots available", "Scheduled DEL movements"], rows)
for r in range(2, ws.max_row + 1):
    ws.cell(r, 3).value = "=ROUND(Parameters!$B$3*B%d,0)" % r
    ws.cell(r, 2).number_format = "0%"; ws.cell(r, 2).font = BLUE

base = sim.simulate(w, [storm], now, {"reserves": False})
opts = sim.build_options(w, [storm], now)
rows = []
for tid, t in sorted(trips.items(), key=lambda x: x[1]["dep"]):
    r = [tid, t["label"], t["orig"], t["dest"], hhmm(t["dep"])]
    for res in [base] + [o["_res"] for o in opts]:
        e = res["est"][tid]
        r += ["cancelled" if e.get("cancelled") else hhmm(e["dep"]), e["delay"] if e["delay"] is not None else "", e["status"]]
    rows.append(r)
h = ["Trip ID", "Label", "From", "To", "Sched dep"]
for nm in ["Do nothing", "A", "B", "C"]:
    h += ["%s est dep" % nm, "%s delay (min)" % nm, "%s status" % nm]
sheet("Storm trips", h, rows, {2: 24})

keys = [("cost_lakh", "Cost (INR lakh)"), ("protected_pct", "Protected same day %"), ("missed_connections", "Missed connections"),
        ("crew_breaches", "Crew breaches (before reserves)"), ("reserves_used", "Reserve crews used"), ("crew_unresolved", "Crew breaches left"),
        ("avg_delay", "Avg delay per affected traveller (min)"), ("flight_delay_min", "Total flight delay (min)"),
        ("pax_affected", "Travellers affected"), ("priority_affected", "Priority travellers affected"), ("rebooked", "Travellers rebooked"),
        ("by_rail", "Moved to rail"), ("unprotected", "No same-day option"), ("cancelled", "Flights consolidated / replaced"),
        ("trips_affected", "Trips affected")]
ws = wb.create_sheet("Storm options")
ws.append(["Metric", "Do nothing", "A Hold & Absorb", "B Thin & Protect", "C Multimodal Shift"])
for c in ws[1]: c.fill, c.font = HDR, HF
for k, lab in keys:
    ws.append([lab, base["metrics"][k]] + [o["metrics"][k] for o in opts])
ws.append(["Confidence", ""] + [o["confidence"] for o in opts])
for c in ws[ws.max_row][2:]: c.number_format = "0%"
rec = agents.Engine._recommend(agents.Engine, opts)
ws.append(["Score (default weights)", ""] + [o["score"] for o in opts])
ws.append(["Recommended", ""] + ["Yes" if o["id"] == rec else "" for o in opts])
ws.append([])
ws.append(["Confidence factors", "", "A", "B", "C"]); ws.cell(ws.max_row, 1).font = BOLD
labels = []
for o in opts:
    for f in o["factors"]:
        if f["label"] not in labels: labels.append(f["label"])
for lab in labels:
    ws.append([lab, ""] + [next((f["impact"] for f in o["factors"] if f["label"] == lab), 0) for o in opts])
ws.append([])
ws.append(["Actions per option"]); ws.cell(ws.max_row, 1).font = BOLD
for o in opts:
    for a in o["actions"]:
        ws.append(["Option " + o["id"], a["text"]])
for row in ws.iter_rows(min_row=2):
    for c in row:
        if c.font != BOLD and not c.font.bold: c.font = BODY
ws.column_dimensions["A"].width = 40
for col in "BCDE": ws.column_dimensions[col].width = 20
ws.freeze_panes = "B2"

# ---------------- README first
ws = wb.create_sheet("README", 0)
lines = [
    ("ResiliRoute: backend data export", True),
    ("Team Genesis, Hexaware Mavericks Gen AI Designathon", False),
    ("", False),
    ("All data is simulated and generated by backend/data.py with seed %d. 'Generate a new day' in the app uses a random seed." % data.SEED, False),
    ("Blue text = an input or assumption. Black = a formula or generated value.", False),
    ("", False),
    ("Sheets", True),
    ("Parameters: every constant the simulator, cost model, scoring and confidence use.", False),
    ("Locations: 15 airports and 6 rail stations with coordinates.", False),
    ("Flights: %d flights with schedule, equipment, capacity, bookings and aircraft rotations." % sum(1 for t in trips.values() if t["mode"] == "flight"), False),
    ("Trains: %d trains from New Delhi station." % sum(1 for t in trips.values() if t["mode"] == "train"), False),
    ("Crew: %d crew pairings and standby crews with duty limits and margins (formulas)." % len(crews), False),
    ("Bookings: %s travellers with tier, special needs, language, channel and itinerary." % format(len(pax), ","), False),
    ("Assets: 6 monitored assets and their telemetry thresholds.", False),
    ("Repair history: the synthetic past repairs the k-NN repair-window estimator learns from.", False),
    ("Storm capacity: runway slots per 15 minutes during the Delhi thunderstorm scenario.", False),
    ("Storm trips: estimated times for every trip under do-nothing and Options A, B and C.", False),
    ("Storm options: the metrics, confidence factors, scores and actions behind the three recovery options.", False),
]
for text, b in lines:
    ws.append([text]); ws.cell(ws.max_row, 1).font = Font(name=F, bold=b, size=14 if text.startswith("ResiliRoute") else 11)
ws.column_dimensions["A"].width = 120
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ResiliRoute_Backend_Data.xlsx")
wb.save(out); print("saved", out, len(pax), "bookings")
