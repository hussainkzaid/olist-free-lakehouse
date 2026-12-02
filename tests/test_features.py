import numpy as np
import pandas as pd

from features import (FEATURES, add_recent_context, add_seller_history, haversine_km, open_orders, order_frame,
                      seller_history, training_set)


def test_haversine_sao_paulo_to_rio():
    d = haversine_km(pd.Series([-23.55]), pd.Series([-46.63]), pd.Series([-22.91]), pd.Series([-43.17]))
    assert 340 < float(d.iloc[0]) < 370


def test_order_frame_has_one_row_per_order(gold):
    o = order_frame(gold["fact_sales"], gold["dim_customer"], gold["dim_product"], gold["dim_store"])
    assert o["order_id"].is_unique
    assert len(o) == gold["fact_sales"]["order_id"].nunique()


def test_features_complete_after_context(gold):
    o = add_recent_context(order_frame(gold["fact_sales"], gold["dim_customer"], gold["dim_product"], gold["dim_store"]))
    o = add_seller_history(o, seller_history(o))
    assert set(FEATURES) <= set(o.columns)
    assert o["network_late_rate_30d"].between(0, 1).all()


def test_recent_context_ignores_future_deliveries():
    """An order must not see deliveries that happen after it was placed."""
    base = dict(customer_state="SP", order_status="delivered", estimated_delivery_date=pd.Timestamp("2018-01-20"))
    rows = [dict(base, order_id="a", purchase_ts=pd.Timestamp("2018-01-01"), delivered_customer_ts=pd.Timestamp("2018-01-30"), is_late=True),
            dict(base, order_id="b", purchase_ts=pd.Timestamp("2018-01-05"), delivered_customer_ts=pd.Timestamp("2018-01-10"), is_late=False)]
    o = add_recent_context(pd.DataFrame(rows))
    # order "b" was placed on Jan 5, before order "a" (late) was delivered on Jan 30 -> must not see it
    rate_b = o.loc[o.order_id == "b", "network_late_rate_30d"].iloc[0]
    overall = 0.5
    assert np.isclose(rate_b, overall)


def test_seller_history_uses_only_the_past(gold):
    o = order_frame(gold["fact_sales"], gold["dim_customer"], gold["dim_product"], gold["dim_store"])
    cut = pd.Timestamp("2017-06-01")
    h = seller_history(o, before=cut)
    used = o[(o.purchase_ts < cut) & o.is_late.notna()]
    assert h["seller_orders"].sum() == len(used)


def test_training_and_open_orders_do_not_overlap(gold):
    o = order_frame(gold["fact_sales"], gold["dim_customer"], gold["dim_product"], gold["dim_store"])
    assert not set(training_set(o).order_id) & set(open_orders(o, max_age_days=None).order_id)


def test_open_orders_ignores_old_undelivered_orders(gold):
    """Orders that never got delivered years ago must not be scored as open forever."""
    o = order_frame(gold["fact_sales"], gold["dim_customer"], gold["dim_product"], gold["dim_store"])
    all_open = open_orders(o, max_age_days=None)
    recent = open_orders(o, max_age_days=45)
    assert len(all_open) > 0 and len(recent) < len(all_open)
    assert (recent["purchase_ts"] >= o["purchase_ts"].max() - pd.Timedelta(days=45)).all()
