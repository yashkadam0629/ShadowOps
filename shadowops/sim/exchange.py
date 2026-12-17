"""Simulated game-ad exchange.

Builds two weeks of hourly delivery for game publishers, placements and campaigns,
writes it to a SQLite "warehouse" (what ops tools and agents can query) and keeps
the injected faults in a separate ground-truth list (what only the evaluator sees).

Fault types (each is what ops teams actually see in game advertising):
  campaign level  : narrow targeting (under-delivery), front-loaded pacing (overspend),
                    broken creative, invalid traffic from one publisher
  placement level : SDK outage on one placement
  billing level   : timezone mismatch, unconverted currency, verification IVT filtering,
                    missing report hours
  decoys          : regional holiday traffic surge, weekend uplift (should NOT trigger action)
"""
from __future__ import annotations

import math
import random
import sqlite3
from dataclasses import dataclass, field

DAYS = 14
FX = {"USD": 1.0, "IDR": 16200.0, "INR": 84.0, "PHP": 57.0, "VND": 25400.0, "AUD": 1.55, "SGD": 1.35, "THB": 35.5}
REGIONS = [("ID", 7, "IDR"), ("IN", 5, "INR"), ("PH", 8, "PHP"), ("VN", 7, "VND"), ("AU", 10, "AUD"),
           ("SG", 8, "SGD"), ("TH", 7, "THB"), ("MY", 8, "USD")]
GAME_WORDS = ["Pixel", "Nitro", "Galaxy", "Jungle", "Turbo", "Mystic", "Block", "Shadow", "Candy", "Dragon", "Rocket",
              "Kingdom", "Drift", "Bubble", "Arena", "Ninja"]
GAME_KINDS = ["Racers", "Legends", "Quest", "Clash", "Puzzle", "Tycoon", "Heroes", "Royale", "Farm", "Strike"]
FORMATS = {"rewarded_video": (0.020, 0.92), "interstitial": (0.012, 0.75), "intrinsic_billboard": (0.004, 0.68)}


@dataclass
class Truth:
    """Ground truth for one reviewable case. Never written to the warehouse."""
    case_id: str
    case_type: str          # campaign_review | placement_health | billing_check
    day: int
    subject: str            # campaign / placement / publisher id
    action: str
    cause: str
    params: dict = field(default_factory=dict)


@dataclass
class World:
    seed: int
    db: sqlite3.Connection
    truths: dict[str, Truth]
    faults: list[dict]


def _schema(db: sqlite3.Connection) -> None:
    db.executescript("""
    CREATE TABLE publishers (publisher_id TEXT PRIMARY KEY, name TEXT, region TEXT, tz_offset INTEGER,
                             report_currency TEXT, platform TEXT);
    CREATE TABLE placements (placement_id TEXT PRIMARY KEY, publisher_id TEXT, format TEXT, base_hourly_avails INTEGER);
    CREATE TABLE campaigns (campaign_id TEXT PRIMARY KEY, advertiser TEXT, budget_usd REAL, cpm_usd REAL,
                            start_day INTEGER, end_day INTEGER, target_regions TEXT, target_formats TEXT);
    CREATE TABLE delivery_hourly (day INTEGER, hour INTEGER, campaign_id TEXT, placement_id TEXT, publisher_id TEXT,
                                  impressions INTEGER, viewable INTEGER, clicks INTEGER, spend_usd REAL);
    CREATE TABLE avails_hourly (day INTEGER, hour INTEGER, placement_id TEXT, avails INTEGER);
    CREATE TABLE publisher_reports_daily (publisher_id TEXT, report_day INTEGER, impressions INTEGER,
                                          revenue REAL, currency TEXT, hours_reported INTEGER);
    CREATE TABLE verification_daily (publisher_id TEXT, day INTEGER, impressions INTEGER, ivt_rate REAL);
    CREATE TABLE fx_rates (currency TEXT PRIMARY KEY, per_usd REAL);
    CREATE TABLE calendar (day INTEGER, region TEXT, note TEXT);
    """)


def build_world(seed: int, n_publishers: int = 12, n_campaigns: int = 16) -> World:
    r = random.Random(seed)
    db = sqlite3.connect(":memory:", check_same_thread=False)
    _schema(db)
    truths: dict[str, Truth] = {}
    faults: list[dict] = []
    db.executemany("INSERT INTO fx_rates VALUES (?, ?)", list(FX.items()))

    # ---- publishers and placements
    pubs, plcs = [], []
    names = r.sample([f"{a} {b}" for a in GAME_WORDS for b in GAME_KINDS], n_publishers)
    for i in range(n_publishers):
        reg, tz, cur = REGIONS[i % len(REGIONS)] if i < len(REGIONS) else r.choice(REGIONS)
        pid = f"PUB{i:02d}"
        pubs.append(dict(publisher_id=pid, name=names[i], region=reg, tz=tz, currency=cur,
                         platform=r.choice(["mobile", "mobile", "pc", "console"])))
        for fmt in r.sample(list(FORMATS), 2):
            plcs.append(dict(placement_id=f"{pid}-{ {'rewarded_video': 'RV', 'interstitial': 'IS', 'intrinsic_billboard': 'BB'}[fmt]}", publisher_id=pid, format=fmt,
                             base=r.choice([3000, 5000, 8000, 12000, 20000])))
    # a small, region-exclusive publisher makes "narrow targeting" possible
    tiny = pubs[-1]
    tiny["region"] = "NZ"
    tiny["tz"] = 12
    tiny["currency"] = "USD"
    for p in plcs:
        if p["publisher_id"] == tiny["publisher_id"]:
            p["base"] = 400
    db.executemany("INSERT INTO publishers VALUES (?,?,?,?,?,?)",
                   [(p["publisher_id"], p["name"], p["region"], p["tz"], p["currency"], p["platform"]) for p in pubs])
    db.executemany("INSERT INTO placements VALUES (?,?,?,?)", [(p["placement_id"], p["publisher_id"], p["format"], p["base"]) for p in plcs])
    pub_by = {p["publisher_id"]: p for p in pubs}

    # ---- calendar decoy: a regional holiday surge
    holiday_region, holiday_day = r.choice([p["region"] for p in pubs[:8]]), r.randint(5, 10)
    db.execute("INSERT INTO calendar VALUES (?,?,?)", (holiday_day, holiday_region, "public holiday: gaming traffic surge expected"))

    # ---- campaigns
    camps = []
    regions = sorted({p["region"] for p in pubs if p["region"] != "NZ"})
    for j in range(n_campaigns):
        start = r.randint(0, 3)
        end = min(DAYS - 1, start + r.randint(9, 13))
        while True:
            tr = r.sample(regions, r.randint(2, 4))
            tf = r.sample(list(FORMATS), r.randint(1, 3))
            if sum(1 for p in plcs if pub_by[p["publisher_id"]]["region"] in tr and p["format"] in tf) >= 3:
                break
        camps.append(dict(campaign_id=f"CMP{j:02d}", advertiser=r.choice(["SnackCo", "TelcoOne", "StreamMax", "ShoeHub",
                                                                         "BankLite", "RideNow", "QuickMart", "FizzDrink"]),
                          budget=0.0, cpm=round(r.uniform(2.5, 9.0), 2), start=start, end=end, regions=tr, formats=tf,
                          ctr_mult=r.uniform(0.7, 1.4)))
    # ---- assign campaign faults (about half the campaigns)
    kinds = ["narrow_targeting", "frontload", "broken_creative", "ivt_publisher"]
    ids = r.sample(range(n_campaigns), k=min(n_campaigns, 8))
    camp_fault = {}
    for k, j in enumerate(ids):
        kind = kinds[k % len(kinds)]
        c = camps[j]
        f = {"kind": kind, "campaign_id": c["campaign_id"], "day": r.randint(c["start"] + 2, max(c["start"] + 3, c["end"] - 3))}
        if kind == "narrow_targeting":
            c["regions"] = ["NZ"]
            c["formats"] = list(FORMATS)
            f["day"] = c["start"]
        if kind == "frontload":
            f["day"] = c["start"]
        if kind == "ivt_publisher":
            cands = [p for p in pubs if p["region"] in c["regions"]]
            f["publisher_id"] = r.choice(cands)["publisher_id"]
        camp_fault[c["campaign_id"]] = f
        faults.append(f)

    eligible = {c["campaign_id"]: [p for p in plcs if pub_by[p["publisher_id"]]["region"] in c["regions"] and p["format"] in c["formats"]]
                for c in camps}
    # budget sized so a healthy campaign takes ~45-70% of its eligible inventory
    for c in camps:
        days = c["end"] - c["start"] + 1
        inv = sum(p["base"] for p in eligible[c["campaign_id"]]) * 24 * days
        share = 0.06 if camp_fault.get(c["campaign_id"], {}).get("kind") != "narrow_targeting" else 0.06
        target_inv = inv * share if c["regions"] != ["NZ"] else 400 * 2 * 24 * days * 6   # narrow: wants ~6x what exists
        c["budget"] = round(target_inv * c["cpm"] / 1000, 2)
    db.executemany("INSERT INTO campaigns VALUES (?,?,?,?,?,?,?,?)",
                   [(c["campaign_id"], c["advertiser"], c["budget"], c["cpm"], c["start"], c["end"],
                     ",".join(c["regions"]), ",".join(c["formats"])) for c in camps])

    # ---- placement outage (one placement, 1-2 days)
    outages = {}
    for op in r.sample([p for p in plcs if p["publisher_id"] != tiny["publisher_id"]], 2):
        od, ol = r.randint(4, 11), r.randint(1, 2)
        outages[op["placement_id"]] = (od, ol)
        faults.append({"kind": "placement_outage", "placement_id": op["placement_id"], "day": od, "days": ol})

    # ---- hourly delivery
    rows, avail_rows = [], []
    hourly = {}   # (day, campaign, publisher) -> [imps, clicks, spend, viewable]
    for d in range(DAYS):
        weekend = (d % 7) in (5, 6)
        for p in plcs:
            pub = pub_by[p["publisher_id"]]
            for h in range(24):
                local = (h + pub["tz"]) % 24
                diurnal = 0.35 + 0.65 * (0.5 - 0.5 * math.cos(2 * math.pi * (local - 4) / 24))
                mult = (1.3 if weekend else 1.0) * (2.0 if (pub["region"] == holiday_region and d == holiday_day) else 1.0)
                av = int(p["base"] * diurnal * mult * r.uniform(0.9, 1.1))
                o = outages.get(p["placement_id"])
                if o and o[0] <= d < o[0] + o[1]:
                    av = int(av * 0.02)
                avail_rows.append((d, h, p["placement_id"], av))
                p.setdefault("_av", {})[(d, h)] = av
        for c in camps:
            if not (c["start"] <= d <= c["end"]):
                continue
            f = camp_fault.get(c["campaign_id"], {})
            days_total = c["end"] - c["start"] + 1
            daily_target = c["budget"] / days_total
            pace = 1.0
            if f.get("kind") == "frontload":
                pace = 2.2 if d < c["start"] + (days_total // 2) else 0.25
            for p in eligible[c["campaign_id"]]:
                pub = pub_by[p["publisher_id"]]
                share_of_avails = min(0.6, (daily_target * 1000 / c["cpm"]) / max(1, sum(q["base"] for q in eligible[c["campaign_id"]]) * 24 * 0.675))
                ctr, vr = FORMATS[p["format"]]
                ctr *= c["ctr_mult"]
                for h in range(24):
                    imps = int(p["_av"][(d, h)] * share_of_avails * pace * r.uniform(0.92, 1.08))
                    if imps <= 0:
                        continue
                    c_ctr, c_vr = ctr, vr
                    if f.get("kind") == "broken_creative" and d >= f["day"]:
                        c_ctr, c_vr = ctr * 0.02, 0.06
                    if f.get("kind") == "ivt_publisher" and d >= f["day"] and p["publisher_id"] == f["publisher_id"]:
                        c_ctr, c_vr = ctr * 7.0, 0.22
                    clicks = sum(1 for _ in range(min(imps, 400)) if r.random() < c_ctr) * max(1, imps // 400) if imps > 0 else 0
                    view = int(imps * c_vr * r.uniform(0.95, 1.05))
                    spend = round(imps * c["cpm"] / 1000, 4)
                    rows.append((d, h, c["campaign_id"], p["placement_id"], p["publisher_id"], imps, view, clicks, spend))
                    k = (d, p["publisher_id"])
                    acc = hourly.setdefault(k, [[0] * 24, [0.0] * 24])
                    acc[0][h] += imps
                    acc[1][h] += spend
    db.executemany("INSERT INTO delivery_hourly VALUES (?,?,?,?,?,?,?,?,?)", rows)
    db.executemany("INSERT INTO avails_hourly VALUES (?,?,?,?)", avail_rows)

    # ---- billing reports per publisher/day with discrepancy faults
    bill_kinds = ["timezone", "currency", "ivt_filtering", "missing_data"]
    bill_faults = {}
    pub_ids = [p["publisher_id"] for p in pubs]
    for k, pid in enumerate(r.sample(pub_ids, k=len(pub_ids))):
        kind = bill_kinds[k % 4] if k < 8 else None
        if kind:
            bill_faults[pid] = {"kind": kind, "from_day": r.randint(2, 9)}
            faults.append({"kind": "billing_" + kind, "publisher_id": pid, "day": bill_faults[pid]["from_day"]})
    pr, vr_rows = [], []
    for pid in pub_ids:
        pub = pub_by[pid]
        bf = bill_faults.get(pid)
        for d in range(DAYS):
            acc = hourly.get((d, pid))
            if acc is None:
                continue
            imps, rev, hours = sum(acc[0]), sum(acc[1]), 24
            cur = "USD"
            noise = r.uniform(-0.015, 0.015)
            rep_imps, rep_rev = int(imps * (1 + noise)), rev * (1 + noise)
            ver_imps, ivt = int(imps * r.uniform(0.985, 1.0)), round(r.uniform(0.002, 0.012), 4)
            active = bf is not None and d >= bf["from_day"]
            if active and bf["kind"] == "timezone":
                # publisher closes its day at local midnight: shift hours across day boundary
                prev = hourly.get((d - 1, pid))
                off = pub["tz"] if pub["tz"] else 7
                take_prev = sum(prev[0][24 - off:]) if prev else 0
                take_prev_rev = sum(prev[1][24 - off:]) if prev else 0
                rep_imps = int((sum(acc[0][:24 - off]) + take_prev) * (1 + noise))
                rep_rev = (sum(acc[1][:24 - off]) + take_prev_rev) * (1 + noise)
            if active and bf["kind"] == "currency":
                cur = pub["currency"] if pub["currency"] != "USD" else "IDR"
                rep_rev = rep_rev * FX[cur]
            if active and bf["kind"] == "ivt_filtering":
                ivt = round(r.uniform(0.12, 0.25), 4)
                ver_imps = int(imps * (1 - ivt))
            if active and bf["kind"] == "missing_data":
                hours = r.randint(17, 21)
                rep_imps = int(sum(acc[0][:hours]) * (1 + noise))
                rep_rev = sum(acc[1][:hours]) * (1 + noise)
            if active and bf["kind"] == "timezone" and abs(rep_imps / max(1, imps) - 1) < 0.03:
                active = False      # shift happened but the totals still agree: nothing to fix that day
            pr.append((pid, d, rep_imps, round(rep_rev, 2), cur, hours))
            vr_rows.append((pid, d, ver_imps, ivt))
            if d >= 1:     # billing check is done the next day, for day d
                cause = bf["kind"] if active else "within_tolerance"
                action = {"timezone": "restate_timezone", "currency": "convert_currency", "ivt_filtering": "apply_ivt_credit",
                          "missing_data": "request_missing_data", "within_tolerance": "accept"}[cause]
                cid = f"BILL-{pid}-d{d}"
                truths[cid] = Truth(cid, "billing_check", d, pid, action, cause)
    db.executemany("INSERT INTO publisher_reports_daily VALUES (?,?,?,?,?,?)", pr)
    db.executemany("INSERT INTO verification_daily VALUES (?,?,?,?)", vr_rows)

    # ---- campaign review and placement health truths (day d reviewed at end of day d, d >= start+1)
    for c in camps:
        f = camp_fault.get(c["campaign_id"], {})
        for d in range(c["start"] + 1, c["end"]):
            action, cause, params = "no_action", "healthy", {}
            if f.get("kind") == "narrow_targeting":
                action, cause = "broaden_targeting", "insufficient_inventory"
            elif f.get("kind") == "frontload" and d < c["start"] + (c["end"] - c["start"] + 1) // 2:
                action, cause = "throttle", "overspend_pacing"
            elif f.get("kind") == "broken_creative" and d >= f["day"]:
                action, cause = "replace_creative", "creative_broken"
            elif f.get("kind") == "ivt_publisher" and d >= f["day"]:
                action, cause, params = "block_publisher", "invalid_traffic", {"publisher_id": f["publisher_id"]}
            elif f.get("kind") == "frontload":
                action, cause = "no_action", "pacing_recovering"
            cid = f"CAMP-{c['campaign_id']}-d{d}"
            truths[cid] = Truth(cid, "campaign_review", d, c["campaign_id"], action, cause, params)
    for p in plcs:
        for d in range(1, DAYS):
            o = outages.get(p["placement_id"])
            bad = bool(o) and o[0] <= d < o[0] + o[1]
            cid = f"PLC-{p['placement_id']}-d{d}"
            truths[cid] = Truth(cid, "placement_health", d, p["placement_id"],
                                "pause_and_notify" if bad else "no_action", "sdk_outage" if bad else "healthy")
    db.executescript("""
    CREATE INDEX ix_del_c ON delivery_hourly(campaign_id, day);
    CREATE INDEX ix_del_p ON delivery_hourly(publisher_id, day);
    CREATE INDEX ix_av ON avails_hourly(placement_id, day);
    CREATE INDEX ix_av_d ON avails_hourly(day);
    """)
    db.commit()
    return World(seed, db, truths, faults)
