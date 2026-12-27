"""Features for the demand forecaster.

One training row = (product, origin day, horizon h). The origin is "today"; the target
is the sale h days later. THE LEAKAGE RULE: anything computed from sales may only use
days up to and including the origin. Calendar facts and the shop's own planned price
for the target day are allowed because they are known in advance.

The model does not predict units directly. It predicts
        ratio = units / (normal level x festival lift)
where the normal level is the recent average on ordinary days, and the festival lift is
how much this product rose the last time this same festival came round. Tree models
cannot predict beyond values they have seen, so this scaling lets one model serve both
a 45-a-day milk packet and a 1-a-day dry-fruit pack, and lets festival peaks come through.
"""
import numpy as np
import pandas as pd

from .config import FESTIVALS

FEATURES = ["product", "category", "horizon", "dow", "day_of_month", "month", "festival_window",
            "days_to_festival", "lift", "festival_seen", "price_ratio", "promo", "log_level",
            "avg7", "avg14", "weekday_avg", "weekday_last"]
CATEGORICAL = ["product", "category", "dow"]
FESTIVAL_FEATURES = ["festival_window", "days_to_festival", "lift", "festival_seen"]
PRICE_FEATURES = ["price_ratio", "promo"]
AFTER = 2       # a festival's effect lingers for two days


def festival_calendar(dates):
    """Calendar-only facts. Uses festival DATES from config, never the true lifts."""
    dates = pd.DatetimeIndex(dates)
    window = np.zeros(len(dates), int)
    days_to = np.full(len(dates), 60)
    for _, fdate, win, _ in FESTIVALS:
        delta = (pd.Timestamp(fdate) - dates).days.to_numpy()
        window |= ((delta >= -AFTER) & (delta <= win)).astype(int)
        days_to = np.where(delta >= 0, np.minimum(days_to, delta), days_to)
    return window, days_to


class History:
    """Rolling statistics for every possible origin, each using only days up to that origin."""

    def __init__(self, panel):
        self.panel = panel
        self.dates = panel.dates
        self.names = list(panel.qty.columns)
        window, _ = festival_calendar(self.dates)
        q = panel.qty.where(~panel.stockout)            # hidden demand -> unknown, not low
        normal = q[window == 0].reindex(self.dates)     # ordinary days only
        level = normal.rolling(28, min_periods=5).mean()
        self.level = level.ffill().bfill().clip(lower=0.2).to_numpy()
        self.first_origin = 28
        self.avg7 = q.rolling(7, min_periods=1).mean().to_numpy()
        self.avg14 = q.rolling(14, min_periods=1).mean().to_numpy()
        weeks = np.stack([normal.shift(7 * k).to_numpy() for k in range(4)])
        count = (~np.isnan(weeks)).sum(0)
        self.weekday_avg = np.where(count > 0, np.nansum(weeks, 0) / np.maximum(count, 1), np.nan)
        self.q = q.to_numpy()
        self.price = panel.price.to_numpy()
        self.normal = normal.to_numpy()
        self.occurrences = self._past_festivals()

    def _past_festivals(self):
        """Measure each past festival's lift, by product and by days-before-festival."""
        out = []
        for name, fdate, win, _ in FESTIVALS:
            f = self.dates.get_indexer([pd.Timestamp(fdate)])[0]
            if f < 0 or f + AFTER >= len(self.dates) or f - win < 21:
                continue
            base = self.level[f - win - 1]
            seen = self.normal[: f + AFTER + 1]
            dow = self.dates.day_of_week.to_numpy()
            overall = np.nanmean(seen, axis=0).clip(0.05)
            by_dow = pd.DataFrame(seen).groupby(dow[: f + AFTER + 1]).mean().reindex(range(7))
            factor = np.nan_to_num(by_dow.to_numpy() / overall, nan=1.0)
            idx = np.arange(f - win, f + AFTER + 1)
            obs = self.q[idx]
            exp = np.where(np.isnan(obs), np.nan, base * factor[dow[idx]])
            before = slice(0, win + 1)
            tot_o, tot_e = np.nansum(obs[before], 0), np.nansum(exp[before], 0)
            # keep a lift only when the rise is clearly more than luck
            # (luck = random customers + our own uncertainty about the normal level)
            luck = np.sqrt(tot_e + 1 + tot_e ** 2 / (28 * base) + (0.05 * tot_e) ** 2)
            real = (tot_o - tot_e > 3 * luck) & (tot_o > 1.2 * tot_e)
            lift = np.ones((len(idx), len(self.names)))
            for i in range(len(idx)):
                lo, hi = (max(0, i - 1), min(win, i + 1)) if i <= win else (win + 1, win + AFTER)
                o, e = np.nansum(obs[lo:hi + 1], 0), np.nansum(exp[lo:hi + 1], 0)
                lift[i] = np.where(real, np.clip((o + 1) / (e + 1), 1, 10), 1)
            out.append(dict(name=name, end=f + AFTER, win=win, lift=lift))
        return out

    def lift_for(self, date, origin):
        """(lift per product, seen flag) for a target date, using festivals finished by the origin."""
        best, seen = np.ones(len(self.names)), 0
        for name, fdate, win, _ in FESTIVALS:
            delta = (pd.Timestamp(fdate) - date).days
            if not -AFTER <= delta <= win:
                continue
            past = [o["lift"][min(o["win"], max(0, o["win"] - delta)) if delta >= 0 else o["win"] - delta]
                    for o in self.occurrences if o["name"] == name and o["end"] <= origin]
            if past:
                seen = 1
                best = np.maximum(best, np.mean(past, axis=0))
        return best, seen


def make_rows(hist, origins, horizons, future_price=None):
    """Build feature rows for every origin x horizon x product.

    future_price: price per product to assume after the data ends (Series), used when forecasting.
    """
    panel, names, n = hist.panel, hist.names, len(hist.dates)
    info = panel.products.loc[names]
    ref = info["ref_price"].to_numpy()
    packaged = info["mrp"].notna().to_numpy()
    category = info["category"].to_numpy()
    horizons = np.asarray(horizons)
    blocks = []
    for o in origins:
        targets = hist.dates[o] + pd.to_timedelta(horizons, unit="D")
        window, days_to = festival_calendar(targets)
        level = hist.level[o]
        for j, h in enumerate(horizons):
            t = o + h
            date = targets[j]
            lift, seen = hist.lift_for(date, o) if window[j] else (np.ones(len(names)), 0)
            last_same_weekday = t - 7 * int(np.ceil(h / 7))     # always <= origin
            if future_price is not None:
                price = future_price[names].to_numpy(float)
            else:   # packaged prices are planned by the shop; a loose item's market price is not known ahead
                price = np.where(packaged, hist.price[min(t, n - 1)], hist.price[o])
            blocks.append(dict(
                origin=np.full(len(names), o), date=np.full(len(names), date.to_datetime64()),
                product=names, category=category, horizon=h, dow=date.day_of_week,
                day_of_month=date.day, month=date.month, festival_window=window[j],
                days_to_festival=days_to[j], lift=lift, festival_seen=seen,
                price_ratio=price / ref, promo=(price < 0.97 * ref).astype(int) * packaged,
                level=level, log_level=np.log(level),
                avg7=hist.avg7[o] / level, avg14=hist.avg14[o] / level,
                weekday_avg=hist.weekday_avg[last_same_weekday] / level,
                weekday_last=hist.q[last_same_weekday] / level,
                y=hist.q[t] if t < n else np.full(len(names), np.nan)))
    cols = blocks[0].keys()
    size = len(names)
    rows = pd.DataFrame({c: np.concatenate([np.broadcast_to(np.asarray(b[c]), size) for b in blocks]) for c in cols})
    rows["scale"] = rows["level"] * rows["lift"]
    return rows
