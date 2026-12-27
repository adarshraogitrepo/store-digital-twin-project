"""Synthetic kirana-store generator (feature 37).

Produces the same kind of files a real shop could export:
  sales.csv      date, product, qty, unit_price      (only days with a sale, like a POS)
  purchases.csv  order_date, delivery_date, paid_date, product, supplier, qty, unit_cost
  expenses.csv   date, category, amount
  stock.csv      date, product, closing_stock, expired_units
  products.csv   product master (cost, MRP, category, shelf life, supplier)
  bills.csv, peers.csv   itemised bills and neighbouring shops (see shopper_gen.py)
and, for testing only (never given to a model):
  truth_demand.csv, truth_customers.csv, truth.json   true demand rate, lost sales, true elasticities

Why synthetic: the true elasticity, true demand and lost sales are known, so every
model can be checked against ground truth. Sales are *censored* by stock-outs,
exactly like real shop data.
"""
import json
import math
import os
from collections import deque
from datetime import timedelta

import numpy as np
import pandas as pd

from .config import (DECLINE, DOW, END, EXPENSES, FESTIVAL_AHEAD, FESTIVAL_BULK, FESTIVAL_EXPENSES,
                     FESTIVALS, FORGET_P, FORGET_P_FRESH, OPENING_CASH, PRODUCTS, START, SUPPLIERS,
                     festival_mult, season_mult)


def _round_price(p, mrp):
    p = round(p * 2) / 2 if p < 100 else round(p)
    if mrp is not None:
        p = min(p, mrp)
    return float(max(p, 1))


def generate(seed: int = 7, out_dir: str | None = "data", verbose: bool = True, shoppers: bool = False):
    rng = np.random.default_rng(seed)
    days = pd.date_range(START, END)
    n = len(days)

    sales_rows, purch_rows, stock_rows, truth_rows = [], [], [], []

    for prod in PRODUCTS:
        name, cat = prod["name"], prod["category"]
        ref, mrp, cost = prod["ref_price"], prod["mrp"], prod["cost"]
        el, life = prod["elasticity"], prod["shelf_life"]
        sup = SUPPLIERS[prod["supplier"]]

        # ---- price path (promotions for packaged goods, market swings for loose items)
        price = np.zeros(n)
        promo_left, promo_disc, ar = 0, 0.0, 0.0
        for t, d in enumerate(days):
            fm = festival_mult(name, d.date())
            if mrp is None:  # loose: market price follows a mean-reverting random walk
                ar = 0.93 * ar + rng.normal(0, 0.055)
                p = ref * math.exp(ar)
            else:
                if promo_left == 0 and rng.random() < 0.035:
                    promo_left, promo_disc = int(rng.integers(3, 8)), rng.uniform(0.05, 0.15)
                p = ref * (1 - promo_disc) if promo_left > 0 else ref
                promo_left = max(0, promo_left - 1)
                if cat == "festival" and fm > 1.5:  # shopkeeper raises festival prices (confounder)
                    p = p * 1.045
            price[t] = _round_price(p, mrp)

        # ---- true demand rate
        lam = np.zeros(n)
        for t, d in enumerate(days):
            base = prod["base_demand"] * (1 + 0.08 * t / 365)
            base *= DOW[cat][d.day_of_week] * season_mult(cat, name, d.month) * festival_mult(name, d.date())
            if cat == "staples" and d.day <= 7:
                base *= 1.15
            if name in DECLINE and d.date() >= DECLINE[name][0]:
                base *= DECLINE[name][1]
            lam[t] = base * (price[t] / ref) ** el * math.exp(rng.normal(0, 0.10))

        # ---- inventory simulation with a rule-of-thumb shopkeeper
        lots = deque()          # [qty, last_sellable_date_index]
        pipeline = []           # (arrival_index, qty, last_sellable_index)
        init = int(prod["base_demand"] * 7)
        lots.append([init, (life - 1) if life else 10 ** 6])
        perishable = life is not None and life <= 7
        for t, d in enumerate(days):
            for arr in [x for x in pipeline if x[0] == t]:
                lots.append([arr[1], t + (life - 1) if life else 10 ** 6])
            pipeline = [x for x in pipeline if x[0] != t]
            expired = 0
            while lots and lots[0][1] < t:
                expired += lots.popleft()[0]
            demand = int(rng.poisson(lam[t]))
            need, sold = demand, 0
            while need > 0 and lots:
                take = min(need, lots[0][0])
                lots[0][0] -= take
                need -= take
                sold += take
                if lots[0][0] == 0:
                    lots.popleft()
            lost = demand - sold
            onhand = sum(l[0] for l in lots)
            if sold > 0:
                sales_rows.append((d.date(), name, sold, price[t]))
            stock_rows.append((d.date(), name, onhand, expired))
            truth_rows.append((d.date(), name, lam[t], demand, lost))

            # ---- reorder decision (imperfect festival awareness)
            lead = sup["lead_mean"]
            seas = season_mult(cat, name, d.month)
            fm_est = 1 + 0.6 * (festival_mult(name, (d + timedelta(days=int(lead) + 2)).date()) - 1)
            base = prod["base_demand"] * (1 + 0.08 * t / 365) * seas * fm_est
            if perishable:
                s, S = base * (lead + 0.9), base * (lead + 2.1)
            else:
                s, S = base * (lead + 2.0), base * (lead + 8.0)
                # stock up early for festivals: this is what squeezes cash before the sales arrive
                extra = sum(festival_mult(name, (d + timedelta(days=j)).date()) - 1
                            for j in range(1, FESTIVAL_AHEAD + 1))
                bulk = FESTIVAL_BULK * prod["base_demand"] * extra
                s, S = s + bulk, S + bulk
            pos = onhand + sum(x[1] for x in pipeline)
            if pos <= s and rng.random() > (FORGET_P_FRESH if perishable else FORGET_P):
                qty = int(math.ceil(S - pos))
                if qty > 0:
                    lead_act = max(1, int(round(rng.normal(lead, sup["lead_sd"]))))
                    if rng.random() < sup["delay_p"]:
                        lead_act += int(rng.integers(1, 4))
                    arr = t + lead_act
                    pipeline.append((arr, qty, arr))
                    unit_cost = round(cost * rng.uniform(0.97, 1.03), 2)
                    deliv = days[min(arr, n - 1)].date() if arr < n else (d + timedelta(days=lead_act)).date()
                    paid = deliv + timedelta(days=sup["credit_days"])
                    purch_rows.append((d.date(), deliv, paid, name, prod["supplier"], qty, unit_cost))

    sales = pd.DataFrame(sales_rows, columns=["date", "product", "qty", "unit_price"])
    purchases = pd.DataFrame(purch_rows, columns=["order_date", "delivery_date", "paid_date",
                                                   "product", "supplier", "qty", "unit_cost"])
    stock = pd.DataFrame(stock_rows, columns=["date", "product", "closing_stock", "expired_units"])
    truth = pd.DataFrame(truth_rows, columns=["date", "product", "true_lambda", "true_demand", "lost_sales"])

    exp_rows = []
    for d in days:
        for cat, (amt, dom) in EXPENSES.items():
            if d.day == dom:
                a = amt * (rng.uniform(0.85, 1.15) if cat == "electricity" else 1.0)
                exp_rows.append((d.date(), cat, round(a, 0)))
    for fname, fdate, _, _ in FESTIVALS:
        if fname in FESTIVAL_EXPENSES and START <= fdate <= END:
            cat, amt, before = FESTIVAL_EXPENSES[fname]
            exp_rows.append((fdate - timedelta(days=before), cat, float(amt)))
    exp_rows.sort()
    expenses = pd.DataFrame(exp_rows, columns=["date", "category", "amount"])

    products = pd.DataFrame([{k: p[k] for k in ["name", "category", "cost", "mrp", "ref_price", "shelf_life", "supplier"]}
                             for p in PRODUCTS]).rename(columns={"name": "product"})

    if out_dir is None and not shoppers:      # used by the evaluation, which needs many shops in memory only
        return dict(sales=sales, purchases=purchases, expenses=expenses, stock=stock, products=products, truth=truth)
    from .shopper_gen import NEW_PRODUCTS, PAIRS, make_bills, make_peers
    bills, customers = make_bills(sales, seed)
    peers = make_peers(seed)
    everything = dict(sales=sales, purchases=purchases, expenses=expenses, stock=stock, products=products,
                      bills=bills, peers=peers, truth=truth, truth_customers=customers)
    if out_dir is None:
        return everything
    os.makedirs(out_dir, exist_ok=True)
    bills.to_csv(f"{out_dir}/bills.csv", index=False)
    peers.to_csv(f"{out_dir}/peers.csv", index=False)
    customers.to_csv(f"{out_dir}/truth_customers.csv", index=False)
    sales.to_csv(f"{out_dir}/sales.csv", index=False)
    purchases.to_csv(f"{out_dir}/purchases.csv", index=False)
    expenses.to_csv(f"{out_dir}/expenses.csv", index=False)
    stock.to_csv(f"{out_dir}/stock.csv", index=False)
    products.to_csv(f"{out_dir}/products.csv", index=False)
    truth.to_csv(f"{out_dir}/truth_demand.csv", index=False)
    with open(f"{out_dir}/truth.json", "w") as f:
        json.dump({"elasticity": {p["name"]: p["elasticity"] for p in PRODUCTS},
                   "pairs": [list(p) for p in PAIRS],
                   "new_product_units_per_day": {p[0]: p[5] for p in NEW_PRODUCTS},
                   "opening_cash": OPENING_CASH, "seed": seed}, f, indent=2)

    if verbose:
        rev = (sales.qty * sales.unit_price).sum()
        buy = (purchases.qty * purchases.unit_cost).sum()
        print(f"days={n} sales_rows={len(sales)} revenue=Rs{rev:,.0f} purchases=Rs{buy:,.0f}")
        print(f"expenses=Rs{expenses.amount.sum():,.0f}  stockout share={(truth.lost_sales>0).mean():.1%}  "
              f"units lost={truth.lost_sales.sum()/max(1,truth.true_demand.sum()):.1%}  "
              f"expired units={stock.expired_units.sum()/max(1,sales.qty.sum()):.1%} of sold")
    return everything


if __name__ == "__main__":
    generate(out_dir=os.path.join(os.path.dirname(__file__), "..", "data"))
