import streamlit as st

import ui
from twin import footfall

key, twin = ui.current()
ui.need(twin, "bills", "It holds the hour of each bill.")
model, counts = ui.busy_hours(key, twin)
a, b = st.columns(2)
minutes = a.slider("Minutes to serve one customer", 1.0, 10.0, 4.0, 0.5)
wait = b.slider("Longest average wait you accept (minutes)", 0.5, 10.0, 2.0, 0.5)
plan = footfall.staffing_plan(model, twin["today"], minutes, wait)
week = list(dict.fromkeys(plan["day"]))
hours = sorted(plan["hour"].unique())
peak = plan.loc[plan["expected"].idxmax()]


def clock(h):
    return f"{(h - 1) % 12 + 1} {'am' if h < 12 else 'pm'}"


need, always = int(plan["staff"].sum()), int(plan["staff"].max()) * len(plan)
with st.grid(4, min_column_width=180):
    st.metric("Busiest hour", f"{peak['day'][:3]}, {clock(peak['hour'])}", border=True)
    st.metric("Bills in that hour", f"{peak['expected']:.0f}", border=True)
    st.metric("Most people needed at once", int(plan["staff"].max()), border=True)
    st.metric("Counter hours this week", need, border=True, help=f"Keeping the busiest-hour team all day would take {always} hours.")

view = st.segmented_control("Show", ["Bills per hour", "People needed"], default="Bills per hour", required=True)
col = "expected" if view == "Bills per hour" else "staff"
with st.card(view, icon=":material/schedule:", caption="The coming week"):
    cells = [[hours.index(r.hour), week.index(r.day), round(float(getattr(r, col)), 1)] for r in plan.itertuples()]
    st.echarts_chart({
        "grid": {"left": 8, "right": 8, "top": 8, "bottom": 56, "containLabel": True},
        "xAxis": {"type": "category", "data": [clock(h) for h in hours]}, "yAxis": {"type": "category", "data": week, "inverse": True},
        "visualMap": {"min": min(c[2] for c in cells), "max": max(c[2] for c in cells), "orient": "horizontal", "left": "center", "bottom": 0,
                      "calculable": True, "dimension": 2, "precision": 0},
        "series": [{"type": "heatmap", "data": cells, "label": {"show": True, "formatter": "{@[2]}"},
                    "itemStyle": {"borderRadius": 4}}]},
        height=400, alt=f"{view} for each day and hour. Busiest: {peak['day']}, {clock(peak['hour'])}", key="heat")
with st.card("One day, hour by hour", icon=":material/today:"):
    day = st.pills("Day", week, default=week[0], required=True, label_visibility="collapsed")
    d = plan[plan["day"] == day]
    d = d.assign(time=[clock(h) for h in d["hour"]], bills=d["expected"].round(1), waiting=d["wait"].round(1))
    ui.bar_chart(d, "time", "bills", f"Expected bills on {day}", unit="%.1f bills", height=260, key="one_day")
    busy = d[d["staff"] > 1]
    st.markdown(f"One person is enough all day on {day}." if busy.empty else
                f"More than one person is needed at: **{', '.join(busy['time'])}**. The average wait then stays under {d['wait'].max():.1f} minutes.")
