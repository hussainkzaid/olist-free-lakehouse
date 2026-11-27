"""Train the late-delivery model, pick the best candidate, log everything to MLflow and register it.

Databricks (weekly job):  python train.py --catalog olist
Laptop / CI (no Spark):   python train.py --local-csv path/to/olist_csvs --no-mlflow
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

try:  # Databricks Python tasks run the file with exec(), where __file__ is not set; sys.argv[0] holds its path
    _HERE = Path(__file__).resolve().parent
except NameError:
    _HERE = Path(sys.argv[0]).resolve().parent
sys.path.insert(0, str(_HERE))
from features import FEATURES, LABEL, add_recent_context, add_seller_history, order_frame, seller_history, training_set  # noqa: E402
from modeling import baseline_pipeline, best_threshold, boosted_pipeline, evaluate, fit, time_split  # noqa: E402

CANDIDATES = {"logistic_regression": baseline_pipeline, "gradient_boosting": boosted_pipeline}


def load_gold_spark(catalog: str) -> dict[str, pd.DataFrame]:
    from pyspark.sql import SparkSession
    spark = SparkSession.builder.getOrCreate()
    cols = {
        "fact_sales": "order_id, order_item_id, customer_key, product_key, store_key, order_status, purchase_ts, "
                      "estimated_delivery_date, delivered_customer_ts, main_payment_type, installments, price, "
                      "freight_value, review_score, is_late",
        "dim_customer": "customer_key, state, lat, lng",
        "dim_product": "product_key, category, weight_g, volume_cm3",
        "dim_store": "store_key, state, lat, lng",
    }
    out = {t: spark.sql(f"SELECT {c} FROM {catalog}.gold.{t}").toPandas() for t, c in cols.items()}
    for c in ["price", "freight_value"]:
        out["fact_sales"][c] = out["fact_sales"][c].astype(float)
    return out


def prepare(gold: dict[str, pd.DataFrame], valid_start: str, test_start: str):
    orders = order_frame(gold["fact_sales"], gold["dim_customer"], gold["dim_product"], gold["dim_store"])
    orders = add_recent_context(orders)
    data = training_set(orders)
    tr, va, te = time_split(data, valid_start, test_start)
    h_valid = seller_history(orders, before=pd.Timestamp(valid_start))
    h_test = seller_history(orders, before=pd.Timestamp(test_start))
    return orders, add_seller_history(tr, h_valid), add_seller_history(va, h_valid), add_seller_history(te, h_test)


def run(gold, valid_start="2018-04-01", test_start="2018-06-01"):
    orders, tr, va, te = prepare(gold, valid_start, test_start)
    results = {}
    for name, make in CANDIDATES.items():
        m = fit(make(), tr)
        results[name] = {"valid": evaluate(m, va, va[LABEL])}
    # choose on the validation window (never on the test window), PR-AUC first, ROC-AUC as tie-break
    best = max(results, key=lambda n: (round(results[n]["valid"]["pr_auc"], 3), results[n]["valid"]["roc_auc"]))
    model = fit(CANDIDATES[best](), tr)
    threshold = best_threshold(model, va, va[LABEL])
    results[best]["test"] = evaluate(model, te, te[LABEL], threshold)
    # final model: retrain on everything before the test window, with the same settings
    trva = pd.concat([tr, va])
    trva = add_seller_history(trva, seller_history(orders, before=pd.Timestamp(test_start)))
    final = fit(CANDIDATES[best](), trva)
    summary = {"champion": best, "threshold": threshold, "rows": {"train": len(tr), "valid": len(va), "test": len(te)},
               "results": results}
    return final, summary, te


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--catalog", default="olist")
    p.add_argument("--local-csv", default=None)
    p.add_argument("--no-mlflow", action="store_true")
    a = p.parse_args(argv)

    if a.local_csv:
        from local_gold import load_gold
        gold = load_gold(a.local_csv)
    else:
        gold = load_gold_spark(a.catalog)
    model, summary, test_df = run(gold)
    print(json.dumps(summary, indent=2, default=lambda x: round(float(x), 4)))

    if a.no_mlflow:
        return summary
    import mlflow
    from mlflow.models import infer_signature
    from pyspark.sql import SparkSession
    mlflow.set_registry_uri("databricks-uc")
    user = SparkSession.builder.getOrCreate().sql("SELECT current_user()").collect()[0][0]
    mlflow.set_experiment(f"/Users/{user}/olist_late_delivery")   # jobs have no default experiment
    name = f"{a.catalog}.ml.late_delivery"
    with mlflow.start_run(run_name=f"late_delivery_{summary['champion']}"):
        mlflow.log_params({"champion": summary["champion"], "threshold": summary["threshold"], "features": ",".join(FEATURES)})
        for cand, r in summary["results"].items():
            for split, metrics in r.items():
                mlflow.log_metrics({f"{cand}.{split}.{k}": float(v) for k, v in metrics.items()})
        mlflow.log_dict(summary, "summary.json")
        sample = test_df[FEATURES].head(50)
        info = mlflow.sklearn.log_model(model, "model", registered_model_name=name,
                                        signature=infer_signature(sample, model.predict_proba(sample)[:, 1]),
                                        input_example=sample.head(5))
    client = mlflow.MlflowClient()
    new_version = max(int(v.version) for v in client.search_model_versions(f"name='{name}'"))
    new_pr = summary["results"][summary["champion"]]["test"]["pr_auc"]
    try:
        current = client.get_model_version_by_alias(name, "champion")
        current_pr = float(client.get_run(current.run_id).data.metrics.get(
            f"{client.get_run(current.run_id).data.params['champion']}.test.pr_auc", 0))
    except Exception:
        current_pr = -1.0
    client.set_model_version_tag(name, str(new_version), "threshold", str(summary["threshold"]))
    if new_pr >= current_pr:
        client.set_registered_model_alias(name, "champion", str(new_version))
        print(f"version {new_version} is the new champion (test PR-AUC {new_pr:.3f} >= {current_pr:.3f})")
    else:
        print(f"kept the current champion (test PR-AUC {current_pr:.3f} > {new_pr:.3f})")
    print("model:", info.model_uri)
    return summary


if __name__ == "__main__":
    main()
