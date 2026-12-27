import pandas as pd
import streamlit as st

import ui

if ui.report("forecast_summary") is None or ui.report("basket_recovery") is None:
    st.warning("No reports yet. Run this first: python -m twin.evaluate", icon=":material/warning:")
    st.stop()
st.caption("All results are on the synthetic shop, where the true answers are known. They show the method works there. They do not prove it works in a real shop.")


def show(name, formats=None, **kw):
    df = ui.report(name)
    ui.table(df, {c: "3" for c in df.select_dtypes("float").columns} | (formats or {}), alt=name.replace("_", " "), **kw)


view = st.segmented_control("Topic", ["Forecast", "Cash", "Prices", "Reordering", "Shoppers and market"], default="Forecast", required=True,
                            label_visibility="collapsed")
if view == "Forecast":
    with st.card("Forecast error, 4 test periods", icon=":material/trending_up:", caption="WAPE: total error as a share of total sales. Lower is better"):
        d = ui.report("forecast_summary")
        d["color"] = [ui.IDLE if "ours" not in m else "#338ced" for m in d["model"]]
        ui.bar_chart(d, "model", "wape", "Our model has the lowest error of the four", unit="%.3f", horizontal=True, height=260, color_column="color",
                     name="WAPE", key="wape")
        st.caption("Even a perfect model that knows the true demand has some error, because customers are random.")
    show("forecast_summary")
    st.subheader("On festival days")
    show("forecast_festival")
    st.subheader("What happens without some inputs?")
    show("forecast_ablation")
elif view == "Cash":
    with st.card("The cash forecast from 20 Oct 2026, against what happened", icon=":material/visibility:", caption="The twin had not seen the real line"):
        b = ui.report("cash_fan")
        d = pd.concat([pd.to_datetime(b["date"]), ui.band_columns(b, "", "p10", "p50", "p90"), b["actual"].rename("What happened")], axis=1)
        real = {"type": "line", "name": "What happened", "showSymbol": False, "lineStyle": {"width": 2.5}, "encode": {"x": "date", "y": "What happened"},
                "markLine": ui.festival_lines(d["date"].min(), d["date"].max())}
        ui.time_chart(d, [*ui.band("", "Forecast (80% range)"), real], "Real cash stayed mostly inside the forecast range", zoom=False, key="fan_check")
    show("cash_fan_check")
    with st.card("Can the warnings be trusted?", icon=":material/verified:", caption="8 other simulated shops, many past dates"):
        d = ui.report("crunch_calibration")
        d = d.assign(**{"Predicted": d["average_warning"], "Really happened": d["really_happened"]})[["warning_level", "Predicted", "Really happened", "checks"]]
        st.echarts_chart({"dataset": {"source": d}, "legend": {"top": 0}, "tooltip": {"trigger": "axis", "valueFormatter": "percent"},
                          "xAxis": {"type": "category", "name": ""}, "yAxis": {"max": 1, "axisLabel": {"formatter": "percent"}},
                          "grid": {"left": 8, "right": 16, "top": 44, "bottom": 8, "containLabel": True},
                          "series": [{"type": "bar", "barMaxWidth": 30, "encode": {"x": "warning_level", "y": c}, "name": c} for c in ("Predicted", "Really happened")]},
                         height=300, alt="Predicted chances roughly match how often dips happened", key="calibration")
    st.caption("Precision: of the warnings given, how many came true. Recall: of the real dips, how many were warned about.")
    show("crunch_scores")
elif view == "Prices":
    with st.card("Price elasticity: estimate against truth", icon=":material/sell:", caption="On the diagonal = perfect"):
        d = ui.report("elasticity_products")[["product", "true", "naive", "controlled", "pooled"]]
        st.echarts_chart({"dataset": {"source": d}, "legend": {"top": 0}, "tooltip": {"formatter": "{@product}<br>True {@true}"},
                          "xAxis": {"name": "True", "nameLocation": "middle", "nameGap": 26, "min": -1.9, "max": 0}, "yAxis": {"name": "Estimated"},
                          "grid": {"left": 40, "right": 24, "top": 48, "bottom": 36, "containLabel": True},
                          "series": [{"type": "scatter", "name": n, "encode": {"x": "true", "y": c}, "symbolSize": 11, "symbol": m}
                                     for c, n, m in (("pooled", "Pooled (ours)", "circle"), ("naive", "Naive", "triangle"), ("controlled", "Controlled", "rect"))]
                          + [{"type": "line", "name": "Perfect", "data": [[-1.9, -1.9], [0, 0]], "showSymbol": False, "color": ui.IDLE,
                              "lineStyle": {"type": "dashed", "width": 1}, "tooltip": {"show": False}}]},
                         height=400, alt="Pooled estimates lie closest to the diagonal", key="elasticity")
    show("elasticity_recovery")
    st.subheader("Recommended prices against fixed prices")
    st.caption("Chosen with estimated elasticities, judged with the true ones.")
    show("pricing_comparison", dict(profit_90d="rs", lowest_typical_cash="rs", wasted_units="0"))
    show("pricing_limits")
elif view == "Reordering":
    st.caption("Searched rules against the shopkeeper's habit, on fresh random futures.")
    show("reorder_comparison", dict(profit_after_costs="rs", lost_units="0", wasted_units="0", avg_stock_value="rs"))
    show("reorder_rules", height=600, labels=dict(s_days="New s", S_days="New S", habit_s_days="Habit s", habit_S_days="Habit S"))
else:
    for title, text, name in (
            ("Customer types", "Agreement 1.0 means every customer landed in the right group. The made-up types are quite distinct; real ones are messier.", "customer_segments"),
            ("Customers who left", "Comparing with each person's own habit gives fewer false alarms than a fixed number of days.", "customer_churn"),
            ("Products bought together", "Five links were planted in the data. Plain lift is fooled by shopper types.", "basket_recovery"),
            ("Busy hours", "The last four weeks were hidden and predicted. Hourly counts are small, so some error always remains.", "footfall_backtest"),
            ("New products", "Each of our own products was hidden in turn and predicted from the neighbours.", "new_product_test"),
            ("Ranking of new products", "1.0 would mean the same order as the true profit.", "new_product_ranking")):
        st.subheader(title)
        st.caption(text)
        show(name)
