"""The digital twin itself: plays the shop forward one day at a time.

Each simulated day, for every product:
   1. throw away stock that expired last night        4. note stock-outs and lost sales
   2. receive deliveries that arrive today            5. reorder if stock is at or below s
   3. customers buy, oldest stock first (FIFO)        6. update cash

All random futures ("paths") are played side by side as numpy arrays:
first axis = path, second axis = product.
"""
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .config import CLEAR_DAYS, FESTIVAL_AHEAD, FESTIVAL_BULK

LONG_LIFE = 31      # anything that keeps longer than this never expires inside a 90-day run


@dataclass
class Scenario:
    """A 'what if' question. The defaults mean nothing changes."""
    festival_boost: float = 1.0            # 2.0 = the festival rush is twice as big as expected
    delay_days: int = 0                    # every supplier is this many days later
    price_change: dict = field(default_factory=dict)   # {product: +0.05} = 5% dearer
    new_emi: float = 0.0                   # extra loan instalment on the 10th of each month
    demand_shock: float = 0.0              # -0.3 = 30% fewer sales...
    shock_days: int = 0                    # ...for this many days from tomorrow
    clearing: tuple = ()                   # products whose price change lasts only 30 days
    pause_reorder: tuple = ()              # products not to buy again for now


def demand_from_quantiles(u, q10, q50, q90):
    """Turn a uniform random number u into a demand draw, following the forecast range."""
    lo = np.maximum(0, q10 - 0.6 * (q50 - q10))
    hi = q90 + 0.8 * (q90 - q50)
    return np.where(u < 0.1, lo + (q10 - lo) * u / 0.1,
           np.where(u < 0.5, q10 + (q50 - q10) * (u - 0.1) / 0.4,
           np.where(u < 0.9, q50 + (q90 - q50) * (u - 0.5) / 0.4,
                    q90 + (hi - q90) * (u - 0.9) / 0.1)))


def mean_from_quantiles(q10, q50, q90):
    """Average of the distribution above (each straight piece contributes its midpoint)."""
    lo = np.maximum(0, q10 - 0.6 * (q50 - q10))
    hi = q90 + 0.8 * (q90 - q50)
    return 0.1 * (lo + q10) / 2 + 0.4 * (q10 + q50) / 2 + 0.4 * (q50 + q90) / 2 + 0.1 * (q90 + hi) / 2


def simulate(twin, n_paths=1000, days=90, seed=0, scenario=None, rule=None, elasticity=None):
    """Run many random futures. The same seed gives the same customers and supplier luck,
    so two scenarios can be compared fairly."""
    sc = scenario or Scenario()
    rule = twin["rule"] if rule is None else rule
    el = (twin["elasticity"]["used"] if elasticity is None else elasticity)[twin["names"]].to_numpy()
    names, P, N = twin["names"], len(twin["names"]), n_paths
    f, ahead = twin["forecast"], FESTIVAL_AHEAD
    T = days
    cost, credit = twin["cost"].to_numpy(), twin["credit"].to_numpy().astype(int)
    change = np.array([sc.price_change.get(p, 0.0) for p in names])
    change = np.tile(change, (T, 1))                          # (days, products)
    change[CLEAR_DAYS:, np.isin(names, sc.clearing)] = 0
    price = twin["sim_price"].to_numpy() * (1 + change)
    price_effect = (1 + change) ** el
    life = twin["products"]["shelf_life"].to_numpy(float)
    keeps = np.isnan(life) | (life > LONG_LIFE)
    bucket = np.where(keeps, LONG_LIFE, np.nan_to_num(life, nan=1) - 1).astype(int)   # days left when delivered
    paused = np.isin(names, sc.pause_reorder)

    # ---- all randomness is drawn up front, in a fixed order
    rng = np.random.default_rng(seed)
    u_demand = rng.random((N, T, P))
    u_round = rng.random((N, T, P))
    u_lead = rng.random((N, T, P))
    u_pending = rng.random((N, max(1, len(twin["pending"]))))
    # some futures are simply busier or quieter than forecast, for the shop and for each product
    level = np.exp(rng.normal(0, twin["sigma_shop"], (N, 1)) + rng.normal(0, 1, (N, P)) * twin["sigma_product"])

    # ---- expected demand and the shopkeeper's plan
    lift = f["lift"]                                          # (forecast days, products)
    normal = f["mean"] / lift
    boost = (1 + sc.festival_boost * (lift - 1)) / lift
    smooth = pd.DataFrame(normal).rolling(7, center=True, min_periods=1).mean().to_numpy()
    extra = f["mean"] - normal
    plan = np.zeros((T, P))
    fresh = life <= 7                                         # fresh items cannot be bought two weeks early
    for t in range(T):
        plan[t] = FESTIVAL_BULK * np.where(fresh, extra[t + 1: t + 4].sum(0), extra[t + 1: t + 1 + ahead].sum(0))
    small_s = rule["s_days"].to_numpy() * smooth[:T] * price_effect + plan
    big_S = rule["S_days"].to_numpy() * smooth[:T] * price_effect + plan

    # ---- starting position
    longest = max(l.max() for l in twin["leads"].values()) + sc.delay_days + 1
    arrive = np.zeros((N, T + int(longest) + 1, P))           # units arriving on each future day
    for k, (j, elapsed, qty) in enumerate(twin["pending"]):   # ordered before today, not here yet
        leads = twin["leads"][twin["supplier_of"][j]]
        left = leads[leads > elapsed] - elapsed
        left = left if len(left) else np.array([1])
        day = left[(u_pending[:, k] * len(left)).astype(int)] + sc.delay_days
        arrive[np.arange(N), np.minimum(day - 1, arrive.shape[1] - 1), j] += qty
    lots = np.zeros((N, P, LONG_LIFE + 1), dtype=np.float32)   # units by days of life left; last slot = keeps
    for j, days_left, qty in twin["lots"]:
        lots[:, j, LONG_LIFE if keeps[j] else days_left] += qty
    due = np.zeros((N, T + int(credit.max()) + 1))            # supplier bills by due day
    due[:, :T] += twin["bills"][:T]
    fixed = twin["fixed_costs"][:T].copy()
    if sc.new_emi:
        fixed[twin["future_dates"][:T].day == 10] += sc.new_emi
    on_order = arrive.sum(1)

    out = {k: np.zeros((N, P)) for k in ("sold", "lost", "waste", "waste7", "stockout_days", "revenue_p", "avg_stock", "orders")}
    cash, revenue, bills_p = np.zeros((N, T)), np.zeros((N, T)), np.zeros((T, P))
    demand_total = np.zeros((N, T, P), dtype=np.float32)
    # one single future (path 0) kept day by day, so the 3D shop can be played like a film
    story = dict(stock=np.zeros((T, P)), low=np.zeros((T, P), bool), expiring=np.zeros((T, P), bool))
    balance = np.full(N, twin["cash0"], float)

    for t in range(T):
        # 1. overnight expiry: slot 0 had no days left, everything else moves one day closer
        expired = lots[:, :, 0].copy()
        lots[:, :, :LONG_LIFE - 1] = lots[:, :, 1:LONG_LIFE]
        lots[:, :, LONG_LIFE - 1] = 0
        # 2. deliveries (the bill falls due after the supplier's credit days)
        got = arrive[:, t]
        lots[:, np.arange(P), bucket] += got
        on_order -= got
        for c in np.unique(credit):
            m = credit == c
            due[:, t + c] += (got[:, m] * cost[m]).sum(1)
        bills_p[t] = (got * cost).mean(0)
        # 3. customers, oldest stock first
        d = demand_from_quantiles(u_demand[:, t], f["q10"][t], f["q50"][t], f["q90"][t])
        d = d * level * boost[t] * price_effect[t]
        if t < sc.shock_days:
            d = d * (1 + sc.demand_shock)
        d = np.floor(d + u_round[:, t])                       # whole units, right on average
        have = lots.sum(2)
        sold = np.minimum(d, have)
        up_to = np.cumsum(lots, axis=2)
        lots = np.diff(np.maximum(up_to - sold[:, :, None], 0), axis=2, prepend=0).astype(np.float32)
        left = have - sold
        # 4. records
        demand_total[:, t] = d
        out["sold"] += sold
        out["lost"] += d - sold
        out["stockout_days"] += d > sold
        out["waste"] += expired
        if t < 7:
            out["waste7"] += expired
        out["revenue_p"] += sold * price[t]
        out["avg_stock"] += left / T
        story["stock"][t], story["low"][t] = left[0], left[0] <= small_s[t]
        story["expiring"][t] = lots[0, :, :3].sum(1) > f["mean"][t + 1: t + 3].sum(0) + 0.5     # more than two days can sell
        # 5. reorder at closing time
        position = left + on_order
        order = np.where((position <= small_s[t]) & ~paused, np.ceil(np.maximum(big_S[t] - position, 0)), 0)
        for sup, leads in twin["leads"].items():
            m = np.flatnonzero(twin["supplier_of"] == sup)
            if len(m):
                lead = leads[(u_lead[:, t][:, m] * len(leads)).astype(int)] + sc.delay_days
                np.add.at(arrive, (np.arange(N)[:, None], t + lead, m[None, :]), order[:, m])
        on_order += order
        out["orders"] += order > 0
        # 6. cash
        revenue[:, t] = (sold * price[t]).sum(1)
        balance = balance + revenue[:, t] - due[:, t] - fixed[t]
        cash[:, t] = balance

    out.update(cash=cash, revenue=revenue, days=T, dates=twin["future_dates"][:T], bills_by_product=bills_p,
               supplier_payments=due[:, :T], fixed=fixed, demand=demand_total, final_stock=left, story=story)
    out["profit"] = out["revenue_p"].sum(1) - ((out["sold"] + out["waste"]) * cost).sum(1) - fixed.sum()
    return out
