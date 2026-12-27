"""Learning from neighbouring shops: benchmarks, and what to stock next.

Idea (a simple form of collaborative filtering): if we sell twice as many snacks as Shop A on
the products we share, we would probably also sell twice as much of a snack that only Shop A has.
"""
import numpy as np
import pandas as pd


def our_sales(twin, days=90):
    q = twin["panel"].qty.where(~twin["panel"].stockout).tail(days)       # skip days when the shelf was empty
    return q.mean()


def _scale(ours, peers, info):
    """How big are we next to each peer, overall and in each category? Returns {(shop, category): ratio}."""
    out = {}
    for shop, g in peers.groupby("shop"):
        g = g.set_index("product")
        shared = [p for p in g.index if p in ours.index and ours[p] > 0]
        r = np.log(ours[shared] / g["units_per_day"][shared])
        overall = r.median()
        for c in peers["category"].unique():
            own = r[[p for p in shared if info[p] == c]]
            out[shop, c] = float(np.exp((own.sum() + 2 * overall) / (len(own) + 2)))     # few products: lean on overall
    return out


def predict_units(product, category, ours, peers, info):
    """Units a day we would sell, judged from every peer that stocks the product: (middle, low, high)."""
    scale = _scale(ours.drop(product, errors="ignore"), peers[peers["product"] != product], info)
    have = peers[peers["product"] == product]
    if have.empty:
        return np.nan, np.nan, np.nan
    guess = np.log([r.units_per_day * scale[r.shop, category] for r in have.itertuples()])
    middle, spread = np.median(guess), max(np.std(guess), 0.15)
    return tuple(float(np.exp(middle + z * spread)) for z in (0, -1.28, 1.28))


def _categories(twin, peers):
    return {**peers.drop_duplicates("product").set_index("product")["category"], **twin["products"]["category"]}


def stock_next(twin, peers):
    """Products that peers sell and we do not, ranked by expected monthly profit."""
    ours, info = our_sales(twin), _categories(twin, peers)
    rows = []
    for p, g in peers[~peers["product"].isin(twin["names"])].groupby("product"):
        mid, low, high = predict_units(p, info[p], ours, peers, info)
        price, cost = g["price"].median(), g["cost"].median()
        rows.append(dict(product=p, category=info[p], sold_by=len(g), units_per_day=mid, low=low, high=high, price=price, cost=cost,
                         margin_pct=1 - cost / price, profit_per_month=30 * mid * (price - cost),
                         first_order=int(np.ceil(7 * low)), first_order_cost=np.ceil(7 * low) * cost))
    return pd.DataFrame(rows).sort_values("profit_per_month", ascending=False, ignore_index=True)


def hide_one_test(twin, peers):
    """Pretend we do not sell each of our own products in turn, predict it, and compare with real sales."""
    ours, info = our_sales(twin), _categories(twin, peers)
    known = [p for p in twin["names"] if p in set(peers["product"])]
    rows = []
    for p in known:
        mid, low, high = predict_units(p, info[p], ours, peers, info)
        rows.append(dict(product=p, real=ours[p], ours=mid, low=low, high=high,
                         peer_average=peers[peers["product"] == p]["units_per_day"].mean()))
    return pd.DataFrame(rows)


def benchmark(twin, peers):
    """Our prices and sales next to the peers. Sales are compared after allowing for shop size."""
    ours, info = our_sales(twin), _categories(twin, peers)
    rows = []
    for p in twin["names"]:
        g = peers[peers["product"] == p]
        if g.empty:
            continue
        price = float(twin["sim_price"][p])
        expected, low, high = predict_units(p, info[p], ours, peers, info)
        rows.append(dict(product=p, category=info[p], our_price=price, peer_price=g["price"].median(),
                         price_gap=price / g["price"].median() - 1, our_units=ours[p], expected_units=expected,
                         sales_gap=ours[p] / expected - 1, unusual=bool(ours[p] < low or ours[p] > high)))
    return pd.DataFrame(rows).sort_values("sales_gap", ignore_index=True)
