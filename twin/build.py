"""Builds the complete twin for one 'as of' date and saves it to disk.

Everything the simulator needs is gathered here: forecast, prices, stock on the shelf, orders
on the way, bills to pay, fixed costs, supplier behaviour and the shopkeeper's ordering habit.
Only information available on the as-of date is used.
"""
import os

import joblib
import numpy as np
import pandas as pd

from .config import FESTIVAL_EXPENSES, FESTIVALS, OPENING_CASH
from .elasticity import estimate
from .features import History, make_rows
from .forecast import Forecaster
from .io import as_of, build_panel, cash_history, load_folder
from .reorder import learn_rule, supplier_table
from .simulator import LONG_LIFE, mean_from_quantiles

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DATA, MODELS, REPORTS = (os.path.join(ROOT, d) for d in ("data", "models", "reports"))
AHEAD = 110         # forecast a little past 90 days so ordering near the end can look ahead
DIWALI, LATEST = "2026-10-20", "2026-12-26"
DEMO_DATES = {DIWALI: "20 Oct 2026 (before Diwali)", LATEST: "26 Dec 2026 (latest)"}


def fixed_cost_schedule(expenses, future):
    """Repeat each monthly cost on its usual day, at its recent amount, plus known festival costs."""
    items = []
    recent = expenses[expenses["date"] > expenses["date"].max() - pd.Timedelta(days=125)]
    for name, g in recent.groupby("category"):
        if g["date"].dt.to_period("M").nunique() < 3:
            continue                                      # a one-off, not a monthly bill
        day = int(g["date"].dt.day.mode()[0])
        items += [(d, name, g["amount"].median()) for d in future[future.day == day]]
    for name, fdate, _, _ in FESTIVALS:
        if name in FESTIVAL_EXPENSES and (expenses["category"] == FESTIVAL_EXPENSES[name][0]).any():
            cat, amount, before = FESTIVAL_EXPENSES[name]
            d = pd.Timestamp(fdate) - pd.Timedelta(days=before)
            if d in future:
                items.append((d, cat, amount))
    return pd.DataFrame(items, columns=["date", "category", "amount"]).sort_values("date", ignore_index=True)


def lots_on_shelf(data, names, products, today):
    """Work out the age of today's stock: with FIFO, what is left came from the newest deliveries."""
    stock = data["stock"].sort_values("date").groupby("product")["closing_stock"].last().reindex(names).fillna(0)
    lots = []
    for j, name in enumerate(names):
        left, life = stock[name], products["shelf_life"][name]
        if np.isnan(life) or life > LONG_LIFE:
            if left > 0:
                lots.append((j, LONG_LIFE, float(left)))
            continue
        p = data["purchases"]
        p = p[(p["product"] == name) & p["delivery_date"].notna()].sort_values("delivery_date", ascending=False)
        for when, qty in zip(p["delivery_date"], p["qty"]):
            if left <= 0:
                break
            days_left = int(life - 1 - (today - when).days)    # 0 = today was its last day
            lots.append((j, max(days_left, 0), float(min(qty, left))))
            left -= min(qty, left)
        if left > 0:
            lots.append((j, 0, float(left)))
    return stock, lots


def forecast_uncertainty(hist):
    """How wrong are 30-day totals? Hide the last 90 days, forecast them, and measure."""
    n = len(hist.dates)
    cut = n - 91
    if cut < 200:
        return 0.05, np.full(len(hist.names), 0.12)
    model = Forecaster().fit(hist, last_day=cut, step=5)
    shop, prod = [], []
    for o in (cut, cut + 20, cut + 40, cut + 60):
        p = model.predict_rows(make_rows(hist, [o], range(1, 31)))
        p["mean"] = mean_from_quantiles(p["q10"], p["q50"], p["q90"])
        p = p[p["y"].notna()]
        g = p.groupby("product")[["y", "mean"]].sum().loc[hist.names]
        e = np.log((g["y"] + 1) / (g["mean"] + 1))
        prod.append(e)
        value = hist.panel.price.iloc[o]
        shop.append(np.log((g["y"] * value).sum() / (g["mean"] * value).sum()))
    sigma_shop = float(np.clip(np.sqrt(np.mean(np.square(shop))), 0.02, 0.15))
    own = np.sqrt(np.mean(np.square(prod), axis=0))
    return sigma_shop, np.clip(own, 0.04, 0.5)


def build_twin(data, date=None, opening_cash=OPENING_CASH, model=None, uncertainty=None, elasticity=None):
    """data: cleaned frames. date: pretend today is this day (default: last day of the data)."""
    today = pd.Timestamp(date) if date is not None else data["sales"]["date"].max()
    data = as_of(data, today)
    panel = build_panel(data)
    if len(panel.dates) < 120:
        raise ValueError("At least 120 days of sales history are needed to build the twin.")
    today = panel.dates[-1]
    hist = History(panel)
    names, products = hist.names, panel.products
    sim_price = panel.price.tail(90).mean()               # average actually charged, promotions included
    packaged = products["mrp"].notna()
    usual = panel.price.tail(28).mode().iloc[0]            # normal shelf price, ignoring short promotions
    current_price = usual.where(packaged, panel.price.iloc[-1])

    model = model or Forecaster().fit(hist)
    fc = model.predict(hist, AHEAD, future_price=sim_price)
    wide = {c: fc.pivot(index="date", columns="product", values=c)[names].to_numpy()
            for c in ("q10", "q50", "q90", "lift", "level")}
    wide["mean"] = mean_from_quantiles(wide["q10"], wide["q50"], wide["q90"])
    sigma_shop, sigma_product = uncertainty or forecast_uncertainty(hist)

    future = pd.date_range(today + pd.Timedelta(days=1), periods=AHEAD)
    pur = data["purchases"]
    cost = pur.sort_values("order_date").groupby("product")["unit_cost"].apply(lambda x: x.tail(10).mean())
    cost = cost.reindex(names).fillna(products["cost"])
    suppliers, leads = supplier_table(pur)
    supplier_of = products["supplier"].to_numpy()
    for s in set(supplier_of) - set(leads):
        leads[s] = np.array([2])                           # never bought from: assume two days
    credit = products["supplier"].map(suppliers["credit_days"]).fillna(0)
    stock0, lots = lots_on_shelf(data, names, products, today)
    waiting = pur[pur["delivery_date"].isna()]
    pending = [(names.index(r.product), (today - r.order_date).days, float(r.qty)) for r in waiting.itertuples()]
    bills = np.zeros(AHEAD)
    unpaid = pur[pur["paid_date"] > today]
    for d, amount in (unpaid["qty"] * unpaid["unit_cost"]).groupby(unpaid["paid_date"]).sum().items():
        if (d - today).days <= AHEAD:
            bills[(d - today).days - 1] += amount
    cash = cash_history(data, opening_cash)
    fixed_items = fixed_cost_schedule(data["expenses"], future)
    fixed = fixed_items.groupby("date")["amount"].sum().reindex(future, fill_value=0.0).to_numpy()
    return dict(today=today, names=names, products=products, panel=panel, hist=hist, data=data, model=model,
                forecast=wide, forecast_long=fc, future_dates=future, sim_price=sim_price,
                current_price=current_price, cost=cost, credit=credit, suppliers=suppliers, leads=leads,
                supplier_of=supplier_of, stock0=stock0, lots=lots, pending=pending, bills=bills,
                fixed_costs=fixed, fixed_items=fixed_items, cash0=float(cash.iloc[-1]),
                cash_history=cash, elasticity=estimate(panel) if elasticity is None else elasticity, rule=learn_rule(data, hist),
                sigma_shop=sigma_shop, sigma_product=sigma_product)


def twin_path(date):
    return os.path.join(MODELS, f"twin_{pd.Timestamp(date):%Y-%m-%d}.joblib")


def load_or_build(date):
    """Load a saved demo twin, or build and save it the first time."""
    path = twin_path(date)
    if os.path.exists(path):
        return joblib.load(path)
    data, _ = load_folder(DATA)
    twin = build_twin(data, date)
    os.makedirs(MODELS, exist_ok=True)
    joblib.dump(twin, path, compress=3)
    return twin


if __name__ == "__main__":
    for d, label in DEMO_DATES.items():
        if os.path.exists(twin_path(d)):
            os.remove(twin_path(d))
        t = load_or_build(d)
        print(f"built twin for {label}: cash Rs{t['cash0']:,.0f}")
