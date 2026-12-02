"""Feature engineering for the late-delivery model. Pure pandas, so it runs the same way
on Databricks (gold tables -> toPandas) and on a laptop (local_gold.py builds the same frames from the CSVs).

One row per order. Label: is_late (delivered after the promised date).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from br_holidays import add_holiday_features

NUMERIC = ["promised_days", "n_items", "n_sellers", "total_price", "total_freight", "freight_ratio",
           "total_weight_g", "total_volume_cm3", "distance_km", "same_state",
           "purchase_dow", "purchase_hour", "seller_late_rate", "seller_orders", "installments",
           "orders_last_7d", "state_late_rate_30d", "network_late_rate_30d",
           "holidays_in_window", "days_to_next_holiday", "black_friday_window"]
CATEGORICAL = ["customer_state", "seller_state", "main_category", "main_payment_type"]
FEATURES = NUMERIC + CATEGORICAL
LABEL = "is_late"


def haversine_km(lat1, lng1, lat2, lng2):
    lat1, lng1, lat2, lng2 = (np.radians(x.astype(float)) for x in (lat1, lng1, lat2, lng2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lng2 - lng1) / 2) ** 2
    return 6371.0 * 2 * np.arcsin(np.sqrt(a))


def order_frame(fact: pd.DataFrame, dim_customer: pd.DataFrame, dim_product: pd.DataFrame,
                dim_store: pd.DataFrame) -> pd.DataFrame:
    """Collapse fact_sales (one row per item) to one row per order and attach locations and product sizes."""
    f = fact.merge(dim_product[["product_key", "category", "weight_g", "volume_cm3"]], on="product_key", how="left")
    f = f.sort_values(["order_id", "price"], ascending=[True, False])
    g = f.groupby("order_id", sort=False)
    o = g.agg(
        purchase_ts=("purchase_ts", "first"),
        estimated_delivery_date=("estimated_delivery_date", "first"),
        delivered_customer_ts=("delivered_customer_ts", "first"),
        order_status=("order_status", "first"),
        is_late=("is_late", "first"),
        customer_key=("customer_key", "first"),
        store_key=("store_key", "first"),              # seller of the most expensive item
        main_category=("category", "first"),
        main_payment_type=("main_payment_type", "first"),
        installments=("installments", "first"),
        n_items=("order_item_id", "count"),
        n_sellers=("store_key", "nunique"),
        total_price=("price", "sum"),
        total_freight=("freight_value", "sum"),
        total_weight_g=("weight_g", "sum"),
        total_volume_cm3=("volume_cm3", "sum"),
    ).reset_index()
    cust = dim_customer[["customer_key", "state", "lat", "lng"]].rename(
        columns={"state": "customer_state", "lat": "c_lat", "lng": "c_lng"})
    store = dim_store[["store_key", "state", "lat", "lng"]].rename(
        columns={"state": "seller_state", "lat": "s_lat", "lng": "s_lng"})
    o = o.merge(cust, on="customer_key", how="left").merge(store, on="store_key", how="left")

    o["purchase_ts"] = pd.to_datetime(o["purchase_ts"])
    o["estimated_delivery_date"] = pd.to_datetime(o["estimated_delivery_date"])
    o["delivered_customer_ts"] = pd.to_datetime(o["delivered_customer_ts"])
    o["promised_days"] = (o["estimated_delivery_date"] - o["purchase_ts"].dt.normalize()).dt.days
    o["total_price"] = o["total_price"].astype(float)
    o["total_freight"] = o["total_freight"].astype(float)
    o["freight_ratio"] = o["total_freight"] / o["total_price"].replace(0, np.nan)
    o["distance_km"] = haversine_km(o["c_lat"], o["c_lng"], o["s_lat"], o["s_lng"])
    o["same_state"] = (o["customer_state"] == o["seller_state"]).astype(int)
    o["purchase_month"] = o["purchase_ts"].dt.month
    o["purchase_dow"] = o["purchase_ts"].dt.dayofweek
    o["purchase_hour"] = o["purchase_ts"].dt.hour
    o = add_holiday_features(o)
    return o.drop(columns=["c_lat", "c_lng", "s_lat", "s_lng"])


def seller_history(orders: pd.DataFrame, before: pd.Timestamp | None = None, prior_weight: float = 20.0) -> pd.DataFrame:
    """Each seller's smoothed late rate from delivered orders purchased before `before` (no peeking at the future).

    Smoothing pulls sellers with few orders towards the overall late rate.
    """
    h = orders[orders["is_late"].notna()]
    if before is not None:
        h = h[h["purchase_ts"] < before]
    overall = float(h["is_late"].astype(float).mean())
    s = h.groupby("store_key")["is_late"].agg(["sum", "count"]).reset_index()
    s["seller_late_rate"] = (s["sum"] + prior_weight * overall) / (s["count"] + prior_weight)
    s = s.rename(columns={"count": "seller_orders"})[["store_key", "seller_late_rate", "seller_orders"]]
    s.attrs["overall"] = overall
    return s


def add_seller_history(orders: pd.DataFrame, hist: pd.DataFrame) -> pd.DataFrame:
    out = orders.drop(columns=[c for c in ("seller_late_rate", "seller_orders") if c in orders]).merge(
        hist, on="store_key", how="left")
    out["seller_late_rate"] = out["seller_late_rate"].fillna(hist.attrs.get("overall", out["seller_late_rate"].mean()))
    out["seller_orders"] = out["seller_orders"].fillna(0)
    return out


def training_set(orders: pd.DataFrame) -> pd.DataFrame:
    """Delivered orders only (the label is known)."""
    d = orders[(orders["order_status"] == "delivered") & orders["is_late"].notna()].copy()
    d[LABEL] = d[LABEL].astype(int)
    return d


OPEN_ORDER_MAX_AGE_DAYS = 45


def open_orders(orders: pd.DataFrame, max_age_days: int | None = OPEN_ORDER_MAX_AGE_DAYS) -> pd.DataFrame:
    """Orders still on their way: the ones worth scoring.

    Only orders bought in the last `max_age_days` before the newest order in the data count. Without this,
    the 2,965 historical orders that were never delivered (2016-2018) and every simulated order that never
    closes would be scored forever, and the open-order list (and the high-risk alert) would grow every day.
    The window is relative to the newest purchase, not today, so the 2018 demo sample still has open orders.
    """
    o = orders[orders["delivered_customer_ts"].isna() & ~orders["order_status"].isin(["canceled", "unavailable"])]
    if max_age_days is not None and not orders.empty:
        newest = orders["purchase_ts"].max()
        o = o[o["purchase_ts"] >= newest - pd.Timedelta(days=max_age_days)]
    return o.copy()


def add_recent_context(orders: pd.DataFrame, history: pd.DataFrame | None = None, window_days: int = 30) -> pd.DataFrame:
    """How busy and how late the network was when each order was placed.

    Uses only information known at purchase time:
      orders_last_7d         orders purchased in the 7 days before this one (demand pressure)
      state_late_rate_30d    late share of deliveries to the same state completed in the previous 30 days
      network_late_rate_30d  the same for all of Brazil
    `history` = all orders (defaults to `orders`); deliveries count only once they have happened.
    """
    hist = orders if history is None else history
    out = orders.copy()
    day = out["purchase_ts"].dt.normalize()

    daily = hist.groupby(hist["purchase_ts"].dt.normalize()).size()
    daily = daily.reindex(pd.date_range(daily.index.min(), max(daily.index.max(), day.max()), freq="D"), fill_value=0)
    last7 = daily.rolling(7, min_periods=1).sum().shift(1).fillna(0)
    out["orders_last_7d"] = day.map(last7).fillna(0).values

    dlv = hist[hist["delivered_customer_ts"].notna() & hist["is_late"].notna()].copy()
    dlv["d"] = dlv["delivered_customer_ts"].dt.normalize()
    dlv["late"] = dlv["is_late"].astype(float)
    overall = float(dlv["late"].mean()) if len(dlv) else 0.08

    def rolling_rate(frame: pd.DataFrame) -> pd.Series:
        agg = frame.groupby("d")["late"].agg(["sum", "count"])
        idx = pd.date_range(agg.index.min(), max(agg.index.max(), day.max()), freq="D")
        agg = agg.reindex(idx, fill_value=0).rolling(window_days, min_periods=1).sum().shift(1)
        return (agg["sum"] + 5 * overall) / (agg["count"] + 5)          # smoothed towards the overall rate

    net = rolling_rate(dlv)
    out["network_late_rate_30d"] = day.map(net).fillna(overall).values
    out["state_late_rate_30d"] = overall
    for state, grp in dlv.groupby("customer_state"):
        rate = rolling_rate(grp)
        mask = out["customer_state"] == state
        out.loc[mask, "state_late_rate_30d"] = day[mask].map(rate).fillna(overall).values
    return out
