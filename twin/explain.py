"""Plain-language explanations, filled in from model outputs (templates, no language model)."""
import numpy as np
import pandas as pd

from .config import FESTIVAL_BULK, FESTIVALS
from .features import make_rows


def rupees(x):
    """Indian digit grouping: 123456 -> Rs 1,23,456."""
    n = f"{abs(round(float(x))):d}"
    if len(n) > 3:
        head, tail = n[:-3], n[-3:]
        parts = []
        while head:
            parts.insert(0, head[-2:])
            head = head[:-2]
        n = ",".join(parts) + "," + tail
    return ("-" if round(float(x)) < 0 else "") + "Rs " + n


def risk_word(p):
    return "very likely" if p >= 0.8 else "likely" if p >= 0.5 else "possible" if p >= 0.2 else "unlikely"


def next_festival(date):
    ahead = [(pd.Timestamp(f[1]), f[0]) for f in FESTIVALS if pd.Timestamp(f[1]) >= date]
    return min(ahead) if ahead else (None, None)


def crunch_reason(twin, result, summary):
    """Why cash gets tight: compare money in and money out up to the danger day."""
    p, day = summary["crunch_probability"], summary["first_day"]
    if day is None or p < 0.05:
        return (f"Cash is unlikely to run out in the next {result['days']} days. "
                f"The lowest typical level is {rupees(summary['lowest_p50'])} around {summary['lowest_day']:%d %b}.")
    k = int((day - twin["today"]).days)
    bills, fixed = result["supplier_payments"][:, :k].mean(0).sum(), result["fixed"][:k].sum()
    income = result["revenue"][:, :k].mean(0).sum()
    text = (f"It is {risk_word(p)} that cash drops below zero ({p:.0%} chance in the next {result['days']} days), "
            f"most likely starting around {day:%d %b}. Until then about {rupees(income)} comes in from sales, but "
            f"{rupees(bills)} of supplier bills and {rupees(fixed)} of fixed costs fall due")
    items = twin["fixed_items"][twin["fixed_items"]["date"] <= day]
    if len(items):
        top = items.loc[items["amount"].idxmax()]
        text += f" (the largest is {top['category'].replace('_', ' ')}, {rupees(top['amount'])} on {top['date']:%d %b})"
    text += "."
    f, best, name = twin["forecast"], 0, None               # which festival near that day needs the most stock?
    for fname, fdate, win, _ in FESTIVALS:
        stop = (pd.Timestamp(fdate) - twin["today"]).days
        if 0 < stop <= k + 14 and stop > k - 14:
            extra = (f["mean"] - f["mean"] / f["lift"])[max(0, stop - win - 1): stop]
            value = (extra * twin["cost"].to_numpy()).sum() * FESTIVAL_BULK
            if value > best:
                best, name = value, fname
    if best > 1000:
        text += f" About {rupees(best)} goes into extra {name} stock, bought before the {name} sales arrive."
    return text


def _driver_words(feature, row):
    d = int(row["days_to_festival"])
    if feature == "festival_window":
        return "festival period" if row["festival_window"] else "no festival around"
    if feature == "days_to_festival":
        return ("festival today" if d == 0 else f"festival in {d} day{'s' if d > 1 else ''}") if d <= 14 else "no festival soon"
    if feature == "dow":
        name = pd.Timestamp(row["date"]).day_name()
        return f"{name} (weekend)" if row["dow"] >= 5 else name
    return {
        "festival_seen": "past festival pattern", "price_ratio": "price level", "promo": "promotion",
        "day_of_month": "time of the month", "month": "season", "avg7": "sales in the last 7 days",
        "avg14": "sales in the last 14 days", "weekday_avg": "usual sales on this weekday",
        "weekday_last": "same weekday last week", "log_level": "size of usual sales", "horizon": "how far ahead we look",
        "product": "habits of this product", "category": "habits of this category"}.get(feature, feature)


def forecast_drivers(twin, product, days_ahead, top=3):
    """Top reasons behind one day's forecast, in units. Returns (list of (words, units), normal level)."""
    rows = make_rows(twin["hist"], [len(twin["hist"].dates) - 1], [days_ahead], twin["sim_price"])
    row = rows[rows["product"] == product]
    c = twin["model"].contributions(row).iloc[0]
    r = row.iloc[0]
    c = c.drop("lift")
    items = [(_driver_words(k, r), float(v)) for k, v in c.items()]
    if r["lift"] > 1:                                     # the festival scaling is part of the forecast too
        items.append((f"rise seen at this festival before (x{r['lift']:.1f})", float(r["level"] * (r["lift"] - 1))))
    items.sort(key=lambda x: -abs(x[1]))
    items = [i for i in items if abs(i[1]) >= 0.05]        # leave out drivers too small to matter
    return items[:top], float(r["level"])


def price_reason(r):
    """Why this price, and which limit stopped it."""
    move = r["recommended"] - r["current"]
    if r["clearing"]:
        start = "Slow stock and cash is tight, so it is priced to bring in cash. "
    elif r["current"] > r["highest_allowed"] + 1e-6:
        return f"The price is above the allowed maximum ({r['limit'] or 'cap'}), so it must come down."
    elif r["units_now"] <= 0:
        return "Out of stock now, so keep the price until the next delivery."
    elif abs(move) < 1e-6:
        start = "Keep the price. "
    elif r["short_stock"] and move > 0:
        start = "Stock is short before the next delivery, so a slightly higher price loses few sales. "
    elif move > 0:
        start = f"Raising it 1% loses about {abs(r['elasticity']):.1f}% of sales, but each sale earns more, so profit rises. "
    else:
        start = f"Cutting it 1% wins about {abs(r['elasticity']):.1f}% more sales, so profit rises. "
    why = {"MRP": "Stopped at the MRP.", "essential: no increase": "Essential item, so it is never raised.",
           "10% step limit": "Stopped at the 10% change limit.", "margin floor": "Stopped at the minimum margin.",
           "1.3x reference cap": "Stopped at the 1.3x cap for loose items."}
    return (start + why.get(r["limit"], "")).strip()


def alerts(twin, summary, waste, report, suppliers):
    """The most useful warnings, worst first."""
    out = []
    p = summary["crunch_probability"]
    if p >= 0.2:
        out.append((0.5 + p / 2, "Cash", f"{p:.0%} chance of running out of cash, most likely around {summary['first_day']:%d %b}. "
                               f"A buffer of {rupees(summary['needed_buffer'])} would cover 9 in 10 futures."))
    fdate, name = next_festival(twin["today"] + pd.Timedelta(days=1))
    if fdate is not None and (fdate - twin["today"]).days <= 30:
        out.append((0.6, "Festival", f"{name} is {'tomorrow' if (fdate - twin['today']).days == 1 else 'in ' + str((fdate - twin['today']).days) + ' days'}. See the buying plan on the Stock page."))
    dead = report[report["status"] == "dead"]
    if len(dead):
        out.append((0.5, "Dead stock", f"{', '.join(dead.index[:3])}: {rupees(dead['stock_value'].sum())} stuck in stock that barely sells."))
    if len(waste) and waste["value"].sum() > 100:
        w = waste.iloc[0]
        out.append((0.4, "Waste", f"About {rupees(waste['value'].sum())} of fresh stock may expire this week, mostly {w['product']}."))
    if len(suppliers):
        worst = suppliers["reliability"].idxmin()
        if suppliers["late_share"][worst] >= 0.1:
            out.append((0.2, "Supplier", f"Supplier {worst} is late on {suppliers['late_share'][worst]:.0%} of orders. Order from them earlier."))
    return [(kind, text) for _, kind, text in sorted(out, key=lambda x: -x[0])]
