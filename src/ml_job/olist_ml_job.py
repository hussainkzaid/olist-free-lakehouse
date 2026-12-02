"""GENERATED FILE - do not edit. Built by scripts/bundle_ml.py from src/ml/*.py.

All late-delivery ML code in one file, so a Databricks job task only has to read a single workspace file.
    python olist_ml_job.py train|score|drift --catalog olist
"""
from __future__ import annotations


# ---------------------------------------------------------------- from src/ml/br_holidays.py
"""Brazilian national holidays + Black Friday, for delivery-risk features.

Uses the `holidays` package (python-holidays) when it is installed; otherwise falls back to a built-in
calendar: the fixed national holidays plus the Easter-based ones (Carnival, Good Friday, Corpus Christi).
Carnival and Corpus Christi are optional days off in many states but slow logistics everywhere, so they count.
"""

from datetime import date, timedelta
from functools import lru_cache

import numpy as np
import pandas as pd

FIXED = [(1, 1), (4, 21), (5, 1), (9, 7), (10, 12), (11, 2), (11, 15), (12, 25)]


def easter(year: int) -> date:
    """Gregorian Easter Sunday (anonymous Gregorian algorithm)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    month = (h + l_ - 7 * m + 114) // 31
    day = ((h + l_ - 7 * m + 114) % 31) + 1
    return date(year, month, day)


def black_friday(year: int) -> date:
    """Fourth Friday of November."""
    d = date(year, 11, 1)
    first_friday = d + timedelta(days=(4 - d.weekday()) % 7)
    return first_friday + timedelta(weeks=3)


@lru_cache(maxsize=None)
def holiday_dates(year: int) -> frozenset[date]:
    days = {date(year, m, d) for m, d in FIXED}
    e = easter(year)
    days |= {e - timedelta(days=48), e - timedelta(days=47), e - timedelta(days=2), e + timedelta(days=60)}
    try:  # python-holidays adds anything we missed (e.g. new national holidays)
        import holidays as pyholidays
        days |= set(pyholidays.Brazil(years=year).keys())
    except ImportError:
        pass
    return frozenset(days)


def _calendar(start_year: int, end_year: int) -> np.ndarray:
    days = sorted(d for y in range(start_year, end_year + 1) for d in holiday_dates(y))
    return np.array(days, dtype="datetime64[D]")


def add_holiday_features(orders: pd.DataFrame) -> pd.DataFrame:
    """holidays_in_window: national holidays between purchase and promised date
    days_to_next_holiday: days from purchase to the next holiday (capped at 60)
    black_friday_window: purchased from 3 days before to 10 days after Black Friday"""
    out = orders.copy()
    buy = out["purchase_ts"].dt.normalize().values.astype("datetime64[D]")
    due = out["estimated_delivery_date"].dt.normalize().values.astype("datetime64[D]")
    years = pd.DatetimeIndex(out["purchase_ts"]).year
    cal = _calendar(int(years.min()), int(years.max()) + 1)
    start = np.searchsorted(cal, buy, side="left")
    end = np.searchsorted(cal, due, side="right")
    out["holidays_in_window"] = np.clip(end - start, 0, None)
    nxt = cal[np.clip(start, 0, len(cal) - 1)]
    out["days_to_next_holiday"] = np.clip((nxt - buy).astype(int), 0, 60)
    bf = np.array([np.datetime64(black_friday(int(y))) for y in years], dtype="datetime64[D]")
    delta = (buy - bf).astype(int)
    out["black_friday_window"] = ((delta >= -3) & (delta <= 10)).astype(int)
    return out


# ---------------------------------------------------------------- from src/ml/features.py
"""Feature engineering for the late-delivery model. Pure pandas, so it runs the same way
on Databricks (gold tables -> toPandas) and on a laptop (local_gold.py builds the same frames from the CSVs).

One row per order. Label: is_late (delivered after the promised date).
"""

import numpy as np
import pandas as pd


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


# ---------------------------------------------------------------- from src/ml/modeling.py
"""Model building and evaluation (scikit-learn; LightGBM when it is installed)."""

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, precision_recall_curve, recall_score, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, OrdinalEncoder, StandardScaler


try:  # LightGBM is used on Databricks (installed by the job); scikit-learn's equivalent otherwise
    from lightgbm import LGBMClassifier
except ImportError:  # pragma: no cover
    LGBMClassifier = None


def baseline_pipeline() -> Pipeline:
    pre = ColumnTransformer([
        ("num", Pipeline([("imp", SimpleImputer(strategy="median")), ("sc", StandardScaler())]), NUMERIC),
        ("cat", OneHotEncoder(handle_unknown="ignore", min_frequency=50), CATEGORICAL),
    ])
    return Pipeline([("pre", pre), ("clf", LogisticRegression(max_iter=2000, class_weight="balanced"))])


def boosted_pipeline(seed: int = 42) -> Pipeline:
    pre = ColumnTransformer([
        ("num", "passthrough", NUMERIC),
        ("cat", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1,
                               encoded_missing_value=-1), CATEGORICAL),
    ], verbose_feature_names_out=False)
    n_num = len(NUMERIC)
    if LGBMClassifier is not None:
        clf = LGBMClassifier(n_estimators=600, learning_rate=0.03, num_leaves=31, min_child_samples=50,
                             subsample=0.8, subsample_freq=1, colsample_bytree=0.8,
                             class_weight="balanced", random_state=seed, verbose=-1)
    else:
        clf = HistGradientBoostingClassifier(max_iter=400, learning_rate=0.05, max_leaf_nodes=31,
                                             min_samples_leaf=50, l2_regularization=1.0,
                                             categorical_features=list(range(n_num, n_num + len(CATEGORICAL))),
                                             class_weight="balanced", random_state=seed)
    return Pipeline([("pre", pre), ("clf", clf)])


def evaluate(model: Pipeline, X: pd.DataFrame, y: pd.Series, threshold: float | None = None) -> dict:
    p = model.predict_proba(X[FEATURES])[:, 1]
    top10 = p >= np.quantile(p, 0.90)
    m = {
        "roc_auc": roc_auc_score(y, p),
        "pr_auc": average_precision_score(y, p),
        "base_rate": float(y.mean()),
        "recall_top10pct": float(y[top10].sum() / max(y.sum(), 1)),
        "precision_top10pct": float(y[top10].mean()),
    }
    if threshold is not None:
        m["recall_at_threshold"] = recall_score(y, p >= threshold)
    return m


def best_threshold(model: Pipeline, X: pd.DataFrame, y: pd.Series) -> float:
    """Threshold that maximises F1 on validation data: above it an order is flagged 'high risk'."""
    p = model.predict_proba(X[FEATURES])[:, 1]
    prec, rec, thr = precision_recall_curve(y, p)
    f1 = 2 * prec * rec / np.clip(prec + rec, 1e-9, None)
    return float(thr[np.argmax(f1[:-1])])


def time_split(df: pd.DataFrame, valid_start: str, test_start: str):
    """Train on older orders, validate on the next period, test on the newest. Never shuffle time."""
    ts = df["purchase_ts"]
    return (df[ts < valid_start], df[(ts >= valid_start) & (ts < test_start)], df[ts >= test_start])


def fit(model: Pipeline, df: pd.DataFrame) -> Pipeline:
    return model.fit(df[FEATURES], df[LABEL])


def feature_contributions(model: Pipeline, X: pd.DataFrame) -> pd.DataFrame:
    """Per-order contribution of each original feature to the risk score (log-odds scale).

    Logistic regression: coefficient x transformed value, one-hot columns summed back to their feature.
    Tree models: SHAP values when the shap package is installed.
    """
    pre, clf = model.named_steps["pre"], model.named_steps["clf"]
    Z = pre.transform(X[FEATURES])
    Z = Z.toarray() if hasattr(Z, "toarray") else np.asarray(Z, dtype=float)
    names = list(pre.get_feature_names_out())
    if isinstance(clf, LogisticRegression):
        contrib = Z * clf.coef_[0]
    else:
        import shap  # installed in the Databricks ML environment
        sv = shap.TreeExplainer(clf).shap_values(Z)
        contrib = sv[1] if isinstance(sv, list) else sv
    df = pd.DataFrame(contrib, columns=names, index=X.index)
    owner = {}
    for n in names:
        base = n.split("__", 1)[-1]
        owner[n] = next((f for f in FEATURES if base == f or base.startswith(f + "_")), base)
    return df.T.groupby(pd.Series(owner)).sum().T


def top_reasons(model: Pipeline, X: pd.DataFrame, k: int = 3) -> pd.Series:
    """Comma-separated names of the k features pushing each order's risk up the most."""
    c = feature_contributions(model, X)
    return c.apply(lambda r: ", ".join(r[r > 0].sort_values(ascending=False).index[:k]), axis=1)


# ---------------------------------------------------------------- from src/ml/local_gold.py
"""Builds the gold tables in pandas straight from the Olist CSVs, mirroring src/gold/build_gold.py.

Use it on Days 1-2 (before the real gold tables exist) and in tests / CI.
    gold = load_gold("path/to/olist_csv_folder")      # dict: fact_sales, dim_customer, dim_product, dim_store
"""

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


# ---------------------------------------------------------------- from src/ml/train.py
"""Train the late-delivery model, pick the best candidate, log everything to MLflow and register it.

Databricks (weekly job):  python train.py --catalog olist
Laptop / CI (no Spark):   python train.py --local-csv path/to/olist_csvs --no-mlflow
"""

import argparse
import json
import sys
from pathlib import Path

import pandas as pd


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


def train_main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--catalog", default="olist")
    p.add_argument("--local-csv", default=None)
    p.add_argument("--no-mlflow", action="store_true")
    a = p.parse_args(argv)

    if a.local_csv:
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


# ---------------------------------------------------------------- from src/ml/score.py
"""Daily batch scoring: every open order gets a late-delivery risk score and the top reasons.

Writes {catalog}.gold.order_delivery_risk (replaced each run). The dashboard's "Delivery & AI" page reads it.
Databricks:  python score.py --catalog olist
"""

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd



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


def score_main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--catalog", default="olist")
    a = p.parse_args(argv)

    import mlflow
    from pyspark.sql import SparkSession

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


# ---------------------------------------------------------------- from src/ml/monitor_drift.py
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

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd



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


def drift_main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--catalog", default="olist")
    p.add_argument("--local-csv", default=None)
    p.add_argument("--reference-end", default=None)
    p.add_argument("--current-start", default=None)
    p.add_argument("--report-dir", default=None)
    a = p.parse_args(argv)

    if a.local_csv:
        gold = load_gold(a.local_csv)
    else:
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


# ---------------------------------------------------------------- entry point
COMMANDS = {"train": train_main, "score": score_main, "drift": drift_main}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        sys.exit(f"usage: olist_ml_job.py {{{'|'.join(COMMANDS)}}} [options]")
    COMMANDS[sys.argv[1]](sys.argv[2:])
