import copy

import numpy as np
import pandas as pd

from twin.features import FEATURES, History, make_rows
from twin.io import build_panel
from twin.montecarlo import summarise
from twin.simulator import Scenario, mean_from_quantiles, demand_from_quantiles, simulate


def test_no_forecast_leakage(data):
    """Scramble all sales after the origin. If any feature changes, it was peeking."""
    panel = build_panel(data)
    changed = copy.deepcopy(panel)
    o = 657                                       # 20 Oct 2026, so Diwali falls after the origin
    rng = np.random.default_rng(0)
    changed.qty.iloc[o + 1:] = rng.integers(0, 500, changed.qty.iloc[o + 1:].shape)
    changed.stockout.iloc[o + 1:] = True
    loose = panel.products["mrp"].isna().to_numpy()
    changed.price.loc[changed.price.index[o + 1:], loose] = 999.0           # future market prices are unknown too
    a = make_rows(History(panel), [o], range(1, 31))
    b = make_rows(History(changed), [o], range(1, 31))
    pd.testing.assert_frame_equal(a[FEATURES + ["scale"]], b[FEATURES + ["scale"]])


def test_quantiles_are_ordered(twin):
    f = twin["forecast"]
    assert (f["q10"] <= f["q50"]).all() and (f["q50"] <= f["q90"]).all() and (f["q10"] >= 0).all()


def test_demand_sampler_matches_its_quantiles():
    u = np.random.default_rng(0).random(200_000)
    d = demand_from_quantiles(u, 5.0, 10.0, 18.0)
    assert np.allclose(np.percentile(d, [10, 50, 90]), [5, 10, 18], atol=0.15)
    assert abs(d.mean() - mean_from_quantiles(5.0, 10.0, 18.0)) < 0.05


def test_stock_never_negative_and_units_add_up(twin):
    r = simulate(twin, 60, 60, seed=1)
    for k in ("sold", "lost", "waste", "final_stock", "avg_stock"):
        assert (r[k] >= -1e-6).all(), k
    assert np.allclose(r["sold"] + r["lost"], r["demand"].sum(1))
    # nothing can be sold, wasted or left over that was not there at the start or delivered
    delivered = (r["bills_by_product"] / twin["cost"].to_numpy()).sum(0)
    used = (r["sold"] + r["waste"] + r["final_stock"]).mean(0)
    assert np.allclose(used, twin["stock0"].to_numpy() + delivered, rtol=1e-3, atol=0.05)


def test_same_seed_same_result(twin):
    a, b = simulate(twin, 50, 30, seed=4), simulate(twin, 50, 30, seed=4)
    assert np.array_equal(a["cash"], b["cash"])
    assert not np.array_equal(a["cash"], simulate(twin, 50, 30, seed=5)["cash"])


def test_scenarios_push_the_right_way(twin):
    base = summarise(simulate(twin, 200, 60))
    emi = summarise(simulate(twin, 200, 60, scenario=Scenario(new_emi=10000)))
    slump = summarise(simulate(twin, 200, 60, scenario=Scenario(demand_shock=-0.4, shock_days=20)))
    late = summarise(simulate(twin, 200, 60, scenario=Scenario(delay_days=3)))
    assert base["profit"] - emi["profit"] == 20000          # two instalments in 60 days
    assert slump["crunch_probability"] >= base["crunch_probability"]
    assert late["stockout_share"] > base["stockout_share"]


def test_pooling_beats_naive_elasticity(twin):
    from twin.config import PRODUCTS
    true = pd.Series({p["name"]: p["elasticity"] for p in PRODUCTS})
    e = twin["elasticity"]
    err = {c: (e[c] - true).abs().mean() for c in ("naive", "pooled")}
    assert err["pooled"] < err["naive"]
