"""Runs every check and writes tables (CSV) and charts (PNG) to reports/.

  python -m twin.evaluate            everything (a few minutes)
  python -m twin.evaluate --quick    fewer simulated shops for the cash-warning check
  python -m twin.evaluate --only shoppers            baskets, customers, footfall, new products
  python -m twin.evaluate --only reorder pricing     just these parts
"""
import argparse
import json
import os
import time

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from .build import DATA, DEMO_DATES, DIWALI, LATEST, MODELS, REPORTS, load_or_build, twin_path
from .data_gen import generate
from .elasticity import estimate
from .features import FESTIVAL_FEATURES, PRICE_FEATURES, History
from .forecast import backtest, pinball, wape
from .io import build_panel, load_folder
from .montecarlo import calibration_data, calibration_scores, summarise
from .pricing import check_limits, recommend
from .reorder import compare_rules, search_rule, stock_report
from .simulator import LONG_LIFE, Scenario, simulate

BLUE, ORANGE, GREY = "#257de0", "#f47230", "#8a8a86"


def save(df, name):
    df.to_csv(os.path.join(REPORTS, f"{name}.csv"), index=False)
    print(f"\n--- {name}\n{df.round(3).to_string(index=False)}")


def figure(name, title, xlabel, ylabel, size=(7, 4.2)):
    fig, ax = plt.subplots(figsize=size)
    ax.set(title=title, xlabel=xlabel, ylabel=ylabel)
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(alpha=0.25)

    def done():
        fig.tight_layout()
        fig.savefig(os.path.join(REPORTS, f"{name}.png"), dpi=130)
        plt.close(fig)
    return ax, done


def eval_forecast(hist, truth):
    scores, preds = backtest(hist)
    save(scores, "forecast_folds")
    summary = scores.drop(columns=["fold", "period"]).groupby("model").mean().sort_values("wape").reset_index()
    p = preds.merge(truth[["date", "product", "true_lambda"]], on=["date", "product"])
    best = pd.DataFrame([dict(model="Perfect knowledge (limit)", wape=wape(p["y"], p["true_lambda"]))])
    save(pd.concat([summary, best], ignore_index=True), "forecast_summary")

    window = p["lift"] > 1
    rows = [("All days", p), ("Products with a known festival rush", p[window]), ("All other days", p[~window])]
    save(pd.DataFrame([dict(days=n, rows=len(g), wape_ours=wape(g["y"], g["q50"]), wape_28_day=wape(g["y"], g["28-day average"]),
                            wape_last_week=wape(g["y"], g["Same day last week"]),
                            error_vs_true_demand=wape(g["true_lambda"], g["q50"])) for n, g in rows]), "forecast_festival")
    by = p.groupby("product").apply(lambda g: pd.Series(dict(
        wape=wape(g["y"], g["q50"]), coverage_80=((g["y"] >= g["q10"]) & (g["y"] <= g["q90"])).mean())), include_groups=False)
    save(by.reset_index().sort_values("wape"), "forecast_by_product")

    ax, done = figure("forecast_wape", "Forecast error, 4 test periods (lower is better)", "WAPE", "")
    order = summary.sort_values("wape", ascending=False)
    bars = ax.barh(order["model"], order["wape"], color=[BLUE if "ours" in m else GREY for m in order["model"]])
    ax.bar_label(bars, fmt="%.3f", padding=3)
    ax.axvline(best["wape"][0], color=ORANGE, ls="--")
    ax.set_ylim(-0.6, 4.0)
    ax.text(best["wape"][0], 3.65, " Best possible: true demand known", color="#444444", fontsize=9)
    done()

    rows = [dict(version="Full model", **scores[scores["model"].str.contains("ours")].mean(numeric_only=True).drop("fold"))]
    rows[0]["wape_on_festival_rows"] = wape(p["y"][window], p["q50"][window])
    for name, drop in (("Without festival features", FESTIVAL_FEATURES), ("Without price features", PRICE_FEATURES)):
        s, q = backtest(hist, drop=drop, with_baselines=False)
        rows.append(dict(version=name, **s.mean(numeric_only=True).drop("fold"),
                         wape_on_festival_rows=wape(q["y"][q["lift"] > 1], q["q50"][q["lift"] > 1])))
    save(pd.DataFrame(rows), "forecast_ablation")


def eval_elasticity(panel, true):
    t = estimate(panel)
    t["true"] = true
    save(t.drop(columns="used").reset_index(), "elasticity_products")
    rows = []
    for col, label in (("naive", "(a) Naive"), ("controlled", "(b) With controls"), ("pooled", "(c) Controls + pooling")):
        err = (t[col] - t["true"]).abs()
        rows.append(dict(method=label, mean_abs_error=err.mean(), festival_items_error=err[t["category"] == "festival"].mean(),
                         other_items_error=err[t["category"] != "festival"].mean(), worst_error=err.max()))
    save(pd.DataFrame(rows), "elasticity_recovery")
    ax, done = figure("elasticity_recovery", "Elasticity: estimate against the truth", "True elasticity", "Estimated elasticity", (6, 5))
    lo, hi = -2.6, 2.4
    ax.plot([lo, 0], [lo, 0], color="black", lw=1, label="Perfect")
    for col, c, m in (("naive", ORANGE, "x"), ("controlled", GREY, "o"), ("pooled", BLUE, "o")):
        ax.scatter(t["true"], t[col], color=c, marker=m, s=34, label=col.capitalize(), zorder=3)
    ax.set(xlim=(-1.9, 0), ylim=(lo, hi))
    ax.legend(frameon=False)
    done()


def eval_warnings(shops):
    cal = calibration_data(shops)
    save(cal[["shop", "date", "limit", "probability", "happened", "lowest_actual", "lowest_predicted"]], "crunch_raw")
    save(calibration_scores(cal), "crunch_scores")
    bins = pd.cut(cal["probability"], [-0.01, 0.1, 0.3, 0.5, 0.7, 0.9, 1.0],
                  labels=["0-10%", "10-30%", "30-50%", "50-70%", "70-90%", "90-100%"])
    table = cal.groupby(bins, observed=True).agg(checks=("happened", "size"), average_warning=("probability", "mean"),
                                                 really_happened=("happened", "mean")).reset_index(names="warning_level")
    save(table, "crunch_calibration")
    ax, done = figure("crunch_calibration", "Cash warnings: predicted chance against reality",
                      "Predicted chance of a dip", "Share of times it really happened", (6, 4.6))
    ax.plot([0, 1], [0, 1], color=GREY, ls="--", label="Perfectly honest warnings")
    ax.plot(table["average_warning"], table["really_happened"], "o-", color=BLUE, label="This model")
    for r in table.itertuples():
        ax.annotate(f"n={r.checks}", (r.average_warning, r.really_happened), xytext=(5, -11), textcoords="offset points", fontsize=8)
    ax.legend(frameon=False)
    done()


def eval_reorder(twin):
    best = search_rule(twin)
    save(best.join(twin["rule"].add_prefix("habit_")).reset_index(names="product"), "reorder_rules")
    save(compare_rules(twin, best), "reorder_comparison")


def overstocked(twin, products, days=60):
    twin = dict(twin, stock0=twin["stock0"].copy(), lots=list(twin["lots"]))
    for p in products:
        j = twin["names"].index(p)
        add = float(round(days * twin["panel"].qty[p].tail(30).mean() - twin["stock0"][p]))
        twin["stock0"][p] += add
        twin["lots"].append((j, LONG_LIFE, add))
    return twin


def eval_pricing(twins, true):
    """Prices are chosen with ESTIMATED elasticities but judged with the TRUE ones."""
    rows, broken, checked = [], [], 0
    # stress test: the same shop, but with 60 days of stock of four products stuck on the shelf
    stuck = ["Tea powder 250g", "Toothpaste", "Chocolate bar", "Dry fruits pack"]
    twins = dict(twins, **{f"{DIWALI}, overstocked": overstocked(twins[DIWALI], stuck)})
    for label, twin in twins.items():
        report = stock_report(twin)
        slow = tuple(report.index[report["status"] != "moving"])
        dead = tuple(report.index[report["status"] == "dead"])
        plans = {"Fixed prices": Scenario()}
        for mode, name in ((False, "Recommended prices"), (True, "Recommended, cash-aware")):
            t = recommend(twin, mode, slow)
            broken += check_limits(t, twin["products"])
            checked += len(t)
            change = dict(zip(t["product"], t["change_pct"]))
            plans[name] = Scenario(price_change=change, clearing=slow if mode else (),
                                   pause_reorder=dead if mode else ())
        for name, sc in plans.items():
            r = simulate(twin, 500, 90, seed=77, scenario=sc, elasticity=true)
            s = summarise(r)
            rows.append(dict(start=label, policy=name, profit_90d=s["profit"], crunch_probability=s["crunch_probability"],
                             lowest_typical_cash=s["lowest_p50"], wasted_units=s["wasted_units"], stockout_share=s["stockout_share"]))
    save(pd.DataFrame(rows), "pricing_comparison")
    save(pd.DataFrame([dict(price_recommendations_checked=checked, broken_limits=len(broken))]), "pricing_limits")


def eval_shoppers(twin):
    """Baskets, customer types, lost customers, footfall and new products, each against the hidden truth."""
    from scipy.stats import spearmanr
    from sklearn.metrics import adjusted_rand_score

    from . import customers, footfall, market
    with open(os.path.join(DATA, "truth.json")) as f:
        truth = json.load(f)
    people = pd.read_csv(os.path.join(DATA, "truth_customers.csv"), parse_dates=["stopped"])
    bills, peers = twin["data"]["bills"], twin["data"]["peers"]

    table, _, scores = customers.segments(customers.customer_table(bills, twin["products"]))
    joined = customers.at_risk(table).merge(people, on="customer")
    save(pd.DataFrame([dict(customers=len(joined), groups_found=max(scores, key=scores.get), true_groups=people["type"].nunique(),
                            silhouette=max(scores.values()), agreement_with_truth=adjusted_rand_score(joined["type"], joined["segment"]))]),
         "customer_segments")
    left, rows = joined["stopped"].notna(), []
    for name, flag in (("Personal habit (ours)", joined["at_risk"]), ("Not seen for 14 days", joined["days_silent"] > 14),
                       ("Not seen for 30 days", joined["days_silent"] > 30)):
        rows.append(dict(rule=name, really_left=int(left.sum()), flagged=int(flag.sum()),
                         precision=(flag & left).sum() / max(flag.sum(), 1), recall=(flag & left).sum() / left.sum()))
    save(pd.DataFrame(rows), "customer_churn")

    planted, rows = {frozenset(p) for p in truth["pairs"]}, []
    for name, seg, order in (("Plain lift", None, "lift"), ("Lift within shopper type (ours)", table.set_index("customer")["segment"], "true_lift")):
        t = customers.basket_pairs(bills, seg).sort_values(order, ascending=False)
        found = [frozenset(p) in planted for p in zip(t["if_buys"], t["also_buys"])]
        rows.append(dict(method=name, planted_pairs=len(planted), planted_in_top_5=sum(found[:5]), pairs_called_real=int(t["real"].sum()),
                         of_which_planted=int(t.loc[t["real"], ["if_buys", "also_buys"]].apply(lambda r: frozenset(r) in planted, axis=1).sum())))
    save(pd.DataFrame(rows), "basket_recovery")
    save(footfall.backtest(footfall.hourly_counts(bills)), "footfall_backtest")

    t = market.hide_one_test(twin, peers)
    save(pd.DataFrame([dict(method="Scaled to our size and category (ours)", wape=wape(t["real"], t["ours"]),
                            inside_80pct_range=((t["real"] >= t["low"]) & (t["real"] <= t["high"])).mean()),
                       dict(method="Plain average of peers", wape=wape(t["real"], t["peer_average"]))]), "new_product_test")
    n = market.stock_next(twin, peers)
    true_profit = n["product"].map(truth["new_product_units_per_day"]) * (n["price"] - n["cost"])
    save(pd.DataFrame([dict(new_products=len(n), rank_agreement=spearmanr(n["profit_per_month"], true_profit)[0])]), "new_product_ranking")


def eval_cash_fan(twins, data):
    """Did real cash stay inside the predicted band? (20 Oct 2026 start: the twin has not seen what follows.)"""
    from .config import OPENING_CASH
    from .io import cash_history
    twin = twins[DIWALI]
    band = summarise(simulate(twin))["band"]
    band["actual"] = cash_history(data, OPENING_CASH).reindex(band["date"]).to_numpy()
    seen = band.dropna()
    inside = ((seen["actual"] >= seen["p10"]) & (seen["actual"] <= seen["p90"])).mean()
    save(pd.DataFrame([dict(start=DIWALI, days=len(seen), inside_80pct_band=inside,
                            average_gap_to_middle=(seen["actual"] - seen["p50"]).abs().mean())]), "cash_fan_check")
    band.to_csv(os.path.join(REPORTS, "cash_fan.csv"), index=False)
    ax, done = figure("cash_fan", "90-day cash forecast from 20 Oct 2026, against what happened", "", "Cash (Rs)", (8, 4.2))
    ax.fill_between(band["date"], band["p10"], band["p90"], color=BLUE, alpha=0.2, label="80% range")
    ax.plot(band["date"], band["p50"], color=BLUE, label="Middle forecast")
    ax.plot(band["date"], band["actual"], color=ORANGE, label="What happened")
    ax.axhline(0, color="black", lw=1)
    ax.legend(frameon=False, ncol=3)
    done()


def main():
    args = argparse.ArgumentParser()
    args.add_argument("--quick", action="store_true")
    parts = ["forecast", "elasticity", "cash", "reorder", "pricing", "shoppers", "warnings"]
    args.add_argument("--only", nargs="+", choices=parts, default=parts)
    args = args.parse_args()
    start = time.time()
    os.makedirs(REPORTS, exist_ok=True)
    os.makedirs(MODELS, exist_ok=True)
    if not os.path.exists(os.path.join(DATA, "sales.csv")):
        generate(out_dir=DATA)
    data, _ = load_folder(DATA)
    truth = pd.read_csv(os.path.join(DATA, "truth_demand.csv"), parse_dates=["date"])      # for scoring only
    with open(os.path.join(DATA, "truth.json")) as f:
        true = pd.Series(json.load(f)["elasticity"])
    panel = build_panel(data)

    if "forecast" in args.only:
        eval_forecast(History(panel), truth)
    if "elasticity" in args.only:
        eval_elasticity(panel, true)
    if {"cash", "reorder", "pricing", "shoppers"} & set(args.only):
        for d in DEMO_DATES:                              # rebuild so saved twins match the current code
            if os.path.exists(twin_path(d)):
                os.remove(twin_path(d))
        twins = {d: load_or_build(d) for d in DEMO_DATES}
    if "cash" in args.only:
        eval_cash_fan(twins, data)
    if "reorder" in args.only:
        eval_reorder(twins[LATEST])
    if "pricing" in args.only:
        eval_pricing(twins, true)
    if "shoppers" in args.only:
        eval_shoppers(twins[LATEST])
    if "warnings" in args.only:
        eval_warnings(range(101, 103) if args.quick else range(101, 109))
    print(f"\nReports written to {REPORTS} in {(time.time() - start) / 60:.1f} minutes")


if __name__ == "__main__":
    main()
