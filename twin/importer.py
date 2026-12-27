"""Makes sense of CSV files that were not made for this app.

read_table()   finds the encoding, the separator and the heading row, and unfolds wide tables
guess()        works out what kind of file it is and which column means what
convert()      applies that mapping and turns text into real dates and numbers
assemble()     puts all files together and fills what is missing with stated assumptions

It is rule-based: a list of common column names, spelling similarity, and a look at the values.
Every guess can be corrected by the user before anything is built.
"""
import csv
import io
import re
from difflib import SequenceMatcher

import numpy as np
import pandas as pd

OTHER = "Other items"          # small products are added up under this name
MAX_PRODUCTS = 40
MIN_DAYS = 120                 # history needed to build the twin

# kind -> field -> (needed?, type, what it is, other names seen in real files)
FIELDS = {
    "sales": {
        "date": (True, "date", "Day of the sale", ["bill date", "invoice date", "sale date", "sales date", "order date", "txn date", "transaction date", "voucher date", "day", "dt", "timestamp"]),
        "product": (True, "text", "Product name", ["item", "item name", "product name", "particulars", "description", "goods", "sku", "article", "material", "item description"]),
        "qty": (True, "number", "Units sold", ["quantity", "units", "units sold", "qty sold", "sold", "nos", "pcs", "pieces", "sold qty", "sale qty", "total qty", "count"]),
        "unit_price": (False, "number", "Price of one unit", ["price", "rate", "unit price", "selling price", "sale price", "sp", "price per unit", "unit rate", "mrp rate"]),
        "total": (False, "number", "Value of the whole line, used if there is no unit price", ["amount", "total amount", "value", "net amount", "line total", "sale amount", "sales amount", "net total", "revenue", "gross amount", "taxable value", "sales"]),
    },
    "bills": {
        "date": (True, "date", "Day of the bill", ["bill date", "invoice date", "sale date", "order date", "txn date", "transaction date", "day", "timestamp", "date time", "datetime"]),
        "bill_id": (True, "text", "Bill or invoice number", ["bill no", "bill number", "invoice no", "invoice number", "invoice", "receipt no", "order id", "voucher no", "transaction id", "bill"]),
        "hour": (True, "hour", "Time of the bill (14, 14:35 or 2:35 PM)", ["time", "bill time", "invoice time", "sale time", "transaction time"]),
        "customer": (False, "text", "Customer name or number, blank for walk-ins", ["customer name", "client", "buyer", "party", "party name", "customer id", "phone", "mobile", "mobile no", "customer phone"]),
        "product": (True, "text", "Product name", ["item", "item name", "product name", "particulars", "description", "goods", "sku", "article"]),
        "qty": (True, "number", "Units on the bill", ["quantity", "units", "units sold", "nos", "pcs", "pieces", "sold qty", "sale qty"]),
        "unit_price": (False, "number", "Price of one unit", ["price", "rate", "unit price", "selling price", "sale price", "price per unit", "unit rate"]),
        "total": (False, "number", "Value of the whole line", ["amount", "total amount", "value", "net amount", "line total", "sale amount"]),
    },
    "purchases": {
        "order_date": (True, "date", "Day it was ordered", ["date", "purchase date", "po date", "ordered on", "bill date", "invoice date"]),
        "delivery_date": (False, "date", "Day it arrived. Blank: not here yet", ["received date", "delivered on", "receipt date", "grn date", "delivery", "received on", "arrival date"]),
        "paid_date": (False, "date", "Day it was paid. Blank: not paid yet", ["payment date", "paid on", "due date", "payment due"]),
        "product": (True, "text", "Product name", ["item", "item name", "product name", "particulars", "description", "goods", "sku"]),
        "supplier": (False, "text", "Who it was bought from", ["vendor", "supplier name", "vendor name", "party", "party name", "distributor", "wholesaler", "seller"]),
        "qty": (True, "number", "Units bought", ["quantity", "units", "nos", "pcs", "purchase qty", "ordered qty", "qty ordered", "qty received"]),
        "unit_cost": (False, "number", "Cost of one unit", ["cost", "rate", "purchase price", "cost price", "buying price", "price", "purchase rate", "cp", "unit price"]),
        "total": (False, "number", "Cost of the whole line, used if there is no unit cost", ["amount", "total amount", "value", "net amount", "total cost", "purchase amount"]),
    },
    "expenses": {
        "date": (True, "date", "Day it was paid", ["expense date", "payment date", "paid on", "txn date", "day"]),
        "category": (True, "text", "What it was for, such as rent", ["expense", "expense type", "type", "head", "expense head", "particulars", "description", "expense category", "purpose", "name"]),
        "amount": (True, "number", "Rupees paid", ["value", "total", "paid", "cost", "expense amount", "rs", "debit", "amount paid"]),
    },
    "stock": {
        "date": (True, "date", "Day of the count", ["stock date", "as on", "count date", "day"]),
        "product": (True, "text", "Product name", ["item", "item name", "product name", "particulars", "description", "sku"]),
        "closing_stock": (True, "number", "Units left at closing time", ["stock", "closing", "closing qty", "stock qty", "balance", "balance qty", "on hand", "in stock", "available", "quantity", "qty", "current stock"]),
        "expired_units": (False, "number", "Units thrown away that day", ["expired", "waste", "wastage", "damaged", "spoiled", "expired qty"]),
    },
    "products": {
        "product": (True, "text", "Product name", ["item", "item name", "product name", "name", "description", "sku", "particulars"]),
        "category": (False, "text", "Group, such as dairy", ["group", "type", "department", "item group", "product category", "section", "item category"]),
        "cost": (False, "number", "Cost of one unit", ["cost price", "purchase price", "buying price", "cp", "purchase rate", "unit cost"]),
        "mrp": (False, "number", "Printed maximum price. Blank: loose item", ["max retail price", "maximum retail price", "m r p"]),
        "ref_price": (False, "number", "Usual selling price", ["price", "selling price", "sale price", "sp", "rate", "usual price", "unit price"]),
        "shelf_life": (False, "number", "Days it keeps. Blank: does not expire", ["shelf life days", "expiry days", "life", "days to expiry", "best before days"]),
        "supplier": (False, "text", "Who it is bought from", ["vendor", "supplier name", "vendor name", "distributor", "brand"]),
    },
    "peers": {
        "shop": (True, "text", "Name of the nearby shop", ["store", "shop name", "store name", "outlet", "competitor"]),
        "product": (True, "text", "Product name", ["item", "item name", "product name", "description"]),
        "category": (True, "text", "Group, such as dairy", ["group", "type", "department"]),
        "units_per_day": (True, "number", "Units they sell a day", ["daily sales", "units a day", "sales per day", "daily units"]),
        "price": (True, "number", "Their selling price", ["selling price", "rate", "unit price"]),
        "cost": (True, "number", "Cost of one unit", ["cost price", "purchase price"]),
        "mrp": (False, "number", "Printed maximum price", ["max retail price"]),
    },
}
ABOUT = {
    "sales": "What you sold each day", "bills": "Every bill with its time. Can replace the sales file",
    "purchases": "What you bought from suppliers", "expenses": "Rent, wages and other payments", "stock": "What was left at closing time",
    "products": "Your list of products", "peers": "What nearby shops sell",
}
EXAMPLES = {
    "sales": [["2026-12-01", "Milk 500ml", 42, 27, ""], ["2026-12-01", "Bread", 15, 38, ""]],
    "bills": [["2026-12-01", "B1001", "08:15", "Customer 12", "Milk 500ml", 2, 27, ""], ["2026-12-01", "B1001", "08:15", "Customer 12", "Bread", 1, 38, ""]],
    "purchases": [["2026-12-01", "2026-12-03", "2026-12-18", "Biscuits", "FMCG distributor", 100, 8, ""], ["2026-12-02", "2026-12-03", "", "Milk 500ml", "Local dairy", 90, 24, ""]],
    "expenses": [["2026-12-01", "rent", 18000], ["2026-12-05", "wages", 12000]],
    "stock": [["2026-12-01", "Milk 500ml", 12, 0], ["2026-12-01", "Bread", 5, 1]],
    "products": [["Milk 500ml", "dairy", 24, 28, 27, 3, "Local dairy"], ["Onion kg", "produce", 26, "", 38, 25, "Mandi vendor"]],
    "peers": [["Shop A", "Ghee 500ml", "staples", 2.1, 300, 256, 320], ["Shop B", "Ghee 500ml", "staples", 1.6, 305, 256, 320]],
}
HINTS = {"sales": ["sale", "sold"], "bills": ["bill", "invoice", "receipt"], "purchases": ["purchase", "bought", "supplier"],
         "expenses": ["expense", "spend", "cost"], "stock": ["stock", "inventory", "closing"], "products": ["product", "item", "catalog", "price list"],
         "peers": ["peer", "competitor", "nearby"]}


# ------------------------------------------------------------------ reading text as values
def plain(text):
    """'Unit Price (Rs.)' -> 'unit price'"""
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(text))
    text = re.sub(r"\(.*?\)|\[.*?\]", " ", text) or text
    words = re.sub(r"[^a-z0-9]+", " ", text.lower()).split()
    return " ".join(w for w in words if w not in ("rs", "inr")) or " ".join(words)


def key(name):
    """Same key for 'Milk 500ml', 'MILK 500 ml' and 'milk-500ML'."""
    return re.sub(r"[^\w]+", "", str(name).lower())


def numbers(col):
    """'Rs 1,200.50', '₹45/-', '12 pcs' and '(300)' become numbers. Anything else becomes blank."""
    s = col.astype("string").str.strip().str.lower()
    s = s.str.replace(r"₹|\brs\.?|\binr\b|,|/-|\s", "", regex=True)
    s = s.str.replace(r"^\((.+)\)$", r"-\1", regex=True)
    s = s.str.extract(r"^([-+]?(?:\d+\.?\d*|\.\d+))(?:[a-z]{0,6}\.?)$")[0]
    return pd.to_numeric(s, errors="coerce").astype(float)


_SHORT = r"^\s*(\d{1,2})\s*[-/.]\s*(\d{1,2})\s*[-/.]\s*(\d{4}|\d{2})\b"


def date_order(col):
    """'day' or 'month' first, and whether the values prove it. 25/12 can only be day first."""
    parts = col.astype("string").str.extract(_SHORT).dropna()
    if parts.empty:
        return "day", True
    a, b = parts[0].astype(int).gt(12).sum(), parts[1].astype(int).gt(12).sum()
    return ("month" if b > a else "day"), bool(a or b)


def dates(col, order="day"):
    """Reads most ways of writing a date. Unreadable ones become blank. Keeps the time if there is one."""
    text = col.astype("string").str.strip()
    unique = pd.Series(text.dropna().unique(), dtype="string")
    if unique.empty:
        return pd.Series(pd.NaT, index=col.index, dtype="datetime64[ns]")
    out = pd.Series(pd.NaT, index=unique.index, dtype="datetime64[ns]")

    def sensible(d):
        return d.where(d.dt.year.between(1990, 2100)).astype("datetime64[ns]")
    short = unique.str.extract(_SHORT)
    is_short = short[0].notna()
    excel = unique.str.fullmatch(r"[34]\d{4}|5[0-4]\d{3}")                    # Excel stores dates as days since 1900
    compact = unique.str.fullmatch(r"20\d{6}")
    amount = unique.str.fullmatch(r"-?[\d,]*\.?\d*")                         # 1174.5 is a number, not May 1174
    wordy = ~is_short & ~excel & ~compact & ~amount & unique.str.contains(r"\d") & unique.str.contains(r"[-/ .,]")
    if is_short.any():                                         # rebuild as year-month-day, so nothing is guessed per row
        p = short[is_short]
        d, m = (p[0], p[1]) if order == "day" else (p[1], p[0])
        rest = unique[is_short].str.replace(_SHORT, "", regex=True)
        year = p[2].where(p[2].str.len() == 4, "20" + p[2])
        out[is_short] = sensible(pd.to_datetime(year + "-" + m.str.zfill(2) + "-" + d.str.zfill(2) + rest, errors="coerce", format="mixed"))
    if excel.any():
        out[excel] = pd.Timestamp("1899-12-30") + pd.to_timedelta(unique[excel].astype(int), unit="D")
    if compact.any():
        out[compact] = pd.to_datetime(unique[compact], format="%Y%m%d", errors="coerce")
    if wordy.any():
        w = pd.to_datetime(unique[wordy], errors="coerce", format="mixed", utc=True)
        out[wordy] = sensible(w.dt.tz_localize(None))
    return text.map(dict(zip(unique, out))).astype("datetime64[ns]")


def hours(col):
    """14, '14:35' and '2:35 PM' all become 14."""
    text = col.astype("string").str.strip().str.lower()
    p = text.str.extract(r"(\d{1,2})(?::\d{2}){0,2}(?:\.0+)?\s*(am|pm)?$")
    h = pd.to_numeric(p[0], errors="coerce").astype(float)
    half = p[1].fillna("")
    h = h.where(half != "pm", h % 12 + 12).where(half != "am", h % 12)
    return h


# ------------------------------------------------------------------ reading the file
def _aliases():
    return {plain(a) for kind in FIELDS.values() for f, spec in kind.items() for a in (f, *spec[3])}


ALIASES = _aliases()


def read_table(raw):
    """Bytes of a CSV -> table of text, whatever the separator, encoding or title rows above the headings."""
    if raw[:2] == b"PK" or raw[:4] == b"\xd0\xcf\x11\xe0":
        raise ValueError("This is an Excel file. In Excel choose File, Save as, CSV, and upload that.")
    for enc in ("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    lines = [l for l in text.splitlines() if l.strip()]
    if len(lines) < 2:
        raise ValueError("The file is empty or has only one line.")

    def rows_with(sep):
        return [[c.strip() for c in r] for r in csv.reader(io.StringIO(text), delimiter=sep) if any(c.strip() for c in r)]
    # the right separator gives many rows with the same number (above one) of cells
    best, rows = -1, None
    for sep in ",;\t|":
        head = [len(next(csv.reader([l], delimiter=sep))) for l in lines[:60]]
        common = max(set(head), key=head.count)
        score = head.count(common) * (common > 1) + common / 100
        if score > best:
            best, rows = score, rows_with(sep)
    width = max(len(r) for r in rows)
    if width < 2:
        raise ValueError("Only one column was found. Is this really a CSV file?")
    # the heading row is the one with the most familiar names (title lines often come first)
    known = [sum(plain(c) in ALIASES for c in r) for r in rows[:20]]
    top = int(np.argmax(known)) if max(known) else next(i for i, r in enumerate(rows) if sum(map(bool, r)) >= 2)
    names, seen = [], {}
    for i, c in enumerate(rows[top] + [""] * (width - len(rows[top]))):
        c = c or f"Column {i + 1}"
        seen[c] = seen.get(c, 0) + 1
        names.append(c if seen[c] == 1 else f"{c} ({seen[c]})")
    df = pd.DataFrame([r + [""] * (width - len(r)) for r in rows[top + 1:]], columns=names, dtype="string")
    df = df.replace(r"(?i)^(nan|null|none|n/a|na|-)?$", pd.NA, regex=True).dropna(how="all").dropna(axis=1, how="all")
    if df.empty:
        raise ValueError("The file has headings but no rows.")
    return unfold(df.reset_index(drop=True))


def unfold(df):
    """Wide tables (one column per product, or one per day) become long ones: date, product, qty."""
    known = [c for c in df.columns if similarity(c, [a for a in ALIASES]) >= 0.8]
    others = [c for c in df.columns if c not in known]
    date_like = [c for c in others if re.search(r"\d", c) and dates(pd.Series([c]), "day").notna()[0]]
    if len(date_like) >= 7:                                     # one column per day
        ids = [c for c in df.columns if c not in date_like]
        first = next((c for c in ids if numbers(df[c]).isna().mean() > 0.5), None)
        if first:
            return df.melt(id_vars=[first], value_vars=date_like, var_name="date", value_name="qty").rename(columns={first: "product"}).dropna(subset=["qty"])
    day = [c for c in df.columns if dates(df[c]).notna().mean() > 0.8]
    if len(day) == 1 and len(others) >= 3 and len(known) <= 2:  # one column per product
        value = [c for c in others if c not in day and numbers(df[c]).notna().sum() >= 0.9 * df[c].notna().sum()]
        if len(value) >= 3 and not any(plain(c) in ALIASES for c in df.columns if c not in day and c not in value):
            return df.melt(id_vars=day, value_vars=value, var_name="product", value_name="qty").rename(columns={day[0]: "date"}).dropna(subset=["qty"])
    return df


# ------------------------------------------------------------------ guessing the meaning
def similarity(header, names):
    """1 = same words, 0.8 = contains them, about 0.7 = nearly the same spelling."""
    h, best = plain(header), 0.0
    for n in names:
        n = plain(n)
        if h == n or h.replace(" ", "") == n.replace(" ", ""):
            return 1.0
        a, b = set(h.split()), set(n.split())
        if b <= a:
            best = max(best, 0.75 + 0.1 * len(b) / len(a))
        ratio = SequenceMatcher(None, h, n).ratio()
        if len(h) > 3 and ratio > 0.8:
            best = max(best, 0.85 * ratio)
    return best


def _fits(kind_of_value, col):
    """Share of filled cells that can be read as this type."""
    filled = col.dropna().head(400)
    if filled.empty:
        return 0.0
    if kind_of_value == "date":
        return max(dates(filled, o).notna().mean() for o in ("day", "month"))
    if kind_of_value == "number":
        return numbers(filled).notna().mean()
    if kind_of_value == "hour":
        return hours(filled).between(0, 23).mean()
    return 1.0


def match_columns(df, kind):
    """{field: (column, confidence)} for the best one-to-one match."""
    pairs = []
    for f, (_, typ, _, names) in FIELDS[kind].items():
        for c in df.columns:
            s = similarity(c, [f, *names])
            if s and plain(c) == plain(f):
                s = 1.1                                         # our own column name beats an alias
            if s < 0.6 or _fits(typ, df[c]) < 0.6:
                continue
            if f == "product" and re.search(r"\b(id|code|no|number)\b", plain(c)):
                s -= 0.3                                        # prefer a name to a code
            pairs.append((s, f, c))
    found = {}
    for s, f, c in sorted(pairs, key=lambda x: -x[0]):
        if f not in found and c not in {v[0] for v in found.values()}:
            found[f] = (c, min(s, 1.0))
    # nothing matched by name: look at what the columns contain
    free = [c for c in df.columns if c not in {v[0] for v in found.values()}]
    for f, (needed, typ, _, _) in FIELDS[kind].items():
        if not needed or f in found:
            continue
        if typ == "date":
            options = [c for c in free if _fits("date", df[c]) > 0.9]
        elif f == "product":
            options = sorted((c for c in free if _fits("number", df[c]) < 0.2 and _fits("date", df[c]) < 0.2 and 1 < df[c].nunique() < 0.9 * len(df)),
                             key=lambda c: -df[c].nunique())[:1]
        else:
            options = []
        if len(options) == 1:
            found[f] = (options[0], 0.4)
            free.remove(options[0])
    return found


def has_time(df, column):
    """True when a date column also holds the time of day."""
    d = dates(df[column].dropna().head(400))
    return bool((d.dropna() != d.dropna().dt.normalize()).mean() > 0.5) if d.notna().any() else False


def missing_fields(df, kind, columns):
    lost = [f for f, spec in FIELDS[kind].items() if spec[0] and not columns.get(f)]
    if kind == "bills" and "hour" in lost and columns.get("date") and has_time(df, columns["date"]):
        lost.remove("hour")
    return lost


def guess(df, filename=""):
    """(kind, {field: (column, confidence)}) - the kind whose fields explain the columns best."""
    results, name = {}, plain(filename.rsplit(".", 1)[0])
    for kind in FIELDS:
        m = match_columns(df, kind)
        lost = missing_fields(df, kind, {f: c for f, (c, _) in m.items()})
        score = sum(s for _, s in m.values()) - 3 * len(lost) - 0.6 * (len(df.columns) - len(m))
        score += 1.5 * any(h in name for h in HINTS[kind])
        if kind == "products":                                  # a product list has one row per product and no dates
            score -= 3 * any(_fits("date", df[c]) > 0.8 for c in df.columns)
        results[kind] = (score, m)
    best = max(results, key=lambda k: results[k][0])
    return best, results[best][1]


def convert(df, kind, columns, order="day"):
    """Apply a mapping {field: column}. Returns (clean table, list of notes)."""
    lost = missing_fields(df, kind, columns)
    if lost:
        raise ValueError(f"Choose a column for: {', '.join(lost)}")
    out, notes = pd.DataFrame(index=df.index), []
    for f, (needed, typ, _, _) in FIELDS[kind].items():
        c = columns.get(f)
        if not c:
            continue
        col = df[c]
        out[f] = dates(col, order) if typ == "date" else numbers(col) if typ == "number" else hours(col) if typ == "hour" else col.str.strip()
        bad = int((out[f].isna() & col.notna()).sum())
        if bad:
            notes.append(f"{bad} value{'s' * (bad > 1)} in '{c}' could not be read as a {typ}.")
    if kind == "bills" and "hour" not in out:
        out["hour"] = out["date"].dt.hour.astype(float)
    for f, spec in FIELDS[kind].items():
        if f in out and spec[1] == "date":
            out[f] = out[f].dt.normalize()
    # line total -> price of one unit
    price = {"sales": "unit_price", "bills": "unit_price", "purchases": "unit_cost"}.get(kind)
    if "total" in out:
        each = out["total"] / out["qty"].where(out["qty"] != 0)
        out[price] = out[price].fillna(each) if price in out else each
        out = out.drop(columns="total")
    needed = [f for f, spec in FIELDS[kind].items() if spec[0] and f in out]
    bad = out[needed].isna().any(axis=1)
    if "product" in out:                                        # "Total" lines at the bottom of a report
        bad |= out["product"].fillna("").map(key).isin(["total", "grandtotal", "subtotal"])
    if bad.any():
        notes.append(f"{int(bad.sum())} rows left out: a needed value is missing or it is a total line.")
    if bad.all():
        raise ValueError("No usable rows are left. Check the chosen columns and the date order.")
    return out[~bad].reset_index(drop=True), notes


# ------------------------------------------------------------------ putting the files together
def assemble(parts, margin=0.18, monthly_costs=0.0):
    """parts: {kind: [tables from convert()]}. Returns (frames for io.clean, list of assumptions).

    Only sales (or bills) are truly needed. Everything else is estimated when missing, and said so.
    """
    got = {k: pd.concat(v, ignore_index=True) for k, v in parts.items() if v}
    said = []
    if "sales" not in got and "bills" not in got:
        raise ValueError("Sales are needed: a file with a date, a product and a quantity on each row.")
    if "sales" not in got:
        got["sales"] = got["bills"][[c for c in ("date", "product", "qty", "unit_price") if c in got["bills"]]].copy()
        said.append("Daily sales were added up from the bills.")
    # one spelling per product: the one in the product list, else the most common one in sales
    order = [got[k]["product"] for k in ("products", "sales", "purchases", "stock", "bills") if k in got]
    spelling, renamed = {}, 0
    for col in order:
        for n in col.value_counts().index:
            renamed += spelling.setdefault(key(n), n) != n
    for k in ("products", "sales", "purchases", "stock", "bills", "peers"):
        if k in got:
            got[k]["product"] = got[k]["product"].map(lambda n: spelling.get(key(n), n))
    if renamed:
        said.append(f"{renamed} different spellings of product names were joined.")

    info = got["products"].drop_duplicates("product").set_index("product") if "products" in got else pd.DataFrame()
    s = got["sales"]
    if "unit_price" not in s:
        if "ref_price" not in info and "mrp" not in info:
            raise ValueError("No prices found. The sales file needs a unit price or a line total, or the product list needs a price.")
        s["unit_price"] = np.nan
        said.append("Sales have no prices, so the price in the product list is used for every day.")
    listed = info.get("ref_price", pd.Series(dtype=float)).fillna(info.get("mrp", np.nan)) if len(info) else pd.Series(dtype=float)
    s["unit_price"] = s["unit_price"].fillna(s["product"].map(listed))
    s["unit_price"] = s["unit_price"].fillna(s.groupby("product")["unit_price"].transform("median"))
    no_price = s["unit_price"].isna()
    if no_price.any():
        said.append(f"{s.loc[no_price, 'product'].nunique()} products without any price were left out.")
        s = s[~no_price]
    # many lines a day -> one row per product per day. Returns (negative units) are taken off.
    rows = int((s["qty"] != 0).sum())
    s = s.assign(value=s["qty"] * s["unit_price"]).groupby(["date", "product"], as_index=False)[["qty", "value"]].sum()
    s = s[s["qty"] > 0]
    if s.empty:
        raise ValueError("No sales with a quantity above zero were found.")
    s["unit_price"] = s["value"] / s["qty"]
    if len(s) < rows:
        said.append(f"{rows:,} sales lines were added up to {len(s):,} daily totals.")
    span = (s["date"].max() - s["date"].min()).days + 1
    if span < MIN_DAYS:
        raise ValueError(f"The sales cover {span} days. At least {MIN_DAYS} days are needed, and a year or more is better.")

    if span < 365:
        said.append("There is less than a year of sales, so the app cannot know about festivals and seasons it has not seen.")

    # ---- keep the biggest products, add up the rest
    worth = s.groupby("product")["value"].sum().sort_values(ascending=False)
    small = set(worth.index[MAX_PRODUCTS:]) if len(worth) > MAX_PRODUCTS + 1 else set()
    if small:
        said.append(f"The {MAX_PRODUCTS} products with the highest sales are kept. The other {len(small)} are added up as '{OTHER}' "
                    f"({worth[list(small)].sum() / worth.sum():.0%} of sales).")
    s["product"] = s["product"].where(~s["product"].isin(small), OTHER)
    s = s.groupby(["date", "product"], as_index=False)[["qty", "value"]].sum()
    s["unit_price"] = s["value"] / s["qty"]
    sales = s[["date", "product", "qty", "unit_price"]]
    names = list(sales["product"].unique())

    def keep(t):
        """Same grouping for another table. Products that never sold are dropped."""
        t = t.assign(product=t["product"].where(~t["product"].isin(small), OTHER))
        return t[t["product"].isin(names)].reset_index(drop=True)

    # ---- purchases
    last, buys = sales["date"].max(), None
    if "purchases" in got:
        buys = keep(got["purchases"])
        buys = buys[(buys["qty"] > 0) & (buys["order_date"] <= last)].reset_index(drop=True)
        if buys.empty:
            said.append("No purchase matches a sold product, so the purchase file is not used.")
            buys = None
    median_price = sales.groupby("product")["unit_price"].median()
    usual_cost = buys.groupby("product")["unit_cost"].median() if buys is not None and "unit_cost" in buys else pd.Series(dtype=float)

    # ---- products
    p = pd.DataFrame(index=pd.Index(names, name="product"))
    for c in ("category", "cost", "mrp", "ref_price", "shelf_life", "supplier"):
        p[c] = info[c].reindex(names) if c in info else (None if c in ("category", "supplier") else np.nan)
    p["ref_price"] = p["ref_price"].fillna(median_price)
    p["cost"] = p["cost"].fillna(usual_cost.reindex(names))
    unknown = p["cost"].isna()
    if unknown.any():
        p.loc[unknown, "cost"] = p.loc[unknown, "ref_price"] * (1 - margin)
        said.append(f"Cost is unknown for {int(unknown.sum())} products, so a margin of {margin:.0%} is assumed.")
    # without a known MRP, never suggest going above the highest price already charged
    top = sales.groupby("product")["unit_price"].quantile(0.99)
    if "mrp" not in info:
        p["mrp"] = np.maximum(top, p["ref_price"])
        said.append("No MRP was given, so the highest price already charged is used as the ceiling.")
    else:
        unlisted = ~p.index.isin(info.index)
        p.loc[unlisted, "mrp"] = top.reindex(p.index)[unlisted]
    if "category" not in info:
        said.append("No categories were given, so all products are treated as one group.")
    p["category"] = p["category"].fillna("general").str.strip().str.lower()
    if "shelf_life" not in info:
        said.append("No shelf life was given, so no product expires in the simulation and waste shows as zero.")
    if buys is not None and "supplier" in buys:
        p["supplier"] = p["supplier"].fillna(buys.dropna(subset=["supplier"]).groupby("product")["supplier"].agg(lambda x: x.mode()[0]).reindex(names))
    p["supplier"] = p["supplier"].fillna("Unknown")

    if buys is None:
        # No purchases: assume every product is bought once a week, or more often if it spoils, and paid at once. The buying days are
        # spread over the week, because one big buying day would make cash swing and cause false warnings.
        said.append("No purchases were given. The twin assumes each product is bought once a week (more often if it spoils sooner), on different days, and paid on delivery, "
                    "so cash dips, supplier and reorder results are only rough.")
        wide = sales.pivot(index="date", columns="product", values="qty").reindex(pd.date_range(sales["date"].min(), last)).fillna(0)
        parts_ = []
        for j, name in enumerate(wide.sum().mul(p["ref_price"]).sort_values(ascending=False).index):
            q, life = wide[name], p["shelf_life"][name]
            gap = 7 if np.isnan(life) else int(np.clip(life - 1, 1, 7))          # days between two orders
            first = j % gap
            week = np.where(np.arange(len(q)) < first, 0, (np.arange(len(q)) - first) // gap + 1)
            need = q.groupby(week).sum()
            if (week == week[-1]).sum() < gap:                  # the last week is not finished: buy for a usual one
                need.iloc[-1] = max(need.iloc[-1], need.iloc[-5:-1].mean())
            start = q.groupby(week).apply(lambda x: x.index[0])
            parts_.append(pd.DataFrame({"order_date": start - pd.Timedelta(days=1), "product": name, "qty": need.round()}))
        buys = pd.concat(parts_, ignore_index=True)
        buys = buys[buys["qty"] > 0].assign(delivery_date=lambda t: t["order_date"] + pd.Timedelta(days=1),
                                            paid_date=lambda t: t["order_date"] + pd.Timedelta(days=1))
        buys["supplier"], buys["unit_cost"] = buys["product"].map(p["supplier"]), buys["product"].map(p["cost"])
    else:
        if "unit_cost" not in buys:
            buys["unit_cost"] = np.nan
        buys["unit_cost"] = buys["unit_cost"].fillna(buys["product"].map(p["cost"]))
        if "supplier" not in buys:
            buys["supplier"] = None
        buys["supplier"] = buys["supplier"].fillna(buys["product"].map(p["supplier"]))
        buys = _fill_dates(buys, last, said)

    # ---- stock
    if "stock" in got and len(keep(got["stock"])):
        st = keep(got["stock"])
        if "expired_units" not in st:
            st["expired_units"] = 0.0
        stock = st.groupby(["date", "product"], as_index=False)[["closing_stock", "expired_units"]].sum()
    else:
        said.append("No stock counts were given, so stock is worked out from purchases minus sales. Count your shelves for a better answer.")
        days = pd.date_range(sales["date"].min(), last)
        out = sales.pivot(index="date", columns="product", values="qty").reindex(index=days, columns=names).fillna(0)
        come = buys.pivot_table(index="delivery_date", columns="product", values="qty", aggfunc="sum").reindex(index=days, columns=names).fillna(0)
        big = 2 * buys.groupby("product")["qty"].quantile(0.9)
        left = pd.DataFrame({n: _shelf(come[n].to_numpy(), out[n].to_numpy(), p["shelf_life"][n], big.get(n, 0.0)) for n in names}, index=days)
        left = (left.rename_axis(columns="product") + 1).round()     # +1: not known to have run out
        stock = left.rename_axis("date").reset_index().melt("date", var_name="product", value_name="closing_stock").assign(expired_units=0.0)

    # ---- expenses
    if "expenses" in got:
        costs = got["expenses"].assign(category=lambda t: t["category"].str.lower())
    else:
        first = pd.date_range(sales["date"].min(), last, freq="MS")
        costs = pd.DataFrame({"date": first, "category": "fixed costs", "amount": float(monthly_costs)})
        said.append(f"No expenses were given. Fixed costs of Rs {monthly_costs:,.0f} on the 1st of each month are used."
                    + ("" if monthly_costs else " Cash will look far too good until you enter rent, wages and other costs."))

    order = ["order_date", "delivery_date", "paid_date", "product", "supplier", "qty", "unit_cost"]
    frames = dict(sales=sales, purchases=buys[order], expenses=costs, stock=stock, products=p.reset_index())
    if "bills" in got:
        b = keep(got["bills"])
        for c, v in (("customer", ""), ("unit_price", np.nan)):
            if c not in b:
                b[c] = v
        b["unit_price"] = b["unit_price"].fillna(b["product"].map(p["ref_price"]))
        b["bill_id"] = b["date"].dt.strftime("%y%m%d-") + b["bill_id"].astype(str)     # some shops restart numbering every day
        same = ["bill_id", "date", "hour", "customer", "product"]
        b["customer"] = b["customer"].fillna("")
        b["value"] = b["qty"] * b["unit_price"]
        b = b.groupby(same, as_index=False)[["qty", "value"]].sum()
        b = b[b["qty"] > 0]
        frames["bills"] = b.assign(unit_price=b["value"] / b["qty"]).drop(columns="value")
    if "peers" in got:
        frames["peers"] = got["peers"].assign(mrp=got["peers"].get("mrp", np.nan))
    return frames, said


def _shelf(come, out, life, most):
    """Stock at closing time when nobody counted it: deliveries minus sales, oldest batch sold first.
    Batches past their shelf life are thrown away. Never more than `most`, so small errors cannot pile up."""
    batches, left = [], np.zeros(len(come))                    # batches: [day it arrived, units]
    for d in range(len(come)):
        batches = [b for b in batches if np.isnan(life) or d - b[0] < life]
        if come[d] > 0:
            batches.append([d, come[d]])
        sell = out[d] + max(0.0, sum(b[1] for b in batches) - out[d] - most)
        while batches and sell > 0:
            take = min(sell, batches[0][1])
            batches[0][1] -= take
            sell -= take
            if batches[0][1] <= 0:
                batches.pop(0)
        left[d] = sum(b[1] for b in batches)
    return left


def _fill_dates(b, last, said):
    """Blank delivery = not here yet if ordered recently. Blank payment = not paid yet."""
    day = pd.Timedelta(days=1)
    for c in ("delivery_date", "paid_date"):
        if c not in b:
            b[c] = pd.NaT
    known = (b["delivery_date"] - b["order_date"]).dt.days
    lead = int(np.nan_to_num(known.median(), nan=1)) if known.notna().any() else 1
    if known.isna().all():
        said.append("Purchases have no delivery dates, so goods are assumed to arrive the day after ordering.")
    blank = b["delivery_date"].isna()
    expected = b["order_date"] + max(lead, 1) * day
    waiting = blank & known.notna().any() & ((last - b["order_date"]).dt.days <= 14)
    b.loc[blank, "delivery_date"] = expected.where(~waiting, expected.clip(lower=last + day))
    credit = (b["paid_date"] - b["delivery_date"]).dt.days
    blank = b["paid_date"].isna()
    if credit.isna().all():
        said.append("Purchases have no payment dates, so they are assumed to be paid on delivery.")
        b.loc[blank, "paid_date"] = b["delivery_date"]
    elif blank.any():
        said.append(f"{int(blank.sum())} purchases have no payment date and are treated as unpaid bills.")
        due = b["delivery_date"] + max(int(credit.median()), 0) * day
        b.loc[blank, "paid_date"] = due.clip(lower=last + day)
    return b


def template(kind):
    """A small example file with the right headings."""
    return pd.DataFrame(EXAMPLES[kind], columns=list(FIELDS[kind])).to_csv(index=False)


def guide(kind):
    """Table for the help section, made from the same list the importer uses."""
    return pd.DataFrame([dict(column=f, needed="Yes" if spec[0] else "Helpful", meaning=spec[2], also=", ".join(spec[3][:5]))
                         for f, spec in FIELDS[kind].items()])
