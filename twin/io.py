"""Loading and cleaning the shop's CSV files.

clean()       fixes common problems and returns a report of what was fixed
as_of()       hides everything that happened after a chosen date (no peeking)
build_panel() turns the sales list into complete day x product tables
"""
import os
from dataclasses import dataclass

import numpy as np
import pandas as pd

REQUIRED = {
    "sales": ["date", "product", "qty", "unit_price"],
    "purchases": ["order_date", "delivery_date", "paid_date", "product", "supplier", "qty", "unit_cost"],
    "expenses": ["date", "category", "amount"],
    "stock": ["date", "product", "closing_stock", "expired_units"],
    "products": ["product", "category", "cost", "mrp", "ref_price", "shelf_life", "supplier"],
}
# extra files: the customer, footfall and market pages need them, everything else works without
OPTIONAL = {
    "bills": ["bill_id", "date", "hour", "customer", "product", "qty", "unit_price"],
    "peers": ["shop", "product", "category", "units_per_day", "price", "cost", "mrp"],
}
DATE_COLS = {"bills": ["date"], "peers": [], "sales": ["date"], "purchases": ["order_date", "delivery_date", "paid_date"],
             "expenses": ["date"], "stock": ["date"], "products": []}


def load_folder(folder):
    """Read the five CSVs from a folder and clean them."""
    frames = {}
    for name in REQUIRED:
        path = os.path.join(folder, f"{name}.csv")
        if not os.path.exists(path):
            raise ValueError(f"Missing file: {name}.csv")
        frames[name] = pd.read_csv(path)
    for name in OPTIONAL:
        path = os.path.join(folder, f"{name}.csv")
        if os.path.exists(path):
            frames[name] = pd.read_csv(path)
    return clean(frames)


def clean(frames):
    """Return (clean frames, report). The report lists how many rows each fix touched."""
    out, report = {}, []

    def note(file, fix, count):
        report.append(dict(file=file, fix=fix, rows=int(count)))

    for name, cols in {**REQUIRED, **OPTIONAL}.items():
        if name not in frames:
            if name in OPTIONAL:
                continue
            raise ValueError(f"Missing file: {name}.csv")
        df = frames[name].copy()
        df.columns = [str(c).strip().lower() for c in df.columns]
        missing = [c for c in cols if c not in df.columns]
        if missing:
            raise ValueError(f"{name}.csv is missing columns: {', '.join(missing)}")
        df = df[cols]
        for text_col in ("product", "category", "supplier"):
            if text_col in df:
                df[text_col] = df[text_col].astype("string").str.strip().astype(object)

        for c in DATE_COLS[name]:
            df[c] = pd.to_datetime(df[c], errors="coerce").dt.normalize()
        for c in ("qty", "unit_price", "unit_cost", "amount", "closing_stock", "expired_units",
                  "cost", "mrp", "ref_price", "shelf_life", "hour", "price", "units_per_day"):
            if c in df:
                df[c] = pd.to_numeric(df[c], errors="coerce").astype(float)

        if DATE_COLS[name]:
            bad = df[DATE_COLS[name]].isna().any(axis=1)
            note(name, "unreadable date dropped", bad.sum())
            df = df[~bad]
        dup = df.duplicated()
        note(name, "duplicate row dropped", dup.sum())
        df = df[~dup]
        if "qty" in df:
            bad = ~(df["qty"] > 0)
            note(name, "zero, negative or missing quantity dropped", bad.sum())
            df = df[~bad]
        out[name] = df.reset_index(drop=True)

    products = out["products"].drop_duplicates("product").reset_index(drop=True)
    out["products"] = products
    for name in ("sales", "purchases", "stock", "bills"):
        if name not in out:
            continue
        unknown = ~out[name]["product"].isin(products["product"])
        note(name, "product not in products.csv dropped", unknown.sum())
        out[name] = out[name][~unknown].reset_index(drop=True)

    if "bills" in out:
        b = out["bills"]
        bad = ~b["hour"].between(0, 23)
        note("bills", "impossible hour dropped", bad.sum())
        out["bills"] = b[~bad].assign(hour=lambda x: x["hour"].astype(int),
                                      customer=lambda x: x["customer"].fillna("").astype(str).str.strip())

    s = out["sales"].sort_values(["product", "date"], kind="stable").reset_index(drop=True)
    if s.empty:
        raise ValueError("sales.csv has no usable rows after cleaning")
    # absurd prices (3x above or below the usual price) are treated as missing
    usual = s.groupby("product")["unit_price"].transform("median")
    odd = s["unit_price"].notna() & ((s["unit_price"] > 3 * usual) | (s["unit_price"] < usual / 3))
    note("sales", "absurd price replaced by last known price", odd.sum())
    s.loc[odd, "unit_price"] = np.nan
    miss = s["unit_price"].isna()
    note("sales", "missing price filled from last known price", miss.sum() - odd.sum())
    s["unit_price"] = s.groupby("product")["unit_price"].transform(lambda x: x.ffill().bfill())
    s["unit_price"] = s["unit_price"].fillna(s["product"].map(products.set_index("product")["ref_price"]))
    # absurd quantities: more than 8x the product's 95th percentile (festival peaks stay below this)
    cap = (8 * s.groupby("product")["qty"].transform(lambda x: x.quantile(0.95))).clip(lower=20)
    big = s["qty"] > cap
    note("sales", "absurd quantity clipped", big.sum())
    s.loc[big, "qty"] = cap[big].round()
    out["sales"] = s.sort_values(["date", "product"], kind="stable").reset_index(drop=True)
    return out, pd.DataFrame(report)


def as_of(data, date):
    """The files as they looked at the end of `date`. Later rows are removed."""
    date = pd.Timestamp(date)
    d = dict(data)
    for name in ("sales", "stock", "expenses", "bills"):
        if name not in data:
            continue
        d[name] = data[name][data[name]["date"] <= date].reset_index(drop=True)
    p = data["purchases"][data["purchases"]["order_date"] <= date].copy()
    # an order that has not arrived yet: its delivery and payment dates are still unknown
    pending = p["delivery_date"] > date
    p.loc[pending, ["delivery_date", "paid_date"]] = pd.NaT
    d["purchases"] = p.reset_index(drop=True)
    return d


@dataclass
class Panel:
    """Complete day x product tables (rows = days, columns = products)."""
    dates: pd.DatetimeIndex
    products: pd.DataFrame      # indexed by product name
    qty: pd.DataFrame           # units sold, 0 on days with no sale
    price: pd.DataFrame
    stockout: pd.DataFrame      # True when the shelf was empty at closing: demand may be hidden


def build_panel(data):
    products = data["products"].set_index("product")
    names = list(products.index)
    sales = data["sales"]
    dates = pd.date_range(sales["date"].min(), sales["date"].max())
    s = sales.assign(rev=sales["qty"] * sales["unit_price"])
    qty = s.pivot_table(index="date", columns="product", values="qty", aggfunc="sum")
    rev = s.pivot_table(index="date", columns="product", values="rev", aggfunc="sum")
    price = (rev / qty).reindex(index=dates, columns=names).ffill().bfill()
    price = price.fillna(products["ref_price"])
    qty = qty.reindex(index=dates, columns=names).fillna(0.0)
    close = data["stock"].pivot_table(index="date", columns="product", values="closing_stock", aggfunc="last")
    stockout = close.reindex(index=dates, columns=names) == 0
    return Panel(dates, products, qty, price, stockout)


def cash_history(data, opening_cash):
    """Daily closing cash = opening cash + sales - supplier payments - expenses."""
    s, p, e = data["sales"], data["purchases"], data["expenses"]
    days = pd.date_range(s["date"].min(), s["date"].max())
    income = (s["qty"] * s["unit_price"]).groupby(s["date"]).sum().reindex(days, fill_value=0.0)
    paid = (p["qty"] * p["unit_cost"]).groupby(p["paid_date"]).sum().reindex(days, fill_value=0.0)
    costs = e.groupby("date")["amount"].sum().reindex(days, fill_value=0.0)
    return opening_cash + (income - paid - costs).cumsum()
