import json
import os

import numpy as np
import pandas as pd
import streamlit as st

import ui

key, twin = ui.current()
run, _ = ui.base_run(key, twin)
t = ui.tables(key, twin)
names, story, level = twin["names"], run["story"], twin["forecast"]["mean"][:7].mean(0)
md = t["markdown"].groupby("product").agg(days=("days_left", "min"), lost=("unsold_without", "sum"), pct=("discount_pct", "max"))

items = {}
for j, p in enumerate(names):
    dead = t["stock"].loc[p, "status"] == "dead"
    today = float(twin["stock0"][p])
    soon = p in md.index and md["days"][p] <= 2 and md["lost"][p] >= 0.5
    first = "dead" if dead else "expiring" if soon else "low" if today <= twin["rule"]["s_days"][p] * level[j] else "ok"
    later = np.where(dead, "dead", np.where(story["expiring"][:, j], "expiring", np.where(story["low"][:, j], "low", "ok")))
    full = max(1.0, twin["rule"]["S_days"][p] * level[j])
    items[p] = dict(name=p, full=full, perDay=float(max(level[j], 0.01)), stock=[int(today)] + story["stock"][:, j].astype(int).tolist(),
                    status=[first] + later.tolist(), markdown=f"Markdown {md['pct'][p]:.0%}" if p in md.index and md["pct"][p] >= 0.005 else "")

with open(os.path.join(ui.HERE, "shop_layout.json"), encoding="utf-8") as f:
    layout = json.load(f)["shelves"]
shelves = [dict(name=s["name"], items=[items[p] for p in s["products"] if p in items]) for s in layout]
shelves = [s for s in shelves if s["items"]]
placed = {p for s in layout for p in s["products"]}
rest = [items[p] for p in names if p not in placed]                 # uploaded shops may have other products
shelves += [dict(name="Other", items=rest[k:k + 6]) for k in range(0, len(rest), 6)]
dates = [twin["today"], *run["dates"]]
festivals = {f"{pd.Timestamp(d):%Y-%m-%d}": n for n, d, _, _ in ui.FESTIVALS}
data = dict(shelves=shelves[:6], dark=st.context.theme.type == "dark", cash=[round(twin["cash0"])] + run["cash"][0].round().astype(int).tolist(),
            days=[f"{d:%a %d %b %Y}" for d in dates], festivals=[festivals.get(f"{d:%Y-%m-%d}", "") for d in dates])
with open(os.path.join(ui.HERE, "shop3d.html"), encoding="utf-8") as f:
    page = f.read()
st.iframe(page.replace("__DATA__", json.dumps(data).replace("<", "\\u003c")), height=640, alt="3D shop with shelves coloured by stock level")
st.caption("Illustrative layout: the real floor plan is not in the data. Press play to watch **one** of the 1,000 simulated futures, not a prediction of exact days.")
with st.expander("Today's shelves as a table", icon=":material/table_chart:"):
    words = dict(ok="Healthy", low="Low or empty", expiring="May expire within 2 days", dead="Dead stock")
    ui.table(pd.DataFrame([dict(product=i["name"], status=words[i["status"][0]], stock=i["stock"][0], days_left=i["stock"][0] / i["perDay"],
                                markdown=i["markdown"]) for i in items.values()]), dict(days_left="1"), labels=dict(days_left="Days it will last"),
             alt="Shelf status by product")
