"""Appends one row per table per run to gold.dq_summary: rows kept in silver vs rows quarantined.

The dashboard's "Data health" page reads this table to show quality over time.
"""
import argparse

from pyspark.sql import SparkSession, functions as F

QUARANTINED = ["orders", "order_items", "order_payments", "order_reviews"]
CHECKED = ["customers", "products", "sellers", "geolocation"]


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--catalog", default="olist")
    a = p.parse_args(argv)
    spark = SparkSession.builder.getOrCreate()
    rows = []
    for t in QUARANTINED + CHECKED:
        good = spark.table(f"{a.catalog}.silver.{t}").count()
        bad = spark.table(f"{a.catalog}.silver.quarantine_{t}").count() if t in QUARANTINED else 0
        rows.append((t, good, bad))
    gold_counts = {t: spark.table(f"{a.catalog}.gold.{t}").count()
                   for t in ["fact_sales", "dim_customer", "dim_product", "dim_store", "dim_date"]}
    df = (spark.createDataFrame(rows, "table_name string, silver_rows long, quarantined_rows long")
          .withColumn("quarantine_pct", F.round(100 * F.col("quarantined_rows") / (F.col("silver_rows") + F.col("quarantined_rows")), 3))
          .withColumn("fact_sales_rows", F.lit(gold_counts["fact_sales"]))
          .withColumn("run_ts", F.current_timestamp()))
    df.write.mode("append").saveAsTable(f"{a.catalog}.gold.dq_summary")
    df.show(truncate=False)
    print("gold row counts:", gold_counts)


if __name__ == "__main__":
    main()
