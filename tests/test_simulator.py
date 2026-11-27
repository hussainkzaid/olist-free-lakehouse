import json
from datetime import datetime

from simulate_orders import generate, load_reference, main


def test_generated_orders_reuse_real_ids(landing):
    ref = load_reference(landing / "raw")
    orders, items, payments = generate(ref, 40, datetime(2026, 1, 1, 12), seed=1)
    assert len(orders) == 40 and len(payments) == 40 and len(items) >= 40
    assert {i["product_id"] for i in items} <= set(ref["offers"].product_id)
    assert {o["customer_unique_id"] for o in orders} <= set(ref["customers"].customer_unique_id)
    assert all(o["order_delivered_customer_date"] is None for o in orders)       # open orders only
    for o in orders:
        assert o["order_approved_at"] >= o["order_purchase_timestamp"]
        assert o["order_estimated_delivery_date"] > o["order_purchase_timestamp"]


def test_payment_matches_items(landing):
    orders, items, payments = generate(load_reference(landing / "raw"), 25, datetime(2026, 1, 1), seed=3)
    for pay in payments:
        total = sum(i["price"] + i["freight_value"] for i in items if i["order_id"] == pay["order_id"])
        assert abs(total - pay["payment_value"]) < 0.02


def test_cli_writes_json_lines(landing):
    main(["--raw-dir", str(landing / "raw"), "--out-dir", str(landing / "sim"), "--orders", "5", "--seed", "9"])
    files = list((landing / "sim" / "orders").glob("*.json"))
    assert len(files) == 1
    rows = [json.loads(line) for line in files[0].read_text().splitlines()]
    assert len(rows) == 5 and "order_id" in rows[0]
