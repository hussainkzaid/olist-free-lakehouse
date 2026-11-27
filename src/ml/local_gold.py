"""Builds the gold tables in pandas straight from the Olist CSVs, mirroring src/gold/build_gold.py.

Use it on Days 1-2 (before the real gold tables exist) and in tests / CI.
    from local_gold import load_gold
    gold = load_gold("path/to/olist_csv_folder")      # dict: fact_sales, dim_customer, dim_product, dim_store
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


def _key(s: pd.Series) -> pd.Series:
    # stand-in for Spark's xxhash64: any stable id works locally
    return pd.util.hash_pandas_object(s, index=False).astype("int64")


def load_gold(csv_dir: str | Path) -> dict[str, pd.DataFrame]:
    d = Path(csv_dir)
    rd = lambda n, **k: pd.read_csv(d / n, **k)  # noqa: E731
    zip_dtype = {"customer_zip_code_prefix": str, "seller_zip_code_prefix": str, "geolocation_zip_code_prefix": str}
    orders = rd("olist_orders_dataset.csv", parse_dates=["order_purchase_timestamp", "order_delivered_customer_date",
                                                          "order_estimated_delivery_date"])
    items = rd("olist_order_items_dataset.csv")
    pays = rd("olist_order_payments_dataset.csv")
    reviews = rd("olist_order_reviews_dataset.csv")
    cust = rd("olist_customers_dataset.csv", dtype=zip_dtype)
    prod = rd("olist_products_dataset.csv")
    sell = rd("olist_sellers_dataset.csv", dtype=zip_dtype)
    geo = rd("olist_geolocation_dataset.csv", dtype=zip_dtype)
    tr = pd.read_csv(d / "product_category_name_translation.csv", encoding="utf-8-sig")

    geo = (geo.assign(zip_prefix=geo.geolocation_zip_code_prefix.str.zfill(5))
              .groupby("zip_prefix").agg(lat=("geolocation_lat", "mean"), lng=("geolocation_lng", "mean")).reset_index())

    # dim_customer: latest address per real person
    co = cust.merge(orders[["customer_id", "order_purchase_timestamp"]], on="customer_id", how="left")
    co = co.sort_values("order_purchase_timestamp", ascending=False).drop_duplicates("customer_unique_id")
    dim_customer = (co.assign(zip_prefix=co.customer_zip_code_prefix.str.zfill(5))
                      .merge(geo, on="zip_prefix", how="left")
                      .assign(customer_key=lambda x: _key(x.customer_unique_id))
                      .rename(columns={"customer_city": "city", "customer_state": "state"})
                      [["customer_key", "customer_unique_id", "zip_prefix", "city", "state", "lat", "lng"]])

    p = prod.merge(tr, on="product_category_name", how="left")
    dim_product = pd.DataFrame({
        "product_key": _key(p.product_id), "product_id": p.product_id,
        "category": p.product_category_name_english.fillna(p.product_category_name).fillna("unknown"),
        "weight_g": p.product_weight_g,
        "volume_cm3": p.product_length_cm * p.product_height_cm * p.product_width_cm,
    })

    s = sell.assign(zip_prefix=sell.seller_zip_code_prefix.str.zfill(5)).merge(geo, on="zip_prefix", how="left")
    dim_store = pd.DataFrame({"store_key": _key(s.seller_id), "store_id": s.seller_id, "state": s.seller_state,
                              "lat": s.lat, "lng": s.lng})

    pay = (pays.sort_values("payment_value", ascending=False).groupby("order_id")
               .agg(main_payment_type=("payment_type", "first"), installments=("payment_installments", "max"))
               .reset_index())
    rev = reviews.groupby("order_id").review_score.mean().rename("review_score").reset_index()

    f = (items.merge(orders, on="order_id").merge(cust[["customer_id", "customer_unique_id"]], on="customer_id")
              .merge(pay, on="order_id", how="left").merge(rev, on="order_id", how="left"))
    delivered = f.order_delivered_customer_date.notna()
    fact = pd.DataFrame({
        "order_id": f.order_id, "order_item_id": f.order_item_id,
        "customer_key": _key(f.customer_unique_id), "product_key": _key(f.product_id), "store_key": _key(f.seller_id),
        "order_status": f.order_status, "purchase_ts": f.order_purchase_timestamp,
        "estimated_delivery_date": f.order_estimated_delivery_date.dt.normalize(),
        "delivered_customer_ts": f.order_delivered_customer_date,
        "main_payment_type": f.main_payment_type, "installments": f.installments,
        "price": f.price, "freight_value": f.freight_value, "review_score": f.review_score,
        "is_late": np.where(delivered, f.order_delivered_customer_date.dt.normalize() > f.order_estimated_delivery_date.dt.normalize(), None),
    })
    return {"fact_sales": fact, "dim_customer": dim_customer, "dim_product": dim_product, "dim_store": dim_store}
