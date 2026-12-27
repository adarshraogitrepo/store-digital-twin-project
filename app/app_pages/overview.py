import pandas as pd
import streamlit as st

import ui
from twin import explain
from twin.explain import rupees

key, twin = ui.current()
run, s = ui.base_run(key, twin)
t = ui.tables(key, twin)
panel = twin["panel"]
sales = (panel.qty * panel.price).sum(axis=1)
profit = sales - (panel.qty * twin["cost"]).sum(axis=1)
now, before = sales.tail(30).sum(), sales.iloc[-60:-30].sum()
margin, margin_before = profit.tail(30).sum() / now, profit.iloc[-60:-30].sum() / before
cash = twin["cash_history"]

st.caption(f"The shop on {twin['today']:%A, %d %B %Y}")
with st.grid(4, min_column_width=190):
    st.metric("Cash today", rupees(twin["cash0"]), f"{rupees(twin['cash0'] - cash.iloc[-31])} in 30 days", border=True, icon=":material/payments:",
              chart_data=cash.tail(60).round().tolist(), chart_type="area", height="stretch")
    st.metric("Sales, last 30 days", rupees(now), f"{now / before - 1:+.1%} on the 30 before", border=True, icon=":material/shopping_bag:",
              chart_data=sales.tail(60).round().tolist(), chart_type="bar", height="stretch")
    st.metric("Gross margin", f"{margin:.1%}", f"{(margin - margin_before) * 100:+.1f} points", border=True, icon=":material/percent:",
              chart_data=(profit / sales).tail(60).round(3).tolist(), height="stretch")
    st.metric("Units sold, last 7 days", f"{panel.qty.tail(7).sum().sum():,.0f}",
              f"{panel.qty.tail(7).sum().sum() / panel.qty.iloc[-14:-7].sum().sum() - 1:+.1%} on the week before", border=True,
              icon=":material/shopping_cart:", chart_data=panel.qty.sum(axis=1).tail(60).tolist(), chart_type="bar", height="stretch")

left, right = st.columns([2, 3])
with left.card("Risk of running out of cash", icon=":material/speed:", caption="Next 90 days"):
    ui.gauge(s["crunch_probability"], key="risk_gauge")
    st.caption("Share of 1,000 simulated futures where cash falls below zero at least once.")
with right.card("What needs attention", icon=":material/notifications_active:", caption="Worst first"):
    icons = {"Cash": ("payments", "red"), "Festival": ("celebration", "violet"), "Dead stock": ("inventory", "gray"),
             "Waste": ("delete", "orange"), "Supplier": ("local_shipping", "blue")}
    for kind, text in explain.alerts(twin, s, t["waste"], t["stock"], twin["suppliers"])[:4]:
        icon, color = icons[kind]
        st.markdown(f":{color}-badge[:material/{icon}: {kind}] {text}")

with st.card("Cash: what happened, and what may come", icon=":material/show_chart:", caption="Drag the bar below the chart to zoom"):
    b = s["band"]
    data = pd.concat([pd.DataFrame({"date": cash.index, "Cash so far": cash.to_numpy()}).tail(150),
                      pd.concat([b[["date"]], ui.band_columns(b, "", "p10", "p50", "p90")], axis=1)], ignore_index=True)
    past = {"type": "line", "name": "Cash so far", "showSymbol": False, "lineStyle": {"width": 2.5}, "encode": {"x": "date", "y": "Cash so far"},
            "color": ui.IDLE, "markLine": ui.festival_lines(data["date"].min(), data["date"].max())}
    ui.time_chart(data, [past, *ui.band("", "Forecast (80% range)")], "Past cash and the range of simulated futures", key="cash_story")
    st.info(explain.crunch_reason(twin, run, s), icon=":material/lightbulb:")
