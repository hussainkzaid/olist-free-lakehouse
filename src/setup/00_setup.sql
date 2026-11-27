-- Run once in the SQL editor (or a notebook) before the first deploy.
-- If CREATE CATALOG is not allowed in your workspace, skip it and use the built-in
-- `workspace` catalog instead: replace `olist` below and pass  --var catalog=workspace  when deploying.

CREATE CATALOG IF NOT EXISTS olist COMMENT 'Olist free lakehouse (DEPI Project 3)';

CREATE SCHEMA IF NOT EXISTS olist.landing COMMENT 'Raw files: CSV + simulated JSON';
CREATE SCHEMA IF NOT EXISTS olist.bronze  COMMENT 'Exact copies of source files (Auto Loader)';
CREATE SCHEMA IF NOT EXISTS olist.silver  COMMENT 'Cleaned, typed, de-duplicated tables + quarantine';
CREATE SCHEMA IF NOT EXISTS olist.gold    COMMENT 'Star schema built and tested by src/gold/build_gold.py (Spark SQL)';
CREATE SCHEMA IF NOT EXISTS olist.ml      COMMENT 'Registered models and model outputs';

CREATE VOLUME IF NOT EXISTS olist.landing.raw COMMENT 'Upload the 9 Olist CSVs here, one folder per table';

-- Folder layout expected by the pipeline (create the folders by uploading into them):
--   /Volumes/olist/landing/raw/olist/orders/olist_orders_dataset.csv
--   /Volumes/olist/landing/raw/olist/order_items/olist_order_items_dataset.csv
--   /Volumes/olist/landing/raw/olist/order_payments/olist_order_payments_dataset.csv
--   /Volumes/olist/landing/raw/olist/order_reviews/olist_order_reviews_dataset.csv
--   /Volumes/olist/landing/raw/olist/customers/olist_customers_dataset.csv
--   /Volumes/olist/landing/raw/olist/products/olist_products_dataset.csv
--   /Volumes/olist/landing/raw/olist/sellers/olist_sellers_dataset.csv
--   /Volumes/olist/landing/raw/olist/geolocation/olist_geolocation_dataset.csv
--   /Volumes/olist/landing/raw/olist/category_translation/product_category_name_translation.csv
-- The order simulator writes JSON to /Volumes/olist/landing/raw/sim/orders/ and .../sim/order_items/
-- (scripts/upload_raw.sh does the uploads with the Databricks CLI).
