"""Synthetic bills, customers and neighbouring shops (extends data_gen.py).

  bills.csv   bill_id, date, hour, customer, product, qty, unit_price     (last 365 days)
  peers.csv   shop, product, category, units_per_day, price, cost, mrp    (10 made-up shops)

Bills are built by handing out each day's REAL sales to shoppers, so bills.csv always adds up to
sales.csv. Hidden truths, used only for marking the models: which products are bought together,
each customer's type, and the date a customer stopped coming (truth_customers.csv, truth.json).
"""
import numpy as np
import pandas as pd

from .config import PRODUCTS

BILL_DAYS = 365
HOURS = np.arange(7, 22)                 # open from 7 am; the last hour starts at 9 pm

# type: (number of customers, chance of coming on a day, taste by category, morning share)
CUSTOMER_TYPES = {
    "Daily fresh": (60, 0.55, dict(dairy=6, produce=5, staples=0.6, snacks=0.7, beverages=0.5, care=0.4, festival=0.6), 0.75),
    "Monthly stocker": (70, 0.12, dict(dairy=1.0, produce=1.2, staples=11, snacks=2.0, beverages=2.0, care=9, festival=2.0), 0.45),
    "Snacker": (50, 0.32, dict(dairy=0.4, produce=0.2, staples=0.2, snacks=6, beverages=7, care=0.4, festival=0.8), 0.15),
}
WALK_INS = 30                            # unknown shoppers a day: no name on the bill

# planted truth: when the second product is sold, this share goes to a bill that has the first
PAIRS = {("Chips", "Cold drink 750ml"): 0.45, ("Bread", "Eggs tray"): 0.60,
         ("Biscuits", "Tea powder 250g"): 0.60, ("Rice 5kg", "Toor dal 1kg"): 0.45,
         ("Sweets box 250g", "Dry fruits pack"): 0.55}

# products our shop does not sell yet: name, category, cost, MRP, usual price, units/day in an average shop
NEW_PRODUCTS = [
    ("Poha 500g", "staples", 28, 40, 37, 5.0), ("Ghee 500ml", "staples", 255, 320, 305, 1.5),
    ("Salt 1kg", "staples", 18, 28, 26, 6.0), ("Detergent 1kg", "care", 95, 130, 122, 4.0),
    ("Dishwash bar", "care", 8, 10, 10, 9.0), ("Sanitary pads", "care", 32, 45, 42, 3.0),
    ("Ketchup 500g", "snacks", 85, 120, 112, 2.0), ("Namkeen 200g", "snacks", 38, 55, 52, 8.0),
    ("Coffee 100g", "beverages", 140, 185, 175, 2.0), ("Butter 100g", "dairy", 48, 58, 56, 5.0),
    ("Banana dozen", "produce", 38, None, 58, 7.0), ("Diyas pack", "festival", 20, 40, 36, 0.8),
]


def _hour_weights(morning, weekend):
    """Two rushes, around 8 am and 7 pm. Weekends start later and are flatter."""
    am = np.exp(-0.5 * ((HOURS - (10 if weekend else 8)) / 1.6) ** 2)
    pm = np.exp(-0.5 * ((HOURS - 19) / 1.7) ** 2)
    w = morning * am / am.sum() + (1 - morning) * pm / pm.sum() + (0.02 if weekend else 0.012)
    return w / w.sum()


def make_bills(sales, seed=7):
    """Split daily sales into bills. Returns (bills, true customer table)."""
    rng = np.random.default_rng(seed + 1000)
    sales = sales.assign(date=pd.to_datetime(sales["date"]))
    last = sales["date"].max()
    start = last - pd.Timedelta(days=BILL_DAYS - 1)
    category = {p["name"]: p["category"] for p in PRODUCTS}
    names = [p["name"] for p in PRODUCTS]

    people = []
    for kind, (count, rate, _, _) in CUSTOMER_TYPES.items():
        for _ in range(count):
            joined = start if rng.random() < 0.85 else start + pd.Timedelta(days=int(rng.integers(20, 250)))
            stopped = last - pd.Timedelta(days=int(rng.integers(15, 200))) if rng.random() < 0.18 else pd.NaT
            if pd.notna(stopped) and stopped <= joined:
                stopped = pd.NaT
            people.append(dict(type=kind, rate=float(np.clip(rate * rng.lognormal(0, 0.25), 0.03, 0.95)),
                               joined=joined, stopped=stopped))
    people = pd.DataFrame(people).sample(frac=1, random_state=seed).reset_index(drop=True)   # hide the order
    people.insert(0, "customer", [f"C{i + 1:03d}" for i in range(len(people))])
    kinds = list(CUSTOMER_TYPES)
    taste = np.array([[CUSTOMER_TYPES[k][2][category[p]] for p in names] for k in kinds], float)
    morning = np.array([CUSTOMER_TYPES[k][3] for k in kinds])
    kind_of = people["type"].map({k: i for i, k in enumerate(kinds)}).to_numpy()
    first_of = {b: (a, share) for (a, b), share in PAIRS.items()}
    order = [p for p in names if p not in first_of] + list(first_of)    # partners are placed afterwards

    rows, next_id = [], 1
    for day, g in sales[sales["date"] >= start].groupby("date"):
        here = (rng.random(len(people)) < people["rate"]) & (people["joined"] <= day) \
            & ~(people["stopped"] <= day)
        known = np.flatnonzero(here)
        walk = rng.poisson(WALK_INS * (1.25 if day.day_of_week >= 5 else 0.95))
        kind = np.concatenate([kind_of[known], rng.choice(len(kinds), walk, p=[0.35, 0.25, 0.40])])
        who = [people["customer"][i] for i in known] + [""] * walk
        size = rng.lognormal(0, 0.35, len(kind))                        # some bills are simply bigger
        hour = np.array([rng.choice(HOURS, p=_hour_weights(morning[k], day.day_of_week >= 5)) for k in kind])
        sold = g.groupby("product").agg(qty=("qty", "sum"), price=("unit_price", "mean"))
        bills_with = {}
        for p in order:
            if p not in sold.index:
                continue
            units = int(sold["qty"][p])
            w = taste[kind, names.index(p)] * size
            pick = rng.choice(len(kind), units, p=w / w.sum())
            if p in first_of:
                partner, share = first_of[p]
                have = bills_with.get(partner)
                if have is not None and len(have):
                    joined_in = rng.random(units) < share
                    pick[joined_in] = rng.choice(have, joined_in.sum())
            which, qty = np.unique(pick, return_counts=True)
            bills_with[p] = which
            rows += [(next_id + k, day, hour[k], who[k], p, n, sold["price"][p]) for k, n in zip(which, qty)]
        next_id += len(kind)
    bills = pd.DataFrame(rows, columns=["bill_id", "date", "hour", "customer", "product", "qty", "unit_price"])
    return bills.sort_values(["date", "hour", "bill_id"], ignore_index=True), people


def make_peers(seed=7, shops=10):
    """Ten neighbouring shops: different sizes and tastes, each missing some products."""
    rng = np.random.default_rng(seed + 2000)
    items = [(p["name"], p["category"], p["cost"], p["mrp"], p["ref_price"], p["base_demand"]) for p in PRODUCTS]
    items += NEW_PRODUCTS
    cats = sorted({i[1] for i in items})
    rows = []
    for s in range(shops):
        size = rng.uniform(0.5, 2.0)
        tilt = {c: rng.lognormal(0, 0.25) for c in cats}                # e.g. near a school: more snacks
        for name, cat, cost, mrp, ref, base in items:
            if rng.random() < 0.2:
                continue                                                # this shop does not sell it
            price = ref * rng.normal(0.995, 0.03)
            price = min(price, mrp) if mrp else price
            rows.append((f"Shop {chr(65 + s)}", name, cat, round(base * size * tilt[cat] * rng.lognormal(0, 0.2), 2),
                         round(price * 2) / 2, round(cost * rng.normal(1, 0.015), 2), mrp))
    return pd.DataFrame(rows, columns=["shop", "product", "category", "units_per_day", "price", "cost", "mrp"])
