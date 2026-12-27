import pandas as pd
import streamlit as st

import ui
from twin import explain, montecarlo
from twin.explain import rupees

key, twin = ui.current()
run, s = ui.base_run(key, twin)

START = dict(w_boost=1.0, w_delay=0, w_target="All products", w_price=0, w_emi=0, w_shock=0, w_days=14)
PRESETS = {
    ":material/celebration: Huge festival": dict(w_boost=2.0),
    ":material/local_shipping: Transport strike": dict(w_delay=4),
    ":material/account_balance: New loan": dict(w_emi=8000),
    ":material/trending_down: Two bad weeks": dict(w_shock=-30, w_days=14),
    ":material/warning: Everything goes wrong": dict(w_delay=2, w_emi=5000, w_shock=-20, w_days=21),
}
for name, value in START.items():
    st.session_state.setdefault(name, value)


def use_preset(values):
    st.session_state.update({**START, **values})


@st.fragment
def what_if():
    st.markdown("Pick a story or move the controls. Both sides use the same simulated customers, so the difference comes only from your change.")
    with st.container(horizontal=True):
        for label, values in PRESETS.items():
            st.button(label, on_click=use_preset, args=(values,), key=f"preset_{label}")
        st.button("Reset", icon=":material/restart_alt:", type="tertiary", on_click=use_preset, args=({},), key="preset_reset")

    controls, result = st.columns([1, 2.4])
    with controls.card("Your changes", icon=":material/tune:"):
        boost = st.slider("Festival rush compared with expected", 0.0, 3.0, step=0.25, format="%.2fx", key="w_boost")
        delay = st.slider("Suppliers late by (days)", 0, 7, key="w_delay")
        shock = st.slider("Sales change", -60, 60, step=5, format="%d%%", key="w_shock")
        days = st.slider("...for this many days", 1, 90, key="w_days", disabled=shock == 0)
        emi = st.number_input("New loan EMI (Rs a month)", 0, 100000, step=1000, key="w_emi")
        groups = ["All products"] + sorted(twin["products"]["category"].unique()) + twin["names"]
        if st.session_state["w_target"] not in groups:
            st.session_state["w_target"] = "All products"
        target = st.selectbox("Change the price of", groups, key="w_target")
        change = st.slider("Price change", -20, 20, format="%d%%", key="w_price")

    prices, capped = {}, []
    if change:
        for p in twin["names"]:
            if target not in ("All products", p, twin["products"]["category"][p]):
                continue
            now, mrp = twin["current_price"][p], twin["products"]["mrp"][p]
            new = now * (1 + change / 100)
            if new > mrp:                               # even a what-if may not go above the printed MRP
                capped.append(p)
                new = max(mrp, 0)
            prices[p] = new / now - 1
    args = dict(festival_boost=boost, delay_days=delay, new_emi=float(emi), demand_shock=shock / 100, shock_days=days if shock else 0,
                price_change=tuple(prices.items()))
    changed = bool(boost != 1 or delay or change or emi or shock)

    with result:
        w = ui.scenario_run(key, tuple(args.items()), twin) if changed else s
        with st.grid(3, min_column_width=150):
            st.metric("Out-of-cash risk", f"{w['crunch_probability']:.0%}",
                      f"{(w['crunch_probability'] - s['crunch_probability']) * 100:+.0f} points", delta_color="inverse", border=True)
            st.metric("Lowest typical cash", rupees(w["lowest_p50"]), rupees(w["lowest_p50"] - s["lowest_p50"]), border=True)
            st.metric("Left after all costs", rupees(w["profit"]), rupees(w["profit"] - s["profit"]), border=True,
                      help="90 days of sales minus goods, waste and fixed costs. Fixed costs include what the owner takes out to live on.")
        if capped:
            st.warning(f"Capped at the MRP: {', '.join(capped[:6])}{' and others' if len(capped) > 6 else ''}.", icon=":material/block:")
        with st.card("Cash over the next 90 days", icon=":material/show_chart:"):
            b, c = s["band"], w["band"]
            data = pd.concat([b[["date"]], ui.band_columns(b, "now ", "p10", "p50", "p90"), ui.band_columns(c, "what if ", "p10", "p50", "p90")], axis=1)
            series = ui.band("now ", "As things stand") + (ui.band("what if ", "With your changes") if changed else [])
            series[2]["markLine"] = ui.festival_lines(b["date"].min(), b["date"].max())
            ui.time_chart(data, series, "Cash range as things stand and with your changes", height=430, zoom=False, key="fan")
    if changed:
        with st.expander("Every number, side by side", icon=":material/table_chart:"):
            t = montecarlo.compare(s, w)
            share = t["measure"].str.contains("Chance|Share")
            text = t[["measure"]].copy()
            for col in ("normal", "what_if", "change"):
                text[col] = [f"{v:.1%}" if p else f"{v:,.0f}" for v, p in zip(t[col], share)]
            ui.table(text, labels=dict(normal="As things stand", what_if="With your changes"), alt="Scenario comparison")


what_if()
st.info(explain.crunch_reason(twin, run, s), title="Why cash gets tight, as things stand", icon=":material/lightbulb:")
