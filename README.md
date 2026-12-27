# Shop digital twin

A virtual copy of a small Indian kirana shop, built from its own sales, purchase and expense records. It forecasts demand, plays the shop forward 90 days in 1,000 possible futures, warns about cash running out before it happens, suggests prices and markdowns within legal limits, and answers "what if...?" questions.

**In one sentence:** it tells a shopkeeper today that cash will probably run out in two weeks, why, and what would help.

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
```

## How to run

Python 3.11 or newer.

```
pip install -r requirements.txt
python -m twin.data_gen        # make the synthetic shop (10 seconds)
python -m twin.evaluate        # all checks, writes reports/ (about 8 minutes)
streamlit run app/app.py       # open the app
pytest                         # tests
```

`python -m twin.evaluate --quick` is shorter. `python -m twin.build` only trains and saves the two demo twins. The 3D page needs internet, because it loads three.js from a CDN.

## A five-minute demo

1. **Overview**, set to 1 Oct 2025. The gauge shows about 79% risk of running out of cash, most likely around 13 October. Read the reason below it.
2. **Evaluation**, section 4. The orange line is what really happened: cash went below zero in mid-October. The twin had not seen it.
3. **Cash and what-if**. Add a new loan EMI of Rs 8,000 and watch the risk rise.
4. **Forecast**, Sweets box. Point at the Diwali peak and the reasons below the chart.
5. **Pricing**. Point at the limits column: no price is above MRP and no essential is raised.
6. **3D shop**. Hover over a box.

## What each module does

| File | In plain English |
|---|---|
| `config.py` | Describes the pretend shop: products, suppliers, festival dates, rules |
| `data_gen.py` | Invents two years of shop records. Because we invented them, we know the true answers and can mark our models |
| `io.py` | Loads the CSV files, fixes common mistakes and reports what it fixed |
| `features.py` | Turns history into inputs for the forecast, using only what was known on that day |
| `forecast.py` | Predicts sales as a low, middle and high number, and compares itself with simple rules |
| `elasticity.py` | Works out how much sales drop when a price rises |
| `simulator.py` | The twin: expire, deliver, sell, reorder and pay, one day at a time |
| `montecarlo.py` | Runs 1,000 futures, counts how many go broke, compares scenarios |
| `reorder.py` | Learns supplier delays and the shopkeeper's habit, searches for better reorder rules, reports slow stock |
| `pricing.py` | Picks the best price inside hard limits, plans markdowns, shows a price-learning demo |
| `explain.py` | Turns the numbers into sentences |
| `build.py` | Puts everything together for a chosen date and saves it |
| `evaluate.py` | Runs all the checks and writes `reports/` |

## Results (synthetic shop)

| Check | Result |
|---|---|
| Forecast error (WAPE), 4 test periods | **0.235**, against 0.250, 0.258 and 0.339 for three simple rules. Even knowing the true demand gives 0.204, because customers are random |
| 80% range | Holds the real value 78% of the time |
| Price elasticity, average error | Naive 0.60, with controls 0.33, **with pooling 0.25** |
| 90-day cash forecast from 1 Oct 2025 | Real cash stayed inside the 80% range on 87% of days |
| Cash warnings above 30%, 8 other simulated shops | **86% came true, and 95% of real dips were warned about** |
| Searched reorder rules, same money in stock | Stock-outs 3.5% to 2.4%, wasted units 200 to 39 |
| Recommended prices | Simulated crunch risk 79% to 58% from 1 October. 0 broken limits |

What did **not** work so well:

- The gain over the best simple rule is modest (0.235 against 0.250). The larger benefit is having an honest range, which the simulator needs.
- Festival inputs barely change the overall error, since festivals are few. On festival rows the error falls from 0.46 to 0.37, but that is only 68 rows.
- Pooling helps on average but makes the two festival items slightly worse, because both share little and noisy data.
- Cash-aware pricing lowers the risk only slightly, because this shop has little slow stock. In a test with a lot of slow stock, risk fell from 9.4% to 7.8% but profit fell by about Rs 14,000. It is an emergency step, not a default.
- Our first reorder search raised profit but tied up so much cash that crunch risk went from 13% to 90%. The search now may not hold more stock value than the shopkeeper does.

## Honest limits

- The data is **synthetic**, plus any CSV you upload. Results show that the method works in a known world. They are not proof for real shops.
- The warning test uses shops made by the same generator, and its 30-day windows overlap, so real accuracy would probably be lower.
- Elasticity measured from past sales can be wrong. The recovery test is evidence only for the synthetic world.
- Price gains are simulated, not guaranteed. The model does not include customers leaving for another shop for good.
- Prices never go above MRP and essentials are never raised. This is a planning tool, not financial or legal advice.
- Apps such as Khatabook and Vyapar already keep shop records. This project adds prediction and what-if, not record keeping.
- Festival dates are approximate, because they follow the lunar calendar.
- The 3D view is an illustration, not a real shop's layout.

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
It is the percentage change in sales when the price rises 1%. The shop raises sweet prices during festivals, exactly when demand jumps. The naive model sees high price with high sales and concludes that higher prices increase sales (+2.0, while the truth is -1.3). This is called confounding. Adding festival, weekday and month controls fixes the sign.

**10. Why partial pooling?**
Some products give noisy estimates. Pooling pulls each one toward its category's average, and pulls noisy ones harder. Average error falls from 0.33 to 0.25.

**11. Why Monte Carlo?**
Many random things happen together: demand, delays, stock-outs, bill dates. No simple formula covers that. We play 1,000 futures and count: if 790 go below zero, the risk is 79%.

**12. How do you know the warning is trustworthy?**
We made 8 other shops and, from many past dates, compared the predicted chance with what happened. When the model said about 80%, it happened about 90% of the time. When it said about 20%, it happened about 16% of the time.

**13. How is a what-if comparison fair?**
Both runs use the same random seed, so the same customers and supplier luck. Only the change differs. This is called common random numbers.

**14. Why the MRP cap and the other limits?**
Selling packaged goods above the printed MRP is illegal in India. Not raising essentials is our fairness choice, the 10% step avoids shocking customers, and the margin floor avoids selling at a loss. Tests check all four on random situations.

**15. Why do most recommendations say "go up to the MRP"?**
Most products have elasticity around -1, so a 5% rise loses about 5% of sales, but the margin per item grows by about 30%. The formula always wants more, and the limit stops it. A real shop should test this carefully, since our model does not include customers leaving for good.

**16. What would you do next?**
Test on a real shop's records, learn how customers switch between products, and include competitor prices.
