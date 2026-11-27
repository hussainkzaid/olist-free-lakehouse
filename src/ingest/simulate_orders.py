"""Order simulator: drops a batch of new, realistic orders as JSON files into the landing volume.

Why: the Olist CSVs are a one-off historical snapshot. New files every day let us prove that
Auto Loader only loads what is new (incremental loading) and give the AI model open orders to score.

New orders reuse real customer, product and seller ids so every join in silver and gold still works.
They are "open" orders (approved / shipped, not yet delivered), exactly what the late-delivery
model is meant to score.

Runs as the first task of the daily job:  python simulate_orders.py --catalog olist --orders 300
Runs locally too (for tests):            python simulate_orders.py --raw-dir data/raw --out-dir /tmp/sim
"""
from __future__ import annotations

import argparse
import json
import random
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

TABLES = {
    "customers": "customers/olist_customers_dataset.csv",
    "products": "products/olist_products_dataset.csv",
    "sellers": "sellers/olist_sellers_dataset.csv",
    "order_items": "order_items/olist_order_items_dataset.csv",
}
STATUSES = [("approved", 0.35), ("invoiced", 0.15), ("processing", 0.15), ("shipped", 0.35)]
PAYMENT_TYPES = [("credit_card", 0.74), ("boleto", 0.19), ("voucher", 0.05), ("debit_card", 0.02)]


def _pick(rng: random.Random, weighted):
    r, acc = rng.random(), 0.0
    for value, w in weighted:
        acc += w
        if r <= acc:
            return value
    return weighted[-1][0]


def load_reference(raw_dir: Path) -> dict[str, pd.DataFrame]:
    """Read only the columns the simulator needs from the landing CSVs."""
    ref = {
        "customers": pd.read_csv(raw_dir / TABLES["customers"], usecols=["customer_unique_id", "customer_zip_code_prefix", "customer_city", "customer_state"], dtype=str),
        "sellers": pd.read_csv(raw_dir / TABLES["sellers"], usecols=["seller_id"], dtype=str),
        "items": pd.read_csv(raw_dir / TABLES["order_items"], usecols=["product_id", "seller_id", "price", "freight_value"]),
    }
    ref["customers"] = ref["customers"].drop_duplicates("customer_unique_id")
    # one typical (median) price + freight per product/seller pair, so prices stay realistic
    ref["offers"] = ref["items"].groupby(["product_id", "seller_id"], as_index=False)[["price", "freight_value"]].median()
    return ref


def generate(ref: dict[str, pd.DataFrame], n_orders: int, now: datetime, seed: int | None = None):
    """Return (orders, items, payments) as lists of dicts with the same columns as the Olist CSVs."""
    rng = random.Random(seed)
    customers = ref["customers"].sample(n=n_orders, replace=True, random_state=rng.randint(0, 2**31 - 1))
    offers = ref["offers"]
    orders, items, payments = [], [], []
    fmt = "%Y-%m-%d %H:%M:%S"
    for _, c in customers.iterrows():
        order_id = uuid.UUID(int=rng.getrandbits(128)).hex
        customer_id = uuid.UUID(int=rng.getrandbits(128)).hex      # Olist gives every order its own customer_id
        purchase = now - timedelta(minutes=rng.randint(0, 24 * 60))
        approved = min(purchase + timedelta(minutes=rng.randint(5, 600)), now)
        status = _pick(rng, STATUSES)
        promised_days = rng.choice([7, 10, 12, 15, 18, 20, 21, 24, 26, 30])
        orders.append({
            "order_id": order_id,
            "customer_id": customer_id,
            "customer_unique_id": c.customer_unique_id,
            "customer_zip_code_prefix": c.customer_zip_code_prefix,
            "customer_city": c.customer_city,
            "customer_state": c.customer_state,
            "order_status": status,
            "order_purchase_timestamp": purchase.strftime(fmt),
            "order_approved_at": approved.strftime(fmt),
            "order_delivered_carrier_date": (approved + timedelta(days=rng.randint(1, 3))).strftime(fmt) if status == "shipped" else None,
            "order_delivered_customer_date": None,
            "order_estimated_delivery_date": (purchase + timedelta(days=promised_days)).strftime("%Y-%m-%d 00:00:00"),
        })
        n_items = 1 if rng.random() < 0.9 else rng.randint(2, 4)
        picked = offers.sample(n=n_items, replace=True, random_state=rng.randint(0, 2**31 - 1))
        total = 0.0
        for i, o in enumerate(picked.itertuples(index=False), start=1):
            price = round(float(o.price) * rng.uniform(0.9, 1.1), 2)
            freight = round(float(o.freight_value) * rng.uniform(0.9, 1.1), 2)
            total += price + freight
            items.append({
                "order_id": order_id, "order_item_id": i, "product_id": o.product_id, "seller_id": o.seller_id,
                "shipping_limit_date": (approved + timedelta(days=rng.randint(2, 6))).strftime(fmt),
                "price": price, "freight_value": freight,
            })
        ptype = _pick(rng, PAYMENT_TYPES)
        payments.append({
            "order_id": order_id, "payment_sequential": 1, "payment_type": ptype,
            "payment_installments": rng.randint(1, 10) if ptype == "credit_card" else 1,
            "payment_value": round(total, 2),
        })
    return orders, items, payments


def write_jsonl(rows: list[dict], folder: Path, stamp: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"batch_{stamp}.json"
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return path


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--catalog", default="olist")
    p.add_argument("--orders", type=int, default=300)
    p.add_argument("--raw-dir", default=None, help="folder holding the Olist CSV sub-folders")
    p.add_argument("--out-dir", default=None, help="folder that receives sim/orders, sim/order_items, sim/order_payments")
    p.add_argument("--seed", type=int, default=None)
    a = p.parse_args(argv)
    volume = Path(f"/Volumes/{a.catalog}/landing/raw")
    raw_dir = Path(a.raw_dir) if a.raw_dir else volume / "olist"
    out_dir = Path(a.out_dir) if a.out_dir else volume / "sim"

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    stamp = now.strftime("%Y%m%d_%H%M%S")
    orders, items, payments = generate(load_reference(raw_dir), a.orders, now, a.seed)
    for name, rows in [("orders", orders), ("order_items", items), ("order_payments", payments)]:
        path = write_jsonl(rows, out_dir / name, stamp)
        print(f"wrote {len(rows):>5} rows -> {path}")


if __name__ == "__main__":
    main()
