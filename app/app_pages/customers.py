import streamlit as st

import ui
from twin.explain import rupees

key, twin = ui.current()
ui.need(twin, "bills", "It holds one line per product on each bill, with the customer's name or number if known.")
people, groups, pairs = ui.shoppers(key, twin)
if people is None:
    st.info("Customer groups need at least 20 named customers with 4 visits each. Your bills have fewer, so only products bought together are shown.",
            icon=":material/groups:")
    top = pairs.sort_values("lift", ascending=False).head(15)
    ui.table(top[["if_buys", "also_buys", "bills", "confidence", "lift"]], dict(confidence="pct", lift="1"),
             labels=dict(if_buys="Bills with", also_buys="Often also have", bills="Bills with both", confidence="How often", lift="Times chance"),
             alt="Products bought together")
    st.stop()
lost = people[people["at_risk"]].sort_values("spend_per_month", ascending=False)
with st.grid(4, min_column_width=180):
    st.metric("Named regulars", len(people), border=True)
    st.metric("Kinds of customer", len(groups), border=True)
    st.metric("May have left", len(lost), border=True)
    st.metric("Monthly sales at stake", rupees(lost["spend_per_month"].sum()), border=True)

view = st.segmented_control("View", ["Customer types", "May have left", "Bought together"], default="Customer types", required=True,
                            label_visibility="collapsed")
if view == "Customer types":
    with st.card("Every dot is a customer", icon=":material/groups:", caption="Groups found by k-means clustering, not typed in by hand"):
        d = people[["customer", "segment", "visits_per_month", "spend_per_visit"]].round(1)
        parts = list(groups["segment"])
        st.echarts_chart({
            "dataset": [{"source": d}] + [{"transform": {"type": "filter", "config": {"dimension": "segment", "=": g}}} for g in parts],
            "legend": {"top": 0}, "tooltip": {"formatter": "{@customer}<br>{@visits_per_month} visits a month<br>Rs {@spend_per_visit} a visit"},
            "grid": {"left": 40, "right": 24, "top": 48, "bottom": 44, "containLabel": True},
            "xAxis": {"name": "Visits a month", "nameLocation": "middle", "nameGap": 28},
            "yAxis": {"name": "Rs spent a visit", "nameLocation": "middle", "nameGap": 48},
            "series": [{"type": "scatter", "name": g, "datasetIndex": i + 1, "symbolSize": 11, "itemStyle": {"opacity": 0.8},
                        "encode": {"x": "visits_per_month", "y": "spend_per_visit"}} for i, g in enumerate(parts)]},
            height=420, alt="Customers by visits and spending, in clear groups", key="segments")
    st.caption("Groups that overlap here differ in what they buy, which the clustering also looks at.")
    with st.grid(3, min_column_width=240):
        for g in groups.itertuples():
            with st.card(g.segment, icon=":material/person:", caption=f"{g.customers} customers"):
                st.markdown(f"**{g.visits_per_month:.0f}** visits a month, **{rupees(g.spend_per_visit)}** each  \n"
                            f"Worth **{rupees(g.spend_per_month)}** a month"
                            + (f"  \nBuys {g.fresh_share:.0%} fresh, {g.home_share:.0%} home, {g.treat_share:.0%} treats"
                               if g.fresh_share + g.home_share + g.treat_share > 0 else ""))
elif view == "May have left":
    st.markdown("Compared with **their own habit**: 10 silent days is odd for a daily shopper but normal for a monthly one.")
    ui.table(lost[["customer", "segment", "usual_gap", "days_silent", "last", "spend_per_month"]].assign(last=lost["last"].dt.date),
             dict(usual_gap="1", days_silent="0", spend_per_month="rs"),
             labels=dict(usual_gap="Usually comes every (days)", days_silent="Silent for (days)", last="Last visit", spend_per_month="Monthly spend"),
             alt="Regular customers who may have left")
else:
    top = pairs[pairs["real"]]
    ours = st.toggle("Compare within the same kind of shopper", value=True,
                     help="Monthly shoppers buy both shampoo and atta, so the two look linked even though they are not. This removes that effect.")
    d = top if ours else pairs.sort_values("lift", ascending=False).head(12)
    col = "true_lift" if ours else "lift"
    with st.card("Products that go together", icon=":material/hub:", caption="Thicker line: stronger link"):
        nodes = sorted(set(d["if_buys"]) | set(d["also_buys"]))
        cats = sorted(twin["products"]["category"][nodes].unique()) if nodes else []
        st.echarts_chart({"legend": {"top": 0}, "tooltip": {}, "series": [{
            "type": "graph", "layout": "force", "roam": "move", "draggable": True, "force": {"repulsion": 230, "gravity": 0.16, "edgeLength": 100}, "top": 60, "bottom": 30,
            "categories": [{"name": c} for c in cats], "label": {"show": True, "position": "bottom"},
            "data": [{"name": n, "symbolSize": 30, "category": cats.index(twin["products"]["category"][n])} for n in nodes],
            "links": [{"source": r["if_buys"], "target": r["also_buys"], "value": round(r[col], 1),
                       "lineStyle": {"width": min(12, 2 + 2 * (r[col] - 1)), "opacity": 0.55}} for _, r in d.iterrows()]}]},
            height=480, alt="Network of products bought together", key=f"basket_{ours}")
    if not ours:
        st.warning("Many of these links only mean that the same kind of person buys both.", icon=":material/info:")
    for _, r in d.head(5).iterrows():
        st.markdown(f"- Of the bills with **{r['if_buys']}**, {r['confidence']:.0%} also have **{r['also_buys']}**: {r[col]:.1f} times what chance gives. "
                    + ("Keep them close, or offer them together." if ours else ""))
