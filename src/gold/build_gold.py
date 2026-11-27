"""Gold layer: builds the star schema with Spark SQL and runs the data tests.

Same tables and the same tests as the dbt project in dbt/ (kept for local runs, CI and docs). This task
exists because the Databricks dbt task copies the whole project out of workspace files, which fails on
Free Edition; one Python file avoids that.

Tables (catalog.gold): dim_date, dim_customer, dim_product, dim_store, fact_sales (incremental MERGE), v_sales
Tests: unique / not-null keys, relationships, value ranges, accepted values -> gold.test_results; fails the task
on any error-level failure.

Job task:  python build_gold.py --catalog olist            (--full-refresh to rebuild fact_sales)
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone

from pyspark.sql import SparkSession


def statements(c: str) -> dict[str, str]:
    S, G = f"{c}.silver", f"{c}.gold"
    return {
        "dim_date": f"""
CREATE OR REPLACE TABLE {G}.dim_date AS
WITH days AS (SELECT explode(sequence(to_date('2016-01-01'), date_add(current_date(), 365), interval 1 day)) AS date)
SELECT CAST(date_format(date, 'yyyyMMdd') AS INT) AS date_key, date,
       year(date) AS year, quarter(date) AS quarter, month(date) AS month,
       date_format(date, 'MMMM') AS month_name, dayofweek(date) AS day_of_week,
       date_format(date, 'EEEE') AS day_name, dayofweek(date) IN (1, 7) AS is_weekend
FROM days""",
        "dim_customer": f"""
CREATE OR REPLACE TABLE {G}.dim_customer AS
WITH customer_orders AS (
  SELECT c.customer_unique_id, c.customer_zip_code_prefix, c.customer_city, c.customer_state, o.purchase_ts
  FROM {S}.customers c LEFT JOIN {S}.orders o ON o.customer_id = c.customer_id),
latest AS (
  SELECT *, row_number() OVER (PARTITION BY customer_unique_id ORDER BY purchase_ts DESC NULLS LAST) AS rn
  FROM customer_orders)
SELECT xxhash64(l.customer_unique_id) AS customer_key, l.customer_unique_id,
       l.customer_zip_code_prefix AS zip_prefix, l.customer_city AS city, l.customer_state AS state, g.lat, g.lng
FROM latest l LEFT JOIN {S}.geolocation g ON g.zip_prefix = l.customer_zip_code_prefix
WHERE l.rn = 1""",
        "dim_product": f"""
CREATE OR REPLACE TABLE {G}.dim_product AS
SELECT xxhash64(p.product_id) AS product_key, p.product_id,
       coalesce(t.product_category_name_english, p.product_category_name, 'unknown') AS category,
       p.product_weight_g AS weight_g,
       p.product_length_cm * p.product_height_cm * p.product_width_cm AS volume_cm3,
       p.product_photos_qty AS photos_qty
FROM {S}.products p
LEFT JOIN {S}.category_translation t ON t.product_category_name = p.product_category_name""",
        "dim_store": f"""
CREATE OR REPLACE TABLE {G}.dim_store AS
SELECT xxhash64(s.seller_id) AS store_key, s.seller_id AS store_id, s.seller_zip_code_prefix AS zip_prefix,
       s.seller_city AS city, s.seller_state AS state, g.lat, g.lng
FROM {S}.sellers s LEFT JOIN {S}.geolocation g ON g.zip_prefix = s.seller_zip_code_prefix""",
    }


def fact_select(c: str) -> str:
    S = f"{c}.silver"
    return f"""
WITH pay AS (
  SELECT order_id, sum(payment_value) AS order_payment_value,
         max_by(payment_type, payment_value) AS main_payment_type, max(payment_installments) AS installments
  FROM {S}.order_payments GROUP BY order_id),
rev AS (SELECT order_id, avg(review_score) AS review_score FROM {S}.order_reviews GROUP BY order_id)
SELECT i.order_id, i.order_item_id,
       CAST(date_format(o.purchase_ts, 'yyyyMMdd') AS INT) AS order_date_key,
       xxhash64(c.customer_unique_id) AS customer_key,
       xxhash64(i.product_id) AS product_key,
       xxhash64(i.seller_id) AS store_key,
       o.order_status, o.purchase_ts, o.estimated_delivery_date, o.delivered_customer_ts,
       p.main_payment_type, p.installments,
       i.price, i.freight_value, i.price + i.freight_value AS gross_amount,
       datediff(o.estimated_delivery_date, to_date(o.purchase_ts)) AS promised_days,
       CASE WHEN o.delivered_customer_ts IS NOT NULL THEN datediff(o.delivered_customer_ts, o.purchase_ts) END AS delivery_days,
       CASE WHEN o.delivered_customer_ts IS NOT NULL
            THEN to_date(o.delivered_customer_ts) > o.estimated_delivery_date END AS is_late,
       r.review_score,
       o.purchase_month AS order_month,
       greatest(i._ingested_at, o._ingested_at) AS source_ingested_at
FROM {S}.order_items i
JOIN {S}.orders o ON o.order_id = i.order_id
JOIN (SELECT customer_id, customer_unique_id FROM {S}.customers) c ON c.customer_id = o.customer_id
LEFT JOIN pay p ON p.order_id = i.order_id
LEFT JOIN rev r ON r.order_id = i.order_id"""


def build_fact(spark, c: str, full_refresh: bool) -> str:
    t = f"{c}.gold.fact_sales"
    if full_refresh or not spark.catalog.tableExists(t):
        spark.sql(f"CREATE OR REPLACE TABLE {t} AS {fact_select(c)}")
        return "full build"
    spark.sql(f"""CREATE OR REPLACE TEMP VIEW fact_updates AS
                  SELECT * FROM ({fact_select(c)}) s
                  WHERE s.source_ingested_at > (SELECT coalesce(max(source_ingested_at), TIMESTAMP'1900-01-01') FROM {t})""")
    n = spark.table("fact_updates").count()
    spark.sql(f"""MERGE INTO {t} AS t USING fact_updates AS s
                  ON t.order_id = s.order_id AND t.order_item_id = s.order_item_id
                  WHEN MATCHED THEN UPDATE SET * WHEN NOT MATCHED THEN INSERT *""")
    return f"incremental merge of {n} rows"


def tests(c: str) -> list[tuple[str, str, str]]:
    """(name, severity, SQL returning the number of failing rows)."""
    G = f"{c}.gold"
    rel = lambda col, dim: (f"fact_sales.{col} exists in {dim}", "error",  # noqa: E731
                            f"SELECT count(*) FROM {G}.fact_sales f LEFT ANTI JOIN {G}.{dim} d ON f.{col} = d.{col}")
    uniq = lambda tbl, col: (f"{tbl}.{col} is unique", "error",  # noqa: E731
                             f"SELECT count(*) FROM (SELECT {col} FROM {G}.{tbl} GROUP BY {col} HAVING count(*) > 1)")
    notnull = lambda tbl, col: (f"{tbl}.{col} is not null", "error",  # noqa: E731
                                f"SELECT count(*) FROM {G}.{tbl} WHERE {col} IS NULL")
    return [
        ("fact_sales (order_id, order_item_id) is unique", "error",
         f"SELECT count(*) FROM (SELECT order_id, order_item_id FROM {G}.fact_sales GROUP BY 1, 2 HAVING count(*) > 1)"),
        *[notnull("fact_sales", k) for k in ("order_date_key", "customer_key", "product_key", "store_key")],
        rel("customer_key", "dim_customer"), rel("product_key", "dim_product"), rel("store_key", "dim_store"),
        ("fact_sales.order_date_key exists in dim_date", "error",
         f"SELECT count(*) FROM {G}.fact_sales f LEFT ANTI JOIN {G}.dim_date d ON f.order_date_key = d.date_key"),
        ("price and freight are not negative", "error",
         f"SELECT count(*) FROM {G}.fact_sales WHERE price < 0 OR freight_value < 0"),
        ("review_score between 1 and 5", "error",
         f"SELECT count(*) FROM {G}.fact_sales WHERE review_score IS NOT NULL AND review_score NOT BETWEEN 1 AND 5"),
        ("gross_amount = price + freight", "error",
         f"SELECT count(*) FROM {G}.fact_sales WHERE abs(gross_amount - (price + freight_value)) > 0.001"),
        ("delivery not before purchase", "error", f"SELECT count(*) FROM {G}.fact_sales WHERE delivery_days < 0"),
        ("order_status is a known value", "error",
         f"""SELECT count(*) FROM {G}.fact_sales WHERE order_status NOT IN
             ('created','approved','invoiced','processing','shipped','delivered','canceled','unavailable')"""),
        uniq("dim_customer", "customer_key"), notnull("dim_customer", "customer_key"),
        uniq("dim_customer", "customer_unique_id"),
        uniq("dim_product", "product_key"), notnull("dim_product", "category"),
        uniq("dim_store", "store_key"), uniq("dim_date", "date_key"),
        ("fact_sales is not empty", "error", f"SELECT CASE WHEN count(*) = 0 THEN 1 ELSE 0 END FROM {G}.fact_sales"),
        ("dimensions have locations (warn)", "warn",
         f"SELECT count(*) FROM {G}.dim_store WHERE lat IS NULL"),
    ]


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--catalog", default="olist")
    p.add_argument("--full-refresh", action="store_true")
    a = p.parse_args(argv)
    c = a.catalog
    spark = SparkSession.builder.getOrCreate()

    for name, sql in statements(c).items():
        spark.sql(sql)
        print(f"built gold.{name}: {spark.table(f'{c}.gold.{name}').count():,} rows")
    how = build_fact(spark, c, a.full_refresh)
    print(f"built gold.fact_sales ({how}): {spark.table(f'{c}.gold.fact_sales').count():,} rows")

    spark.sql(f"""CREATE OR REPLACE VIEW {c}.gold.v_sales AS
        SELECT f.*, d.date, d.year, d.quarter, d.month, d.month_name, d.day_name, d.is_weekend,
               cu.city AS customer_city, cu.state AS customer_state, p.category,
               s.store_id, s.city AS store_city, s.state AS store_state
        FROM {c}.gold.fact_sales f
        JOIN {c}.gold.dim_date d     ON d.date_key = f.order_date_key
        JOIN {c}.gold.dim_customer cu ON cu.customer_key = f.customer_key
        JOIN {c}.gold.dim_product p  ON p.product_key = f.product_key
        JOIN {c}.gold.dim_store s    ON s.store_key = f.store_key
        WHERE f.order_status NOT IN ('canceled', 'unavailable')""")
    spark.sql(f"OPTIMIZE {c}.gold.fact_sales ZORDER BY (product_key, store_key)")
    print("view gold.v_sales created; fact_sales optimized (Z-order on product_key, store_key)")

    run_ts = datetime.now(timezone.utc).replace(tzinfo=None)
    results = []
    for name, severity, sql in tests(c):
        failing = int(spark.sql(sql).collect()[0][0])
        status = "pass" if failing == 0 else ("warn" if severity == "warn" else "fail")
        results.append((run_ts, name, severity, failing, status))
        print(f"[{status.upper():4}] {name}" + (f"  ({failing} rows)" if failing else ""))
    (spark.createDataFrame(results, "run_ts timestamp, test string, severity string, failing_rows long, status string")
          .write.mode("append").saveAsTable(f"{c}.gold.test_results"))

    failed = [r[1] for r in results if r[4] == "fail"]
    print(f"\n{len(results) - len(failed)}/{len(results)} tests passed")
    if failed:
        sys.exit(f"data tests failed: {failed}")


if __name__ == "__main__":
    main()
