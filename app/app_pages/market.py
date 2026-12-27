import streamlit as st

import ui
from twin.explain import rupees

key, twin = ui.current()
ui.need(twin, "peers", "It holds what nearby shops sell, how much, and at what price.")
new, bench, shops = ui.nearby(key, twin)
st.caption(f"Compared with {shops} made-up neighbouring shops. Their sales are scaled to our size and to how strong we are in each category.")
view = st.segmented_control("View", ["What to stock next", "Our prices", "Our sales"], default="What to stock next", required=True,
                            label_visibility="collapsed")
if view == "What to stock next":
    with st.grid(3, min_column_width=230):
        for i, r in enumerate(new.head(3).itertuples()):
            with st.card(r.product, icon=f":material/counter_{i + 1}:", caption=f"{r.category.capitalize()}, sold by {r.sold_by} of {shops} shops"):
                st.metric("Expected profit a month", rupees(r.profit_per_month), label_visibility="visible")
                st.markdown(f"About {r.units_per_day:.1f} a day ({r.low:.1f} to {r.high:.1f}). "
                            f"Try **{r.first_order} units** first, for {rupees(r.first_order_cost)}.")
    with st.card("All ideas", icon=":material/add_business:", caption="Expected profit a month"):
        ui.bar_chart(new, "product", "profit_per_month", "New products by expected monthly profit", unit=ui.RUPEES, horizontal=True,
                     height=60 + 26 * len(new), name="Profit a month", key="new_products")
    ui.table(new.drop(columns=["profit_per_month"]), dict(units_per_day="1", low="1", high="1", price="rs2", cost="rs2", margin_pct="pct", first_order_cost="rs"),
             labels=dict(margin_pct="Margin", first_order="Trial order (units)", first_order_cost="Trial cost", units_per_day="Units a day"), alt="New product ideas")
    st.caption("The trial order is one week of the low estimate. It does not count customers who would switch from something we already sell.")
elif view == "Our prices":
    d = bench.sort_values("price_gap", ascending=False)
    d = d.assign(color=[ui.BAD if g > 0.05 else ui.GOOD if g < -0.02 else ui.IDLE for g in d["price_gap"]], gap=(d["price_gap"] * 100).round(1))
    with st.card("Our price against the middle neighbour", icon=":material/balance:", caption="Red: over 5% dearer. Green: over 2% cheaper"):
        ui.bar_chart(d, "product", "gap", "Price gap by product", unit="%+.1f%%", horizontal=True, height=60 + 24 * len(d), color_column="color",
                     name="Price gap", key="price_gap")
    ui.table(d[["product", "our_price", "peer_price", "price_gap"]], dict(our_price="rs2", peer_price="rs2", price_gap="pct"),
             labels=dict(peer_price="Neighbours' price", price_gap="Gap"), alt="Price comparison")
else:
    odd = bench[bench["unusual"]]
    for r in odd.itertuples():
        better = r.sales_gap > 0
        st.markdown(f":{'green' if better else 'red'}-badge[{r.product}] sells {r.our_units:.1f} a day. A shop like ours would sell about {r.expected_units:.1f}.")
    d = bench.assign(gap=(bench["sales_gap"] * 100).round(0), color=[ui.GOOD if g > 0 else ui.BAD for g in bench["sales_gap"]])
    with st.card("Our sales against what a shop like ours should sell", icon=":material/leaderboard:", caption="Zero means exactly as expected"):
        ui.bar_chart(d, "product", "gap", "Sales gap by product", unit="%+.0f%%", horizontal=True, height=60 + 24 * len(d), color_column="color",
                     name="Sales gap", key="sales_gap")
