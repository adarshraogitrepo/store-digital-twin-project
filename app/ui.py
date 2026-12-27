"""Shared pieces of the app: loading and caching the twin, charts, and tables."""
import os
import sys

import pandas as pd
import streamlit as st

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

from twin import customers, footfall, market, montecarlo, pricing, reorder        # noqa: E402
from twin.build import DATA, DEMO_DATES, DIWALI, REPORTS, load_or_build           # noqa: E402
from twin.config import FESTIVALS                                                 # noqa: E402
from twin.importer import OTHER                                                   # noqa: E402
from twin.simulator import Scenario, simulate                                     # noqa: E402

GOOD, WARN, BAD, IDLE = "#0ca30c", "#e09a00", "#d8433f", "#8a8a86"        # readable on light and dark
RUPEES = "Rs %,.0f"


# ------------------------------------------------------------------ the twin, and cached work
@st.cache_resource(show_spinner="Opening the shop...", max_entries=3)
def demo_twin(date):
    if not os.path.exists(os.path.join(DATA, "bills.csv")):
        from twin.data_gen import generate
        generate(out_dir=DATA, verbose=False)
    return load_or_build(date)


def current():
    """(cache key, twin) for whatever the sidebar has selected."""
    when = st.session_state.get("when", DIWALI)
    if when == "own" and "own" in st.session_state:
        return f"own{st.session_state['own_id']}", st.session_state["own"]
    when = when if when in DEMO_DATES else DIWALI
    return when, demo_twin(when)


@st.cache_resource(show_spinner="Playing 1,000 possible futures...", max_entries=3)
def base_run(key, _twin):
    r = simulate(_twin)
    return r, montecarlo.summarise(r)


@st.cache_data(show_spinner="Replaying the same futures with your changes...", max_entries=30)
def scenario_run(key, args, _twin):
    args = dict(args)
    args["price_change"] = dict(args.get("price_change", ()))
    return montecarlo.summarise(simulate(_twin, scenario=Scenario(**args)))


@st.cache_data(show_spinner=False, max_entries=6)
def tables(key, _twin):
    run, _ = base_run(key, _twin)
    return dict(stock=reorder.stock_report(_twin), waste=reorder.waste_forecast(_twin, run),
                plan=reorder.festival_plan(_twin), markdown=pricing.markdowns(_twin))


@st.cache_data(show_spinner="Searching for better reorder rules...", max_entries=3)
def better_rule(key, _twin):
    best = reorder.search_rule(_twin)
    return best, reorder.compare_rules(_twin, best)


@st.cache_data(show_spinner="Reading the bills...", max_entries=3)
def shoppers(key, _twin):
    bills = _twin["data"]["bills"]
    table = customers.customer_table(bills, _twin["products"])
    known = bills[bills["product"] != OTHER]
    if len(table) < 20:                                     # too few named regulars to group
        return None, None, customers.basket_pairs(known)
    people, groups, _ = customers.segments(table)
    return customers.at_risk(people), groups, customers.basket_pairs(known, people.set_index("customer")["segment"])


@st.cache_resource(show_spinner="Learning the busy hours...", max_entries=3)
def busy_hours(key, _twin):
    counts = footfall.hourly_counts(_twin["data"]["bills"])
    return footfall.FootfallModel().fit(counts), counts


@st.cache_data(show_spinner="Comparing with nearby shops...", max_entries=3)
def nearby(key, _twin):
    peers = _twin["data"]["peers"]
    return market.stock_next(_twin, peers), market.benchmark(_twin, peers), peers["shop"].nunique()


def need(twin, name, text):
    """Stop the page politely when an uploaded shop has no such file."""
    if name not in twin["data"] or twin["data"][name].empty:
        st.info(f"This page needs {name}.csv. {text}", icon=":material/upload_file:")
        st.stop()


# ------------------------------------------------------------------ charts (Apache ECharts: animated, follow the theme)
def festival_lines(start, end):
    """Dotted lines at festivals, for the markLine option of a time chart."""
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    data = [{"name": n, "xAxis": f"{pd.Timestamp(d):%Y-%m-%d}"} for n, d, _, _ in FESTIVALS if start <= pd.Timestamp(d) <= end]
    return {"symbol": "none", "silent": True, "data": data, "label": {"formatter": "{b}", "rotate": 90, "position": "insideEndTop", "fontSize": 10},
            "lineStyle": {"type": "dotted", "width": 1}}


def band(prefix, name, date="date", color=None):
    """Three line series that draw a range (low to high) with its middle line."""
    hidden = {"type": "line", "name": name, "stack": f"band{prefix}", "stackStrategy": "all", "showSymbol": False, "silent": True,
              "tooltip": {"show": False}, "lineStyle": {"width": 0}}
    tint = {"color": color} if color else {}
    return [{**hidden, **tint, "encode": {"x": date, "y": f"{prefix}low"}},
            {**hidden, **tint, "encode": {"x": date, "y": f"{prefix}width"}, "areaStyle": {"opacity": 0.18}},
            {"type": "line", "name": name, "showSymbol": False, "lineStyle": {"width": 2.5}, **tint,
             "encode": {"x": date, "y": f"{prefix}middle", "tooltip": [f"{prefix}high", f"{prefix}middle", f"{prefix}low"]}}]


def band_columns(df, prefix, low, middle, high):
    return pd.DataFrame({f"{prefix}low": df[low], f"{prefix}middle": df[middle], f"{prefix}high": df[high],
                         f"{prefix}width": df[high] - df[low]})


def time_chart(data, series, alt, unit=RUPEES, axis="compact", height=400, zoom=True, key=None):
    spec = {"dataset": {"source": data}, "legend": {"top": 0}, "tooltip": {"trigger": "axis", "valueFormatter": unit},
            "grid": {"left": 8, "right": 16, "top": 44, "bottom": 60 if zoom else 8, "containLabel": True},
            "xAxis": {"type": "time"}, "yAxis": {"type": "value", "axisLabel": {"formatter": axis}, "scale": True},
            "series": series, "animationDuration": 700}
    if zoom:
        spec["dataZoom"] = [{"type": "inside", "zoomOnMouseWheel": "ctrl"}, {"type": "slider", "height": 22, "bottom": 14}]
    st.echarts_chart(spec, height=height, alt=alt, key=key)


def bar_chart(data, x, y, alt, unit="%,.0f", height=300, horizontal=False, color_column=None, name=None, key=None):
    """One set of bars. color_column holds a hex colour per row, for status colours."""
    if color_column:
        series = {"type": "bar", "barMaxWidth": 34, "name": name or y,
                  "data": [{"value": float(v), "itemStyle": {"color": c}} for v, c in zip(data[y], data[color_column])]}
        source, cat = {}, {"type": "category", "data": data[x].astype(str).tolist()}
    else:
        series = {"type": "bar", "barMaxWidth": 34, "name": name or y, "encode": {"x": y if horizontal else x, "y": x if horizontal else y}}
        source, cat = {"dataset": {"source": data[[x, y]]}}, {"type": "category"}
    value = {"type": "value", "axisLabel": {"formatter": "compact"}}
    if horizontal:
        cat["inverse"] = True
    spec = {**source, "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}, "valueFormatter": unit},
            "grid": {"left": 8, "right": 24, "top": 16, "bottom": 8, "containLabel": True},
            "xAxis": value if horizontal else cat, "yAxis": cat if horizontal else value, "series": [series]}
    st.echarts_chart(spec, height=height, alt=alt, key=key)


def gauge(p, key=None):
    color = BAD if p >= 0.5 else WARN if p >= 0.2 else GOOD
    st.echarts_chart({"series": [{
        "type": "gauge", "min": 0, "max": 100, "startAngle": 205, "endAngle": -25, "radius": "100%", "center": ["50%", "62%"],
        "progress": {"show": True, "width": 18, "roundCap": True, "itemStyle": {"color": color}}, "pointer": {"show": False},
        "axisLine": {"roundCap": True, "lineStyle": {"width": 18, "color": [[1, "rgba(128,140,140,0.2)"]]}},
        "axisTick": {"show": False}, "splitLine": {"show": False}, "axisLabel": {"show": False}, "anchor": {"show": False},
        "detail": {"formatter": "{value}%", "fontSize": 38, "fontWeight": 700, "offsetCenter": [0, 0], "valueAnimation": True, "color": color},
        "data": [{"value": round(p * 100)}]}]}, height=210, alt=f"{p:.0%} chance of running out of cash", key=key)


# ------------------------------------------------------------------ tables
FORMATS = {"pct": "%.0f%%", "rs": "Rs %.0f", "rs2": "Rs %.2f", "0": "%.0f", "1": "%.1f", "2": "%.2f", "3": "%.3f"}


def table(df, formats=None, labels=None, alt="Table", **kw):
    """st.dataframe with readable headings. 'pct' columns hold fractions and are shown as percentages."""
    formats, labels, cfg = formats or {}, labels or {}, {}
    for c in df.columns:
        label, f = labels.get(c, str(c).replace("_", " ").capitalize().replace("Wape", "WAPE")), formats.get(c)
        if f == "pct":
            df = df.assign(**{c: df[c] * 100})
        cfg[c] = st.column_config.NumberColumn(label, format=FORMATS[f]) if f else st.column_config.Column(label)
    st.dataframe(df, hide_index=True, column_config=cfg, alt=alt, **kw)


def report(name):
    path = os.path.join(REPORTS, f"{name}.csv")
    return pd.read_csv(path) if os.path.exists(path) else None
