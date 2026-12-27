import pandas as pd
import streamlit as st

import ui
from twin import explain

key, twin = ui.current()
names = twin["names"]
with st.container(horizontal=True, vertical_alignment="bottom"):
    name = st.selectbox("Product", names, index=names.index("Sweets box 250g") if "Sweets box 250g" in names else 0, width=320)
    days = st.segmented_control("Days ahead", [14, 30, 60, 90], default=30, required=True)

f = twin["forecast_long"]
f = f[(f["product"] == name) & (f["date"] <= twin["today"] + pd.Timedelta(days=days))].reset_index(drop=True)
f["ahead"] = (f["date"] - twin["today"]).dt.days
past = twin["panel"].qty[name].tail(75)
empty = twin["panel"].stockout[name].tail(75)
with st.card(name, icon=":material/trending_up:", caption=f"{f['q50'].sum():,.0f} units expected in {days} days"):
    data = pd.concat([pd.DataFrame({"date": past.index, "Sold": past.to_numpy(), "Ran out of stock": past.where(empty).to_numpy()}),
                      pd.concat([f[["date"]], ui.band_columns(f, "", "q10", "q50", "q90")], axis=1)], ignore_index=True)
    sold = {"type": "line", "name": "Sold", "showSymbol": False, "encode": {"x": "date", "y": "Sold"}, "color": ui.IDLE,
            "markLine": ui.festival_lines(data["date"].min(), data["date"].max())}
    gone = {"type": "scatter", "name": "Ran out of stock", "symbolSize": 9, "encode": {"x": "date", "y": "Ran out of stock"}, "color": ui.BAD}
    ui.time_chart(data, [sold, *ui.band("", "Forecast (80% range)"), gone], f"Past sales and forecast for {name}", unit="%,.0f units",
                  axis="plain", key="product_forecast")
    st.caption("The shaded range should hold the real sales about 8 days in 10. Past 14 days the forecast is rougher.")

with st.card("Why this forecast?", icon=":material/psychology:", caption="Pick a day"):
    pick = st.slider("Days ahead to explain", 1, int(days), int(f.loc[f["q50"].idxmax(), "ahead"]))
    reasons, level = explain.forecast_drivers(twin, name, pick, top=5)
    row = f[f["ahead"] == pick].iloc[0]
    st.markdown(f"**{row['date']:%A %d %B}:** about **{row['q50']:.0f} units** (80% range {row['q10']:.0f} to {row['q90']:.0f}). "
                f"The usual level is {level:.1f} a day.")
    if reasons:
        d = pd.DataFrame(reasons, columns=["reason", "units"])
        d["reason"] = d["reason"].str[0].str.upper() + d["reason"].str[1:]
        d["color"] = [ui.GOOD if u >= 0 else ui.BAD for u in d["units"]]
        ui.bar_chart(d, "reason", "units", "How much each reason adds or removes", unit="%+.1f units", horizontal=True, height=60 + 34 * len(d),
                     color_column="color", name="Effect", key="drivers")
        st.caption("Bars to the right add units, bars to the left remove them.")
    else:
        st.caption("Nothing unusual: the forecast is close to the usual level.")
