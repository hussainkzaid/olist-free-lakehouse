# Ingestion: how data arrives (landing → bronze)

Owner: **Mazen Ahmed Ahmed Elnaghy** · Team 228

## Two kinds of input

| Input | What it is | Where it lands |
| --- | --- | --- |
| Historical Olist CSVs | 9 files, 99,441 orders from Sep 2016 to Oct 2018 (orders, order items, payments, reviews, customers, products, sellers, geolocation, category names) | `/Volumes/olist/landing/raw/olist/<table>/` |
| Simulated new orders | ~300 new orders every day as JSON (orders, order items, payments), written by `simulate_orders.py` | `/Volumes/olist/landing/raw/sim/<table>/` |

The CSVs are uploaded once with `scripts/upload_raw.sh`. The simulator runs as the **first task of the daily job**
(`python simulate_orders.py --catalog olist --orders 300`).

## How the simulator makes realistic orders

- Reuses **real** customers, products and sellers, so every join in silver and gold still works.
- Prices and freight come from the median price of that product/seller pair in the real data.
- Status is picked with realistic weights: approved 35%, invoiced 15%, processing 15%, shipped 35%.
- Payment type follows the real mix: credit card 74%, boleto 19%, voucher 5%, debit card 2%.
- The orders are **open** (not yet delivered), which is exactly what the late-delivery model scores.

## Bronze: Auto Loader, exact copies

`src/pipeline/bronze.py` is part of the Lakeflow pipeline `olist-bronze-silver`.

- Uses **Auto Loader** (`cloudFiles`): it remembers which files it already read, so each run loads **only new files**.
- Every column stays text; nothing is fixed in bronze. Fixing happens in silver.
- Two lineage columns are added to every row: `_source_file` (which file) and `_ingested_at` (when).
- CSV tables: `bronze.<table>`; simulated tables: `bronze.sim_orders`, `bronze.sim_order_items`, `bronze.sim_order_payments`.
- New or unexpected columns go to a `_rescued_data` column instead of breaking the load.

Why keep bronze unchanged? So any run can be replayed from the raw data if a later step has a bug.

## Numbers from the 2 Dec 2026 run

| Check | Value |
| --- | --- |
| Historical orders loaded from the CSVs | 99,441 |
| Simulated orders loaded so far (~300 a day) | 3,000 |
| Orders in silver after both sources are combined | 102,441 |
