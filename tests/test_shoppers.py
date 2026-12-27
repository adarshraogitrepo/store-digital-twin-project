import math

import numpy as np
import pandas as pd
import pytest

from twin import customers, footfall, market
from twin.shopper_gen import PAIRS


@pytest.fixture(scope="module")
def table(data):
    return customers.segments(customers.customer_table(data["bills"], data["products"].set_index("product")))[0]


def test_bills_add_up_to_daily_sales(data):
    b, s = data["bills"], data["sales"]
    s = s[s["date"] >= b["date"].min()]
    pd.testing.assert_series_equal(b.groupby(["date", "product"])["qty"].sum(), s.groupby(["date", "product"])["qty"].sum())


def test_only_the_planted_pairs_are_called_real(data, table):
    t = customers.basket_pairs(data["bills"], table.set_index("customer")["segment"])
    assert {frozenset(p) for p in t.loc[t["real"], ["if_buys", "also_buys"]].to_numpy()} == {frozenset(p) for p in PAIRS}


def test_lift_on_a_tiny_example():
    # 100 bills: A and B always together on 50 of them -> B is on 100% of A bills and 50% of all bills -> lift 2
    rows = [(i, p) for i in range(50) for p in "AB"] + [(i, "C") for i in range(50, 100)]
    t = customers.basket_pairs(pd.DataFrame(rows, columns=["bill_id", "product"]))
    assert len(t) == 1 and t["lift"][0] == pytest.approx(2) and t["confidence"][0] == 1


def test_lost_customers_are_found(raw, table):
    t = customers.at_risk(table).merge(raw["truth_customers"], on="customer")
    left = t["stopped"].notna()
    assert (t["at_risk"] & left).sum() / left.sum() > 0.8
    assert (t["at_risk"] & left).sum() / t["at_risk"].sum() > 0.8


def test_queue_formula():
    # one server: the textbook M/M/1 wait is load / (rate of serving - rate of arriving)
    assert footfall.average_wait(6, 5, 1) == pytest.approx(60 * 0.5 / (12 - 6))
    assert math.isinf(footfall.average_wait(20, 4, 1))
    needed = [footfall.staff_needed(x) for x in range(0, 60, 5)]
    assert needed == sorted(needed) and needed[0] == 1


def test_footfall_beats_simple_rules(data):
    t = footfall.backtest(footfall.hourly_counts(data["bills"])).set_index("model")["wape"]
    assert t.idxmin() == "Poisson regression (ours)"


def test_peer_prediction_beats_plain_average(twin, data):
    t = market.hide_one_test(twin, data["peers"])
    assert np.abs(t["ours"] - t["real"]).sum() < np.abs(t["peer_average"] - t["real"]).sum()
    new = market.stock_next(twin, data["peers"])
    assert not set(new["product"]) & set(twin["names"])
