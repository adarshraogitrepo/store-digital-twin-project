import numpy as np
import pandas as pd
import streamlit as st

import ui
from twin import pricing
from twin.config import CRUNCH_THRESHOLD
from twin.explain import rupees
from twin.importer import OTHER

key, twin = ui.current()
_, s = ui.base_run(key, twin)
t = ui.tables(key, twin)
status = t["stock"]["status"]
slow, dead = tuple(status.index[status != "moving"]), tuple(status.index[status == "dead"])

cash_mode = st.toggle("Cash-aware mode: price slow stock for cash and stop rebuying dead stock", value=s["crunch_probability"] >= CRUNCH_THRESHOLD,
                      help=f"Starts switched on when the chance of running out of cash is {CRUNCH_THRESHOLD:.0%} or more. Clearance prices last 30 days. "
                           "In our tests it lowers the risk only a little more than the normal recommendations (8.2% against 8.4%), "
                           "and it costs profit when a lot of stock is stuck. Treat it as a short-term step.")
rec = pricing.recommend(twin, cash_mode, slow)
rec = rec[rec["product"] != OTHER]                     # a mix of small products has no single price
names = list(rec["product"])
args = dict(price_change=tuple(zip(rec["product"], rec["change_pct"])), clearing=slow if cash_mode else (), pause_reorder=dead if cash_mode else ())
w = ui.scenario_run(key, tuple(args.items()), twin)
with st.grid(4, min_column_width=180):
    st.metric("Prices to change", int((rec["change_pct"].abs() > 1e-6).sum()), border=True, height="stretch")
    st.metric("Left after all costs, 90 days", rupees(w["profit"]), rupees(w["profit"] - s["profit"]), border=True, height="stretch")
    st.metric("Out-of-cash risk", f"{w['crunch_probability']:.0%}", f"{(w['crunch_probability'] - s['crunch_probability']) * 100:+.0f} points",
              delta_color="inverse", border=True, height="stretch")
    st.metric("Broken limits", len(pricing.check_limits(rec, twin["products"])), border=True, height="stretch",
              help="Prices above MRP, below the margin floor, moved more than 10%, or raised on an essential.")
st.warning("Simulated, not guaranteed. It assumes customers react as they did to past price changes, and leaves out customers who move to "
           "another shop for good. Try a few products first.", icon=":material/science:")

view = st.segmented_control("View", ["All prices", "One product", "Close to expiry", "Learn by trying"], default="All prices", required=True,
                            label_visibility="collapsed")
if view == "All prices":
    only = st.toggle("Only show changes", value=False)
    show = rec[rec["change_pct"].abs() > 1e-6] if only else rec
    ui.table(show[["product", "current", "recommended", "change_pct", "mrp", "limit", "reason"]],
             dict(current="rs2", recommended="rs2", change_pct="pct", mrp="rs2"), labels=dict(change_pct="Change", mrp="MRP", limit="Limit reached"),
             height=600, alt="Recommended prices with reasons")
elif view == "One product":
    name = st.selectbox("Product", names, index=min(6, len(names) - 1), width=320)
    r = rec.set_index("product").loc[name]
    with st.card(name, icon=":material/sell:", caption=r["reason"]):
        # profit at every price: beyond the limits too, so it is clear what the limits cost
        cost, cur, el = r["cost"], r["current"], r["elasticity"]
        p = np.linspace(cost * 0.98, max(r["highest_allowed"], cur) * 1.25, 60)
        base = twin["forecast"]["mean"][:7, twin["names"].index(name)].mean() / float(twin["sim_price"][name]) ** el
        d = pd.DataFrame({"price": p.round(2), "Profit a day": (p - cost) * base * p ** el, "Units a day": base * p ** el})
        ok = [[{"name": "Allowed", "xAxis": float(r["lowest_allowed"])}, {"xAxis": float(r["highest_allowed"])}]]
        lines = [{"name": "Now", "xAxis": float(cur)}] + ([{"name": "Best allowed", "xAxis": float(r["recommended"])}] if r["recommended"] != cur else [])
        axis = {"type": "value", "min": float(p[0].round(1)), "max": float(p[-1].round(1)), "axisLabel": {"formatter": "Rs %.0f"}}
        st.echarts_chart({
            "dataset": {"source": d}, "legend": {"top": 0}, "tooltip": {"trigger": "axis", "valueFormatter": "%,.1f"},
            "grid": [{"left": 60, "right": 24, "top": 50, "height": "36%"}, {"left": 60, "right": 24, "top": "60%", "height": "28%"}],
            "axisPointer": {"link": [{"xAxisIndex": "all"}]},
            "xAxis": [{**axis, "gridIndex": 0}, {**axis, "gridIndex": 1}],
            "yAxis": [{"gridIndex": 0, "name": "Profit a day (Rs)", "nameLocation": "end", "nameTextStyle": {"align": "left"}},
                      {"gridIndex": 1, "name": "Units a day", "nameTextStyle": {"align": "left"}, "scale": True}],
            "series": [{"type": "line", "name": "Profit a day", "smooth": True, "showSymbol": False, "encode": {"x": "price", "y": "Profit a day"},
                        "markArea": {"data": ok, "label": {"position": "insideBottom"}},
                        "markLine": {"symbol": "none", "data": lines, "label": {"formatter": "{b}"}}},
                       {"type": "line", "name": "Units a day", "smooth": True, "showSymbol": False, "xAxisIndex": 1, "yAxisIndex": 1,
                        "encode": {"x": "price", "y": "Units a day"}}]},
            height=430, alt=f"Profit and units of {name} at each price", key="price_curve")
        st.caption(f"The shaded part is allowed. Elasticity {el:.1f}: raising the price 1% loses about {abs(el):.1f}% of sales.")
elif view == "Close to expiry":
    if len(t["markdown"]):
        ui.table(t["markdown"], dict(units="0", days_left="0", discount_pct="pct", price="rs2", unsold_without="0", unsold_with="0"),
                 labels=dict(discount_pct="Discount", unsold_without="Unsold without it", unsold_with="Unsold with it"), alt="Markdown plan by batch")
    else:
        st.success("Every batch should sell before it expires. No markdown is needed today.", icon=":material/check_circle:")
else:
    st.markdown("Thompson sampling: a simulated shop tries five prices inside the limits and moves toward the most profitable one. "
                "Move the slider to watch it learn.")
    a, b = st.columns(2)
    choices = [p for p in names if not pricing.is_essential(p)] or names
    name = a.selectbox("Product to test", choices, index=min(1, len(choices) - 1))
    day = b.slider("Day", 5, 180, 180, step=5)
    bd = pricing.bandit_demo(twin, name, days=day)
    l, r = st.columns(2)
    with l.card("Days each price was used", icon=":material/bar_chart:"):
        ui.bar_chart(pd.DataFrame({"price": [f"Rs {p:g}" for p in bd["arms"]], "days": bd["pulls"]}), "price", "days", "Days each price was used",
                     unit="%d days", key="bandit_pulls")
    with r.card("Profit missed against the best price", icon=":material/show_chart:"):
        d = pd.DataFrame({"day": range(1, day + 1), "Learning": bd["regret"], "Random price each day": bd["random_regret"]})
        st.echarts_chart({"dataset": {"source": d}, "legend": {"top": 0}, "tooltip": {"trigger": "axis", "valueFormatter": ui.RUPEES},
                          "xAxis": {"type": "value", "name": "Day", "max": day}, "yAxis": {"axisLabel": {"formatter": "compact"}},
                          "grid": {"left": 8, "right": 40, "top": 44, "bottom": 8, "containLabel": True},
                          "series": [{"type": "line", "showSymbol": False, "name": c, "encode": {"x": "day", "y": c}} for c in d.columns[1:]]},
                         height=300, alt="Learning misses far less profit than random prices", key="bandit_regret")
