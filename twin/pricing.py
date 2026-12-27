"""Price recommendations with hard limits.

Limits, strongest first:
  1. never above the printed MRP (packaged goods); loose items are capped at 1.3 x reference price
  2. never raise the price of an essential (milk, atta, rice, dal, oil, sugar)
  3. never move more than 10% in one step (except down to the MRP if a price is above it)
  4. never cut a price below cost x (1 + minimum margin)
Inside those limits the optimiser picks the price with the highest expected profit.
All results are simulated estimates, not promises.
"""
import math
import re

import numpy as np
import pandas as pd

from .config import CASH_MODE_MARGIN, CLEAR_DAYS, ESSENTIALS, LOOSE_CAP, MAX_STEP, MIN_MARGIN
from .simulator import LONG_LIFE

EPS = 1e-9


def is_essential(name):
    words = re.findall(r"[a-z]+", name.lower())
    return any(e in words for e in ESSENTIALS)


def allowed_range(name, current, cost, mrp, ref, min_margin=MIN_MARGIN):
    """(lowest, highest, what sets the low end, what sets the high end)."""
    loose = mrp is None or (isinstance(mrp, float) and math.isnan(mrp))
    legal, legal_name = (LOOSE_CAP * ref, "1.3x reference cap") if loose else (mrp, "MRP")
    tops = [(legal, legal_name), (current * (1 + MAX_STEP), "10% step limit")]
    if is_essential(name):
        tops.append((current, "essential: no increase"))
    high, high_why = min(tops, key=lambda x: x[0])
    floor = cost * (1 + min_margin)
    low, low_why = max([(current * (1 - MAX_STEP), "10% step limit"), (floor, "margin floor")], key=lambda x: x[0])
    if low > high:          # the floor cannot be reached without breaking a stronger limit
        low, low_why = high, high_why
    return low, high, low_why, high_why


def price_grid(low, high, current):
    """Real shelf prices inside the range: 50 paise steps below Rs 100, whole rupees above."""
    step = 0.5 if high < 100 else 1.0
    grid = np.arange(math.ceil(low / step - EPS), math.floor(high / step + EPS) + 1) * step
    if low - EPS <= current <= high + EPS:
        grid = np.append(grid, current)
    return np.unique(grid) if len(grid) else np.array([high])


def recommend(twin, cash_mode=False, slow=()):
    """One recommended price per product. In cash mode, slow stock is priced to bring in cash."""
    info, f = twin["products"], twin["forecast"]
    rows = []
    for j, name in enumerate(twin["names"]):
        cur, cost, el = float(twin["current_price"][name]), float(twin["cost"][name]), twin["elasticity"]["used"][name]
        clearing = cash_mode and name in slow
        low, high, low_why, high_why = allowed_range(name, cur, cost, info["mrp"][name], info["ref_price"][name],
                                                     CASH_MODE_MARGIN if clearing else MIN_MARGIN)
        grid = price_grid(low, high, cur)
        # plan until the next delivery could arrive; slow stock is planned over 30 days
        sup = twin["supplier_of"][j]
        lead = twin["suppliers"]["usual_days"].get(sup, 2)
        horizon = CLEAR_DAYS if clearing else max(1, int(math.ceil(lead)))
        base = f["mean"][:horizon, j].sum() / float(twin["sim_price"][name]) ** el      # demand at price p = base x p^el
        stock = float(twin["stock0"][name])

        def units(p):
            return np.minimum(base * np.asarray(p, float) ** el, stock)

        # normally maximise profit. When clearing, the cost is already spent, so maximise cash received
        value = grid * units(grid) if clearing else (grid - cost) * units(grid)
        if clearing:
            best = int(np.flatnonzero(value >= value.max() * 0.98)[0])       # near ties: the lower price clears more
        else:
            best = int(np.argmax(value))
        new = float(grid[best])
        now = float(cur * units(cur) if clearing else (cur - cost) * units(cur))
        if low - EPS <= cur <= high + EPS and not clearing and value[best] - now <= 0.005 * abs(now):
            new = cur                                                         # not worth changing the label
        limit = high_why if new >= high - 0.5 and new >= cur else low_why if new <= low + 0.5 and new < cur else ""
        if cur > high + EPS:
            limit = high_why
        row = dict(product=name, current=cur, recommended=new, change_pct=new / cur - 1, cost=cost,
                   mrp=info["mrp"][name], elasticity=el, lowest_allowed=low, highest_allowed=high, limit=limit,
                   days=horizon, units_now=float(units(cur)), units_new=float(units(new)),
                   cash_now=float(cur * units(cur)), cash_new=float(new * units(new)),
                   profit_now=float((cur - cost) * units(cur)), profit_new=float((new - cost) * units(new)),
                   essential=is_essential(name), clearing=clearing,
                   short_stock=bool(base * cur ** el > stock))
        rows.append(row)
    t = pd.DataFrame(rows)
    from .explain import price_reason
    t["reason"] = [price_reason(r) for r in t.to_dict("records")]
    return t


def check_limits(table, info, min_margin=MIN_MARGIN):
    """List every broken limit in a recommendation table. Should always be empty."""
    bad = []
    for r in table.itertuples():
        mrp, ref = info["mrp"][r.product], info["ref_price"][r.product]
        top = LOOSE_CAP * ref if pd.isna(mrp) else mrp
        over_mrp_now = r.current > top + 1e-6
        if r.recommended > top + 1e-6:
            bad.append((r.product, "above MRP or cap"))
        if is_essential(r.product) and r.recommended > r.current + 1e-6:
            bad.append((r.product, "essential raised"))
        if abs(r.recommended / r.current - 1) > MAX_STEP + 1e-6 and not over_mrp_now:
            bad.append((r.product, "step too large"))
        margin = CASH_MODE_MARGIN if getattr(r, "clearing", False) else min_margin
        if r.recommended < r.current - 1e-6 and r.recommended < r.cost * (1 + margin) - 1e-6 and not over_mrp_now:
            bad.append((r.product, "below margin floor"))
    return bad


def markdowns(twin, within=7):
    """For each batch close to expiry: the smallest discount that should clear it in time.

    The discount grows by at most 10% a day and never goes below the margin floor.
    """
    f, rows = twin["forecast"], []
    queue = {}
    for j, days_left, qty in sorted((l for l in twin["lots"] if l[1] < LONG_LIFE), key=lambda l: (l[0], l[1])):
        name = twin["names"][j]
        ahead = queue.get(j, 0.0)                          # older stock is sold first
        queue[j] = ahead + qty
        if days_left > within:
            continue
        cur, cost = float(twin["current_price"][name]), float(twin["cost"][name])
        el = twin["elasticity"]["used"][name]
        if days_left == 0:
            rows.append(dict(product=name, units=qty, days_left=0, discount_pct=0.0, price=cur, unsold_without=qty,
                             unsold_with=qty, advice="Last selling day was today. Remove from the shelf tonight."))
            continue
        base = f["mean"][:days_left, j] * (cur / float(twin["sim_price"][name])) ** el
        most = max(0.0, 1 - cost * (1 + MIN_MARGIN) / cur)      # deepest discount the floor allows

        def unsold(d):
            path = np.maximum(1 - d, (1 - MAX_STEP) ** np.arange(1, days_left + 1))
            return max(0.0, qty - max(0.0, (base * path ** el).sum() - ahead))

        plain, options = unsold(0), np.append(np.arange(0, most, 0.01), most)
        if plain < 0.5:
            continue                                       # will sell anyway
        pick = next((d for d in options if unsold(d) < 0.5), most)
        price = math.ceil(cur * (1 - pick) * 2 - EPS) / 2       # round up to 50 paise: stays above the floor
        d = max(0.0, 1 - price / cur)
        left = unsold(d)
        if d < 0.005:
            advice = f"No room to discount above the margin floor. About {left:.0f} units may expire."
        else:
            advice = f"Discount {d:.0%} for {days_left} day{'s' if days_left > 1 else ''}."
            if d > MAX_STEP:
                advice += " Go down in steps of at most 10% a day."
            if left >= 0.5:
                advice += f" About {left:.0f} units may still expire."
        rows.append(dict(product=name, units=qty, days_left=days_left, discount_pct=d, price=price,
                         unsold_without=plain, unsold_with=left, advice=advice))
    return pd.DataFrame(rows, columns=["product", "units", "days_left", "discount_pct", "price",
                                       "unsold_without", "unsold_with", "advice"])


def bandit_demo(twin, product, days=180, seed=3, true_elasticity=None):
    """Thompson sampling: learn the best of five prices by trying them (simulated customers).

    Each day it draws one plausible profit for each price from what it has seen so far, and
    charges the price with the best draw. Uncertain prices get tried; bad ones get dropped.
    """
    rng = np.random.default_rng(seed)
    info = twin["products"].loc[product]
    cur, cost = float(twin["current_price"][product]), float(twin["cost"][product])
    el = float(twin["elasticity"]["used"][product]) if true_elasticity is None else true_elasticity
    low, high, _, _ = allowed_range(product, cur, cost, info["mrp"], info["ref_price"])
    grid = price_grid(low, high, cur)
    arms = np.unique(grid[np.linspace(0, len(grid) - 1, 5).round().astype(int)])
    level = twin["forecast"]["mean"][:28, twin["names"].index(product)].mean()
    rate = level * (arms / cur) ** el
    profit = (arms - cost) * rate                          # true average daily profit of each price
    # Gamma belief about daily units at each price, starting from today's sales level with little weight
    a, b = np.full(len(arms), level * 2.0), np.full(len(arms), 2.0)
    pulls, regret = np.zeros(len(arms), int), []
    for _ in range(days):
        k = int(np.argmax((arms - cost) * rng.gamma(a, 1 / b)))
        a[k] += rng.poisson(rate[k])
        b[k] += 1
        pulls[k] += 1
        regret.append(profit.max() - profit[k])
    # comparison: picking a price at random every day
    random_regret = np.cumsum(np.full(days, profit.max() - profit.mean()))
    return dict(arms=arms, pulls=pulls, true_profit=profit, regret=np.cumsum(regret), random_regret=random_regret)
