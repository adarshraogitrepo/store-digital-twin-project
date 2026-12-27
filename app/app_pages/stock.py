import pandas as pd
import streamlit as st

import ui
from twin.explain import rupees

key, twin = ui.current()
t = ui.tables(key, twin)
s = t["stock"].reset_index(names="product")
waste = t["waste"][t["waste"]["expected"] >= 0.1]
stuck = s[s["status"] != "moving"]
with st.grid(4, min_column_width=180):
    st.metric("Money in stock", rupees(s["stock_value"].sum()), border=True)
    st.metric("Of which slow or dead", rupees(stuck["stock_value"].sum()), border=True)
    st.metric("Waste expected, 7 days", rupees(waste["value"].sum()), border=True)
    st.metric("Products out of stock", int((s["stock"] <= 0).sum()), border=True)

view = st.segmented_control("View", ["On the shelf", "Festival buying", "Waste", "Suppliers", "Reorder rules"], default="On the shelf", required=True,
                            label_visibility="collapsed")
if view == "On the shelf":
    colors = {"moving": "#1A847B", "slow": ui.WARN, "dead": ui.IDLE}
    with st.card("Where the money sits", icon=":material/grid_view:", caption="Box size: money in stock. Teal: moving, amber: slow, grey: dead"):
        tree = [{"name": c, "children": [{"name": r.product, "value": round(r.stock_value), "itemStyle": {"color": colors[r.status]}}
                                         for r in g.itertuples() if r.stock_value > 0]} for c, g in s.groupby("category")]
        st.echarts_chart({"tooltip": {"valueFormatter": ui.RUPEES}, "series": [{
            "type": "treemap", "data": tree, "roam": False, "breadcrumb": {"show": False}, "width": "100%", "height": "100%", "top": 0, "left": 0,
            "label": {"formatter": "{b}", "color": "#ffffff"}, "itemStyle": {"gapWidth": 2, "borderWidth": 0},
            "levels": [{"itemStyle": {"gapWidth": 5}}, {"itemStyle": {"gapWidth": 2}}]}]},
            height=380, alt="Money in stock by product and status", key="stock_map")
    ui.table(s[["product", "status", "stock", "stock_value", "sold_30d", "days_of_cover", "margin_30d", "margin_pct"]],
             dict(stock="0", stock_value="rs", sold_30d="0", days_of_cover="0", margin_30d="rs", margin_pct="pct"),
             labels=dict(sold_30d="Sold in 30 days", days_of_cover="Days it will last", margin_30d="Margin, 30 days", margin_pct="Margin"),
             alt="Stock, speed and margin by product")
elif view == "Festival buying":
    if len(t["plan"]):
        st.caption("Units to buy on top of normal orders for festivals in the next 30 days.")
        d = t["plan"].assign(label=t["plan"]["product"] + " (" + t["plan"]["festival"] + ")")
        d["span"] = d["high"] - d["low"]
        hidden = {"type": "bar", "stack": "range", "encode": {"x": "low", "y": "label"}, "itemStyle": {"color": "transparent"},
                  "tooltip": {"show": False}, "silent": True, "barMaxWidth": 14}
        with st.card("Extra units to buy", icon=":material/celebration:", caption="Bar: 80% range. Dot: best guess"):
            st.echarts_chart({"dataset": {"source": d[["label", "low", "span", "extra_units"]]}, "tooltip": {},
                              "grid": {"left": 8, "right": 24, "top": 8, "bottom": 8, "containLabel": True},
                              "xAxis": {}, "yAxis": {"type": "category", "inverse": True},
                              "series": [hidden, {**hidden, "encode": {"x": "span", "y": "label"}, "itemStyle": {"opacity": 0.45, "color": "#338ced"}},
                                         {"type": "scatter", "name": "Best guess", "symbolSize": 14, "color": "#e76624",
                                          "encode": {"x": "extra_units", "y": "label", "tooltip": ["extra_units"]}}]},
                             height=80 + 44 * len(d), alt="Extra units to buy for each festival product", key="festival_plan")
        ui.table(t["plan"], dict(extra_cost="rs"), alt="Festival buying plan")
    else:
        st.info("No festival in the next 30 days has a clear sales rush in this shop's past data.", icon=":material/event_busy:")
elif view == "Waste":
    if len(waste):
        ui.table(waste, dict(expected="1", low="0", high="0", value="rs"), labels=dict(expected="Expected units", value="Cost"), alt="Expected waste")
    else:
        st.success("Almost no waste expected this week.", icon=":material/check_circle:")
elif view == "Suppliers":
    d = twin["suppliers"].reset_index().sort_values("reliability", ascending=False)
    with st.card("Orders that arrive on time", icon=":material/local_shipping:", caption="Percent of orders within the usual number of days"):
        ui.bar_chart(d, "supplier", "reliability", "Reliability by supplier", unit="%.0f%%", height=260, key="suppliers")
    ui.table(d, dict(usual_days="0", average_days="1", worst_10pct_days="0", late_share="pct", avg_days_late="1", reliability="0"),
             labels=dict(worst_10pct_days="Slowest 1 in 10 (days)", avg_days_late="Days late, when late"), alt="Supplier delivery record")
else:
    st.markdown("When stock falls to **s** days of sales, order up to **S** days of sales. The search looks for a more profitable pair for each product "
                "without tying up more money than the shopkeeper does now.")
    if st.button("Search for better rules", type="primary", icon=":material/search:") or st.session_state.get("searched") == key:
        st.session_state["searched"] = key
        best, comp = ui.better_rule(key, twin)
        a, b = comp.iloc[0], comp.iloc[1]
        with st.grid(4, min_column_width=170):
            st.metric("Profit after costs", rupees(b["profit_after_costs"]), rupees(b["profit_after_costs"] - a["profit_after_costs"]), border=True)
            st.metric("Time out of stock", f"{b['stockout_share']:.1%}", f"{(b['stockout_share'] - a['stockout_share']) * 100:+.1f} points",
                      delta_color="inverse", border=True)
            st.metric("Units wasted", f"{b['wasted_units']:.0f}", f"{b['wasted_units'] - a['wasted_units']:+.0f}", delta_color="inverse", border=True)
            st.metric("Money in stock", rupees(b["avg_stock_value"]), rupees(b["avg_stock_value"] - a["avg_stock_value"]), delta_color="off", border=True)
        both = pd.concat([best, twin["rule"].add_prefix("habit_")], axis=1).reset_index(names="product")
        ui.table(both, {c: "1" for c in both.columns if c != "product"},
                 labels=dict(s_days="New s", S_days="New S", habit_s_days="Habit s", habit_S_days="Habit S"), alt="New and old reorder rules")
