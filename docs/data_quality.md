# Silver layer: data-quality rules and quarantine

Owner: **Aya Khaled Hamed Saleh** · Team 228 · Code: `src/pipeline/silver.py`, `src/pipeline/dq_summary.py`

Silver turns bronze text into clean, typed tables: it casts types, trims text, removes duplicates
(keeps the latest row per key) and checks **expectations** (rules).

## What happens to a row that breaks a rule

For the four main tables, a failing row is **dropped from silver and kept in `silver.quarantine_<table>`**,
so nothing is lost silently and it can be inspected later.
If a rule cannot be evaluated (the result is NULL, for example a missing status), the row counts as failed
and also goes to quarantine (fix merged on 2 Dec 2026).

## The rules

| Table | Rule | Check |
| --- | --- | --- |
| orders | order_id_present | `order_id IS NOT NULL` |
| orders | customer_present | `customer_id IS NOT NULL` |
| orders | purchase_ts_valid | `purchase_ts IS NOT NULL` |
| orders | known_status | status is one of created, approved, invoiced, processing, shipped, delivered, canceled, unavailable |
| orders | delivery_after_purchase | delivered date is empty or not before the purchase |
| order_items | keys_present | `order_id` and `order_item_id` present |
| order_items | product_present / seller_present | `product_id`, `seller_id` present |
| order_items | price_valid / freight_valid | price and freight present and ≥ 0 |
| order_payments | order_id_present, value_valid | order present, payment value present and ≥ 0 |
| order_reviews | keys_present, score_1_to_5 | review and order ids present, score between 1 and 5 |
| customers | ids_present | customer_id and customer_unique_id present (dropped otherwise) |
| products | product_present | product_id present (dropped otherwise); `weight_positive` is a warning only |
| sellers | seller_present | seller_id present (dropped otherwise) |
| geolocation | lat_lng_in_brazil | latitude −34…6 and longitude −74…−34 (dropped otherwise) |

## Monitoring

After every pipeline run, `dq_summary.py` writes one row per table to `gold.dq_summary`:
silver rows, quarantined rows and quarantine %. The dashboard's **Data health** page shows it,
and a SQL alert fires if more than 2% of a table's rows are quarantined.

## Numbers from the 2 Dec 2026 run

| Table | Silver rows | Quarantined rows |
| --- | --- | --- |
| orders | 102,441 | 0 |
| order_items | 116,222 | 0 |
| order_payments | 106,886 | 0 |
| order_reviews | 99,224 | 0 |
| customers | 102,441 | 0 |
| products | 32,951 | 0 |
| sellers | 3,095 | 0 |
| geolocation | 19,004 | 0 |
