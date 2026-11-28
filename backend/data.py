"""Mock operational data: 80 flights, 20 trains, ~20k bookings, crew rosters, assets.

Everything is generated deterministically from a seed so every demo run is identical.
Times are minutes after midnight (local, IST).
"""
import math
import random
import string

SEED = 42

AIRPORTS = {
    "DEL": ("Delhi", 28.5562, 77.1000),
    "BOM": ("Mumbai", 19.0896, 72.8656),
    "BLR": ("Bengaluru", 13.1986, 77.7066),
    "MAA": ("Chennai", 12.9941, 80.1709),
    "HYD": ("Hyderabad", 17.2403, 78.4294),
    "CCU": ("Kolkata", 22.6547, 88.4467),
    "JAI": ("Jaipur", 26.8242, 75.8122),
    "LKO": ("Lucknow", 26.7606, 80.8893),
    "AMD": ("Ahmedabad", 23.0772, 72.6347),
    "PNQ": ("Pune", 18.5822, 73.9197),
    "GOI": ("Goa", 15.3808, 73.8314),
    "COK": ("Kochi", 10.1520, 76.4019),
    "IXC": ("Chandigarh", 30.6735, 76.7885),
    "ATQ": ("Amritsar", 31.7096, 74.7973),
    "VNS": ("Varanasi", 25.4524, 82.8593),
}

STATIONS = {
    "NDLS": ("New Delhi Rly", 28.6430, 77.2194),
    "JP": ("Jaipur Jn", 26.9196, 75.7878),
    "AGC": ("Agra Cantt", 27.1590, 77.9902),
    "LJN": ("Lucknow Jn", 26.8317, 80.9157),
    "CDG": ("Chandigarh Rly", 30.7046, 76.8213),
    "CNB": ("Kanpur Central", 26.4542, 80.3511),
}

# Airport -> rail station that serves the same city (used for multimodal recovery)
RAIL_EQUIV = {"DEL": "NDLS", "JAI": "JP", "LKO": "LJN", "IXC": "CDG"}

FIRST = ["Aarav", "Vivaan", "Aditya", "Ananya", "Diya", "Isha", "Kavya", "Rohan", "Arjun", "Priya", "Sneha",
         "Rahul", "Karthik", "Lakshmi", "Meera", "Nikhil", "Pooja", "Rajesh", "Sanjay", "Divya", "Farhan", "Zoya",
         "Harpreet", "Gurpreet", "Sourav", "Ritika", "Venkat", "Srinivas", "Anjali", "Deepak", "Tanvi", "Yash",
         "Neha", "Aditi", "Mohan", "Suresh", "Fatima", "Joseph", "Maria", "Arun", "Bhavna", "Kiran", "Swathi",
         "Ravi", "Sai", "Harini", "Gowtham", "Keerthi", "Imran", "Ayesha", "Manoj", "Rekha", "Vikram", "Nandini"]
LAST = ["Sharma", "Verma", "Iyer", "Reddy", "Nair", "Gupta", "Singh", "Khan", "Das", "Banerjee", "Patel", "Shah",
        "Menon", "Rao", "Pillai", "Joshi", "Kulkarni", "Chatterjee", "Naidu", "Mehta", "Kapoor", "Bose",
        "Fernandes", "Krishnan", "Subramanian", "Varma", "Chowdary", "Mishra", "Agarwal", "Saxena"]

AIRCRAFT = {"A320": 180, "A321": 220, "ATR72": 70}
SHORT_HAUL = {"JAI", "LKO", "IXC", "ATQ", "VNS"}

TRAIN_ROUTES = [
    ("JP", 270, "Pink City Express", ["15:05", "17:40", "19:15", "21:00"]),
    ("AGC", 120, "Taj Intercity", ["15:30", "17:10", "18:50", "20:40"]),
    ("LJN", 390, "Awadh Shatabdi", ["15:50", "18:05", "20:15", "22:10"]),
    ("CDG", 210, "Shivalik Express", ["16:20", "17:55", "19:40", "21:35"]),
    ("CNB", 300, "Ganga Intercity", ["15:15", "17:25", "19:50", "21:50"]),
]


def hhmm(m):
    m = int(round(m))
    d, m = divmod(m, 1440)
    s = "%02d:%02d" % divmod(m, 60)
    return s + ("+1" if d >= 1 else "")


def to_min(s):
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def dist_km(a, b):
    la1, lo1 = a[1], a[2]
    la2, lo2 = b[1], b[2]
    p = math.pi / 180
    x = (math.sin((la2 - la1) * p / 2) ** 2 + math.cos(la1 * p) * math.cos(la2 * p) * math.sin((lo2 - lo1) * p / 2) ** 2)
    return 12742 * math.asin(math.sqrt(x))


def node(code):
    return AIRPORTS.get(code) or STATIONS.get(code)


def lang_for(city_codes, rnd):
    codes = set(city_codes)
    if codes & {"MAA"} and rnd.random() < 0.55:
        return "ta"
    if codes & {"HYD"} and rnd.random() < 0.55:
        return "te"
    if codes & {"COK", "BLR", "CCU", "GOI", "PNQ", "BOM"}:
        return "en" if rnd.random() < 0.7 else "hi"
    return "hi" if rnd.random() < 0.55 else "en"


def generate(seed=SEED):
    rnd = random.Random(seed)
    trips = {}
    crews = {}
    used_pnr = set()

    def pnr():
        while True:
            p = "".join(rnd.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(6))
            if p not in used_pnr:
                used_pnr.add(p)
                return p

    def person():
        return rnd.choice(FIRST) + " " + rnd.choice(LAST)

    fn = [101]

    def add_flight(orig, dest, dep):
        d = dist_km(AIRPORTS[orig], AIRPORTS[dest])
        block = int(d / 760 * 60 + 28)
        if orig in SHORT_HAUL or dest in SHORT_HAUL:
            ac = "ATR72" if rnd.random() < 0.6 else "A320"
        else:
            ac = "A321" if rnd.random() < 0.35 else "A320"
        tid = "RR%d" % fn[0]
        fn[0] += rnd.choice([1, 2, 3, 4])
        cap = AIRCRAFT[ac]
        trips[tid] = {
            "id": tid, "label": "RR %s" % tid[2:], "mode": "flight", "orig": orig, "dest": dest,
            "dep": dep, "arr": dep + block, "block": block, "type": ac, "cap": cap,
            "target_load": rnd.uniform(0.55, 0.95), "booked": 0, "inbound": None, "dist": int(d),
        }
        # crew pairing
        cid = "CR-%03d" % (len(crews) + 1)
        landings = rnd.choice([1, 2, 2, 3, 3, 4])
        limit = 780 - max(0, landings - 2) * 30  # simplified FDP limit (min)
        used_before = rnd.choice([rnd.randint(40, 200), rnd.randint(200, 420), rnd.randint(420, 640), rnd.randint(500, 700)])
        used_before = min(used_before, limit - block - 90 - rnd.randint(8, 40))
        crews[cid] = {
            "id": cid, "trip": tid, "captain": "Capt. " + person(), "fo": "F/O " + person(),
            "cabin": 4 if ac != "ATR72" else 2, "duty_start": dep - 60 - used_before, "limit": limit,
            "landings": landings, "base": "DEL" if "DEL" in (orig, dest) else orig, "reserve": False,
        }
        trips[tid]["crew"] = cid
        return tid

    others = [c for c in AIRPORTS if c != "DEL"]
    # 30 arrivals into DEL, 15:30-21:30
    arr_times = sorted(rnd.randint(to_min("14:20"), to_min("20:40")) for _ in range(30))
    inbound = []
    for t in arr_times:
        o = rnd.choice(others)
        d = dist_km(AIRPORTS[o], AIRPORTS["DEL"])
        block = int(d / 760 * 60 + 28)
        inbound.append(add_flight(o, "DEL", t - block + 70))
    # 30 departures from DEL, 16:00-23:00
    dep_times = sorted(rnd.randint(to_min("16:00"), to_min("22:50")) for _ in range(30))
    outbound = []
    dests = others * 3
    rnd.shuffle(dests)
    for i, t in enumerate(dep_times):
        outbound.append(add_flight("DEL", dests[i], t))
    # make sure some trunk routes have 2+ frequencies (needed for consolidation)
    for dst, extra in (("BOM", 3), ("BLR", 2), ("JAI", 2), ("LKO", 2), ("HYD", 1), ("MAA", 1)):
        for _ in range(extra):
            outbound.append(add_flight("DEL", dst, rnd.randint(to_min("16:30"), to_min("22:30"))))
    # non-DEL flights to reach 80 total
    non_del_pairs = [("BOM", "BLR"), ("BLR", "BOM"), ("BOM", "MAA"), ("HYD", "BOM"), ("BLR", "CCU"), ("MAA", "HYD"),
                     ("GOI", "BOM"), ("PNQ", "BLR"), ("AMD", "BOM"), ("COK", "BLR"), ("BLR", "HYD"), ("CCU", "BOM"),
                     ("BOM", "GOI"), ("HYD", "MAA"), ("BLR", "PNQ"), ("BOM", "AMD"), ("MAA", "COK"), ("BLR", "GOI")]
    i = 0
    while sum(1 for t in trips.values() if t["mode"] == "flight") < 80:
        o, d = non_del_pairs[i % len(non_del_pairs)]
        add_flight(o, d, rnd.randint(to_min("15:00"), to_min("22:00")))
        i += 1

    # aircraft rotations: link DEL departures to earlier DEL arrivals of same type (45-150 min turn)
    free_in = set(inbound)
    for tid in sorted(outbound, key=lambda x: trips[x]["dep"]):
        t = trips[tid]
        cands = [x for x in free_in if trips[x]["type"] == t["type"] and 45 <= t["dep"] - trips[x]["arr"] <= 150]
        if cands:
            best = min(cands, key=lambda x: t["dep"] - trips[x]["arr"])
            t["inbound"] = best
            free_in.discard(best)

    # trains from NDLS
    tn = 4011
    for dest, dur, name, times in TRAIN_ROUTES:
        for s in times:
            dep = to_min(s)
            tid = "T%d" % tn
            cap = 720
            trips[tid] = {
                "id": tid, "label": "%d %s" % (tn, name), "mode": "train", "orig": "NDLS", "dest": dest,
                "dep": dep, "arr": dep + dur, "block": dur, "type": "Chair Car", "cap": cap,
                "target_load": rnd.uniform(0.6, 0.88), "booked": 0, "inbound": None,
                "dist": int(dist_km(STATIONS["NDLS"], STATIONS[dest]) * 1.25),
            }
            cid = "LP-%03d" % (len(crews) + 1)
            crews[cid] = {"id": cid, "trip": tid, "captain": "LP " + person(), "fo": "ALP " + person(), "cabin": 0,
                          "duty_start": dep - rnd.randint(30, 240), "limit": 660, "landings": 0, "base": "NDLS",
                          "reserve": False}
            trips[tid]["crew"] = cid
            tn += 3 if tn % 2 else 2

    # reserve (standby) crews at DEL
    reserves = []
    for i in range(5):
        cid = "RSV-%d" % (i + 1)
        crews[cid] = {"id": cid, "trip": None, "captain": "Capt. " + person(), "fo": "F/O " + person(),
                      "cabin": 4, "duty_start": None, "limit": 780, "landings": 0, "base": "DEL", "reserve": True,
                      "rating": "ATR72" if i == 4 else "A320"}
        reserves.append(cid)

    # passengers
    pax = {}

    def new_pax(legs, mode):
        pid = "P%05d" % (len(pax) + 1)
        r = rnd.random()
        tier = "Platinum" if r < 0.03 else "Gold" if r < 0.11 else "Silver" if r < 0.26 else "-"
        if mode == "train":
            tier = "-"
        r = rnd.random()
        need = "Wheelchair" if r < 0.015 else "Unaccompanied minor" if r < 0.02 else "Medical" if r < 0.025 else (
            "Infant" if r < 0.045 else None)
        cities = [trips[l]["orig"] for l in legs] + [trips[l]["dest"] for l in legs]
        ch = rnd.random()
        channel = "whatsapp" if ch < 0.42 else "sms" if ch < 0.7 else "app" if ch < 0.9 else "email"
        p = {"id": pid, "pnr": pnr(), "name": person(), "tier": tier, "need": need, "lang": lang_for(cities, rnd),
             "legs": list(legs), "channel": channel,
             "phone": "+91 9%d%dxx xx%03d" % (rnd.randint(0, 9), rnd.randint(0, 9), rnd.randint(0, 999))}
        pax[pid] = p
        for l in legs:
            trips[l]["booked"] += 1
        return pid

    # inbound DEL pax incl. connections
    for tid in inbound:
        t = trips[tid]
        n = int(t["cap"] * t["target_load"])
        for _ in range(n):
            if rnd.random() < 0.22:
                conns = [o for o in outbound if 60 <= trips[o]["dep"] - t["arr"] <= 320 and
                         trips[o]["booked"] < trips[o]["cap"] * trips[o]["target_load"] and trips[o]["dest"] != t["orig"]]
                if conns:
                    new_pax([tid, rnd.choice(conns)], "flight")
                    continue
            new_pax([tid], "flight")
    for tid, t in trips.items():
        if tid in inbound:
            continue
        n = int(t["cap"] * t["target_load"]) - t["booked"]
        for _ in range(max(0, n)):
            new_pax([tid], t["mode"])

    assets = [
        {"id": "DEL-RWY-29", "name": "Runway 29/11", "site": "DEL", "kind": "runway", "metric": "Surface friction (mu)",
         "unit": "", "nominal": 0.62, "noise": 0.01, "value": 0.62, "health": 98, "low_bad": True, "threshold": 0.4},
        {"id": "DEL-ILS-29", "name": "ILS localizer RWY 29", "site": "DEL", "kind": "navaid",
         "metric": "Course deviation", "unit": "uA", "nominal": 3.0, "noise": 0.4, "value": 3.0, "health": 97,
         "low_bad": False, "threshold": 12.0},
        {"id": "DEL-T3-BELT-07", "name": "Baggage belt T3-07", "site": "DEL", "kind": "baggage",
         "metric": "Motor temperature", "unit": "C", "nominal": 49.0, "noise": 1.2, "value": 49.0, "health": 94,
         "low_bad": False, "threshold": 75.0},
        {"id": "DEL-T3-JB-41", "name": "Jet bridge T3-41", "site": "DEL", "kind": "bridge",
         "metric": "Hydraulic pressure", "unit": "bar", "nominal": 160.0, "noise": 2.5, "value": 160.0, "health": 96,
         "low_bad": True, "threshold": 120.0},
        {"id": "RL-SIG-REW-42", "name": "Signal block Rewari km 42", "site": "NDLS-JP", "kind": "signal",
         "metric": "Track circuit current", "unit": "mA", "nominal": 205.0, "noise": 6.0, "value": 205.0,
         "health": 95, "low_bad": True, "threshold": 80.0},
        {"id": "RL-PM-AGC-07", "name": "Point machine AGC-07", "site": "NDLS-AGC", "kind": "points",
         "metric": "Throw time", "unit": "s", "nominal": 3.4, "noise": 0.15, "value": 3.4, "health": 93,
         "low_bad": False, "threshold": 6.0},
    ]

    for t in trips.values():
        t.pop("target_load", None)
    return {"trips": trips, "crews": crews, "pax": pax, "assets": assets, "reserves": reserves}


if __name__ == "__main__":
    d = generate()
    fl = [t for t in d["trips"].values() if t["mode"] == "flight"]
    tr = [t for t in d["trips"].values() if t["mode"] == "train"]
    conn = sum(1 for p in d["pax"].values() if len(p["legs"]) > 1)
    print(len(fl), "flights", len(tr), "trains", len(d["pax"]), "pax", conn, "connecting", len(d["crews"]), "crews")
