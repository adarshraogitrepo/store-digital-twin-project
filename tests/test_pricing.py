import copy

import numpy as np
import pytest

from twin.pricing import allowed_range, check_limits, is_essential, markdowns, price_grid, recommend


@pytest.mark.parametrize("cash_mode", [False, True])
def test_recommendations_respect_every_limit(twin, cash_mode):
    """Try many odd situations: prices near MRP, costs near the price, extreme elasticities."""
    rng = np.random.default_rng(0)
    for _ in range(40):
        t = copy.copy(twin)
        t["current_price"] = twin["current_price"] * rng.uniform(0.85, 1.15, len(twin["names"]))
        t["cost"] = twin["cost"] * rng.uniform(0.7, 1.25, len(twin["names"]))
        t["elasticity"] = twin["elasticity"].assign(used=-rng.uniform(0.1, 3, len(twin["names"])))
        rec = recommend(t, cash_mode, slow=("Shampoo bottle", "Chips", "Milk 500ml"))
        assert check_limits(rec, t["products"]) == []
        packaged = rec["mrp"].notna()
        assert (rec["recommended"] <= rec["mrp"] + 1e-9)[packaged].all()
        ess = rec["essential"]
        assert (rec["recommended"] <= rec["current"] + 1e-9)[ess].all()


def test_checker_catches_broken_limits(twin):
    rec = recommend(twin)
    rec.loc[rec["product"] == "Soap", "recommended"] = 60.0           # MRP is 42
    rec.loc[rec["product"] == "Milk 500ml", "recommended"] = 27.5     # essential raised
    broken = {p for p, _ in check_limits(rec, twin["products"])}
    assert {"Soap", "Milk 500ml"} <= broken


def test_range_rules():
    low, high, _, why = allowed_range("Soap", 40, 32, 42, 40)
    assert high == 42 and why == "MRP" and low == pytest.approx(36)
    low, high, why, _ = allowed_range("Soap", 34, 32, 42, 40)
    assert low == pytest.approx(33.6) and why == "margin floor"
    assert allowed_range("Milk 500ml", 27, 24, 28, 27)[1] == 27       # essential: no increase
    assert allowed_range("Tomato kg", 46, 22, float("nan"), 36)[1] == pytest.approx(46.8)   # 1.3 x reference


def test_rounding_stays_inside_the_range():
    for lo, hi, cur in ((36.2, 41.9, 40), (99.3, 104.7, 101), (9.05, 9.95, 9.5)):
        g = price_grid(lo, hi, cur)
        assert g.min() >= lo - 1e-9 and g.max() <= hi + 1e-9


def test_essentials_are_whole_words():
    assert is_essential("Sunflower oil 1L") and is_essential("Toor dal 1kg")
    assert not is_essential("Foil roll") and not is_essential("Milkshake")


def test_markdown_is_smallest_discount_and_above_floor(twin):
    t = copy.copy(twin)
    j = twin["names"].index("Paneer 200g")
    level = twin["forecast"]["mean"][:3, j].sum()
    t["lots"] = [(j, 3, float(round(level * 1.05)))]                  # a little more than should sell in 3 days
    m = markdowns(t).iloc[0]
    assert 0 < m["discount_pct"] < 0.25
    assert m["price"] >= twin["cost"]["Paneer 200g"] * 1.05 - 1e-6
    assert m["unsold_with"] < m["unsold_without"]
