"""Daily batch scoring: every open order gets a late-delivery risk score and the top reasons.

Writes {catalog}.gold.order_delivery_risk (replaced each run). The dashboard's "Delivery & AI" page reads it.
Databricks:  python score.py --catalog olist
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

try:  # Databricks Python tasks run the file with exec(), where __file__ is not set; sys.argv[0] holds its path
    _HERE = Path(__file__).resolve().parent
except NameError:
    _HERE = Path(sys.argv[0]).resolve().parent
sys.path.insert(0, str(_HERE))
from features import FEATURES, OPEN_ORDER_MAX_AGE_DAYS, add_recent_context, add_seller_history, open_orders, order_frame, seller_history  # noqa: E402
from modeling import top_reasons  # noqa: E402


def score_frame(model, gold: dict[str, pd.DataFrame], threshold: float,
                max_age_days: int | None = OPEN_ORDER_MAX_AGE_DAYS) -> pd.DataFrame:
    """Score open orders. max_age_days=None scores every undelivered order (used by the 2018 demo sample)."""
    orders = add_recent_context(order_frame(gold["fact_sales"], gold["dim_customer"], gold["dim_product"], gold["dim_store"]))
    todo = add_seller_history(open_orders(orders, max_age_days), seller_history(orders))   # full delivered history is fine here
    if todo.empty:
        return pd.DataFrame(columns=["order_id", "purchase_ts", "estimated_delivery_date", "customer_state", "store_key",
                                     "risk_score", "risk_band", "top_reasons"])
    p = model.predict_proba(todo[FEATURES])[:, 1]
    out = pd.DataFrame({
        "order_id": todo["order_id"].values,
        "purchase_ts": todo["purchase_ts"].values,
        "estimated_delivery_date": todo["estimated_delivery_date"].values,
        "customer_state": todo["customer_state"].values,
        "store_key": todo["store_key"].values,
        "risk_score": p.round(4),
    })
    out["risk_band"] = pd.cut(out["risk_score"], [-1, threshold * 0.75, threshold, 2], labels=["low", "medium", "high"]).astype(str)
    out["top_reasons"] = top_reasons(model, todo).values
    return out.sort_values("risk_score", ascending=False)


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--catalog", default="olist")
    a = p.parse_args(argv)

    import mlflow
    from pyspark.sql import SparkSession
    from train import load_gold_spark

    mlflow.set_registry_uri("databricks-uc")
    name = f"{a.catalog}.ml.late_delivery"
    client = mlflow.MlflowClient()
    mv = client.get_model_version_by_alias(name, "champion")
    threshold = float(mv.tags.get("threshold", 0.5))
    model = mlflow.sklearn.load_model(f"models:/{name}@champion")

    scored = score_frame(model, load_gold_spark(a.catalog), threshold)
    scored["model_version"] = int(mv.version)
    scored["scored_at"] = datetime.now(timezone.utc).replace(tzinfo=None)
    spark = SparkSession.builder.getOrCreate()
    (spark.createDataFrame(scored).write.mode("overwrite").option("overwriteSchema", "true")
          .saveAsTable(f"{a.catalog}.gold.order_delivery_risk"))
    print(f"scored {len(scored)} open orders with model v{mv.version}; "
          f"high risk: {(scored['risk_band'] == 'high').sum()}")


if __name__ == "__main__":
    main()
