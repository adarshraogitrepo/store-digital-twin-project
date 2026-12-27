"""Cash-flow Monte Carlo: play 1,000 possible futures and count how many run out of cash.

crunch probability = share of futures in which cash goes below zero at least once.
"""
import numpy as np
import pandas as pd

from .simulator import simulate


def summarise(result, limit=0.0):
    """Cash bands, crunch probability and the day trouble most likely starts."""
    cash, dates = result["cash"], result["dates"]
    p10, p50, p90 = np.percentile(cash, [10, 50, 90], axis=0)
    below = cash < limit
    broke = below.any(1)
    first = dates[int(np.median(below[broke].argmax(1)))] if broke.any() else None
    return dict(band=pd.DataFrame({"date": dates, "p10": p10, "p50": p50, "p90": p90}),
                crunch_probability=float(broke.mean()), first_day=first,
                lowest_day=dates[int(p50.argmin())], lowest_p50=float(p50.min()),
                needed_buffer=float(max(0, -np.percentile(cash.min(1), 10))),
                profit=float(result["profit"].mean()),
                stockout_days=float(result["stockout_days"].sum(1).mean()),
                stockout_share=float(result["stockout_days"].mean() / result["days"]),
                wasted_units=float(result["waste"].sum(1).mean()),
                end_cash=float(np.median(cash[:, -1])))


def what_if(twin, scenario, n_paths=1000, days=90, seed=0):
    """Run normal and what-if futures with the SAME random customers, so only the scenario differs."""
    a, b = simulate(twin, n_paths, days, seed), simulate(twin, n_paths, days, seed, scenario)
    return a, b, compare(summarise(a), summarise(b))


def compare(a, b):
    rows = [("Chance of running out of cash", "crunch_probability"), ("Lowest typical cash (Rs)", "lowest_p50"),
            ("Typical cash at the end (Rs)", "end_cash"), ("Profit over the period (Rs)", "profit"),
            ("Share of product-days out of stock", "stockout_share"), ("Units wasted", "wasted_units")]
    return pd.DataFrame([dict(measure=n, normal=a[k], what_if=b[k], change=b[k] - a[k]) for n, k in rows])


def calibration_data(seeds, every=15, limits=(0.0, 10000.0), days=30, n_paths=300):
    """Would past warnings have been right?

    One shop has only a few cash dips, so several shops are generated with different seeds.
    From many past dates in 2026, the twin predicts the next 30 days without seeing them,
    and the prediction is compared with what that shop's cash really did.
    """
    from .build import build_twin, forecast_uncertainty
    from .config import OPENING_CASH
    from .data_gen import generate
    from .features import History
    from .forecast import Forecaster
    from .io import as_of, build_panel, cash_history, clean
    rows = []
    for seed in seeds:
        g = generate(seed, None, verbose=False)
        g.pop("truth")                                     # the twin must never see the true demand
        data, _ = clean(g)
        actual = cash_history(data, OPENING_CASH)
        last = actual.index[-1] - pd.Timedelta(days=days)
        model = trained = None
        for d in pd.date_range("2026-01-05", last, freq=f"{every}D"):
            if model is None or (d - trained).days >= 90:  # retrain each quarter, on the past only
                hist = History(build_panel(as_of(data, d)))
                model, trained, unsure = Forecaster().fit(hist, step=5), d, forecast_uncertainty(hist)
                elastic = None
            twin = build_twin(data, d, model=model, uncertainty=unsure, elasticity=elastic)
            elastic = twin["elasticity"]
            low = simulate(twin, n_paths, days, seed=1)["cash"].min(1)
            real = actual[d + pd.Timedelta(days=1): d + pd.Timedelta(days=days)].min()
            for limit in limits:
                rows.append(dict(shop=seed, date=d, limit=limit, probability=(low < limit).mean(),
                                 happened=int(real < limit), lowest_actual=real, lowest_predicted=np.median(low)))
    return pd.DataFrame(rows)


def calibration_scores(cal, cutoffs=(0.3, 0.5, 0.7)):
    """Precision: of the warnings given, how many came true? Recall: of the real dips, how many were warned?"""
    rows = []
    for limit, g in cal.groupby("limit"):
        for c in cutoffs:
            warn, hit = g["probability"] >= c, g["happened"] == 1
            rows.append(dict(cash_limit=limit, warn_above=c, checks=len(g), real_dips=int(hit.sum()),
                             warnings=int(warn.sum()), precision=(warn & hit).sum() / max(warn.sum(), 1),
                             recall=(warn & hit).sum() / max(hit.sum(), 1),
                             brier=((g["probability"] - g["happened"]) ** 2).mean()))
    return pd.DataFrame(rows)
