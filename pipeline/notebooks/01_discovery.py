# Databricks notebook source
# Read-only discovery for WhyEngine. This notebook only reads the sample catalog.

import re

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

spark = SparkSession.builder.getOrCreate()

CATALOG = "samples"
SCHEMA = "tpcds_sf1"

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")


def require_identifier(name):
    if not isinstance(name, str) or not _IDENTIFIER.fullmatch(name):
        raise ValueError(f"invalid SQL identifier: {name!r}")
    return name


def full_name(table):
    return f"{require_identifier(CATALOG)}.{require_identifier(SCHEMA)}.{require_identifier(table)}"


# Expected TPC-DS names. SHOW TABLES and DESCRIBE below confirm the real ones.
FACT_TABLES = {
    "store_sales": {
        "date": "ss_sold_date_sk",
        "item": "ss_item_sk",
        "address": "ss_addr_sk",
        "quantity": "ss_quantity",
        "revenue": "ss_ext_sales_price",
    },
    "web_sales": {
        "date": "ws_sold_date_sk",
        "item": "ws_item_sk",
        "address": "ws_bill_addr_sk",
        "quantity": "ws_quantity",
        "revenue": "ws_ext_sales_price",
    },
    "catalog_sales": {
        "date": "cs_sold_date_sk",
        "item": "cs_item_sk",
        "address": "cs_bill_addr_sk",
        "quantity": "cs_quantity",
        "revenue": "cs_ext_sales_price",
    },
}

DIMENSION_TABLES = ["item", "date_dim", "customer_address"]
ALL_TABLES = list(FACT_TABLES) + DIMENSION_TABLES

print("Spark version:", spark.version)
print("Sample schema:", f"{CATALOG}.{SCHEMA}")

# COMMAND ----------

print("SHOW TABLES IN", f"{CATALOG}.{SCHEMA}")
spark.sql(f"SHOW TABLES IN {CATALOG}.{SCHEMA}").show(truncate=False)

# COMMAND ----------

for table in ALL_TABLES:
    print(f"=== DESCRIBE {full_name(table)} ===")
    spark.sql(f"DESCRIBE TABLE {full_name(table)}").show(truncate=False)
    print(f"--- 5 sample rows from {full_name(table)} ---")
    spark.table(full_name(table)).limit(5).show(truncate=False)

# COMMAND ----------

print("=== Row counts ===")
for table in ALL_TABLES:
    row_count = spark.table(full_name(table)).count()
    print(f"{full_name(table)}: {row_count}")

# COMMAND ----------


def report_fact_quality(table, columns):
    frame = spark.table(full_name(table))
    expected = [columns["date"], columns["item"], columns["address"]]
    expected += [columns["quantity"], columns["revenue"]]
    missing = [column for column in expected if column not in frame.columns]
    present = [column for column in expected if column in frame.columns]
    print(f"=== {full_name(table)}: date range and null counts ===")
    print("missing expected columns:", missing)
    if present:
        null_counts = [
            F.sum(F.col(column).isNull().cast("int")).alias(column) for column in present
        ]
        frame.select(*null_counts).show(truncate=False)
    date_column = columns["date"]
    if date_column in frame.columns:
        date_dim = spark.table(full_name("date_dim"))
        joined = frame.select(date_column).join(
            date_dim.select(F.col("d_date_sk"), F.col("d_date")),
            F.col(date_column) == F.col("d_date_sk"),
        )
        joined.select(
            F.min("d_date").alias("min_sale_date"),
            F.max("d_date").alias("max_sale_date"),
        ).show(truncate=False)


for fact_table, fact_columns in FACT_TABLES.items():
    report_fact_quality(fact_table, fact_columns)

# COMMAND ----------

print("=== Distinct dimension values ===")
item = spark.table(full_name("item"))
if "i_category" in item.columns:
    item.select(F.countDistinct("i_category").alias("distinct_categories")).show()
else:
    print("item has no column i_category")

address = spark.table(full_name("customer_address"))
if "ca_state" in address.columns:
    address.select(F.countDistinct("ca_state").alias("distinct_states")).show()
else:
    print("customer_address has no column ca_state")
