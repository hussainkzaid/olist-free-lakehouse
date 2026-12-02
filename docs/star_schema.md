# Gold layer: the star schema

Owner: **AbdulMoneim Yasser AbdulMoneim Badr** · Team 228 · Code: `src/gold/build_gold.py`

```
                dim_customer          dim_product
                      \                   /
                       \                 /
          dim_date ---- fact_sales ---- dim_store
```

**Grain of the fact table: one row per order item** (an order can contain several products).
Keys are `xxhash64` of the business id, so they stay the same on every run.

## fact_sales

| Column | Meaning |
| --- | --- |
| order_id, order_item_id | Business key of the row (unique together) |
| order_date_key | → dim_date (yyyyMMdd of the purchase date) |
| customer_key | → dim_customer (hash of customer_unique_id) |
| product_key | → dim_product |
| store_key | → dim_store (seller) |
| order_status, purchase_ts, estimated_delivery_date, delivered_customer_ts | Order dates and status |
| main_payment_type, installments | Main payment method of the order |
| price, freight_value, gross_amount | Money per item (gross = price + freight) |
| promised_days, delivery_days, is_late | Delivery: promised vs. actual, late flag |
| review_score | Average review of the order |
| order_month, source_ingested_at | Partition helper; when the source rows arrived (used for incremental loads) |

## Dimensions

| Table | Columns |
| --- | --- |
| dim_customer | customer_key, customer_unique_id, zip_prefix, city, state, lat, lng (one row per **real person**, latest address) |
| dim_product | product_key, product_id, category (English), weight_g, volume_cm3, photos_qty |
| dim_store | store_key, store_id (= seller_id), zip_prefix, city, state, lat, lng |
| dim_date | date_key, date, year, quarter, month, month_name, day_of_week, day_name, is_weekend (2016 → one year ahead) |

**Why is a seller a "store"?** Olist is a marketplace with no shops; each seller acts as a store.

## How it is loaded

- Dimensions are rebuilt every run (they are small).
- `fact_sales` is **incremental**: only rows newer than the latest `source_ingested_at` are **MERGEd** in
  (update if the order item exists, insert if not). A weekly `--full-refresh` rebuilds it to catch late reviews.
- After loading: `OPTIMIZE ... ZORDER BY (product_key, store_key)` so queries by product and seller read fewer files.
- Then **23 data tests** run (unique keys, not null, every key exists in its dimension, valid ranges)
  and are saved to `gold.test_results`. A failing "error" test fails the job.

## Numbers from the 2 Dec 2026 run

| Check | Value |
| --- | --- |
| Rows in fact_sales | 116,222 |
| Products (dim_product) | 32,951 |
| Sellers / stores (dim_store) | 3,095 |
| Real customers with orders | 95.02K |
| Data tests | 22 passed, 1 warning, 0 failed (out of 23) |
