"""Price elasticity: if the price rises 1%, by how many percent do sales change?

(a) naive       units ~ log(price)
(b) controlled  adds weekday, month, trend and festival controls
(c) pooled      controlled, then each estimate is pulled toward its category average;
                noisy estimates are pulled harder (partial pooling / shrinkage)

Why controls matter: the shop raises sweet prices exactly when festivals raise demand, so
the naive version thinks high prices are harmless. Stock-out days are dropped, because
sales on those days show the stock that was left, not what people wanted.
"""
import warnings

import numpy as np
import pandas as pd
import statsmodels.api as sm

from .config import FESTIVALS


def _festival_controls(dates):
    """For each festival name: early build-up, last three days, and the days after."""
    cols = {}
    for name, fdate, win, _ in FESTIVALS:
        delta = (pd.Timestamp(fdate) - dates).days.to_numpy()
        for part, mask in (("early", (delta > 5) & (delta <= win)), ("mid", (delta > 2) & (delta <= min(5, win))),
                           ("late", (delta >= 0) & (delta <= 2)), ("after", (delta >= -2) & (delta < 0))):
            key = f"{name}_{part}"
            cols[key] = np.maximum(cols.get(key, 0), mask.astype(float))
    return pd.DataFrame(cols, index=dates)


def _controls(dates):
    x = pd.get_dummies(pd.Series(dates.day_of_week, index=dates), prefix="dow", drop_first=True, dtype=float)
    m = pd.get_dummies(pd.Series(dates.month, index=dates), prefix="month", drop_first=True, dtype=float)
    x = pd.concat([x, m, _festival_controls(dates)], axis=1)
    x["trend"] = np.arange(len(dates)) / 365
    x["month_start"] = (dates.day <= 7).astype(float)
    return x


def _fit(y, x):
    """Poisson regression; returns (price coefficient, standard error)."""
    x = sm.add_constant(x.loc[:, x.nunique() > 1])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        # scale="X2" widens the standard errors because real sales vary more than pure Poisson
        r = sm.GLM(y, x, family=sm.families.Poisson()).fit(scale="X2")
    return r.params["log_price"], r.bse["log_price"]


def pool(est, se, group):
    """Shrink estimates toward their group mean, weighting by how certain each one is."""
    out = est.copy()
    grand = np.average(est, weights=1 / (se ** 2 + 0.1))
    for g in group.unique():
        i = group == g
        e, v = est[i], se[i] ** 2
        w = 1 / v
        mean = (w * e).sum() / w.sum()
        if i.sum() == 1:
            mean = grand
        # tau2: how much products in this group truly differ (DerSimonian-Laird)
        k = i.sum() - 1
        denom = w.sum() - (w ** 2).sum() / w.sum()
        tau2 = max(((w * (e - mean) ** 2).sum() - k) / denom, 0) if k > 0 else 0.1
        tau2 = max(tau2, 0.02)
        keep = tau2 / (tau2 + v)                    # share of the product's own estimate we keep
        out[i] = keep * e + (1 - keep) * mean
    return out


def estimate(panel):
    """Elasticity table with the naive, controlled and pooled estimate for each product."""
    controls = _controls(panel.dates)
    rows = []
    for p in panel.qty.columns:
        ok = ~panel.stockout[p]
        first_sale = panel.qty[p].gt(0).idxmax()
        ok &= panel.dates >= first_sale
        logp = np.log(panel.price[p]).rename("log_price")
        y = panel.qty[p][ok]
        if logp[ok].std() < 1e-3 or y.sum() < 50:         # price never moved: nothing to learn from
            rows.append((p, np.nan, np.nan, np.nan))
            continue
        naive, _ = _fit(y, logp[ok].to_frame())
        ctrl, se = _fit(y, pd.concat([logp, controls], axis=1)[ok])
        rows.append((p, naive, ctrl, se))
    t = pd.DataFrame(rows, columns=["product", "naive", "controlled", "se"]).set_index("product")
    t["category"] = panel.products["category"]
    t[["naive", "controlled"]] = t[["naive", "controlled"]].fillna(-1.0)   # neutral guess, very uncertain
    t["se"] = t["se"].fillna(2.0).clip(lower=0.02)
    t["pooled"] = pool(t["controlled"], t["se"], t["category"])
    t["used"] = t["pooled"].clip(-3.0, -0.1)      # demand never rises with price in the pricing step
    return t
