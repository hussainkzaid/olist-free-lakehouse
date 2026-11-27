"""Bronze layer: exact copies of the landing files, loaded incrementally with Auto Loader.

Part of the Lakeflow declarative pipeline `olist-bronze-silver` (see resources/pipeline.yml).
Every column stays a string, nothing is fixed here; we only add where and when each row came from.
Auto Loader remembers which files it has already read, so each run only picks up new files.
"""
import dlt
from pyspark.sql import functions as F

CATALOG = spark.conf.get("olist.catalog", "olist")  # noqa: F821  (spark is provided by the pipeline)
RAW = f"/Volumes/{CATALOG}/landing/raw"

CSV_TABLES = ["orders", "order_items", "order_payments", "order_reviews", "customers",
              "products", "sellers", "geolocation", "category_translation"]
SIM_TABLES = ["orders", "order_items", "order_payments"]   # written daily by the order simulator


def _with_lineage(df):
    return (df.withColumn("_source_file", F.col("_metadata.file_path"))
              .withColumn("_ingested_at", F.current_timestamp()))


def make_csv_table(name: str):
    @dlt.table(name=f"{CATALOG}.bronze.{name}", comment=f"Raw Olist {name} CSV, as delivered",
               table_properties={"quality": "bronze"})
    def _t():
        df = (spark.readStream.format("cloudFiles")  # noqa: F821
              .option("cloudFiles.format", "csv")
              .option("header", "true")
              .option("multiLine", "true")          # review comments contain line breaks
              .option("escape", '"')
              .option("cloudFiles.inferColumnTypes", "false")
              .option("cloudFiles.schemaEvolutionMode", "rescue")
              .load(f"{RAW}/olist/{name}/"))
        # strip the BOM some exports put in front of the first header
        df = df.toDF(*[c.replace("﻿", "").strip() for c in df.columns])
        return _with_lineage(df)
    return _t


def make_sim_table(name: str):
    @dlt.table(name=f"{CATALOG}.bronze.sim_{name}", comment=f"Simulated new {name} (daily JSON)",
               table_properties={"quality": "bronze"})
    def _t():
        df = (spark.readStream.format("cloudFiles")  # noqa: F821
              .option("cloudFiles.format", "json")
              .option("cloudFiles.inferColumnTypes", "false")
              .option("cloudFiles.schemaEvolutionMode", "rescue")
              .load(f"{RAW}/sim/{name}/"))
        return _with_lineage(df)
    return _t


for _name in CSV_TABLES:
    make_csv_table(_name)
for _name in SIM_TABLES:
    make_sim_table(_name)
