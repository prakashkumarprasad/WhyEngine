# Databricks notebook source
# Silver checks: reconciliation, drop counts, uniqueness and broadcast joins.

import re
import sys

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

spark = SparkSession.builder.getOrCreate()

# Set this to the path of this repository in your Databricks workspace.
REPO_ROOT = "/Workspace/Repos/<you>/whyengine"
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from pipeline.transforms import build_silver  # noqa: E402 - repo path set above

CATALOG = "workspace"
SCHEMA = "whyengine"
TARGET_TABLE = "silver_sales"

EXPECTED_COLUMNS = [
    "sale_date",
    "week_start",
    "channel",
    "category",
    "state",
    "units",
    "revenue",
]

DIMENSION_KEYS = (
    ("bronze_item", "i_item_sk"),
    ("bronze_date_dim", "d_date_sk"),
    ("bronze_customer_address", "ca_address_sk"),
)

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")


def require_identifier(name):
    if not isinstance(name, str) or not _IDENTIFIER.fullmatch(name):
        raise ValueError(f"invalid SQL identifier: {name!r}")
    return name


def qualified(table):
    return ".".join(
        [
            require_identifier(CATALOG),
            require_identifier(SCHEMA),
            require_identifier(table),
        ]
    )


TARGET = qualified(TARGET_TABLE)
print("Checking", TARGET)

# COMMAND ----------

for table, key in DIMENSION_KEYS:
    frame = spark.table(qualified(table))
    row_count, distinct_keys = frame.agg(
        F.count("*").alias("row_count"),
        F.countDistinct(key).alias("distinct_keys"),
    ).first()
    assert row_count == distinct_keys, (table, key, row_count, distinct_keys)
    print(f"OK {table}: key {key} unique ({row_count} rows)")

# COMMAND ----------

store_sales = spark.table(qualified("bronze_store_sales"))
web_sales = spark.table(qualified("bronze_web_sales"))
catalog_sales = spark.table(qualified("bronze_catalog_sales"))
item = spark.table(qualified("bronze_item"))
date_dim = spark.table(qualified("bronze_date_dim"))
customer_address = spark.table(qualified("bronze_customer_address"))

silver, report = build_silver(
    store_sales,
    web_sales,
    catalog_sales,
    item,
    date_dim,
    customer_address,
)

report_row = report.first()
output_rows = silver.count()
input_revenue = report_row["input_revenue"]
dropped_revenue = report_row["dropped_revenue"]
output_revenue = silver.agg(F.coalesce(F.sum("revenue"), F.lit(0).cast("decimal(18,2)"))).first()[0]

print("rows in:", report_row["input_rows"])
print("rows out:", output_rows)
print("dropped by reason:")
print("  sale_date:", report_row["dropped_rows_sale_date"])
print("  units:", report_row["dropped_rows_units"])
print("  revenue:", report_row["dropped_rows_revenue"])
print("  total:", report_row["dropped_rows_total"])
print("revenue in:", input_revenue)
print("revenue out:", output_revenue)
print("revenue dropped:", dropped_revenue)

assert report_row["input_rows"] == output_rows + report_row["dropped_rows_total"], (
    "row reconciliation failed"
)
assert input_revenue == output_revenue + dropped_revenue, "revenue reconciliation failed"
print("OK reconciliation holds exactly")

# COMMAND ----------

assert silver.columns == EXPECTED_COLUMNS, silver.columns
assert dict(silver.dtypes)["units"] == "bigint", silver.dtypes
assert dict(silver.dtypes)["revenue"] == "decimal(18,2)", silver.dtypes
assert silver.filter(F.dayofweek("week_start") != 2).count() == 0, "week_start not Monday"
assert silver.filter(F.col("units") <= 0).count() == 0, "non-positive units"
assert silver.filter(F.col("revenue") < 0).count() == 0, "negative revenue"
assert silver.filter(F.col("category").isNull() | F.col("state").isNull()).count() == 0
print("OK schema, Monday weeks, positive units and non-negative revenue")

# COMMAND ----------

assert spark.table(TARGET).count() == output_rows, "written table row count differs"
silver.createOrReplaceTempView("silver_plan_view")
plan = "\n".join(row[0] for row in spark.sql("EXPLAIN SELECT * FROM silver_plan_view").collect())
assert "BroadcastHashJoin" in plan, "expected broadcast joins"
print("Join plan (BroadcastHashJoin expected)")
print(plan)
spark.catalog.dropTempView("silver_plan_view")
print("All Silver checks passed.")
