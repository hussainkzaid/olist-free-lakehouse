"""Data access for the Streamlit app.

Two modes:
  live  - reads the gold views from your Databricks SQL warehouse (credentials in Streamlit secrets)
  demo  - no Databricks needed: rebuilds the same tables from the 3,000-order sample in the repo,
          so the public demo on Streamlit Community Cloud always works
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "ml"))
SAMPLE = ROOT / "tests" / "fixtures" / "olist_sample"

VIEWS = {
    "monthly": "SELECT * FROM {c}.gold.v_monthly_revenue ORDER BY month",
    "categories": "SELECT * FROM {c}.gold.v_category_sales ORDER BY revenue DESC LIMIT 15",
    "states": "SELECT * FROM {c}.gold.v_delivery_by_state ORDER BY late_pct DESC",
    "risk": "SELECT order_id, purchase_ts, estimated_delivery_date, customer_state, store_id, risk_score, risk_band, "
            "top_reasons FROM {c}.gold.v_open_order_risk ORDER BY risk_score DESC LIMIT 500",
    "dq": "SELECT * FROM {c}.gold.v_dq_health ORDER BY run_ts",
}


def live_tables(host: str, http_path: str, token: str, catalog: str = "olist") -> dict[str, pd.DataFrame]:
    from databricks import sql   # databricks-sql-connector
    out = {}
    with sql.connect(server_hostname=host.replace("https://", ""), http_path=http_path, access_token=token) as conn:
        for name, q in VIEWS.items():
            with conn.cursor() as cur:
                cur.execute(q.format(c=catalog))
                out[name] = pd.DataFrame(cur.fetchall(), columns=[d[0] for d in cur.description])
    return out


def demo_tables(sample_dir: Path = SAMPLE) -> dict[str, pd.DataFrame]:
    """Same shapes as the gold views, computed in pandas from the bundled sample."""
    import train
    from local_gold import load_gold
    from score import score_frame

    g = load_gold(sample_dir)
    f = (g["fact_sales"].merge(g["dim_product"][["product_key", "category"]], on="product_key")
                        .merge(g["dim_customer"][["customer_key", "state"]], on="customer_key")
                        .rename(columns={"state": "customer_state"}))
    f = f[~f["order_status"].isin(["canceled", "unavailable"])].copy()
    f["gross_amount"] = f["price"] + f["freight_value"]
    f["month"] = f["purchase_ts"].dt.to_period("M").dt.to_timestamp()

    monthly = f.groupby("month").agg(orders=("order_id", "nunique"), revenue=("gross_amount", "sum")).reset_index()
    monthly["avg_order_value"] = monthly["revenue"] / monthly["orders"]
    categories = (f.groupby("category").agg(orders=("order_id", "nunique"), revenue=("gross_amount", "sum"),
                                             avg_review=("review_score", "mean"))
                    .sort_values("revenue", ascending=False).head(15).reset_index())
    d = f[f["is_late"].notna()].copy()
    d["late"] = d["is_late"].astype(float)
    d["delivery_days"] = (d["delivered_customer_ts"] - d["purchase_ts"]).dt.days
    states = (d.groupby("customer_state").agg(delivered_items=("late", "size"), late_pct=("late", "mean"),
                                               avg_delivery_days=("delivery_days", "mean"))
                .assign(late_pct=lambda x: (100 * x.late_pct).round(1))
                .sort_values("late_pct", ascending=False).reset_index())

    model, summary, _ = train.run(g, valid_start="2018-03-01", test_start="2018-05-01")
    risk = score_frame(model, g, summary["threshold"], max_age_days=None).head(500)   # 2018 sample: no age window
    stores = g["dim_store"][["store_key", "store_id"]]
    risk = risk.merge(stores, on="store_key", how="left").drop(columns="store_key")

    dq = demo_quality(sample_dir)
    return {"monthly": monthly, "categories": categories, "states": states, "risk": risk, "dq": dq}


def demo_quality(sample_dir: Path = SAMPLE) -> pd.DataFrame:
    """Apply the same rules as the silver pipeline to the sample files and count what would be quarantined."""
    rd = lambda n: pd.read_csv(sample_dir / n)  # noqa: E731
    checks = {
        "orders": (rd("olist_orders_dataset.csv"),
                   lambda d: d.order_id.notna() & d.customer_id.notna() & d.order_purchase_timestamp.notna()),
        "order_items": (rd("olist_order_items_dataset.csv"),
                        lambda d: d.product_id.notna() & d.seller_id.notna() & (d.price >= 0) & (d.freight_value >= 0)),
        "order_payments": (rd("olist_order_payments_dataset.csv"), lambda d: d.order_id.notna() & (d.payment_value >= 0)),
        "order_reviews": (rd("olist_order_reviews_dataset.csv"),
                          lambda d: d.review_id.notna() & pd.to_numeric(d.review_score, errors="coerce").between(1, 5)),
    }
    rows = []
    for name, (df, rule) in checks.items():
        ok = rule(df)
        rows.append((name, int(ok.sum()), int((~ok).sum())))
    dq = pd.DataFrame(rows, columns=["table_name", "silver_rows", "quarantined_rows"])
    dq["quarantine_pct"] = (100 * dq.quarantined_rows / (dq.silver_rows + dq.quarantined_rows)).round(3)
    dq.insert(0, "run_ts", pd.Timestamp.now().normalize())
    return dq
