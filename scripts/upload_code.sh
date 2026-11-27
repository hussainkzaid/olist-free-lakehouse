#!/usr/bin/env bash
# Copies the job scripts to the Unity Catalog volume the jobs run them from.
# Usage: scripts/upload_code.sh [catalog]    (uses DATABRICKS_HOST/TOKEN or your default profile)
set -euo pipefail
CAT="${1:-olist}"
DEST="dbfs:/Volumes/${CAT}/landing/raw/code"
python scripts/bundle_ml.py
databricks fs mkdir "$DEST"
for f in src/ingest/simulate_orders.py src/gold/build_gold.py src/pipeline/dq_summary.py src/ml_job/olist_ml_job.py; do
  databricks fs cp --overwrite "$f" "$DEST/$(basename "$f")"
done
databricks fs ls "$DEST"
