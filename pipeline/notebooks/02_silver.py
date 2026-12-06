# Databricks notebook source
# Silver: clean and unify store, web and catalog sales lines.

import re
import sys

from pyspark.sql import SparkSession

spark = SparkSession.builder.getOrCreate()

# Set this to the path of this repository in your Databricks workspace.
REPO_ROOT = "/Workspace/Repos/<you>/whyengine"
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from pipeline.transforms import build_silver  # noqa: E402 - repo path set above

CATALOG = "workspace"
SCHEMA = "whyengine"
TARGET_TABLE = "silver_sales"

BRONZE_TABLES = (
    "bronze_store_sales",
    "bronze_web_sales",
    "bronze_catalog_sales",
    "bronze_item",
    "bronze_date_dim",
    "bronze_customer_address",
)

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")


# Same rule as pipeline/sqlutil.py::safe_identifier.
def require_identifier(name):
    if not isinstance(name, str) or not _IDENTIFIER.fullmatch(name):
        raise ValueError(f"invalid SQL identifier: {name!r}")
    return name


def qualified(catalog, schema, table):
    return ".".join(
        [
            require_identifier(catalog),
            require_identifier(schema),
            require_identifier(table),
        ]
    )


TARGET = qualified(CATALOG, SCHEMA, TARGET_TABLE)

print("Target:", TARGET)
for table in BRONZE_TABLES:
    print("Source:", qualified(CATALOG, SCHEMA, table))

# COMMAND ----------

store_sales = spark.table(qualified(CATALOG, SCHEMA, "bronze_store_sales"))
web_sales = spark.table(qualified(CATALOG, SCHEMA, "bronze_web_sales"))
catalog_sales = spark.table(qualified(CATALOG, SCHEMA, "bronze_catalog_sales"))
item = spark.table(qualified(CATALOG, SCHEMA, "bronze_item"))
date_dim = spark.table(qualified(CATALOG, SCHEMA, "bronze_date_dim"))
customer_address = spark.table(qualified(CATALOG, SCHEMA, "bronze_customer_address"))

silver, report = build_silver(
    store_sales,
    web_sales,
    catalog_sales,
    item,
    date_dim,
    customer_address,
)

print("Drop and revenue report")
report.show(truncate=False)

silver.createOrReplaceTempView("silver_sales_view")
spark.sql(f"CREATE OR REPLACE TABLE {TARGET} AS SELECT * FROM silver_sales_view")  # noqa: S608 - validated ids
print("Silver written:", TARGET)

# COMMAND ----------

print("Join plan (look for BroadcastHashJoin)")
silver.explain()
