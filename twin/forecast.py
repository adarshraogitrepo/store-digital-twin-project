"""Demand forecasting: three LightGBM models give a low, middle and high forecast.

Quantile 0.1 = "sales will be above this 9 times out of 10", 0.5 = the middle guess,
0.9 = "sales will be below this 9 times out of 10". The gap between them is the 80% range.
"""
import lightgbm as lgb
import numpy as np
import pandas as pd

from .features import CATEGORICAL, FEATURES, History, make_rows

QUANTILES = (0.1, 0.5, 0.9)
SHORT = list(range(1, 15))                           # main horizon: 14 days
TRAIN_HORIZONS = SHORT + [21, 28, 35, 49, 63, 77, 90]   # a few long ones for the 90-day twin
# chosen on data before 16 May 2026, i.e. before the backtest periods we report
PARAMS = dict(objective="quantile", learning_rate=0.05, num_leaves=8, min_child_samples=300,
              subsample=0.8, subsample_freq=1, colsample_bytree=0.8, n_estimators=200,
              random_state=0, deterministic=True, force_row_wise=True, verbose=-1)


class Forecaster:
    def __init__(self, drop=()):
        self.features = [f for f in FEATURES if f not in drop]
        self.use_lift = "lift" in self.features
        self.models = {}

    def _x(self, rows):
        x = rows[self.features].copy()
        for c in CATEGORICAL:
            levels = {"product": self.names, "category": self.categories, "dow": list(range(7))}[c]
            x[c] = pd.Categorical(x[c], categories=levels)
        return x

    def _scale(self, rows):
        return rows["scale"] if self.use_lift else rows["level"]

    def fit(self, hist, last_day=None, step=3):
        """Train on targets up to and including day number `last_day`."""
        last_day = len(hist.dates) - 1 if last_day is None else last_day
        self.names = hist.names
        self.categories = sorted(hist.panel.products["category"].unique())
        rows = make_rows(hist, range(hist.first_origin, last_day, step), TRAIN_HORIZONS)
        rows = rows[(rows["date"] <= hist.dates[last_day]) & rows["y"].notna()]   # also drops stock-out days
        scale = self._scale(rows)
        x, y = self._x(rows), rows["y"] / scale
        for q in QUANTILES:
            self.models[q] = lgb.LGBMRegressor(alpha=q, **PARAMS).fit(x, y, sample_weight=np.sqrt(scale))
        return self

    def predict_rows(self, rows):
        x, scale = self._x(rows), self._scale(rows).to_numpy()
        pred = np.stack([self.models[q].predict(x) for q in QUANTILES], 1).clip(0) * scale[:, None]
        pred.sort(axis=1)                       # low <= middle <= high, always
        out = rows[["origin", "date", "product", "horizon", "level", "lift", "y"]].copy()
        out[["q10", "q50", "q90"]] = pred
        return out

    def predict(self, hist, horizon=14, future_price=None, origin=None):
        origin = len(hist.dates) - 1 if origin is None else origin
        rows = make_rows(hist, [origin], range(1, horizon + 1), future_price)
        rows["horizon"] = rows["horizon"].clip(upper=90)
        return self.predict_rows(rows)

    def contributions(self, rows):
        """How many units each feature adds or removes in the middle forecast (exact tree SHAP)."""
        raw = self.models[0.5].predict(self._x(rows), pred_contrib=True)
        scale = self._scale(rows).to_numpy()[:, None]
        return pd.DataFrame(raw[:, :-1] * scale, columns=self.features, index=rows.index)


# ---------------------------------------------------------------- baselines and scores
def baselines(hist, rows):
    """Three simple rules the model has to beat. All use days up to the origin only."""
    q, n_dow = hist.panel.qty.to_numpy(), hist.dates.day_of_week.to_numpy()
    col = rows["product"].map({p: i for i, p in enumerate(hist.names)}).to_numpy()
    o, h = rows["origin"].to_numpy(), rows["horizon"].to_numpy()
    out = pd.DataFrame(index=rows.index)
    out["Same day last week"] = q[o + h - 7 * np.ceil(h / 7).astype(int), col]
    avg28 = pd.DataFrame(q).rolling(28, min_periods=1).mean().to_numpy()
    out["28-day average"] = avg28[o, col]
    result = np.zeros(len(rows))
    for origin in np.unique(o):
        past, dow = q[: origin + 1], n_dow[: origin + 1]
        by_dow = np.stack([past[dow == k].mean(0) for k in range(7)])     # = mean x weekday factor
        m = o == origin
        result[m] = by_dow[(n_dow[origin] + h[m]) % 7, col[m]]
    out["Average x weekday"] = result
    return out


def pinball(y, pred, q):
    e = y - pred
    return float(np.mean(np.maximum(q * e, (q - 1) * e)))


def wape(y, pred):
    return float(np.abs(y - pred).sum() / np.abs(y).sum())


def backtest(hist, folds=4, test_days=56, horizon=14, drop=(), with_baselines=True):
    """Rolling origin: train on the past, test on the next block, move forward, repeat.

    Tested on days without a stock-out, because on stock-out days true demand is unknown.
    """
    n = len(hist.dates)
    scores, preds = [], []
    for k in range(folds):
        first = n - (folds - k) * test_days
        model = Forecaster(drop).fit(hist, last_day=first - 1)
        origins = range(first - 1, first + test_days - horizon, 7)
        rows = make_rows(hist, origins, range(1, horizon + 1))
        rows = rows[rows["y"].notna()].reset_index(drop=True)
        p = model.predict_rows(rows)
        p["fold"] = k + 1
        y = p["y"]
        period = f"{hist.dates[first]:%d %b %y} - {hist.dates[first + test_days - 1]:%d %b %y}"
        scores.append(dict(fold=k + 1, period=period, model="LightGBM (ours)", wape=wape(y, p["q50"]),
                           pinball_10=pinball(y, p["q10"], .1), pinball_50=pinball(y, p["q50"], .5),
                           pinball_90=pinball(y, p["q90"], .9),
                           coverage_80=float(((y >= p["q10"]) & (y <= p["q90"])).mean())))
        if with_baselines:
            for name, b in baselines(hist, rows).items():
                p[name] = b
                # a single-number baseline is scored as if it were its own low, middle and high value
                scores.append(dict(fold=k + 1, period=period, model=name, wape=wape(y, b),
                                   **{f"pinball_{int(q * 100)}": pinball(y, b, q) for q in QUANTILES}))
        preds.append(p)
    return pd.DataFrame(scores), pd.concat(preds, ignore_index=True)
