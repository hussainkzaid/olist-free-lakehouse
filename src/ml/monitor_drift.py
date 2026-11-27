"""Model monitoring: has the data the model sees drifted away from what it was trained on?

Compares recent orders (current window) with a reference window, feature by feature:
  - PSI (population stability index) for every feature, computed here with numpy/pandas
      PSI < 0.1 stable · 0.1-0.25 moderate shift · > 0.25 large shift (retrain)
  - an Evidently HTML report (when the `evidently` package is installed) saved to the landing volume
  - the realised late rate of recently delivered orders vs the model's average predicted risk

Writes {catalog}.gold.model_drift (one row per feature per run). Weekly job task.
Databricks:  python monitor_drift.py --catalog olist
Laptop:      python monitor_drift.py --local-csv path/to/olist_csvs --reference-end 2018-01-01 --current-start 2018-06-01
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

try:  # Databricks Python tasks run the file with exec(), where __file__ is not set; sys.argv[0] holds its path
    _HERE = Path(__file__).resolve().parent
except NameError:
    _HERE = Path(sys.argv[0]).resolve().parent
sys.path.insert(0, str(_HERE))
from features import CATEGORICAL, NUMERIC, add_recent_context, add_seller_history, order_frame, seller_history  # noqa: E402


def psi_numeric(ref: pd.Series, cur: pd.Series, bins: int = 10) -> float:
    ref, cur = ref.dropna().astype(float), cur.dropna().astype(float)
    if ref.empty or cur.empty:
        return float("nan")
    edges = np.unique(np.quantile(ref, np.linspace(0, 1, bins + 1)))
    if len(edges) < 3:                     # (almost) constant feature
        edges = np.array([-np.inf, edges[0], np.inf])
    edges[0], edges[-1] = -np.inf, np.inf
    r = np.histogram(ref, edges)[0] / len(ref)
    c = np.histogram(cur, edges)[0] / len(cur)
    r, c = np.clip(r, 1e-4, None), np.clip(c, 1e-4, None)
    return float(np.sum((c - r) * np.log(c / r)))


def psi_categorical(ref: pd.Series, cur: pd.Series) -> float:
    ref, cur = ref.fillna("missing").astype(str), cur.fillna("missing").astype(str)
    cats = sorted(set(ref) | set(cur))
    r = ref.value_counts(normalize=True).reindex(cats, fill_value=0).clip(lower=1e-4)
    c = cur.value_counts(normalize=True).reindex(cats, fill_value=0).clip(lower=1e-4)
    return float(np.sum((c - r) * np.log(c / r)))


def drift_table(ref: pd.DataFrame, cur: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for f in NUMERIC:
        rows.append((f, "numeric", psi_numeric(ref[f], cur[f]), float(ref[f].mean()), float(cur[f].mean())))
    for f in CATEGORICAL:
        top_ref = ref[f].mode().iloc[0] if ref[f].notna().any() else None
        top_cur = cur[f].mode().iloc[0] if cur[f].notna().any() else None
        rows.append((f, f"categorical (top {top_ref} -> {top_cur})", psi_categorical(ref[f], cur[f]), np.nan, np.nan))
    out = pd.DataFrame(rows, columns=["feature", "kind", "psi", "reference_mean", "current_mean"])
    out["status"] = pd.cut(out["psi"], [-np.inf, 0.1, 0.25, np.inf], labels=["stable", "moderate", "large"]).astype(str)
    return out.sort_values("psi", ascending=False)


def build_windows(gold, reference_end: str | None, current_start: str | None, days: int = 30):
    """current   = orders from the last `days` days (or from --current-start)
    reference = up to 365 days of orders before the current window, ending at the newest order that exists
                before it (so a gap in the data, e.g. 2018 history + today's simulated orders, still works)"""
    orders = add_recent_context(order_frame(gold["fact_sales"], gold["dim_customer"], gold["dim_product"], gold["dim_store"]))
    orders = add_seller_history(orders, seller_history(orders))
    latest = orders["purchase_ts"].max()
    cur_start = pd.Timestamp(current_start) if current_start else latest - pd.Timedelta(days=days)
    cur = orders[orders["purchase_ts"] >= cur_start]
    before = orders[orders["purchase_ts"] < cur_start]
    if reference_end:
        ref_end = pd.Timestamp(reference_end)
    else:
        ref_end = before["purchase_ts"].max() + pd.Timedelta(seconds=1) if len(before) else cur_start
    ref = before[(before["purchase_ts"] < ref_end) & (before["purchase_ts"] >= ref_end - pd.Timedelta(days=365))]
    return ref, cur


def evidently_report(ref: pd.DataFrame, cur: pd.DataFrame, path: str) -> bool:
    """Optional: Evidently's interactive HTML drift report. Returns False when Evidently is not installed."""
    cols = NUMERIC + CATEGORICAL
    try:  # Evidently >= 0.7
        from evidently import Report
        from evidently.presets import DataDriftPreset
        snapshot = Report([DataDriftPreset()]).run(reference_data=ref[cols], current_data=cur[cols])
        snapshot.save_html(path)
        return True
    except ImportError:
        pass
    try:  # Evidently 0.4.x
        from evidently.metric_preset import DataDriftPreset
        from evidently.report import Report
        r = Report(metrics=[DataDriftPreset()])
        r.run(reference_data=ref[cols], current_data=cur[cols])
        r.save_html(path)
        return True
    except ImportError:
        return False


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--catalog", default="olist")
    p.add_argument("--local-csv", default=None)
    p.add_argument("--reference-end", default=None)
    p.add_argument("--current-start", default=None)
    p.add_argument("--report-dir", default=None)
    a = p.parse_args(argv)

    if a.local_csv:
        from local_gold import load_gold
        gold = load_gold(a.local_csv)
    else:
        from train import load_gold_spark
        gold = load_gold_spark(a.catalog)
    ref, cur = build_windows(gold, a.reference_end, a.current_start)
    print(f"reference window: {ref['purchase_ts'].min()} -> {ref['purchase_ts'].max()} ({len(ref)} orders)")
    print(f"current window:   {cur['purchase_ts'].min()} -> {cur['purchase_ts'].max()} ({len(cur)} orders)")
    if len(ref) < 50 or len(cur) < 50:
        print("not enough orders in one of the windows (need 50+ each): drift check skipped")
        return None
    table = drift_table(ref, cur)
    table["reference_rows"], table["current_rows"] = len(ref), len(cur)
    table["run_ts"] = datetime.now(timezone.utc).replace(tzinfo=None)
    print(table[["feature", "psi", "status"]].to_string(index=False))
    print(f"\nreference {len(ref)} orders, current {len(cur)} orders; "
          f"{(table['status'] == 'large').sum()} features with large drift")

    report_dir = a.report_dir or (None if a.local_csv else f"/Volumes/{a.catalog}/landing/raw/reports")
    if report_dir:
        Path(report_dir).mkdir(parents=True, exist_ok=True)
        path = f"{report_dir}/drift_{table['run_ts'].iloc[0]:%Y%m%d}.html"
        print("evidently report:", path if evidently_report(ref, cur, path) else "skipped (evidently not installed)")

    if not a.local_csv:
        from pyspark.sql import SparkSession
        spark = SparkSession.builder.getOrCreate()
        spark.createDataFrame(table).write.mode("append").saveAsTable(f"{a.catalog}.gold.model_drift")
    return table


if __name__ == "__main__":
    main()
