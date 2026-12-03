# Model card: late-delivery risk

Owner: **Ahmed Khaled Abdelsattar Gebreel** · Team 228 · Code: `src/ml/`

## What it does

Predicts, for every **open** order, how likely it is to be delivered **after the promised date**, and gives the
top 3 reasons. Output: `gold.order_delivery_risk` (risk score, band low / medium / high, top_reasons).
Used to warn the operations team early.

## Data

- One row per delivered order from `gold.fact_sales`; label `is_late` (delivered after the estimated date).
- Imbalanced: only **8.1%** of delivered orders were late. Both candidate models use class weights.
- Split by time, never shuffled: **train before Apr 2018, validate Apr–May 2018, test Jun–Aug 2018**.
  This avoids leakage (using the future to predict the past).

## Features (all known at purchase time)

- Order: promised days, number of items and sellers, total price, freight, freight ratio, weight, volume, installments, payment type
- Geography: customer and seller state, distance in km, same state or not
- Time: day of week, hour, Brazilian holidays in the delivery window, days to next holiday, Black Friday window
- History: the seller's past late rate and number of orders, orders in the last 7 days,
  recent late rate of the network and of the customer's state

## Results (unseen test months)

| Model | ROC-AUC (test) | Note |
| --- | --- | --- |
| **Logistic regression** (winner) | **0.71** (0.74 on validation) | 47% recall at the chosen threshold; the riskiest 10% hold 23% of late orders (2.3× random) |
| Gradient boosting (LightGBM) | 0.52 | Over-fitted the 2018 waves of lateness |

**Why logistic regression won:** it was best on the validation months and generalised to later months;
the more complex model memorised patterns that did not repeat. Holiday features gave a small gain
(top-10% recall 22.0% → 22.8%).

## Tracking and operations

- MLflow experiment; model `olist.ml.late_delivery` in Unity Catalog with the `@champion` alias and its threshold as a tag.
- Daily scoring of open orders bought in the last 45 days; weekly drift check (PSI + Evidently) and retraining.

## Limits

- Lateness is driven a lot by outside events (strikes, peak seasons), so the model **ranks** risk; it is not an exact probability.
- Simulated 2026 orders have no recent delivery history, so many of them score high.

## Numbers from the 2 Dec 2026 run

| Check | Value |
| --- | --- |
| Open orders scored (last 45 days) | 3,000 |
| High-risk open orders | 631 |
| Test ROC-AUC of the champion model (Jun–Aug 2018) | 0.71 |
