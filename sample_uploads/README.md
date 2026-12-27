# Practice files for the upload page

Everything here is made up. On the **Data** page, upload all files of one folder together, type in the numbers below, and press **Build my shop**. Refresh the page before trying the next folder.

| Folder | What it tests | Cash to enter | Other inputs | Risk you should see |
|---|---|---|---|---|
| `1_kirana_all_files` | Seven tidy files. Every page works | 50000 | | about 19% |
| `2_bakery_wide_table` | One column per product, no prices in the sales file, a separate price list, `;` in the expenses | 60000 | | about 11%, marked as a rough guess |
| `3_stationery_billing_report` | One billing report: title lines, ₹ signs, "3 pcs", AM/PM times, mixed capitals, a total row | 40000 | Fixed costs 35000, margin 30% | about 5%, marked as a rough guess |
| `4_pet_shop_many_products` | 55 products, tabs, month-first dates, returns, unpaid orders | 150000 | | about 0% |

The pages for customers and busy hours work with folders 1 and 3, because only those have bills. "What to stock next" needs folder 1.

## `5_problem_files`: try these one at a time

| File | What should happen |
|---|---|
| `strange_headings.csv` | The app guesses the date and product. Open "check the columns", set Qty to `kitna` and Unit price to `paisa`. Then it can be built |
| `only_60_days.csv` | Refused: at least 120 days are needed |
| `no_quantity.csv` | Says the quantity is missing |
| `not_shop_data.csv` | A list of cities. Asks for a product column |
| `really_an_excel_file.csv` | Explains how to save it as CSV |

To make the files again: `python sample_uploads/make_samples.py`
