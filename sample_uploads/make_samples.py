"""Makes the practice files in this folder. Run: python sample_uploads/make_samples.py
All shops, customers and numbers are made up."""
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
END = pd.Timestamp("2026-12-26")


def make_shop(items, days, seed, weekend=1.2, busy_months=()):
    """items: (name, category, cost, price, mrp, units a day, shelf life, supplier). Returns daily sales, purchases, stock."""
    rng = np.random.default_rng(seed)
    dates = pd.date_range(END - pd.Timedelta(days=days - 1), END)
    sales, buys, stock = [], [], []
    for name, cat, cost, price, mrp, rate, life, sup in items:
        fresh = life is not None and life <= 7
        low, full = (1.3, 3.0) if fresh else (4, 11)
        have, coming, batches = 0, {}, [[0, int(rate * full)]]
        credit = {"credit": 14}.get(sup.split("-")[-1], 0)
        for d, day in enumerate(dates):
            if d in coming:
                batches.append([d, coming.pop(d)])
            batches = [b for b in batches if life is None or d - b[0] < life]
            want = rng.poisson(rate * (weekend if day.day_of_week >= 5 else 1) * (1.5 if day.month in busy_months else 1) * rng.lognormal(0, 0.15))
            p = price if rng.random() > 0.08 else round(price * 0.92 * 2) / 2      # an offer now and then
            sold = 0
            while batches and sold < want:
                take = min(want - sold, batches[0][1])
                sold += take
                batches[0][1] -= take
                if batches[0][1] == 0:
                    batches.pop(0)
            have = sum(b[1] for b in batches)
            if sold:
                sales.append((day, name, sold, p))
            stock.append((day, name, have, 0))
            daily = life is not None and life <= 2              # made or bought fresh every day
            if daily or (have + sum(coming.values()) <= rate * low and rng.random() > 0.15):
                n = int(np.ceil(rate * (1.35 * weekend if (day.day_of_week + 1) % 7 >= 5 else 1.35))) if daily else int(np.ceil(rate * full - have))
                lead = 1 if fresh else int(rng.choice([1, 2, 2, 3, 4]))
                coming[d + lead] = coming.get(d + lead, 0) + n
                came = day + pd.Timedelta(days=lead)
                buys.append((day, came, came + pd.Timedelta(days=credit), name, sup.split("-")[0], n, round(cost * rng.normal(1, 0.02), 2)))
    return (pd.DataFrame(sales, columns=["date", "product", "qty", "unit_price"]).sort_values("date", kind="stable"),
            pd.DataFrame(buys, columns=["order_date", "delivery_date", "paid_date", "product", "supplier", "qty", "unit_cost"]).sort_values("order_date", kind="stable"),
            pd.DataFrame(stock, columns=["date", "product", "closing_stock", "expired_units"]).sort_values("date", kind="stable"))


def monthly(days, costs):
    first = END - pd.Timedelta(days=days - 1)
    rows = [(d.replace(day=on), name, amount) for d in pd.date_range(first.replace(day=1), END, freq="MS") for name, amount, on in costs]
    return pd.DataFrame([r for r in rows if first <= r[0] <= END], columns=["date", "category", "amount"]).sort_values("date", kind="stable")


def split_into_bills(sales, seed, hours):
    """Share each day's units among numbered bills with a time and, sometimes, a customer."""
    rng, rows, bill = np.random.default_rng(seed), [], 5000
    regular = [f"Customer {i:03d}" for i in range(1, 61)]
    for day, g in sales.groupby("date"):
        n = max(1, int(g["qty"].sum() / 2.5))
        hour = np.sort(rng.choice(list(hours), n, p=np.array(list(hours.values())) / sum(hours.values())))
        minute, who = rng.integers(0, 60, n), [regular[rng.integers(60)] if rng.random() < 0.5 else "" for _ in range(n)]
        for r in g.itertuples():
            for b, q in zip(*np.unique(rng.integers(0, n, r.qty), return_counts=True)):
                rows.append((bill + b, day, hour[b], minute[b], who[b], r.product, q, r.unit_price))
        bill += n
    return pd.DataFrame(rows, columns=["bill", "date", "hour", "minute", "customer", "product", "qty", "price"]).sort_values("bill", kind="stable")


def put(folder, name, text, encoding="utf-8"):
    os.makedirs(os.path.join(HERE, folder), exist_ok=True)
    with open(os.path.join(HERE, folder, name), "w", encoding=encoding, newline="") as f:
        f.write(text if isinstance(text, str) else text.to_csv(index=False))


BAKERY = [("Butter croissant", "bakery", 22, 40, 45, 18, 2, "Own kitchen"), ("Brown bread", "bakery", 30, 45, 50, 14, 4, "Own kitchen"),
          ("Veg puff", "bakery", 9, 18, 20, 40, 1, "Own kitchen"), ("Egg puff", "bakery", 11, 22, 25, 30, 1, "Own kitchen"),
          ("Chocolate cake slice", "bakery", 35, 65, 70, 12, 3, "Own kitchen"), ("Butter cookies 200g", "snacks", 55, 90, 100, 8, 60, "Own kitchen"),
          ("Rusk packet", "snacks", 28, 42, 45, 9, 90, "Metro-credit"), ("Cold coffee", "beverages", 25, 45, 50, 15, 5, "Metro-credit"),
          ("Masala chai", "beverages", 5, 12, 15, 60, 1, "Own kitchen"), ("Birthday cake 500g", "festival", 210, 380, 400, 2.5, 3, "Own kitchen")]
STATIONERY = [("Classmate notebook 200pg", "paper", 42, 58, 60, 16, None, "Paperline-credit"), ("Ball pen blue", "pens", 6, 10, 10, 45, None, "Penworld"),
              ("Gel pen black", "pens", 12, 20, 20, 22, None, "Penworld"), ("Pencil box", "school", 65, 99, 110, 3, None, "Penworld"),
              ("A4 paper ream", "paper", 215, 270, 290, 4, None, "Paperline-credit"), ("Geometry set", "school", 85, 125, 140, 2.5, None, "Penworld"),
              ("Eraser", "school", 3, 5, 5, 25, None, "Penworld"), ("Sketch pens 12", "school", 32, 48, 50, 5, None, "Penworld"),
              ("Glue stick", "school", 17, 25, 25, 8, None, "Penworld"), ("Chart paper", "paper", 6, 10, 12, 14, None, "Paperline-credit"),
              ("Stapler", "office", 58, 85, 95, 1.5, None, "Penworld"), ("Lunch box", "school", 130, 190, 210, 1.5, None, "Penworld")]


def pet_items():
    rng, out = np.random.default_rng(5), []
    animals, kinds = ["Dog", "Cat", "Bird", "Fish", "Rabbit"], [("food 1kg", 180, 5), ("food 3kg", 480, 2), ("treats", 70, 6), ("shampoo", 150, 1.2), ("toy", 90, 2),
                                                                ("bowl", 110, 0.8), ("bed", 520, 0.3), ("vitamins", 210, 0.9), ("brush", 95, 0.7), ("carrier", 700, 0.2), ("litter 5kg", 260, 1.5)]
    for a, scale in zip(animals, (1.6, 1.2, 0.6, 0.7, 0.4)):
        for k, cost, rate in kinds:
            c = round(cost * rng.uniform(0.8, 1.2))
            out.append((f"{a} {k}", k.split()[0], c, round(c * 1.3), round(c * 1.42), rate * scale, None, rng.choice(["Pawmart-credit", "Furry Co", "Aquaworld"])))
    return out


def main():
    # 1. everything given, tidy, a different kirana from the demo
    from twin.data_gen import generate
    f = generate(2024, None, verbose=False, shoppers=True)
    for n in ("sales", "purchases", "expenses", "stock", "products", "bills", "peers"):
        put("1_kirana_all_files", f"{n}.csv", f[n])

    # 2. bakery: one wide sales table without prices, and a price list
    s, _, _ = make_shop(BAKERY, 420, 11, weekend=1.4, busy_months=(12,))
    wide = s.pivot(index="date", columns="product", values="qty").fillna(0).astype(int)[[i[0] for i in BAKERY]]
    wide.index = wide.index.strftime("%d-%b-%Y")
    put("2_bakery_wide_table", "daily sheet.csv", wide.rename_axis("Date").to_csv())
    put("2_bakery_wide_table", "price list.csv", pd.DataFrame([dict(zip(["Item", "Group", "Cost Price", "Selling Price", "MRP", "Shelf Life (days)"], (i[0], i[1], i[2], i[3], i[4], i[6]))) for i in BAKERY]))
    put("2_bakery_wide_table", "kharcha.csv", monthly(420, [("Rent", 22000, 2), ("Baker salary", 24000, 5), ("Gas and power", 9000, 12), ("Taken home", 25000, 20)])
        .assign(date=lambda t: t["date"].dt.strftime("%d/%m/%Y")).set_axis(["Paid On", "Head", "Amount Paid"], axis=1).to_csv(index=False, sep=";"))

    # 3. stationery: a messy billing report with title lines, rupee signs, AM/PM and a total row
    s, _, _ = make_shop(STATIONERY, 300, 12, weekend=0.7, busy_months=(6, 7))
    b = split_into_bills(s, 12, {9: 2, 10: 3, 11: 3, 12: 2, 13: 1, 14: 1, 15: 3, 16: 6, 17: 7, 18: 5, 19: 3, 20: 1})
    t = pd.DataFrame({"Sl No": range(1, len(b) + 1), "Invoice No": ["INV/" + str(x) for x in b["bill"]], "Invoice Date": b["date"].dt.strftime("%d-%m-%Y"),
                      "Time": [f"{(h - 1) % 12 + 1}:{m:02d} {'AM' if h < 12 else 'PM'}" for h, m in zip(b["hour"], b["minute"])], "Party Name": b["customer"],
                      "Item Name": [p.upper() if i % 3 == 0 else p for i, p in enumerate(b["product"])], "Qty": [f"{q} pcs" for q in b["qty"]],
                      "Rate": [f"₹{p:,.2f}" for p in b["price"]], "Amount": [f"₹{p * q:,.2f}" for p, q in zip(b["price"], b["qty"])]})
    total = f",,,,,Total,,,\"₹{(b['price'] * b['qty']).sum():,.2f}\"\n"
    put("3_stationery_billing_report", "Sale Report.csv", "Vidya Stationers (made-up shop)\nSale Report\n\n" + t.to_csv(index=False, lineterminator="\n") + total)

    # 4. pet shop: 55 products, tabs, month-first dates, returns, unpaid purchases, no stock counts
    items = pet_items()
    s, p, _ = make_shop(items, 365, 13)
    back = s.sample(40, random_state=1).assign(qty=-1)
    s = pd.concat([s, back]).sort_values("date", kind="stable")
    put("4_pet_shop_many_products", "txn_export.txt", pd.DataFrame({"Transaction Date": s["date"].dt.strftime("%m/%d/%Y"), "SKU": s["product"], "Units Sold": s["qty"],
        "Line Total": (s["qty"] * s["unit_price"]).round(2), "Store": "Main"}).to_csv(index=False, sep="\t"), "utf-16")
    late, unpaid = p["delivery_date"] > END, p["paid_date"] > END
    d = lambda c, hide: p[c].dt.strftime("%m/%d/%Y").mask(hide, "") if hide is not None else p[c].dt.strftime("%m/%d/%Y")
    put("4_pet_shop_many_products", "vendor_orders.csv", pd.DataFrame({"PO Date": d("order_date", None), "Received Date": d("delivery_date", late), "Payment Date": d("paid_date", unpaid),
        "Vendor": p["supplier"], "Item": p["product"], "Ordered Qty": p["qty"], "Purchase Price": p["unit_cost"]}))
    put("4_pet_shop_many_products", "costs.csv", monthly(365, [("rent", 30000, 1), ("staff", 28000, 4), ("electricity", 6000, 14), ("family", 80000, 6)])
        .assign(date=lambda t: t["date"].dt.strftime("%m/%d/%Y")).set_axis(["Expense Date", "Expense Type", "Value"], axis=1))

    # 5. files that should NOT go through smoothly
    s, _, _ = make_shop(BAKERY, 60, 14)
    put("5_problem_files", "only_60_days.csv", s)
    s, _, _ = make_shop(STATIONERY[:8], 200, 15)
    put("5_problem_files", "strange_headings.csv", pd.DataFrame({"kab": s["date"].dt.strftime("%d.%m.%Y"), "kya": s["product"], "kitna": s["qty"], "paisa": s["unit_price"]}))
    put("5_problem_files", "no_quantity.csv", pd.DataFrame({"Date": s["date"].dt.date, "Item": s["product"], "Remarks": "ok"}))
    put("5_problem_files", "not_shop_data.csv", "city,population,river\nMysuru,920550,Kaveri\nPune,3124458,Mula\nKochi,677381,Periyar\n")
    with open(os.path.join(HERE, "5_problem_files", "really_an_excel_file.csv"), "wb") as f:
        f.write(b"PK\x03\x04 stand-in for an Excel file with the wrong ending")


if __name__ == "__main__":
    main()
