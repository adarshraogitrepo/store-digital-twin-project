"""Streamlit app for the shop digital twin. Run with: streamlit run app/app.py"""
import io
import json
import os
import sys
import zipfile

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

from twin import explain, montecarlo, pricing, reorder                                  # noqa: E402
from twin.build import DATA, DEMO_DATES, REPORTS, build_twin, load_or_build            # noqa: E402
from twin.config import CRUNCH_THRESHOLD, FESTIVALS, OPENING_CASH                      # noqa: E402
from twin.explain import rupees                                                        # noqa: E402
from twin.io import REQUIRED, clean, load_folder                                       # noqa: E402
from twin.simulator import Scenario, simulate                                          # noqa: E402

BLUE, ORANGE, GREY, INK = "#257de0", "#f47230", "#9c9c9c", "#191919"
GOOD, WARN, BAD = "#0ca30c", "#f2a600", "#d03b3b"
st.set_page_config(page_title="Shop digital twin", page_icon=":material/storefront:", layout="wide")


# ------------------------------------------------------------------ cached work
@st.cache_resource(show_spinner="Loading the shop...", max_entries=3)
def demo_twin(date):
    if not os.path.exists(os.path.join(DATA, "sales.csv")):
        from twin.data_gen import generate
        generate(out_dir=DATA, verbose=False)
    return load_or_build(date)


@st.cache_resource(show_spinner="Playing 1,000 possible futures...", max_entries=3)
def base_run(key, _twin):
    r = simulate(_twin)
    return r, montecarlo.summarise(r)


@st.cache_data(show_spinner="Replaying the same futures with your changes...", max_entries=20)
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


# ------------------------------------------------------------------ chart helpers
def style(fig, height=380, ytitle=None):
    fig.update_layout(height=height, margin=dict(l=10, r=10, t=30, b=10), template="plotly_white", hovermode="x unified",
                      legend=dict(orientation="h", y=1.1, x=0), font=dict(color=INK), yaxis_title=ytitle)
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor="#ececec", zeroline=False)
    return fig


def add_band(fig, x, low, mid, high, colour, name):
    rgb = ",".join(str(int(colour[i:i + 2], 16)) for i in (1, 3, 5))
    fig.add_scatter(x=x, y=high, line=dict(width=0), showlegend=False, name=f"{name}: high", hovertemplate="%{y:,.0f}")
    fig.add_scatter(x=x, y=low, line=dict(width=0), fill="tonexty", fillcolor=f"rgba({rgb},0.16)", name=f"{name}: 80% range",
                    hovertemplate="%{y:,.0f}")
    fig.add_scatter(x=x, y=mid, line=dict(color=colour, width=2), name=f"{name}: middle", hovertemplate="%{y:,.0f}")


def mark_festivals(fig, start, end):
    level = 0
    for name, d, _, _ in FESTIVALS:
        if pd.Timestamp(start) <= pd.Timestamp(d) <= pd.Timestamp(end):
            fig.add_vline(x=pd.Timestamp(d), line=dict(color=GREY, dash="dot", width=1))
            fig.add_annotation(x=pd.Timestamp(d), y=1 - 0.07 * (level % 2), yref="paper", text=name, showarrow=False,
                               xanchor="left", font=dict(size=11, color="#666666"))
            level += 1


def gauge(p):
    colour = BAD if p >= 0.5 else WARN if p >= 0.2 else GOOD
    fig = go.Figure(go.Indicator(mode="gauge+number", value=p * 100, number=dict(suffix="%", font=dict(color=INK)),
                                 gauge=dict(axis=dict(range=[0, 100], tickvals=[0, 20, 50, 100]), bar=dict(color=colour, thickness=0.6),
                                            bgcolor="#f1f1f1", borderwidth=0)))
    fig.update_layout(height=220, margin=dict(l=25, r=25, t=20, b=5))
    return fig


def show(fig):
    st.plotly_chart(fig, width="stretch", config=dict(displayModeBar=False))


def table(df, formats=None, **kw):
    formats = formats or {}
    cfg = {}
    for c in df.columns:
        f = formats.get(c)
        label = str(c).replace("_", " ").capitalize()
        if f == "pct":
            df = df.assign(**{c: df[c] * 100})
        cfg[c] = (st.column_config.NumberColumn(label, format={"pct": "%.0f%%", "pct1": "%.1f%%", "rs": "Rs %.0f", "rs2": "Rs %.2f",
                  "0": "%.0f", "1": "%.1f", "2": "%.2f", "3": "%.3f"}[f]) if f else st.column_config.Column(label))
    st.dataframe(df, width="stretch", hide_index=True, column_config=cfg, **kw)


# ------------------------------------------------------------------ pages
def page_overview(key, twin):
    run, s = base_run(key, twin)
    t = tables(key, twin)
    panel = twin["panel"]
    sales = (panel.qty * panel.price).sum(axis=1)
    margin = sales.tail(30).sum() - (panel.qty.tail(30) * twin["cost"]).sum().sum()
    a, b, c, d = st.columns(4)
    a.metric("Cash today", rupees(twin["cash0"]))
    b.metric("Sales, last 30 days", rupees(sales.tail(30).sum()), f"{sales.tail(30).sum() / sales.iloc[-60:-30].sum() - 1:+.1%} vs previous 30")
    c.metric("Gross margin, last 30 days", f"{margin / sales.tail(30).sum():.1%}")
    d.metric("Stock on the shelf", rupees((twin["stock0"] * twin["cost"]).sum()))

    left, right = st.columns([1, 2])
    with left:
        st.subheader("Risk of running out of cash")
        show(gauge(s["crunch_probability"]))
        st.caption("Share of 1,000 simulated futures where cash falls below zero in the next 90 days.")
    with right:
        st.subheader("What needs attention")
        for kind, text in explain.alerts(twin, s, t["waste"], t["stock"], twin["suppliers"])[:3]:
            st.markdown(f"**{kind}:** {text}")
        st.info(explain.crunch_reason(twin, run, s))

    st.subheader("Cash so far")
    fig = go.Figure()
    fig.add_scatter(x=twin["cash_history"].index, y=twin["cash_history"], line=dict(color=BLUE, width=2), name="Cash",
                    hovertemplate="Rs %{y:,.0f}")
    fig.add_hline(y=0, line=dict(color=INK, width=1))
    mark_festivals(fig, twin["today"] - pd.Timedelta(days=365), twin["today"])
    fig.update_xaxes(range=[twin["today"] - pd.Timedelta(days=365), twin["today"]])
    show(style(fig, ytitle="Rs"))


def page_forecast(key, twin):
    a, b = st.columns([2, 1])
    name = a.selectbox("Product", twin["names"], index=twin["names"].index("Sweets box 250g") if "Sweets box 250g" in twin["names"] else 0)
    days = b.segmented_control("Days ahead", [14, 30, 60], default=30) or 30
    f = twin["forecast_long"]
    f = f[(f["product"] == name) & (f["horizon"] <= days)]
    past = twin["panel"].qty[name].tail(60)
    fig = go.Figure()
    fig.add_scatter(x=past.index, y=past, mode="lines", line=dict(color=INK, width=1.5), name="Sold", hovertemplate="%{y:.0f}")
    add_band(fig, f["date"], f["q10"], f["q50"], f["q90"], BLUE, "Forecast")
    empty = twin["panel"].stockout[name].tail(60)
    if empty.any():
        fig.add_scatter(x=past.index[empty], y=past[empty], mode="markers", marker=dict(color=ORANGE, size=9), name="Ran out of stock",
                        hovertemplate="%{y:.0f}")
    mark_festivals(fig, past.index[0], f["date"].iloc[-1])
    show(style(fig, 420, "Units a day"))
    st.caption("The shaded range should hold the real sales about 8 days in 10. Past 14 days the forecast is rougher.")

    st.subheader("Why this forecast?")
    pick = st.slider("Day to explain (days ahead)", 1, int(days), int(f.loc[f["q50"].idxmax(), "horizon"]))
    reasons, level = explain.forecast_drivers(twin, name, pick)
    row = f[f["horizon"] == pick].iloc[0]
    st.markdown(f"**{row['date']:%A %d %B}:** about **{row['q50']:.0f} units** (80% range {row['q10']:.0f} to {row['q90']:.0f}). "
                f"Usual level: {level:.1f} a day.")
    if not reasons:
        st.markdown("- Nothing unusual: the forecast is close to the usual level.")
    for words, units in reasons:
        st.markdown(f"- {words[0].upper() + words[1:]}: {'adds' if units >= 0 else 'removes'} about {abs(units):.1f} units")


def page_cash(key, twin):
    run, s = base_run(key, twin)
    st.markdown("Change something and compare. Both sides use the same simulated customers, so the difference comes only from your change.")
    c1, c2, c3 = st.columns(3)
    with c1:
        boost = st.slider("Festival rush compared with expected", 0.0, 3.0, 1.0, 0.25, format="%.2fx")
        delay = st.slider("Suppliers late by (days)", 0, 7, 0)
    with c2:
        groups = ["All products"] + sorted(twin["products"]["category"].unique()) + twin["names"]
        target = st.selectbox("Change the price of", groups)
        change = st.slider("Price change", -20, 20, 0, 1, format="%d%%")
    with c3:
        emi = st.number_input("New loan EMI (Rs a month)", 0, 100000, 0, 1000)
        shock = st.slider("Sales shock", -60, 60, 0, 5, format="%d%%")
        shock_days = st.slider("Shock lasts (days)", 1, 90, 14, disabled=shock == 0)
    if change:
        chosen = [p for p in twin["names"] if target in ("All products", p, twin["products"]["category"][p])]
        too_high = [p for p in chosen if twin["current_price"][p] * (1 + change / 100) > (twin["products"]["mrp"][p] or np.inf)]
        prices = {}
        for p in chosen:                       # even a what-if may not go above the printed MRP
            now, mrp = twin["current_price"][p], twin["products"]["mrp"][p]
            new = now * (1 + change / 100)
            prices[p] = (min(new, mrp) if mrp == mrp else new) / now - 1
        if too_high:
            st.warning(f"Capped at the MRP: {', '.join(too_high[:6])}{' and others' if len(too_high) > 6 else ''}.")
    else:
        prices = {}
    args = dict(festival_boost=boost, delay_days=delay, new_emi=float(emi), demand_shock=shock / 100,
                shock_days=shock_days if shock else 0, price_change=tuple(prices.items()))
    changed = boost != 1 or delay or change or emi or shock
    w = scenario_run(key, tuple(args.items()), twin) if changed else s

    a, b, c = st.columns(3)
    a.metric("Chance of running out of cash", f"{w['crunch_probability']:.0%}",
             f"{(w['crunch_probability'] - s['crunch_probability']) * 100:+.0f} points" if changed else None, delta_color="inverse")
    b.metric("Lowest typical cash", rupees(w["lowest_p50"]), rupees(w["lowest_p50"] - s["lowest_p50"]) if changed else None)
    c.metric("Profit over 90 days", rupees(w["profit"]), rupees(w["profit"] - s["profit"]) if changed else None)

    fig = go.Figure()
    x = s["band"]["date"]
    add_band(fig, x, s["band"]["p10"], s["band"]["p50"], s["band"]["p90"], BLUE, "Now")
    if changed:
        add_band(fig, x, w["band"]["p10"], w["band"]["p50"], w["band"]["p90"], ORANGE, "What if")
    fig.add_hline(y=0, line=dict(color=INK, width=1))
    mark_festivals(fig, x.iloc[0], x.iloc[-1])
    show(style(fig, 440, "Cash (Rs)"))
    st.info(explain.crunch_reason(twin, run, s))
    if changed:
        with st.expander("Full comparison"):
            table(montecarlo.compare(s, w), dict(normal="2", what_if="2", change="2"))


def page_pricing(key, twin):
    _, s = base_run(key, twin)
    t = tables(key, twin)
    slow = tuple(t["stock"].index[t["stock"]["status"] != "moving"])
    dead = tuple(t["stock"].index[t["stock"]["status"] == "dead"])
    risky = s["crunch_probability"] >= CRUNCH_THRESHOLD
    cash_mode = st.toggle("Cash-aware mode: price slow stock for cash and stop rebuying dead stock", value=risky)
    st.caption(f"Switches on by itself when the chance of running out of cash is {CRUNCH_THRESHOLD:.0%} or more. It is now {s['crunch_probability']:.0%}. "
               "Clearance prices last 30 days. In our tests this mode lowers the risk only slightly and costs some profit, so treat it as a short-term step. "
               + (f"Slow stock: {', '.join(slow)}." if slow else "There is no slow stock at the moment."))
    rec = pricing.recommend(twin, cash_mode, slow)
    changes = rec[rec["change_pct"].abs() > 1e-6]
    args = dict(price_change=tuple(zip(rec["product"], rec["change_pct"])), clearing=slow if cash_mode else (),
                pause_reorder=dead if cash_mode else ())
    w = scenario_run(key, tuple(args.items()), twin)
    a, b, c = st.columns(3)
    a.metric("Prices to change", len(changes))
    b.metric("Simulated profit, 90 days", rupees(w["profit"]), rupees(w["profit"] - s["profit"]))
    c.metric("Chance of running out of cash", f"{w['crunch_probability']:.0%}",
             f"{(w['crunch_probability'] - s['crunch_probability']) * 100:+.0f} points", delta_color="inverse")
    st.warning("Simulated, not guaranteed. The gain assumes customers react as they did to past price changes. "
               "It leaves out customers who move to another shop for good, so try a few products first.")
    table(rec[["product", "current", "recommended", "change_pct", "mrp", "cost", "limit", "essential", "reason"]],
          dict(current="rs2", recommended="rs2", change_pct="pct", mrp="rs2", cost="rs2"), height=560)
    broken = pricing.check_limits(rec, twin["products"])
    st.markdown(f"**Limit check:** {len(rec)} prices checked, {len(broken)} above MRP, below the margin floor, "
                "over the 10% step, or raising an essential.")

    st.subheader("Batches close to expiry")
    if len(t["markdown"]):
        table(t["markdown"], dict(units="0", days_left="0", discount_pct="pct", price="rs2", unsold_without="0", unsold_with="0"))
    else:
        st.success("Every batch should sell before it expires. No markdown is needed today.")

    st.subheader("Demo: learning the best price by trying")
    st.caption("Thompson sampling. A simulated shop tries five prices inside the limits and moves toward the most profitable one.")
    name = st.selectbox("Product to test", [p for p in twin["names"] if not pricing.is_essential(p)], index=1)
    bd = pricing.bandit_demo(twin, name)
    l, r = st.columns(2)
    with l:
        fig = go.Figure(go.Bar(x=[f"Rs {p:g}" for p in bd["arms"]], y=bd["pulls"], marker_color=BLUE, width=0.5,
                               hovertemplate="%{y} days<extra></extra>"))
        fig.update_layout(title="Days each price was used")
        show(style(fig, 300))
    with r:
        fig = go.Figure()
        fig.add_scatter(y=bd["regret"], line=dict(color=BLUE, width=2), name="Learning")
        fig.add_scatter(y=bd["random_regret"], line=dict(color=ORANGE, width=2), name="Random price each day")
        fig.update_layout(title="Profit missed against the best price (Rs)")
        fig.update_xaxes(title="Day")
        show(style(fig, 300))


def page_stock(key, twin):
    t = tables(key, twin)
    st.subheader("Festival buying plan, next 30 days")
    if len(t["plan"]):
        st.caption("Extra units on top of normal buying. Low and high give the 80% range.")
        table(t["plan"], dict(extra_cost="rs"))
    else:
        st.info("No festival in the next 30 days has a clear sales rush in this shop's past data.")

    st.subheader("Waste expected in the next 7 days")
    w = t["waste"]
    w = w[w["expected"] >= 0.1]
    if len(w):
        table(w, dict(expected="1", low="0", high="0", value="rs"))
    else:
        st.success("Almost no waste expected this week.")

    st.subheader("Slow stock and margins")
    s = t["stock"].reset_index(names="product")
    dead = s[s["status"] != "moving"]
    st.markdown(f"Money in stock: **{rupees(s['stock_value'].sum())}**, of which **{rupees(dead['stock_value'].sum())}** is slow or dead.")
    table(s[["product", "status", "stock", "stock_value", "sold_30d", "days_of_cover", "margin_30d", "margin_pct"]],
          dict(stock="0", stock_value="rs", sold_30d="0", days_of_cover="0", margin_30d="rs", margin_pct="pct"))

    st.subheader("Suppliers")
    table(twin["suppliers"].reset_index(), dict(usual_days="0", average_days="1", worst_10pct_days="0", late_share="pct", avg_days_late="1", reliability="0"))
    st.caption("Reliability is the percentage of orders that arrived within the usual number of days.")

    st.subheader("Better reorder rules")
    st.caption("When stock falls to s days of sales, order up to S days of sales.")
    if st.button("Search for better rules (about 10 seconds)") or st.session_state.get("searched") == key:
        st.session_state["searched"] = key
        best, comp = better_rule(key, twin)
        table(comp, dict(profit_after_costs="rs", stockout_share="pct", lost_units="0", wasted_units="0", orders_per_day="1",
                         avg_stock_value="rs", crunch_probability="pct"))
        both = best.join(twin["rule"].add_prefix("habit_")).reset_index(names="product")
        table(both, {c: "1" for c in both.columns if c != "product"})


def shop_items(key, twin):
    """Shelf colours: grey dead > red expiring > amber low > green fine."""
    t = tables(key, twin)
    md = t["markdown"].groupby("product").agg(days=("days_left", "min"), lost=("unsold_without", "sum"), pct=("discount_pct", "max"))
    level = twin["forecast"]["mean"][:7].mean(0)
    items = {}
    for j, p in enumerate(twin["names"]):
        stock, row = float(twin["stock0"][p]), t["stock"].loc[p]
        point, full = twin["rule"]["s_days"][p] * level[j], twin["rule"]["S_days"][p] * level[j]
        if row["status"] == "dead":
            status = "dead"
        elif p in md.index and md["days"][p] <= 2 and md["lost"][p] >= 0.5:
            status = "expiring"
        elif stock <= point:
            status = "low"
        else:
            status = "ok"
        cover = stock / max(level[j], 0.01)
        items[p] = dict(name=p, stock=int(stock), status=status, fill=float(np.clip(stock / max(full, 1), 0, 1)),
                        detail=f"Enough for about {cover:.0f} days" if stock > 0 else "Out of stock",
                        markdown=f"Markdown {md['pct'][p]:.0%}" if p in md.index and md["pct"][p] >= 0.005 else "")
    return items


def page_shop(key, twin):
    items = shop_items(key, twin)
    with open(os.path.join(HERE, "shop_layout.json"), encoding="utf-8") as f:
        layout = json.load(f)["shelves"]
    shelves = [dict(name=s["name"], items=[items[p] for p in s["products"] if p in items]) for s in layout]
    placed = {p for s in layout for p in s["products"]}
    rest = [items[p] for p in items if p not in placed]          # uploaded shops may have other products
    shelves = [s for s in shelves if s["items"]]
    for k in range(0, len(rest), 6):
        shelves.append(dict(name="Other", items=rest[k:k + 6]))
    with open(os.path.join(HERE, "shop3d.html"), encoding="utf-8") as f:
        page = f.read()
    data = json.dumps(dict(shelves=shelves[:6])).replace("<", "\\u003c")      # safe inside a script tag
    page = page.replace("__DATA__", data)
    if hasattr(st, "iframe"):
        st.iframe(page, height=600)
    else:                                                        # older Streamlit versions
        import streamlit.components.v1 as components
        components.html(page, height=600)
    st.caption("Illustrative layout. The shop's real floor plan is not in the data. Colours come from today's stock and the simulator.")
    with st.expander("Same information as a table"):
        table(pd.DataFrame(items.values())[["name", "status", "stock", "detail", "markdown"]])


def report(name):
    path = os.path.join(REPORTS, f"{name}.csv")
    return pd.read_csv(path) if os.path.exists(path) else None


def page_evaluation(key, twin):
    if report("forecast_summary") is None:
        st.warning("No reports yet. Run: python -m twin.evaluate")
        return
    st.caption("All results are on the synthetic shop, where the true answers are known. They show the method works there. "
               "They do not prove it works in a real shop.")

    def block(title, text, names, picture=None, formats=None):
        st.subheader(title)
        st.markdown(text)
        cols = st.columns([3, 2]) if picture and os.path.exists(os.path.join(REPORTS, picture)) else [st.container()]
        with cols[0]:
            for n in names:
                df = report(n)
                if df is not None:
                    table(df, {c: "3" for c in df.select_dtypes("float").columns} | (formats or {}))
        if len(cols) == 2:
            cols[1].image(os.path.join(REPORTS, picture))

    block("1. Demand forecast", "WAPE is the total error as a share of total sales, so lower is better. Coverage should be close to 0.80.",
          ["forecast_summary", "forecast_festival"], "forecast_wape.png")
    block("2. Which features matter?", "The same test with some inputs removed.", ["forecast_ablation"])
    block("3. Price elasticity", "How close each method gets to the true elasticity. The naive one is fooled by festival price rises.",
          ["elasticity_recovery"], "elasticity_recovery.png")
    block("4. Cash forecast", "The 1 October twin has not seen the orange line.", ["cash_fan_check"], "cash_fan.png")
    block("5. Cash warnings", "Several simulated shops, many past dates. Precision: how many warnings came true. Recall: how many real dips were warned about.",
          ["crunch_scores", "crunch_calibration"], "crunch_calibration.png")
    block("6. Reorder rules", "Searched rules against the shopkeeper's habit, on fresh random futures.", ["reorder_comparison"],
          formats=dict(profit_after_costs="rs", lost_units="0", wasted_units="0", avg_stock_value="rs"))
    block("7. Prices", "Prices are chosen with estimated elasticities and judged with the true ones.", ["pricing_comparison", "pricing_limits"],
          formats=dict(profit_90d="rs", wasted_units="0"))


def page_data(key, twin):
    st.subheader("Use your own shop's files")
    st.markdown("Upload all five CSV files. The sample shows the exact columns.")
    if os.path.exists(os.path.join(DATA, "sales.csv")):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for n in REQUIRED:
                z.write(os.path.join(DATA, f"{n}.csv"), f"{n}.csv")
        st.download_button("Download sample files", buf.getvalue(), "sample_shop.zip", "application/zip")
    files = st.file_uploader("sales, purchases, expenses, stock, products", type="csv", accept_multiple_files=True)
    cash = st.number_input("Cash on the first day of the data (Rs)", value=int(OPENING_CASH), step=1000)
    if st.button("Clean and build the twin", disabled=not files):
        frames = {os.path.splitext(f.name)[0].lower().split(" ")[0]: pd.read_csv(f) for f in files}
        try:
            data, rep = clean(frames)
            with st.spinner("Training on your data (about 30 seconds)..."):
                st.session_state["own"] = build_twin(data, opening_cash=float(cash))
            st.session_state["own_report"] = rep
            st.session_state["own_id"] = st.session_state.get("own_id", 0) + 1
            st.session_state["go_own"] = True
            st.rerun()
        except ValueError as e:
            st.error(f"Could not use these files. {e}")
    st.subheader("Cleaning report")
    if "own_report" in st.session_state:
        rep, label = st.session_state["own_report"], "Your files"
    else:
        rep, label = demo_report(), "Sample shop"
    st.caption(f"{label}: {int(rep['rows'].sum())} rows needed fixing.")
    table(rep)


@st.cache_data(show_spinner=False)
def demo_report():
    return load_folder(DATA)[1]


PAGES = {"Overview": page_overview, "Forecast": page_forecast, "Cash and what-if": page_cash, "Pricing and markdown": page_pricing,
         "Stock and waste": page_stock, "3D shop": page_shop, "Evaluation": page_evaluation, "Data": page_data}


def main():
    st.sidebar.title("Shop digital twin")
    options = list(DEMO_DATES)
    names = dict(DEMO_DATES)
    if "own" in st.session_state:
        options.append("own")
        names["own"] = f"My upload ({st.session_state['own']['today']:%d %b %Y})"
    if st.session_state.pop("go_own", False):
        st.session_state["when"] = "own"
    when = st.sidebar.selectbox("Pretend today is", options, format_func=names.get, key="when")
    page = st.sidebar.radio("Page", list(PAGES), key="page")
    st.sidebar.caption("The twin only uses data up to that day.")
    st.sidebar.caption("Demo data is synthetic. This is a planning tool, not financial or legal advice. Festival dates are approximate.")
    if when == "own":
        key, twin = f"own{st.session_state['own_id']}", st.session_state["own"]
    else:
        key, twin = when, demo_twin(when)
    st.title(page)
    PAGES[page](key, twin)


main()
