"""Who buys what: basket analysis, customer segments, and customers who may have left.

basket_pairs()  products that land on the same bill more often than chance
segments()      groups of similar customers, found by k-means clustering
at_risk()       regulars who have been silent for longer than their habit explains
"""
import numpy as np
import pandas as pd
from scipy.stats import poisson
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler


def basket_pairs(bills, segment_of=None, min_bills=40):
    """Association rules for pairs.

    support    = share of all bills with both products
    confidence = of the bills with A, how many also have B
    lift       = confidence / how common B is anyway. 1 = no link, 2 = twice as often as chance

    Plain lift can mislead: monthly shoppers buy both shampoo and atta, so the two look linked
    although neither leads to the other. With segment_of ({customer: segment}), "chance" is worked
    out inside each shopper type and added up, which removes that effect (true_lift).
    """
    if segment_of is not None:
        bills = bills[bills["customer"].isin(segment_of.index)]          # walk-ins have no known type
    has = pd.crosstab(bills["bill_id"], bills["product"]).gt(0)
    x, names, n = has.to_numpy(np.int32), list(has.columns), len(has)
    both, single = x.T @ x, x.sum(0)
    tests = len(names) * (len(names) - 1) / 2
    chance = np.outer(single, single) / n                                # bills expected with both, by luck
    if segment_of is not None:
        kind = bills.drop_duplicates("bill_id").set_index("bill_id")["customer"].map(segment_of).loc[has.index].to_numpy()
        chance = sum(np.outer(x[kind == k].sum(0), x[kind == k].sum(0)) / (kind == k).sum() for k in np.unique(kind))
    rows = []
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            k = both[i, j]
            if k < min_bills:
                continue
            a, b = (i, j) if single[i] <= single[j] else (j, i)          # rule: IF the rarer one, THEN the other
            lift = k * n / (single[i] * single[j])
            p = poisson.sf(k - 1, chance[i, j])                          # chance of seeing this many by luck
            rows.append(dict(if_buys=names[a], also_buys=names[b], bills=int(k), support=k / n,
                             confidence=k / single[a], lift=lift,
                             true_lift=k / chance[i, j], real=bool(p * tests < 0.01)))   # Bonferroni
    t = pd.DataFrame(rows, columns=["if_buys", "also_buys", "bills", "support", "confidence", "lift", "true_lift", "real"])
    return t.sort_values("true_lift", ascending=False, ignore_index=True)


FRESH, HOME, TREATS = ("dairy", "produce"), ("staples", "care"), ("snacks", "beverages")


def customer_table(bills, products):
    """One row per named customer: how often, how much, and what kind of things they buy."""
    b = bills[bills["customer"] != ""].copy()
    today = bills["date"].max()
    b["value"] = b["qty"] * b["unit_price"]
    b["category"] = b["product"].map(products["category"])
    g = b.groupby("customer")
    t = pd.DataFrame({"first": g["date"].min(), "last": g["date"].max(), "visits": g["bill_id"].nunique(),
                      "days_seen": g["date"].nunique(), "spent": g["value"].sum()})
    active = (t["last"] - t["first"]).dt.days + 1
    t["visits_per_month"] = 30 * t["visits"] / active.clip(lower=14)
    t["spend_per_visit"] = t["spent"] / t["visits"]
    t["spend_per_month"] = t["visits_per_month"] * t["spend_per_visit"]
    t["days_silent"] = (today - t["last"]).dt.days
    lines = b.groupby(["customer", "category"]).size().unstack(fill_value=0)
    share = lines.div(lines.sum(axis=1), axis=0)
    for name, cats in (("fresh_share", FRESH), ("home_share", HOME), ("treat_share", TREATS)):
        t[name] = share.reindex(columns=list(cats), fill_value=0).sum(axis=1)
    return t[t["visits"] >= 4].reset_index()


def segments(table):
    """k-means on habits. The number of groups (2 to 6) is chosen by silhouette score."""
    use = ["visits_per_month", "spend_per_visit", "fresh_share", "home_share", "treat_share"]
    x = table[use].assign(visits_per_month=np.log(table["visits_per_month"]), spend_per_visit=np.log(table["spend_per_visit"]))
    x = StandardScaler().fit_transform(x)
    tried = {}
    for k in range(2, 7):
        labels = KMeans(k, n_init=10, random_state=0).fit_predict(x)
        tried[k] = (silhouette_score(x, labels), labels)
    best = max(tried, key=lambda k: tried[k][0])
    t = table.assign(group=tried[best][1])
    middle, overall = t.groupby("group")[use].mean(), t[use].mean()
    words = {"fresh_share": "Daily fresh buyers", "home_share": "Monthly stock-up families", "treat_share": "Snack and drink buyers"}
    names = {}
    for g in middle.index:                                   # name each group by what it buys unusually often
        stands_out = (middle.loc[g, list(words)] / overall[list(words)].where(overall[list(words)] > 0)).fillna(0)
        base = words[stands_out.idxmax()] if stands_out.max() > 0 else "Customer group"      # unknown product categories
        same = sum(v.startswith(base) for v in names.values())
        names[g] = base if not same else f"{base} {same + 1}"
    t["segment"] = t["group"].map(names)
    summary = t.groupby("segment").agg(customers=("customer", "size"), visits_per_month=("visits_per_month", "median"),
                                       spend_per_visit=("spend_per_visit", "median"), spend_per_month=("spend_per_month", "median"),
                                       fresh_share=("fresh_share", "mean"), home_share=("home_share", "mean"),
                                       treat_share=("treat_share", "mean")).reset_index()
    return t.drop(columns="group"), summary, {k: v[0] for k, v in tried.items()}


def at_risk(table, cutoff=0.01):
    """If someone normally comes every 3 days, 20 silent days is strange; for a monthly shopper it is not.

    With random visits at a steady daily rate r, the chance of d silent days in a row is exp(-r x d).
    A chance below 1% means the customer has probably left.
    """
    seen_for = (table["last"] - table["first"]).dt.days.clip(lower=1)
    rate = (table["days_seen"] - 1) / seen_for                       # days with a visit, per day
    t = table.assign(usual_gap=1 / rate.clip(lower=1e-3), still_active=np.exp(-rate * table["days_silent"]))
    t["at_risk"] = t["still_active"] < cutoff
    return t
