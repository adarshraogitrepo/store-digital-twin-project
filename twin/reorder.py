"""Suppliers and reordering.

supplier_table()  learns lead times and lateness from past purchases
learn_rule()      reads the shopkeeper's own habits from past orders as an (s, S) rule:
                  when stock falls to s days of sales, order up to S days of sales
search_rule()     tries many (s, S) pairs in the simulator and keeps the best per product
"""
import numpy as np
import pandas as pd


def supplier_table(purchases):
    """Lead times learned from delivered orders. Returns (table, {supplier: observed lead times})."""
    p = purchases.dropna(subset=["delivery_date"])
    lead = (p["delivery_date"] - p["order_date"]).dt.days.clip(lower=1)
    credit = (p["paid_date"] - p["delivery_date"]).dt.days
    rows, samples = [], {}
    for sup, i in p.groupby("supplier").groups.items():
        l = lead[i]
        usual = l.median()
        late = l > usual
        samples[sup] = l.to_numpy()
        rows.append(dict(supplier=sup, orders=len(l), usual_days=usual, average_days=l.mean(),
                         worst_10pct_days=l.quantile(0.9), late_share=late.mean(),
                         avg_days_late=(l[late] - usual).mean() if late.any() else 0.0,
                         credit_days=int(credit[i].median()),
                         reliability=round(100 * (1 - late.mean()))))
    return pd.DataFrame(rows).set_index("supplier"), samples


def learn_rule(data, hist):
    """Typical days-of-stock at which the shopkeeper reorders (s) and orders up to (S)."""
    p = data["purchases"]
    dates, names = hist.dates, hist.names
    close = data["stock"].pivot_table(index="date", columns="product", values="closing_stock",
                                      aggfunc="last").reindex(index=dates, columns=names).ffill().fillna(0)
    s_days, S_days = {}, {}
    for j, name in enumerate(names):
        q = p[p["product"] == name]
        o = dates.get_indexer(q["order_date"])
        a = dates.get_indexer(q["delivery_date"].fillna(pd.Timestamp("2100-01-01")))
        a = np.where(a < 0, len(dates) + 99, a)
        qty = q["qty"].to_numpy()
        before, after = [], []
        for k in range(max(0, len(q) - 60), len(q)):       # the last 60 orders are enough
            t = o[k]
            on_way = qty[(o < t) & (a > t)].sum()
            pos = close[name].iloc[t] + on_way
            level = hist.level[t, j]
            before.append(pos / level)
            after.append((pos + qty[k]) / level)
        s_days[name] = float(np.median(before)) if before else 3.0
        S_days[name] = float(np.median(after)) if after else 10.0
    return pd.DataFrame({"s_days": s_days, "S_days": S_days}).loc[names]


def _profit_by_product(r, twin):
    """Simulated profit per product after waste, ordering effort and money tied up in stock."""
    from .config import ORDER_COST
    cost = twin["cost"].to_numpy()
    holding = 0.015 / 30 * r["avg_stock"].mean(0) * r["days"] * cost      # 1.5% a month
    return ((r["revenue_p"] - r["sold"] * cost - r["waste"] * cost - r["orders"] * ORDER_COST).mean(0)) - holding


def search_rule(twin, n_paths=150, days=60, seed=11):
    """Grid search. Products do not affect each other, so each run tests one pair for all of them.

    Profit alone would pick big orders that lock up cash and CAUSE a crunch. So stock is charged a
    rising holding cost until the chosen rules need no more money than the shopkeeper's habit.
    """
    from .simulator import simulate
    base, cost = twin["rule"], twin["cost"].to_numpy()
    lead = twin["products"]["supplier"].map(twin["suppliers"]["usual_days"]).to_numpy()
    rules = [base]
    for safety in (0.3, 0.6, 1.0, 1.5, 2.0, 3.0, 4.0):         # days of stock beyond the usual lead time
        for size in (0.5, 1.0, 2.0, 4.0, 7.0, 10.0):          # days of sales bought per order
            rules.append(pd.DataFrame({"s_days": lead + safety, "S_days": lead + safety + size}, index=base.index))
    runs = [simulate(twin, n_paths, days, seed, rule=r) for r in rules]
    profit = np.array([_profit_by_product(r, twin) for r in runs])               # (rules, products)
    money = np.array([r["avg_stock"].mean(0) * cost for r in runs])              # average rupees held
    cols = np.arange(len(base))
    for extra in np.arange(0, 1.01, 0.02):                    # extra holding cost, per rupee over the period
        pick = (profit - extra * money).argmax(0)
        if money[pick, cols].sum() <= money[0].sum():
            break
    else:
        return base.copy()
    return pd.DataFrame([rules[k].iloc[j] for j, k in enumerate(pick)], index=base.index)


def compare_rules(twin, new_rule, n_paths=500, days=90, seed=99):
    """Judge both rules on fresh random futures (a different seed from the search)."""
    from .simulator import simulate
    rows = []
    for name, rule in (("Shopkeeper's habit", twin["rule"]), ("Searched (s, S)", new_rule)):
        r = simulate(twin, n_paths, days, seed, rule=rule)
        rows.append(dict(rule=name, profit_after_costs=_profit_by_product(r, twin).sum(),
                         stockout_share=r["stockout_days"].mean() / days,
                         lost_units=r["lost"].sum(1).mean(), wasted_units=r["waste"].sum(1).mean(),
                         orders_per_day=r["orders"].sum(1).mean() / days,
                         avg_stock_value=(r["avg_stock"].mean(0) * twin["cost"].to_numpy()).sum(),
                         crunch_probability=(r["cash"].min(1) < 0).mean()))
    return pd.DataFrame(rows)


def stock_report(twin):
    """Dead stock and margins: what is on the shelf, how fast it moves, what it earns."""
    from .config import DEAD_COVER_DAYS, SLOW_COVER_DAYS
    panel, hist = twin["panel"], twin["hist"]
    last30 = panel.qty.tail(30)
    rev30 = (panel.qty * panel.price).tail(30).sum()
    t = pd.DataFrame({"category": twin["products"]["category"], "stock": twin["stock0"], "cost": twin["cost"]})
    t["stock_value"] = t["stock"] * t["cost"]
    t["sold_30d"] = last30.sum()
    sold_any = panel.qty.gt(0)
    t["days_since_sale"] = [(panel.dates[-1] - sold_any.index[sold_any[p]][-1]).days if sold_any[p].any() else 999
                            for p in t.index]
    t["days_of_cover"] = t["stock"] / (t["sold_30d"] / 30).clip(lower=0.01)
    t["margin_30d"] = rev30 - t["sold_30d"] * t["cost"]
    t["margin_pct"] = (t["margin_30d"] / rev30.where(rev30 > 0)).fillna(0)
    dead = (t["stock"] > 0) & ((t["days_since_sale"] > 21) | (t["days_of_cover"] > DEAD_COVER_DAYS))
    slow = (t["stock"] > 0) & (t["days_of_cover"] > SLOW_COVER_DAYS)
    t["status"] = np.select([dead, slow], ["dead", "slow"], "moving")
    return t.sort_values("days_of_cover", ascending=False)


def festival_plan(twin, days=30, n=1000, seed=5):
    """Extra units to buy for each festival in the next `days` days, with an 80% range."""
    from .config import FESTIVALS
    from .features import AFTER
    from .simulator import demand_from_quantiles
    f, rng, rows = twin["forecast"], np.random.default_rng(seed), []
    for name, fdate, win, _ in FESTIVALS:
        delta = np.array([(pd.Timestamp(fdate) - d).days for d in twin["future_dates"]])
        away = (pd.Timestamp(fdate) - twin["today"]).days
        idx = np.flatnonzero((delta <= win) & (delta >= -AFTER))
        if not 0 < away <= days or len(idx) == 0:
            continue
        for j, p in enumerate(twin["names"]):
            if f["lift"][idx, j].max() < 1.1:
                continue                                   # history shows no real festival rush for this product
            draws = demand_from_quantiles(rng.random((n, len(idx))), f["q10"][idx, j], f["q50"][idx, j], f["q90"][idx, j])
            level = np.exp(rng.normal(0, twin["sigma_product"][j], n))
            normal = (f["mean"][idx, j] / f["lift"][idx, j]).sum()
            extra = np.maximum(draws.sum(1) * level - normal, 0)
            lo, hi = np.percentile(extra, [10, 90])
            rows.append(dict(festival=name, date=pd.Timestamp(fdate).date(), product=p, normal_units=round(normal),
                             extra_units=round(extra.mean()), low=round(lo), high=round(hi),
                             extra_cost=round(extra.mean() * twin["cost"][p])))
    return pd.DataFrame(rows, columns=["festival", "date", "product", "normal_units", "extra_units", "low", "high", "extra_cost"])


def waste_forecast(twin, result):
    """Units expected to expire in the next 7 days, from the simulated futures."""
    w = result["waste7"]
    t = pd.DataFrame({"product": twin["names"], "expected": w.mean(0), "low": np.percentile(w, 10, axis=0),
                      "high": np.percentile(w, 90, axis=0)})
    t["value"] = t["expected"] * twin["cost"].to_numpy()
    life = twin["products"]["shelf_life"].to_numpy(float)
    return t[life <= 31].sort_values("value", ascending=False).reset_index(drop=True)
