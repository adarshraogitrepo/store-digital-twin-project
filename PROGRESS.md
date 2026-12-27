# Progress

If you are restarting: read CONTEXT.md (local only, not in the public repo), then this file, then continue from **Next**.
After each finished module: update this file and make a git commit.

## Done

| Module | Notes |
|---|---|
| Data generator (37) | Tuned: 17% margin, 3.5% product-days with a stock-out, data runs from 1 Jan 2025 to 26 Dec 2026, cash dips below zero on 3 Nov 2026, just before Diwali |
| Loader and cleaning (1) | Cleaning report, `as_of` hides the future |
| Forecast (2), festival plan (18), waste (12) | WAPE 0.232 against 0.250 for the best simple rule, coverage 78% |
| Elasticity (9) | Error: naive 0.61, controls 0.43, pooled 0.28 |
| Simulator (3), Monte Carlo (4), what-if (5) | Real cash inside the 80% range on 88% of days |
| Suppliers (6), reorder search (7), dead stock (20) | Search may not hold more stock value than the shopkeeper |
| Pricing (8), markdown (11), cash-aware (13), bandit (10) | 0 broken limits |
| Explanations (32) | Templates |
| Basket analysis (15) | Lift within customer groups finds exactly the 5 planted links |
| Customer groups and lost customers (16) | 3 of 3 groups, 32 of 32 leavers with 1 false alarm |
| Busy hours and staff (17) | Poisson regression and Erlang C |
| What to stock next (21), neighbours (25) | Ten made-up nearby shops |
| App (31) | 11 pages in 5 groups, light and dark mode, animated charts, what-if stories. Checked in Chrome in both modes |
| 3D shop (26, 27) | Follows light and dark, and plays one simulated future day by day |
| Smart CSV upload | `twin/importer.py` and the Data page: format guide, templates, column matching the user can correct, listed assumptions |
| Evaluation (36) | `reports/` |
| Practice files | `sample_uploads/`: 5 sets with expected results, all tried in Chrome. They exposed a bug where one upload could show another person's shop, now fixed |
| Tests | 81 |
| README and viva notes | 22 questions |

## Changes from the brief

- Added owner withdrawals, a Diwali bonus and early festival buying. Without them the shop was too profitable to ever run short of cash.
- Added early 2027 festival dates, and a "Pretend today is" choice so the Diwali warning can be shown.
- The model also trains on some horizons up to 90 days, because the twin needs 90 days. The backtest reports 14 days.
- Reordering is limited by the money held in stock. The first version raised profit but caused cash crunches.
- Clearance prices in cash-aware mode last 30 days.
- Added `twin/build.py`, which gathers everything for one date.

## Next

- Practise the demo and the viva answers in README.md.
- All must-have, should-have and chosen stretch features are done. Rejected features (14, 19, 22, 23, 24, 28, 29, 30, 33, 34, 35) stay out.
- Optional: try the app on a real shop's files.

## Known problems

- Cash-aware pricing helps only a little (see README, "What did not work so well").
- Small festival effects, such as sweets at Sankranti, are too weak to detect in two years of data, so the buying plan leaves them out.
- The fading product (Shampoo bottle) has a poor forecast: error 1.52, though it sells less than 1 unit a day.
- Without a purchases file the cash risk is only rough (92% instead of 33% on the demo shop). The app warns about it.
- Uploads: CSV only, no Excel files. More than 40 products are cut to the top 40 plus "Other items".
- The 3D page needs internet. The font does too, otherwise a standard font is used.
- Customer and basket scores are near perfect because the synthetic patterns are clean.
- The middle of the cash warnings is less exact: at 38% predicted, 56% happened (16 cases).
- Uploaded shops use the festival dates in `config.py`.

## Setup on this computer

Python environment: `venvs/shop_twin` in the user's home folder, kept outside OneDrive so it is not synced.
