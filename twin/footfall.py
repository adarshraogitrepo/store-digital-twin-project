"""Hourly footfall and staffing.

A Poisson regression predicts bills per hour. A queueing formula (Erlang C) then gives the
fewest people needed at the counter so that customers do not wait long.
"""
import math

import numpy as np
import pandas as pd
from sklearn.linear_model import PoissonRegressor

from .features import festival_calendar

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def hourly_counts(bills):
    """Bills in every open hour of every day, zeros included."""
    n = bills.groupby(["date", "hour"])["bill_id"].nunique()
    days = pd.date_range(bills["date"].min(), bills["date"].max())
    hours = range(bills["hour"].min(), bills["hour"].max() + 1)
    return n.reindex(pd.MultiIndex.from_product([days, hours], names=["date", "hour"]), fill_value=0).rename("bills").reset_index()


def _inputs(t, hours):
    """Yes/no columns: hour (weekday and weekend have their own pattern), weekday, start of month, festival."""
    dow, weekend = t["date"].dt.day_of_week.to_numpy(), t["date"].dt.day_of_week.ge(5).to_numpy()
    hour = t["hour"].to_numpy()
    cols = [(hour == h) & ~weekend for h in hours] + [(hour == h) & weekend for h in hours]
    cols += [dow == d for d in range(7)]
    cols += [t["date"].dt.day.le(7).to_numpy(), festival_calendar(t["date"])[0] == 1]
    return np.column_stack(cols).astype(float)


class FootfallModel:
    def fit(self, counts):
        self.hours = sorted(counts["hour"].unique())
        self.model = PoissonRegressor(alpha=1e-3, max_iter=500).fit(_inputs(counts, self.hours), counts["bills"])
        return self

    def predict(self, dates):
        t = pd.DataFrame([(d, h) for d in dates for h in self.hours], columns=["date", "hour"])
        return t.assign(expected=self.model.predict(_inputs(t, self.hours)))


def backtest(counts, test_days=28):
    """Hide the last four weeks, predict them, and compare with two simple rules."""
    cut = counts["date"].max() - pd.Timedelta(days=test_days)
    train, test = counts[counts["date"] <= cut], counts[counts["date"] > cut].reset_index(drop=True)
    ours = FootfallModel().fit(train).predict(sorted(test["date"].unique()))["expected"].to_numpy()
    same = train[train["date"] > cut - pd.Timedelta(days=7)]
    last_week = same.assign(d=same["date"].dt.day_of_week).set_index(["d", "hour"])["bills"]
    keys = list(zip(test["date"].dt.day_of_week, test["hour"]))
    y = test["bills"].to_numpy()
    err = lambda p: float(np.abs(y - p).sum() / y.sum())                 # noqa: E731
    return pd.DataFrame([dict(model="Poisson regression (ours)", wape=err(ours)),
                         dict(model="Average for that hour", wape=err(test["hour"].map(train.groupby("hour")["bills"].mean()).to_numpy())),
                         dict(model="Same hour last week", wape=err(last_week.loc[keys].to_numpy()))])


def average_wait(per_hour, minutes_each, staff):
    """Erlang C: average minutes a customer waits before being served. Infinite if staff cannot keep up."""
    load = per_hour * minutes_each / 60                                    # people busy on average
    if load >= staff:
        return math.inf
    top = load ** staff / math.factorial(staff) * staff / (staff - load)
    chance_of_waiting = top / (sum(load ** k / math.factorial(k) for k in range(staff)) + top)
    return chance_of_waiting * minutes_each / (staff - load)


def staff_needed(per_hour, minutes_each=4.0, max_wait=2.0):
    staff = 1
    while average_wait(per_hour, minutes_each, staff) > max_wait:
        staff += 1
    return staff


def staffing_plan(model, today, minutes_each=4.0, max_wait=2.0):
    """The coming week, hour by hour."""
    week = pd.date_range(pd.Timestamp(today) + pd.Timedelta(days=1), periods=7)
    t = model.predict(week)
    t["day"] = t["date"].dt.strftime("%a %d %b")
    t["staff"] = [staff_needed(x, minutes_each, max_wait) for x in t["expected"]]
    t["wait"] = [average_wait(x, minutes_each, s) for x, s in zip(t["expected"], t["staff"])]
    return t
