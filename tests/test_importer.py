"""Files as real shops export them: other names, other separators, title rows, Indian dates and rupee signs."""
import numpy as np
import pandas as pd
import pytest

from twin import importer as im
from twin.build import build_twin
from twin.io import OPTIONAL, REQUIRED, clean


def read_as(raw, name="export (3).csv"):
    df = im.read_table(raw if isinstance(raw, bytes) else raw.encode())
    kind, m = im.guess(df, name)
    cols = {f: c for f, (c, _) in m.items()}
    return df, kind, cols


@pytest.fixture(scope="module")
def recent(data):
    """The last 200 days before 20 Oct 2026."""
    s = data["sales"]
    return s[(s["date"] > "2026-04-03") & (s["date"] <= "2026-10-20")]


@pytest.mark.parametrize("kind", [*REQUIRED, *OPTIONAL])
def test_own_files_are_recognised_without_their_names(data, kind):
    _, got, cols = read_as(data[kind].head(3000).to_csv(index=False))
    assert got == kind
    assert all(f == c for f, c in cols.items())
    assert read_as(im.template(kind))[1] == kind


def test_numbers():
    got = im.numbers(pd.Series(["Rs. 1,20,000.50", "₹45/-", "12 pcs", "(300)", "-4", "abc", "2026-12-01", None, "INR 7"]))
    assert got.tolist()[:5] == [120000.5, 45, 12, -300, -4] and got[8] == 7
    assert got[5:8].isna().all()


def test_dates():
    d = im.dates(pd.Series(["03/11/2026", "2026-11-03", "3-Nov-2026", "46329", "20261103", "03.11.26 14:35", "31/02/2026", "Total"]))
    assert d[:5].eq(pd.Timestamp("2026-11-03")).all()
    assert d[5] == pd.Timestamp("2026-11-03 14:35") and d[6:].isna().all()
    assert im.dates(pd.Series(["03/11/2026"]), "month")[0] == pd.Timestamp("2026-03-11")
    assert im.date_order(pd.Series(["01/02/2026", "25/12/2026"])) == ("day", True)
    assert im.date_order(pd.Series(["01/02/2026", "12/25/2026"])) == ("month", True)
    assert im.date_order(pd.Series(["01/02/2026"])) == ("day", False)


def test_amounts_are_not_dates():
    assert im.dates(pd.Series(["1174.5", "2024.5", "46329.5", "7", "1,200"])).isna().all()


def test_hours():
    assert im.hours(pd.Series(["14", "14:35", "2:35 PM", "12:10 am", "9:05:00"])).tolist() == [14, 14, 14, 0, 9]


def test_messy_sales_report(recent):
    """Title lines, semicolons, day-first dates, rupee signs, a line total and a grand total row."""
    r = recent.head(400)
    body = "\n".join(f"{i};{d:%d/%m/%Y};{p.upper()};{q:.0f} pcs;Rs {q * u:,.2f}" for i, (d, p, q, u) in enumerate(r.itertuples(index=False), 1))
    raw = f"My Shop\nSales report for 2026\n\nSr No;Bill Date;Item Name;Quantity;Net Amount\n{body}\n;;Total;;Rs 9,99,999\n"
    df, kind, cols = read_as(raw.encode("cp1252"))
    assert kind == "sales"
    assert cols == dict(date="Bill Date", product="Item Name", qty="Quantity", total="Net Amount")
    t, notes = im.convert(df, kind, cols)
    assert len(t) == 400 and t["qty"].sum() == r["qty"].sum()
    assert np.allclose(t["unit_price"], r["unit_price"], atol=0.01)
    assert any("left out" in n for n in notes)


def test_wide_tables(recent):
    wide = recent.pivot(index="date", columns="product", values="qty")
    by_product = im.convert(*read_as(wide.to_csv()))[0]
    by_day = im.convert(*read_as(wide.T.to_csv()))[0]
    assert by_product["qty"].sum() == by_day["qty"].sum() == recent["qty"].sum()
    assert set(by_product["product"]) == set(by_day["product"]) == set(recent["product"])


def test_unknown_headings_are_guessed_from_the_content(recent):
    df, kind, cols = read_as(recent.rename(columns=dict(date="xyz", product="abc")).to_csv(index=False), "sales.csv")
    assert kind == "sales" and cols["date"] == "xyz" and cols["product"] == "abc"


def test_excel_file_gives_a_clear_message():
    with pytest.raises(ValueError, match="Excel"):
        im.read_table(b"PK\x03\x04 anything")


def test_too_little_or_wrong_data_is_refused(recent):
    with pytest.raises(ValueError, match="Sales are needed"):
        im.assemble({"expenses": [pd.DataFrame()]})
    with pytest.raises(ValueError, match="At least 120 days"):
        im.assemble({"sales": [recent[recent["date"] > "2026-09-20"].copy()]})


def test_shop_from_one_sales_file(recent):
    """Only date, product, quantity and total: the rest is assumed, and every assumption is listed."""
    raw = recent.assign(Amount=recent["qty"] * recent["unit_price"]).rename(columns=dict(date="Date", product="Item", qty="Qty"))
    t, _ = im.convert(*read_as(raw[["Date", "Item", "Qty", "Amount"]].to_csv(index=False)))
    frames, said = im.assemble({"sales": [t]}, margin=0.2, monthly_costs=50000)
    twin = build_twin(clean(frames)[0], opening_cash=50000)
    assert len(twin["names"]) == 25 and np.isfinite(twin["cash0"])
    for word in ("margin", "MRP", "purchases", "stock counts", "expenses", "shelf life", "categories"):
        assert any(word.lower() in x.lower() for x in said), word
    assert (twin["fixed_costs"] == 50000).sum() >= 3
    # without a known MRP the app must never go above a price already charged
    from twin.pricing import recommend
    rec = recommend(twin).set_index("product")["recommended"]
    assert (rec <= recent.groupby("product")["unit_price"].max()[rec.index] + 1e-6).all()


def test_spelling_returns_and_many_products(recent):
    s = recent.copy()
    s["product"] = np.where(s["date"].dt.day % 2 == 0, s["product"].str.upper().str.replace(" ", "  "), s["product"])
    back = s.head(1).assign(qty=-1.0)
    extra = pd.concat([recent[recent["product"] == "Soap"].assign(product=f"Soap brand {i}", qty=1.0) for i in range(30)])
    frames, said = im.assemble({"sales": [s, back, extra]})
    names = set(frames["products"]["product"])
    assert len(names) == im.MAX_PRODUCTS + 1 and im.OTHER in names
    assert frames["sales"]["qty"].sum() == s["qty"].sum() - 1 + extra["qty"].sum()
    assert any("spellings" in x for x in said)


def test_bills_replace_sales_and_unpaid_purchases_stay_open(data):
    b = data["bills"][data["bills"]["date"] <= "2026-10-20"]
    p = data["purchases"][data["purchases"]["order_date"].between("2026-01-01", "2026-10-20")].copy()
    late = p["delivery_date"] > "2026-10-20"
    p.loc[late, ["delivery_date", "paid_date"]] = pd.NaT
    frames, said = im.assemble({"bills": [b], "purchases": [p], "products": [data["products"]]})
    assert frames["sales"]["qty"].sum() == b["qty"].sum()
    twin = build_twin(clean(frames)[0], opening_cash=0)
    assert late.sum() and len(twin["pending"]) == late.sum()
    assert twin["data"]["bills"]["bill_id"].nunique() == b["bill_id"].nunique()


def test_missing_stock_counts_are_rebuilt_from_purchases(data):
    a = {k: v[v["order_date" if k == "purchases" else "date"] <= "2026-10-20"] for k, v in data.items() if k in ("sales", "purchases", "stock")}
    frames, _ = im.assemble({"sales": [a["sales"].copy()], "purchases": [a["purchases"].copy()], "products": [data["products"].copy()]})
    real = a["stock"].sort_values("date").groupby("product")["closing_stock"].last()
    ours = frames["stock"].sort_values("date").groupby("product")["closing_stock"].last()
    assert (ours - real).abs().median() <= 2 and (ours - real).abs().max() <= 12


def test_filled_in_buying_does_not_let_fresh_food_rot(recent, data):
    """Milk keeps 3 days, so the assumed buying must be more often than once a week."""
    frames, _ = im.assemble({"sales": [recent.copy()], "products": [data["products"].copy()]})
    buys = frames["purchases"]
    gap = buys[buys["product"] == "Milk 500ml"]["order_date"].sort_values().diff().dt.days
    assert gap.quantile(0.95) <= 2                            # longer only when no milk was sold at all
    assert buys["qty"].sum() == pytest.approx(recent["qty"].sum(), rel=0.05)
    per_day = buys.groupby("order_date")["qty"].sum()
    assert per_day.max() < 6 * per_day.median()                # no single big buying day
