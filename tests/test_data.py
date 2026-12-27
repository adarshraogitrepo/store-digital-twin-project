import numpy as np
import pandas as pd
import pytest

from twin.io import as_of, build_panel, clean


def small_shop():
    days = pd.date_range("2025-01-01", periods=30).strftime("%Y-%m-%d")
    sales = pd.DataFrame(dict(date=days, product="Soap", qty=5.0, unit_price=40.0))
    return dict(
        sales=sales,
        purchases=pd.DataFrame(dict(order_date=["2025-01-02"], delivery_date=["2025-01-04"], paid_date=["2025-01-19"],
                                    product=["Soap"], supplier=["S1"], qty=[50], unit_cost=[30.0])),
        expenses=pd.DataFrame(dict(date=["2025-01-01"], category=["rent"], amount=[1000])),
        stock=pd.DataFrame(dict(date=days, product="Soap", closing_stock=10, expired_units=0)),
        products=pd.DataFrame(dict(product=["Soap"], category=["care"], cost=[30], mrp=[42], ref_price=[40],
                                   shelf_life=[None], supplier=["S1"])))


def test_cleaning_report_counts_every_problem():
    f = small_shop()
    s = f["sales"].astype(object)
    s.loc[3, "qty"] = -2                    # negative
    s.loc[4, "qty"] = 0                     # zero
    s.loc[5, "unit_price"] = None           # missing price
    s.loc[6, "unit_price"] = 4000           # absurd price
    s.loc[7, "qty"] = 9999                  # absurd quantity
    s.loc[8, "date"] = "not a date"
    s.loc[9, "product"] = "Unknown thing"
    f["sales"] = pd.concat([s, s.iloc[[0, 1]]], ignore_index=True)      # two duplicates
    out, rep = clean(f)
    n = rep[rep["file"] == "sales"].set_index("fix")["rows"]
    assert n["duplicate row dropped"] == 2
    assert n["zero, negative or missing quantity dropped"] == 2
    assert n["missing price filled from last known price"] == 1
    assert n["absurd price replaced by last known price"] == 1
    assert n["absurd quantity clipped"] == 1
    assert n["unreadable date dropped"] == 1
    assert n["product not in products.csv dropped"] == 1
    assert len(out["sales"]) == 26
    assert (out["sales"]["unit_price"] == 40).all()
    assert out["sales"]["qty"].max() < 100
    assert (build_panel(out).qty["Soap"] == 0).sum() == 4                # dropped days became zero demand


def test_missing_column_gives_clear_error():
    f = small_shop()
    f["sales"] = f["sales"].drop(columns="qty")
    with pytest.raises(ValueError, match="qty"):
        clean(f)


def test_generated_shop_is_clean_and_plausible(raw, data):
    assert len(data["sales"]) == len(raw["sales"])
    s = data["sales"].merge(data["products"], on="product")
    margin = 1 - (s["qty"] * s["cost"]).sum() / (s["qty"] * s["unit_price"]).sum()
    assert 0.12 < margin < 0.18
    assert 0.03 <= (raw["truth"]["lost_sales"] > 0).mean() <= 0.08
    capped = s["mrp"].notna()
    assert (s["unit_price"] <= s["mrp"])[capped].all()


def test_as_of_hides_the_future(data):
    d = as_of(data, "2026-06-15")
    assert d["sales"]["date"].max() <= pd.Timestamp("2026-06-15")
    p = d["purchases"]
    assert p["order_date"].max() <= pd.Timestamp("2026-06-15")
    assert not (p["delivery_date"] > pd.Timestamp("2026-06-15")).any()
    assert np.isfinite(d["expenses"]["amount"]).all()
