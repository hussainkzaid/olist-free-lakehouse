#!/usr/bin/env bash
# Uploads the 9 Olist CSVs into the landing volume, one folder per table.
# Usage: scripts/upload_raw.sh /path/to/unzipped/olist_folder [catalog]
set -euo pipefail
SRC="${1:?give the folder that holds the Olist CSV files}"
CATALOG="${2:-olist}"
DEST="dbfs:/Volumes/${CATALOG}/landing/raw/olist"
declare -A MAP=(
  [orders]=olist_orders_dataset.csv
  [order_items]=olist_order_items_dataset.csv
  [order_payments]=olist_order_payments_dataset.csv
  [order_reviews]=olist_order_reviews_dataset.csv
  [customers]=olist_customers_dataset.csv
  [products]=olist_products_dataset.csv
  [sellers]=olist_sellers_dataset.csv
  [geolocation]=olist_geolocation_dataset.csv
  [category_translation]=product_category_name_translation.csv
)
for table in "${!MAP[@]}"; do
  echo "uploading ${MAP[$table]} -> ${DEST}/${table}/"
  databricks fs mkdir "${DEST}/${table}"          # fs cp does not create folders in a volume
  databricks fs cp --overwrite "${SRC}/${MAP[$table]}" "${DEST}/${table}/${MAP[$table]}"
done
echo "done. Files are in /Volumes/${CATALOG}/landing/raw/olist/"
