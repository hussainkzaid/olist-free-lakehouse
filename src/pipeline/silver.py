"""Silver layer: cleaned, correctly typed, de-duplicated tables with data-quality rules.

Each table:
  1. reads its bronze table(s) (historical CSV + simulated JSON where they exist),
  2. trims text, turns empty strings into NULL, casts types, fixes the dataset's header typos,
  3. applies expectations (rules). Rows that break a rule are dropped from silver and kept
     in a quarantine_<table> table, so nothing is lost silently,
  4. keeps the newest copy of each key (de-duplication).
Pass/fail counts per rule appear in the pipeline UI and the pipeline event log.
"""
import dlt
from pyspark.sql import Window
from pyspark.sql import functions as F

CATALOG = spark.conf.get("olist.catalog", "olist")  # noqa: F821
B = f"{CATALOG}.bronze"
S = f"{CATALOG}.silver"
TS = "yyyy-MM-dd HH:mm:ss"


# ---------- helpers ----------
def bronze(name):
    return spark.read.table(f"{B}.{name}")  # noqa: F821


def tidy(df):
    """Trim every string column and turn '' into NULL."""
    for c, t in df.dtypes:
        if t == "string" and not c.startswith("_"):
            df = df.withColumn(c, F.when(F.trim(F.col(c)) == "", None).otherwise(F.trim(F.col(c))))
    return df


def ts(col):
    return F.to_timestamp(F.col(col), TS)


def latest(df, keys):
    """Keep only the most recently ingested row per key."""
    w = Window.partitionBy(*keys).orderBy(F.col("_ingested_at").desc())
    return df.withColumn("_rn", F.row_number().over(w)).filter("_rn = 1").drop("_rn")


def zip5(col):
    return F.lpad(F.col(col), 5, "0")


def all_rules(rules: dict) -> str:
    return " AND ".join(f"({r})" for r in rules.values())


def silver_with_quarantine(name, prepare, rules, keys, comment):
    """Create silver.<name> (rows passing every rule) and silver.quarantine_<name> (the rest)."""
    @dlt.table(name=f"{S}.{name}", comment=comment, table_properties={"quality": "silver"})
    @dlt.expect_all_or_drop(rules)
    def _good():
        return latest(prepare(), keys)

    @dlt.table(name=f"{S}.quarantine_{name}", comment=f"Rows of {name} that failed a data-quality rule",
               table_properties={"quality": "quarantine"})
    def _bad():
        # coalesce: a rule that evaluates to NULL (e.g. NULL status, unparseable score) counts as failed,
        # the same way expect_all_or_drop treats it, so such rows land here instead of vanishing
        return prepare().filter(f"NOT coalesce(({all_rules(rules)}), false)")


# ---------- orders ----------
ORDER_COLS = ["order_id", "customer_id", "order_status", "order_purchase_timestamp", "order_approved_at",
              "order_delivered_carrier_date", "order_delivered_customer_date", "order_estimated_delivery_date",
              "_source_file", "_ingested_at"]


def prep_orders():
    df = bronze("orders").select(*ORDER_COLS).unionByName(bronze("sim_orders").select(*ORDER_COLS))
    df = tidy(df)
    return (df.withColumn("order_status", F.lower("order_status"))
              .withColumn("purchase_ts", ts("order_purchase_timestamp"))
              .withColumn("approved_ts", ts("order_approved_at"))
              .withColumn("delivered_carrier_ts", ts("order_delivered_carrier_date"))
              .withColumn("delivered_customer_ts", ts("order_delivered_customer_date"))
              .withColumn("estimated_delivery_date", F.to_date(ts("order_estimated_delivery_date")))
              .withColumn("purchase_month", F.date_format("purchase_ts", "yyyy-MM"))
              .select("order_id", "customer_id", "order_status", "purchase_ts", "approved_ts",
                      "delivered_carrier_ts", "delivered_customer_ts", "estimated_delivery_date",
                      "purchase_month", "_source_file", "_ingested_at"))


silver_with_quarantine(
    "orders", prep_orders,
    rules={
        "order_id_present": "order_id IS NOT NULL",
        "customer_present": "customer_id IS NOT NULL",
        "purchase_ts_valid": "purchase_ts IS NOT NULL",
        "known_status": "order_status IN ('created','approved','invoiced','processing','shipped','delivered','canceled','unavailable')",
        "delivery_after_purchase": "delivered_customer_ts IS NULL OR delivered_customer_ts >= purchase_ts",
    },
    keys=["order_id"], comment="One row per order (historical + simulated)")


# ---------- order items ----------
ITEM_COLS = ["order_id", "order_item_id", "product_id", "seller_id", "shipping_limit_date", "price",
             "freight_value", "_source_file", "_ingested_at"]


def prep_items():
    df = tidy(bronze("order_items").select(*ITEM_COLS).unionByName(bronze("sim_order_items").select(*ITEM_COLS)))
    return (df.withColumn("order_item_id", F.col("order_item_id").cast("int"))
              .withColumn("shipping_limit_ts", ts("shipping_limit_date"))
              .withColumn("price", F.col("price").cast("decimal(10,2)"))
              .withColumn("freight_value", F.col("freight_value").cast("decimal(10,2)"))
              .drop("shipping_limit_date"))


silver_with_quarantine(
    "order_items", prep_items,
    rules={
        "keys_present": "order_id IS NOT NULL AND order_item_id IS NOT NULL",
        "product_present": "product_id IS NOT NULL",
        "seller_present": "seller_id IS NOT NULL",
        "price_valid": "price IS NOT NULL AND price >= 0",
        "freight_valid": "freight_value IS NOT NULL AND freight_value >= 0",
    },
    keys=["order_id", "order_item_id"], comment="One row per item in an order")


# ---------- payments ----------
PAY_COLS = ["order_id", "payment_sequential", "payment_type", "payment_installments", "payment_value",
            "_source_file", "_ingested_at"]


def prep_payments():
    df = tidy(bronze("order_payments").select(*PAY_COLS).unionByName(bronze("sim_order_payments").select(*PAY_COLS)))
    return (df.withColumn("payment_sequential", F.col("payment_sequential").cast("int"))
              .withColumn("payment_installments", F.col("payment_installments").cast("int"))
              .withColumn("payment_value", F.col("payment_value").cast("decimal(10,2)")))


silver_with_quarantine(
    "order_payments", prep_payments,
    rules={"order_id_present": "order_id IS NOT NULL",
           "value_valid": "payment_value IS NOT NULL AND payment_value >= 0"},
    keys=["order_id", "payment_sequential"], comment="One row per payment of an order")


# ---------- reviews ----------
def prep_reviews():
    df = tidy(bronze("order_reviews"))
    return (df.withColumn("review_score", F.col("review_score").cast("int"))
              .withColumn("review_creation_ts", ts("review_creation_date"))
              .withColumn("review_answer_ts", ts("review_answer_timestamp"))
              .select("review_id", "order_id", "review_score", "review_comment_title", "review_comment_message",
                      "review_creation_ts", "review_answer_ts", "_source_file", "_ingested_at"))


silver_with_quarantine(
    "order_reviews", prep_reviews,
    rules={"keys_present": "review_id IS NOT NULL AND order_id IS NOT NULL",
           "score_1_to_5": "review_score BETWEEN 1 AND 5"},
    keys=["review_id", "order_id"], comment="Customer reviews (one per review and order)")


# ---------- customers (CSV + customers that arrive with simulated orders) ----------
CUST_COLS = ["customer_id", "customer_unique_id", "customer_zip_code_prefix", "customer_city", "customer_state",
             "_ingested_at"]


@dlt.table(name=f"{S}.customers", comment="One row per customer_id; customer_unique_id is the real person",
           table_properties={"quality": "silver"})
@dlt.expect_all_or_drop({"ids_present": "customer_id IS NOT NULL AND customer_unique_id IS NOT NULL"})
def customers():
    df = bronze("customers").select(*CUST_COLS).unionByName(bronze("sim_orders").select(*CUST_COLS))
    df = tidy(df).withColumn("customer_zip_code_prefix", zip5("customer_zip_code_prefix")) \
                 .withColumn("customer_city", F.lower("customer_city")) \
                 .withColumn("customer_state", F.upper("customer_state"))
    return latest(df, ["customer_id"])


# ---------- products ----------
@dlt.table(name=f"{S}.products", comment="Products with typed measures (header typos fixed)",
           table_properties={"quality": "silver"})
@dlt.expect_or_drop("product_present", "product_id IS NOT NULL")
@dlt.expect("weight_positive", "product_weight_g IS NULL OR product_weight_g > 0")
def products():
    df = tidy(bronze("products"))
    df = (df.withColumnRenamed("product_name_lenght", "product_name_length")
            .withColumnRenamed("product_description_lenght", "product_description_length"))
    for c in ["product_name_length", "product_description_length", "product_photos_qty", "product_weight_g",
              "product_length_cm", "product_height_cm", "product_width_cm"]:
        df = df.withColumn(c, F.col(c).cast("int"))
    return latest(df.drop("_source_file"), ["product_id"])


# ---------- sellers ----------
@dlt.table(name=f"{S}.sellers", comment="Sellers (used as Dim Store)", table_properties={"quality": "silver"})
@dlt.expect_or_drop("seller_present", "seller_id IS NOT NULL")
def sellers():
    df = tidy(bronze("sellers"))
    df = (df.withColumn("seller_zip_code_prefix", zip5("seller_zip_code_prefix"))
            .withColumn("seller_city", F.lower("seller_city"))
            .withColumn("seller_state", F.upper("seller_state")))
    return latest(df.drop("_source_file"), ["seller_id"])


# ---------- geolocation: 1M rows -> one row per zip prefix ----------
@dlt.table(name=f"{S}.geolocation", comment="One row per zip prefix (average lat/lng)",
           table_properties={"quality": "silver"})
@dlt.expect_or_drop("lat_lng_in_brazil", "lat BETWEEN -34 AND 6 AND lng BETWEEN -74 AND -34")
def geolocation():
    df = tidy(bronze("geolocation"))
    return (df.withColumn("zip_prefix", zip5("geolocation_zip_code_prefix"))
              .withColumn("lat", F.col("geolocation_lat").cast("double"))
              .withColumn("lng", F.col("geolocation_lng").cast("double"))
              .groupBy("zip_prefix")
              .agg(F.avg("lat").alias("lat"), F.avg("lng").alias("lng"),
                   F.first(F.lower("geolocation_city"), ignorenulls=True).alias("city"),
                   F.first(F.upper("geolocation_state"), ignorenulls=True).alias("state"),
                   F.count("*").alias("source_rows")))


# ---------- category translation ----------
@dlt.table(name=f"{S}.category_translation", comment="Portuguese -> English category names",
           table_properties={"quality": "silver"})
def category_translation():
    return tidy(bronze("category_translation")).dropDuplicates(["product_category_name"]) \
        .select("product_category_name", "product_category_name_english")
