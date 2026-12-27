# Shop digital twin

A virtual copy of a small Indian kirana shop, built from its own sales, purchase and expense records. It forecasts demand, plays the shop forward 90 days in 1,000 possible futures, warns about cash running out before it happens, suggests prices and markdowns within legal limits, and answers "what if...?" questions. It also groups customers, spots the ones who may have left, plans staff for busy hours, and compares the shop with its neighbours.

**In one sentence:** it tells a shopkeeper today that cash may run out in two weeks, how likely that is, why, and what would help.

## How it fits together

```mermaid
flowchart LR
    A[Shop CSV files] --> B[io.py<br>clean]
    B --> C[forecast.py<br>demand, low / middle / high]
    B --> D[elasticity.py<br>effect of price]
    B --> E[reorder.py<br>supplier delays, ordering habit]
    C --> F[simulator.py<br>1 day at a time]
    D --> F
    E --> F
    F --> G[montecarlo.py<br>1,000 futures]
    G --> H[Cash warning, what-if]
    C --> I[pricing.py<br>prices inside limits]
    D --> I
    H --> J[Streamlit app + 3D shop]
    I --> J
    B --> K[customers.py, footfall.py, market.py<br>shoppers, busy hours, neighbours]
    K --> J
```

## How to run

You need [Python](https://www.python.org/downloads/) 3.11 or newer (on Windows, tick "Add python.exe to PATH" when installing), [Git](https://git-scm.com/downloads), and internet for the first setup.

**First time only**

1. Open a terminal (on Windows: PowerShell) and get the project:

   ```
   git clone https://github.com/adarshraogitrepo/store-digital-twin-project.git
   cd store-digital-twin-project
   ```

2. Make a private Python environment, so nothing else on the computer changes:

   Windows
   ```
   python -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.txt
   ```
   Mac or Linux
   ```
   python3 -m venv .venv
   .venv/bin/python -m pip install -r requirements.txt
   ```

**Every time**

3. Start the app:

   Windows
   ```
   .venv\Scripts\python -m streamlit run app/app.py
   ```
   Mac or Linux
   ```
   .venv/bin/python -m streamlit run app/app.py
   ```

4. Your browser opens by itself. If not, go to http://localhost:8501. The very first start takes about a minute, because it makes the demo data and trains the models. After that it is quick.

5. To stop, press Ctrl+C in the terminal.

The app follows your computer's light or dark setting. To choose yourself, open the ⋮ menu at the top right and pick System, Light or Dark.

**If something goes wrong**

| Problem | Fix |
|---|---|
| `python` is not recognised | Install Python again with "Add python.exe to PATH" ticked, then open a new terminal |
| `No such file or directory: requirements.txt`, or `File does not exist: app/app.py` | You are in the wrong folder. `cd` into the project folder first |
| `Port 8501 is not available` | The app is already running in another terminal. Close that one, or add `--server.port 8502` |
| The 3D shop stays empty | It needs internet. The table below it shows the same information |
| Numbers look wrong after changing the code | Delete the `models` folder and start again. The models are trained afresh |

**Optional commands** (on Mac or Linux, write `.venv/bin/python`)

```
.venv\Scripts\python -m pytest             # all tests, about 2 minutes
.venv\Scripts\python -m twin.data_gen      # make the demo data again
.venv\Scripts\python -m twin.build         # train the two demo shops again
.venv\Scripts\python -m twin.evaluate      # all checks, writes reports/, about 8 minutes (--quick is shorter)
```

## Using your own data

Open the **Data** page. It shows what each file should look like, with examples and templates to download. Only sales are needed: a date, a product, a quantity, and a price or total, for at least 120 days.

Your files do not have to match our format. `twin/importer.py` works out what each file is and which column is which, and you can correct it before building. It copes with other column names, title lines, `;` or tab separators, day-first dates, "Rs 1,200", total rows, bill-by-bill lines, and tables with one column per product or per day. It uses rules and spelling similarity, not a trained model, so every guess can be explained.

`sample_uploads/` has five practice sets, including files that should be refused, with the result to expect for each.

What is missing gets estimated, and the app lists every assumption. The estimates cost accuracy. On the demo shop at 20 Oct 2026 the risk of running out of cash comes out as:

| Files given | Risk shown |
|---|---|
| All files | 33% |
| Everything except stock counts | 45% |
| Only sales and expenses | 92%, because the app does not know that suppliers give credit |

So add purchases and expenses before trusting the cash warning. The app says this on the cash pages too.

## A five-minute demo

1. **Overview**, set to 20 Oct 2026. The gauge shows about 33% risk of running out of cash, most likely around 5 November, just before Diwali. Read the reason at the bottom.
2. **Evaluation**, Cash tab. The orange line is what really happened: cash went below zero on 3 November. The twin had not seen it.
3. **Cash and what-if**. Press "New loan" (EMI of Rs 8,000) and watch the risk go from 33% to about 75%.
4. **3D shop**. Press play and watch one simulated future: shelves empty, fill up again, and cash falls before Diwali.
5. **Forecast**, Sweets box. Point at the Diwali peak and the reasons below the chart.
6. **Prices and markdowns**. Point at the limits column: no price is above MRP and no essential is raised.
7. **Customers and baskets**, "Bought together". Switch off "Compare within the same kind of shopper" to show how plain numbers mislead.

## What each module does

| File | In plain English |
|---|---|
| `config.py` | Describes the pretend shop: products, suppliers, festival dates, rules |
| `data_gen.py` | Invents two years of shop records. Because we invented them, we know the true answers and can mark our models |
| `io.py` | Loads the CSV files, fixes common mistakes and reports what it fixed |
| `importer.py` | Reads CSV files in other layouts, matches their columns, and fills gaps with stated assumptions |
| `features.py` | Turns history into inputs for the forecast, using only what was known on that day |
| `forecast.py` | Predicts sales as a low, middle and high number, and compares itself with simple rules |
| `elasticity.py` | Works out how much sales drop when a price rises |
| `shopper_gen.py` | Splits daily sales into bills with customers and hours, and invents ten nearby shops |
| `customers.py` | Finds products bought together, groups customers, spots regulars who may have left |
| `footfall.py` | Predicts bills per hour and works out how many people are needed at the counter |
| `market.py` | Suggests new products and compares prices and sales with nearby shops |
| `simulator.py` | The twin: expire, deliver, sell, reorder and pay, one day at a time |
| `montecarlo.py` | Runs 1,000 futures, counts how many go broke, compares scenarios |
| `reorder.py` | Learns supplier delays and the shopkeeper's habit, searches for better reorder rules, reports slow stock |
| `pricing.py` | Picks the best price inside hard limits, plans markdowns, shows a price-learning demo |
| `explain.py` | Turns the numbers into sentences |
| `build.py` | Puts everything together for a chosen date and saves it |
| `evaluate.py` | Runs all the checks and writes `reports/` |
| `app/` | `app.py` is the menu, `ui.py` holds shared charts, `app_pages/` has one file per page, `shop3d.html` is the 3D view |

## Results (synthetic shop)

| Check | Result |
|---|---|
| Forecast error (WAPE), 4 test periods | **0.232**, against 0.250, 0.256 and 0.333 for three simple rules. Even knowing the true demand gives 0.203, because customers are random |
| 80% range | Holds the real value 78% of the time |
| Price elasticity, average error | Naive 0.61, with controls 0.43, **with pooling 0.28** |
| 90-day cash forecast from 20 Oct 2026 | Real cash was inside the 80% range on 88% of the 67 days we can check |
| Cash warnings above 30%, 8 other simulated shops | **74% came true, and 91% of real dips were warned about** |
| Searched reorder rules, same money in stock | Stock-outs 3.5% to 2.6%, wasted units 228 to 52 |
| Recommended prices from 20 Oct 2026 | Simulated risk of running out of cash 33% to 8%. 0 broken limits |
| Customer groups | 3 found, 3 true, every customer in the right one |
| Customers who left | 32 of 32 found, with 1 false alarm. "Not seen for 14 days" gives 13 false alarms |
| Products bought together | All 5 planted links found and nothing else. Plain lift calls 91 pairs linked |
| Bills per hour (WAPE) | 0.353, against 0.395 for the average of that hour |
| New product sales (WAPE), each product hidden in turn | 0.119, against 0.484 for the plain average of the neighbours |

What did **not** work so well:

- The gain over the best simple rule is modest (0.232 against 0.250). The larger benefit is having an honest range, which the simulator needs.
- The Diwali cash dip was only given a 33% chance, and the real dip fell below the 80% range on that day. A warning is a chance, not a yes or no.
- About 1 in 4 cash warnings above 30% did not come true.
- Festival inputs barely change the overall error, since festivals are few. On festival rows the error falls from 0.355 to 0.267, but that is only 126 rows.
- Pooling helps on average but makes the two festival items slightly worse, because both share little and noisy data.
- Cash-aware pricing adds almost nothing to the normal recommendations here (risk 8.2% against 8.4%). In a test with a lot of stuck stock it cost about Rs 13,000 of profit. It is an emergency step, not a default.
- Our first reorder search raised profit but tied up so much cash that the risk went from 13% to 90% (measured on an earlier version of the data). The search now may not hold more stock value than the shopkeeper does.

The customer, basket and new-product scores are close to perfect because the made-up patterns are clean. Expect clearly lower scores on real shoppers.

## Honest limits

- The data is **synthetic**, plus any CSV you upload. Results show that the method works in a known world. They are not proof for real shops.
- The warning test uses shops made by the same generator, and its 30-day windows overlap, so real accuracy would probably be lower.
- Elasticity measured from past sales can be wrong. The recovery test is evidence only for the synthetic world.
- Price gains are simulated, not guaranteed. The model does not include customers leaving for another shop for good.
- Prices never go above MRP and essentials are never raised. This is a planning tool, not financial or legal advice.
- Apps such as Khatabook and Vyapar already keep shop records. This project adds prediction and what-if, not record keeping.
- Festival dates are approximate, because they follow the lunar calendar.
- The 3D view is an illustration, not a real shop's layout. Its film shows one random future out of 1,000.
- The ten nearby shops are made up. A real shop would need to collect such data with permission.
- "May have left" means unusually silent. The person could be travelling, so a friendly call is fine and an assumption is not.

## Viva questions and answers

**1. What is a digital twin here?**
A program that behaves like the shop. It starts with today's real stock, cash, orders and bills, then plays the coming days forward, so ideas can be tried without risk.

**2. Why use made-up data?**
In a real shop nobody knows the true demand or true price effect. In ours we do, so we can check whether the models find the right answer. The models never read the truth files.

**3. Why quantile regression and not one number?**
A single number hides risk. The 0.1, 0.5 and 0.9 quantiles give a low, middle and high value, and the simulator draws random demand from that range.

**4. What is pinball loss?**
The score for a quantile. For the 0.9 quantile, being too low costs nine times more than being too high, which pushes the prediction up to where 90% of sales fall below it.

**5. Why LightGBM?**
It handles tables with mixed inputs well, trains in seconds, supports quantiles, and can say how much each input added to a prediction.

**6. Why does the model predict a ratio and not units?**
Tree models cannot predict values larger than they saw in training. So it predicts "how many times the normal level", and we multiply back. This also lets one model serve milk (45 a day) and dry fruits (1 a day).

**7. How did you avoid data leakage?**
Every input uses only days up to the forecast day. A test scrambles all later sales and checks that no input changes. In the backtest, training always comes before testing, and settings were tuned on data from before the test periods.

**8. What is censoring?**
If the shelf is empty we see 5 sales, although 9 people wanted the item. Sales then understate demand. We drop stock-out days when training. The remaining weakness is that very busy days run out more often, so demand is slightly underestimated.

**9. What is price elasticity, and why was the naive estimate wrong?**
It is the percentage change in sales when the price rises 1%. The shop raises sweet prices during festivals, exactly when demand jumps. The naive model sees high price with high sales and concludes that higher prices increase sales (+0.1, while the truth is -1.3). This is called confounding. Adding festival, weekday and month controls brings it to -1.29.

**10. Why partial pooling?**
Some products give noisy estimates. Pooling pulls each one toward its category's average, and pulls noisy ones harder. Average error falls from 0.43 to 0.28.

**11. Why Monte Carlo?**
Many random things happen together: demand, delays, stock-outs, bill dates. No simple formula covers that. We play 1,000 futures and count: if 330 go below zero, the risk is 33%.

**12. How do you know the warning is trustworthy?**
We made 8 other shops and, from many past dates, compared the predicted chance with what happened. When the model said about 80%, it happened 88% of the time. When it said about 19%, it happened 12% of the time. The middle is less exact: at 38% it happened 56% of the time, but that is only 16 cases.

**13. How is a what-if comparison fair?**
Both runs use the same random seed, so the same customers and supplier luck. Only the change differs. This is called common random numbers.

**14. Why the MRP cap and the other limits?**
Selling packaged goods above the printed MRP is illegal in India. Not raising essentials is our fairness choice, the 10% step avoids shocking customers, and the margin floor avoids selling at a loss. Tests check all four on random situations.

**15. Why do most recommendations say "go up to the MRP"?**
Most products have elasticity around -1, so a 5% rise loses about 5% of sales, but the margin per item grows by about 30%. The formula always wants more, and the limit stops it. A real shop should test this carefully, since our model does not include customers leaving for good.

**16. What is lift, and why was plain lift misleading?**
Lift says how many times more often two items share a bill than chance would give. Families who shop once a month buy both atta and shampoo, so the two look linked even though neither causes the other. We compute lift inside each customer group, which removes that effect. This is confounding again, as in question 9.

**17. How were the customer groups found?**
K-means puts customers with similar habits together: how often they come, how much they spend, what they buy. We tried several numbers of groups and kept the one with the best silhouette score, which measures how clearly the groups are separated.

**18. How do you decide that a customer may have left?**
We compare their silence with their own usual gap. Ten silent days is odd for a daily shopper and normal for a monthly one.

**19. How is the number of staff worked out?**
A Poisson regression predicts bills per hour. The Erlang C formula from queueing theory then gives the average wait for one, two or three people, and we take the smallest number that keeps the wait under the chosen limit.

**20. How can you predict a product you have never sold?**
We look at the neighbours who sell it, then scale their sales by how big our shop is and how strong we are in that category. To test this, we hid each of our own products in turn and predicted it.

**21. How does the app read a CSV it has never seen?**
It compares every heading with a list of common names ("Item Name", "Rate", "Bill Date"), allowing small spelling differences, and checks that the values fit: a date column must contain dates. It tries this for each kind of file and keeps the kind that explains the columns best. If a value like 25/12 appears, dates must be day first. The user sees the result and can change it.

**22. What would you do next?**
Test on a real shop's records, learn how customers switch between products, and include real competitor prices.
