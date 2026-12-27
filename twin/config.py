"""Shop configuration: products, suppliers, festivals, expenses.

Everything here describes the *synthetic* kirana store. Festival dates are
approximate (lunar calendar) and can be edited freely.
"""
from datetime import date

START = date(2024, 1, 1)
END = date(2025, 12, 31)

# name, category, unit cost, MRP (None = loose item, market priced), reference price,
# base units/day, TRUE price elasticity, shelf life in days (None = long), supplier
_P = [
    ("Rice 5kg", "staples", 280, 340, 325, 4.0, -0.8, None, "S1"),
    ("Atta 5kg", "staples", 215, 260, 250, 5.0, -0.7, None, "S1"),
    ("Toor dal 1kg", "staples", 140, 175, 165, 6.0, -0.9, None, "S1"),
    ("Sugar 1kg", "staples", 40, 50, 47, 8.0, -0.6, None, "S1"),
    ("Sunflower oil 1L", "staples", 118, 150, 140, 7.0, -1.0, None, "S1"),
    ("Biscuits", "snacks", 8, 10, 9.5, 30.0, -1.3, None, "S2"),
    ("Chips", "snacks", 16, 20, 19, 22.0, -1.5, None, "S2"),
    ("Instant noodles", "snacks", 12, 15, 14, 20.0, -1.2, None, "S2"),
    ("Chocolate bar", "snacks", 38, 50, 47, 10.0, -1.6, None, "S2"),
    ("Soap", "care", 32, 42, 40, 9.0, -0.9, None, "S2"),
    ("Toothpaste", "care", 70, 95, 90, 5.0, -0.9, None, "S2"),
    ("Shampoo bottle", "care", 150, 200, 190, 2.5, -1.1, None, "S2"),
    ("Cold drink 750ml", "beverages", 30, 40, 38, 14.0, -1.7, None, "S3"),
    ("Fruit juice 1L", "beverages", 80, 110, 105, 5.0, -1.4, 120, "S3"),
    ("Tea powder 250g", "beverages", 110, 140, 132, 4.0, -0.8, None, "S3"),
    ("Milk 500ml", "dairy", 24, 28, 27, 45.0, -0.3, 3, "S4"),
    ("Curd 400g", "dairy", 28, 35, 33, 14.0, -0.6, 6, "S4"),
    ("Paneer 200g", "dairy", 70, 90, 85, 5.0, -1.0, 7, "S4"),
    ("Bread", "dairy", 32, 40, 38, 16.0, -0.5, 4, "S4"),
    ("Eggs tray", "dairy", 150, 195, 185, 3.0, -0.8, 12, "S4"),
    ("Tomato kg", "produce", 22, None, 36, 9.0, -1.2, 6, "S5"),
    ("Onion kg", "produce", 26, None, 38, 10.0, -0.9, 25, "S5"),
    ("Potato kg", "produce", 22, None, 32, 10.0, -0.8, 30, "S5"),
    ("Sweets box 250g", "festival", 110, 170, 160, 2.0, -1.3, 15, "S6"),
    ("Dry fruits pack", "festival", 190, 280, 265, 1.2, -1.1, None, "S6"),
]
PRODUCTS = [dict(zip(
    ["name", "category", "cost", "mrp", "ref_price", "base_demand", "elasticity", "shelf_life", "supplier"], r))
    for r in _P]

# lead time (days) mean/sd, probability of an extra delay of 1-3 days, credit days
SUPPLIERS = {
    "S1": dict(name="Wholesale grains", lead_mean=2.0, lead_sd=0.6, delay_p=0.10, credit_days=7),
    "S2": dict(name="FMCG distributor", lead_mean=3.0, lead_sd=0.8, delay_p=0.22, credit_days=15),
    "S3": dict(name="Beverage dealer", lead_mean=2.0, lead_sd=0.5, delay_p=0.15, credit_days=0),
    "S4": dict(name="Local dairy", lead_mean=1.0, lead_sd=0.0, delay_p=0.05, credit_days=0),
    "S5": dict(name="Mandi vendor", lead_mean=1.0, lead_sd=0.0, delay_p=0.12, credit_days=0),
    "S6": dict(name="Sweet maker", lead_mean=2.0, lead_sd=0.5, delay_p=0.18, credit_days=3),
}

# festival: date -> lift by product name or "category:<cat>" ; window = ramp-up days
FESTIVALS = [
    ("Sankranti", date(2024, 1, 14), 5, {"Sweets box 250g": 1.8, "Sugar 1kg": 1.3}),
    ("Holi", date(2024, 3, 25), 6, {"Sweets box 250g": 2.2, "Cold drink 750ml": 1.4, "Chips": 1.5, "Chocolate bar": 1.4, "Milk 500ml": 1.3}),
    ("Ugadi", date(2024, 4, 9), 5, {"Sweets box 250g": 1.8, "Sugar 1kg": 1.3}),
    ("Eid", date(2024, 4, 11), 6, {"Sweets box 250g": 2.5, "Dry fruits pack": 2.0, "Milk 500ml": 1.5, "Sugar 1kg": 1.4}),
    ("Raksha Bandhan", date(2024, 8, 19), 5, {"Sweets box 250g": 3.0, "Chocolate bar": 2.0}),
    ("Ganesh Chaturthi", date(2024, 9, 7), 6, {"Sweets box 250g": 2.5, "Dry fruits pack": 1.4}),
    ("Dussehra", date(2024, 10, 12), 5, {"Sweets box 250g": 1.9}),
    ("Diwali", date(2024, 11, 1), 9, {"Sweets box 250g": 6.0, "Dry fruits pack": 4.0, "Sunflower oil 1L": 1.5,
                                      "Sugar 1kg": 1.6, "Atta 5kg": 1.3, "Chocolate bar": 2.2, "Biscuits": 1.3}),
    ("Sankranti", date(2025, 1, 14), 5, {"Sweets box 250g": 1.8, "Sugar 1kg": 1.3}),
    ("Holi", date(2025, 3, 14), 6, {"Sweets box 250g": 2.2, "Cold drink 750ml": 1.4, "Chips": 1.5, "Chocolate bar": 1.4, "Milk 500ml": 1.3}),
    ("Ugadi", date(2025, 3, 30), 5, {"Sweets box 250g": 1.8, "Sugar 1kg": 1.3}),
    ("Eid", date(2025, 3, 31), 6, {"Sweets box 250g": 2.5, "Dry fruits pack": 2.0, "Milk 500ml": 1.5, "Sugar 1kg": 1.4}),
    ("Raksha Bandhan", date(2025, 8, 9), 5, {"Sweets box 250g": 3.0, "Chocolate bar": 2.0}),
    ("Ganesh Chaturthi", date(2025, 8, 27), 6, {"Sweets box 250g": 2.5, "Dry fruits pack": 1.4}),
    ("Dussehra", date(2025, 10, 2), 5, {"Sweets box 250g": 1.9}),
    ("Diwali", date(2025, 10, 20), 9, {"Sweets box 250g": 6.0, "Dry fruits pack": 4.0, "Sunflower oil 1L": 1.5,
                                       "Sugar 1kg": 1.6, "Atta 5kg": 1.3, "Chocolate bar": 2.2, "Biscuits": 1.3}),
    # 2026 dates: no sales history exists for these, they are only needed to look ahead
    ("Sankranti", date(2026, 1, 14), 5, {"Sweets box 250g": 1.8, "Sugar 1kg": 1.3}),
    ("Holi", date(2026, 3, 4), 6, {"Sweets box 250g": 2.2, "Cold drink 750ml": 1.4, "Chips": 1.5, "Chocolate bar": 1.4, "Milk 500ml": 1.3}),
    ("Ugadi", date(2026, 3, 19), 5, {"Sweets box 250g": 1.8, "Sugar 1kg": 1.3}),
    ("Eid", date(2026, 3, 21), 6, {"Sweets box 250g": 2.5, "Dry fruits pack": 2.0, "Milk 500ml": 1.5, "Sugar 1kg": 1.4}),
]

# monthly fixed costs (rupees) and the day of month they are paid
EXPENSES = {
    "rent": (18000, 1),
    "owner_drawings": (32500, 3),   # money the family takes out of the shop to live on
    "wages": (12000, 5),
    "loan_emi": (9000, 10),
    "electricity": (4000, 15),
    "misc": (3000, 20),
}
# once-a-year costs tied to a festival: name -> (category, amount, days before festival)
FESTIVAL_EXPENSES = {"Diwali": ("diwali_bonus", 25000, 7)}   # staff bonus, gifts, decoration
OPENING_CASH = 52000.0

# How the (imperfect) shopkeeper reorders
FORGET_P = 0.30        # chance of not noticing low stock on a given day
FORGET_P_FRESH = 0.08  # fresh items (milk, bread) are a daily habit, so forgotten less
FESTIVAL_AHEAD = 14    # days before a festival when bulk buying starts
FESTIVAL_BULK = 0.9    # share of the expected extra festival demand bought in advance

# A product that customers slowly abandon (creates dead stock): name -> (start, demand multiplier)
DECLINE = {"Shampoo bottle": (date(2025, 6, 1), 0.10)}

# Pricing rules
MIN_MARGIN = 0.05            # never sell below cost x (1 + this)
CASH_MODE_MARGIN = 0.01      # looser floor for slow stock when a cash crunch is likely
CLEAR_DAYS = 30              # clearance prices are temporary: this many days
MAX_STEP = 0.10              # largest single price change
LOOSE_CAP = 1.30             # loose items have no MRP: cap at 1.3 x reference price
ESSENTIALS = ("milk", "atta", "rice", "dal", "oil", "sugar")   # price is never raised
CRUNCH_THRESHOLD = 0.30      # crunch probability that switches on cash-aware pricing

ORDER_COST = 25.0            # rupees of time and transport per product ordered (reorder search)

# Stock report rules
SLOW_COVER_DAYS = 30         # stock would last longer than this -> slow
DEAD_COVER_DAYS = 90         # ... longer than this (or no sale in 21 days) -> dead

# day-of-week multipliers (Mon=0) by category
DOW = {
    "staples": [0.95, 0.9, 0.9, 0.95, 1.05, 1.2, 1.05],
    "snacks": [0.85, 0.85, 0.9, 0.95, 1.1, 1.3, 1.15],
    "care": [0.9, 0.9, 0.95, 1.0, 1.0, 1.2, 1.05],
    "beverages": [0.85, 0.85, 0.9, 0.95, 1.1, 1.3, 1.2],
    "dairy": [1.0, 1.0, 1.0, 1.0, 1.0, 1.05, 1.05],
    "produce": [0.95, 0.9, 0.95, 1.0, 1.05, 1.2, 1.0],
    "festival": [0.9, 0.9, 0.9, 0.95, 1.1, 1.3, 1.1],
}


def season_mult(category: str, name: str, month: int) -> float:
    """Slow yearly pattern: summer drinks, winter tea."""
    if name in ("Cold drink 750ml", "Fruit juice 1L"):
        return {3: 1.2, 4: 1.5, 5: 1.7, 6: 1.4, 7: 1.0, 8: 0.9, 9: 0.9, 10: 0.9, 11: 0.75, 12: 0.7, 1: 0.7, 2: 0.9}[month]
    if name == "Tea powder 250g":
        return {11: 1.15, 12: 1.25, 1: 1.25, 2: 1.1, 7: 1.1, 8: 1.1}.get(month, 0.95)
    if name == "Tomato kg":
        return {6: 0.9, 7: 0.85}.get(month, 1.0)
    return 1.0


def festival_mult(name: str, d: date) -> float:
    """Demand multiplier from festival ramp-up (peaks on the day before)."""
    best = 1.0
    for _, fdate, window, lifts in FESTIVALS:
        if name not in lifts:
            continue
        delta = (fdate - d).days
        lift = lifts[name]
        if 0 <= delta <= window:
            ramp = (window - delta + 1) / (window + 1)
            best = max(best, 1 + (lift - 1) * ramp)
        elif -2 <= delta < 0:
            best = max(best, 1 + (lift - 1) * 0.25)
    return best


def festival_flag(d: date):
    """(is_festival_window, days_to_next_festival) used as forecast features."""
    nxt = min(((f[1] - d).days for f in FESTIVALS if (f[1] - d).days >= 0), default=60)
    win = any(0 <= (f[1] - d).days <= f[2] or -2 <= (f[1] - d).days < 0 for f in FESTIVALS)
    return int(win), min(nxt, 60)
